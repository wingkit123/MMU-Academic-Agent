import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PWSH = shutil.which("pwsh") or shutil.which("powershell")


def _extract_ps_function(script_path: Path, func_name: str) -> str:
    text = script_path.read_text(encoding="utf-8-sig")
    m = re.search(rf"(?ms)^function {re.escape(func_name)}\b.*?^\}}", text)
    assert m, f"Missing PowerShell function {func_name} in {script_path}"
    return m.group(0)


@pytest.mark.skipif(not PWSH, reason="PowerShell not available")
def test_set_dedicated_browser_memory_saver_chrome_and_edge(tmp_path):
    fn_src = _extract_ps_function(REPO / "scripts" / "launch-browser.ps1", "Set-DedicatedBrowserMemorySaver")

    chrome_profile = tmp_path / "chrome-prof"
    chrome_profile.mkdir()
    local_state = chrome_profile / "Local State"
    local_state.write_text(json.dumps({"os_crypt": {"encrypted_key": "keep-me"}}), encoding="utf-8")

    edge_profile = tmp_path / "edge-prof"
    (edge_profile / "Default").mkdir(parents=True)
    edge_prefs = edge_profile / "Default" / "Preferences"
    edge_prefs.write_text(json.dumps({"profile": {"name": "MMU"}}), encoding="utf-8")

    ps_script = (
        f"{fn_src}\n"
        f"Set-DedicatedBrowserMemorySaver -BrowserExe 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe' -UserProfileDir '{chrome_profile}'\n"
        f"Set-DedicatedBrowserMemorySaver -BrowserExe 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe' -UserProfileDir '{edge_profile}'\n"
    )
    res = subprocess.run([PWSH, "-NoProfile", "-Command", ps_script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr

    saved_chrome = json.loads(local_state.read_text(encoding="utf-8"))
    assert saved_chrome["os_crypt"]["encrypted_key"] == "keep-me"
    assert saved_chrome["performance_tuning"]["high_efficiency_mode"] == {"state": 2, "aggressiveness": 2}

    saved_edge = json.loads(edge_prefs.read_text(encoding="utf-8"))
    assert saved_edge["profile"]["name"] == "MMU"
    assert saved_edge["browser"]["sleeping_tabs_enabled"] is True


@pytest.mark.skipif(not PWSH, reason="PowerShell not available")
def test_login_toast_cooldown_throttles_and_clears(tmp_path):
    get_path_src = _extract_ps_function(REPO / "scripts" / "scheduled-sync.ps1", "Get-ToastCooldownPath")
    test_src = _extract_ps_function(REPO / "scripts" / "scheduled-sync.ps1", "Test-ToastCooldown")
    set_src = _extract_ps_function(REPO / "scripts" / "scheduled-sync.ps1", "Set-ToastCooldown")
    clear_src = _extract_ps_function(REPO / "scripts" / "scheduled-sync.ps1", "Clear-ToastCooldown")
    ps_script = (
        f"$runtimeDir = '{tmp_path}'\n"
        "$toastCooldownHours = 3.0\n"
        f"{get_path_src}\n{test_src}\n{set_src}\n{clear_src}\n"
        "$before = Test-ToastCooldown -Key 'outlook-login_required'\n"
        "Set-ToastCooldown -Key 'outlook-login_required'\n"
        "$during = Test-ToastCooldown -Key 'outlook-login_required'\n"
        "Clear-ToastCooldown -Key 'outlook-login_required'\n"
        "$after = Test-ToastCooldown -Key 'outlook-login_required'\n"
        "Write-Output (@($before, $during, $after) -join ',')\n"
    )
    res = subprocess.run([PWSH, "-NoProfile", "-Command", ps_script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr
    assert res.stdout.strip() == "False,True,False"


def test_scheduled_sync_contains_memory_trim_and_portal_expiry_toasts():
    src = (REPO / "scripts" / "scheduled-sync.ps1").read_text(encoding="utf-8-sig")
    assert "Invoke-DedicatedBrowserMemoryTrim" in src
    assert "EmptyWorkingSet" in src
    assert "outlook_login_required" in src
    assert "outlook_tab_not_found" in src
    assert "open-outlook" in src
    assert "teams_login_required" in src
    assert "teams_tab_not_found" in src
    assert "open-teams" in src
