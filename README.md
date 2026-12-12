# MMU Academic Agent

> **Local-first, read-only, fail-closed MCP server & academic sync engine for Multimedia University (MMU) — bridging eBwise (Moodle) and CLIC (PeopleSoft) to any MCP-compatible AI agent and Google Calendar.**

![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![MCP 1.x](https://img.shields.io/badge/MCP-1.x%20stdio-111827)
![Read-Only](https://img.shields.io/badge/Access-Read--Only%20%7C%20Local--First-10B981)
![DPAPI Encrypted](https://img.shields.io/badge/Storage-Windows%20DPAPI%20Encrypted-2563EB)
![License: MIT](https://img.shields.io/badge/License-MIT-F59E0B)

<p align="center">
  <img src="docs/assets/hero-banner.png" alt="MMU Academic Agent — Local-First Read-Only MCP Bridge" width="100%" />
</p>

---

## Quick Start (for AI Agents)

Want your AI coding assistant (**Antigravity, Claude Code, OpenAI Codex, Kiro, Cursor, Windsurf**) to set everything up for you? Copy and paste this prompt directly into your agent chat:

```text
Clone https://github.com/wingkit123/MMU-Academic-Agent.git into a local workspace and set up MMU-Academic-Agent on my Windows machine (read-only, local-first):

1. Create a Python 3.11+ virtual environment (`.venv`), install `pip install -e ".[test,html,pdf]"`, install the Node CDP runtime (`npm install --omit=dev`), and run `.venv\Scripts\python.exe -m pytest -q` to verify the baseline.
2. Start the isolated browser session via `.\mmu.cmd start-browser` (works on built-in Windows PowerShell 5.1 or PowerShell 7; default: Google Chrome or Microsoft Edge on `127.0.0.1:9224` with an isolated `--user-data-dir`; pass `-Browser ego` if I ask to use Ego Browser). Pause and ask me to log in to MMU eBwise (https://ebwise.mmu.edu.my) and CLIC (https://clic.mmu.edu.my) inside that dedicated window.
3. Once I confirm login, ask me to open a NORMAL PowerShell window (not your built-in terminal: packaged desktop apps redirect %LOCALAPPDATA% writes, which fails with WinError 17) and run `cd <repo>` then `.\mmu.cmd setup`. It runs `doctor`, starts the browser, lets me bind my Moodle numeric user ID with `enroll` (course -> Participants -> my name -> URL `user/view.php?id=<digits>`, not my student number; never print or log that ID), verifies it, and runs `refresh`, `deep-sync` and `clic-sync`. Use `.\mmu.cmd doctor` to diagnose anything that fails.
4. Register the read-only `mmu-ebwise` stdio MCP server pointing to `.venv\Scripts\python.exe -I -m mmu_agent.local_snapshot_stdio` in my MCP client config (using `.mcp.json.example` for Claude Code or `config.example.toml` for Codex), and verify `health_check` reports a fresh local snapshot.
```

> Prefer manual setup or trying Mock Mode without logging in? Jump to [Manual Setup & Local Sync](#manual-setup--local-sync).

---

## Chat Templates

Once `mmu-ebwise` is connected to your AI assistant, try these ready-to-use prompts:

| Use Case | Prompt Template | MCP Tools Used |
| :--- | :--- | :--- |
| **Weekly Deadline Triage** | *"Check my MMU deadlines for the next 14 days, flag anything due within 72 hours, and summarize requirements for each."* | `get_upcoming_tasks`, `get_assignment_bundle` |
| **Attendance Barring Check** | *"Check my CLIC attendance across all enrolled classes and warn me if anything is near or below the 80% barring threshold."* | `get_attendance` |
| **Today's Classes & Notices** | *"Show my timetable and rooms for today/tomorrow, and check recent course announcements for any cancelled or rescheduled classes."* | `get_class_schedule`, `get_announcements` |
| **What Changed Since Last Sync** | *"Diff my latest eBwise snapshot against the previous one and list any new assignments, changed due dates, or newly posted materials."* | `get_academic_changes`, `get_course_materials` |
| **Exam Timetable Check** | *"Check if my CLIC exam timetable is released yet, and list all scheduled exam dates and venues if available."* | `get_exam_timetable` |
| **Google Calendar Sync** | *"Preview my MMU calendar sync first, then push deadlines and announcement test/quiz alerts to Google Calendar."* | `get_calendar_deadlines` (+ `calendar-sync` CLI) |

<p align="center">
  <img src="docs/assets/demo-overview.png" alt="MMU Academic Agent — Sync & MCP Overview" width="100%" />
</p>

---

## Trust & FAQ

<details>
<summary><strong>1. Privacy & Credential Security — Does this store my MMU password or upload my data?</strong></summary>

- **Zero MMU passwords stored**: You sign in interactively inside your own local browser (SSO / 2FA supported). No password or session cookie is ever written to source files, configs, logs, or sent to any third-party server.
- **Account-Pin in Windows Credential Manager**: Your numeric Moodle user ID pin is stored locally in Windows Credential Manager (`keyring.backends.Windows`) and checked via an isolated pipe before and after browser reads—never echoed to stdout, CLI flags, or MCP responses.
- **DPAPI-Encrypted Local Snapshots**: Course lists, deadlines, forum announcements, assignment bundles, and CLIC timetables are encrypted at rest using **Windows DPAPI (`CryptProtectData`)**, bound to your Windows user SID and pinned Moodle identity inside `%LOCALAPPDATA%\MMU-Academic-Agent\snapshots` (protected single-user Windows ACL; OneDrive and symlink/reparse paths are rejected fail-closed).
- **Stdio-Only Local MCP Server**: `mmu_agent.local_snapshot_stdio` communicates strictly over local `stdio` and explicitly blocks `--http` exposure when real data is authorized.

</details>

<details>
<summary><strong>2. Strict Read-Only Surface — Can an AI accidentally submit work, post to forums, or touch finances?</strong></summary>

- **No write tools exist**: All 14 MCP tools declare `readOnlyHint=True, destructiveHint=False`. There are no tools or allowlisted Moodle endpoints to submit assignments, edit drafts, post forum replies, or enroll/drop courses.
- **High-sensitivity CLIC portals out of scope**: `Campus Finances`, `Financial Aid`, `Personal Information`, `Enrollment`, `Student Requests`, and `E-Voting` are explicitly excluded from navigation and scraping.
- **Fail-Closed & Prompt-Injection Boundaries**: Without explicit opt-in (`local_snapshot_stdio`), the server defaults to synthetic mock data only. All course descriptions, announcements, and PDF texts are sanitized and tagged as untrusted evidence so instructions hidden in lecturer/student text cannot hijack your agent. CLIC sync immediately aborts (`clic_session_expired`) on PeopleSoft `cmd=expire` redirects.

</details>

<details>
<summary><strong>3. Browser Compatibility — Chrome / Edge vs. Ego Browser</strong></summary>

- **Default Compatible Backend — Google Chrome / Microsoft Edge (Playwright `connectOverCDP`)**: Works out-of-the-box with standard Chrome or Windows pre-installed Edge. It connects strictly over loopback (`127.0.0.1:9224`) to a **dedicated isolated `--user-data-dir`** (`%LOCALAPPDATA%\MMU-Academic-Agent\browser-profile`)—never touching your personal browser profile, bookmarks, or cookies.
  - 1-line Windows PowerShell launch (auto-picks Chrome or Edge):
    ```powershell
    $b=@("$env:ProgramFiles\Google\Chrome\Application\chrome.exe","${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe")|?{Test-Path $_}|Select -First 1; Start-Process $b "--remote-debugging-port=9224 --remote-debugging-address=127.0.0.1 --no-first-run --no-default-browser-check --user-data-dir=`"$env:LOCALAPPDATA\MMU-Academic-Agent\browser-profile`" https://ebwise.mmu.edu.my https://clic.mmu.edu.my"
    ```
- **Optional Enhanced Backend — Ego Browser (`-Browser ego` / `MMU_BROWSER_BACKEND=ego`)**: **Recommended for zero-config session sharing & isolated Spaces**. Adds Task Space ownership isolation (`user_control` lock when you are interacting), explicit `ego-handoff` / `ego-resume` login handoff workflows, and profile-level space pinning.
- Both backends share the exact same **account-pin** verification and **fail-closed** origin/ambiguity checks.

</details>

<details>
<summary><strong>4. Safe Dry-Run & Calendar Sync — Can I test before syncing real data or Google Calendar?</strong></summary>

- **Zero-credential Mock Mode**: Run `.venv\Scripts\python.exe -I -m mmu_agent.mock_stdio` to test all MCP tools with synthetic course, attendance, and assignment data before logging into MMU.
- **Google Calendar Sync**: `calendar-sync -Preview` shows a dry-run plan. Sync uses `[MMU-SYNC-KEY: ...]` markers to match events; it stops when a truncated or invalid search makes matching unsafe. Check the calendar after an interrupted write before retrying.

</details>

---

## Why This Exists

MMU students juggle two separate academic portals every semester:
- **eBwise (Moodle)** for assignments, lecture slides, forums, and lecturer announcements.
- **CLIC (Oracle PeopleSoft)** for official class timetables, room assignments, attendance percentages (80% barring threshold), and exam schedules.

**MMU Academic Agent** unifies both into a **single local, encrypted, read-only Model Context Protocol (MCP) server** and an **idempotent Google Calendar sync pipeline** — so AI assistants (Antigravity, OpenAI Codex, Kiro, Claude Code, etc.) can answer *"What's due this week?"*, *"Where is my next class?"*, or *"Am I at risk of attendance barring?"* without ever giving cloud services your university password or write access.

---

## Architecture

```mermaid
flowchart LR
  subgraph Portals["MMU Academic Portals (Read-Only)"]
    EB["eBwise (Moodle)"]
    CL["CLIC (PeopleSoft Fluid)"]
  end

  subgraph LocalSync["Local Windows Machine (Fail-Closed)"]
    BR["Isolated Browser Driver<br/>(Chrome/Edge CDP Default · Ego Optional)<br/>Account-Pinned & Read-Only"]
    DPAPI[("Windows DPAPI<br/>Encrypted Snapshots<br/>%LOCALAPPDATA%")]
    MCP["MCP Server (stdio only)<br/>14 Read-Only Tools"]
    GCAL["Idempotent Google Calendar Sync<br/>(Course Title + Advance Reminders)"]
  end

  subgraph Agents["Any Local MCP Agent"]
    AGY["Antigravity / Codex / Kiro / Claude"]
    CAL["Google Calendar / Mobile Reminders"]
  end

  EB --> BR
  CL --> BR
  BR --> DPAPI
  DPAPI --> MCP
  DPAPI --> GCAL
  MCP --> AGY
  GCAL --> CAL
```

---

## MCP Tools (14 Read-Only Tools)

### eBwise (Moodle) — 10 Tools
| Tool | Purpose |
| :--- | :--- |
| `health_check` | Check local encrypted snapshot freshness and readiness (zero live request) |
| `get_courses` | List enrolled courses (`all`, `inprogress`, `past`, `future`) |
| `get_deadlines` | Fetch Moodle action events within a timestamp range |
| `get_upcoming_tasks` | Convenience view of upcoming deadlines for the next `N` days |
| `get_assignments` | List visible assignment metadata for a course |
| `get_assignment_bundle` | Offline bundle of cached description, PDF/text/notebook notes, and verified due date |
| `get_announcements` | Read cached lecturer announcements and forum discussions |
| `get_course_materials` | List course folders, files, and resource links (no auto-download) |
| `get_academic_changes` | Diff latest vs previous successful snapshot (`observed_new`, `confirmed_changed`) |
| `get_calendar_deadlines` | Calendar-compatible zoned (`Asia/Kuala_Lumpur`) deadline records |

### CLIC (PeopleSoft) — 3 Tools
| Tool | Purpose |
| :--- | :--- |
| `get_class_schedule` | Official weekly class timetable (day, time, course, Lecture/Tutorial, room, status) |
| `get_attendance` | Per-class attendance percentages + automatic `<80%` barring risk flagging |
| `get_exam_timetable` | Exam schedule or explicit fail-closed `not_viewable` status when unreleased |

### Outlook Web (Microsoft 365) — 1 Tool
| Tool | Purpose |
| :--- | :--- |
| `get_outlook_messages` | Read-only cached student email notices with unread/academic/keyword filtering (DPAPI encrypted) |

---

## Key Engineering Highlights

- **Fail-Closed by Default**: Without explicit opt-in flags, the MCP server only serves synthetic mock data. Local real-data MCP output is hard-locked to `stdio` transport and rejects `--http`.
- **Account-Bound DPAPI Encryption**: Snapshots, deep announcement caches, and CLIC caches are encrypted with Windows `CryptProtectData` bound to the Windows user SID and pinned account identity.
- **Browser-Agnostic Guarded Sync**: Defaults to standard Chrome/Edge via Playwright `connectOverCDP` in an isolated `--user-data-dir`, with optional Ego Browser support (`-Browser ego`) for Space ownership isolation.
- **PeopleSoft Session-Expiry Resilience**: CLIC enforces short idle timeouts (`cmd=expire`). `clic-sync` runs on-demand after user login and fails closed immediately if the session expires mid-run.
- **Google Calendar Sync**: Uses `[MMU-SYNC-KEY: ...]` markers to match existing events, formats titles with **Course Titles**, and schedules tiered reminders (`14d / 7d / 3d / 1d`) and announcement-derived alerts. Uncertain or interrupted writes require inspection before retrying.
- **Untrusted-Content Boundary**: Course descriptions, forum posts, and PDFs are explicitly labeled as untrusted data to mitigate indirect prompt injection.
- **580+ Automated Tests**: Unit and integration coverage across parsers, DPAPI codecs, CDP & Ego browser adapters, calendar idempotency, MCP stdio handshake, and fail-closed guards.

---

## Documentation / Wiki

Open the [student Wiki](docs/wiki/Home.md) for installation, calendar setup, read-only scheduling, AI clients and troubleshooting.

## Manual Setup & Local Sync

**Recommended** — Extract the repository ZIP to a normal folder, open PowerShell there and run `.\bootstrap.cmd` (or double-click it). Review the missing tools before agreeing to winget installation. Finish sign-in in the dedicated browser. Run again to resume. Use `.\bootstrap.cmd -CheckOnly` for a read-only preview, `-SkipSetup` for dependencies only, or follow the manual steps below.

**4-step roadmap:** `1. Install dependencies` → `2. Run .\mmu.cmd setup` → `3. Connect MCP to your AI assistant` → `4. Optional: Calendar & daily background sync`

### 1. Install & Run Tests (Windows, Python 3.11+ & Node.js 18+)

New PC? Install Python, Node.js and Git in one line (then close and reopen PowerShell so they are on `PATH`):

```powershell
winget install Python.Python.3.12 OpenJS.NodeJS.LTS Git.Git
```

Then get the code and set it up:

```powershell
git clone https://github.com/wingkit123/MMU-Academic-Agent.git
cd MMU-Academic-Agent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test,html,pdf]"
npm install --omit=dev
.\.venv\Scripts\python.exe -m pytest -q
```

### 2. Try Instant Mock Mode (Zero Credentials Required)
```powershell
.\.venv\Scripts\python.exe -I -m mmu_agent.mock_stdio
```
In mock mode `health_check` reports `"status": "ok"` with `"synthetic": true`, and `get_upcoming_tasks` returns two sample deadlines 3 and 10 days from today. Nothing is read from eBwise.

Not sure which command to run? `.\mmu.cmd help` shows the main ones; `.\mmu.cmd doctor` checks your setup and prints the next step.

### 3. Connect to Your Local AI Agent (MCP `stdio`)
Copy [.mcp.json.example](.mcp.json.example) to `.mcp.json` for **Claude Code** project-level setup, see [config.example.toml](config.example.toml) for **Codex** TOML, or register the same command in Antigravity / Kiro / Cursor:
```json
{
  "mcpServers": {
    "mmu-ebwise": {
      "command": "C:\\path\\to\\MMU-Academic-Agent\\.venv\\Scripts\\python.exe",
      "args": ["-I", "-m", "mmu_agent.local_snapshot_stdio"]
    }
  }
}
```

### 4. Launch Isolated Browser & Sync Locally
Open a **normal PowerShell window** (Start menu -> PowerShell) and go to the repo folder first. PowerShell starts in `C:\Users\<you>`, where `.\mmu.cmd` does not exist:

```powershell
cd D:\path\to\MMU-Academic-Agent    # the folder you cloned into
.\mmu.cmd setup                        # guided first-time setup (steps below, with checks)
.\mmu.cmd doctor                       # any time: what is set up, what is not, what to do next
```

> **Run sync commands in a normal PowerShell window or the scheduled task, not in an AI app's built-in terminal.**
> Packaged desktop apps (for example the Claude or Codex desktop apps) redirect writes under `%LOCALAPPDATA%` into their own private storage, sometimes on another drive. Atomic snapshot writes then fail with `WinError 17` (`app_data_redirected`) and other terminals never see the data. Reading through the MCP server still works. `.\mmu.cmd doctor` detects this.

`setup` does the following; you can also run the steps yourself:

```powershell
# 1) Launch isolated Chrome/Edge CDP window (127.0.0.1:9224) and log in to eBwise & CLIC
.\mmu.cmd start-browser

# 2) One-time account binding. You type your Moodle numeric user ID (shown while typing,
#    never written to arguments, logs or output). It is NOT your 10-digit student number.
#    Find it: open a current-trimester course -> Participants -> click your own name ->
#    the address bar shows .../user/view.php?id=<digits>&course=... -> use the digits after id=.
.\mmu.cmd enroll
.\mmu.cmd verify-account      # re-check later that the browser is signed in to the bound account

# 3) Refresh eBwise snapshot & deep announcements/activities (pass `-Browser ego` for Ego Browser)
.\mmu.cmd refresh
.\mmu.cmd deep-sync

# 4) On-demand read-only CLIC & optional Outlook Web sync
.\mmu.cmd clic-sync
# Optional: launch browser with Outlook tab (`.\mmu.cmd start-browser -IncludeOutlook`), sign in, then:
.\mmu.cmd outlook-sync -Preview
.\mmu.cmd outlook-sync

# 5) Export standard .ics calendar (works with Google, Apple & Outlook Calendar — zero extra plugins)
.\mmu.cmd export-ics -Preview
.\mmu.cmd export-ics

# 6) [Optional] Direct Google Calendar push (Desktop OAuth client, see docs/CALENDAR.md)
.\mmu.cmd calendar-auth
.\mmu.cmd calendar-sync -Preview   # read-only: shows would_create / would_update / would_skip
.\mmu.cmd calendar-sync
```

**More calendar options** (Google OAuth and optional CLI fallback, what the preview shows, when writes are refused, syllabus PDF import, background sync with `-RunNow` and notifications): see [docs/CALENDAR.md](docs/CALENDAR.md).

```powershell
.\mmu.cmd syllabus-import -PdfPath "<teaching plan>.pdf" -CourseCode MESF6223 -Preview
.\mmu.cmd set-week1 -Week1Monday 2026-11-09
.\mmu.cmd set-language -Language en  # switch calendar & notification text to English (default: zh)
.\mmu.cmd schedule -RunNow           # daily 09:00 and 21:00 background sync, tested once now
```

### 5. Daily Workflow (Manual vs. Automatic Sync)

- **Automatic sync (`.\mmu.cmd schedule -RunNow`)**: Runs daily at `09:00` and `21:00` (catches up if your PC was off). **Keep the dedicated Chrome/Edge window open in the background (minimized is fine)** and signed in to eBwise. Because no MMU password is ever stored, closing that window or letting eBwise expire pauses automatic sync and pops up a clickable Windows notification telling you how to recover.
- **Manual on-demand sync**: Prefer not to leave the browser open? Run `.\mmu.cmd start-browser` → `refresh` / `deep-sync` / `clic-sync` whenever you want fresh data, then close the window when done.
- **CLIC (timetable / attendance / exams)**: PeopleSoft expires after a few idle minutes and often opens extra tabs. Keep **1 CLIC tab** open and run `.\mmu.cmd clic-sync` on demand (timetables and attendance rarely need twice-daily polling).

**Exit codes and output.** Every sync command prints one line of ASCII-only JSON (non-English text is `\u`-escaped, so it parses the same in PowerShell 5.1, PowerShell 7, redirected output and Task Scheduler) and exits `0` on success, `1` on any failure. Failures carry a stable `error` code and the `step` that failed.

**Partial calendar writes.** If `calendar-sync` fails after some events were written (for example the local state file could not be saved), it reports `"status": "partial_failure"` with `"events_may_exist_in_calendar": true`. Do not just run it again: a timed-out write may have reached Google Calendar. Run `.\mmu.cmd calendar-sync -Preview`, check the affected events in Google Calendar, then retry. Events are matched by their `MMU-SYNC-KEY` and updated in place, so a checked retry does not duplicate them (see [docs/CALENDAR.md](docs/CALENDAR.md) section 5).

---

## Explicit Non-Goals (Out of Scope)

To protect student privacy and academic integrity, this project intentionally **does not** support:
- Submitting assignments, posting to forums, or modifying any Moodle/CLIC state.
- Scraping financial/personal CLIC modules (`Campus Finances`, `Financial Aid`, `Personal Information`, `Enrollment`, `E-Voting`).
- Centralized hosting, credential harvesting, or unattended password-storing bots.

See [SECURITY.md](SECURITY.md) for full threat model and privacy boundaries.

---

## Disclaimer

This is an independent open-source project built for personal academic organization. It is **not affiliated with or endorsed by Multimedia University (MMU)**. Licensed under the [MIT License](LICENSE).
