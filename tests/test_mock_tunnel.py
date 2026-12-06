import json
import sys
from pathlib import Path

from mmu_agent import mock_tunnel


def test_preview_is_offline(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["mock_tunnel"])
    monkeypatch.setattr(mock_tunnel.subprocess, "call", lambda *a, **k: (_ for _ in ()).throw(AssertionError("connected")))
    assert mock_tunnel.main() == 0
    assert "no connection made" in capsys.readouterr().out


def test_connect_uses_fixed_mock_and_filtered_environment(monkeypatch, tmp_path):
    project = tmp_path / "project"
    python = project / ".venv" / "Scripts" / "python.exe"
    python.parent.mkdir(parents=True)
    python.touch()
    local = tmp_path / "local"
    binary = local / "MMU-Academic-Agent" / "tools" / "tunnel-client-v0.0.21" / "tunnel-client.exe"
    binary.parent.mkdir(parents=True)
    binary.touch()
    monkeypatch.setattr(mock_tunnel, "__file__", str(project / "mmu_agent" / "mock_tunnel.py"))
    monkeypatch.setattr(sys, "executable", str(python))
    monkeypatch.setattr(sys, "argv", ["mock_tunnel", "--connect"])
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setenv("MMU_TUNNEL_RUNTIME_KEY", "synthetic-secret")
    monkeypatch.setenv("MCP_COMMAND", "unsafe")
    monkeypatch.setenv("CONTROL_PLANE_TUNNEL_ID", "unsafe")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    def fake_call(args, *, env, cwd):
        assert args[:3] == [str(binary), "run", "--config"]
        config = json.loads(Path(args[3]).read_text(encoding="utf-8"))
        assert config["control_plane"]["tunnel_id"] == mock_tunnel.TUNNEL_ID
        assert config["control_plane"]["api_key"] == "env:MMU_TUNNEL_RUNTIME_KEY"
        assert config["mcp"]["commands"][0]["command"].endswith(' -I -m mmu_agent.mock_stdio')
        assert "synthetic-secret" not in json.dumps(config)
        assert not {"MCP_COMMAND", "CONTROL_PLANE_TUNNEL_ID", "MMU_ALLOW_REAL_DATA"} & env.keys()
        assert env["MMU_TUNNEL_RUNTIME_KEY"] == "synthetic-secret"
        assert cwd == project
        return 0
    monkeypatch.setattr(mock_tunnel.subprocess, "call", fake_call)
    assert mock_tunnel.main() == 0
    assert not list((local / "MMU-Academic-Agent" / "runtime").glob("mock-tunnel-*"))
