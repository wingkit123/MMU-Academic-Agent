## MMU Academic Agent v0.4.1

**Windows 10/11 x64** · Download **MMU-Academic-Agent-v0.4.1-windows.zip**, extract it to a new folder and double-click **bootstrap.cmd**. Chrome or Edge is required. The ZIP includes Python, Node.js, the browser driver and a Google Calendar desktop OAuth client. The GitHub source archives do not include these components.

### Changes

- **Assessment week association.** A separate blended-learning Week number no longer becomes the quiz or exam week. Week numbers remain recognized when tutorial or online wording describes the venue.
- **Relative exam dates.** Announcements that say tomorrow use the original posting date in Kuala Lumpur time. Dotted times such as 2.10pm are not treated as dates; ambiguous relative dates remain available for review.
- **Duplicate exam notices.** A relative-date notice and an absolute-date announcement for the same exam and time produce one calendar event.

### Upgrading

From **v0.3.3 or newer**, run `.\mmu.cmd update` from the existing installation in PowerShell or CMD. The updater verifies the ZIP checksum and installs the new version without replacing local data or settings.

For a **source checkout** updated with Git, install Node.js 20+ and run `.\bootstrap.cmd -ForceReinstall` once. The default bootstrap skips `npm install` when an existing Playwright driver is present.

From **v0.3.2 or older**, download this ZIP manually, keep the old folder until setup succeeds, and run setup from the new folder to update scheduled task paths.

Verify the download with `Get-FileHash .\MMU-Academic-Agent-v0.4.1-windows.zip -Algorithm SHA256` and compare with SHA256SUMS.txt. Run `.\bootstrap.cmd -CheckOnly` for an offline check.

[Student guide](https://wingkit123.github.io/MMU-Academic-Agent/) · [Calendar guide](https://github.com/wingkit123/MMU-Academic-Agent/blob/v0.4.1/docs/CALENDAR.md)
