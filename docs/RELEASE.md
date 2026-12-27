## MMU Academic Agent v0.4.2

**Windows 10/11 x64** · Download **MMU-Academic-Agent-v0.4.2-windows.zip**, extract it to a new folder and double-click **bootstrap.cmd**. Chrome or Edge is required. The ZIP includes Python, Node.js, the browser driver and a Google Calendar desktop OAuth client. The GitHub source archives do not include these components.

### Changes

- **Default startup tabs.** Launching the dedicated Chrome/Edge window via PowerShell (`.\mmu.cmd start-browser` or notification actions) now keeps eBwise, Outlook, and Microsoft Teams open by default.
- **Sync and logout safety.** Enforces `preview_hash` before Google Calendar writes, preserves other courses' cached announcements during single-course `deep-sync`, and prevents OAuth token refresh from restoring credentials after logout.
- **Mini Dashboard extension icons.** Adds toolbar icons for the unpacked Chrome side-panel extension.

### Upgrading

From **v0.3.3 or newer**, run `.\mmu.cmd update` from the existing installation in PowerShell or CMD. The updater verifies the ZIP checksum and installs the new version without replacing local data or settings.

For a **source checkout** updated with Git, install Node.js 20+ and run `.\bootstrap.cmd -ForceReinstall` once. The default bootstrap skips `npm install` when an existing Playwright driver is present.

From **v0.3.2 or older**, download this ZIP manually, keep the old folder until setup succeeds, and run setup from the new folder to update scheduled task paths.

Verify the download with `Get-FileHash .\MMU-Academic-Agent-v0.4.2-windows.zip -Algorithm SHA256` and compare with SHA256SUMS.txt. Run `.\bootstrap.cmd -CheckOnly` for an offline check.

[Student guide](https://wingkit123.github.io/MMU-Academic-Agent/) · [Calendar guide](https://github.com/wingkit123/MMU-Academic-Agent/blob/v0.4.2/docs/CALENDAR.md)
