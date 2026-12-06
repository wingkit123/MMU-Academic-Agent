"""Prepare a synthetic-only tunnel process; connection requires explicit approval."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

TUNNEL_ID = "tunnel_6b0c76e1f7c0819193d8702771d4635f"
KEY_ENV = "MMU_TUNNEL_RUNTIME_KEY"
WINDOWS_ENV = ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA")


def child_environment(source):
    env = {name: source[name] for name in WINDOWS_ENV if source.get(name)}
    if not source.get(KEY_ENV):
        raise ValueError("Set MMU_TUNNEL_RUNTIME_KEY locally before connecting.")
    env[KEY_ENV] = source[KEY_ENV]
    return env


def main():
    parser = argparse.ArgumentParser(
        description="Prepare a mock-only tunnel. Default is offline; --connect requires separate user approval.",
        epilog="Examples: python -m mmu_agent.mock_tunnel ; python -m mmu_agent.mock_tunnel --connect",
    )
    parser.add_argument("--connect", action="store_true", help="Connect the existing tunnel using synthetic data only, after approval")
    args = parser.parse_args()
    if not args.connect:
        print("Offline preview: fixed existing tunnel, isolated mock stdio, loopback health; no connection made.")
        return 0
    try:
        env = child_environment(os.environ)
        local = Path(env["LOCALAPPDATA"])
        binary = local / "MMU-Academic-Agent" / "tools" / "tunnel-client-v0.0.21" / "tunnel-client.exe"
        python = Path(sys.executable).resolve()
        project = Path(__file__).resolve().parent.parent
        expected_python = (project / ".venv" / "Scripts" / "python.exe").resolve()
        if not binary.is_file() or not python.is_file() or python != expected_python or '"' in str(python):
            raise ValueError("Expected local tunnel client and project Python are required.")
        command = f'"{python.as_posix()}" -I -m mmu_agent.mock_stdio'
        config = {
            "config_version": 1,
            "control_plane": {"base_url": "https://api.openai.com", "tunnel_id": TUNNEL_ID, "api_key": f"env:{KEY_ENV}"},
            "health": {"listen_addr": "127.0.0.1:0"},
            "admin_ui": {"open_browser": False},
            "mcp": {"commands": [{"channel": "main", "command": command}]},
        }
        directory = local / "MMU-Academic-Agent" / "runtime"
        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="mock-tunnel-", dir=directory) as temp:
            config_path = Path(temp) / "config.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            return subprocess.call([str(binary), "run", "--config", str(config_path)], env=env, cwd=project)
    except (KeyError, OSError, ValueError) as exc:
        print(f"mock_tunnel_unavailable: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
