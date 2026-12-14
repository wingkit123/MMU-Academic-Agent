# Google Calendar and ICS

## One-time export

After refresh, run `.\mmu.cmd export-ics`. Import `%LOCALAPPDATA%\MMU-Academic-Agent\exports\mmu-academic.ics` into Google, Apple or Outlook Calendar. The file is plaintext and does not update itself. Repeated imports may duplicate events. For weekly classes, refresh CLIC first with `.\mmu.cmd clic-sync`.

## Connect Google directly

- **If you downloaded the Windows Release ZIP from [GitHub Releases](https://github.com/wingkit123/MMU-Academic-Agent/releases):** skip steps 1–2 and run `.\mmu.cmd calendar-auth` directly (if Google shows "Google hasn't verified this app", click *Advanced → Go to MMU Academic Agent*).

1. *(Source checkout only)* Enable Google Calendar API and create a **Desktop app** OAuth client in [Google Cloud](https://console.cloud.google.com/auth/clients). Set Audience to **External** and click **Publish App** (no test-user allowlist and no 7-day token expiry; up to 100 unverified users, who click *Advanced → Go to MMU Academic Agent* once on first sign-in). Keep the downloaded JSON private.
2. Put it at `%LOCALAPPDATA%\MMU-Academic-Agent\runtime\gcal-client-secrets.json`, or use `.\mmu.cmd calendar-auth -ClientSecretsPath "D:\private\desktop.json"`.
3. For the default path, run `.\mmu.cmd calendar-auth`. Complete consent in the browser (a copyable URL is printed if the browser cannot open automatically). Connecting never writes events automatically. Check the local token with `.\mmu.cmd calendar-auth -Status`.
4. Preview and review the proposed events before running either write command. Interactive `.\mmu.cmd calendar-sync` asks for explicit confirmation (`[y/N]`) before writing, and asks separately before allowing background scheduled auto-writes.

```powershell
.\mmu.cmd calendar-sync -Preview
.\mmu.cmd calendar-sync -Timetable -Preview
```

`.\mmu.cmd calendar-sync` writes deadlines and notices. `.\mmu.cmd calendar-sync -Timetable` creates weekly series from enrolled classes. Planning options never become events. Changing language with `.\mmu.cmd set-language -Language en` or `.\mmu.cmd set-language -Language zh` affects notices and may trigger timetable review.

Google events carry `MMU-SYNC-KEY` markers for reuse. Keep them intact. Ambiguous keys or incomplete searches without reliable IDs stop writes. No event deletion is automated. For a partial failure check Google first and preview again. See [troubleshooting](Troubleshooting.md).

### Optional CLI

An existing `gcalendar` installation can use `gcalendar auth login`. Automatic selection prefers a saved native token and otherwise tries the CLI. Set `$env:MMU_CALENDAR_PROVIDER='native'` in PowerShell to force native mode for that session. `.\mmu.cmd calendar-auth -Logout` forgets the native token only. Revoke access in Google separately.

## Add a teaching plan

Replace the course, PDF path and example Monday. Inspect the preview against the teaching plan before saving.

```powershell
.\mmu.cmd syllabus-import -PdfPath "D:\private\plan.pdf" -CourseCode MESF6223 -Preview
.\mmu.cmd syllabus-import -PdfPath "D:\private\plan.pdf" -CourseCode MESF6223
.\mmu.cmd set-week1 -Week1Monday 2026-11-09
.\mmu.cmd syllabus-list
```

A dated announcement takes priority over a matching syllabus item. Review unresolved dates yourself. See the [full calendar guide](https://github.com/wingkit123/MMU-Academic-Agent/blob/main/docs/CALENDAR.md).
