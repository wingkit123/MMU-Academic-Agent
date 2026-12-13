<img src="docs/assets/hero-v2.jpg" alt="MMU Academic Agent for Windows with eBwise, CLiC, MCP and optional Google Calendar sync" width="100%">

# MMU Academic Agent

Check eBwise deadlines, review CLIC attendance and compare class sections on Windows, with optional calendar sync and AI assistance.

[![Offline tests](https://img.shields.io/badge/tests-pytest-176947)](#quick-start-on-windows)
![Windows](https://img.shields.io/badge/Windows-Python%203.11%2B%20%7C%20Node%2018%2B-174BE9)
![License](https://img.shields.io/badge/license-MIT-091B3B)

## Preview

**What happens when a lecturer changes a deadline?** Follow one report from eBwise to a calendar update in this 110-second film with English narration and optional Chinese subtitles.

https://github.com/user-attachments/assets/20196d5c-6c67-4d55-ac87-aaf999f4df9b

[![Two dates for the same report, 13 December on eBwise and 10 December on Google Calendar](docs/assets/film-poster.jpg)](scripts/film/README.md)

[Build the narrated film locally](scripts/film/README.md) · [1080p60 Full Film (Release v0.2.0)](https://github.com/wingkit123/MMU-Academic-Agent/releases/tag/v0.2.0) · [Student Overview Website](https://wingkit123.github.io/MMU-Academic-Agent/) · [Original 42-second teaser](scripts/preview-video/README.md) · [Original banner](docs/assets/hero-banner.png)

All examples are fictional. **Timetable Planner · Alpha** has been tested on simulated pages only. Live CLiC compatibility is unverified. Confirm components, linked sections and available seats in CLiC before you enroll.

## What can I do?

| Goal | What you get |
| --- | --- |
| Check deadlines | eBwise assignments, announcement dates, optional syllabus imports and a weekly digest |
| Review enrolled classes | CLIC timetable, recorded attendance and exam information when available |
| Plan before registration (Alpha) | Read My Planner or enter course codes, rank options and lock sections in an offline weekly grid |
| Stay up to date | ICS export, optional Google Calendar writes, Windows recovery actions and optional Outlook / Teams Web checks |
| Ask an AI assistant | 16 read-only MCP tools using local snapshots or synthetic practice data |

## Quick start on Windows

### Option 1: One-prompt setup with an AI coding agent

Want **Antigravity, Claude Code, OpenAI Codex, Kiro, Cursor, or Windsurf** to set everything up for you? Copy and paste this prompt into your agent chat:

```text
Clone https://github.com/wingkit123/MMU-Academic-Agent.git into a local workspace and set up MMU-Academic-Agent on my Windows machine (strictly read-only, local-first):

1. Run `.\bootstrap.cmd -CheckOnly` first (or create `.venv` with Python 3.11+, run `.\.venv\Scripts\python.exe -m pip install -e ".[test,html,pdf]"`, and `npm install --omit=dev`), then verify the offline baseline with `.\.venv\Scripts\python.exe -m pytest -q`.
2. Start the dedicated browser window via `.\mmu.cmd start-browser` (add `-IncludeTeams` / `-IncludeOutlook` if I want Teams or Outlook Web read-only checks; default is Chrome/Edge CDP on `127.0.0.1:9224`, or `-Browser ego` if I ask for Ego Browser). Pause and ask me to sign in to MMU eBwise (https://ebwise.mmu.edu.my) and CLiC (https://clic.mmu.edu.my) inside that dedicated window.
3. Once I confirm login, ask me to open a NORMAL Windows PowerShell window (outside packaged desktop app terminals, which redirect `%LOCALAPPDATA%` and fail with `WinError 17`), `cd` to the repo folder, and run `.\mmu.cmd setup`. It runs `doctor`, binds my numeric Moodle user ID via `enroll` (course -> Participants -> my profile -> digits after `id=`, not my student number; never print or log that ID), verifies it, and runs `refresh`, `deep-sync`, and `clic-sync`. Use `.\mmu.cmd doctor` to diagnose any issue.
4. For clients without workspace auto-discovery, register the read-only `mmu-ebwise` stdio MCP server pointing to `.venv\Scripts\python.exe -I -m mmu_agent.local_snapshot_stdio` in my MCP client config (Antigravity auto-loads `.agents/plugins/mmu-academic-agent/`; for OpenAI Codex merge `config.example.toml` into `%USERPROFILE%\.codex\config.toml`; for Claude Code use `.mcp.json` from `.mcp.json.example`). Verify `health_check` reports a fresh local snapshot.
```

### Option 2: Double-click `bootstrap.cmd`

Extract the repository ZIP first. Double-click `bootstrap.cmd` or open PowerShell in the extracted folder and run

```powershell
.\bootstrap.cmd
```

Review missing tools before installation. Sign in to eBwise and CLIC in the dedicated Chrome or Edge window and complete MFA. To find your numeric Moodle user ID, open a course, choose **Participants** and open your profile. Use the digits after `id=` in the address bar. Your student number is a separate identifier.

Run `.\mmu.cmd doctor` to check setup. For a no-change preflight use `.\bootstrap.cmd -CheckOnly`. If you see `WinError 17`, open an ordinary Windows PowerShell window outside the packaged app, run `cd D:\path\to\MMU-Academic-Agent` with your actual path and retry.

<details>
<summary>Manual installation with Python 3.11+, Node.js 18+ and Git</summary>

```powershell
git clone https://github.com/wingkit123/MMU-Academic-Agent.git
cd MMU-Academic-Agent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test,html,pdf]"
npm install --omit=dev
.\mmu.cmd setup
.\mmu.cmd doctor
```

Run `.\.venv\Scripts\python.exe -m pytest -q` for the offline test suite. See [installation](docs/wiki/Installation.md) for troubleshooting.

</details>

## Choose your path

- **AI assistant** — Open the workspace in Antigravity (auto-loads `.agents/plugins/mmu-academic-agent/`), configure **OpenAI Codex** via `%USERPROFILE%\.codex\config.toml` ([config.example.toml](config.example.toml)) or **Claude Code** via `.mcp.json` ([.mcp.json.example](.mcp.json.example)), or [connect any local MCP client](docs/wiki/AI-Agents-MCP.md). Ask “Which assignments are due this week, and how fresh is the data?”
- **Calendar** — `.\mmu.cmd export-ics` creates a file you can import without an AI client. For direct Google sync, [configure a Desktop OAuth client](docs/CALENDAR.md), run `.\mmu.cmd calendar-auth` and review `.\mmu.cmd calendar-sync -Preview` before writing. The legacy `gcalendar` CLI remains optional.
- **Timetable Planner · Alpha** — In the dedicated Chrome or Edge window, open one CLiC tab and select your term in My Planner. Try `.\mmu.cmd plan-timetable -FromPlanner -DayOff FRI -HtmlOut "$env:TEMP\week.html"`. See [course search and offline alternatives](docs/wiki/Timetable-Planner.md). No automatic enrollment.

## Daily workflow

For manual updates, sign in to the dedicated browser and run `.\mmu.cmd refresh` followed by `.\mmu.cmd deep-sync`. Use `.\mmu.cmd weekly-digest` to review the week. Run `.\mmu.cmd clic-sync` on demand while your PeopleSoft session is active.

For automatic updates, `.\mmu.cmd schedule -RunNow` installs the 09:00 and 21:00 local-time task and runs it immediately. **It can write to a connected Google Calendar.** Keep the dedicated browser signed in and minimized. Notifications can reopen it for login. Remove the task and its protocol with `.\mmu.cmd schedule -Uninstall`.

## Documentation / Wiki

[Student Wiki](docs/wiki/Home.md) · [Daily workflow](docs/wiki/Daily-Workflow.md) · [Calendar and ICS](docs/wiki/Google-Calendar-and-ICS.md) · [Troubleshooting](docs/wiki/Troubleshooting.md) · [Command reference](docs/CALENDAR.md)

## Safety and privacy

University access is read-only. The agent never submits assignments, enrolls students, accesses finances or stores MMU passwords. Windows DPAPI protects academic snapshots and native Calendar tokens. Keep exports and client configuration private. An AI client may send selected data to its provider. See [security and privacy](SECURITY.md).

This independent student project is unaffiliated with Multimedia University. [MIT license](LICENSE).

## Acknowledgements

The pre-enrollment timetable planning feature draws inspiration from [SassyNic](https://github.com/FramedStone/SassyNic) by FramedStone, an open-source project developed for the MMU community.

MMU Academic Agent implements its own read-only planning workflow, with offline imports, constraint-based scheduling and MCP integration.
