import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell test")
@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh"])
@pytest.mark.parametrize("outlook", [True, False])
@pytest.mark.parametrize("teams", [True, False])
@pytest.mark.parametrize("skip_cal", [True, False])
def test_agent_schedule_switch_combinations_bind_cleanly(tmp_path, shell, outlook, teams, skip_cal):
    exe = shutil.which(shell)
    if not exe:
        pytest.skip(f"{shell} not installed")
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy(ROOT / "scripts" / "agent.ps1", scripts / "agent.ps1")
    shutil.copy(ROOT / "scripts" / "scheduled-sync.ps1", scripts / "scheduled-sync.ps1")
    shutil.copy(ROOT / "scripts" / "sync-log-view.ps1", scripts / "sync-log-view.ps1")
    (scripts / "toast-protocol.ps1").write_text("function Set-MmuToastProtocol {}", encoding="ascii")

    # Wrap real install-schedule.ps1 with mocked ScheduledTask cmdlets so no real Windows task is touched.
    real_install = (ROOT / "scripts" / "install-schedule.ps1").read_text(encoding="utf-8")
    mock_prelude = (
        "function Get-ScheduledTask { param($TaskName,$ErrorAction) $null }\n"
        "function New-ScheduledTaskAction { param($Execute,$Argument,$WorkingDirectory) @{ Arguments=$Argument } }\n"
        "function New-ScheduledTaskTrigger { param([switch]$Daily,$At) @{} }\n"
        "function New-ScheduledTaskSettingsSet { param([switch]$StartWhenAvailable,[switch]$AllowStartIfOnBatteries,[switch]$DontStopIfGoingOnBatteries,$ExecutionTimeLimit,$MultipleInstances) @{} }\n"
        "function New-ScheduledTaskPrincipal { param($UserId,$LogonType,$RunLevel) @{} }\n"
        "function Unregister-ScheduledTask { throw 'Unexpected task removal' }\n"
        "function Register-ScheduledTask { param($TaskName,$Action,$Trigger,$Settings,$Principal,$Description,[switch]$Force) }\n"
        "function Get-ScheduledTaskInfo { param($TaskName) @{ NextRunTime=$null } }\n"
    )
    # Insert mock functions after param(...) block of install-schedule.ps1
    marker = "$ErrorActionPreference = 'Stop'"
    assert marker in real_install
    patched_install = real_install.replace(marker, marker + "\n" + mock_prelude, 1)
    (scripts / "install-schedule.ps1").write_text(patched_install, encoding="utf-8")

    ps_bool = lambda v: "$true" if v else "$false"
    cmd = (
        f"& '{scripts / 'agent.ps1'}' schedule "
        f"-IncludeOutlook:{ps_bool(outlook)} "
        f"-IncludeTeams:{ps_bool(teams)} "
        f"-SkipCalendar:{ps_bool(skip_cal)}"
    )
    result = subprocess.run(
        [exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", cmd],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout.strip().splitlines()[-1])
    assert payload["include_outlook"] is outlook
    assert payload["include_teams"] is teams
    assert payload["skip_calendar"] is skip_cal


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell test")
@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh"])
@pytest.mark.parametrize("mode", ["explicit_false", "replace_options"])
def test_schedule_can_disable_previously_enabled_modules(tmp_path, shell, mode):
    exe = shutil.which(shell)
    if not exe:
        pytest.skip(f"{shell} not installed")
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy(ROOT / "scripts" / "agent.ps1", scripts / "agent.ps1")
    shutil.copy(ROOT / "scripts" / "scheduled-sync.ps1", scripts / "scheduled-sync.ps1")
    shutil.copy(ROOT / "scripts" / "sync-log-view.ps1", scripts / "sync-log-view.ps1")
    (scripts / "toast-protocol.ps1").write_text("function Set-MmuToastProtocol {}", encoding="ascii")

    real_install = (ROOT / "scripts" / "install-schedule.ps1").read_text(encoding="utf-8")
    mock_prelude = (
        "function Get-ScheduledTask { param($TaskName,$ErrorAction) @{ Actions=@(@{ Arguments='-File x -IncludeOutlook -IncludeTeams' }) } }\n"
        "function New-ScheduledTaskAction { param($Execute,$Argument,$WorkingDirectory) @{ Arguments=$Argument } }\n"
        "function New-ScheduledTaskTrigger { param([switch]$Daily,$At) @{} }\n"
        "function New-ScheduledTaskSettingsSet { param([switch]$StartWhenAvailable,[switch]$AllowStartIfOnBatteries,[switch]$DontStopIfGoingOnBatteries,$ExecutionTimeLimit,$MultipleInstances) @{} }\n"
        "function New-ScheduledTaskPrincipal { param($UserId,$LogonType,$RunLevel) @{} }\n"
        "function Unregister-ScheduledTask { throw 'Unexpected task removal' }\n"
        "function Register-ScheduledTask { param($TaskName,$Action,$Trigger,$Settings,$Principal,$Description,[switch]$Force) }\n"
        "function Get-ScheduledTaskInfo { param($TaskName) @{ NextRunTime=$null } }\n"
    )
    marker = "$ErrorActionPreference = 'Stop'"
    (scripts / "install-schedule.ps1").write_text(
        real_install.replace(marker, marker + "\n" + mock_prelude, 1), encoding="utf-8"
    )

    if mode == "explicit_false":
        cmd = f"& '{scripts / 'agent.ps1'}' schedule -IncludeOutlook:$false -IncludeTeams:$false -SkipCalendar:$true"
    else:
        cmd = f"& '{scripts / 'agent.ps1'}' schedule -ReplaceOptions -SkipCalendar"
    result = subprocess.run(
        [exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", cmd],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout.strip().splitlines()[-1])
    assert payload["include_outlook"] is False
    assert payload["include_teams"] is False
    assert payload["skip_calendar"] is True


def test_doctor_check_snapshot_scopes_env_and_restores(monkeypatch):
    from mmu_agent import doctor, sync_status

    monkeypatch.delenv("MMU_BACKEND", raising=False)
    monkeypatch.delenv("MMU_ALLOW_REAL_DATA", raising=False)
    seen = {}

    def fake_status():
        seen["backend"] = os.environ.get("MMU_BACKEND")
        seen["real_data"] = os.environ.get("MMU_ALLOW_REAL_DATA")
        return {
            "snapshot": {
                "last_successful_sync": 1765000000,
                "freshness": "fresh_snapshot",
                "paused": False,
                "last_error": None,
            }
        }

    monkeypatch.setattr(sync_status, "status", fake_status)
    result = doctor.check_snapshot()
    assert seen == {"backend": "snapshot", "real_data": "yes"}
    assert "MMU_BACKEND" not in os.environ
    assert "MMU_ALLOW_REAL_DATA" not in os.environ
    assert result["status"] == doctor.OK
    assert "fresh_snapshot" in result["detail"]


@pytest.mark.parametrize(
    ("snapshot", "expected_status", "expected_substring"),
    [
        ({"state": "absent"}, "warn", "No local snapshot yet"),
        ({"state": "unavailable", "error": "snapshot_unavailable"}, "warn", "No local snapshot yet"),
        ({"state": "unavailable", "error": "snapshot_invalid"}, "fail", "snapshot_invalid"),
        ({"state": "unavailable", "error": "account_mismatch"}, "fail", "account_mismatch"),
        ({"state": "unavailable", "error": "account_not_pinned"}, "warn", "account_not_pinned"),
        ({"last_successful_sync": 1765000000, "paused": True, "freshness": "fresh_snapshot"}, "warn", "paused"),
        ({"last_successful_sync": 1765000000, "paused": False, "freshness": "stale_snapshot"}, "warn", "stale_snapshot"),
        ({"last_successful_sync": 1765000000, "paused": False, "freshness": "expired_snapshot"}, "warn", "expired_snapshot"),
        ({"last_successful_sync": 1765000000, "paused": False, "freshness": "fresh_snapshot", "last_error": None}, "ok", "fresh_snapshot"),
    ],
)
def test_doctor_evaluate_snapshot_health_states(snapshot, expected_status, expected_substring):
    from mmu_agent import doctor

    check = doctor.evaluate_snapshot_health(snapshot)
    assert check["status"] == expected_status
    assert expected_substring in check["detail"]
