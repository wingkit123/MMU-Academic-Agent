import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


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
