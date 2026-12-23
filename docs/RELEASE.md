## MMU Academic Agent v0.3.10

**Windows 10/11 x64** · Download **MMU-Academic-Agent-v0.3.10-windows.zip**, extract it to a new folder and double-click **bootstrap.cmd**. Chrome or Edge is required. Python, Node.js, the browser driver and a Google Calendar desktop OAuth client are bundled. The GitHub source archives do not include these components.

### Changes

- **Automatic scan of unread course meeting notices.** Outlook Web sync now opens a limited number of relevant unread course meeting notices on its own and reads their meeting links, so you no longer have to select each message first. The scan is bounded by message count and body length. Opening a message this way may mark it as read in Outlook.
- **Validated meeting links.** Links found by the scan pass the same approved-host check before they reach Google Calendar. Other links are dropped.
- **Readable sync logs.** Sync logs now include a plain-language summary of each run. The machine-readable logs are still kept for troubleshooting.

### Upgrading

Run `.\mmu.cmd update` from v0.3.3–v0.3.9 (works in both PowerShell and CMD from the extracted folder). From v0.3.2 or older, download this ZIP once by hand: keep your old folder until setup succeeds, and run setup in the new folder to update task paths.

Verify the download with `Get-FileHash .\MMU-Academic-Agent-v0.3.10-windows.zip -Algorithm SHA256` and compare with SHA256SUMS.txt. Run `.\bootstrap.cmd -CheckOnly` for an offline check.

[Student guide](https://wingkit123.github.io/MMU-Academic-Agent/) · [Calendar guide](https://github.com/wingkit123/MMU-Academic-Agent/blob/v0.3.10/docs/CALENDAR.md)
