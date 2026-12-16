## MMU Academic Agent v0.3.3

**Windows 10/11 x64** · Download **MMU-Academic-Agent-v0.3.3-windows.zip**, extract it to a new folder and double-click **bootstrap.cmd**. Chrome or Edge is required. Python, Node.js, the browser driver and a Google Calendar desktop OAuth client are bundled. The GitHub source archives do not include these components.

### Changes

- **Update with one command.** Run `.\mmu.cmd update` to download the newest release, check its checksum and switch to it. Your data and settings stay, and the old version is kept as a fallback. `.\mmu.cmd update -Check` only checks.
- **Update notice.** The scheduled sync checks GitHub once a day and shows one Windows notification for each new version.
- **One calendar command.** `.\mmu.cmd calendar-sync` signs in to Google first when needed, then syncs. It asks before writing only when events are new or changed.
- **No JSON on screen.** Commands print plain text. Add `-Json` if you need JSON.
- **Teams setup retry.** Setup retries a failed Teams sync once, and slow Teams pages no longer time out.

### Upgrading

From v0.3.2 or older, download this ZIP once by hand: keep your old folder until setup succeeds, and run setup in the new folder to update task paths. After that, `.\mmu.cmd update` handles future versions. MCP clients should point to `portable\python.exe -I -m mmu_agent.local_snapshot_stdio` in the extracted folder. Keep the dedicated browser open. No MMU sign-in or MFA is automated.

Verify the download with `Get-FileHash .\MMU-Academic-Agent-v0.3.3-windows.zip -Algorithm SHA256` and compare with SHA256SUMS.txt. Run `.\bootstrap.cmd -CheckOnly` for an offline check.

[Student guide](https://wingkit123.github.io/MMU-Academic-Agent/) · [Calendar guide](https://github.com/wingkit123/MMU-Academic-Agent/blob/v0.3.3/docs/CALENDAR.md)
