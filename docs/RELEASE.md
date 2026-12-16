## MMU Academic Agent v0.3.1

**Windows 10/11 x64** · Download **MMU-Academic-Agent-v0.3.1-windows.zip**, extract it to a new folder and double-click **bootstrap.cmd**. Chrome or Edge is required. Python, Node.js, the browser driver and a Google Calendar desktop OAuth client are bundled. The GitHub source archives do not include these components.

### Changes

- **Automatic User ID.** Enrollment reads your eBwise User ID from the signed-in dedicated browser and asks you to confirm it. You can still type it yourself.
- **Clearer Calendar steps.** When Calendar is connected but deep sync fails, setup lists the commands to run in order. The docs explain that "strictly read-only" limits the AI assistant, not you.
- **Quicker CLiC refresh.** CLiC pages continue as soon as they finish loading instead of waiting a fixed time.
- **More checks before release.** The full test suite now runs on every change and before every release.

### Upgrading

Keep your old folder until setup succeeds. Run setup in the new folder to update task paths. MCP clients should point to `portable\python.exe -I -m mmu_agent.local_snapshot_stdio` in the extracted folder. Keep the dedicated browser open. No MMU sign-in or MFA is automated.

Verify the download with `Get-FileHash .\MMU-Academic-Agent-v0.3.1-windows.zip -Algorithm SHA256` and compare with SHA256SUMS.txt. Run `.\bootstrap.cmd -CheckOnly` for an offline check.

[Student guide](https://wingkit123.github.io/MMU-Academic-Agent/) · [Calendar guide](https://github.com/wingkit123/MMU-Academic-Agent/blob/v0.3.1/docs/CALENDAR.md)
