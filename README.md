<img src="docs/assets/hero-v2.jpg" alt="MMU Academic Agent for Windows with eBwise, CLiC, MCP and optional Google Calendar sync" width="100%">

# MMU Academic Agent

Check eBwise deadlines, review CLIC attendance and compare class sections on Windows, with optional calendar sync and AI assistance.

[![Offline tests](https://img.shields.io/badge/tests-pytest-176947)](#quick-start-on-windows)
![Windows](https://img.shields.io/badge/Windows-Python%203.11%2B%20%7C%20Node%2018%2B-174BE9)
![License](https://img.shields.io/badge/license-MIT-091B3B)

## Preview

**What happens when a lecturer changes a deadline?** Follow one report from eBwise to a calendar update in this 110-second film with English narration and optional Chinese subtitles.

[![Two dates for the same report, 13 December on eBwise and 10 December on Google Calendar](docs/assets/film-poster.jpg)](scripts/film/README.md)

<!-- After an approved upload, put the generated https://github.com/user-attachments/assets/... MP4 URL on its own line here. Keep the poster as a fallback. -->

[Build the narrated film locally](scripts/film/README.md) · [Original 42-second teaser](scripts/preview-video/README.md) · [Original banner](docs/assets/hero-banner.png)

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

- **AI assistant** — [Connect a local MCP client](docs/wiki/AI-Agents-MCP.md) with [.mcp.json.example](.mcp.json.example) or [config.example.toml](config.example.toml). Ask “Which assignments are due this week, and how fresh is the data?”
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
