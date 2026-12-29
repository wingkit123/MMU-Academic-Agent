<div align="center">
  <img src="docs/assets/logo.png" alt="MMU Academic Agent logo" width="108" height="108">

  # MMU Academic Agent

  **MMU deadlines, attendance and class notices on your Windows PC.**<br>
  Read eBwise, CLiC, Outlook and Teams in a dedicated browser. Keep an encrypted local snapshot and choose what goes to Google Calendar.

  [![Website](https://img.shields.io/badge/Website-EN%20%2F%20%E4%B8%AD%E6%96%87-1d4ed8?style=flat-square)](https://wingkit123.github.io/MMU-Academic-Agent/)
  [![Offline tests](https://img.shields.io/badge/tests-pytest-176947?style=flat-square)](#quick-start-on-windows)
  [![M8ven Score](https://m8ven.ai/badge/mcp/wingkit123-mmu-academic-agent-esws3e?v=94e0498b666799a32ff3b93b16d6f908)](https://m8ven.ai/mcp/wingkit123-mmu-academic-agent-esws3e?s=readme)
  ![Windows](https://img.shields.io/badge/Windows-10%20%2F%2011%20x64-0f172a?style=flat-square)
  ![License](https://img.shields.io/badge/license-MIT-334155?style=flat-square)

  **[Student Overview & Guided Setup (EN / 中文)](https://wingkit123.github.io/MMU-Academic-Agent/)** · **[Watch 2:46 Story Film](https://wingkit123.github.io/MMU-Academic-Agent/#film)** · **[Quick Start](#quick-start-on-windows)** · **[Changelog](CHANGELOG.md)** · **[Student Wiki](docs/wiki/Home.md)** · **[Feedback](https://forms.gle/JXTtbiwBb6zJVbfc9)** · **[Security](SECURITY.md)**
</div>

---

## [Download v0.4.2 for Windows x64](https://github.com/wingkit123/MMU-Academic-Agent/releases/download/v0.4.2/MMU-Academic-Agent-v0.4.2-windows.zip)

**Extract the ZIP and double-click `bootstrap.cmd`.** Keep Chrome or Edge installed. The ZIP includes Python, Node.js, the browser driver and a Google Calendar desktop client. You can use it without Git, an AI subscription or a personal Google Cloud project.

[Changelog](CHANGELOG.md) · [Release notes and checksums](https://github.com/wingkit123/MMU-Academic-Agent/releases/tag/v0.4.2) · [Installation guide](docs/wiki/Installation.md) · [Sync performance and recovery](docs/SYNC_PERFORMANCE.md)

| Setting | What happens |
| --- | --- |
| Daily sync | Windows refreshes at 09:00 and 21:00 local time when enabled. Keep the dedicated browser signed in. |
| Optional 15-minute check | Checks the latest discussions in known announcement forums and upcoming eBwise deadlines. The first check sets a baseline. Later changes trigger a full refresh. |
| Calendar | Review the first changes, confirm the write and choose separately whether to allow future updates. Dates needing review block writes. |
| Upgrading | Run `.\mmu.cmd update`. It downloads the newest release from GitHub, checks its SHA-256, installs it in `%LOCALAPPDATA%\MMU-Academic-Agent\app\<version>` and points `app\current` at it. Background sync moves to the new version by itself. Point your MCP client once to `app\current\portable\python.exe`; that path stays the same for later updates. Background sync shows a Windows notification when a new version is out (checked at most once a day). Your data is shared, and the old folder keeps working. |

## Story Film (2 min 46 sec)

**What happens when a lecturer quietly moves a deadline?** Follow one end-to-end workflow from eBwise detection to previewed calendar sync, CLiC 80% attendance radar, and AI Q&A.

[![Watch the 2:46 MMU Academic Agent Story Film](docs/assets/hero-v2.jpg)](https://wingkit123.github.io/MMU-Academic-Agent/#film)

> **[Play the 2:46 Story Film on the Website](https://wingkit123.github.io/MMU-Academic-Agent/#film)** · [Direct MP4](https://github.com/wingkit123/MMU-Academic-Agent/releases/download/v0.3.1/preview-film.mp4) · [GitHub Releases](https://github.com/wingkit123/MMU-Academic-Agent/releases) · [Build scripts](scripts/film/README.md)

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
Download and set up MMU-Academic-Agent on my Windows machine (strictly read-only, local-first):

1. Download MMU-Academic-Agent-*-windows.zip and SHA256SUMS.txt from https://github.com/wingkit123/MMU-Academic-Agent/releases/latest. Check the SHA-256 digest before extracting into a new local folder. Keep any existing installation.
2. Run .\bootstrap.cmd -CheckOnly in that folder. The Windows ZIP includes Python, Node.js and the Google Calendar desktop client. Stop if the check fails and explain the error.
3. Have me run .\bootstrap.cmd in a normal Windows PowerShell window, select services and sign in myself. Never ask for passwords, MFA codes or my Moodle ID in chat.
4. Wait for me to finish setup. Run .\mmu.cmd doctor and report only status and recovery steps. Do not authorize Calendar writes or change scheduled tasks on my behalf.
5. “Strictly read-only, local-first” means you must not authorize or trigger Calendar writes for me; I can opt in and run them myself in PowerShell. .\mmu.cmd calendar-sync previews deadlines/notices and asks before writing; .\mmu.cmd calendar-sync -Timetable writes weekly CLIC classes. Never run either write command for me.
6. For clients without workspace auto-discovery, register the read-only `mmu-ebwise` stdio MCP server pointing to `portable\python.exe -I -m mmu_agent.local_snapshot_stdio` in my MCP client config (Antigravity auto-loads `.agents/plugins/mmu-academic-agent/`; for OpenAI Codex merge `config.example.toml` into `%USERPROFILE%\.codex\config.toml`; for Claude Code use `.mcp.json` from `.mcp.json.example`). Verify `health_check` reports a fresh local snapshot.
```

### Option 2: Double-click `bootstrap.cmd`

Extract the repository ZIP first. Double-click `bootstrap.cmd` or open PowerShell in the extracted folder and run

```powershell
.\bootstrap.cmd
```

Choose the services you use. Sign in to eBwise and CLIC in the dedicated Chrome or Edge window and complete MFA. Setup reads your numeric Moodle user ID from the signed-in browser and asks you to confirm it. If detection fails, open a course, choose **Participants**, open your profile and use the digits after `id=` in the address bar. Your student number is a separate identifier.

Run `.\mmu.cmd doctor` to check setup. For a no-change preflight use `.\bootstrap.cmd -CheckOnly`. If you see `WinError 17`, open an ordinary Windows PowerShell window outside the packaged app, run `cd D:\path\to\MMU-Academic-Agent` with your actual path and retry.

<details>
<summary>Manual installation with Python 3.11+, Node.js 20+ and Git</summary>

```powershell
git clone https://github.com/wingkit123/MMU-Academic-Agent.git
cd MMU-Academic-Agent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test,html,pdf]"
npm.cmd install --omit=dev
.\mmu.cmd setup
.\mmu.cmd doctor
.\mmu.cmd configure   # adjust modules & local caches any time without re-running setup
```

Run `.\.venv\Scripts\python.exe -m pytest -q` for the offline test suite. See [installation](docs/wiki/Installation.md) for troubleshooting.

</details>

## Choose your path

- **AI assistant** — Open the workspace in Antigravity (auto-loads `.agents/plugins/mmu-academic-agent/`), configure **OpenAI Codex** via `%USERPROFILE%\.codex\config.toml` ([config.example.toml](config.example.toml)) or **Claude Code** via `.mcp.json` ([.mcp.json.example](.mcp.json.example)), or [connect any local MCP client](docs/wiki/AI-Agents-MCP.md). Ask “Which assignments are due this week, and how fresh is the data?”
- **Calendar** — “Strictly read-only, local-first” limits what the AI assistant may do: it must not authorize or trigger Calendar writes on your behalf. You can opt in and write directly yourself: [connect Google Calendar](docs/CALENDAR.md), then run `.\mmu.cmd calendar-sync`. It connects Google the first time, shows what is new or changed, and asks before writing. Use `.\mmu.cmd calendar-sync -Timetable` to write weekly CLIC classes, or `.\mmu.cmd export-ics` to create an importable file without connecting an AI client. To keep MMU events out of your main calendar, create a calendar such as "MMU Academic" in Google Calendar and save its ID with `.\mmu.cmd configure -CalendarId "<calendar id>"`. Choose fewer advance reminders with `.\mmu.cmd configure -ReminderProfile balanced` (or `quiet`; `active` is the default). Both are local settings and write nothing to Google ([details](docs/CALENDAR.md#choose-the-calendar-and-reminders)). The legacy `gcalendar` CLI remains optional.
- **Timetable Planner · Alpha** — In the dedicated Chrome or Edge window, open one CLiC tab and select your term in My Planner. Try `.\mmu.cmd plan-timetable -FromPlanner -DayOff FRI -HtmlOut "$env:TEMP\week.html"`. See [course search and offline alternatives](docs/wiki/Timetable-Planner.md). No automatic enrollment.

## Daily workflow

For manual updates, sign in to the dedicated browser and run `.\mmu.cmd refresh` followed by `.\mmu.cmd deep-sync`. Use `.\mmu.cmd weekly-digest` to review the week. Run `.\mmu.cmd clic-sync` on demand while your PeopleSoft session is active.

Optional: for a compact read-only view in Chrome's side panel, load the [MMU Academic Mini Dashboard extension](silent-extension/README.md) once into the dedicated Chrome window. It shares that window's sign-in and keeps its own local browser storage.

Prefer not to type PowerShell commands? Double-click `Check-Status.cmd` to check your setup or `Update-Agent.cmd` to install the latest release.

When the optional fast check finds new or changed announcements or deadlines, the background sync refreshes eBwise and then shows one Windows notification with up to three short titles. If titles are not available, it shows the count. Enable the 15-minute check with `.\mmu.cmd schedule -FastCheck` from PowerShell. Update notifications include a short summary when the GitHub release has notes.


For automatic updates, `.\mmu.cmd schedule -RunNow` installs the 09:00 and 21:00 local-time task and runs it immediately. **It can write to a connected Google Calendar.** Keep the dedicated browser signed in and minimized. Notifications can reopen it for login. Remove the task and its protocol with `.\mmu.cmd schedule -Uninstall`.

## Documentation / Wiki

[Student Wiki](docs/wiki/Home.md) · [Daily workflow](docs/wiki/Daily-Workflow.md) · [Calendar and ICS](docs/wiki/Google-Calendar-and-ICS.md) · [Troubleshooting](docs/wiki/Troubleshooting.md) · [Command reference](docs/CALENDAR.md)

## Feedback and bug reports

Found a setup issue, a misparsed announcement date, or have a feature idea (such as macOS support)?

- **Student Feedback Form (no GitHub account needed):** [Submit quick feedback (Google Form)](https://forms.gle/JXTtbiwBb6zJVbfc9)
- **GitHub Issues (developers / detailed bug reports):** [Open a structured issue](https://github.com/wingkit123/MMU-Academic-Agent/issues/new/choose)

Please share only sanitized error codes and synthetic examples. Never post passwords, student numbers, Moodle IDs, or raw exports.

## Safety and privacy

University access is read-only. The agent never submits assignments, enrolls students, accesses finances or stores MMU passwords. Windows DPAPI protects academic snapshots and native Calendar tokens. Keep exports and client configuration private. An AI client may send selected data to its provider. See [security and privacy](SECURITY.md).

This independent student project is unaffiliated with Multimedia University. [MIT license](LICENSE).

## Acknowledgements

The pre-enrollment timetable planning feature draws inspiration from [SassyNic](https://github.com/FramedStone/SassyNic) by FramedStone, an open-source project developed for the MMU community.

MMU Academic Agent implements its own read-only planning workflow, with offline imports, constraint-based scheduling and MCP integration.
