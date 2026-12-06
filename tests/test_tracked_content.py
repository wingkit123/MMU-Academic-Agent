import pytest

from mmu_agent import deadline_source, snapshot_sync, tracked_content
from mmu_agent.client import MoodleError


def setup_batch(monkeypatch, tmp_path):
    monkeypatch.setattr(tracked_content, "_require_sync_opt_in", lambda: None)
    monkeypatch.setattr(tracked_content, "_blocked_status", lambda: None)
    monkeypatch.setattr(tracked_content, "load_pin", lambda: "42")
    monkeypatch.setattr(tracked_content, "_read_snapshot", lambda _: {
        "paused": False, "assignments": [{"id": 10}, {"id": 20}, {"id": 30}, {"id": 40}],
    })
    monkeypatch.setattr(tracked_content, "snapshot_status", lambda *_: {"freshness": "fresh_snapshot"})
    monkeypatch.setattr(tracked_content, "_private_directory", lambda **_: tmp_path)
    monkeypatch.setattr(tracked_content, "_entropy", lambda _: b"")
    monkeypatch.setattr(tracked_content, "_load", lambda *_: {
        "assign-card:10": {"observed_at": 40}, "assign-card:20": {"observed_at": 10},
        "assign-card:30": {"observed_at": 20}, "assign-card:40": {"observed_at": 30},
        "assign-card:99": {"observed_at": 1}, "assign-rubric:20": {"observed_at": 1},
    })


def test_refresh_is_bounded_oldest_first_and_redacted(monkeypatch, tmp_path):
    setup_batch(monkeypatch, tmp_path)
    calls = []
    def probe(**kwargs):
        calls.append(kwargs)
        return {"status": "verified_course_card", "content_changes": {"description": "unchanged"}}
    monkeypatch.setattr(tracked_content, "probe", probe)
    receipt = tracked_content.refresh_tracked_cards()
    assert [item["assignment_id"] for item in calls] == [20, 30, 40]
    assert all(item["track_changes"] and item["include_assignment_intro"] for item in calls)
    assert receipt == {"status": "ok", "attempted": 3, "eligible": 4, "coverage": "partial", "changes": {"unchanged": 3}, "calendar_changes": {"not_observed": 3}}


def test_refresh_stops_on_account_error_and_never_leaks_message(monkeypatch, tmp_path):
    setup_batch(monkeypatch, tmp_path)
    calls = []
    def probe(**kwargs):
        calls.append(kwargs)
        raise MoodleError("session_changed", "sensitive")
    monkeypatch.setattr(tracked_content, "probe", probe)
    receipt = tracked_content.refresh_tracked_cards()
    assert len(calls) == 1
    assert receipt == {"status": "unavailable", "attempted": 0, "coverage": "partial", "changes": {}}


def test_refresh_stops_at_control_gate_before_any_read(monkeypatch, tmp_path):
    setup_batch(monkeypatch, tmp_path)
    monkeypatch.setattr(tracked_content, "_blocked_status", lambda: "handoff_required")
    monkeypatch.setattr(tracked_content, "probe", lambda **_: (_ for _ in ()).throw(AssertionError()))
    assert tracked_content.refresh_tracked_cards()["status"] == "handoff_required"


def test_missing_description_does_not_starve_other_tracked_cards(monkeypatch, tmp_path):
    setup_batch(monkeypatch, tmp_path)
    entries = {"assign-card:20": {"observed_at": 10}, "assign-card:30": {"observed_at": 20}}
    monkeypatch.setattr(tracked_content, "_load", lambda *_: entries)
    monkeypatch.setattr(tracked_content, "mark_unobserved_attempt", lambda _, module_id, **__: entries[f"assign-card:{module_id}"].update(last_attempt_at=100), raising=False)
    calls = []
    def probe(**kwargs):
        calls.append(kwargs["assignment_id"])
        return {"status": "verified_course_card", "content_changes": {"description": "not_observed"}}
    monkeypatch.setattr(tracked_content, "probe", probe)
    tracked_content.refresh_tracked_cards(limit=1)
    tracked_content.refresh_tracked_cards(limit=1)
    assert calls == [20, 30]


def test_refresh_includes_calendar_only_baseline_and_deduplicates_modules(monkeypatch, tmp_path):
    setup_batch(monkeypatch, tmp_path)
    entries = {"assign-calendar:20": {"observed_at": 5}, "assign-card:20": {"observed_at": 10},
               "assign-calendar:30": {"observed_at": 6}}
    monkeypatch.setattr(tracked_content, "_load", lambda *_: entries)
    calls = []
    def probe(**kwargs):
        calls.append(kwargs["assignment_id"])
        return {"status": "verified_course_card", "content_changes": {"description": "unchanged", "calendar_intro": "unchanged"}}
    monkeypatch.setattr(tracked_content, "probe", probe)
    receipt = tracked_content.refresh_tracked_cards()
    assert calls == [20, 30]
    assert receipt["eligible"] == 2
    assert receipt["calendar_changes"] == {"unchanged": 2}


