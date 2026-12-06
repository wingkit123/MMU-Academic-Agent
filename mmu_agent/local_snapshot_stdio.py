"""Explicit local stdio-only entry point for read-only DPAPI snapshot MCP access."""
import os
import sys


def main():
    os.environ.pop("MMU_TUNNEL_RUNTIME_KEY", None)
    os.environ["MMU_BACKEND"] = "snapshot"
    os.environ["MMU_ALLOW_REAL_DATA"] = "yes"
    os.environ["MMU_ALLOW_MCP_LIVE_OUTPUT"] = "yes"
    os.environ["MMU_ALLOW_LOCAL_SNAPSHOT_MCP"] = "yes"
    sys.argv = [sys.argv[0]]
    from .server import main as server_main
    server_main()


if __name__ == "__main__":
    main()
