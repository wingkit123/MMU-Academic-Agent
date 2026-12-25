# Installation

Use a Windows account you control, with Chrome or Edge available. Download the latest Windows release ZIP from [GitHub Releases](https://github.com/wingkit123/MMU-Academic-Agent/releases) (recommended — includes ready-to-use Google Calendar sign-in) or the [source ZIP](https://github.com/wingkit123/MMU-Academic-Agent/archive/refs/heads/main.zip), and extract it first. Open a normal PowerShell window in the extracted folder.

```powershell
cd D:\path\to\MMU-Academic-Agent
.\bootstrap.cmd
```

You can also double-click `bootstrap.cmd`. The v0.4.1 Windows x64 release includes Python, Node, Playwright and the Calendar desktop client. Run `.\bootstrap.cmd -CheckOnly` to verify the bundle offline. Source downloads require Python 3.11+, Node 20+ with npm, and Git. The source bootstrap asks before using winget for missing tools.

## Upgrading

From **v0.3.3 or newer**, update from **either PowerShell or CMD**:

- **Fastest (works in both):** Open your `MMU-Academic-Agent` folder in File Explorer, click the address bar, type `powershell` or `cmd`, press Enter, then run (make sure the prompt is not `C:\Windows\System32`):

  ```text
  .\mmu.cmd update
  ```

- **From any folder (including `C:\Windows\System32`), replace `C:\Users\YourName\MMU-Academic-Agent` with your actual folder path:**

  **PowerShell:**
  ```powershell
  & "C:\Users\YourName\MMU-Academic-Agent\mmu.cmd" update
  ```

  **CMD:**
  ```cmd
  "C:\Users\YourName\MMU-Academic-Agent\mmu.cmd" update
  ```

It downloads the latest release from GitHub, verifies its SHA-256 checksum, installs it to `%LOCALAPPDATA%\MMU-Academic-Agent\app\<version>`, and points `app\current` at it while keeping your data and settings. Use `.\mmu.cmd update -Check` to check without installing.

For a source checkout updated with Git, install Node.js 20+ and run `.\bootstrap.cmd -ForceReinstall` once to refresh the existing Playwright browser driver. The default bootstrap skips `npm install` when a driver folder is already present.

From **v0.3.2 or older**, download the latest ZIP once by hand and extract it to a new folder. Run setup from the new folder to refresh scheduled paths, and update your MCP client to use `portable\python.exe` (source checkouts use `.venv\Scripts\python.exe`).

1. In `.\mmu.cmd setup`, choose which modules to enable (`eBwise` is required; CLiC attendance/timetable/exam, Outlook, Teams, and Daily Background Sync are optional; Google Calendar is configured separately). The dedicated browser automatically opens only the login tabs for your selected services. Sign in yourself and approve MFA on your phone. Keep one tab per site.
2. When asked for the numeric Moodle user ID, open a course, choose **Participants**, and open your own profile. Use the digits after `id=` in `.../user/view.php?id=123456&course=789` (ignore `course=789`). Your MMU student number is a different identifier.
3. Watch the live progress board until setup finishes, then run `.\mmu.cmd doctor`. Resolve failed checks before relying on the cache. To change enabled modules or delete/keep a module's local cache later without reinstalling, run `.\mmu.cmd configure`.

## Manual installation

Install the missing prerequisites first. If winget is unavailable, use the Python, Node.js LTS and Git for Windows installers. In the extracted folder run

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test,html,pdf]"
npm.cmd install --omit=dev
.\mmu.cmd setup
.\mmu.cmd doctor
```

If setup stops, fix the reported check and rerun it. For `WinError 17` or `app_data_redirected` use normal Windows PowerShell outside a packaged desktop app. Under `Restricted` use the supplied `.cmd` wrappers. No permanent execution policy change is needed.

Next, choose a [daily workflow](Daily-Workflow.md).
