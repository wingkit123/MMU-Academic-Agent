"""Explicit mock-only entry point for a future, separately approved tunnel."""
import os


def main():
    os.environ.pop("MMU_TUNNEL_RUNTIME_KEY", None)
    os.environ["MMU_BACKEND"] = "mock"
    os.environ["MMU_ALLOW_REAL_DATA"] = "no"
    os.environ["MMU_ALLOW_MCP_LIVE_OUTPUT"] = "no"
    os.environ["MMU_ALLOW_LOCAL_SNAPSHOT_MCP"] = "no"
    from .server import main as server_main
    server_main()


if __name__ == "__main__":
    main()
