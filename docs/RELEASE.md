## MMU Academic Agent v0.3.0

**Windows 10/11 x64** · Download **MMU-Academic-Agent-v0.3.0-windows.zip**, extract it to a new folder and double-click **bootstrap.cmd**. Chrome or Edge is required. Python, Node.js, the browser driver and a Google Calendar desktop OAuth client are bundled. The GitHub source archives do not include these components.

### Changes

- **Faster sync.** Course details run in small batches. Unchanged discussion bodies can be reused for up to 24 hours. Selected optional portals can refresh together.
- **Optional 15-minute checks.** Keep the dedicated browser signed in. The first check records a baseline. New or changed announcement listings and upcoming deadlines trigger a full refresh between the 09:00 and 21:00 runs. The check covers up to ten discussions per known announcement forum and 25 upcoming action events.
- **Calendar consent.** Review the first changes and confirm before writing. You can allow future automatic updates separately. A review flag blocks writes. Change preferences with `.\mmu.cmd configure`.
- **Week-based notices.** Use configured dates, announcement evidence and CLiC term information to resolve Week N. Confirm timetable estimates with `.\mmu.cmd set-week1 -Week1Monday YYYY-MM-DD`.
- **Windows fixes.** Improved browser visibility guidance for packaged terminals, PowerShell compatibility and offline test isolation.

### Upgrading

Keep your old folder until setup succeeds. Run setup in the new folder to update task paths. MCP clients should point to `portable\python.exe -I -m mmu_agent.local_snapshot_stdio` in the extracted folder. Keep the dedicated browser open. No MMU sign-in or MFA is automated.

Verify the download with `Get-FileHash .\MMU-Academic-Agent-v0.3.0-windows.zip -Algorithm SHA256` and compare with SHA256SUMS.txt. Run `.\bootstrap.cmd -CheckOnly` for an offline check.

[Student guide](https://wingkit123.github.io/MMU-Academic-Agent/) · [Calendar guide](https://github.com/wingkit123/MMU-Academic-Agent/blob/v0.3.0/docs/CALENDAR.md)
