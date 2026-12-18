## MMU Academic Agent v0.3.4

**Windows 10/11 x64** · Download **MMU-Academic-Agent-v0.3.4-windows.zip**, extract it to a new folder and double-click **bootstrap.cmd**. Chrome or Edge is required. Python, Node.js, the browser driver and a Google Calendar desktop OAuth client are bundled. The GitHub source archives do not include these components.

### Changes

- **Silent & faster scheduled sync.** Scheduled tasks run via a windowless `.vbs` launcher, send Windows notifications in-process on Windows PowerShell 5.1, and invoke `fast-check` directly.
- **Dedicated browser memory optimization.** Automatically enables Chrome Memory Saver / Edge Sleeping Tabs for the dedicated profile and trims working-set memory after background sync when minimized.
- **Portal sign-in notifications with cooldown.** Detects eBwise, Outlook (`outlook_login_required` / `outlook_tab_not_found`), and Teams (`teams_login_required` / `teams_tab_not_found`) expiry with a 3-hour cooldown, clearing automatically on recovery.
- **Clearer calendar setup.** Setup notes that calendar auto-sync is enabled and puts the pending calendar step first.

### Upgrading

Run `.\mmu.cmd update` from v0.3.3, and run `.\mmu.cmd schedule` once if you want existing Task Scheduler tasks updated to the new windowless `.vbs` launcher. From v0.3.2 or older, download this ZIP once by hand: keep your old folder until setup succeeds, and run setup in the new folder to update task paths.

Verify the download with `Get-FileHash .\MMU-Academic-Agent-v0.3.4-windows.zip -Algorithm SHA256` and compare with SHA256SUMS.txt. Run `.\bootstrap.cmd -CheckOnly` for an offline check.

[Student guide](https://wingkit123.github.io/MMU-Academic-Agent/) · [Calendar guide](https://github.com/wingkit123/MMU-Academic-Agent/blob/v0.3.4/docs/CALENDAR.md)
