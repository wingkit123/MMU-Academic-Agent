"""Windows reliability: atomic writes, CLI output/exit codes, calendar partial failures, doctor."""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

import pytest

from mmu_agent import calendar_sync, doctor, local_fs, snapshot_store
from mmu_agent.snapshot_codec import empty_snapshot

MYT = timezone(timedelta(hours=8))


def _winerror17(*args, **kwargs):
    error = OSError(18, "The system cannot move the file to a different disk drive")
    error.winerror = 17
    raise error


def test_atomic_replace_maps_winerror_17_to_actionable_error(monkeypatch, tmp_path):
    source, target = tmp_path / "a", tmp_path / "b"
    source.write_text("new"); target.write_text("old")
    monkeypatch.setattr(local_fs.os, "replace", _winerror17)
    with pytest.raises(local_fs.AppDataRedirectedError) as caught:
        local_fs.atomic_replace(source, target)
    assert caught.value.code == "app_data_redirected"
    assert target.read_text() == "old"
    assert local_fs.failure(caught.value)["hint"] == local_fs.REDIRECT_HINT




def test_old_snapshot_survives_failed_replace_in_same_folder(monkeypatch, isolated_app_data):
    now = int(time.time())
    first = empty_snapshot("42", attempted_at=now)
    first.update(synced_at=now, last_error=None, courses=[{"id": 1, "name": "kept course"}],
                 coverage={"courses": "moodle_timeline_all_exhausted", "events": "moodle_action_events_window_only",
                           "assignments": "visible_course_module_metadata_only", "materials": "visible_course_module_metadata_only",
                           "announcements": "unsupported", "documents": "not_downloaded"},
                 window={"from": now, "to": now + 86400})
    snapshot_store._write_snapshot(first, "42")
    folder = isolated_app_data / "MMU-Academic-Agent" / "snapshots"
    before = sorted(p.name for p in folder.iterdir())
    real_replace = os.replace
    monkeypatch.setattr(local_fs.os, "replace", _winerror17)
    with pytest.raises(local_fs.AppDataRedirectedError):
        snapshot_store._write_snapshot(dict(first, courses=[{"id": 2, "name": "lost course"}]), "42")
    monkeypatch.setattr(local_fs.os, "replace", real_replace)
    assert snapshot_store._read_snapshot("42")["courses"] == [{"id": 1, "name": "kept course"}]
    assert sorted(p.name for p in folder.iterdir()) == before  # no stray temp file left behind


def test_error_code_never_leaks_message_text():
    assert local_fs.error_code(ValueError("snapshot_busy")) == "snapshot_busy"
    assert local_fs.error_code(ValueError("C:\\Users\\someone\\secret path")) == "unexpected_error"
    assert local_fs.error_code(PermissionError(13, "denied", "C:\\x")) == "os_error_13"


def test_emit_is_ascii_json_that_round_trips(capsys):
    local_fs.emit({"summary": "\u4f5c\u4e1a \U0001f4da due"})
    out = capsys.readouterr().out
    assert out.isascii()
    assert json.loads(out)["summary"] == "\u4f5c\u4e1a \U0001f4da due"


@pytest.mark.parametrize("module,args", [
    ("mmu_agent.clic_sync", ["sync"]),
    ("mmu_agent.calendar_sync", ["sync"]),
    ("mmu_agent.deep_sync", []),
    ("mmu_agent.outlook_sync", ["sync"]),
    ("mmu_agent.ics_export", ["--dry-run"]),
])
def test_cli_failures_print_one_json_line_and_exit_nonzero(tmp_path, module, args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("MMU_")}
    env["LOCALAPPDATA"] = str(tmp_path)
    proc = subprocess.run([sys.executable, "-I", "-m", module, *args], capture_output=True, text=True,
                          env=env, timeout=120, encoding="ascii", errors="strict")
    assert proc.returncode != 0
    assert "Traceback" not in proc.stderr
    payload = json.loads(proc.stdout.strip().splitlines()[-1])
    assert payload["status"] == "unavailable" and payload["error"]


