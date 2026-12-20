## MMU Academic Agent v0.3.5

**Windows 10/11 x64** · Download **MMU-Academic-Agent-v0.3.5-windows.zip**, extract it to a new folder and double-click **bootstrap.cmd**. Chrome or Edge is required. Python, Node.js, the browser driver and a Google Calendar desktop OAuth client are bundled. The GitHub source archives do not include these components.

### Changes

- **Forum intro capture & change detection.** Deep sync captures `#intro` / `.activity-description` text from all Moodle forums (even without discussion posts), and fast-check monitors all forums with intro hash change detection.
- **Multiline exam date/time parsing.** Merges cross-line `Date:`, `Time:`, `Mode:`, `Venue:`, `Location:`, and `Room:` fields inside assessment announcements without bleeding across separate assessments, fixing exams that fell back to `08:00 (时间未公布)`.
- **Actionable notifications & 15-minute refresh.** Restores actionable sync/login notifications, replaces stale auth toasts on a 15-minute schedule (`ExpirationTime`), clears them on recovery, and keeps CLiC checks running even when eBwise reports `login_required`.
- **Docs polish.** Updated website typography, geometry, motion, and spec-sheet copy.

### Upgrading

Run `.\mmu.cmd update` from v0.3.3 or v0.3.4. From v0.3.2 or older, download this ZIP once by hand: keep your old folder until setup succeeds, and run setup in the new folder to update task paths.

Verify the download with `Get-FileHash .\MMU-Academic-Agent-v0.3.5-windows.zip -Algorithm SHA256` and compare with SHA256SUMS.txt. Run `.\bootstrap.cmd -CheckOnly` for an offline check.

[Student guide](https://wingkit123.github.io/MMU-Academic-Agent/) · [Calendar guide](https://github.com/wingkit123/MMU-Academic-Agent/blob/v0.3.5/docs/CALENDAR.md)
