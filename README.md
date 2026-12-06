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

## Preview

<p align="center">
  <img src="docs/assets/demo-overview.png" alt="MMU Academic Agent CLI, Google Calendar Sync, and CLIC Attendance Overview" width="100%" />
</p>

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
    EGO["Local Browser Sync<br/>(Account-Pinned, Read-Only)"]
    DPAPI[("Windows DPAPI<br/>Encrypted Snapshots<br/>%LOCALAPPDATA%")]
    MCP["MCP Server (stdio only)<br/>13 Read-Only Tools"]
    GCAL["Idempotent Google Calendar Sync<br/>(Course Title + Advance Reminders)"]
  end

  subgraph Agents["Any Local MCP Agent"]
    AGY["Antigravity / Codex / Kiro / Claude"]
    CAL["Google Calendar / Mobile Reminders"]
  end

  EB --> EGO
  CL --> EGO
  EGO --> DPAPI
  DPAPI --> MCP
  DPAPI --> GCAL
  MCP --> AGY
  GCAL --> CAL
```

---

## MCP Tools (13 Read-Only Tools)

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

---

## Key Engineering Highlights

- **Fail-Closed by Default**: Without explicit opt-in flags, the MCP server only serves synthetic mock data. Local real-data MCP output is hard-locked to `stdio` transport and rejects `--http`.
- **Account-Bound DPAPI Encryption**: Snapshots, deep announcement caches, and CLIC caches are encrypted with Windows `CryptProtectData` bound to the Windows user SID and pinned account identity.
- **PeopleSoft Session-Expiry Resilience**: CLIC enforces short idle timeouts (`cmd=expire`). `clic-sync` runs on-demand after user login and fails closed immediately if the session expires mid-run.
- **Idempotent Google Calendar Sync**: Uses `[MMU-SYNC-KEY: ...]` fingerprints to update existing events in place without duplicates, formats titles with clean **Course Titles** (not cryptic course codes), and schedules tiered advance reminders (`14d / 7d / 3d / 1d`) + announcement-extracted test/blended-week alerts.
- **Untrusted-Content Boundary**: Course descriptions, forum posts, and PDFs are explicitly labeled as untrusted data to mitigate indirect prompt injection.
- **430+ Automated Tests**: Unit and integration coverage across parsers, DPAPI codecs, calendar idempotency, MCP stdio handshake, and fail-closed guards.

---

## Quick Start

### 1. Install & Run Tests (Windows, Python 3.11+)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
.\.venv\Scripts\python.exe -m pytest -q
```

Optional extras for HTML/Markdown parsing and local PDF extraction:
```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[html,pdf]"
```

### 2. Try Instant Mock Mode (Zero Credentials Required)
```powershell
.\.venv\Scripts\python.exe -I -m mmu_agent.mock_stdio
```

### 3. Connect to Your Local AI Agent (MCP `stdio`)
See [config.example.toml](config.example.toml) for Codex TOML, or register the same command in Antigravity / Kiro / Claude Code:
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

### 4. Local Sync Commands
```powershell
# Refresh eBwise snapshot & deep announcements/activities
pwsh -NoProfile -File .\scripts\agent.ps1 refresh
pwsh -NoProfile -File .\scripts\agent.ps1 deep-sync

# On-demand read-only CLIC sync (after logging into CLIC in your local browser space)
pwsh -NoProfile -File .\scripts\agent.ps1 clic-sync

# Preview & sync deadlines/notices to Google Calendar (idempotent)
pwsh -NoProfile -File .\scripts\agent.ps1 calendar-sync -Preview
pwsh -NoProfile -File .\scripts\agent.ps1 calendar-sync
```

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