def _calendar_fixture(monkeypatch, tmp_path, fake_gcal):
    monkeypatch.setenv("MMU_BACKEND", "snapshot")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    now = int(datetime(2026, 12, 5, 10, 0, tzinfo=MYT).timestamp())
    due = int(datetime(2026, 12, 10, 23, 59, tzinfo=MYT).timestamp())
    monkeypatch.setattr(calendar_sync, "_state_path", lambda: tmp_path / "calendar-sync-state.json")
    monkeypatch.setattr(calendar_sync, "load_pin", lambda: "42")
    monkeypatch.setattr(calendar_sync, "collect_deadlines", lambda pin, now=None: ([{
        "source_id": "moodle:assign:cm:10", "course_id": 1, "course_name": "CDS6224-SDA", "title": "Assignment 1",
        "module": "assign", "due_epoch": due, "source_url": "https://ebwise.mmu.edu.my/mod/assign/view.php?id=10",
        "submission_status": None, "description": "", "attachments": [],
    }], {"activities": [], "discussions": [], "forums": []}, {"synced_at": now}))
    monkeypatch.setattr(calendar_sync, "_run_gcal", fake_gcal)
    return now


class FakeCalendar:
    def __init__(self, fail_on_create=None):
        self.events, self.writes, self.fail_on_create = {}, [], fail_on_create

    def __call__(self, args):
        if args[:2] == ["readonly", "search"]:
            return json.dumps(list(self.events.values()))
        self.writes.append(args[:2])
        if args[:2] == ["mutate", "create"]:
            if self.fail_on_create and len(self.events) + 1 == self.fail_on_create:
                raise calendar_sync.MoodleError("gcalendar_timeout", "timeout")
            ev_id = f"gcal_{len(self.events) + 1}"
            self.events[ev_id] = {"id": ev_id, "summary": args[args.index("--summary") + 1],
                                  "description": args[args.index("--description") + 1]}
            return json.dumps(self.events[ev_id])
        if args[:2] == ["mutate", "update"]:
            return ""
        raise AssertionError(args)


def test_preview_reads_but_never_writes(monkeypatch, tmp_path):
    cal = FakeCalendar()
    now = _calendar_fixture(monkeypatch, tmp_path, cal)
    preview = calendar_sync.sync_to_google_calendar(now=now, dry_run=True)
    assert cal.writes == [] and preview["writes_performed"] == 0
    assert preview["remote_comparison"]["would_create"] == preview["planned_events"] > 0
    calendar_sync.sync_to_google_calendar(now=now)
    again = calendar_sync.sync_to_google_calendar(now=now, dry_run=True)
    assert again["remote_comparison"]["would_skip"] == again["planned_events"]


def test_state_save_failure_reports_events_may_exist_and_retry_does_not_duplicate(monkeypatch, tmp_path):
    cal = FakeCalendar()
    now = _calendar_fixture(monkeypatch, tmp_path, cal)
    real_save = calendar_sync._save_state
    def broken_save(state):
        raise local_fs.AppDataRedirectedError()
    monkeypatch.setattr(calendar_sync, "_save_state", broken_save)
    with pytest.raises(calendar_sync.CalendarWriteIncomplete) as caught:
        calendar_sync.sync_to_google_calendar(now=now)
    payload = caught.value.payload
    assert payload["status"] == "partial_failure" and payload["failed_stage"] == "state-save"
    assert payload["error"] == "app_data_redirected" and payload["events_may_exist_in_calendar"] is True
    created = len(cal.events)
    monkeypatch.setattr(calendar_sync, "_save_state", real_save)
    retry = calendar_sync.sync_to_google_calendar(now=now)
    assert retry["created_count"] == 0 and len(cal.events) == created  # matched by MMU-SYNC-KEY


def test_remote_write_failure_keeps_ids_written_so_far(monkeypatch, tmp_path):
    cal = FakeCalendar(fail_on_create=2)
    now = _calendar_fixture(monkeypatch, tmp_path, cal)
    with pytest.raises(calendar_sync.CalendarWriteIncomplete) as caught:
        calendar_sync.sync_to_google_calendar(now=now)
    assert caught.value.payload["failed_stage"] == "calendar-write"
    assert caught.value.payload["created_count"] == 1
    assert caught.value.payload["detail"]
    assert len(json.loads((tmp_path / "calendar-sync-state.json").read_text(encoding="utf-8"))) == 1


