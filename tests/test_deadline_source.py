from contextlib import nullcontext

import pytest

from mmu_agent import deadline_source


def test_source_reconciliation_does_not_promote_open_changed_or_missing_events(monkeypatch):
    at = 1_700_000_000
    cached = [{"id": i, "name": "Event", "time": at + i, "course_id": 0} for i in range(1, 5)]
    status = {"freshness": "fresh_snapshot", "last_successful_sync": at}
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no")
    monkeypatch.setattr(deadline_source, "_require_sync_opt_in", lambda: None)
    monkeypatch.setattr(deadline_source, "_acquisition_lock", nullcontext)
    monkeypatch.setattr(deadline_source, "load_pin", lambda: "42")
    monkeypatch.setattr(deadline_source, "_read_snapshot", lambda pin: {
        "paused": False, "events": cached, "window": {"from": at, "to": at + 86400},
        "assignments": [{"id": 42, "course_id": 0}],
    })
    monkeypatch.setattr(deadline_source, "snapshot_status", lambda data, pin: status)
    monkeypatch.setattr(deadline_source, "EgoBackend", object)

    def live_events(_backend, _start, _end, *, source_metadata, include_intro):
        source_metadata.update({
            1: {"eventtype": "due", "timestart": at + 1, "timemodified": at - 1,
                "action_url": "https://ebwise.mmu.edu.my/mod/assign/view.php?id=42&action=editsubmission"},
            2: {"eventtype": "open", "timestart": at + 2, "timemodified": at},
        })
        return [cached[0], cached[1], {**cached[2], "time": at + 100}], False

    monkeypatch.setattr(deadline_source, "_events", live_events)
    result = deadline_source.verify_deadline_source(local_content=True)
    assert result["counts"] == {
        "confirmed_due": 1, "deadline_time_unverified": 1,
        "record_changed_since_snapshot": 1, "not_observed": 1,
    }
    [record] = result["records"]
    assert record["source_id"] == "moodle:calendar:event:1"
    assert record["source_assignment_id"] == "moodle:assign:cm:42"
    assert record["source_url"] == "https://ebwise.mmu.edu.my/mod/assign/view.php?id=42"
    assert record["source_url_scope"] == "verified_assignment"
    assert record["deadline_status"] == "confirmed_due"
    assert record["source_modified_at"] == at - 1
    assert result["complete"] is False


def test_calendar_intro_strips_hidden_text_and_disables_links_and_media():
    pytest.importorskip("scrapling")
    pytest.importorskip("markdownify")
    status, markdown = deadline_source._calendar_intro({
        "descriptionformat": 1,
        "description": '<p>Read <a href="https://outside.example">the brief</a>.</p>'
                       '<img src="https://outside.example/image"><script>hidden script</script>'
                       '<div aria-hidden="true"><em>hidden draft</em></div>'
                       '<div aria-hidden="TRUE">hidden uppercase draft</div>'
                       '<div class="d-none">hidden class</div><div style="display: none !important;">hidden CSS</div>'
                       '<ol start="4"><li>Summarize.</li></ol>',
    })
    assert status == "parsed"
    assert "the brief" in markdown and "4. Summarize." in markdown
    assert "outside.example" not in markdown and "hidden" not in markdown


def test_assignment_link_rejects_scope_and_parameters():
    known = {(42, 7)}
    base = "https://ebwise.mmu.edu.my/mod/assign/view.php"
    assert deadline_source._source_assignment(f"{base}?id=42&forceview=1", 7, known) == 42
    assert deadline_source._source_assignment(f"{base}?id=42", 8, known) is None
    assert deadline_source._source_assignment(f"{base}?id=42&sesskey=synthetic", 7, known) is None
    assert deadline_source._source_assignment(f"{base}?id=42&id=42", 7, known) is None
    assert deadline_source._source_assignment(f"{base}?id=42&action=delete", 7, known) is None
    assert deadline_source._source_assignment("https://outside.example/mod/assign/view.php?id=42", 7, known) is None


