"""Regression tests for GitHub Issues #6, #7, #8, #9 and Chinese website typography."""
import json
from datetime import date
from pathlib import Path

import pytest

from mmu_agent import announcement_parser, configure, ego_runtime, fast_check, gcal_oauth_config

REPO = Path(__file__).resolve().parents[1]


# --- Issue #6: start-browser visibility & packaged terminal warning ---

def test_launch_browser_surfaces_window_and_warns_in_packaged_terminals():
    src = (REPO / "scripts" / "launch-browser.ps1").read_text(encoding="utf-8")
    assert "--new-window" in src
    assert "-WindowStyle Normal" in src
    assert "Show-DedicatedBrowserWindow" in src
    assert "Test-PackagedTerminal" in src
    assert "window_visible" in src


# --- Issue #7: Two-tier lightweight HTTP-only fast check ---

def test_fast_check_skips_when_browser_not_running(monkeypatch):
    monkeypatch.setattr(fast_check, "is_cdp_reachable", lambda url: False)
    res = fast_check.run_fast_check()
    assert res["status"] == "skipped"
    assert res["reason"] == "browser_not_running"
    assert res["changed"] is False


def test_fast_check_baseline_unchanged_and_detects_new_announcement(monkeypatch):
    monkeypatch.setattr(fast_check, "is_cdp_reachable", lambda url: True)
    monkeypatch.setattr(fast_check, "load_pin", lambda: "42")
    monkeypatch.setattr(fast_check, "_read_snapshot", lambda pin: {"paused": False})

    state = {
        "discussions": [{"discussion": 101, "timemodified": 1700000000}],
        "events": [{"id": 501, "timesort": 1700500000}],
    }

    def fake_ajax(origin, fn, params, **kwargs):
        if fn == "core_calendar_get_action_events_by_timesort":
            return {"events": list(state["events"])}
        raise AssertionError(f"unexpected ajax call: {fn}")

    monkeypatch.setattr(fast_check, "call_moodle_ajax", fake_ajax)
    monkeypatch.setattr(fast_check, "_check_session", lambda *a: None)
    monkeypatch.setattr(fast_check, "_forum_rows", lambda *a: (
        [10], [[10, 20, d["discussion"], d["timemodified"]] for d in state["discussions"]], "test"))

    # First run establishes baseline without triggering full sync
    r1 = fast_check.run_fast_check()
    assert r1["status"] == "baseline"
    assert r1["changed"] is False

    # Second run with identical data is unchanged
    r2 = fast_check.run_fast_check()
    assert r2["status"] == "unchanged"
    assert r2["changed"] is False
    assert r2["new_discussions"] == 0
    assert r2["deadline_changes"] == 0

    # New lecturer announcement triggers changed=True
    state["discussions"].insert(0, {"discussion": 102, "timemodified": 1700003600})
    r3 = fast_check.run_fast_check()
    assert r3["status"] == "changed"
    assert r3["changed"] is True
    assert r3["new_discussions"] == 1
    assert fast_check.run_fast_check(dry_run=True)["changed"]
    fast_check.acknowledge("42", r3["receipt"])
    assert not fast_check.run_fast_check()["changed"]
    assert b"1700003600" not in (fast_check._private_directory() / "fast-check.bin").read_bytes()
    import pytest
    with pytest.raises(ValueError):
        fast_check._load_state("43")


def test_fast_check_returns_bounded_titles_only_after_verified_change(monkeypatch):
    monkeypatch.setattr(fast_check, "is_cdp_reachable", lambda url: True)
    monkeypatch.setattr(fast_check, "load_pin", lambda: "42")
    monkeypatch.setattr(fast_check, "_read_snapshot", lambda pin: {"paused": False})
    monkeypatch.setattr(fast_check, "_check_session", lambda *args: None)
    state = {"marker": "old", "events": [{"id": 1, "timesort": 10, "name": "Quiz is due"}]}
    monkeypatch.setattr(fast_check, "_forum_rows", lambda *args: (
        [10], [[10, 20, "30", state["marker"]]], "test", {"10:20:30": {"course": "ABC1234", "title": "<b>Notice</b>"}}))
    monkeypatch.setattr(fast_check, "call_moodle_ajax", lambda *args, **kwargs: {"events": state["events"]})

    assert fast_check.run_fast_check()["status"] == "baseline"
    state["marker"] = "new"
    state["events"] = [{"id": 1, "timesort": 20, "name": "Quiz is due", "course": {"shortname": "ABC1234"}}]
    result = fast_check.run_fast_check()
    assert result["changes"] == [
        {"kind": "announcement", "change": "updated", "course": "ABC1234", "title": "Notice"},
        {"kind": "deadline", "change": "updated", "course": "ABC1234", "title": "Quiz"},
    ]
    retry = fast_check.run_fast_check()
    assert retry["changed"]  # a failed toast leaves the change pending
    fast_check.acknowledge("42", retry["receipt"])
    assert not fast_check.run_fast_check()["changed"]
    assert "Notice" not in json.dumps(fast_check._load_state("42"))


