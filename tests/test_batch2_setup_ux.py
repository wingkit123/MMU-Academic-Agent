import http.server
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


class _MockCdpState:
    def __init__(self, initial_urls):
        self.targets = [{"type": "page", "url": u} for u in initial_urls]
        self.opened = []


def _start_mock_cdp(initial_urls):
    state = _MockCdpState(initial_urls)

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path == "/json/version":
                self._json({"Browser": "Chrome/Mock"})
            elif self.path == "/json/list":
                self._json(state.targets)
            elif self.path.startswith("/json/new?"):
                from urllib.parse import unquote
                url = unquote(self.path.split("?", 1)[1])
                state.opened.append(url)
                state.targets.append({"type": "page", "url": url})
                self._json({"type": "page", "url": url})
            else:
                self.send_error(404)

        def do_PUT(self):
            return self.do_GET()

        def _json(self, obj):
            body = json.dumps(obj).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, state


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell test")
@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh"])
def test_launch_browser_opens_missing_tabs_when_already_running(shell):
    exe = shutil.which(shell)
    if not exe:
        pytest.skip(f"{shell} not installed")
    server, state = _start_mock_cdp(["https://ebwise.mmu.edu.my/my/"])
    try:
        port = server.server_port
        result = subprocess.run(
            [
                exe, "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(ROOT / "scripts" / "launch-browser.ps1"),
                "-Port", str(port), "-IncludeClic", "-IncludeOutlook", "-IncludeTeams",
            ],
            capture_output=True, text=True, timeout=20,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        payload = json.loads(result.stdout.strip().splitlines()[-1])
        assert payload["status"] == "already_running"
        assert "ebwise" in payload["reused_tabs"]
        assert set(payload["opened_tabs"]) == {"clic", "outlook", "teams"}
        assert len(state.opened) == 3
        assert payload["ebwise_tab_count"] == 1
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell test")
@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh"])
def test_launch_browser_defaults_to_ebwise_outlook_and_teams(shell):
    exe = shutil.which(shell)
    if not exe:
        pytest.skip(f"{shell} not installed")
    server, state = _start_mock_cdp(["https://ebwise.mmu.edu.my/my/"])
    try:
        result = subprocess.run(
            [
                exe, "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(ROOT / "scripts" / "launch-browser.ps1"),
                "-Port", str(server.server_port),
            ],
            capture_output=True, text=True, timeout=20,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        payload = json.loads(result.stdout.strip().splitlines()[-1])
        assert payload["status"] == "already_running"
        assert payload["reused_tabs"] == ["ebwise"]
        assert set(payload["opened_tabs"]) == {"outlook", "teams"}
        assert set(state.opened) == {
            "https://outlook.office.com/mail/",
            "https://teams.cloud.microsoft/",
        }

        # Re-running when all three are already open reuses all of them without opening duplicates.
        second = subprocess.run(
            [
                exe, "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(ROOT / "scripts" / "launch-browser.ps1"),
                "-Port", str(server.server_port),
            ],
            capture_output=True, text=True, timeout=20,
        )
        assert second.returncode == 0, second.stdout + second.stderr
        payload2 = json.loads(second.stdout.strip().splitlines()[-1])
        assert set(payload2["reused_tabs"]) == {"ebwise", "outlook", "teams"}
        assert payload2["opened_tabs"] == []
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell test")
def test_launch_browser_ebwise_only_does_not_open_other_tabs_and_warns_duplicate_ebwise():
    exe = shutil.which("pwsh") or shutil.which("powershell.exe")
    server, state = _start_mock_cdp([
        "https://ebwise.mmu.edu.my/my/",
        "https://ebwise.mmu.edu.my/course/view.php?id=10",
    ])
    try:
        result = subprocess.run(
            [
                exe, "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(ROOT / "scripts" / "launch-browser.ps1"),
                "-Port", str(server.server_port), "-NoOutlook", "-NoTeams",
            ],
            capture_output=True, text=True, timeout=20,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        payload = json.loads(result.stdout.strip().splitlines()[-1])
        assert payload["opened_tabs"] == []
        assert state.opened == []
        assert payload["ebwise_tab_count"] == 2
        assert "Multiple eBwise tabs" in payload.get("warning", "")
    finally:
        server.shutdown()
        server.server_close()


def test_account_enroll_mismatch_guides_and_retries_without_leaking_id(monkeypatch, capsys):
    from mmu_agent import account_enroll
    from mmu_agent.client import MoodleError

    monkeypatch.setenv("MMU_BACKEND", "browser")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setattr(account_enroll, "detect_user_id", lambda: None)
    monkeypatch.setattr(account_enroll.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(account_enroll.sys.stderr, "isatty", lambda: True)

    answers = iter(["111111", "YES", "y", "222222", "YES"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))

    attempts = []

    class FakeBackend:
        def call(self, fn, _enrollment=None):
            attempts.append(_enrollment)
            if _enrollment == "111111":
                raise MoodleError("account_mismatch", "Mismatch")
            return {"status": "enrolled"}

    monkeypatch.setattr(account_enroll, "EgoBackend", FakeBackend)
    code = account_enroll.main([])
    captured = capsys.readouterr()
    assert code == 0
    assert attempts == ["111111", "222222"]
    assert "account_mismatch" in captured.err
    assert "Participants" in captured.err
    assert "111111" not in captured.out and "111111" not in captured.err
    assert "222222" not in captured.out and "222222" not in captured.err
    assert captured.out.strip() == "enrolled"


def test_doctor_browser_respects_disabled_clic_preference(monkeypatch, tmp_path):
    from mmu_agent import doctor

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    runtime = tmp_path / "MMU-Academic-Agent" / "runtime"
    runtime.mkdir(parents=True)
    (runtime / "user-preferences.json").write_text(
        json.dumps({
            "clic": {"attendance": False, "class_schedule": False, "examinations": False},
            "outlook": False,
            "teams": False,
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(doctor, "_browser_binary", lambda: Path("C:/Chrome/chrome.exe"))
    monkeypatch.setattr(
        doctor, "_get_json",
        lambda url, timeout=2: {"Browser": "Chrome"} if url.endswith("/version") else [{"type": "page", "url": "https://ebwise.mmu.edu.my/my/"}],
    )
    checks = doctor.check_browser("http://127.0.0.1:9224")
    clic_check = next(c for c in checks if c["name"] == "clic_tab")
    assert clic_check["status"] == doctor.INFO
    assert "disabled" in clic_check["detail"]
