## MMU Academic Agent v0.3.8

**Windows 10/11 x64** · Download **MMU-Academic-Agent-v0.3.8-windows.zip**, extract it to a new folder and double-click **bootstrap.cmd**. Chrome or Edge is required. Python, Node.js, the browser driver and a Google Calendar desktop OAuth client are bundled. The GitHub source archives do not include these components.

### Changes

- **Fixed timetable-clash email deadline false positive.** Ignored administrative contact/clash lines (such as *"timetable clashes with the examination, kindly email me by or before ..."*) when extracting explicit assessment dates, preventing duplicate `(time TBA)` events and `ambiguous_correction` sync blocks.

### Upgrading

Run `.\mmu.cmd update` from v0.3.3–v0.3.7 (works in both PowerShell and CMD from the extracted folder). From v0.3.2 or older, download this ZIP once by hand: keep your old folder until setup succeeds, and run setup in the new folder to update task paths.

Verify the download with `Get-FileHash .\MMU-Academic-Agent-v0.3.8-windows.zip -Algorithm SHA256` and compare with SHA256SUMS.txt. Run `.\bootstrap.cmd -CheckOnly` for an offline check.

[Student guide](https://wingkit123.github.io/MMU-Academic-Agent/) · [Calendar guide](https://github.com/wingkit123/MMU-Academic-Agent/blob/v0.3.8/docs/CALENDAR.md)