def test_configure_toggles_fast_check():
    assert ego_runtime.is_module_enabled("fast_check") is False
    res_on = configure.apply_module_change("fast_check", True, sync_schedule=False)
    assert res_on["status"] == "ok"
    assert ego_runtime.is_module_enabled("fast_check") is True
    res_off = configure.apply_module_change("fast_check", False, sync_schedule=False)
    assert res_off["status"] == "ok"
    assert ego_runtime.is_module_enabled("fast_check") is False


# --- Issue #8: Opt-in Google Calendar auto-sync ---

def test_configure_toggles_calendar_auto_write():
    assert ego_runtime.is_module_enabled("calendar_auto_write") is False
    with pytest.raises(configure.MoodleError, match="review"):
        configure.apply_module_change("calendar.auto_write", True, sync_schedule=False)
    ego_runtime.save_user_preferences({"calendar": {"connected": True, "manual_write_confirmed": True}})
    res_on = configure.apply_module_change("calendar.auto_write", True, sync_schedule=False)
    assert res_on["status"] == "ok"
    prefs = ego_runtime.load_user_preferences()
    assert prefs["calendar"]["enabled"] is True
    assert prefs["calendar"]["auto_write_authorized"] is True
    assert prefs["calendar_sync"] is True
    assert ego_runtime.is_module_enabled("calendar_auto_write") is True

    res_off = configure.apply_module_change("calendar.auto_write", False, sync_schedule=False)
    assert res_off["status"] == "ok"
    prefs2 = ego_runtime.load_user_preferences()
    assert prefs2["calendar"]["enabled"] is True
    assert prefs2["calendar"]["auto_write_authorized"] is False
    assert prefs2["calendar_sync"] is False


# --- Issue #9: npm.cmd compatibility, offline pytest isolation, and Week-N date resolution ---

def test_offline_pytest_isolates_bundled_gcal_secrets():
    source, cid, secret = gcal_oauth_config.credentials()
    assert source == "none"
    assert cid is None
    assert secret is None


def test_npm_cmd_used_in_windows_setup_and_errors():
    for rel in (
        "scripts/setup.ps1",
        "mmu_agent/account_enroll.py",
        "mmu_agent/clic_sync.py",
        "mmu_agent/doctor.py",
        "mmu_agent/outlook_sync.py",
        "mmu_agent/teams_sync.py",
        "README.md",
        "docs/wiki/Installation.md",
    ):
        text = (REPO / rel).read_text(encoding="utf-8")
        assert "npm install --omit=dev" not in text, f"Found bare 'npm install' in {rel}"
        assert "npm.cmd install --omit=dev" in text, f"Expected 'npm.cmd install --omit=dev' in {rel}"


def test_week_n_title_resolution_from_clic_timetable():
    clic_data = {
        "class_schedule": {
            "term": "2630 - Trimester Nov 2026",
            "records": [
                {"day": "Tuesday", "date_label": "Tuesday, November 10", "course_code": "CDS6224"},
            ],
        }
    }
    discussions = [
        {
            "discussion_id": 77,
            "course_id": 10,
            "course_name": "CDS6224 Software Design",
            "title": "Quiz 1: Week 6 - Tutorial Class",
            "body_markdown": "Please bring your laptop for Quiz 1 during tutorial class.",
            "created_at": 1794300000,
        }
    ]
    parsed = announcement_parser.extract_announcement_notices(discussions, config={}, clic_data=clic_data)
    assert parsed["week1_monday"] == "2026-11-09"
    assert len(parsed["undated"]) == 0
    assert len(parsed["notices"]) == 1
    assert parsed["notices"][0]["week_num"] == 6
    assert parsed["notices"][0]["review_required"] and parsed["week1_estimated"]
    assert parsed["notices"][0]["event_date"] == date(2026, 12, 14).isoformat()


