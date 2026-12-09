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
