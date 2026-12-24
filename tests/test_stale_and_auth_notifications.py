"""Stale snapshot vs. confirmed auth/browser errors in background sync, passive CLiC tab check, doctor.

The scheduled-sync tests run a copy of scripts/scheduled-sync.ps1 inside tmp_path with a fake
agent.ps1 and three stubbed functions (Show-WindowsToastXml, Test-ToastProtocolRegistered,
Invoke-ClicTabStateStep), so no browser, CDP endpoint, network, registry, real runtime data or real
Windows notification is touched. LOCALAPPDATA points at tmp_path for the child process only.
"""
import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from mmu_agent import clic_tab_state, doctor
from mmu_agent.doctor import OK, WARN, evaluate_snapshot_health

REPO = Path(__file__).resolve().parents[1]
PWSH = shutil.which("pwsh") or shutil.which("powershell")
needs_pwsh = pytest.mark.skipif(not PWSH, reason="PowerShell not available")

# Fictional fixture URLs; nothing is fetched.
CLIC_EXPIRED_URL = "https://clic.mmu.edu.my/psp/csprd/EMPLOYEE/SA/?cmd=expire"
CLIC_OK_URL = "https://clic.mmu.edu.my/psc/csprd/EMPLOYEE/SA/c/NUI_FRAMEWORK.PT_LANDINGPAGE.GBL"

_FAKE_AGENT = r"""
$action = [string]$args[0]
Add-Content -LiteralPath $env:FAKE_AGENT_CALLS -Value $action -Encoding UTF8
if ($action -eq 'fast-check' -and $args -contains '-FastReceipt') {
  Write-Output '{"status":"acknowledged"}'
  exit 0
}
$file = Join-Path $env:FAKE_AGENT_DIR "$action.json"
if (Test-Path -LiteralPath $file -PathType Leaf) {
  $spec = Get-Content -LiteralPath $file -Raw -Encoding UTF8 | ConvertFrom-Json
  if ($spec.results -and $spec.results.Count -gt 0) {
    $indexFile = Join-Path $env:FAKE_AGENT_DIR "$action.index"
    $index = 0
    if (Test-Path -LiteralPath $indexFile -PathType Leaf) { try { $index = [int](Get-Content -LiteralPath $indexFile -Raw) } catch {} }
    $result = $spec.results[[Math]::Min($index, $spec.results.Count - 1)]
    Set-Content -LiteralPath $indexFile -Value ($index + 1) -Encoding ASCII -NoNewline
    if ($null -ne $result.raw) { Write-Output ([string]$result.raw) } else { Write-Output ($result.out | ConvertTo-Json -Compress -Depth 5) }
    exit [int]$result.exit
  }
  if ($null -ne $spec.raw) { Write-Output ([string]$spec.raw) } else { Write-Output ($spec.out | ConvertTo-Json -Compress -Depth 5) }
  exit [int]$spec.exit
}
Write-Output '{"status":"ok"}'
exit 0
"""

_STUBS = {
    "Show-WindowsToastXml": r"""function Show-WindowsToastXml {
  param([string]$ToastXml, [string]$Tag = '', [string]$Group = '', [int]$ExpireMinutes = 0)
  if ($env:FAKE_TOAST_FAIL -eq '1') { throw [InvalidOperationException]::new('fake toast failure') }
  Add-Content -LiteralPath $env:FAKE_TOAST_SINK -Value $ToastXml -Encoding UTF8
  if ($Tag) { Add-Content -LiteralPath "$env:FAKE_TOAST_SINK.meta" -Value "$Tag|$Group|$ExpireMinutes" -Encoding UTF8 }
}""",
    "Remove-WindowsToast": r"""function Remove-WindowsToast {
  param([string]$Key, [string]$Group = '')
  Add-Content -LiteralPath "$env:FAKE_TOAST_SINK.removed" -Value "$Key|$Group" -Encoding UTF8
}""",
    "Test-ToastProtocolRegistered": r"""function Test-ToastProtocolRegistered {
  return ($env:FAKE_PROTOCOL_REGISTERED -eq '1')
}""",
    "Invoke-ClicTabStateStep": r"""function Invoke-ClicTabStateStep {
  Add-Content -LiteralPath $env:FAKE_AGENT_CALLS -Value 'clic-tab-state' -Encoding UTF8
  if ($env:FAKE_CLIC_TAB_STATE) { return $env:FAKE_CLIC_TAB_STATE }
  return 'absent'
}""",
    "Test-DedicatedBrowserListener": r"""function Test-DedicatedBrowserListener {
  return ($env:FAKE_SSO_LISTENER -eq '1')
}""",
    "Invoke-EbwiseSsoStep": r"""function Invoke-EbwiseSsoStep {
  Add-Content -LiteralPath $env:FAKE_AGENT_CALLS -Value 'ebwise-sso' -Encoding UTF8
  return $env:FAKE_SSO_STATE
}""",
}

