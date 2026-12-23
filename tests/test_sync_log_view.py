import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SHELL = shutil.which("powershell.exe") or shutil.which("pwsh")
pytestmark = pytest.mark.skipif(not SHELL, reason="PowerShell is required")


def _run_view(tmp_path, language):
    env = {**os.environ, "VIEW_SCRIPT": str(ROOT / "scripts/sync-log-view.ps1"),
           "LOG_FILE": str(tmp_path / "sync.log"), "VIEW_FILE": str(tmp_path / "view.txt"), "LANGUAGE": language}
    command = ". $env:VIEW_SCRIPT; Write-MmuReadableSyncLog -LogPath $env:LOG_FILE -OutputPath $env:VIEW_FILE -Language $env:LANGUAGE | Out-Null"
    result = subprocess.run([SHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", command],
                            env=env, capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
    return (tmp_path / "view.txt").read_text(encoding="utf-8-sig")


@pytest.mark.parametrize("language", ["zh", "en"])
def test_readable_view_preserves_machine_log(tmp_path, language):
    entries = [
        {"step": "start", "status": "running", "run_id": "abc", "timestamp": "2026-12-23T12:00:00+00:00"},
        {"step": "outlook-sync", "status": "error", "error": "outlook_login_required", "secret": "private content"},
        {"step": "calendar-write", "status": "error", "error": "gcalendar_auth_required", "events_may_exist_in_calendar": True, "created_count": 2},
    ]
    log = tmp_path / "sync.log"
    original = "\n".join(map(json.dumps, entries)) + "\ninvalid json\n"
    log.write_text(original, encoding="utf-8")
    view = _run_view(tmp_path, language)
    assert log.read_text(encoding="utf-8") == original
    assert (tmp_path / "view.txt").read_bytes().startswith(b"\xef\xbb\xbf")
    assert "{" not in view and "private content" not in view and "abc" not in view
    assert ("同步记录" if language == "zh" else "sync log") in view
    assert ("Outlook 需要重新登录" if language == "zh" else "Outlook sign-in required") in view
    assert "Google Calendar" in view
    assert ("无法解析的记录" if language == "zh" else "Unreadable records") in view


def test_readable_view_without_log(tmp_path):
    assert "No sync records yet" in _run_view(tmp_path, "en")
