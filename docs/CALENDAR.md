# Calendar sync guide

Two ways to get MMU dates into a calendar:

| | `.\mmu.cmd export-ics` | `.\mmu.cmd calendar-sync` |
|---|---|---|
| Needs | nothing extra | Desktop OAuth or optional CLI |
| Works with | Google, Apple, Outlook (import the file) | Google Calendar directly |
| Updates | re-import the file | events updated in place on every run |

Run every command below from a **normal PowerShell window** in the repo folder (`cd D:\path\to\MMU-Academic-Agent`), not from an AI app's built-in terminal (see the README note about `WinError 17`).

## 1. Connect Google Calendar

- **Recommended (Release ZIP):** Download the latest Windows release ZIP from [GitHub Releases](https://github.com/wingkit123/MMU-Academic-Agent/releases) — it already bundles the desktop OAuth client (`gcal-client-secrets.json` inside the extracted folder, never committed to source control). Just run one command. It opens Google sign-in the first time, then syncs:

```powershell
.\mmu.cmd calendar-sync
```

`.\mmu.cmd calendar-auth` still works on its own (for example `-Status`, `-Logout`, or `-ClientSecretsPath` below).

- **From source checkout / custom Google Cloud project:** Enable the Calendar API in your Google Cloud project and download a **Desktop app** OAuth client from [Google Auth Platform](https://console.cloud.google.com/auth/clients). For small-group sharing (up to 100 users) without maintaining a test-user allowlist or 7-day token expiry, set Audience to **External** and click **Publish App** (leave unverified — users click *Advanced → Go to MMU Academic Agent* once on first sign-in). Keep the JSON file outside this repository.

```powershell
.\mmu.cmd calendar-auth -ClientSecretsPath "D:\private\desktop.json"
.\mmu.cmd calendar-auth -Status
```

Alternatively place the file at `%LOCALAPPDATA%\MMU-Academic-Agent\runtime\gcal-client-secrets.json` and run `.\mmu.cmd calendar-auth`. Discovery priority is: explicit `-ClientSecretsPath` > `MMU_GCAL_CLIENT_ID` (with optional `MMU_GCAL_CLIENT_SECRET`) > `%LOCALAPPDATA%\...\gcal-client-secrets.json` > bundled release `gcal-client-secrets.json`. No client ships in this Git repository. [Google desktop OAuth](https://developers.google.com/identity/protocols/oauth2/native-app) uses a temporary loopback callback and PKCE (if your browser cannot open automatically, the CLI prints a copyable sign-in URL while continuing to listen locally). Approve only Calendar events access. Connecting stores the DPAPI token locally and **never writes events automatically** (`writes_performed: 0`). Status checks local expiry, not server revocation. Reconnect on `gcalendar_auth_required`, `gcalendar_auth_denied`, or `gcalendar_auth_timeout`. Use `.\mmu.cmd calendar-auth -Logout` to forget the local token, revoke local auto-write authorization, and remove access separately in your Google account.

### Optional CLI fallback

`MMU_CALENDAR_PROVIDER` accepts `native`, `gcalendar_cli` or `auto` (default). Auto prefers a stored native token, otherwise tries the CLI. After logout an authenticated CLI may still sync. Set native explicitly to prevent fallback.

`gcalendar` is a separate command-line tool from Antigravity's `gcalendar` plugin (installed via the Agent Marketplace). This project does not ship or install it. `calendar-sync` looks for it in two places:

1. `gcalendar` on `PATH`
2. `%USERPROFILE%\.gemini\config\plugins\gcalendar\skills\gcalendar\scripts\gcalendar.cmd`

Check:

```powershell
.\mmu.cmd doctor          # the "gcalendar" line says found / not found
```

Sign in once, in a normal PowerShell window (a browser window opens for Google sign-in):

```powershell
gcalendar auth login
```

The agent only uses these subcommands:

- `readonly search` (find existing MMU events by their `MMU-SYNC-KEY`)
- `mutate create` / `mutate update` / `mutate recurring`

It always passes `--send-updates none`. It never deletes events.

## 2. Sync

```powershell
.\mmu.cmd calendar-sync
```

One command does the whole flow:

1. If Google Calendar is not connected yet, it opens Google sign-in first.
2. It compares your MMU deadlines and notices with what is already in Google Calendar.
3. If something is new or changed, it lists those events and asks `Write these to Google Calendar? [y/N]`. If nothing changed, it says so and writes nothing.
4. The first time, it also asks once whether background syncs may update the calendar automatically.

Writes stop when a date change is unclear, the search was incomplete (see section 3), or the write gate is closed (see section 4).

For scripts or troubleshooting, `.\mmu.cmd calendar-sync -Preview -Json` prints the full plan as JSON without writing (`remote_comparison`, `write_gate`, `undated_items`, `remote_search_truncated`).

> **Three-state authorization:** Connecting Google Calendar (`calendar-auth`), confirming a manual write (`calendar-sync`), and allowing background scheduled writes (`calendar_auto_write`) are tracked separately in `user-preferences.json` (v2). Scheduled sync (`MMU_SCHEDULED_RUN=1`) never writes to Google Calendar unless `calendar_auto_write` is explicitly authorized. Use `.\mmu.cmd configure` at any time to toggle Calendar or daily background sync.

### Choose the calendar and reminders

By default events go to your main Google calendar (`primary`). To keep MMU events in their own calendar:

1. Open [Google Calendar](https://calendar.google.com) on a computer. Next to **Other calendars** click **+** > **Create new calendar**, name it `MMU Academic` and click **Create calendar**.
2. Open **Settings**, select **MMU Academic** under *Settings for my calendars*, then scroll to **Integrate calendar** and copy the **Calendar ID** (it looks like `abc123...@group.calendar.google.com`).
3. Save it locally and preview:

```powershell
.\mmu.cmd configure -CalendarId "abc123...@group.calendar.google.com"
.\mmu.cmd calendar-sync -Preview
.\mmu.cmd calendar-sync            # review and confirm the first write to the new calendar
```

Saving the ID only changes `user-preferences.json` on this PC. It does not contact Google, create a calendar, write or delete events, or change the scheduled task. Because the target changed, it turns off the earlier write confirmation and automatic updates; background sync writes nothing until you run `.\mmu.cmd calendar-sync` and confirm again. Events already in the previous calendar stay there: they are not moved or deleted. Remove them by hand in Google Calendar if you no longer want them. Go back with `.\mmu.cmd configure -CalendarId primary`.

Each calendar keeps its own local sync state (`calendar-sync-state.json` for `primary`, `calendar-sync-state-<hash>.json` for others), so a new calendar never reuses event IDs from another. Deadline/notice sync and `-Timetable` both use the saved calendar. For a one-off run, `.\mmu.cmd calendar-sync -Preview -CalendarId "<id>"` (or without `-Preview`, after you confirm) targets another calendar without changing the saved one or its write consent.

Advance reminders are 09:00 (MYT) planning events before a due date. Pick how many with `.\mmu.cmd configure -ReminderProfile <name>`:

| Profile | Assignments | Projects | Tests and exams from notices |
|---|---|---|---|
| `active` (default) | 7, 3, 1 days before | 14, 7, 3, 1 | as announced (usually 14, 7, 3, 1) |
| `balanced` | 3, 1 | 7, 3, 1 | 7, 3, 1 |
| `quiet` | 1 | 3, 1 | 3, 1 |

Submitted assignments get no reminders. Blended-week and class-change reminders are unchanged. A profile only affects reminders planned from now on. Choosing fewer reminders never deletes reminder events already in Google Calendar; delete those by hand if you want them gone.

Google Calendar notifications on each MMU event (the phone or desktop alerts) are a separate setting. Setup asks for them when Google Calendar is on, and you can change them later in `.\mmu.cmd configure` or with:

```powershell
.\mmu.cmd configure -EventReminders "7d,3d,1d,30m,0"   # up to 5 different times; d/h/m; 0 = when the event starts
.\mmu.cmd configure -EventReminders default            # use the notifications set in Google Calendar
```

The longest time allowed is 4 weeks (40320 minutes). Until you choose, events keep the calendar's own default notifications, as before. The notifications go on deadline events, announcement/syllabus/Outlook notice events and newly created weekly class series. They do not go on the 09:00 advance-planning entries (`[MMU 3 days left]` and similar), which are reminders already. After a change, the next `calendar-sync` preview shows the MMU events as changed once, and lists the notifications it will set. Weekly class series already in Google Calendar keep their notifications. Custom notifications need the built-in Google connection; with the `gcalendar` CLI fallback the sync stops with `event_reminders_unsupported_provider` and writes nothing.

<details>
<summary>中文说明：单独的 "MMU Academic" 日历与提醒强度</summary>

1. 在电脑上打开 Google Calendar，点 **其他日历** 旁的 **+** > **创建新日历**，命名为 `MMU Academic` 并创建。
2. 打开 **设置**，在 *我的日历的设置* 中选中 **MMU Academic**，在 **集成日历** 里复制 **日历 ID**（形如 `abc123...@group.calendar.google.com`）。
3. 在本机保存并预览：`.\mmu.cmd configure -CalendarId "<日历 ID>"`，然后 `.\mmu.cmd calendar-sync -Preview`，再运行 `.\mmu.cmd calendar-sync` 确认第一次写入。

保存日历 ID 只修改本机设置，不会连接 Google、不会创建日历、不会写入或删除事件，也不会改动计划任务。更换目标日历后，之前的写入确认和自动更新授权会被关闭，后台同步在你重新确认前不会写入。原来日历里的事件不会被移动或删除。改回主日历：`.\mmu.cmd configure -CalendarId primary`。

提醒强度可选 `active`、`balanced` 或 `quiet`。例如，`.\mmu.cmd configure -ReminderProfile balanced`。`active`（默认）与之前完全相同；`balanced`：普通作业提前 3/1 天，项目和考试/测验 7/3/1 天；`quiet`：普通作业 1 天，项目和考试/测验 3/1 天。已提交的作业不提醒。调低强度只影响之后生成的提醒，已经写入 Google Calendar 的旧提醒不会被删除，需要时请手动删除。

</details>

### Weekly classes (CLIC timetable)

```powershell
.\mmu.cmd calendar-sync -Timetable -Preview   # list the class series that would be created
.\mmu.cmd calendar-sync -Timetable            # create one weekly series per class
.\mmu.cmd calendar-sync -AcceptTimetable      # after a timetable_update_requires_review stop (see section 3)
```

### Language

Setup asks which language to use for calendar text and Windows notifications: English or Chinese. Until you choose, it follows your Windows display language (Chinese only when Windows is in Chinese). Anyone who already synced before v0.3.2 keeps Chinese. Change it later in `.\mmu.cmd configure`, or with:

```powershell
.\mmu.cmd set-language -Language en
.\mmu.cmd set-language -Language zh
```

Events already in your calendar change to the new language the next time they are updated. Class series stop once with `timetable_update_requires_review`; run `.\mmu.cmd calendar-sync -AcceptTimetable` to continue.

## 3. How duplicates are avoided

Every event description ends with `[MMU-SYNC-KEY: ...]`. On each run the agent searches your calendar for that key and updates the matching event, rather than creating a new one.

- **Assessments** use a stable key per course and assessment (`notice:<course id>:quiz-1`). If a newer announcement moves Quiz 1, the same calendar event moves.
- **Upgrading from older versions:** events created under the old per-announcement key are found through a legacy-key lookup and re-keyed in place.
- **Incomplete result page:** the agent uses saved event IDs for events outside the search results. If a planned event cannot be matched, it stops with `gcalendar_search_incomplete`. An update failure does not prove deletion, so the agent stops rather than creating another event. Check the calendar and restore the local state or resolve the affected event before retrying.
- **Unreadable search output:** the run stops with `gcalendar_invalid_response` instead of assuming "no events" and creating duplicates.
- **Recurring timetable changes:** existing series are not automatically changed when the proposed schedule differs, because the CLI update path does not verify recurrence changes. The run writes nothing and stops with `timetable_update_requires_review`, listing the affected classes. Check those series in Google Calendar (fix them by hand if your timetable really changed), then run `.\mmu.cmd calendar-sync -AcceptTimetable`: it records the series already in your calendar as current and writes nothing to Google Calendar. This also clears the one-time stop after upgrading from an older version or after `set-language`.
- **Term end date:** set Week 1 (`.\mmu.cmd set-week1`) so class series end 14 weeks later. Without it, the first run guesses an end date (97 days ahead) and saves it, so later runs reuse the same date instead of moving it every day.
- **Windows command shims:** when `gcalendar` resolves to a Windows `.cmd` launcher, `calendar-sync` resolves and invokes the underlying `gcalendar-*.exe` binary directly so titles containing `& | < > ^ " !` are passed verbatim without `cmd.exe` interpretation. If the binary cannot be resolved and a `.cmd`/`.bat` shim must be called, those characters (along with `( ) %`) are replaced with fullwidth equivalents instead of stopping the sync.
- **Ambiguous assessment notices:** when multiple notices cannot be matched safely, preview reports `review_required` and live sync is blocked until the announcements and existing calendar are reviewed. This includes repeated unnumbered assessments and multiple follow-ups that could refer to separate events.
  There is no manual override for an unresolved match; use the preview and maintain the affected calendar entries manually until the source data can be disambiguated.

## 4. When the agent refuses to write (degraded-cache rules)

The agent writes nothing to Google Calendar, and reports `"status": "blocked"` with a `reason`, when:

| `reason` | Meaning | Fix |
|---|---|---|
| `last_refresh_failed_auth` | The last `refresh` failed because the eBwise session was not signed in, or was signed in to a different account | Sign in again in the dedicated window, run `.\mmu.cmd refresh` |
| `account_mismatch` | The local data belongs to a different account than the bound one | `.\mmu.cmd verify-account`, then `refresh` |
| `snapshot_paused` | Sync is paused | `.\mmu.cmd resume` |
| `snapshot_never_synced` | No successful refresh yet | `.\mmu.cmd refresh` |
| `calendar_auto_write_not_authorized` | Scheduled run attempted a calendar write before explicit auto-write consent | Run `.\mmu.cmd calendar-sync` interactively to review and authorize, or keep calendar manual |
| `calendar_target_not_authorized` | A scheduled run was pointed at a calendar other than the saved one | Run `.\mmu.cmd calendar-sync` interactively, or save the calendar with `configure -CalendarId` |

The preview still works when blocked, so you can see what would happen.

## 5. If a run stops halfway

If some events were written and then something failed, the output is:

```json
{"status": "partial_failure", "failed_stage": "calendar-write", "events_may_exist_in_calendar": true, "safe_retry": "..."}
```

`failed_stage` is `calendar-write` (Google stopped answering) or `state-save` (the local state file could not be saved). A timed-out write may have succeeded. Preview and inspect the affected events before retrying; do not assume that an interrupted run wrote nothing.

### Upgrading an earlier ICS export

Assessment identifiers changed between versions. Re-importing a newer `.ics` into a calendar that already contains the old export can leave duplicate entries, because an import cannot safely remove previously imported events. Inspect the old imported events and remove them manually only after identifying them, or import the new file into a separate calendar. Calendar applications differ in how they handle repeated imports; verify their behavior before replacing anything.

## 6. Date types

Announcements and syllabus rows are sorted into four types:

| Type | Example | Google Calendar | `.ics` export |
|---|---|---|---|
| timed | "Quiz 1 on 5 Dec, 2-3pm" | timed event | timed event |
| date only | "Test 2 is on 12 Dec" | 08:00 marker, title ends "(时间未公布)" (English: "(time TBA)") | all-day event |
| week only | "Quiz 2: Week 8" | 08:00 Monday marker | all-day, Monday to Friday |
| undated | "Presentation details later" | not written | not written |

Other rules:

- **Results:** lines about results, marks or grades ("Quiz 1 marks released on ...") are ignored.
- **Reschedules:** in "postponed to ...", the date after "to" is used.
- **Sections:** with a section profile (`%LOCALAPPDATA%\MMU-Academic-Agent\runtime\sections.json`), each line is checked, so a "TC1L: Quiz 2 on ..." line is skipped when you are in TC2L.

## 7. Syllabus / teaching-plan PDFs

1. In the **dedicated browser window** (signed in to your bound account), download the course's syllabus or teaching plan PDF from eBwise.
2. Preview what it finds:

   ```powershell
   .\mmu.cmd syllabus-import -PdfPath "$env:USERPROFILE\Downloads\MESF6223 Teaching Plan.pdf" -CourseCode MESF6223 -Preview
   ```

3. Save it (stores only the parsed rows, DPAPI-encrypted and bound to your account; the PDF text is not kept):

   ```powershell
   .\mmu.cmd syllabus-import -PdfPath "$env:USERPROFILE\Downloads\MESF6223 Teaching Plan.pdf" -CourseCode MESF6223
   ```

4. Week-based rows need the trimester's Week 1 Monday. It is guessed from announcements; set it yourself if the guess is wrong:

   ```powershell
   .\mmu.cmd set-week1 -Week1Monday 2026-11-09
   ```

5. `calendar-sync` and `export-ics` now include the syllabus dates.

Rules:

- If an announcement gives a date for the same assessment, **the announcement wins**, and the event is moved in place.
- Rows without a week or date (often "Final Examination") are listed under `undated_items`.
- Courses no longer in your eBwise course list are ignored.

Manage imports:

```powershell
.\mmu.cmd syllabus-list
.\mmu.cmd syllabus-remove -CourseCode MESF6223
```

The parser reads common table layouts ("Quiz 1 10% Week 4", "Week 7: Mid-Term Test (20%)", cells split across lines). If a syllabus is not recognised, `rows_found` is 0. Please open an issue with the row layout (not the PDF itself).

## 8. Background sync and desktop notifications

> **Browser requirement:** Scheduled sync (`09:00` and `21:00`) connects to the dedicated Chrome/Edge window on `127.0.0.1:9224`. Keep that window open (minimized in the background is fine) and signed in to eBwise. Because this project never stores your MMU password, closing the browser or letting the eBwise session expire stops background sync and triggers a Windows notification telling you to reopen or sign in again. CLIC is intentionally excluded from background sync because PeopleSoft expires after a few idle minutes — run `.\mmu.cmd clic-sync` on demand when you want fresh timetable/attendance data.

```powershell
.\mmu.cmd schedule                    # every day at 09:00 and 21:00; catches up if the PC was off
.\mmu.cmd schedule -IncludeOutlook    # also check Outlook Web and notify on new academic mail
.\mmu.cmd schedule -RunNow            # install or update it, run it now, wait, and show each step's result
.\mmu.cmd schedule -Uninstall
```

`-RunNow` shows each step and its result in the terminal. View Log opens a readable text report. The underlying `%LOCALAPPDATA%\MMU-Academic-Agent\runtime\scheduled-sync.log` is used by the scheduler and contains status codes and counts only, never course content.

Windows notifications appear:

- when calendar events were created or updated
- when sign-in expired or the browser is not running
- when the calendar was blocked or only partly written
- with `-IncludeOutlook`, when the number of academic emails goes up

When something needs you, the notification names the command to run (for example `.\mmu.cmd calendar-sync`). Run .\mmu.cmd schedule once after upgrading to enable per-user notification actions. Click Open eBwise Login, Start Dedicated Browser or Open Outlook to focus the dedicated browser or open a tab. Complete sign-in and MFA yourself. View Log opens a readable report. Calendar errors open the report directly. Without protocol registration, clicks fall back to the readable report. Uninstalling the schedule removes this installation's protocol.

For Outlook, the notification shows counts only, never subjects. Outlook needs the dedicated window started with `.\mmu.cmd start-browser -IncludeOutlook` and signed in.

Outlook sync can open relevant unread course meeting notices to extract approved meeting links. Opening a notice may mark it as read. The default scan opens at most three unread candidates per run and stops when its time budget is reached. Unrelated or unclassified unread mail stays unopened.
