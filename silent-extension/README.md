# MMU Silent Sync — Lightweight Browser Extension + Local Dashboard

An optional, ultra-lightweight, **read-only** companion mode for `MMU-Academic-Agent` designed for students who want:
- **Zero duplicate login & zero dedicated CDP browser**: reuses your existing signed-in Chrome / Edge session on `ebwise.mmu.edu.my` and `clic.mmu.edu.my`.
- **Zero third-party Python dependencies**: pure Python 3.11+ standard library (`receiver.py` + `report_generator.py`), running silently via `pythonw.exe` with no console window.
- **No Google Calendar required**: includes a built-in, offline-capable local academic dashboard right inside the extension (**Today's Overview**, **Interactive Monthly Deadline Calendar**, **Daily Timetable Mon–Sun**, and **Announcements & Attendance**), plus automatic local `data/snapshot.json` and `data/report.md` generation.
- **Failure notifications**: native browser/Windows desktop notifications when a session expires, extraction fails, or the local receiver is offline (with 30-minute cooldown throttling).

## Architecture

```text
Chrome / Edge (your normal browser, already signed in)
  └── extension/ (Manifest V3, read-only)
        ├── content_ebwise.js   -> Detects eBwise sesskey & triggers Moodle read-only AJAX
        ├── content_clic.js     -> Watches PeopleSoft Fluid SPA/iframes for schedule & attendance
        ├── background.js       -> Hourly silent eBwise refresh, desktop failure alerts, POSTs to loopback
        ├── popup.html/js       -> Quick status card, manual sync buttons, open dashboard button
        └── dashboard.html/js   -> Full-page local dashboard (Overview, Calendar, Daily Classes, Announcements)
              │
              ▼  HTTP (127.0.0.1:18765 only, X-MMU-Token authenticated)
  receiver.py (pythonw.exe, zero console window)
        ├── data/snapshot.json  -> Atomic JSON snapshot (gitignored)
        ├── data/report.md      -> Human-readable Markdown summary (gitignored)
        └── logs/sync.log       -> Rotating UTF-8 log (gitignored)
```

## Quick Start (Windows)

### 1. Start the silent local receiver (auto-generates local token)
```powershell
cd silent-extension
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup_autostart.ps1
```
This automatically generates a random local-only token (`data/local_token.txt` and `extension/token.js`, both gitignored) and registers a logon task using `pythonw.exe` listening only on `127.0.0.1:18765`.

### 2. Load the extension in Chrome or Edge
1. Open `chrome://extensions` (or `edge://extensions`) and enable **Developer mode**.
2. Click **Load unpacked** and select `silent-extension/extension/`.
3. Refresh your open **eBwise** / **CLiC** tabs (or click the extension icon → **📊 查看结果 / 日历 / 每日课表**).

### Uninstall
```powershell
cd silent-extension
.\setup_autostart.ps1 -Remove
```
Then remove the unpacked extension in `chrome://extensions`.

## Security & Privacy
- **100% read-only**: never submits assignments, posts to forums, or modifies Moodle/PeopleSoft state.
- **Loopback-only + Token-authenticated**: `receiver.py` binds exclusively to `127.0.0.1:18765`, enforces `X-MMU-Token` via `hmac.compare_digest`, and restricts CORS to `chrome-extension://` origins.
- **No credentials stored**: never asks for or stores passwords; all synced academic data stays strictly local under `data/`.
