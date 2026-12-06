"""Foreground-only local operations. No process discovery or forced termination."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
from .ego_runtime import runtime_dir


async def verify_mock_stdio():
    from datetime import datetime
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.types import TextContent

    tools = {
        "health_check", "get_courses", "get_deadlines", "get_upcoming_tasks",
        "get_assignments", "get_announcements", "get_course_materials",
        "get_academic_changes", "get_calendar_deadlines", "get_assignment_bundle",
    }
    params = StdioServerParameters(command=sys.executable, args=["-I", "-m", "mmu_agent.mock_stdio"])
    with open(os.devnull, "w", encoding="utf-8") as log:
        for _ in range(2):
            async with stdio_client(params, errlog=log) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    if {tool.name for tool in (await session.list_tools()).tools} != tools:
                        raise ValueError("unexpected mock tools")
                    change = None
                    for name in ("health_check", "get_courses", "get_deadlines", "get_upcoming_tasks",
                                 "get_academic_changes", "get_calendar_deadlines", "get_assignment_bundle"):
                        result = await session.call_tool(name, {"assignment_id": 7} if name == "get_assignment_bundle" else {})
                        payload = result.structuredContent
                        if payload is None and len(result.content) == 1 and isinstance(result.content[0], TextContent):
                            payload = json.loads(result.content[0].text)
                        if result.isError or not isinstance(payload, dict):
                            raise ValueError("mock call failed")
                        if name == "health_check":
                            error = payload.get("error")
                            if payload.get("status") != "unavailable" or not isinstance(error, dict) or error.get("code") != "real_data_disabled":
                                raise ValueError("unexpected mock health result")
                        elif "error" in payload:
                            raise ValueError("mock call failed")
                        if name == "get_courses" and not any(
                            item.get("fullname") == "Synthetic example course" for item in payload.get("courses", [])
                        ):
                            raise ValueError("missing synthetic course")
                        if name in {"get_academic_changes", "get_calendar_deadlines", "get_assignment_bundle"} and payload.get("synthetic") is not True:
                            raise ValueError("missing synthetic projection")
                        if name == "get_assignment_bundle" and (payload.get("status") != "available" or payload.get("complete") is not False or
                                payload.get("sources", {}).get("description", {}).get("record", {}).get("text") != "Synthetic instructions." or
                                payload.get("deadline", {}).get("status") != "last_verified_due" or
                                payload.get("deadline", {}).get("record", {}).get("source_id") != record["source_id"] or
                                payload["deadline"]["record"].get("content_hash") != record["content_hash"]):
                            raise ValueError("invalid synthetic assignment bundle")
                        if name == "get_academic_changes":
                            [change] = payload["changes"]["items"]
                        if name == "get_calendar_deadlines":
                            [record] = payload["records"]
                            utc = datetime.fromisoformat(record["due_at_utc"].replace("Z", "+00:00"))
                            local = datetime.fromisoformat(record["due_at_local"])
                            if (change["state"] != "confirmed_changed" or change["source_id"] != record["source_id"]
                                    or change["after_hash"] != record["content_hash"] or utc != local
                                    or utc.timestamp() != record["source_timestamp"]):
                                raise ValueError("synthetic Calendar projection does not match its change record")
    return {"mock_stdio_sessions": 2, "mock_tools": len(tools), "mock_mvp_calls_per_session": 7,
            "mock_calendar_reconciled": True}


async def verify_local():
    from .snapshot_backend import SnapshotBackend

    status = SnapshotBackend().call("core_webservice_get_site_info")["snapshot_status"]
    if not status["last_successful_sync"]:
        raise ValueError("no verified snapshot")
    async with asyncio.timeout(25):
        mock = await verify_mock_stdio()
    return {"snapshot_freshness": status["freshness"], "snapshot_complete": status["complete"],
            "last_successful_sync": status["last_successful_sync"], **mock}


def main():
    parser = argparse.ArgumentParser(description="Local MMU agent operations; real access is never enabled automatically.")
    parser.add_argument("action", choices=["start-mock", "status", "stop", "relogin", "rollback", "verify-local"])
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("port must be in 1024..65535")
    if args.action == "start-mock":
        env = os.environ.copy()
        env["MMU_BACKEND"] = "mock"
        env["MMU_ALLOW_REAL_DATA"] = "no"
        env["MMU_ALLOW_MCP_LIVE_OUTPUT"] = "no"
        env["MMU_ALLOW_LOCAL_SNAPSHOT_MCP"] = "no"
        # This process remains in the current console; Ctrl+C stops only this server.
        try:
            code = subprocess.call([sys.executable, "-I", "-m", "mmu_agent.server", "--http", "--port", str(args.port)], env=env)
        except KeyboardInterrupt:
            code = 130
        raise SystemExit(code)
    if args.action == "verify-local":
        from .client import MoodleError
        try:
            print(json.dumps(asyncio.run(verify_local())))
        except MoodleError as error:
            parser.exit(1, f"{error.code}: {error.message}\n")
        except Exception:
            parser.exit(1, "local_verification_failed: verify the snapshot and mock stdio startup separately.\n")
    elif args.action == "status":
        path = runtime_dir()
        print(json.dumps({"recovery_required": (path / "recovery-required").exists() or (path / "shared-archive-intent.json").exists(), "server_status": "not_tracked", "note": "Foreground servers are managed by their own terminal or MCP client."}))
    elif args.action == "stop":
        print("Stop the foreground server with Ctrl+C in the terminal that started it, or stop it from its MCP client. No other process was touched.")
    elif args.action == "relogin":
        print("Use ego-handoff in the dedicated Space, finish Moodle SSO manually, then run ego-resume -UserFinished. No browser was started by this command.")
    else:
        print("Set MMU_BACKEND=mock and MMU_ALLOW_REAL_DATA=no, then restart the service. Browser state, credentials, recovery markers and other processes were not changed.")

if __name__ == "__main__":
    main()