def test_unreadable_search_output_fails_instead_of_duplicating(monkeypatch):
    monkeypatch.setattr(calendar_sync, "_run_gcal", lambda args: "not json")
    with pytest.raises(calendar_sync.MoodleError, match="search"):
        calendar_sync._fetch_existing_mmu_events()


def test_doctor_counts_tabs_per_site_without_urls():
    targets = [
        {"type": "page", "url": "https://ebwise.mmu.edu.my/my/", "title": "secret"},
        {"type": "page", "url": "https://ebwise.mmu.edu.my/course/view.php?id=1"},
        {"type": "page", "url": "https://clic.mmu.edu.my/psp/csprd/"},
        {"type": "service_worker", "url": "https://clic.mmu.edu.my/sw.js"},
        {"type": "page", "url": "https://ebwise.mmu.edu.my.evil.example/"},
    ]
    assert doctor.count_site_tabs(targets) == {"ebwise": 2, "clic": 1, "outlook": 0, "teams": 0}


def test_doctor_report_never_contains_the_account_id(monkeypatch):
    monkeypatch.setattr("mmu_agent.account_identity.load_pin", lambda: "7654321")
    monkeypatch.setattr("mmu_agent.sync_status.status", lambda: {})
    report = doctor.run("http://127.0.0.1:1")
    text = json.dumps(report)
    assert "7654321" not in text
    assert report["status"] in {"ready", "action_needed", "blocked"}
    assert {c["name"] for c in report["checks"]} >= {"python", "node", "app_data", "dpapi", "account", "snapshot"}


@pytest.mark.parametrize("snapshot,reason", [
    ({"synced_at": 1, "paused": True}, "snapshot_paused"),
    ({"synced_at": 1, "last_error": "login_required"}, "last_refresh_failed_auth"),
    ({"synced_at": 1, "last_error": "account_mismatch"}, "last_refresh_failed_auth"),
    ({"synced_at": 1, "account_id": "999"}, "account_mismatch"),
    ({"synced_at": 0}, "snapshot_never_synced"),
    ({"synced_at": 1, "last_error": "rate_limited", "account_id": "42"}, None),
])
def test_write_gate_blocks_degraded_cache(snapshot, reason):
    assert calendar_sync.write_gate(snapshot, "42") == reason


def test_blocked_gate_writes_nothing_but_preview_still_works(monkeypatch, tmp_path):
    cal = FakeCalendar()
    now = _calendar_fixture(monkeypatch, tmp_path, cal)
    original = calendar_sync.collect_deadlines
    monkeypatch.setattr(calendar_sync, "collect_deadlines", lambda pin, now=None: (
        lambda r: (r[0], r[1], {"synced_at": now, "last_error": "login_required"}))(original(pin, now=now)))
    with pytest.raises(calendar_sync.CalendarWriteBlocked) as caught:
        calendar_sync.sync_to_google_calendar(now=now)
    assert caught.value.payload["reason"] == "last_refresh_failed_auth"
    assert caught.value.payload["writes_performed"] == 0 and cal.writes == []
    preview = calendar_sync.sync_to_google_calendar(now=now, dry_run=True)
    assert preview["write_gate"]["status"] == "blocked" and cal.writes == []


def test_truncated_search_reuses_saved_event_ids_instead_of_duplicating(monkeypatch, tmp_path):
    cal = FakeCalendar()
    now = _calendar_fixture(monkeypatch, tmp_path, cal)
    calendar_sync.sync_to_google_calendar(now=now)
    created = len(cal.events)
    monkeypatch.setattr(calendar_sync, "SEARCH_LIMIT", 1)

    def hide_all_but_one(args):
        if args[:2] == ["readonly", "search"]:
            return json.dumps(list(cal.events.values())[:1])
        return cal(args)
    monkeypatch.setattr(calendar_sync, "_run_gcal", hide_all_but_one)
    result = calendar_sync.sync_to_google_calendar(now=now)
    assert result["remote_search_truncated"] is True
    assert result["created_count"] == 0 and len(cal.events) == created


