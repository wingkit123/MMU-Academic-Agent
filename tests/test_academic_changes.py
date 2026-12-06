from mmu_agent.academic_changes import calendar_records, compare, content_hash
from mmu_agent.snapshot_codec import empty_snapshot, validate_snapshot
from mmu_agent import snapshot_control


def sample(at):
    data = empty_snapshot("42", attempted_at=at)
    data.update(synced_at=at, last_error=None, window={"from": at, "to": at + 86400})
    return data


def test_consecutive_snapshots_do_not_treat_absence_as_deletion():
    old, new = sample(1_700_000_000), sample(1_700_000_100)
    old["events"] = [{"id": 1, "name": "Deadline", "time": 1_700_003_600, "course_id": 0},
                     {"id": 2, "name": "Missing", "time": 1_700_004_000, "course_id": 0}]
    new["events"] = [{"id": 1, "name": "Deadline", "time": 1_700_007_200, "course_id": 0},
                     {"id": 3, "name": "Seen", "time": 1_700_008_000, "course_id": 0}]
    result = compare(old, new)
    assert [item["state"] for item in result["items"]] == ["confirmed_changed", "not_observed", "observed_new"]
    assert result["items"][0]["before_hash"] == content_hash(old["events"][0])
    new.update(version=3, changes=result)
    validate_snapshot(new, "42", now=1_700_000_100)
    assert compare(None, new)["items"] == []


def test_calendar_output_has_stable_id_and_aware_times():
    data = sample(1_700_000_000)
    data["events"] = [{"id": 7, "name": "Example", "time": 1_700_003_600, "course_id": 0}]
    event = calendar_records(data, {"freshness": "stale"})["records"][0]
    assert event["source_id"] == "moodle:calendar:event:7"
    assert event["source_url"].startswith("https://ebwise.mmu.edu.my/calendar/")
    assert event["source_url_scope"] == "calendar_listing"
    assert event["deadline_status"] == "unverified_action_event"
    assert event["due_at_utc"].endswith("Z")
    assert event["due_at_local"].endswith("+08:00")


def test_local_change_output_includes_current_record_and_snapshot_freshness(monkeypatch):
    old, new = sample(1_700_000_000), sample(1_700_000_100)
    old["courses"] = [{"id": 1, "name": "Before"}]
    new["courses"] = [{"id": 1, "name": "After"}]
    new.update(version=3, changes=compare(old, new))
    monkeypatch.setattr(snapshot_control, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(snapshot_control, "load_pin", lambda: "42")
    monkeypatch.setattr(snapshot_control, "_read_snapshot", lambda pin: new)
    result = snapshot_control.local_records("changes")
    assert result["changes"]["items"][0]["current_record"]["name"] == "After"
    assert result["snapshot_status"]["freshness"] == "stale"
    for checkpoint, expected in (
        (None, "checkpoint_not_provided"),
        (old["synced_at"] - 1, "comparison_gap"),
        (old["synced_at"], "next_comparison_available"),
        (new["synced_at"], "already_current"),
        (new["synced_at"] + 1, "checkpoint_ahead"),
    ):
        assert snapshot_control.local_records("changes", last_observed_at=checkpoint)["continuity"] == expected