def test_unobserved_calendar_baseline_is_rotated_separately(monkeypatch, tmp_path):
    setup_batch(monkeypatch, tmp_path)
    entries = {"assign-calendar:20": {"observed_at": 5}, "assign-card:20": {"observed_at": 10}}
    monkeypatch.setattr(tracked_content, "_load", lambda *_: entries)
    marks = []
    monkeypatch.setattr(tracked_content, "mark_unobserved_attempt", lambda account, module, **kwargs: marks.append((account, module, kwargs["source"])))
    monkeypatch.setattr(tracked_content, "probe", lambda **_: {
        "status": "verified_course_card", "content_changes": {"description": "unchanged", "calendar_intro": "not_observed"},
    })
    receipt = tracked_content.refresh_tracked_cards()
    assert receipt["calendar_changes"] == {"not_observed": 1}
    assert marks == [("42", 20, "assign-calendar")]


def test_periodic_content_failure_does_not_erase_successful_snapshot(monkeypatch):
    monkeypatch.setattr(snapshot_sync, "_blocked_status", lambda: None)
    monkeypatch.setattr(snapshot_sync, "refresh_snapshot", lambda: {"last_successful_sync": 123})
    monkeypatch.setattr(tracked_content, "refresh_tracked_cards", lambda: (_ for _ in ()).throw(ValueError()))
    receipts = []
    logged = []
    def stop(_):
        raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        snapshot_sync._periodic_sync(1800, publish=receipts.append, sleep=stop, track_content=True, log=logged.append)
    assert receipts == [
        {"status": "ok", "last_successful_sync": 123},
        {"status": "content_refresh", "content": {"status": "unavailable", "coverage": "partial"}},
        {"status": "calendar_intro_refresh", "calendar": {"status": "skipped"}},
        {"status": "deadline_cache_refresh", "deadline": {"status": "skipped"}},
    ]
    assert logged[0]["status"] == "ok" and logged[0]["last_successful_sync"] == 123
    assert logged[1]["status"] == "content_refresh" and logged[1]["outcome"] == "unavailable"
    assert logged[1]["snapshot_sync"] == 123
    assert logged[2]["status"] == "calendar_intro_refresh" and logged[2]["outcome"] == "skipped"
    assert logged[3]["status"] == "deadline_cache_refresh" and logged[3]["outcome"] == "skipped"


def test_periodic_calendar_refresh_records_the_verified_snapshot(monkeypatch):
    monkeypatch.setattr(snapshot_sync, "_blocked_status", lambda: None)
    monkeypatch.setattr(snapshot_sync, "refresh_snapshot", lambda: {"last_successful_sync": 123})
    monkeypatch.setattr(tracked_content, "refresh_tracked_cards", lambda: {"status": "ok", "attempted": 1})
    calls = []
    def verify(**kwargs):
        calls.append(kwargs)
        return {"snapshot_at": 124, "assignment_intro_tracking": {"status": "checked"}, "deadline_caching": {"status": "checked"}}
    monkeypatch.setattr(deadline_source, "verify_deadline_source", verify)
    logged = []
    def stop(_):
        raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        snapshot_sync._periodic_sync(1800, publish=lambda _: None, sleep=stop, track_content=True, log=logged.append)
    assert calls == [{"include_assignment_intro": True, "track_changes": True, "cache_deadlines": True}]
    assert logged[-2]["status"] == "calendar_intro_refresh" and logged[-2]["outcome"] == "checked"
    assert logged[-1]["status"] == "deadline_cache_refresh" and logged[-1]["outcome"] == "checked"
    assert logged[-1]["snapshot_sync"] == 124


def test_periodic_calendar_refresh_stops_after_control_gate(monkeypatch):
    checks = iter([None, "handoff_required"])
    monkeypatch.setattr(snapshot_sync, "_blocked_status", lambda: next(checks))
    monkeypatch.setattr(snapshot_sync, "refresh_snapshot", lambda: {"last_successful_sync": 123})
    monkeypatch.setattr(tracked_content, "refresh_tracked_cards", lambda: {"status": "ok", "attempted": 1})
    monkeypatch.setattr(deadline_source, "verify_deadline_source", lambda **_: pytest.fail("must not read after handoff"))
    logged = []
    def stop(_):
        raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        snapshot_sync._periodic_sync(1800, publish=lambda _: None, sleep=stop, track_content=True, log=logged.append)
    assert logged[-2]["status"] == "calendar_intro_refresh" and logged[-2]["outcome"] == "skipped"
    assert logged[-1]["status"] == "deadline_cache_refresh" and logged[-1]["outcome"] == "skipped"
