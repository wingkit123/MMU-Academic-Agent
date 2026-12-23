import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell compatibility")
@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh"])
def test_all_powershell_scripts_parse(shell):
    executable = shutil.which(shell)
    if not executable:
        pytest.skip(f"{shell} not installed")
    command = ("$bad=@(); Get-ChildItem -LiteralPath $env:MMU_TEST_SCRIPTS -Filter '*.ps1' | ForEach-Object { "
               "$e=$null; $t=$null; [System.Management.Automation.Language.Parser]::ParseFile($_.FullName,[ref]$t,[ref]$e) | Out-Null; "
               "if ($e.Count) { $bad += $_.Name; $e | ForEach-Object { Write-Output $_.Message } } }; if ($bad.Count) { exit 1 }")
    env = {**os.environ, "MMU_TEST_SCRIPTS": str(ROOT / "scripts")}
    result = subprocess.run([executable, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command], env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.skipif(os.name != "nt" or not shutil.which("pwsh"), reason="Windows PowerShell 7 launcher")
def test_cmd_propagates_powershell_failure(tmp_path):
    shutil.copy(ROOT / "mmu.cmd", tmp_path / "mmu.cmd")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "agent.ps1").write_text("exit 7", encoding="ascii")
    result = subprocess.run([os.environ["COMSPEC"], "/c", str(tmp_path / "mmu.cmd")], capture_output=True, timeout=30)
    assert result.returncode == 7


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell test")
@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh"])
def test_run_now_reads_new_run_after_log_rollover(tmp_path, shell):
    if not shutil.which(shell):
        pytest.skip(f"{shell} not installed")
    log = tmp_path / "MMU-Academic-Agent" / "runtime" / "scheduled-sync.log"
    log.parent.mkdir(parents=True)
    log.write_text("\n".join(json.dumps({"run_id": "old", "step": "old"}) for _ in range(2000)) + "\n", encoding="utf-8")
    runner = r'''
function Get-ScheduledTask { param($TaskName, $ErrorAction) @{ State='Ready' } }
function Get-ScheduledTaskInfo { param($TaskName) @{ LastTaskResult=0; LastRunTime=(Get-Date) } }
function Start-Sleep { param($Seconds) }
function Start-ScheduledTask {
  param($TaskName)
  $log = Join-Path $env:LOCALAPPDATA 'MMU-Academic-Agent\runtime\scheduled-sync.log'
  $lines = @(Get-Content -LiteralPath $log)
  $lines = @($lines[-1998..-1]) + @('{"run_id":"new","step":"start","status":"running"}', '{"run_id":"new","step":"complete","status":"ok"}')
  Set-Content -LiteralPath $log -Value $lines -Encoding UTF8
}
& $env:MMU_TEST_SCHEDULE -RunNow -TimeoutMinutes 1
'''
    env = {**os.environ, "LOCALAPPDATA": str(tmp_path), "MMU_TEST_SCHEDULE": str(ROOT / "scripts/install-schedule.ps1")}
    result = subprocess.run([shutil.which(shell), "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", runner], env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout)["status"] == "ok"


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell test")
@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh"])
def test_scheduled_partial_failure_is_not_reported_as_skip(tmp_path, shell):
    if not shutil.which(shell):
        pytest.skip(f"{shell} not installed")
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy(ROOT / "scripts/scheduled-sync.ps1", scripts / "scheduled-sync.ps1")
    shutil.copy(ROOT / "scripts/sync-log-view.ps1", scripts / "sync-log-view.ps1")
    (scripts / "agent.ps1").write_text(r'''
param([Parameter(ValueFromRemainingArguments=$true)]$Rest)
if ($Rest[0] -eq 'calendar-sync') {
  Write-Output '{"status":"partial_failure","error":"gcalendar_unavailable","failed_stage":"calendar-write","created_count":1,"updated_count":0,"events_may_exist_in_calendar":true}'
  exit 1
}
Write-Output '{"status":"ok"}'
exit 0
''', encoding="utf-8")
    runner = "function Start-Process { param($FilePath,$ArgumentList,$WindowStyle,[switch]$Wait) }; & $env:MMU_TEST_SYNC"
    env = {**os.environ, "LOCALAPPDATA": str(tmp_path), "MMU_TEST_SYNC": str(scripts / "scheduled-sync.ps1")}
    result = subprocess.run([shutil.which(shell), "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", runner], env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 1, result.stdout + result.stderr
    log = tmp_path / "MMU-Academic-Agent" / "runtime" / "scheduled-sync.log"
    entries = [json.loads(line) for line in log.read_text(encoding="utf-8-sig").splitlines()]
    assert any(e["step"] == "calendar-write" and e["status"] == "error" for e in entries)
    assert entries[-1]["step"] == "complete" and entries[-1]["status"] == "error"


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell test")
@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh"])
def test_run_now_rejects_already_running_task(tmp_path, shell):
    if not shutil.which(shell):
        pytest.skip(f"{shell} not installed")
    runner = r'''
function Get-ScheduledTask { param($TaskName, $ErrorAction) @{ State='Running' } }
function Start-ScheduledTask { throw 'must not start an already running task' }
& $env:MMU_TEST_SCHEDULE -RunNow
'''
    env = {**os.environ, "LOCALAPPDATA": str(tmp_path), "MMU_TEST_SCHEDULE": str(ROOT / "scripts/install-schedule.ps1")}
    result = subprocess.run([shutil.which(shell), "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", runner], env=env, capture_output=True, text=True, timeout=20)
    assert result.returncode == 1
    assert json.loads(result.stdout)["status"] == "already_running"


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell test")
@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh"])
def test_reinstall_preserves_existing_optional_switches(tmp_path, shell):
    if not shutil.which(shell):
        pytest.skip(f"{shell} not installed")
    runner = r'''
function Get-ScheduledTask { param($TaskName,$ErrorAction) @{ Actions=@(@{ Arguments='-File x -IncludeOutlook -SkipCalendar' }) } }
function New-ScheduledTaskAction { param($Execute,$Argument,$WorkingDirectory) $script:captured=$Argument; return @{ Arguments=$Argument } }
function New-ScheduledTaskTrigger { param([switch]$Daily,[switch]$Weekly,$DaysOfWeek,$At) $atStr = if ($At -is [datetime]) { $At.ToString('HH:mm') } else { [string]$At }; $global:triggers += "$(if ($Daily) {'daily'} else {'weekly'})@$atStr"; return @{} }
function New-ScheduledTaskSettingsSet { param([switch]$StartWhenAvailable,[switch]$AllowStartIfOnBatteries,[switch]$DontStopIfGoingOnBatteries,$ExecutionTimeLimit,$MultipleInstances) return @{} }
function New-ScheduledTaskPrincipal { param($UserId,$LogonType,$RunLevel) return @{} }
function Unregister-ScheduledTask { throw "Unexpected task removal" }
function Register-ScheduledTask { param($TaskName,$Action,$Trigger,$Settings,$Principal,$Description,[switch]$Force) }
function Get-ScheduledTaskInfo { param($TaskName) @{ NextRunTime=$null } }
$global:triggers = @()
& $env:MMU_TEST_SCHEDULE
Write-Output "CAPTURED:$script:captured"
Write-Output "TRIGGERS:$($global:triggers -join ',')"
'''
    for name in ("install-schedule.ps1", "scheduled-sync.ps1"):
        shutil.copy(ROOT / "scripts" / name, tmp_path / name)
    (tmp_path / "toast-protocol.ps1").write_text("function Set-MmuToastProtocol {}", encoding="ascii")
    env = {**os.environ, "LOCALAPPDATA": str(tmp_path), "MMU_TEST_SCHEDULE": str(tmp_path / "install-schedule.ps1")}
    result = subprocess.run([shutil.which(shell), "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", runner], env=env, capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout.splitlines()[0])
    assert payload["include_outlook"] is True and payload["skip_calendar"] is True
    # Review 2026-12-11: every day at 09:00 and 21:00, not Wed/Fri/Sun.
    assert "TRIGGERS:daily@09:00,daily@21:00" in result.stdout
    assert payload["schedule"].startswith("Daily 09:00 and 21:00")


def test_mmu_cmd_wrapper_falls_back_to_windows_powershell():
    cmd_path = ROOT / "mmu.cmd"
    assert cmd_path.is_file()
    text = cmd_path.read_text(encoding="utf-8")
    assert "scripts\\agent.ps1" in text
    assert "pwsh" in text
    assert "powershell.exe" in text
    assert "-ExecutionPolicy Bypass" in text


def test_mcp_json_example_is_valid_claude_code_template():
    example_path = ROOT / ".mcp.json.example"
    assert example_path.is_file()
    data = json.loads(example_path.read_text(encoding="utf-8"))
    server = data["mcpServers"]["mmu-ebwise"]
    assert server["command"].endswith("python.exe")
    assert server["args"] == ["-I", "-m", "mmu_agent.local_snapshot_stdio"]


def test_powershell_scripts_do_not_hard_require_pwsh():
    for rel in ("scripts/agent.ps1", "scripts/install-schedule.ps1", "scripts/scheduled-sync.ps1"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "& pwsh " not in text, f"{rel} should not hardcode '& pwsh'"
        assert "Get-Command pwsh -ErrorAction Stop" not in text, f"{rel} should fall back to powershell.exe"
        assert "powershell.exe" in text


def test_launch_browser_quotes_user_data_dir_for_paths_with_spaces():
    text = (ROOT / "scripts/launch-browser.ps1").read_text(encoding="utf-8")
    assert '--user-data-dir=`"$ProfileDir`"' in text


def test_agent_exposes_setup_doctor_and_enroll():
    agent = (ROOT / "scripts/agent.ps1").read_text(encoding="utf-8")
    for action in ("'setup'", "'doctor'", "'enroll'"):
        assert action in agent
    setup = (ROOT / "scripts/setup.ps1").read_text(encoding="utf-8")
    assert "mmu_agent.doctor" in setup and "enroll" in setup and "verify-account" in setup


def test_readme_starts_from_the_repo_folder_and_uses_participants_for_the_id():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "cd D:\\path\\to\\MMU-Academic-Agent" in readme
    assert "Participants" in readme and "Forum posts" not in readme
    assert "WinError 17" in readme


def test_calendar_guide_documents_gcalendar_preview_gate_and_syllabus():
    guide = (ROOT / "docs/CALENDAR.md").read_text(encoding="utf-8")
    for needle in ("gcalendar auth login", "-Preview", "last_refresh_failed_auth", "partial_failure",
                   "syllabus-import", "set-week1", "-RunNow", "-IncludeOutlook"):
        assert needle in guide
    agent = (ROOT / "scripts/agent.ps1").read_text(encoding="utf-8")
    for action in ("'syllabus-import'", "'syllabus-list'", "'syllabus-remove'", "'set-week1'"):
        assert action in agent
    schedule = (ROOT / "scripts/install-schedule.ps1").read_text(encoding="utf-8")
    assert "[switch]$RunNow" in schedule and "Start-ScheduledTask" in schedule
    sync = (ROOT / "scripts/scheduled-sync.ps1").read_bytes()
    assert sync.startswith(b"\xef\xbb\xbf")  # Chinese toast text needs a BOM for Windows PowerShell 5.1
    for step in (b"'refresh'", b"'deep-sync'", b"'calendar-write'", b"'state-save'", b"run_id"):
        assert step in sync


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell test")
def test_help_menu_is_short_and_lists_everything_only_with_all():
    agent = str(ROOT / "scripts/agent.ps1")
    base = [shutil.which("powershell.exe"), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", agent]
    for args in ([], ["help"]):
        result = subprocess.run(base + args, capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, result.stderr
        assert "calendar-sync" in result.stdout and "schedule -RunNow" in result.stdout
        assert "calendar-sync -Preview" not in result.stdout
        assert "probe-other-attachment" not in result.stdout
        assert "ValidateSet" not in result.stdout + result.stderr
    full = subprocess.run(base + ["help", "-All"], capture_output=True, text=True, timeout=30)
    assert full.returncode == 0 and "probe-other-attachment" in full.stdout
    unknown = subprocess.run(base + ["no-such-command"], capture_output=True, text=True, timeout=30)
    assert unknown.returncode == 2 and "mmu.cmd help" in unknown.stderr


def test_user_facing_schedule_hints_use_the_bypass_wrapper():
    # A plain .\scripts\install-schedule.ps1 is blocked by the default Restricted execution policy.
    for rel in ("README.md", "docs/CALENDAR.md", "mmu_agent/doctor.py", "scripts/install-schedule.ps1"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert ".\\scripts\\install-schedule.ps1" not in text.replace("\\\\", "\\"), rel
    assert "mmu.cmd schedule" in (ROOT / "mmu_agent/doctor.py").read_text(encoding="utf-8")


def test_doctor_links_scheduled_task_to_closed_dedicated_window(monkeypatch):
    from mmu_agent import doctor

    monkeypatch.setattr(doctor, "check_python", lambda: doctor._check("python", doctor.OK, "ok"))
    monkeypatch.setattr(doctor, "check_node", lambda: doctor._check("node", doctor.OK, "ok"))
    monkeypatch.setattr(doctor, "check_browser", lambda url: [
        doctor._check("browser", doctor.OK, "Chrome found"),
        doctor._check("dedicated_window", doctor.WARN, "Dedicated Chrome/Edge window is not running", "Run: mmu.cmd start-browser"),
    ])
    monkeypatch.setattr(doctor, "check_app_data", lambda: doctor._check("app_data", doctor.OK, "ok"))
    monkeypatch.setattr(doctor, "check_dpapi", lambda: doctor._check("dpapi", doctor.OK, "ok"))
    monkeypatch.setattr(doctor, "check_account", lambda: doctor._check("account", doctor.OK, "ok"))
    monkeypatch.setattr(doctor, "check_snapshot", lambda: doctor._check("snapshot", doctor.OK, "ok"))
    monkeypatch.setattr(doctor, "check_gcalendar", lambda: doctor._check("gcalendar", doctor.INFO, "ok"))
    monkeypatch.setattr(doctor, "check_schedule", lambda: doctor._check("schedule", doctor.INFO, "Background sync task is installed"))

    report = doctor.run()
    win = next(c for c in report["checks"] if c["name"] == "dedicated_window")
    assert "09:00/21:00" in win["detail"]
    assert "minimized" in win["hint"]


def test_setup_does_not_contradict_scheduled_browser_requirement():
    setup = (ROOT / "scripts/setup.ps1").read_text(encoding="utf-8")
    assert "Close the dedicated browser window when you are done syncing." not in setup
    assert "minimized" in setup and "schedule" in setup


def test_setup_suggests_calendar_sync_after_deep_sync_retry():
    setup = (ROOT / "scripts/setup.ps1").read_text(encoding="utf-8")
    assert "$results['calendar-sync'] -eq 'skipped (deep-sync failed)' -and $results['calendar-auth'] -like 'ok*'" in setup
    assert "'   1. .\\mmu.cmd deep-sync'" in setup
    assert "'   2. .\\mmu.cmd calendar-sync'" in setup


def test_setup_next_steps_say_calendar_auto_sync_is_on_and_put_pending_calendar_first():
    setup = (ROOT / "scripts/setup.ps1").read_text(encoding="utf-8")
    assert "Sync it by hand any time" not in setup
    assert "auto-sync is ON (synced now, then daily at 09:00 & 21:00). Nothing to do." in setup
    assert "'ok (auto 09:00 & 21:00)'" in setup
    assert "Google Calendar is NOT connected yet." in setup
    assert "auto-sync is OFF." in setup
    assert "if ($calFirst) { . $writeCalendarStep }" in setup
    # The calendar status must be decided after the schedule install, before the summary prints.
    assert setup.index("$calAutoScheduled =") < setup.index("Write-Step '7/7' 'Summary'")


@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh"])
def test_toast_allowlist(shell):
    if not shutil.which(shell):
        pytest.skip("shell missing")
    runner = r"""
foreach ($action in 'open-ebwise','open-clic','open-outlook','open-log','start-browser') {
  foreach ($suffix in '','/') {
    $result = & $env:HANDLER "mmu-agent://action/$action$suffix" -ValidateOnly
    if ($LASTEXITCODE -or $result -cne $action) {exit 11}
  }
}
foreach ($bad in 'calc','open-ebwise;whoami','open-ebwise&calc','open-log//','open-log?x','open-log%00') {
  & $env:HANDLER "mmu-agent://action/$bad" -ValidateOnly
  if (-not $LASTEXITCODE) {exit 12}
}
foreach ($uri in 'https://evil.com','') {
  & $env:HANDLER -Uri $uri -ValidateOnly
  if (-not $LASTEXITCODE) {exit 13}
}
exit 0
"""
    result = subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", runner],
        env={**os.environ, "HANDLER": str(ROOT / "scripts/toast-action.ps1")}, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr


def test_protocol_registration_uses_fixed_file_and_per_user_key():
    text = (ROOT / "scripts/toast-protocol.ps1").read_text()
    assert r"HKCU:\Software\Classes\mmu-agent" in text
    assert '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{1}" -Uri "%1"' in text
    assert "URL Protocol" in text and "$owner -ne $handler" in text


@pytest.mark.parametrize("shell,flag", [("powershell.exe", "-CheckOnly"), ("pwsh", "-DryRun")])
def test_bootstrap_dry_run(tmp_path, shell, flag):
    if not shutil.which(shell):
        pytest.skip("shell missing")
    wrapper = (ROOT / "bootstrap.cmd").read_text()
    assert "pwsh" in wrapper and "powershell.exe" in wrapper
    assert wrapper.count("-NoProfile -ExecutionPolicy Bypass") == 2
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    path = scripts / "bootstrap.ps1"
    shutil.copy(ROOT / "scripts/bootstrap.ps1", path)
    before = set(tmp_path.rglob("*"))
    result = subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(path), flag],
                            env={**os.environ, "LOCALAPPDATA": str(tmp_path)}, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert b"Check only. No changes" in result.stdout and b"Create venv: True" in result.stdout
    assert set(tmp_path.rglob("*")) == before


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell test")
@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh"])
def test_setup_live_sync_step_reads_exit_code_in_ps51_and_pwsh(tmp_path, shell):
    exe = shutil.which(shell)
    if not exe:
        pytest.skip(f"{shell} not installed")
    fake_agent = tmp_path / "agent.ps1"
    fake_agent.write_text(
        "param([string]$Action, [int]$CdpPort = 9224)\n"
        "if ($Action -eq 'refresh') { Write-Output '{\"status\":\"ok\"}'; exit 0 }\n"
        "Write-Output '{\"status\":\"unavailable\"}'; exit 3\n",
        encoding="utf-8",
    )
    runner = r'''
$tokens = $null; $errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($env:MMU_SETUP_PS1, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw "parse error" }
foreach ($fn in $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -in @('Format-Elapsed','Render-SyncBoard','Invoke-LiveSyncStep') }, $true)) {
  Invoke-Expression $fn.Extent.Text
}
$agent = $env:MMU_FAKE_AGENT
$psExe = $env:MMU_SHELL_EXE
$CdpPort = 9224
$results = [ordered]@{}
$okStep = [pscustomobject]@{ Key='refresh'; Label='eBwise Refresh'; Action='refresh'; Status='Waiting'; Elapsed=[TimeSpan]::Zero; ExitCode=$null; Output=''; Required=$true; Retry='.\mmu.cmd refresh' }
$failStep = [pscustomobject]@{ Key='deep-sync'; Label='Course Deep Sync'; Action='deep-sync'; Status='Waiting'; Elapsed=[TimeSpan]::Zero; ExitCode=$null; Output=''; Required=$false; Retry='.\mmu.cmd deep-sync' }
$steps = @($okStep, $failStep)
$watch = [System.Diagnostics.Stopwatch]::StartNew()
$lines = 0
$okCode = Invoke-LiveSyncStep -Step $okStep -Steps $steps -TotalWatch $watch -Interactive $false -BoardLines ([ref]$lines)
$failCode = Invoke-LiveSyncStep -Step $failStep -Steps $steps -TotalWatch $watch -Interactive $false -BoardLines ([ref]$lines)
[pscustomobject]@{
  ok_code = $okCode; ok_status = $okStep.Status; ok_out = $okStep.Output
  fail_code = $failCode; fail_status = $failStep.Status
} | ConvertTo-Json -Compress
'''
    env = {
        **os.environ,
        "MMU_SETUP_PS1": str(ROOT / "scripts/setup.ps1"),
        "MMU_FAKE_AGENT": str(fake_agent),
        "MMU_SHELL_EXE": exe,
    }
    result = subprocess.run([exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", runner], env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout.strip().splitlines()[-1])
    assert payload["ok_code"] == 0 and payload["ok_status"] == "Completed"
    assert '{"status":"ok"}' in payload["ok_out"]
    assert payload["fail_code"] == 3 and payload["fail_status"] == "Failed"


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell test")
@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh"])
def test_setup_gcal_oauth_detection(tmp_path, shell):
    exe = shutil.which(shell)
    if not exe:
        pytest.skip(f"{shell} not installed")
    repo_dir = tmp_path / "repo"
    runtime_dir = tmp_path / "runtime"
    repo_dir.mkdir()
    runtime_dir.mkdir()
    runner = r'''
$tokens = $null; $errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($env:MMU_SETUP_PS1, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw "parse error" }
foreach ($fn in $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq 'Test-GcalOAuthConfigured' }, $true)) {
  Invoke-Expression $fn.Extent.Text
}
$env:MMU_GCAL_CLIENT_ID = ''
$none = Test-GcalOAuthConfigured -RepoDir $env:MMU_REPO -RuntimeDir $env:MMU_RUNTIME
Set-Content -LiteralPath (Join-Path $env:MMU_REPO 'gcal-client-secrets.json') -Value '{}' -Encoding UTF8
$bundled = Test-GcalOAuthConfigured -RepoDir $env:MMU_REPO -RuntimeDir $env:MMU_RUNTIME
Remove-Item -LiteralPath (Join-Path $env:MMU_REPO 'gcal-client-secrets.json') -Force
Set-Content -LiteralPath (Join-Path $env:MMU_RUNTIME 'gcal-client-secrets.json') -Value '{}' -Encoding UTF8
$local = Test-GcalOAuthConfigured -RepoDir $env:MMU_REPO -RuntimeDir $env:MMU_RUNTIME
[pscustomobject]@{ none = $none; bundled = $bundled; local = $local } | ConvertTo-Json -Compress
'''
    env = {
        **os.environ,
        "MMU_SETUP_PS1": str(ROOT / "scripts/setup.ps1"),
        "MMU_REPO": str(repo_dir),
        "MMU_RUNTIME": str(runtime_dir),
    }
    result = subprocess.run([exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", runner], env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout.strip().splitlines()[-1])
    assert payload == {"none": False, "bundled": True, "local": True}


def test_readme_one_prompt_prefers_windows_release_zip():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "releases/latest" in readme
    assert "MMU-Academic-Agent-*-windows.zip" in readme


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell test")
@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh"])
def test_install_schedule_falls_back_when_principal_rejected(tmp_path, shell):
    if not shutil.which(shell):
        pytest.skip(f"{shell} not installed")
    src = (ROOT / "scripts" / "install-schedule.ps1").read_text(encoding="utf-8")
    assert "-UserId $env:USERNAME" not in src
    assert "[System.Security.Principal.WindowsIdentity]::GetCurrent()" in src
    assert "[datetime]::Today.AddHours(9)" in src
    assert "[datetime]::Today.AddHours(21)" in src

    runner = r'''
function Get-ScheduledTask { param($TaskName,$ErrorAction) $null }
function New-ScheduledTaskAction { param($Execute,$Argument,$WorkingDirectory) return @{ Arguments=$Argument } }
function New-ScheduledTaskTrigger { param([switch]$Daily,$At) return @{} }
function New-ScheduledTaskSettingsSet { param([switch]$StartWhenAvailable,[switch]$AllowStartIfOnBatteries,[switch]$DontStopIfGoingOnBatteries,$ExecutionTimeLimit,$MultipleInstances) return @{} }
function New-ScheduledTaskPrincipal { param($UserId,$LogonType,$RunLevel) return @{ UserId=$UserId } }
$global:attempts = 0
function Register-ScheduledTask {
  param($TaskName,$Action,$Trigger,$Settings,$Principal,$Description,[switch]$Force)
  $global:attempts++
  if ($null -ne $Principal) { throw 'The parameter is incorrect.' }
}
function Get-ScheduledTaskInfo { param($TaskName) @{ NextRunTime=$null } }
& $env:MMU_TEST_SCHEDULE
Write-Output "ATTEMPTS:$global:attempts"
'''
    for name in ("install-schedule.ps1", "scheduled-sync.ps1"):
        shutil.copy(ROOT / "scripts" / name, tmp_path / name)
    (tmp_path / "toast-protocol.ps1").write_text("function Set-MmuToastProtocol {}", encoding="ascii")
    env = {**os.environ, "LOCALAPPDATA": str(tmp_path), "MMU_TEST_SCHEDULE": str(tmp_path / "install-schedule.ps1")}
    result = subprocess.run([shutil.which(shell), "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", runner], env=env, capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout.splitlines()[0])
    assert payload["status"] == "registered"
    assert "ATTEMPTS:3" in result.stdout



