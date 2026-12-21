## MMU Academic Agent v0.3.7

**Windows 10/11 x64** · Download **MMU-Academic-Agent-v0.3.7-windows.zip**, extract it to a new folder and double-click **bootstrap.cmd**. Chrome or Edge is required. Python, Node.js, the browser driver and a Google Calendar desktop OAuth client are bundled. The GitHub source archives do not include these components.

### Changes

- **Calendar & Outlook parsing accuracy.** Handles class replacement and multiline schedules, matches course codes from `@mmu.edu.my` sender names/addresses, strips Moodle forum post headers before extracting event dates/times, and skips truncated eBwise notification emails when the full discussion is cached.
- **TBA downgrade guard & high-signal surfacing.** Prevents date-only `(time TBA)` / `(时间未公布)` placeholders from overwriting existing timed Google Calendar events on the same date, and surfaces `unparsed_high_signal` items for review.
- **CLiC expiry toast cooldown.** Throttled CLiC sign-in expiry Windows Toast reminders to 7 days.
- **Doctor & upgrade UX.** Prefixed `mmu.cmd` hints in `doctor` with `.\` for PowerShell, and updated docs for both PowerShell and CMD `.\mmu.cmd update` commands.

### Upgrading

Run `.\mmu.cmd update` from v0.3.3, v0.3.4, v0.3.5, or v0.3.6 (works in both PowerShell and CMD from the extracted folder). From v0.3.2 or older, download this ZIP once by hand: keep your old folder until setup succeeds, and run setup in the new folder to update task paths.

Verify the download with `Get-FileHash .\MMU-Academic-Agent-v0.3.7-windows.zip -Algorithm SHA256` and compare with SHA256SUMS.txt. Run `.\bootstrap.cmd -CheckOnly` for an offline check.

[Student guide](https://wingkit123.github.io/MMU-Academic-Agent/) · [Calendar guide](https://github.com/wingkit123/MMU-Academic-Agent/blob/v0.3.7/docs/CALENDAR.md)
