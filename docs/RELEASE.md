## MMU Academic Agent v0.3.9

**Windows 10/11 x64** · Download **MMU-Academic-Agent-v0.3.9-windows.zip**, extract it to a new folder and double-click **bootstrap.cmd**. Chrome or Edge is required. Python, Node.js, the browser driver and a Google Calendar desktop OAuth client are bundled. The GitHub source archives do not include these components.

### Changes

- **Fixed missing Outlook meeting links.** Outlook Web sync now reads a bounded part of the HTML body of already-read messages and of the currently selected message (read or unread), so online meeting links are no longer lost. Capture stays read-only and never opens unread messages, so an unread message is only read if you have already selected it yourself.
- **Approved meeting URL validation.** Only meeting links on approved hosts are kept.
- **Meeting links in Google Calendar.** A validated meeting link is added to the event description and location.

### Upgrading

Run `.\mmu.cmd update` from v0.3.3–v0.3.8 (works in both PowerShell and CMD from the extracted folder). From v0.3.2 or older, download this ZIP once by hand: keep your old folder until setup succeeds, and run setup in the new folder to update task paths.

Verify the download with `Get-FileHash .\MMU-Academic-Agent-v0.3.9-windows.zip -Algorithm SHA256` and compare with SHA256SUMS.txt. Run `.\bootstrap.cmd -CheckOnly` for an offline check.

[Student guide](https://wingkit123.github.io/MMU-Academic-Agent/) · [Calendar guide](https://github.com/wingkit123/MMU-Academic-Agent/blob/v0.3.9/docs/CALENDAR.md)
