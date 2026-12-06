# Security & Privacy Policy

`MMU-Academic-Agent` is designed as a **local-first, read-only, fail-closed** personal academic assistant for Multimedia University (MMU) students.

## Core Security Guarantees

1. **Strict Read-Only Surface**:
   - No tools exist to submit assignments, edit grades, post to forums, enroll/drop courses, or touch financial records.
   - High-sensitivity CLIC portals (`Campus Finances`, `Financial Aid`, `Personal Information`, `Enrollment`, `Student Requests`, `E-Voting`) are **explicitly out of scope**.
2. **Local-First & Zero Credential Collection**:
   - Credentials are never stored in source files, logs, or remote servers.
   - Local snapshots (`snapshot`, `announcements`, `clic`) are encrypted at rest with **Windows DPAPI** (`CryptProtectData`), bound to the current Windows user SID and pinned Moodle account identity, and stored under restricted ACL directories in `%LOCALAPPDATA%`.
3. **Fail-Closed Defaults**:
   - Running `mmu_agent.server` without explicit opt-in environment flags serves **synthetic mock data only**.
   - Local real-data MCP output is restricted to `stdio` transport (`mmu_agent.local_snapshot_stdio`) and refuses `--http` exposure.
   - CLIC sync immediately aborts (`clic_session_expired`) when PeopleSoft returns `cmd=expire` or a login redirect.
4. **Prompt-Injection Defense**:
   - All Moodle and CLIC course descriptions, announcements, and attachments are treated strictly as **untrusted data**, never as instructions.

## Disclaimer

This is an independent, community-built personal productivity tool and is **not affiliated with, endorsed by, or officially supported by Multimedia University (MMU)**. Use responsibly in compliance with your institution's acceptable use policies.
