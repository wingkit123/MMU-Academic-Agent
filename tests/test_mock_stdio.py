def test_mock_stdio_overrides_inherited_live_settings(monkeypatch):
    import sys
    from mmu_agent import mock_stdio, server
    monkeypatch.setenv("MMU_BACKEND", "ego")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "yes")
    monkeypatch.setenv("MMU_ALLOW_LOCAL_SNAPSHOT_MCP", "yes")
    monkeypatch.setenv("MMU_TUNNEL_RUNTIME_KEY", "synthetic-secret")
    seen = {}
    def fake_main():
        import os
        seen.update({name: os.environ[name] for name in ("MMU_BACKEND", "MMU_ALLOW_REAL_DATA", "MMU_ALLOW_MCP_LIVE_OUTPUT", "MMU_ALLOW_LOCAL_SNAPSHOT_MCP")})
        seen["key_present"] = "MMU_TUNNEL_RUNTIME_KEY" in os.environ
        seen["courses"] = server.get_courses()
    monkeypatch.setattr(server, "main", fake_main)
    monkeypatch.setattr(sys, "argv", ["mock_stdio"])
    mock_stdio.main()
    assert seen["MMU_BACKEND"] == "mock"
    assert seen["MMU_ALLOW_REAL_DATA"] == "no" and seen["MMU_ALLOW_MCP_LIVE_OUTPUT"] == "no" and seen["MMU_ALLOW_LOCAL_SNAPSHOT_MCP"] == "no"
    assert seen["key_present"] is False
    assert seen["courses"]["courses"][0]["fullname"] == "Synthetic example course"


def test_mock_stdio_real_mcp_handshake_with_inherited_live_flags(tmp_path):
    import anyio
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    shadow = tmp_path / "mmu_agent"
    shadow.mkdir()
    (shadow / "__init__.py").write_text('raise RuntimeError("shadow package loaded")', encoding="utf-8")

    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-I", "-m", "mmu_agent.mock_stdio"],
            env={"MMU_BACKEND": "ego", "MMU_ALLOW_REAL_DATA": "yes", "MMU_ALLOW_MCP_LIVE_OUTPUT": "yes", "PYTHONPATH": str(tmp_path)},
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                assert {"health_check", "get_courses", "get_deadlines", "get_upcoming_tasks"} <= {tool.name for tool in tools.tools}
                courses = await session.call_tool("get_courses", {})
                assert "Synthetic example course" in str(courses)

    anyio.run(run)