UNCHANGED = {"status": "unchanged", "changed": False, "new_discussions": 0, "deadline_changes": 0}


def _status(freshness="fresh_snapshot", last_error=None, paused=False, age=60):
    return {"last_successful_sync": 1_700_000_000, "last_attempt": 1_700_000_000, "last_error": last_error,
            "paused": paused, "freshness": freshness, "auth_status": "last_sync_verified", "age_seconds": age}


class Harness:
    def __init__(self, tmp_path):
        scripts = tmp_path / "repo" / "scripts"
        scripts.mkdir(parents=True)
        shutil.copy(REPO / 'scripts' / 'sync-log-view.ps1', scripts / 'sync-log-view.ps1')
        src = (REPO / "scripts" / "scheduled-sync.ps1").read_text(encoding="utf-8-sig")
        for name, stub in _STUBS.items():
            src, count = re.subn(rf"(?ms)^function {re.escape(name)}\b.*?^\}}", lambda _m, s=stub: s, src, count=1)
            assert count == 1, f"{name} must stay a separate top-level function so tests can stub it"
        self.script = scripts / "scheduled-sync.ps1"
        self.script.write_text(src, encoding="utf-8-sig")
        (scripts / "agent.ps1").write_text(_FAKE_AGENT, encoding="utf-8")
        self.runtime = tmp_path / "local" / "MMU-Academic-Agent" / "runtime"
        self.runtime.mkdir(parents=True)
        (self.runtime / "academic-calendar.json").write_text('{"language":"en"}', encoding="utf-8")
        self.local = tmp_path / "local"
        self.responses = tmp_path / "responses"
        self.responses.mkdir()
        self.calls = tmp_path / "calls.txt"
        self.sink = tmp_path / "toasts.txt"
        self.log = self.runtime / "scheduled-sync.log"
        self.respond("fast-check", UNCHANGED)
        self.respond("snapshot-status", _status())

    def respond(self, action, out, exit_code=0):
        (self.responses / f"{action}.json").write_text(json.dumps({"exit": exit_code, "out": out}), encoding="utf-8")

    def respond_raw(self, action, text, exit_code=0):
        (self.responses / f"{action}.json").write_text(json.dumps({"exit": exit_code, "raw": text}), encoding="utf-8")

    def respond_sequence(self, action, *results):
        specs = [{"exit": code, "out": out} for out, code in results]
        (self.responses / f"{action}.json").write_text(json.dumps({"results": specs}), encoding="utf-8")

    def cooldown(self, key):
        return self.runtime / f"toast-cooldown-{key}.txt"

    def set_cooldown(self, key):
        self.cooldown(key).write_text(datetime.now(timezone.utc).isoformat(), encoding="utf-8")

    def run(self, *flags, clic_tab="absent", toast_fail=False, registered=False, sso_state="sso_failed", sso_listener=False):
        return self.run_raw(*flags, clic_tab=clic_tab, toast_fail=toast_fail, registered=registered,
                            sso_state=sso_state, sso_listener=sso_listener).returncode

    def run_raw(self, *flags, clic_tab="absent", toast_fail=False, registered=False,
                sso_state="sso_failed", sso_listener=False):
        for path in (self.calls, self.log, self.sink, Path(f"{self.sink}.meta"), Path(f"{self.sink}.removed")):
            path.unlink(missing_ok=True)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("MMU_", "FAKE_"))}
        env.update({
            "LOCALAPPDATA": str(self.local),
            "FAKE_AGENT_DIR": str(self.responses),
            "FAKE_AGENT_CALLS": str(self.calls),
            "FAKE_TOAST_SINK": str(self.sink),
            "FAKE_TOAST_FAIL": "1" if toast_fail else "0",
            "FAKE_PROTOCOL_REGISTERED": "1" if registered else "0",
            "FAKE_CLIC_TAB_STATE": clic_tab,
            "FAKE_SSO_STATE": sso_state,
            "FAKE_SSO_LISTENER": "1" if sso_listener else "0",
        })
        res = subprocess.run([PWSH, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(self.script), *flags],
                             capture_output=True, text=True, env=env, timeout=180, check=False)
        return res

    def called(self):
        if not self.calls.exists():
            return []
        return [line.strip() for line in self.calls.read_text(encoding="utf-8-sig").splitlines() if line.strip()]

    def entries(self, step=None):
        if not self.log.exists():
            return []
        rows = [json.loads(line) for line in self.log.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
        return [r for r in rows if step is None or r.get("step") == step]

    def notices(self):
        return [(n["status"], n.get("action"), n.get("key")) for n in self.entries("notify")]

    def toasts(self):
        return self.sink.read_text(encoding="utf-8-sig").splitlines() if self.sink.exists() else []


@pytest.fixture
def harness(tmp_path):
    return Harness(tmp_path)


NEVER_ON_FAST_PATH = {"deep-sync", "calendar-sync", "clic-sync", "outlook-sync", "teams-sync"}


# ---- CLiC expired with healthy eBwise -----------------------------------------------------------

@needs_pwsh
def test_expired_clic_tab_with_healthy_ebwise_notifies_open_clic_once(harness):
    assert harness.run("-FastCheck", clic_tab="expired", registered=True) == 0
    assert harness.called() == ["fast-check", "clic-tab-state", "snapshot-status"]
    assert harness.entries("clic-tab-check")[-1]["status"] == "expired"
    assert harness.notices() == [("submitted", "open-clic", "clic-session_expired")]
    assert "mmu-agent://action/open-clic" in harness.toasts()[0]
    done = harness.entries("complete")[-1]
    assert done["status"] == "ok" and done["skipped_full_sync"] is True
    assert harness.cooldown("clic-session_expired").exists()

    # Inside the cooldown: logged as suppressed, nothing submitted.
    assert harness.run("-FastCheck", clic_tab="expired", registered=True) == 0
    assert [n[0] for n in harness.notices()] == ["suppressed"]
    assert harness.toasts() == []

    # Even well past the 15-minute eBwise/Outlook/Teams cooldown and past 24 hours (e.g. 2 days), CLiC stays suppressed.
    from datetime import timedelta
    harness.cooldown("clic-session_expired").write_text(
        (datetime.now(timezone.utc) - timedelta(days=2)).isoformat(), encoding="utf-8"
    )
    assert harness.run("-FastCheck", clic_tab="expired", registered=True) == 0
    assert [n[0] for n in harness.notices()] == ["suppressed"]
    assert harness.toasts() == []

    # Tab no longer on the expired URL: cooldown cleared, no notification.
    assert harness.run("-FastCheck", clic_tab="not_expired", registered=True) == 0
    assert harness.notices() == []
    assert not harness.cooldown("clic-session_expired").exists()


@needs_pwsh
@pytest.mark.parametrize("state", ["absent", "disabled", "unknown"])
def test_unconfirmed_clic_states_never_notify_and_keep_cooldown(harness, state):
    harness.set_cooldown("clic-session_expired")
    assert harness.run("-FastCheck", clic_tab=state) == 0
    assert harness.entries("clic-tab-check")[-1]["status"] == state
    assert harness.notices() == []
    assert harness.cooldown("clic-session_expired").exists()
    assert not NEVER_ON_FAST_PATH & set(harness.called())


# ---- stale snapshot -----------------------------------------------------------------------------

@needs_pwsh
def test_stale_without_login_failure_refreshes_ebwise_only_and_does_not_notify(harness):
    harness.respond("snapshot-status", _status(freshness="stale", age=30 * 3600))
    assert harness.run("-FastCheck") == 0
    assert harness.called() == ["fast-check", "clic-tab-state", "snapshot-status", "refresh"]
    assert not NEVER_ON_FAST_PATH & set(harness.called())
    assert harness.entries("snapshot-status")[-1]["status"] == "stale"
    assert harness.entries("refresh")[-1]["status"] == "ok"
    assert harness.notices() == []
    done = harness.entries("complete")[-1]
    assert done["status"] == "ok" and done["stale_refresh"] is True


@needs_pwsh
def test_stale_with_old_login_error_does_not_infer_login_required(harness):
    # last_error from an earlier attempt is history; fast-check just verified eBwise and refresh succeeds.
    harness.respond("snapshot-status", _status(freshness="stale", last_error="login_required", age=8 * 3600))
    assert harness.run("-FastCheck") == 0
    assert harness.entries("snapshot-status")[-1]["last_error"] == "login_required"
    assert harness.notices() == []


@needs_pwsh
def test_stale_refresh_confirmed_login_required_notifies_and_stops(harness):
    harness.respond("snapshot-status", _status(freshness="stale", age=30 * 3600))
    harness.respond("refresh", {"status": "unavailable", "error": "login_required"}, exit_code=1)
    assert harness.run("-FastCheck", registered=True) == 1
    assert harness.called() == ["fast-check", "clic-tab-state", "snapshot-status", "refresh"]
    assert harness.notices() == [("submitted", "open-ebwise", "ebwise-login_required")]
    done = harness.entries("complete")[-1]
    assert done["status"] == "error" and done["failed_step"] == "refresh"


@needs_pwsh
@pytest.mark.parametrize("status, expected", [
    (_status(), "fresh_snapshot"),
    (_status(paused=True, freshness="stale"), "paused"),
])
def test_fresh_and_paused_snapshot_stay_skipped(harness, status, expected):
    harness.respond("snapshot-status", status)
    assert harness.run("-FastCheck") == 0
    assert harness.called() == ["fast-check", "clic-tab-state", "snapshot-status"]
    assert harness.entries("snapshot-status")[-1]["status"] == expected
    assert harness.entries("complete")[-1].get("skipped_full_sync") is True


@needs_pwsh
def test_unreadable_snapshot_status_does_not_refresh(harness):
    harness.respond("snapshot-status", {"status": "unavailable"}, exit_code=1)
    assert harness.run("-FastCheck") == 0
    assert "refresh" not in harness.called()
    assert harness.entries("snapshot-status")[-1]["status"] == "unknown"


# ---- confirmed eBwise login / browser unavailable -----------------------------------------------

@needs_pwsh
def test_fast_check_confirmed_login_required_notifies_open_ebwise(harness):
    harness.respond("fast-check", {"status": "unavailable", "error": "login_required"}, exit_code=1)
    assert harness.run("-FastCheck", clic_tab="expired", registered=True) == 1
    assert harness.called() == ["fast-check", "clic-tab-state"]
    assert harness.notices() == [
        ("submitted", "open-ebwise", "ebwise-login_required"),
        ("submitted", "open-clic", "clic-session_expired"),
    ]
    meta = Path(f"{harness.sink}.meta").read_text(encoding="utf-8-sig").splitlines()
    assert meta == [
        "ebwise-login_required|mmu-academic-agent|15",
        "clic-session_expired|mmu-academic-agent|0",
    ]


@needs_pwsh
def test_fast_check_sso_success_retries_check_once(harness):
    harness.respond_sequence(
        "fast-check",
        ({"status": "unavailable", "error": "login_required"}, 1),
        (UNCHANGED, 0),
    )
    assert harness.run("-FastCheck", sso_state="signed_in", sso_listener=True) == 0
    assert harness.called() == ["fast-check", "ebwise-sso", "fast-check", "clic-tab-state", "snapshot-status"]
    assert [(e["status"], e.get("failed_step")) for e in harness.entries("ebwise-sso")] == [
        ("signed_in", "fast-check"), ("recovered", "fast-check")
    ]
    assert harness.notices() == []


@needs_pwsh
def test_sso_user_action_sets_persistent_marker_and_does_not_repeat(harness):
    harness.respond("fast-check", {"status": "unavailable", "error": "login_required"}, exit_code=1)
    assert harness.run("-FastCheck", sso_state="user_action_required", sso_listener=True) == 1
    pending = harness.runtime / "ebwise-sso-pending.txt"
    assert pending.exists()
    assert harness.entries("ebwise-sso")[-1]["status"] == "user_action_required"
    assert "finish Microsoft sign-in" in harness.toasts()[0]
    assert harness.called() == ["fast-check", "ebwise-sso", "clic-tab-state"]

    assert harness.run("-FastCheck", sso_state="signed_in", sso_listener=True) == 1
    assert harness.called() == ["fast-check", "clic-tab-state"]
    assert harness.entries("ebwise-sso")[-1]["status"] == "user_action_pending"
    assert pending.exists()


@needs_pwsh
def test_sso_is_not_attempted_for_non_auth_failure_or_unverified_listener(harness):
    harness.respond("fast-check", {"status": "unavailable", "error": "rate_limited"}, exit_code=1)
    assert harness.run("-FastCheck", sso_state="signed_in", sso_listener=True) == 1
    assert "ebwise-sso" not in harness.called()

    harness.respond("fast-check", {"status": "unavailable", "error": "login_required"}, exit_code=1)
    assert harness.run("-FastCheck", sso_state="signed_in", sso_listener=False) == 1
    assert "ebwise-sso" not in harness.called()
    assert harness.entries("ebwise-sso")[-1]["reason"] == "dedicated_profile_unverified"


@needs_pwsh
def test_verified_recovery_removes_windows_toast(harness):
    harness.set_cooldown("ebwise-login_required")
    harness.set_cooldown("ebwise-cdp_unavailable")
    assert harness.run("-FastCheck") == 0
    removed = Path(f"{harness.sink}.removed").read_text(encoding="utf-8-sig").splitlines()
    assert "ebwise-login_required|" in removed
    assert "ebwise-cdp_unavailable|" in removed


@needs_pwsh
def test_browser_not_running_notifies_start_browser_with_cooldown(harness):
    harness.respond("fast-check", {"status": "skipped", "reason": "browser_not_running", "changed": False})
    assert harness.run("-FastCheck", registered=True) == 1
    assert harness.called() == ["fast-check"]
    fc = harness.entries("fast-check")[-1]
    assert fc["status"] == "error" and fc["error"] == "cdp_unavailable"
    assert harness.notices() == [("submitted", "start-browser", "ebwise-cdp_unavailable")]

    assert harness.run("-FastCheck", registered=True) == 1
    assert [n[0] for n in harness.notices()] == ["suppressed"]
    assert harness.cooldown("ebwise-cdp_unavailable").exists()


# ---- recovery / cooldown ------------------------------------------------------------------------

@needs_pwsh
@pytest.mark.parametrize("out", [
    {"status": "unexpected", "changed": False},
    {"status": "unchanged"},
    {"status": "unchanged", "changed": True},
    {"status": "baseline", "changed": True},
    {"status": "changed", "changed": False},
    {"status": "unchanged", "changed": "false"},
    {"status": "skipped", "changed": False},
    {"status": "skipped", "reason": "login_required", "changed": False},
    {"status": "unchanged", "changed": False, "error": "login_required"},
    {"changed": False},
    {"status": "Unchanged", "changed": False},
])
def test_malformed_or_inconsistent_fast_check_result_is_an_error(harness, out):
    harness.set_cooldown("ebwise-login_required")
    harness.set_cooldown("ebwise-cdp_unavailable")
    harness.respond("fast-check", out)
    assert harness.run("-FastCheck", "-SkipCalendar") == 1
    assert harness.called() == ["fast-check"]
    fc = harness.entries("fast-check")[-1]
    assert fc["status"] == "error" and fc["error"] == "fast_check_invalid_result"
    done = harness.entries("complete")[-1]
    assert done["status"] == "error" and done["failed_step"] == "fast-check"
    assert harness.entries("notify") == []
    assert harness.cooldown("ebwise-login_required").exists()
    assert harness.cooldown("ebwise-cdp_unavailable").exists()


@needs_pwsh
def test_fast_check_without_json_output_is_an_error(harness):
    harness.set_cooldown("ebwise-login_required")
    # Exit 0 with plain text only (no JSON line at all).
    harness.respond_raw("fast-check", "Traceback (most recent call last):\nsomething went wrong")
    assert harness.run("-FastCheck", "-SkipCalendar") == 1
    assert harness.called() == ["fast-check"]
    assert harness.entries("fast-check")[-1]["error"] == "fast_check_invalid_result"
    assert harness.entries("notify") == []
    assert harness.cooldown("ebwise-login_required").exists()


@needs_pwsh
def test_notify_test_reports_submission_not_display(harness):
    res = harness.run_raw("-NotifyTest")
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["status"] == "ok" and out["notification"] == "submitted"
    assert "does not confirm" in out["note"]
    assert len(harness.toasts()) == 1
    assert [n["status"] for n in harness.entries("notify")] == ["submitted"]
    assert harness.called() == []


@needs_pwsh
def test_notify_test_failure_is_nonzero_and_logged(harness):
    res = harness.run_raw("-NotifyTest", toast_fail=True)
    assert res.returncode == 1
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["status"] == "error" and out["notification"] == "failed" and out["error"] == "notification_submit_failed"
    notify = harness.entries("notify")
    assert [(n["status"], n["error"]) for n in notify] == [("failed", "InvalidOperationException")]
    assert harness.toasts() == []
    assert harness.called() == []


@needs_pwsh
@pytest.mark.parametrize("out", [
    {"status": "baseline", "changed": False, "checked_courses": 3},
    {"status": "unchanged", "changed": False, "receipt": None},
])
def test_valid_unchanged_shapes_are_accepted(harness, out):
    harness.respond("fast-check", out)
    assert harness.run("-FastCheck", "-SkipCalendar") == 0
    assert harness.entries("fast-check")[-1]["status"] == out["status"]


@needs_pwsh
def test_snapshot_paused_skip_is_ok_and_keeps_cooldown(harness):
    harness.set_cooldown("ebwise-login_required")
    harness.respond("fast-check", {"status": "skipped", "reason": "snapshot_paused", "changed": False})
    assert harness.run("-FastCheck", "-SkipCalendar") == 0
    assert harness.called() == ["fast-check"]
    assert harness.entries("fast-check")[-1]["status"] == "skipped"
    assert harness.cooldown("ebwise-login_required").exists()

@needs_pwsh
def test_verified_fast_check_clears_ebwise_cooldowns(harness):
    harness.set_cooldown("ebwise-login_required")
    harness.set_cooldown("ebwise-cdp_unavailable")
    assert harness.run("-FastCheck") == 0
    assert not harness.cooldown("ebwise-login_required").exists()
    assert not harness.cooldown("ebwise-cdp_unavailable").exists()


@needs_pwsh
@pytest.mark.parametrize("reason", ["snapshot_paused", "browser_not_running"])
def test_skipped_fast_check_keeps_auth_cooldown(harness, reason):
    harness.set_cooldown("ebwise-login_required")
    harness.respond("fast-check", {"status": "skipped", "reason": reason, "changed": False})
    harness.run("-FastCheck")
    assert harness.cooldown("ebwise-login_required").exists()
    assert "clic-tab-state" not in harness.called()


@needs_pwsh
def test_failed_toast_is_logged_and_retried_next_run(harness):
    harness.respond("fast-check", {"status": "unavailable", "error": "cdp_unavailable"}, exit_code=1)
    assert harness.run("-FastCheck", toast_fail=True) == 1
    notify = harness.entries("notify")
    assert [(n["status"], n["key"], n["error"]) for n in notify] == [("failed", "ebwise-cdp_unavailable", "InvalidOperationException")]
    assert not harness.cooldown("ebwise-cdp_unavailable").exists()

    assert harness.run("-FastCheck") == 1
    assert [n["status"] for n in harness.entries("notify")] == ["submitted"]
    assert harness.cooldown("ebwise-cdp_unavailable").exists()


# ---- display fallback when the protocol handler is not this checkout -----------------------------

@needs_pwsh
def test_unregistered_protocol_logs_fallback_action_and_manual_command(harness):
    assert harness.run("-FastCheck", clic_tab="expired", registered=False) == 0
    note = harness.entries("notify")[-1]
    assert note["status"] == "submitted"
    assert note["action"] == "open-log" and note["requested_action"] == "open-clic" and note["fallback"] is True
    assert note["protocol_registered"] is False
    xml = harness.toasts()[0]
    assert r".\mmu.cmd start-browser -IncludeClic" in xml
    assert "mmu-agent://action/open-clic" not in xml


@needs_pwsh
def test_unregistered_protocol_does_not_duplicate_existing_command(harness):
    harness.respond("fast-check", {"status": "unavailable", "error": "cdp_unavailable"}, exit_code=1)
    assert harness.run("-FastCheck", registered=False) == 1
    xml = harness.toasts()[0]
    assert xml.count(r".\mmu.cmd start-browser") == 1
    assert harness.entries("notify")[-1]["action"] == "open-log"


@needs_pwsh
def test_full_sync_does_not_run_clic_sync(harness):
    assert harness.run("-SkipCalendar") == 0
    assert harness.called() == ["refresh", "clic-tab-state", "deep-sync"]
    assert "clic-sync" not in harness.called()


@needs_pwsh
def test_full_only_schedule_shows_passive_clic_notice(harness):
    assert harness.run("-SkipCalendar", clic_tab="expired", registered=True) == 0
    assert harness.called() == ["refresh", "clic-tab-state", "deep-sync"]
    assert harness.notices() == [("submitted", "open-clic", "clic-session_expired")]
    assert harness.entries("complete")[-1]["status"] == "ok"


@needs_pwsh
def test_full_only_refresh_failure_still_runs_clic_notice(harness):
    harness.respond("refresh", {"status": "unavailable", "error": "login_required"}, exit_code=1)
    assert harness.run("-SkipCalendar", clic_tab="expired", registered=True) == 1
    assert harness.called() == ["refresh", "clic-tab-state"]
    assert harness.notices() == [
        ("submitted", "open-ebwise", "ebwise-login_required"),
        ("submitted", "open-clic", "clic-session_expired"),
    ]


@needs_pwsh
def test_changed_fast_check_runs_clic_notice_once(harness):
    harness.respond("fast-check", {"status": "changed", "changed": True, "new_discussions": 1, "deadline_changes": 0})
    assert harness.run("-FastCheck", "-SkipCalendar", clic_tab="absent") == 0
    assert harness.called().count("clic-tab-state") == 1
    assert "clic-sync" not in harness.called()


@needs_pwsh
def test_academic_notice_acknowledges_only_after_toast_submission(harness):
    harness.respond("fast-check", {"status": "changed", "changed": True, "receipt": "sample-receipt",
                                   "new_discussions": 1, "deadline_changes": 1, "changes": [
                                       {"kind": "announcement", "course": "ABC1234", "title": "Review & notes"},
                                       {"kind": "deadline", "course": "ABC1234", "title": "Quiz"}]})
    assert harness.run("-FastCheck", "-SkipCalendar", toast_fail=True) == 0
    assert harness.called().count("fast-check") == 1
    assert harness.entries("fast-check-ack")[-1]["status"] == "pending_notice"
    assert harness.run("-FastCheck", "-SkipCalendar", registered=True) == 0
    assert harness.called().count("fast-check") == 2
    assert harness.notices() == [("submitted", "open-ebwise", "ebwise-changes")]
    assert "ABC1234: Review &amp; notes" in harness.toasts()[0]
    assert "Quiz" in harness.toasts()[0]


# ---- passive CLiC tab classifier ----------------------------------------------------------------

def test_classify_targets_states():
    page = lambda url: {"type": "page", "url": url, "title": "x", "id": "A1"}
    assert clic_tab_state.classify_targets([page(CLIC_EXPIRED_URL)]) == "expired"
    assert clic_tab_state.classify_targets([page(CLIC_OK_URL)]) == "not_expired"
    assert clic_tab_state.classify_targets([page(CLIC_OK_URL), page(CLIC_EXPIRED_URL)]) == "expired"
    assert clic_tab_state.classify_targets([page("https://ebwise.mmu.edu.my/my/")]) == "absent"
    assert clic_tab_state.classify_targets([page(CLIC_EXPIRED_URL)], clic_enabled=False) == "disabled"
    assert clic_tab_state.classify_targets("not a list") == "unknown"


@pytest.mark.parametrize("url", [
    "http://clic.mmu.edu.my/psp/csprd/?cmd=expire",
    "https://clic.mmu.edu.my.evil.example/psp/?cmd=expire",
    "https://evil.example/?next=https://clic.mmu.edu.my/?cmd=expire",
    "https://user@clic.mmu.edu.my/?cmd=expire",
    "https://clic.mmu.edu.my:8443/?cmd=expire",
])
def test_classify_targets_requires_exact_https_clic_host(url):
    assert clic_tab_state.classify_targets([{"type": "page", "url": url}]) == "absent"


def test_classify_ignores_non_page_targets():
    assert clic_tab_state.classify_targets([{"type": "service_worker", "url": CLIC_EXPIRED_URL}]) == "absent"


def test_probe_disabled_skips_endpoint(monkeypatch):
    monkeypatch.setattr(clic_tab_state, "_clic_enabled", lambda: False)
    def boom(*_a):
        raise AssertionError("endpoint must not be read when CLiC is disabled")
    assert clic_tab_state.probe(list_targets=boom) == "disabled"


def test_probe_unreachable_endpoint_is_unknown(monkeypatch):
    monkeypatch.setattr(clic_tab_state, "_clic_enabled", lambda: True)
    def unreachable(*_a):
        raise OSError("connection refused")
    assert clic_tab_state.probe(list_targets=unreachable) == "unknown"


def test_probe_rejects_non_loopback_endpoint(monkeypatch):
    monkeypatch.setattr(clic_tab_state, "_clic_enabled", lambda: True)
    def boom(*_a):
        raise AssertionError("non-loopback endpoint must not be contacted")
    assert clic_tab_state.probe("http://clic.mmu.edu.my:9224", list_targets=boom) == "unknown"


def test_list_targets_refuses_redirect_to_external_host(monkeypatch):
    # Offline: a stub handler answers the loopback request with a 302 to an external host.
    import email.message
    import io
    import urllib.error
    import urllib.request
    import urllib.response

    class FakeLoopback(urllib.request.BaseHandler):
        handler_order = 100  # before the real HTTPHandler, so no socket is ever opened

        def __init__(self):
            self.urls = []

        def http_open(self, req):
            self.urls.append(req.full_url)
            headers = email.message.Message()
            headers["Location"] = "https://evil.example/json/list"
            resp = urllib.response.addinfourl(io.BytesIO(b""), headers, req.full_url, 302)
            resp.msg = "Found"
            return resp

        https_open = http_open

    fake = FakeLoopback()
    real_build = clic_tab_state._build_opener

    def build():
        opener = real_build()
        opener.add_handler(fake)
        return opener

    monkeypatch.setattr(clic_tab_state, "_build_opener", build)
    with pytest.raises(urllib.error.HTTPError):
        clic_tab_state._list_targets("http://127.0.0.1:9224", 1)
    assert fake.urls == ["http://127.0.0.1:9224/json/list"]

    monkeypatch.setattr(clic_tab_state, "_clic_enabled", lambda: True)
    assert clic_tab_state.probe("http://127.0.0.1:9224") == "unknown"
    assert all(url.startswith("http://127.0.0.1:9224/") for url in fake.urls)


def test_opener_has_only_the_no_redirect_handler():
    import urllib.request
    opener = clic_tab_state._build_opener()
    redirects = [h for h in opener.handlers if isinstance(h, urllib.request.HTTPRedirectHandler)]
    assert redirects and all(isinstance(h, clic_tab_state._NoRedirect) for h in redirects)


def test_main_emits_state_only(monkeypatch, capsys):
    monkeypatch.setattr(clic_tab_state, "_clic_enabled", lambda: True)
    monkeypatch.setattr(clic_tab_state, "_list_targets", lambda *_a: [{"type": "page", "url": CLIC_EXPIRED_URL, "title": "Sign in"}])
    assert clic_tab_state.main(["--cdp-url", "http://127.0.0.1:9224"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out == {"status": "ok", "clic_tab_state": "expired"}


# ---- doctor -------------------------------------------------------------------------------------

def _doctor_browser(monkeypatch, targets, clic_on=True):
    import mmu_agent.ego_runtime as ego_runtime
    monkeypatch.setattr(doctor, "_browser_binary", lambda: Path("chrome.exe"))
    monkeypatch.setattr(doctor, "_get_json", lambda url, timeout=2: targets if url.endswith("/json/list") else {})
    prefs = {"clic": {"attendance": clic_on, "class_schedule": clic_on, "examinations": clic_on}, "outlook": True, "teams": True}
    monkeypatch.setattr(ego_runtime, "load_user_preferences", lambda: prefs)
    return {c["name"]: c for c in doctor.check_browser("http://127.0.0.1:9224")}


def test_doctor_expired_clic_tab_has_sign_in_hint(monkeypatch):
    checks = _doctor_browser(monkeypatch, [{"type": "page", "url": CLIC_EXPIRED_URL}])
    assert checks["clic_tab"]["status"] == WARN
    assert "session expired" in checks["clic_tab"]["detail"]
    assert "Sign in to CLiC again" in checks["clic_tab"]["hint"] and "clic-sync" in checks["clic_tab"]["hint"]
    assert CLIC_EXPIRED_URL not in json.dumps(checks)


def test_doctor_healthy_clic_tab_unchanged(monkeypatch):
    checks = _doctor_browser(monkeypatch, [{"type": "page", "url": CLIC_OK_URL}])
    assert checks["clic_tab"]["status"] == OK


def test_doctor_disabled_clic_ignores_expired_tab(monkeypatch):
    checks = _doctor_browser(monkeypatch, [{"type": "page", "url": CLIC_EXPIRED_URL}], clic_on=False)
    assert checks["clic_tab"]["status"] == "info"


def _snapshot(**overrides):
    base = _status()
    base.update(overrides)
    return base


def test_doctor_fresh_snapshot_is_ok():
    assert evaluate_snapshot_health(_snapshot())["status"] == OK


def test_doctor_stale_without_error_is_not_reported_as_login_expiry():
    item = evaluate_snapshot_health(_snapshot(freshness="stale", age_seconds=30 * 3600))
    assert item["status"] == WARN
    assert "freshness stale" in item["detail"] and "30h ago" in item["detail"]
    assert "does not mean the sign-in expired" in item["detail"]
    assert item["hint"] == r"Run: .\mmu.cmd refresh"


def test_doctor_login_required_gives_sign_in_hint():
    item = evaluate_snapshot_health(_snapshot(freshness="stale", age_seconds=7200, last_error="login_required", auth_status="auth_required"))
    assert item["status"] == WARN
    assert "last error login_required" in item["detail"] and "eBwise sign-in expired" in item["detail"]
    assert item["hint"].startswith("Sign in to eBwise again") and "mmu.cmd refresh" in item["hint"]


def test_doctor_cdp_unavailable_gives_start_browser_hint():
    item = evaluate_snapshot_health(_snapshot(last_error="cdp_unavailable", auth_status="unknown"))
    assert "last error cdp_unavailable" in item["detail"]
    assert "mmu.cmd start-browser" in item["hint"] and "Sign in" not in item["hint"]


def test_doctor_first_sync_login_required_is_actionable():
    item = evaluate_snapshot_health(_snapshot(last_successful_sync=None, freshness="unavailable", age_seconds=None,
                                              last_error="login_required", auth_status="auth_required"))
    assert item["status"] == WARN and item["hint"].startswith("Sign in to eBwise again")


def test_doctor_other_error_keeps_generic_refresh_hint():
    item = evaluate_snapshot_health(_snapshot(last_error="rate_limited", auth_status="unknown"))
    assert item["status"] == WARN and "last error rate_limited" in item["detail"]
    assert item["hint"] == r"Run: .\mmu.cmd refresh"