def test_targeted_intro_rejects_ambiguous_events_and_linked_other_assignments(monkeypatch):
    stamp = 1_700_000_000
    cached = [{"id": i, "name": "Event", "time": stamp + i, "course_id": 7} for i in range(1, 4)]
    snapshot = {"events": cached, "window": {"from": stamp, "to": stamp + 300},
                "coverage": {"events": "moodle_action_events_window_only"}}
    live_calls = []

    def live_events(_backend, _start, _end, *, source_metadata, include_intro):
        live_calls.append(True)
        assert include_intro
        for event in cached:
            module_id = 42 if event["id"] in {1, 2} else 41
            source_metadata[event["id"]] = {
                "eventtype": "due", "timestart": event["time"],
                "action_url": f"https://ebwise.mmu.edu.my/mod/assign/view.php?id={module_id}",
            }
        return cached, False

    monkeypatch.setattr(deadline_source, "_events", live_events)
    monkeypatch.setattr(deadline_source, "_calendar_intro", lambda source: ("parsed", "Synthetic text"))
    assert deadline_source.assignment_intro_for(None, snapshot, 42, 7) == ("ambiguous_calendar_source", None)
    assert deadline_source.assignment_intro_for(None, snapshot, 42, 8) == ("no_cached_course_event", None)
    assert len(live_calls) == 1
    status, record = deadline_source.assignment_intro_for(None, snapshot, 41, 7)
    assert status == "parsed"
    assert record["source_id"] == "moodle:assign:cm:41"
    assert record["source_event_id"] == "moodle:calendar:event:3"


def test_track_independent_intros_skips_ambiguous_assignments(monkeypatch):
    at = 1_700_000_000
    events = [{"id": i, "name": "Event", "time": at + i, "course_id": 7} for i in (1, 2, 3)]
    snapshot = {"paused": False, "synced_at": at, "events": events, "window": {"from": at, "to": at + 300},
                "assignments": [{"id": 42, "course_id": 7}, {"id": 43, "course_id": 7}],
                "coverage": {"events": "moodle_action_events_window_only"}}
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no")
    monkeypatch.setattr(deadline_source, "_require_sync_opt_in", lambda: None)
    monkeypatch.setattr(deadline_source, "_acquisition_lock", nullcontext)
    monkeypatch.setattr(deadline_source, "load_pin", lambda: "42")
    monkeypatch.setattr(deadline_source, "_read_snapshot", lambda _: snapshot)
    monkeypatch.setattr(deadline_source, "snapshot_status", lambda *_: {"freshness": "fresh_snapshot", "last_successful_sync": at})
    monkeypatch.setattr(deadline_source, "EgoBackend", object)
    def live(_backend, _start, _end, *, source_metadata, include_intro):
        for event in events:
            module = 42 if event["id"] < 3 else 43
            source_metadata[event["id"]] = {"eventtype": "due", "timestart": event["time"],
                "timemodified": at, "action_url": f"https://ebwise.mmu.edu.my/mod/assign/view.php?id={module}"}
        return events, False
    monkeypatch.setattr(deadline_source, "_events", live)
    monkeypatch.setattr(deadline_source, "_calendar_intro", lambda _: ("parsed", "private fixture"))
    tracked = []
    def track(pin, observations, *, observed_at):
        tracked.append((pin, observations))
        return {key: "baseline_created" for key in observations}
    monkeypatch.setattr(deadline_source, "track_observations", track)
    result = deadline_source.verify_deadline_source(include_assignment_intro=True, track_changes=True)
    assert tracked == [("42", {"assign-calendar:43": "private fixture"})]
    assert result["assignment_intro_tracking"] == {"status": "checked", "changes": {"baseline_created": 1}, "ambiguous_assignments": 1}
    assert "private fixture" not in str(result)
    cached = []
    def save(pin, ident, record, *, kind):
        cached.append((pin, ident, record, kind))
        return "saved"
    monkeypatch.setattr(deadline_source, "save_cached", save)
    result = deadline_source.verify_deadline_source(local_content=True, include_assignment_intro=True, cache_deadlines=True)
    assert result["deadline_caching"] == {"status": "checked", "outcomes": {"saved": 1}, "ambiguous_assignments": 1}
    assert cached[0][0:2] == ("42", 43) and cached[0][3] == "deadline"
    assert "private fixture" not in cached[0][2]["text"]
    tracked.clear()
    snapshot["coverage"]["events"] = "limit_reached"
    result = deadline_source.verify_deadline_source(include_assignment_intro=True, track_changes=True)
    assert result["assignment_intro_tracking"]["status"] == "calendar_window_incomplete"
    assert tracked == []
    cached.clear()
    result = deadline_source.verify_deadline_source(cache_deadlines=True)
    assert result["deadline_caching"]["status"] == "calendar_window_incomplete" and cached == []
    snapshot["coverage"]["events"] = "moodle_action_events_window_only"
    reads = iter([snapshot, {**snapshot, "synced_at": at + 1}])
    monkeypatch.setattr(deadline_source, "_read_snapshot", lambda _: next(reads))
    with pytest.raises(deadline_source.MoodleError, match="snapshot changed"):
        deadline_source.verify_deadline_source(include_assignment_intro=True, track_changes=True)
    assert tracked == []
