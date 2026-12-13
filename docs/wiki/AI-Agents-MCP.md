# Connect a local AI client

**Timetable Planner · Alpha.** `plan_timetable` ranks supplied sections or the last authorized local cache. It cannot browse CLiC. Check `completeness`, `unverified_courses` and the per-course capture times before using a result. Live CLiC compatibility is unverified.

Complete [setup](Installation.md) first. Use the same Windows account as the encrypted snapshot. The stdio server can return private academic text to the client and its model provider. Choose a client you trust. Never paste passwords, session cookies or OAuth files into chat.

## JSON clients

Replace the example path with your checkout. Merge the `mmu-ebwise` entry into your existing `mcpServers` object, keeping other entries.

```json
{
  "mcpServers": {
    "mmu-ebwise": {
      "command": "D:\\MMU-Academic-Agent\\.venv\\Scripts\\python.exe",
      "args": ["-I", "-m", "mmu_agent.local_snapshot_stdio"]
    }
  }
}
```

| Client | Where to put it |
| --- | --- |
| Antigravity | Auto-discovered from `.agents/plugins/mmu-academic-agent/` when you open this workspace (includes both the MCP server and `mmu-academic-agent` skill). For global setup outside the repo, use the raw MCP configuration editor. |
| [Claude Code](https://code.claude.com/docs/en/mcp) | Use `.mcp.json` at the project root. The repository includes `.mcp.json.example`. Approve the local server when prompted. |
| [Kiro](https://kiro.dev/docs/mcp/configuration/) | Use `.kiro/settings/mcp.json` in the workspace. |
| [Cursor](https://cursor.com/docs/context/mcp) | Auto-included via `.cursor/mcp.json` in the project root (approve the MCP server when prompted). |

## OpenAI Codex

Merge this block into `%USERPROFILE%\.codex\config.toml`. See `config.example.toml` in the repository for a synthetic alternative and [Codex MCP settings](https://developers.openai.com/codex/mcp).

```toml
[mcp_servers.mmu-ebwise]
command = 'D:\MMU-Academic-Agent\.venv\Scripts\python.exe'
args = ['-I', '-m', 'mmu_agent.local_snapshot_stdio']
```

Reload the client. Check for `health_check`, then try a prompt below. For synthetic practice replace the module with `mmu_agent.mock_stdio`. No client needs a university password.

- “Call health_check. Show how old the cached data is before listing this week's deadlines in Malaysia time. Identify missing dates.”
- “Use get_attendance and get_class_schedule. Flag recorded rates below 80% and show the course codes. Do not infer university decisions.”
- “Use plan_timetable with preferences `{"day_off":["FRI"],"no_early_before":"09:00","top":3}` on my cached sections. Compare free days, room changes and gaps. Explain any conflicts.”
- “Use get_teams_updates with `academic_only=true` to summarize recent course channel announcements, Teams assignments, and online class meetings.”

Run `.\mmu.cmd capture-offered-classes` yourself first for cached planning, or supply structured `sections` directly. The MCP tool accepts no file paths and cannot submit an enrollment.