@pytest.mark.parametrize("error_code", ["gcalendar_error", "gcalendar_timeout"])
def test_saved_event_id_with_unverified_failure_is_not_recreated(monkeypatch, tmp_path, error_code):
    cal = FakeCalendar()
    now = _calendar_fixture(monkeypatch, tmp_path, cal)
    calendar_sync.sync_to_google_calendar(now=now)
    monkeypatch.setattr(calendar_sync, "SEARCH_LIMIT", 1)
    state = json.loads((tmp_path / "calendar-sync-state.json").read_text(encoding="utf-8"))
    for entry in state.values():
        entry["fingerprint"] = "changed"
    (tmp_path / "calendar-sync-state.json").write_text(json.dumps(state), encoding="utf-8")

    def gone(args):
        if args[:2] == ["readonly", "search"]:
            return json.dumps([{"id": "x", "description": "[MMU-SYNC-KEY: other]"}])
        if args[:2] == ["mutate", "update"] and args[2] in cal.events:
            raise calendar_sync.MoodleError(error_code, "unverified failure")
        return cal(args)
    monkeypatch.setattr(calendar_sync, "_run_gcal", gone)
    before = len(cal.events)
    with pytest.raises(calendar_sync.CalendarWriteIncomplete):
        calendar_sync.sync_to_google_calendar(now=now)
    assert len(cal.events) == before


@pytest.mark.parametrize("response", ["", "null", '{"error":"rate limited"}', "{}", "not json"])
def test_invalid_calendar_search_fails_closed(monkeypatch, response):
    monkeypatch.setattr(calendar_sync, "_run_gcal", lambda args: response)
    with pytest.raises(calendar_sync.MoodleError) as error:
        calendar_sync._fetch_existing_mmu_events()
    assert error.value.code == "gcalendar_invalid_response"


def test_truncated_search_without_saved_ids_never_creates(monkeypatch, tmp_path):
    cal = FakeCalendar()
    now = _calendar_fixture(monkeypatch, tmp_path, cal)
    calendar_sync.sync_to_google_calendar(now=now)
    (tmp_path / "calendar-sync-state.json").unlink()
    monkeypatch.setattr(calendar_sync, "SEARCH_LIMIT", 1)
    monkeypatch.setattr(calendar_sync, "_run_gcal", lambda args:
                        json.dumps(list(cal.events.values())[:1]) if args[:2] == ["readonly", "search"] else cal(args))
    before = len(cal.events)
    with pytest.raises(calendar_sync.MoodleError) as error:
        calendar_sync.sync_to_google_calendar(now=now)
    assert error.value.code == "gcalendar_search_incomplete"
    assert len(cal.events) == before


def test_duplicate_remote_sync_keys_fail_closed(monkeypatch):
    rows = [{"id": value, "description": "[MMU-SYNC-KEY: same]"} for value in ("one", "two")]
    monkeypatch.setattr(calendar_sync, "_run_gcal", lambda args: json.dumps(rows))
    with pytest.raises(calendar_sync.MoodleError) as error:
        calendar_sync._fetch_existing_mmu_events()
    assert error.value.code == "gcalendar_duplicate_key"


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ('x" & whoami', "x＂ ＆ whoami"),
        ("x|whoami", "x｜whoami"),
        ("x^y", "x＾y"),
        ("x!y", "x！y"),
        ("x>file", "x＞file"),
        ("x<file", "x＜file"),
    ],
)
def test_windows_command_shim_softens_shell_metacharacters(payload, expected):
    assert calendar_sync._sanitize_for_cmd_shim(["--summary", payload]) == ["--summary", expected]


