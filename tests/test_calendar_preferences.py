"""Calendar target and reminder profile preferences (local only, no Google calls)."""
import json
from datetime import datetime

import pytest

from mmu_agent import calendar_sync, configure, ego_runtime
from mmu_agent.client import MoodleError

CUSTOM_ID = "abc123def456@group.calendar.google.com"
OTHER_ID = "zzz999@group.calendar.google.com"


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("MMU_SCHEDULED_RUN", raising=False)
    path = ego_runtime.runtime_dir()
    return path


def _write_prefs(runtime, data):
    (runtime / "user-preferences.json").write_text(json.dumps(data), encoding="utf-8")


def _authorized_prefs(**calendar):
    return {"version": 2, "calendar": {"enabled": True, "connected": True, "manual_write_confirmed": True,
                                       "auto_write_authorized": True, "legacy_paused": False, **calendar}}


@pytest.fixture
def no_side_effects(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("must not contact Google or change the scheduled task")
    monkeypatch.setattr(configure.subprocess, "run", forbidden)
    monkeypatch.setattr(configure, "sync_schedule_with_preferences", forbidden)
    monkeypatch.setattr(calendar_sync, "_run_gcal", forbidden)
    monkeypatch.setattr(calendar_sync.gcal_provider, "select", forbidden)


# --- defaults, normalization, persistence -------------------------------------------------------

def test_defaults_keep_primary_and_active(runtime):
    cal = ego_runtime.load_user_preferences()["calendar"]
    assert cal["calendar_id"] == "primary"
    assert cal["reminder_profile"] == "active"
    assert ego_runtime.saved_calendar_target() == "primary"
    assert ego_runtime.saved_reminder_profile() == "active"


def test_existing_v2_file_without_new_fields_keeps_consent_and_primary(runtime):
    _write_prefs(runtime, _authorized_prefs())
    prefs = ego_runtime.load_user_preferences()
    assert prefs["calendar"]["calendar_id"] == "primary"
    assert prefs["calendar"]["reminder_profile"] == "active"
    assert ego_runtime.is_module_enabled("calendar_auto_write", prefs)


@pytest.mark.parametrize("value,expected", [
    ("primary", "primary"), (" PRIMARY ", "primary"), (CUSTOM_ID, CUSTOM_ID),
    ("en.malaysia#holiday@group.v.calendar.google.com", "en.malaysia#holiday@group.v.calendar.google.com"),
    ("", None), ("   ", None), ("a b@group.calendar.google.com", None), ("../evil", None),
    ("x" * 255, None), (None, None), (123, None),
])
def test_normalize_calendar_id(value, expected):
    assert ego_runtime.normalize_calendar_id(value) == expected


@pytest.mark.parametrize("value,expected", [
    ("active", "active"), (" Balanced ", "balanced"), ("QUIET", "quiet"), ("loud", None), ("", None), (None, None),
    ("active" * 20, None),
])
def test_normalize_reminder_profile(value, expected):
    assert ego_runtime.normalize_reminder_profile(value) == expected


def test_save_and_reload_round_trip(runtime):
    ego_runtime.save_user_preferences({"calendar": {"calendar_id": CUSTOM_ID, "reminder_profile": "quiet"}})
    raw = json.loads((runtime / "user-preferences.json").read_text(encoding="utf-8"))
    assert raw["calendar"]["calendar_id"] == CUSTOM_ID
    assert raw["calendar"]["reminder_profile"] == "quiet"
    cal = ego_runtime.load_user_preferences()["calendar"]
    assert (cal["calendar_id"], cal["reminder_profile"]) == (CUSTOM_ID, "quiet")
    # A later unrelated save keeps both values.
    ego_runtime.save_user_preferences({"outlook": False})
    cal = ego_runtime.load_user_preferences()["calendar"]
    assert (cal["calendar_id"], cal["reminder_profile"]) == (CUSTOM_ID, "quiet")


def test_invalid_saved_values_fall_back_safely(runtime):
    _write_prefs(runtime, _authorized_prefs(calendar_id="bad id/../x", reminder_profile="loud"))
    prefs = ego_runtime.load_user_preferences()
    assert prefs["calendar"]["calendar_id"] == "primary"
    assert prefs["calendar"]["reminder_profile"] == "active"
    # Consent given for a damaged target never carries over to the primary fallback.
    assert prefs["calendar"]["manual_write_confirmed"] is False
    assert prefs["calendar"]["auto_write_authorized"] is False
    assert not ego_runtime.is_module_enabled("calendar_auto_write", prefs)


def test_oversized_saved_id_falls_back(runtime):
    _write_prefs(runtime, _authorized_prefs(calendar_id="a" * 300 + "@group.calendar.google.com"))
    assert ego_runtime.load_user_preferences()["calendar"]["calendar_id"] == "primary"


def test_legacy_v1_upgrade_keeps_target_and_profile_but_pauses_writes(runtime):
    _write_prefs(runtime, {"calendar_sync": True, "calendar": {"calendar_id": CUSTOM_ID, "reminder_profile": "balanced"}})
    prefs = ego_runtime.load_user_preferences()
    assert prefs["calendar"]["calendar_id"] == CUSTOM_ID
    assert prefs["calendar"]["reminder_profile"] == "balanced"
    assert prefs["calendar"]["auto_write_authorized"] is False
    assert prefs["calendar"]["legacy_paused"] is True


def test_save_ignores_invalid_values(runtime):
    ego_runtime.save_user_preferences({"calendar": {"calendar_id": CUSTOM_ID}})
    saved = ego_runtime.save_user_preferences({"calendar": {"calendar_id": "not valid!", "reminder_profile": "loud"}})
    assert saved["calendar"]["calendar_id"] == CUSTOM_ID
    assert saved["calendar"]["reminder_profile"] == "active"


# --- configure: write-free setting and auth reset ------------------------------------------------

def test_changing_target_revokes_write_consent(runtime, no_side_effects):
    _write_prefs(runtime, _authorized_prefs())
    res = configure.apply_calendar_preferences(calendar_id=CUSTOM_ID)
    assert res["target_changed"] is True
    assert res["write_authorization_reset"] is True
    assert res["writes_performed"] == 0
    assert res["schedule_sync"]["applied"] is False
    prefs = ego_runtime.load_user_preferences()
    assert prefs["calendar"]["calendar_id"] == CUSTOM_ID
    assert prefs["calendar"]["manual_write_confirmed"] is False
    assert prefs["calendar"]["auto_write_authorized"] is False
    assert prefs["calendar"]["enabled"] is True and prefs["calendar"]["connected"] is True
    assert prefs["calendar_sync"] is False
    assert not ego_runtime.is_module_enabled("calendar_auto_write")


def test_direct_save_with_new_target_also_revokes_consent(runtime):
    _write_prefs(runtime, _authorized_prefs())
    saved = ego_runtime.save_user_preferences({"calendar": {**_authorized_prefs()["calendar"], "calendar_id": CUSTOM_ID}})
    assert saved["calendar"]["auto_write_authorized"] is False
    assert saved["calendar"]["manual_write_confirmed"] is False


def test_same_target_or_profile_only_keeps_consent(runtime, no_side_effects):
    _write_prefs(runtime, _authorized_prefs(calendar_id=CUSTOM_ID))
    res = configure.apply_calendar_preferences(calendar_id=CUSTOM_ID, reminder_profile="quiet")
    assert res["target_changed"] is False
    assert res["write_authorization_reset"] is False
    prefs = ego_runtime.load_user_preferences()
    assert prefs["calendar"]["reminder_profile"] == "quiet"
    assert ego_runtime.is_module_enabled("calendar_auto_write", prefs)


def test_configure_cli_sets_values_without_side_effects(runtime, no_side_effects, capsys):
    assert configure.main(["--calendar-id", CUSTOM_ID, "--reminder-profile", "balanced", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "ok"
    assert out["calendar_id"] == CUSTOM_ID
    assert out["reminder_profile"] == "balanced"
    assert out["writes_performed"] == 0
    assert not list(runtime.glob("calendar-sync-state*.json"))


@pytest.mark.parametrize("argv", [
    ["--calendar-id", "has space@group.calendar.google.com", "--json"],
    ["--calendar-id", "", "--json"],
    ["--calendar-id", "a" * 300, "--json"],
    ["--reminder-profile", "loud", "--json"],
    ["--calendar-id", CUSTOM_ID, "--enable", "outlook", "--json"],
])
def test_configure_cli_rejects_invalid_values(runtime, no_side_effects, capsys, argv):
    _write_prefs(runtime, _authorized_prefs())
    assert configure.main(argv) == 1
    assert "invalid_arguments" in capsys.readouterr().out
    prefs = ego_runtime.load_user_preferences()
    assert prefs["calendar"]["calendar_id"] == "primary"
    assert prefs["calendar"]["auto_write_authorized"] is True


# --- reminder profiles ---------------------------------------------------------------------------

def test_reminder_offsets_per_profile():
    assert calendar_sync._reminder_offsets("Lab 2", "assign") == [7, 3, 1]
    assert calendar_sync._reminder_offsets("Final Project", "assign") == [14, 7, 3, 1]
    assert calendar_sync._reminder_offsets("Lab 2", "assign", "balanced") == [3, 1]
    assert calendar_sync._reminder_offsets("Final Project", "assign", "balanced") == [7, 3, 1]
    assert calendar_sync._reminder_offsets("Lab 2", "assign", "quiet") == [1]
    assert calendar_sync._reminder_offsets("Final Project", "assign", "quiet") == [3, 1]


NOW = int(datetime(2027, 1, 1, 8, 0, tzinfo=calendar_sync.MYT).timestamp())
DUE = int(datetime(2027, 2, 1, 23, 59, tzinfo=calendar_sync.MYT).timestamp())
EXAM = int(datetime(2027, 2, 10, 14, 0, tzinfo=calendar_sync.MYT).timestamp())


def _item(title, status=None):
    return {"source_id": f"moodle:assign:{title}", "course_id": 1, "course_name": "ABC1234 - Course", "title": title,
            "module": "assign", "due_epoch": DUE, "source_url": "https://example.invalid/x", "submission_status": status,
            "description": "", "attachments": []}


def _notice(category, days):
    return {"category": category, "course_id": 1, "course_name": "ABC1234 - Course", "title": "Quiz 1",
            "start_epoch": EXAM, "end_epoch": EXAM + 3600, "stable_key": f"1:{category}", "reminder_days": days,
            "source_url": "https://example.invalid/n", "event_date": "2027-02-10"}


def _reminder_kinds(plan, prefix):
    return sorted(int(ev["kind"][len(prefix):-1]) for ev in plan if ev["kind"].startswith(prefix))


def _plan(profile, items=None, notices=None):
    return calendar_sync.build_calendar_plan(items or [], notices=notices, now=NOW, lang="en", reminder_profile=profile)


@pytest.mark.parametrize("profile,regular,project", [
    ("active", [1, 3, 7], [1, 3, 7, 14]),
    ("balanced", [1, 3], [1, 3, 7]),
    ("quiet", [1], [1, 3]),
])
def test_deadline_reminders_follow_profile(runtime, profile, regular, project):
    assert _reminder_kinds(_plan(profile, [_item("Lab 2")]), "remind-") == regular
    assert _reminder_kinds(_plan(profile, [_item("Final Project")]), "remind-") == project


@pytest.mark.parametrize("profile", ["active", "balanced", "quiet"])
def test_submitted_assignments_get_no_reminders(runtime, profile):
    plan = _plan(profile, [_item("Lab 2", status="Submitted for grading")])
    assert [ev["kind"] for ev in plan] == ["due"]


@pytest.mark.parametrize("profile,expected", [
    ("active", [1, 3, 7, 14]), ("balanced", [1, 3, 7]), ("quiet", [1, 3]),
])
def test_assessment_notice_reminders_follow_profile(runtime, profile, expected):
    plan = _plan(profile, notices=[_notice("assessment", [14, 7, 3, 1])])
    assert _reminder_kinds(plan, "notice-remind-") == expected


def test_profiles_leave_blended_week_and_class_change_unchanged(runtime):
    for category in ("blended_week", "class_change"):
        plan = _plan("quiet", notices=[_notice(category, [1])])
        assert _reminder_kinds(plan, "notice-remind-") == [1]


def test_active_profile_is_the_default_plan(runtime):
    items, notices = [_item("Lab 2"), _item("Final Project")], [_notice("assessment", [14, 7, 3, 1])]
    default_plan = calendar_sync.build_calendar_plan(items, notices=notices, now=NOW, lang="en")
    assert default_plan == _plan("active", items, notices)


def test_saved_profile_is_used_when_not_given(runtime):
    ego_runtime.save_user_preferences({"calendar": {"reminder_profile": "quiet"}})
    plan = calendar_sync.build_calendar_plan([_item("Lab 2")], now=NOW, lang="en")
    assert _reminder_kinds(plan, "remind-") == [1]


def test_explicit_invalid_profile_is_rejected(runtime):
    with pytest.raises(MoodleError) as exc:
        _plan("loud", [_item("Lab 2")])
    assert exc.value.code == "invalid_arguments"


# --- calendar target routing and state isolation -------------------------------------------------

def test_state_file_names(runtime):
    assert calendar_sync._state_path().name == "calendar-sync-state.json"
    assert calendar_sync._state_path("primary").name == "calendar-sync-state.json"
    custom = calendar_sync._state_path(CUSTOM_ID).name
    assert custom.startswith("calendar-sync-state-") and custom.endswith(".json")
    assert "@" not in custom and CUSTOM_ID.split("@")[0] not in custom
    assert custom != calendar_sync._state_path(OTHER_ID).name


def test_custom_target_never_reads_primary_state(runtime):
    primary_state = {"due:x": {"event_id": "old-primary-id", "fingerprint": "f"},
                     calendar_sync._TIMETABLE_META_KEY: {"term_end_date": "2099-01-01"}}
    calendar_sync._save_state(primary_state)
    assert calendar_sync._load_state() == primary_state
    assert calendar_sync._load_state(CUSTOM_ID) == {}
    calendar_sync._save_state({"due:y": {"event_id": "custom-id"}}, CUSTOM_ID)
    assert calendar_sync._load_state() == primary_state
    assert calendar_sync._load_state(CUSTOM_ID) == {"due:y": {"event_id": "custom-id"}}


def test_resolve_calendar_id(runtime):
    assert calendar_sync.resolve_calendar_id() == "primary"
    ego_runtime.save_user_preferences({"calendar": {"calendar_id": CUSTOM_ID}})
    assert calendar_sync.resolve_calendar_id() == CUSTOM_ID
    assert calendar_sync.resolve_calendar_id("primary") == "primary"
    assert calendar_sync.resolve_calendar_id(OTHER_ID) == OTHER_ID
    with pytest.raises(MoodleError) as exc:
        calendar_sync.resolve_calendar_id("bad id")
    assert exc.value.code == "invalid_arguments"


@pytest.fixture
def offline_sync(monkeypatch):
    seen = []
    monkeypatch.setattr(calendar_sync, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(calendar_sync, "load_pin", lambda: "pin")
    monkeypatch.setattr(calendar_sync, "collect_deadlines", lambda pin, now=None: ([_item("Lab 2")], {"discussions": []}, {}))
    monkeypatch.setattr(calendar_sync, "_announcement_dates", lambda pin, deep, now: {"notices": [], "week1_monday": None})
    monkeypatch.setattr(calendar_sync, "load_outlook_notices", lambda *a, **k: ([], []))
    monkeypatch.setattr(calendar_sync, "load_syllabus_notices", lambda *a, **k: ([], []))
    monkeypatch.setattr(calendar_sync, "merge_notices", lambda *a, **k: [])
    monkeypatch.setattr(calendar_sync, "write_gate", lambda snapshot, pin: None)

    def fake_existing(calendar_id, plan, state):
        seen.append((calendar_id, dict(state)))
        existing = calendar_sync._ExistingEvents()
        return existing, False
    monkeypatch.setattr(calendar_sync, "_existing_for_plan", fake_existing)
    return seen


def test_sync_preview_uses_saved_target_and_its_own_state(runtime, offline_sync):
    calendar_sync._save_state({"due:moodle:assign:Lab 2": {"event_id": "old-primary-id", "fingerprint": "f"}})
    ego_runtime.save_user_preferences({"calendar": {"calendar_id": CUSTOM_ID, "reminder_profile": "balanced"}})
    res = calendar_sync.sync_to_google_calendar(dry_run=True, now=NOW)
    assert res["calendar_id"] == CUSTOM_ID
    assert res["reminder_profile"] == "balanced"
    assert res["writes_performed"] == 0
    assert offline_sync == [(CUSTOM_ID, {})]


def test_sync_preview_explicit_override(runtime, offline_sync):
    ego_runtime.save_user_preferences({"calendar": {"calendar_id": CUSTOM_ID}})
    calendar_sync._save_state({"k": {"event_id": "primary-id"}})
    res = calendar_sync.sync_to_google_calendar(calendar_id="primary", dry_run=True, now=NOW)
    assert res["calendar_id"] == "primary"
    assert offline_sync == [("primary", {"k": {"event_id": "primary-id"}})]
    assert ego_runtime.saved_calendar_target() == CUSTOM_ID


def test_sync_rejects_invalid_explicit_id(runtime, offline_sync):
    with pytest.raises(MoodleError) as exc:
        calendar_sync.sync_to_google_calendar(calendar_id="bad id", dry_run=True, now=NOW)
    assert exc.value.code == "invalid_arguments"
    assert offline_sync == []


def test_scheduled_write_stays_behind_auto_write_consent_after_target_change(runtime, offline_sync, monkeypatch):
    _write_prefs(runtime, _authorized_prefs())
    configure.apply_calendar_preferences(calendar_id=CUSTOM_ID)
    monkeypatch.setenv("MMU_SCHEDULED_RUN", "1")
    with pytest.raises(calendar_sync.CalendarWriteBlocked) as exc:
        calendar_sync.sync_to_google_calendar(now=NOW)
    assert exc.value.payload["reason"] == "calendar_auto_write_not_authorized"
    assert offline_sync == []


def test_scheduled_write_refuses_override_target(runtime, offline_sync, monkeypatch):
    _write_prefs(runtime, _authorized_prefs())
    monkeypatch.setenv("MMU_SCHEDULED_RUN", "1")
    with pytest.raises(calendar_sync.CalendarWriteBlocked) as exc:
        calendar_sync.sync_to_google_calendar(calendar_id=OTHER_ID, now=NOW)
    assert exc.value.payload["reason"] == "calendar_target_not_authorized"
    assert offline_sync == []


def test_timetable_preview_uses_saved_target_without_primary_meta(runtime, monkeypatch):
    calendar_sync._save_state({calendar_sync._TIMETABLE_META_KEY: {"term_end_date": "2099-01-01"}})
    ego_runtime.save_user_preferences({"calendar": {"calendar_id": CUSTOM_ID}})
    monkeypatch.setattr(calendar_sync, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(calendar_sync, "load_pin", lambda: "pin")
    monkeypatch.setattr(calendar_sync, "load_clic_cache", lambda pin, now=None: {"class_schedule": {"records": []}})
    monkeypatch.setattr(calendar_sync, "_read_snapshot", lambda pin: {"courses": []})
    monkeypatch.setattr(calendar_sync, "configured_term_end_date", lambda: None)
    res = calendar_sync.sync_timetable_to_google_calendar(dry_run=True, now=NOW)
    assert res["calendar_id"] == CUSTOM_ID
    # The primary calendar's saved term end must not leak into the custom calendar.
    assert res["term_end_date"] != "2099-01-01"
    res = calendar_sync.sync_timetable_to_google_calendar(calendar_id="primary", dry_run=True, now=NOW)
    assert res["calendar_id"] == "primary"
    assert res["term_end_date"] == "2099-01-01"


def test_scheduled_timetable_sync_requires_auto_write_consent(runtime, monkeypatch):
    monkeypatch.setattr(calendar_sync, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(calendar_sync, "load_pin", lambda: "pin")
    monkeypatch.setattr(calendar_sync, "load_clic_cache", lambda pin, now=None: {"class_schedule": {"records": []}})
    monkeypatch.setattr(calendar_sync, "_read_snapshot", lambda pin: {"courses": []})
    monkeypatch.setattr(calendar_sync, "configured_term_end_date", lambda: None)
    monkeypatch.setattr(calendar_sync, "_gate_or_raise", lambda snapshot, pin: None)
    monkeypatch.setattr(calendar_sync, "_fetch_existing_mmu_events", lambda calendar_id: calendar_sync._ExistingEvents())
    monkeypatch.setattr(calendar_sync, "_save_state", lambda *args: pytest.fail("scheduled timetable must not save/write"))
    monkeypatch.setenv("MMU_SCHEDULED_RUN", "1")
    with pytest.raises(calendar_sync.CalendarWriteBlocked) as exc:
        calendar_sync.sync_timetable_to_google_calendar(now=1780000000)
    assert exc.value.payload["reason"] == "calendar_auto_write_not_authorized"
