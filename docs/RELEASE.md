## MMU Academic Agent v0.4.0

**Windows 10/11 x64** · Download **MMU-Academic-Agent-v0.4.0-windows.zip**, extract it to a new folder and double-click **bootstrap.cmd**. Chrome or Edge is required. The ZIP includes Python, Node.js, the browser driver and a Google Calendar desktop OAuth client. The GitHub source archives do not include these components.

### Changes

- **Separate Google Calendar and reminder choices.** Route MMU events to a dedicated calendar and choose an advance-reminder profile or up to five event notification times.
- **Local dashboards.** The read-only desktop dashboard and optional unpacked Chrome side panel show cached classes, deadlines, announcements and attendance.
- **Academic change notices.** Scheduled checks can show changed announcement or deadline titles, and retry a Windows notice that did not submit.
- **eBwise session recovery.** When eBwise reports an expired session, scheduled sync makes one attempt through its Microsoft 365 sign-in page, verifies the pinned account and retries the failed check. Password, account choice and MFA prompts remain for the user.
- **Release summaries.** Update notices include a short summary when the GitHub release provides one.
- **Source install requirement.** Source checkouts require Node.js 20+ with npm. The packaged ZIP includes its own runtime.

### Upgrading

From **v0.3.3 through v0.3.10**, run `.\mmu.cmd update` from the existing installation in PowerShell or CMD. The updater verifies the ZIP checksum and installs the new version without replacing local data or settings.

For a **source checkout** updated with Git, install Node.js 20+ and run `.\bootstrap.cmd -ForceReinstall` once. The default bootstrap skips `npm install` when an existing Playwright driver is present.

From **v0.3.2 or older**, download this ZIP manually, keep the old folder until setup succeeds, and run setup from the new folder to update scheduled task paths.

Verify the download with `Get-FileHash .\MMU-Academic-Agent-v0.4.0-windows.zip -Algorithm SHA256` and compare with SHA256SUMS.txt. Run `.\bootstrap.cmd -CheckOnly` for an offline check.

[Student guide](https://wingkit123.github.io/MMU-Academic-Agent/) · [Calendar guide](https://github.com/wingkit123/MMU-Academic-Agent/blob/v0.4.0/docs/CALENDAR.md)
