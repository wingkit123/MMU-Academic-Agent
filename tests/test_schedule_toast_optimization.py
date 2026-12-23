import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _patch_install_schedule(tmp_path: Path, existing_task_snippet: str = "$null", existing_fast_snippet: str = "$null") -> Path:
    scripts = tmp_path / "scripts"
    scripts.mkdir(exist_ok=True)
    shutil.copy(ROOT / "scripts" / "scheduled-sync.ps1", scripts / "scheduled-sync.ps1")
    shutil.copy(ROOT / "scripts" / "sync-log-view.ps1", scripts / "sync-log-view.ps1")
    (scripts / "toast-protocol.ps1").write_text("function Set-MmuToastProtocol { param([switch]$Remove) }", encoding="ascii")
    real_install = (ROOT / "scripts" / "install-schedule.ps1").read_text(encoding="utf-8")
    mock_prelude = f"""
$global:registeredTasks = @{{}}
$global:unregisteredTasks = @()
function Get-ScheduledTask {{
  param($TaskName, $ErrorAction)
  if ($TaskName -like '*-FastCheck') {{ return {existing_fast_snippet} }}
  return {existing_task_snippet}
}}
function New-ScheduledTaskAction {{
  param($Execute, $Argument, $WorkingDirectory)
  @{{ Execute = $Execute; Arguments = $Argument; WorkingDirectory = $WorkingDirectory }}
}}
function New-ScheduledTaskTrigger {{ param([switch]$Daily, [switch]$Once, $At, $RepetitionInterval) @{{}} }}
function New-ScheduledTaskSettingsSet {{ param([switch]$StartWhenAvailable, [switch]$AllowStartIfOnBatteries, [switch]$DontStopIfGoingOnBatteries, $ExecutionTimeLimit, $MultipleInstances) @{{}} }}
function New-ScheduledTaskPrincipal {{ param($UserId, $LogonType, $RunLevel) @{{}} }}
function Unregister-ScheduledTask {{
  param($TaskName, $Confirm, $ErrorAction)
  $global:unregisteredTasks += $TaskName
}}
function Register-ScheduledTask {{
  param($TaskName, $Action, $Trigger, $Settings, $Principal, $Description, [switch]$Force)
  $global:registeredTasks[$TaskName] = $Action
}}
function Get-ScheduledTaskInfo {{ param($TaskName) @{{ NextRunTime = $null }} }}
"""
    marker = "$ErrorActionPreference = 'Stop'"
    assert marker in real_install
    patched = real_install.replace(marker, marker + "\n" + mock_prelude, 1)
    target = scripts / "install-schedule.ps1"
    target.write_text(patched, encoding="utf-8")
    return target


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell test")
@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh"])
def test_install_schedule_uses_windowless_wscript_wrapper_and_uninstall_cleans_up(tmp_path, shell):
    exe = shutil.which(shell)
    if not exe:
        pytest.skip(f"{shell} not installed")
    installer = _patch_install_schedule(tmp_path)
    env = {**os.environ, "LOCALAPPDATA": str(tmp_path)}

    # 1. Install with -FastCheck and -IncludeOutlook
    cmd_install = (
        f"& '{installer}' -TaskName 'MMU-Test-Sync' -IncludeOutlook -FastCheck; "
        "$global:registeredTasks | ConvertTo-Json -Compress -Depth 4"
    )
    res = subprocess.run(
        [exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", cmd_install],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res.returncode == 0, res.stdout + res.stderr
    lines = res.stdout.strip().splitlines()
    payload = json.loads(lines[0])
    actions = json.loads(lines[1])

    assert payload["status"] == "registered"
    assert payload["launcher"].lower().endswith("wscript.exe")
    wrapper = Path(payload["wrapper_script"])
    fast_wrapper = Path(payload["fast_check_wrapper_script"])
    assert wrapper.is_file()
    assert fast_wrapper.is_file()

    main_action = actions["MMU-Test-Sync"]
    fast_action = actions["MMU-Test-Sync-FastCheck"]
    assert main_action["Execute"].lower().endswith("wscript.exe")
    assert f'//B //Nologo "{wrapper}"' == main_action["Arguments"]
    assert fast_action["Execute"].lower().endswith("wscript.exe")
    assert f'//B //Nologo "{fast_wrapper}"' == fast_action["Arguments"]

    vbs_text = wrapper.read_text(encoding="ascii")
    assert 'CreateObject("Wscript.Shell")' in vbs_text
    assert ", 0, True)" in vbs_text
    assert "-IncludeOutlook" in vbs_text

    fast_vbs_text = fast_wrapper.read_text(encoding="ascii")
    assert "-FastCheck" in fast_vbs_text
    assert ", 0, True)" in fast_vbs_text

    # 2. Reinstall without explicit flags should preserve -IncludeOutlook and -FastCheck from .vbs
    reinstall_task = f"@{{ Actions = @(@{{ Arguments = '//B //Nologo \"{wrapper}\"' }}) }}"
    reinstall_fast = f"@{{ TaskName = 'MMU-Test-Sync-FastCheck'; Actions = @(@{{ Arguments = '//B //Nologo \"{fast_wrapper}\"' }}) }}"
    installer2 = _patch_install_schedule(tmp_path, reinstall_task, reinstall_fast)
    res2 = subprocess.run(
        [exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", f"& '{installer2}' -TaskName 'MMU-Test-Sync'"],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res2.returncode == 0, res2.stdout + res2.stderr
    payload2 = json.loads(res2.stdout.strip().splitlines()[0])
    assert payload2["include_outlook"] is True
    assert payload2["fast_check_enabled"] is True

    # 2b. Disabling -FastCheck unregisters the fast-check task and removes its .vbs wrapper
    res2b = subprocess.run(
        [exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", f"& '{installer2}' -TaskName 'MMU-Test-Sync' -NoFastCheck; $global:unregisteredTasks | ConvertTo-Json -Compress"],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res2b.returncode == 0, res2b.stdout + res2b.stderr
    lines2b = res2b.stdout.strip().splitlines()
    payload2b = json.loads(lines2b[0])
    unreg2b = json.loads(lines2b[1]) if len(lines2b) > 1 else []
    if isinstance(unreg2b, str):
        unreg2b = [unreg2b]
    assert payload2b["fast_check_enabled"] is False
    assert "MMU-Test-Sync-FastCheck" in unreg2b
    assert not fast_wrapper.exists()

    # 3. Uninstall removes both .vbs wrapper files
    uninstall_task = "@{ State = 'Ready' }"
    installer3 = _patch_install_schedule(tmp_path, uninstall_task, uninstall_task)
    res3 = subprocess.run(
        [exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", f"& '{installer3}' -TaskName 'MMU-Test-Sync' -Uninstall"],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res3.returncode == 0, res3.stdout + res3.stderr
    payload3 = json.loads(res3.stdout.strip().splitlines()[0])
    assert payload3["status"] == "uninstalled"
    assert not wrapper.exists()
    assert not fast_wrapper.exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell test")
@pytest.mark.parametrize(
    "case",
    [
        ("fast-check", "login_required", "open-ebwise", ["-FastCheck"], "fast-check"),
        ("fast-check", "cdp_unavailable", "start-browser", ["-FastCheck"], "fast-check"),
        ("outlook-sync", "login_required", "open-outlook", ["-IncludeOutlook", "-SkipCalendar"], "outlook-sync"),
        ("teams-sync", "login_required", "open-teams", ["-IncludeTeams", "-SkipCalendar"], "teams-sync"),
    ],
)
def test_login_and_cdp_toast_cooldown_and_recovery_clear(tmp_path, case):
    step_name, err_code, expected_action, sync_flags, recovery_step = case
    exe = shutil.which("powershell.exe")
    if not exe:
        pytest.skip("powershell.exe not installed")

    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy(ROOT / "scripts" / "sync-log-view.ps1", scripts / "sync-log-view.ps1")
    real_sync = (ROOT / "scripts" / "scheduled-sync.ps1").read_text(encoding="utf-8-sig")
    # Intercept Send-WindowsToast so no real desktop notification is popped. The mock reports success
    # ($script:lastToastOk) like the real one, so Send-CooldownToast starts the cooldown.
    marker = "function Write-SyncLog {"
    assert marker in real_sync
    toast_log = tmp_path / "toasts.jsonl"
    mock_toast = f"""
function Send-WindowsToast {{
  param([string]$Title, [string]$Body, [string]$Action = 'open-log', [string]$Key = '', [int]$ExpireMinutes = 0)
  Add-Content -LiteralPath '{toast_log}' -Value (@{{ title=$Title; body=$Body; action=$Action; key=$Key; expire=$ExpireMinutes }} | ConvertTo-Json -Compress) -Encoding UTF8
  $script:lastToastOk = $true
}}
function Remove-WindowsToast {{
  param([string]$Key, [string]$Group = '')
}}
"""
    patched_sync = real_sync.replace(marker, mock_toast + "\n" + marker, 1)
    sync_path = scripts / "scheduled-sync.ps1"
    sync_path.write_text(patched_sync, encoding="utf-8-sig")

    state_file = tmp_path / "mode.txt"
    (scripts / "agent.ps1").write_text(
        f"""
param([Parameter(ValueFromRemainingArguments=$true)]$Rest)
$mode = (Get-Content -LiteralPath '{state_file}' -Raw).Trim()
$step = $Rest[0]
if ($step -eq '{step_name}' -and $mode -eq 'fail') {{
  Write-Output '{{"status":"error","error":"{err_code}"}}'
  exit 1
}}
if ($step -eq 'fast-check') {{
  Write-Output '{{"status":"unchanged","changed":false,"receipt":null,"new_discussions":0,"deadline_changes":0,"elapsed_ms":5}}'
  exit 0
}}
if ($step -eq '{recovery_step}' -and $mode -eq 'ok') {{
  Write-Output '{{"status":"ok","changed":false,"unread_count":0,"academic_count":0,"new_academic_count":0,"items_count":0}}'
  exit 0
}}
Write-Output '{{"status":"ok","changed":false,"unread_count":0,"academic_count":0,"new_academic_count":0,"items_count":0}}'
exit 0
""",
        encoding="utf-8",
    )

    env = {**os.environ, "LOCALAPPDATA": str(tmp_path), "MMU_TOAST_COOLDOWN_HOURS": "3"}
    flags_str = " ".join(sync_flags)

    # 1. First failure -> sends 1 toast
    state_file.write_text("fail", encoding="utf-8")
    r1 = subprocess.run([exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", f"& '{sync_path}' {flags_str}"], env=env, capture_output=True, text=True, timeout=30)
    assert r1.returncode == (1 if step_name == "fast-check" else 0), r1.stdout + r1.stderr
    toasts = [json.loads(line) for line in toast_log.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    assert len(toasts) == 1
    assert toasts[0]["action"] == expected_action

    # 2. Second failure within 3h cooldown -> suppressed (still 1 toast total)
    r2 = subprocess.run([exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", f"& '{sync_path}' {flags_str}"], env=env, capture_output=True, text=True, timeout=30)
    assert r2.returncode == (1 if step_name == "fast-check" else 0)
    toasts = [json.loads(line) for line in toast_log.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    assert len(toasts) == 1

    # 3. Recovery success -> clears cooldown
    state_file.write_text("ok", encoding="utf-8")
    r3 = subprocess.run([exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", f"& '{sync_path}' {flags_str}"], env=env, capture_output=True, text=True, timeout=30)
    assert r3.returncode == 0, r3.stdout + r3.stderr

    # 4. Subsequent failure after recovery -> sends toast again (total 2)
    state_file.write_text("fail", encoding="utf-8")
    r4 = subprocess.run([exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", f"& '{sync_path}' {flags_str}"], env=env, capture_output=True, text=True, timeout=30)
    assert r4.returncode == (1 if step_name == "fast-check" else 0)
    toasts = [json.loads(line) for line in toast_log.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    assert len(toasts) == 2
    assert toasts[1]["action"] == expected_action


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell test")
@pytest.mark.parametrize("shell,expect_subprocess", [("powershell.exe", False), ("pwsh", True)])
def test_send_windows_toast_in_process_on_desktop_and_fallback_on_pwsh(tmp_path, shell, expect_subprocess):
    exe = shutil.which(shell)
    if not exe:
        pytest.skip(f"{shell} not installed")
    source = (ROOT / "scripts" / "scheduled-sync.ps1").read_text(encoding="utf-8-sig")
    snippet = source[source.index("function L(") : source.index("$toastCooldownHours =")]
    marker_file = tmp_path / "start_process_called.txt"
    runner = tmp_path / "toast_test.ps1"
    runner.write_text(
        snippet
        + f"""
$notifyLang = 'en'
$logPath = '{tmp_path / "sync.log"}'
. '{ROOT / "scripts" / "sync-log-view.ps1"}'
function Start-Process {{
  param($FilePath, $ArgumentList, $WindowStyle, [switch]$Wait)
  Set-Content -LiteralPath '{marker_file}' -Value $FilePath -Encoding UTF8
}}
Send-WindowsToast -Title 'Test' -Body 'Body' -Action 'open-log'
""",
        encoding="utf-8-sig",
    )
    res = subprocess.run([exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(runner)], capture_output=True, text=True, timeout=20)
    assert res.returncode == 0, res.stdout + res.stderr
    assert marker_file.exists() is expect_subprocess


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell test")
def test_fast_check_invokes_python_directly_when_available(tmp_path):
    exe = shutil.which("powershell.exe")
    if not exe:
        pytest.skip("powershell.exe not installed")

    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy(ROOT / "scripts" / "sync-log-view.ps1", scripts / "sync-log-view.ps1")
    args_log = tmp_path / "py_args.txt"
    agent_log = tmp_path / "agent_calls.txt"
    mock_py = tmp_path / "mock_python.cmd"
    # Records every Python call. The passive CLiC tab probe gets a safe "absent" state; everything else
    # gets the fast-check "unchanged" result. Nothing touches a browser or the network.
    mock_py.write_text(
        "@echo off\r\n"
        f'echo %* >> "{args_log}"\r\n'
        'echo %* | findstr /C:"mmu_agent.clic_tab_state" >nul\r\n'
        "if not errorlevel 1 goto probe\r\n"
        'echo {"status":"unchanged","changed":false,"elapsed_ms":12}\r\n'
        "exit /b 0\r\n"
        ":probe\r\n"
        'echo {"status":"ok","clic_tab_state":"absent"}\r\n'
        "exit /b 0\r\n",
        encoding="ascii",
    )
    # agent.ps1 may only be used for the read-only snapshot-status (reported fresh); anything else fails the test.
    (scripts / "agent.ps1").write_text(
        f"""
Add-Content -LiteralPath '{agent_log}' -Value ([string]$args[0]) -Encoding UTF8
if ($args[0] -eq 'snapshot-status') {{
  Write-Output '{{"last_successful_sync":1700000000,"last_error":null,"paused":false,"freshness":"fresh_snapshot","age_seconds":60}}'
  exit 0
}}
throw 'agent.ps1 should only be invoked for snapshot-status when python is available'
""",
        encoding="utf-8",
    )

    real_sync = (ROOT / "scripts" / "scheduled-sync.ps1").read_text(encoding="utf-8-sig")
    marker = "function Parse-StepOutput"
    assert marker in real_sync
    override_py = f"function Get-MmuPython {{ '{mock_py}' }}\n"
    sync_path = scripts / "scheduled-sync.ps1"
    sync_path.write_text(real_sync.replace(marker, override_py + marker, 1), encoding="utf-8-sig")

    env = {**os.environ, "LOCALAPPDATA": str(tmp_path)}
    res = subprocess.run(
        [exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", f"& '{sync_path}' -FastCheck"],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res.returncode == 0, res.stdout + res.stderr
    recorded = [line.strip() for line in args_log.read_text(encoding="ascii").splitlines() if line.strip()]
    assert "-I -m mmu_agent.fast_check --cdp-url http://127.0.0.1:9224" in recorded[0]
    assert any("-I -m mmu_agent.clic_tab_state --cdp-url http://127.0.0.1:9224" in line for line in recorded)
    assert not any("mmu_agent.clic_sync" in line for line in recorded)
    agent_calls = [line.strip() for line in agent_log.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    assert agent_calls == ["snapshot-status"]
    log = tmp_path / "MMU-Academic-Agent" / "runtime" / "scheduled-sync.log"
    entries = [json.loads(line) for line in log.read_text(encoding="utf-8-sig").splitlines()]
    assert [e["step"] for e in entries] == ["start", "fast-check", "clic-tab-check", "snapshot-status", "complete"]
    assert entries[1]["status"] == "unchanged"
    assert entries[1]["changed"] is False
    assert entries[2]["status"] == "absent"
    assert entries[3]["status"] == "fresh_snapshot"
    assert entries[4]["skipped_full_sync"] is True
