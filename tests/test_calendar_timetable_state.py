"""Timetable sync: stable term end, accepting the current series, and recurring occurrences."""
import json
from datetime import date

import pytest

from mmu_agent import calendar_sync

CLIC = {
    "class_schedule": {"term": "Trimester Oct/Nov 2026", "records": [
        {"day": "Tuesday", "start_time": "10:00AM", "course_code": "CDS6214", "course_component": "Tutorial",
         "room": "AR2006", "status": "Enrolled"},
    ]},
    "attendance": {"term": "2630 - Trimester Oct/Nov 2026"},
}
KEY = "class:2630:TUE:CDS6214:Tutorial:10:00"
DAY = 86400


class FakeGcal:
    """Stores recurring series; search returns one row per occurrence, like singleEvents=true."""

    def __init__(self):
        self.series = {}
        self.writes = []

    def __call__(self, args):
        if args[:2] == ["readonly", "search"]:
            rows = []
            for sid, ev in self.series.items():
                for n in range(3):
                    rows.append({"id": f"{sid}_{n}", "recurringEventId": sid, "description": ev["description"]})
            return json.dumps(rows)
        self.writes.append(args)
        if args[:2] == ["mutate", "recurring"]:
            sid = f"series{len(self.series) + 1}"
            self.series[sid] = {"description": args[args.index("--description") + 1],
                                "rrule": args[args.index("--rrule") + 1]}
            return json.dumps({"id": sid})
        return "{}"


@pytest.fixture
def env(monkeypatch, tmp_path):
    gcal = FakeGcal()
    monkeypatch.setattr(calendar_sync, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(calendar_sync, "load_pin", lambda: "42")
    monkeypatch.setattr(calendar_sync, "load_clic_cache", lambda pin, now=None: CLIC)
    monkeypatch.setattr(calendar_sync, "_read_snapshot", lambda pin: {"synced_at": 1, "courses": []})
    monkeypatch.setattr(calendar_sync, "load_calendar_config", lambda: {})
    monkeypatch.setattr(calendar_sync, "runtime_dir", lambda: tmp_path)
    monkeypatch.setattr(calendar_sync, "_run_gcal", gcal)
    return gcal, tmp_path


def _state(tmp_path):
    return json.loads((tmp_path / "calendar-sync-state.json").read_text(encoding="utf-8"))


def test_unconfigured_term_end_is_saved_so_next_day_is_a_skip(env):
    gcal, tmp_path = env
    first = calendar_sync.sync_timetable_to_google_calendar(now=1780000000)
    assert first["created_count"] == 1
    saved = _state(tmp_path)["_timetable_meta"]["term_end_date"]
    second = calendar_sync.sync_timetable_to_google_calendar(now=1780000000 + DAY)
    assert second["skipped_count"] == 1 and second["created_count"] == 0
    assert _state(tmp_path)["_timetable_meta"]["term_end_date"] == saved
    assert len([w for w in gcal.writes if w[:2] == ["mutate", "recurring"]]) == 1


def test_preview_uses_saved_term_end(env):
    _, tmp_path = env
    calendar_sync.sync_timetable_to_google_calendar(now=1780000000)
    saved = _state(tmp_path)["_timetable_meta"]["term_end_date"]
    preview = calendar_sync.sync_timetable_to_google_calendar(now=1780000000 + 5 * DAY, dry_run=True)
    assert preview["term_end_date"] == saved


def test_expired_saved_term_end_is_replaced():
    state = {"_timetable_meta": {"term_end_date": "2026-01-01"}}
    assert calendar_sync._saved_term_end_date(state, date(2026, 12, 11)) is None
    assert calendar_sync._saved_term_end_date({"_timetable_meta": {"term_end_date": "2027-03-01"}},
                                              date(2026, 12, 11)) == date(2027, 3, 1)


def test_old_state_blocks_then_accept_current_unblocks(env):
    gcal, tmp_path = env
    calendar_sync.sync_timetable_to_google_calendar(now=1780000000)
    state = _state(tmp_path)
    state[KEY]["fingerprint"] = "from-an-older-version"
    del state["_timetable_meta"]
    (tmp_path / "calendar-sync-state.json").write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(calendar_sync.CalendarWriteBlocked) as blocked:
        calendar_sync.sync_timetable_to_google_calendar(now=1780000000 + DAY)
    assert blocked.value.payload["review_required"][0]["sync_key"] == KEY
    writes_before = len(gcal.writes)
    accepted = calendar_sync.sync_timetable_to_google_calendar(now=1780000000 + DAY, accept_current=True)
    assert accepted["accepted_count"] == 1 and accepted["writes_performed"] == 0
    assert len(gcal.writes) == writes_before
    after = calendar_sync.sync_timetable_to_google_calendar(now=1780000000 + 2 * DAY)
    assert after["skipped_count"] == 1


def test_configured_week1_wins_over_saved_guess(env, monkeypatch):
    _, tmp_path = env
    calendar_sync.sync_timetable_to_google_calendar(now=1780000000)
    monkeypatch.setattr(calendar_sync, "load_calendar_config", lambda: {"week1_monday": "2026-11-09"})
    preview = calendar_sync.sync_timetable_to_google_calendar(now=1780000000, dry_run=True)
    assert preview["term_end_date"] == "2027-02-14"
    assert preview["events"][0]["rrule"].endswith("UNTIL=20270214T155959Z")


def test_occurrences_of_one_class_series_are_not_duplicates(monkeypatch):
    rows = [{"id": f"abc_{n}", "recurringEventId": "abc", "description": f"[MMU-SYNC-KEY: {KEY}]"} for n in range(4)]
    monkeypatch.setattr(calendar_sync, "_run_gcal", lambda args: json.dumps(rows))
    existing = calendar_sync._fetch_existing_mmu_events()
    assert existing[KEY]["id"] == "abc"


def test_two_class_series_with_one_key_still_fail_closed(monkeypatch):
    rows = [{"id": f"{sid}_1", "recurringEventId": sid, "description": f"[MMU-SYNC-KEY: {KEY}]"} for sid in ("abc", "xyz")]
    monkeypatch.setattr(calendar_sync, "_run_gcal", lambda args: json.dumps(rows))
    with pytest.raises(calendar_sync.MoodleError) as error:
        calendar_sync._fetch_existing_mmu_events()
    assert error.value.code == "gcalendar_duplicate_key"


def test_recurring_ids_are_only_merged_for_class_keys(monkeypatch):
    rows = [{"id": f"abc_{n}", "recurringEventId": "abc", "description": "[MMU-SYNC-KEY: due:1]"} for n in range(2)]
    monkeypatch.setattr(calendar_sync, "_run_gcal", lambda args: json.dumps(rows))
    with pytest.raises(calendar_sync.MoodleError) as error:
        calendar_sync._fetch_existing_mmu_events()
    assert error.value.code == "gcalendar_duplicate_key"
