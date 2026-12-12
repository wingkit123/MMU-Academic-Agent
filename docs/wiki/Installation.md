# Installation

Use a Windows account you control, with Chrome or Edge available. Download the [project ZIP](https://github.com/wingkit123/MMU-Academic-Agent/archive/refs/heads/main.zip) and extract it first. Open a normal PowerShell window in the extracted folder.

```powershell
cd D:\path\to\MMU-Academic-Agent
.\bootstrap.cmd
```

You can also double-click `bootstrap.cmd`. The installer checks Python 3.11+, Node 18+ with npm and Git. It asks before using winget for missing tools, then creates the virtual environment, installs packages, runs diagnostics and starts setup. `.\bootstrap.cmd -CheckOnly` previews these steps. Use `.\bootstrap.cmd -SkipSetup` to install dependencies without signing in.

1. In the new dedicated window, sign in to eBwise and CLIC yourself. Approve MFA on your phone. Keep one tab per site.
2. When asked for the numeric Moodle user ID, open a course, choose **Participants** and open your own profile. Use the digits after `id=` in the profile URL. Your MMU student number is a different identifier.
3. Finish the prompts, then run `.\mmu.cmd doctor`. Resolve failed checks before relying on the cache. A missing optional Google connection is fine.

## Manual installation

Install the missing prerequisites first. If winget is unavailable, use the Python, Node.js LTS and Git for Windows installers. In the extracted folder run

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test,html,pdf]"
npm install --omit=dev
.\mmu.cmd setup
.\mmu.cmd doctor
```

If setup stops, fix the reported check and rerun it. For `WinError 17` or `app_data_redirected` use normal Windows PowerShell outside a packaged desktop app. Under `Restricted` use the supplied `.cmd` wrappers. No permanent execution policy change is needed.

Next, choose a [daily workflow](Daily-Workflow.md).