def test_find_gcalendar_resolves_exe_from_plugin_cmd(monkeypatch, tmp_path):
    app_data = tmp_path / "app"
    exe = app_data / "plugin_data" / "gcalendar" / "bin" / "gcalendar-123.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    plugin_cmd = tmp_path / "gcalendar.cmd"
    plugin_cmd.write_text('@echo off\nset "CLI_VERSION=123"\n', encoding="utf-8")

    monkeypatch.setenv("ANTIGRAVITY_APP_DATA_DIR", str(app_data))
    monkeypatch.setattr(calendar_sync.shutil, "which", lambda name: str(plugin_cmd))
    assert calendar_sync._find_gcalendar() == [str(exe)]


def test_find_gcalendar_resolves_exe_through_wrapper_cmd(monkeypatch, tmp_path):
    home = tmp_path / "home"
    exe = home / ".gemini" / "antigravity" / "plugin_data" / "gcalendar" / "bin" / "gcalendar-456.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    plugin_cmd = tmp_path / "plugin" / "gcalendar.cmd"
    plugin_cmd.parent.mkdir(parents=True)
    plugin_cmd.write_text('@echo off\nset "CLI_VERSION=456"\n', encoding="utf-8")
    wrapper_cmd = tmp_path / "wrapper" / "gcalendar.cmd"
    wrapper_cmd.parent.mkdir(parents=True)
    wrapper_cmd.write_text(f'@echo off\ncall "{plugin_cmd}" %*\n', encoding="utf-8")

    monkeypatch.delenv("ANTIGRAVITY_APP_DATA_DIR", raising=False)
    monkeypatch.setattr(calendar_sync.Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(calendar_sync.shutil, "which", lambda name: str(wrapper_cmd))
    assert calendar_sync._find_gcalendar() == [str(exe)]


def test_run_gcal_passes_metacharacters_verbatim_for_resolved_exe(monkeypatch, tmp_path):
    app_data = tmp_path / "app"
    exe = app_data / "plugin_data" / "gcalendar" / "bin" / "gcalendar-123.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    plugin_cmd = tmp_path / "gcalendar.cmd"
    plugin_cmd.write_text('@echo off\nset "CLI_VERSION=123"\n', encoding="utf-8")

    monkeypatch.setenv("ANTIGRAVITY_APP_DATA_DIR", str(app_data))
    monkeypatch.setattr(calendar_sync.shutil, "which", lambda name: str(plugin_cmd))
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return type("Proc", (), {"returncode": 0, "stdout": "[]", "stderr": ""})()

    monkeypatch.setattr(calendar_sync.subprocess, "run", fake_run)
    calendar_sync._run_gcal(["mutate", "create", "--summary", "Research & Ethics!"])
    assert captured["cmd"] == [str(exe), "mutate", "create", "--summary", "Research & Ethics!"]


def test_run_gcal_falls_back_to_sanitized_cmd_when_exe_missing(monkeypatch, tmp_path):
    plugin_cmd = tmp_path / "gcalendar.cmd"
    plugin_cmd.write_text('@echo off\nset "CLI_VERSION=999"\n', encoding="utf-8")

    monkeypatch.setenv("ANTIGRAVITY_APP_DATA_DIR", str(tmp_path / "missing_app"))
    monkeypatch.setattr(calendar_sync.shutil, "which", lambda name: str(plugin_cmd))
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return type("Proc", (), {"returncode": 0, "stdout": "[]", "stderr": ""})()

    monkeypatch.setattr(calendar_sync.subprocess, "run", fake_run)
    calendar_sync._run_gcal(["mutate", "create", "--summary", "Research & Ethics!"])
    assert captured["cmd"] == [str(plugin_cmd), "mutate", "create", "--summary", "Research ＆ Ethics！"]


def test_unrelated_assessment_does_not_match_on_generic_word_or_number():
    notice = {"category": "assessment", "course_id": 1, "title": "Quiz 1", "start_epoch": 100000}
    item = {"course_id": 1, "title": "Lab 1 submission", "due_epoch": 100000}
    assert not calendar_sync._notice_overlaps_deadline(notice, [item])


def test_changed_timetable_series_is_not_reported_as_updated(monkeypatch):
    monkeypatch.setattr(calendar_sync, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(calendar_sync, "load_pin", lambda: "42")
    monkeypatch.setattr(calendar_sync, "load_clic_cache", lambda pin, now=None: {})
    monkeypatch.setattr(calendar_sync, "_read_snapshot", lambda pin: {"synced_at": 1})
    monkeypatch.setattr(calendar_sync, "build_timetable_plan", lambda *args, **kwargs: [{"sync_key": "class:1", "fingerprint": "new"}])
    monkeypatch.setattr(calendar_sync, "_load_state", lambda: {"class:1": {"event_id": "event", "fingerprint": "old"}})
    monkeypatch.setattr(calendar_sync, "_existing_for_plan", lambda *args: ({"class:1": {"id": "event"}}, False))
    monkeypatch.setattr(calendar_sync, "_save_state", lambda state: None)
    writes = []
    monkeypatch.setattr(calendar_sync, "_run_gcal", lambda args: writes.append(args))
    with pytest.raises(calendar_sync.CalendarWriteBlocked) as error:
        calendar_sync.sync_timetable_to_google_calendar(now=1780000000)
    assert error.value.payload["error"] == "timetable_update_requires_review"
    assert error.value.payload["writes_performed"] == 0
    assert "-AcceptTimetable" in error.value.payload["hint"]
    assert not writes


def test_ambiguous_correction_is_blocked_and_visible_in_preview(monkeypatch):
    monkeypatch.setattr(calendar_sync, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(calendar_sync, "load_pin", lambda: "42")
    monkeypatch.setattr(calendar_sync, "collect_deadlines", lambda pin, now=None: ([], {"discussions": []}, {"synced_at": 1}))
    monkeypatch.setattr(calendar_sync, "extract_announcement_notices", lambda *args: {
        "week1_monday": None, "notices": [{"review_required": True}], "undated": []})
    monkeypatch.setattr(calendar_sync, "load_syllabus_notices", lambda *args, **kwargs: ([], []))
    monkeypatch.setattr(calendar_sync, "merge_notices", lambda notices, rows, **kwargs: notices)
    monkeypatch.setattr(calendar_sync, "build_calendar_plan", lambda *args, **kwargs: [])
    monkeypatch.setattr(calendar_sync, "_load_state", lambda: {})
    monkeypatch.setattr(calendar_sync, "_existing_for_plan", lambda *args: ({}, False))
    preview = calendar_sync.sync_to_google_calendar(dry_run=True)
    assert preview["write_gate"]["reason"] == "ambiguous_correction"
    with pytest.raises(calendar_sync.CalendarWriteBlocked) as error:
        calendar_sync.sync_to_google_calendar()
    assert error.value.payload["writes_performed"] == 0


def test_create_without_returned_id_is_partial_failure(monkeypatch, tmp_path):
    cal = FakeCalendar()
    now = _calendar_fixture(monkeypatch, tmp_path, cal)
    def incomplete(args):
        if args[:2] == ["mutate", "create"]:
            cal(args)
            return "{}"
        return cal(args)
    monkeypatch.setattr(calendar_sync, "_run_gcal", incomplete)
    with pytest.raises(calendar_sync.CalendarWriteIncomplete) as error:
        calendar_sync.sync_to_google_calendar(now=now)
    assert error.value.payload["events_may_exist_in_calendar"] is True
    assert len(cal.events) == 1


def test_pdf_extractor_timeout_and_invalid_payload_are_structured(monkeypatch, tmp_path):
    from mmu_agent import syllabus_calendar as syllabus
    path = tmp_path / "fixture.pdf"
    path.write_bytes(b"%PDF-fixture")
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("extract", 60)
    monkeypatch.setattr(syllabus.subprocess, "run", timeout)
    with pytest.raises(calendar_sync.MoodleError) as error:
        syllabus._read_pdf_text(path)
    assert error.value.code == "pdf_timeout"
    monkeypatch.setattr(syllabus.subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess([], 0, stdout=b"[]"))
    with pytest.raises(calendar_sync.MoodleError) as error:
        syllabus._read_pdf_text(path)
    assert error.value.code == "invalid_pdf"
