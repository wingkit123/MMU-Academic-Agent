## MMU Academic Agent v0.4.3

**Windows 10/11 x64** · Download **MMU-Academic-Agent-v0.4.3-windows.zip**, extract it to a new folder and double-click **bootstrap.cmd**. Chrome or Edge is required. The ZIP includes Python, Node.js, the browser driver and a Google Calendar desktop OAuth client. The GitHub source archives do not include these components.

### Changes

- **Deadline & schedule change alerts.** When Google Calendar sync moves an existing deadline or exam time, Windows notifications now show `old -> new` (earlier/later, with earlier deadlines first) and append a one-line audit note to the calendar event description.
- **Scheduled-sync reliability fixes.** Allows non-elevated scheduled sync to read strict single-user snapshots created under elevation, ignores past reference dates (`was held on ...`) in replacement-test notices to prevent false `ambiguous_correction` blocks, and retries transient `deep-sync` CDP fetch errors once.
- **Beginner shortcuts.** Adds double-click `Check-Status.cmd` and `Update-Agent.cmd` shortcuts and clearer post-bootstrap guidance.

### Upgrading

From **v0.3.3 or newer**, run `.\mmu.cmd update` from the existing installation in PowerShell or CMD. The updater verifies the ZIP checksum and installs the new version without replacing local data or settings.

For a **source checkout** updated with Git, install Node.js 20+ and run `.\bootstrap.cmd -ForceReinstall` once. The default bootstrap skips `npm install` when an existing Playwright driver is present.

From **v0.3.2 or older**, download this ZIP manually, keep the old folder until setup succeeds, and run setup from the new folder to update scheduled task paths.

Verify the download with `Get-FileHash .\MMU-Academic-Agent-v0.4.3-windows.zip -Algorithm SHA256` and compare with SHA256SUMS.txt. Run `.\bootstrap.cmd -CheckOnly` for an offline check.

[Student guide](https://wingkit123.github.io/MMU-Academic-Agent/) · [Calendar guide](https://github.com/wingkit123/MMU-Academic-Agent/blob/v0.4.3/docs/CALENDAR.md)
