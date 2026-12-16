## MMU Academic Agent v0.3.2

**Windows 10/11 x64** · Download **MMU-Academic-Agent-v0.3.2-windows.zip**, extract it to a new folder and double-click **bootstrap.cmd**. Chrome or Edge is required. Python, Node.js, the browser driver and a Google Calendar desktop OAuth client are bundled. The GitHub source archives do not include these components.

### Changes

- **Choose your language.** Setup asks whether calendar events and Windows notifications should be in English or Chinese. Change it later in `.\mmu.cmd configure`. Until you choose, it follows your Windows display language. If you already synced, you keep Chinese and existing events stay the same.
- **Smaller download.** The story film is no longer inside the ZIP. Watch it on the website or download it from the v0.3.1 release.
- **Calendar sign-in warning.** You now see a warning if the Calendar connection status cannot be saved.

### Upgrading

Keep your old folder until setup succeeds. Run setup in the new folder to update task paths. MCP clients should point to `portable\python.exe -I -m mmu_agent.local_snapshot_stdio` in the extracted folder. Keep the dedicated browser open. No MMU sign-in or MFA is automated.

Verify the download with `Get-FileHash .\MMU-Academic-Agent-v0.3.2-windows.zip -Algorithm SHA256` and compare with SHA256SUMS.txt. Run `.\bootstrap.cmd -CheckOnly` for an offline check.

[Student guide](https://wingkit123.github.io/MMU-Academic-Agent/) · [Calendar guide](https://github.com/wingkit123/MMU-Academic-Agent/blob/v0.3.2/docs/CALENDAR.md)
