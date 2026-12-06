import json
import os
import socket
import subprocess
import sys
import time
import httpx
import pytest
from mmu_agent import operations


def test_mock_start_overrides_inherited_live_environment(monkeypatch):
    monkeypatch.setenv("MMU_BACKEND", "ego")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setattr(sys, "argv", ["operations", "start-mock", "--port", "18788"])
    def fake_call(args, env):
        assert env["MMU_BACKEND"] == "mock"
        assert env["MMU_ALLOW_REAL_DATA"] == "no"
        assert args[-2:] == ["--port", "18788"]
        return 0
    monkeypatch.setattr(subprocess, "call", fake_call)
    with pytest.raises(SystemExit) as result: operations.main()
    assert result.value.code == 0


def test_status_does_not_claim_service_is_running(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["operations", "status"])
    operations.main()
    assert json.loads(capsys.readouterr().out)["server_status"] == "not_tracked"


def test_mock_http_foreground_serves_loopback(monkeypatch):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = os.environ.copy()
    env["MMU_BACKEND"], env["MMU_ALLOW_REAL_DATA"] = "ego", "yes"
    proc = subprocess.Popen([sys.executable, "-m", "mmu_agent.operations", "start-mock", "--port", str(port)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    # operations spawns the foreground server as its child; terminate both explicitly.
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                response = httpx.get(f"http://127.0.0.1:{port}/mcp", timeout=.5)
                break
            except httpx.TransportError:
                if proc.poll() is not None: pytest.fail("mock server failed to start")
                time.sleep(.1)
        else:
            pytest.fail("mock server did not start")
        assert response.status_code in (400, 405, 406)
    finally:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=10, check=False)
        proc.wait(timeout=10)
