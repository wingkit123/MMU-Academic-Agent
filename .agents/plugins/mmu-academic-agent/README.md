# MMU Academic Agent Plugin

Workspace plugin bundle for **MMU Academic Agent** (`mmu-academic-agent`).

## What's included

- `mcp_config.json` — Registers the strictly read-only `mmu-academic-agent` stdio MCP server (`mmu_agent.local_snapshot_stdio`).
- `skills/mmu-academic-agent/SKILL.md` — Guides AI assistants on tool routing across eBwise, CLiC, Outlook, and Teams snapshots, plus safe first-time Windows setup.

## Prerequisites

1. Run `.\bootstrap.cmd` (or install `.venv` and `node_modules` manually).
2. Sign in to eBwise / CLiC in the dedicated browser (`.\mmu.cmd start-browser`) and complete `.\mmu.cmd setup` in a normal Windows PowerShell window.
3. Open this repository in Antigravity and enable the `mmu-academic-agent` plugin in Customizations if prompted.