def test_week1_inferred_from_term_week1_map():
    clic_data = {"attendance": {"term": "2630 - Trimester Nov 2026"}}
    wk1 = announcement_parser.infer_week1_monday([], config={"term_week1_map": {"2630": "2026-11-09"}}, clic_data=clic_data)
    assert wk1 == date(2026, 11, 9)


# --- Website Chinese Typography ---

def test_website_loads_noto_serif_sc_and_zh_typography_rules():
    html = (REPO / "docs" / "index.html").read_text(encoding="utf-8")
    css = (REPO / "docs" / "site.css").read_text(encoding="utf-8")
    assert "Noto+Serif+SC" in html
    assert '"Noto Serif SC"' in css
    assert 'html[lang^="zh"]' in css
    assert "font-size-adjust: from-font" in css


def test_fast_listing_is_session_bound_and_detects_edits():
    source = """<body id="page-mod-forum-view"><a href="/login/logout.php?sesskey=fake">out</a>
    <main id="region-main"><table><tr><td><a href="/mod/forum/discuss.php?d=5">Class notice</a>
    <a href="https://other.invalid/mod/forum/discuss.php?d=8">Other</a></td>
    <td data-timestamp="100"></td></tr></table></main></body>"""
    baseline = fast_check._listing(source, "fake")
    assert list(baseline) == ["5"]
    assert baseline != fast_check._listing(source.replace("100", "101"), "fake")
    with pytest.raises(fast_check.MoodleError, match="session"):
        fast_check._listing(source, "wrong")


def test_fast_listing_hashes_forum_intro_and_detects_changes():
    source = """<body id="page-mod-forum-view"><a href="/login/logout.php?sesskey=fake">out</a>
    <main id="region-main"><div id="intro"><p>Date: 22nd December 2026</p></div></main></body>"""
    baseline = fast_check._listing(source, "fake")
    assert list(baseline) == ["intro"]
    changed = fast_check._listing(source.replace("22nd", "23rd"), "fake")
    assert changed["intro"] != baseline["intro"]
    class_desc = source.replace('id="intro"', 'class="box activity-description"')
    assert fast_check._listing(class_desc, "fake")["intro"] == baseline["intro"]


def test_auto_write_invalid_preferences_do_not_authorize(monkeypatch):
    for invalid in (False, "true", None):
        path = ego_runtime.runtime_dir() / "user-preferences.json"
        path.write_text(json.dumps({"version": 2, "calendar": {
            "enabled": True, "auto_write_authorized": True, "manual_write_confirmed": invalid,
        }}))
        assert not ego_runtime.is_module_enabled("calendar_auto_write")


def test_calendar_review_halts_before_confirmation(monkeypatch):
    from mmu_agent import calendar_sync as cal
    calls = []
    def preview(**kwargs):
        calls.append(kwargs["dry_run"])
        return {"review_required": True, "remote_comparison": {"status": "ok"}}
    monkeypatch.setattr(cal, "sync_to_google_calendar", preview)
    with pytest.raises(cal.CalendarWriteBlocked):
        cal._interactive_calendar_sync("primary")
    assert calls == [True]
    assert not ego_runtime.load_user_preferences()["calendar"]["manual_write_confirmed"]


@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh"])
def test_packaged_terminal_guidance(shell, tmp_path):
    import shutil
    import subprocess
    import os
    if not shutil.which(shell):
        pytest.skip("missing shell")
    script = (REPO / "scripts/launch-browser.ps1").read_text(encoding="utf-8-sig")
    script = script[:script.index("$existing = Test-CdpReady")] + """
function Test-CdpReady { @{ Browser='Chrome/Test' } }
function Get-CdpTargets { @(
  @{type='page';url='https://ebwise.mmu.edu.my/'},
  @{type='page';url='https://outlook.office.com/mail/'},
  @{type='page';url='https://teams.cloud.microsoft/'}
) }
function Get-Process { throw 'Must not activate unrelated windows' }
""" + script[script.index("$existing = Test-CdpReady"):]
    stub = tmp_path / "launcher.ps1"
    stub.write_text(script, encoding="utf-8-sig")
    result = subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(stub)],
                            capture_output=True, timeout=20, check=True, env={**os.environ, "TERM_PROGRAM":"Antigravity"})
    data = json.loads(result.stdout)
    assert not data["window_visible"] and "normal Windows PowerShell" in data["hint"]
