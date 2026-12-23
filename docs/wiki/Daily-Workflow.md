# Daily workflow

## Automatic mode

First read [calendar settings](Google-Calendar-and-ICS.md). The schedule can write to a connected Google Calendar. If you only want local files, use manual mode.

```powershell
.\mmu.cmd schedule -RunNow
```

This installs or updates the current user's task for **09:00 and 21:00 local time**, runs it immediately and reports the result. Look for the completion status and individual steps. The account must be logged in. Missed runs can catch up when Windows is available. Keep the dedicated window open and signed in. Minimizing it is fine.

- **Open eBwise Login** focuses or launches the dedicated browser. Finish login and MFA. **Start Dedicated Browser** restores the window when the endpoint was unavailable.
- **View Log** opens a readable sync report. The scheduler keeps its machine-readable log in `%LOCALAPPDATA%\MMU-Academic-Agent\runtime\scheduled-sync.log`. Old installations need `.\mmu.cmd schedule` once to register buttons.
- For optional mail, start with `.\mmu.cmd start-browser -IncludeOutlook` and sign in to Outlook. Enable checking with `.\mmu.cmd schedule -IncludeOutlook`. New academic mail notifications open Outlook.
- For optional Teams Web course updates, start with `.\mmu.cmd start-browser -IncludeTeams` and sign in to Teams. Leave the tab on the All Teams grid to auto-poll multiple course channels read-only, and enable scheduled checking with `.\mmu.cmd schedule -IncludeTeams` (private chats are excluded).
- Run `.\mmu.cmd configure` at any time to toggle modules (CLiC sections, Outlook, Teams, Daily Background Sync, Google Calendar), choose whether to keep or delete a disabled module's local cache, and sync scheduled task options automatically.
- `.\mmu.cmd schedule -Uninstall` removes the task and this checkout's protocol registration.

## Manual mode

```powershell
.\mmu.cmd start-browser
.\mmu.cmd refresh
.\mmu.cmd deep-sync
.\mmu.cmd deadlines
.\mmu.cmd weekly-digest
```

Sign in after launching the browser. Refresh reads eBwise. Deep sync adds announcement and activity details. To check attendance or your enrolled timetable, sign in to CLIC and immediately run `.\mmu.cmd clic-sync`. PeopleSoft expires quickly, so CLIC stays on demand. Keep exactly one CLIC tab. Use `.\mmu.cmd outlook-sync` for an optional signed-in Outlook tab, and `.\mmu.cmd start-browser -IncludeTeams` followed by `.\mmu.cmd teams-sync` for read-only Microsoft Teams Web course channel posts, assignments and online class meetings (private chats are excluded).

For offered sections, use the separate [planner](Timetable-Planner.md) after opening Class Search results yourself.
