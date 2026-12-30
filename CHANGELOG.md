# Changelog

All notable student-facing changes to **MMU Academic Agent** are documented here.  
This file is the single source of truth for the [website changelog](https://wingkit123.github.io/MMU-Academic-Agent/changelog.html) (generated via `scripts/build_changelog.py`).

## [v0.4.3] - 2026-12-30

Surfaces deadline and schedule time changes in Windows notifications and Google Calendar notes, and fixes scheduled-sync ACL and announcement-date blockers.

### Added
- **Deadline & schedule change alerts**: When Google Calendar sync moves an existing deadline, quiz, or class time, Windows Toast now highlights the shift (`old -> new`, earlier/later, with earlier deadlines listed first) and appends a one-line `old -> new` audit note to the updated calendar event description.
- **Beginner shortcuts & feedback**: Added double-click `Check-Status.cmd` and `Update-Agent.cmd` shortcuts, clearer first-run next steps in `bootstrap.cmd`, and student feedback links.

### Fixed
- **Scheduled-sync snapshot ACL recovery**: Accepts strict single-user snapshot ACLs owned by `BUILTIN\Administrators` (from elevated runs) during non-elevated Task Scheduler runs, and normalizes newly written snapshot owners to the current user.
- **Replacement test date parsing**: Ignores historical dates preceded by past-completion phrases (such as `was held on ...`) so replacement-test notices no longer trigger false `ambiguous_correction` calendar write blocks.
- **Deep-sync CDP reliability**: Runs grouped CDP fetches sequentially and retries transient `request_failed` errors once.

---

## [v0.4.2] - 2026-12-27

Dedicated browser startup now keeps eBwise, Outlook, and Microsoft Teams open by default, with tighter sync and OAuth safety guards.

### Improved
- **Dedicated browser startup tabs**: Launching the dedicated Chrome/Edge window via PowerShell (`.\mmu.cmd start-browser` or notification actions) now opens and reuses **eBwise**, **Outlook**, and **Microsoft Teams** by default. Use `-IncludeOutlook:$false` / `-IncludeTeams:$false` (or `-NoOutlook` / `-NoTeams` on `launch-browser.ps1`) to opt out.
- **Mini Dashboard extension icons**: Added toolbar icons for the Chrome side-panel extension.

### Fixed
- **Calendar write preview guard**: Enforced `preview_hash` verification before writing to Google Calendar.
- **Targeted deep-sync preservation**: Running `deep-sync` for a single course no longer clears cached announcements from other courses.
- **Google Calendar logout safety**: Prevented an in-flight OAuth token refresh from restoring credentials after logout.

---

## [v0.4.1] - 2026-12-25

More accurate quiz and exam dates from course announcements.

### Fixed
- **Assessment week association**: Keeps a blended-learning week from being mistaken for a quiz or exam week, while retaining Week numbers when tutorial or online wording describes the venue.
- **Relative exam dates**: Resolves tomorrow from the original announcement date in Kuala Lumpur time and avoids reading dotted times such as 2.10pm as dates. Uncertain relative dates remain available for review.
- **Duplicate exam notices**: When a relative-date notice matches an absolute-date announcement for the same exam and time, only one calendar event is planned.

---

## [v0.4.0] - 2026-12-25

### Added
- **Local dashboard**: Run `.\mmu.cmd dashboard` to view cached class dates, deadlines, announcements and attendance in a private, read-only page.
- **Academic change notices**: The optional fast check shows short titles for changed announcements and deadlines. A failed Windows notification is retried on the next check.
- **Release summaries**: Update notices and the updater show a short summary from the GitHub release's Changes section.
- **Separate calendar**: `.\mmu.cmd configure -CalendarId "<id>"` saves a Google calendar (for example one you created named "MMU Academic") for deadline, notice and timetable sync. It is a local setting: nothing is written to Google, and write confirmation and automatic updates are turned off until you confirm the first write to the new calendar. Events in the previous calendar are not moved or deleted. Each calendar keeps its own local sync state. `primary` stays the default.
- **Reminder profiles**: Choose `active`, `balanced` or `quiet` with `-ReminderProfile`, for example, `.\mmu.cmd configure -ReminderProfile balanced`. `active` (default) matches earlier versions. Choosing fewer reminders does not delete reminder events already in Google Calendar.
- **Custom Calendar alerts**: Set up to five notification times per event, from four weeks before to the event start.
- **Mini Dashboard extension**: Load the unpacked Chrome side-panel extension in the dedicated profile to view locally captured eBwise and CLiC information.
- **eBwise sign-in recovery**: After eBwise confirms an expired session, scheduled sync can try the page's Microsoft 365 sign-in once, verify the pinned account and retry the failed check. Password, account-choice and MFA prompts remain for you.
- **Node.js 20+ for source installs**: Existing source checkouts can refresh the browser driver with `.\bootstrap.cmd -ForceReinstall` after upgrading Node.js.

## [v0.3.10] - 2026-12-23

Finds meeting links in relevant unread Outlook course notices without you opening them first, and makes sync logs easier to read.

### Improved
- **Automatic scan of unread course meeting notices**: Outlook Web sync now opens a limited number of relevant unread course meeting notices on its own and reads their meeting links, so you no longer have to select each message first. The scan is bounded by message count and body length. Opening a message this way may mark it as read in Outlook.
- **Validated meeting links**: Meeting links found by the scan pass the same approved-host check before they reach Google Calendar. Other links are dropped.
- **Readable sync logs**: Sync logs now include a plain-language summary of each run. The machine-readable logs are still kept for troubleshooting.

---

## [v0.3.9] - 2026-12-23

Keeps online meeting links from Outlook class notices so they appear in Google Calendar events.

### Fixed
- **Outlook meeting link capture**: Outlook Web sync now reads a bounded part of the HTML body of messages you have already read, plus the message currently selected in the reading pane (whether it is read or unread), and keeps online meeting links that were lost when only plain text was read. Capture stays read-only: it never opens unread messages, so an unread message is only read if you have already selected it yourself.
- **Approved meeting URL validation**: Only meeting links on approved hosts are kept. Other links are dropped.
- **Calendar description and location**: A validated meeting link is added to the Google Calendar event description and location.

---

## [v0.3.8] - 2026-12-21

Fixes a false-positive `ambiguous_correction` block when an exam announcement mentions a timetable-clash email deadline.

### Fixed
- **Timetable-clash email deadline filter**: Ignored administrative contact/clash lines (such as *"If you have any timetable clashes with the examination, kindly email me by or before 31 December 2026"*) when extracting explicit assessment dates, so they no longer create a duplicate `(time TBA)` event or block Google Calendar sync with `ambiguous_correction`.

---

## [v0.3.7] - 2026-12-21

More accurate class replacement and Outlook schedule parsing, protection against overwriting timed calendar events with TBA placeholders, quieter CLiC expiry alerts, and clearer PowerShell/CMD upgrade hints.

### Fixed
- **Calendar & Outlook parsing accuracy**: Improved class replacement and multiline schedule parsing, matched course codes from `@mmu.edu.my` sender names/addresses, stripped Moodle forum post headers so post timestamps are not mistaken for event times, and skipped duplicate truncated eBwise notification emails when the full discussion is cached.
- **TBA downgrade guard**: Prevented date-only `(time TBA)` / `(时间未公布)` placeholders from overwriting existing timed Google Calendar events on the same date, and surfaced `unparsed_high_signal` notices for manual review.
- **CLiC expiry toast cooldown**: Throttled CLiC sign-in expiry Windows Toast reminders to a 7-day cooldown.
- **PowerShell-ready `doctor` hints**: Prefixed `mmu.cmd` hints in `doctor` output with `.\` so they copy-paste cleanly in PowerShell.

### Improved
- **Upgrade instructions**: Updated website and Installation wiki guides to cover both PowerShell and CMD, including opening the extracted folder before running `.\mmu.cmd update`.

---

## [v0.3.6] - 2026-12-20

Fixes a `fast-check` crash on Moodle forum intros and adds one-command update instructions to the website and wiki.

### Fixed
- **`fast-check` intro hashing crash**: Fixed an undefined `node` variable (`NameError` / `F821`) when hashing `#intro` / `.activity-description` content on Moodle forum pages.

### Improved
- **Upgrade documentation**: Added `.\mmu.cmd update` instructions to the bilingual website and Installation wiki.

---

## [v0.3.5] - 2026-12-20

More reliable Moodle forum intro capture, accurate multiline exam time parsing, and cleaner sign-in notifications.

### Improved
- **Docs & website polish**: Refined visual geometry, motion, and spec-sheet copy on the student guide site.

### Fixed
- **Forum intro capture & monitoring**: Deep sync now extracts `#intro` / `.activity-description` text across all Moodle forums regardless of whether discussion posts exist, and `fast-check` monitors all forums with intro hash change detection.
- **Multiline exam date/time parsing**: Assessment announcements with `Date:` and `Time:` (plus `Mode:`, `Venue:`, `Location:`, `Room:`) split onto separate lines now merge cleanly without bleeding across separate assessments.
- **Actionable auth notifications**: Restored actionable sync and login notifications, replaced stale auth toasts every 15 minutes to match the scheduled task cadence, cleared them on recovery, and kept CLiC checks running during eBwise `login_required`.

---

## [v0.3.4] - 2026-12-18

Silent background scheduled sync, lower dedicated browser memory usage, and smarter sign-in notifications.

### Improved
- **Silent & faster scheduled sync**: Scheduled tasks run through a windowless `.vbs` launcher, send Windows Toast notifications in-process on Windows PowerShell 5.1, and invoke `fast-check` directly without extra shell startup.
- **Dedicated browser memory saver**: Launching the dedicated Chrome or Edge profile enables memory saver / sleeping tabs, and background sync trims the minimized browser's working set when finished.
- **Setup calendar guidance**: Setup clearly notes that calendar auto-sync is enabled by default and puts the pending calendar step first (#22).

### Fixed
- **Sign-in expiry notifications with cooldown**: Background sync detects eBwise (`login_required`, `cdp_unavailable`), Outlook (`outlook_login_required`, `outlook_tab_not_found`), and Teams (`teams_login_required`, `teams_tab_not_found`) failures with a 3-hour cooldown, and clears the cooldown once sync recovers.

---

## [v0.3.3] - 2026-12-17

Update with one command, set up Google Calendar with one command, and no JSON on screen.

### Added
- **One-command update**: `.\mmu.cmd update` downloads the newest release, checks its SHA256 checksum and switches to it. Your data and settings stay. The old version is kept as a fallback. `.\mmu.cmd update -Check` only checks.
- **Update notice**: The scheduled sync checks GitHub once a day and shows one Windows notification per new version. `.\mmu.cmd doctor` also shows whether you are up to date.

### Improved
- **One calendar command**: `.\mmu.cmd calendar-sync` now signs in to Google first when needed, then syncs. It asks before writing only when there are new or changed events. There is no separate preview step.
- **Plain text output**: Commands print readable text instead of JSON. Add `-Json` to get JSON.

### Fixed
- **Teams sync during setup**: Setup retries a failed Teams sync once, and a slow Teams page no longer times out after 30 seconds per team.

---

## [v0.3.2] - 2026-12-16

Choose English or Chinese for calendar events and notifications, plus a lighter download and website.

### Added
- **Language choice**: Setup asks whether calendar events and Windows notifications should be in English or Chinese, and `.\mmu.cmd configure` can switch it later. Until you choose, it follows your Windows display language. Anyone who already synced keeps Chinese, so existing events do not change.

### Improved
- **Lighter download and website**: The 25.5 MB story film is now served from the GitHub Release instead of the repository, so the Windows ZIP and the website no longer carry it. The site header and footer use a 71 KB logo instead of a 400 KB one.

### Fixed
- **Calendar sign-in warning**: If the Calendar connection status cannot be saved after sign-in, you now see a warning instead of a silent failure.

---

## [v0.3.1] - 2026-12-16

Easier account enrollment, clearer Google Calendar steps, and quicker CLiC refreshes.

### Added
- **Automatic eBwise User ID detection (`#14`)**: `account_enroll` reads your own User ID from the signed-in dedicated browser and asks you to confirm it, falling back to manual entry when it cannot be read.

### Improved
- **Calendar steps after a failed deep sync (`#12`)**: Setup now lists the commands to run, in order, when Calendar is connected but deep sync failed.
- **Calendar write wording (`#13`)**: README and setup explain that "strictly read-only" limits the AI assistant, and that you can still write Calendar events yourself.
- **Quicker CLiC refresh**: CLiC pages continue as soon as the network is idle instead of always waiting a fixed 11.5 seconds.

### Fixed
- **Release checks**: Every push and pull request now runs the full test suite and lint, and the release build runs all tests instead of six files. Four Teams tests that never ran because of duplicate names now run.

---

## [v0.3.0] - 2026-12-15

Faster sync, optional 15-minute checks, self-contained Windows portable runtime, and explicit Google Calendar consent gates.

### Added
- **Self-contained Windows Release ZIP**: Bundles portable Python 3.15.2, Node.js 26.13.1, `playwright-core`, and the Google Calendar desktop OAuth client so students no longer need to install Python, Node.js, or Git manually (`scripts/build_portable.py`).
- **Optional 15-minute fast check (`#7`)**: Lightweight HTTPS check (`.\mmu.cmd fast-check`) using the verified dedicated browser session with DPAPI-encrypted, account-bound state; triggers a full refresh only when new or changed announcements/deadlines appear between 09:00 and 21:00 runs.
- **Opt-in Google Calendar auto-write (`#8`)**: Separate consent gate in `setup.ps1` and `.\mmu.cmd configure` — requires reviewing the first preview and confirming a manual write before future automatic writes can be enabled; any `review_required` flag blocks automatic writes.
- **Parallel portal group sync**: Runs selected optional portals (CLiC, Outlook, Teams) concurrently with brief write-lock queueing (`scripts/portal-group.ps1`).

### Improved
- **Sync performance**: Batched eBwise course detail fetching (up to 3 concurrent requests) and 24-hour incremental reuse of unchanged announcement bodies. Live read-only eBwise check: 5-course refresh `9.62s`, cold deep sync `61.11s`, warm deep sync `30.08s` (34/34 posts reused), fast check `4.91s`.
- **Week-N date resolution (`#9`)**: Combines configured dates, announcement evidence, and CLiC term data; confirm timetable estimates anytime with `.\mmu.cmd set-week1 -Week1Monday YYYY-MM-DD`.
- **Student docs & website**: Updated `README.md` and GitHub Pages (`EN` / `中文`) to highlight the portable ZIP workflow, 15-minute checks, and Calendar consent rules.

### Fixed
- **Browser visibility in packaged terminals (`#6`)**: `scripts/launch-browser.ps1` now verifies the dedicated CDP process/targets without activating unrelated personal Chrome/Edge windows and gives clear guidance when packaged terminals suppress windows.
- **Windows & CI reliability (`#9`)**: Fixed `npm.cmd` compatibility, offline `pytest` isolation, and elevated Windows `TokenOwner` ACL checks in `mmu_agent/snapshot_store.py`.

---

## [v0.2.2] - 2026-12-15

Outlook academic email calendar sync and Windows Task Scheduler reliability fix.

### Added
- **Outlook academic emails to Calendar**: Extracts academic deadline/assessment notices from synced Outlook Web emails with 3-tier course link-up into `.ics` and Google Calendar preview/sync.

### Fixed
- **Task Scheduler registration (`0x80070057`)**: Fixed `Register-ScheduledTask` principal handling on Windows PCs where computer name matches username or under Microsoft/AzureAD accounts (`scripts/install-schedule.ps1`).

---

## [v0.2.1] - 2026-12-15

Onboarding polish and PowerShell 5.1 reliability fixes.

### Improved
- **Release ZIP first**: Updated one-prompt AI setup and GitHub Pages to prefer the pre-packaged Windows Release ZIP with bundled Google Calendar desktop OAuth client.
- **Setup wizard, doctor & weekly digest UX**: Clearer progress reporting, module configuration (`.\mmu.cmd configure`), and readable weekly summaries.

### Fixed
- **PowerShell 5.1 exit code bug**: Cached `Process.Handle` in `Invoke-LiveSyncStep` so Windows PowerShell 5.1 reliably reads subprocess exit codes during setup.
- **Missing GCal OAuth guard**: Gracefully guides source-checkout users when `gcal-client-secrets.json` is not present.

---

## [v0.2.0] - 2026-12-13

Student UX v2, read-only Microsoft Teams Web sync, and 2:46 story film.

### Added
- **Read-only Microsoft Teams Web sync**: Added the 16th read-only MCP tool (`get_teams_updates`) and `.\mmu.cmd teams-sync` with All Teams grid polling, incremental multi-course DPAPI cache merging, clickable `open-teams` recovery toasts, and hard blocking of 1:1 private chats.
- **Native Google Calendar OAuth**: PKCE + Windows DPAPI token storage with REST API & legacy CLI fallback.
- **Timetable Planner (Alpha)**: Offline weekly grid scoring next-term section combinations by day-off and morning rules (strictly read-only, zero auto-enrollment).
- **Resumable `bootstrap.cmd` & Student Wiki**: Guided Windows setup wizard, actionable `mmu-agent://` recovery toasts, `docs/wiki/`, and 1080p story film.

---

## [v0.1.0] - 2026-12-07

Initial public release of MMU Academic Agent.

### Added
- **Local read-only eBwise & CLiC sync**: Dedicated Chrome/Edge CDP scraping with Windows DPAPI-encrypted, account-bound local snapshots (`%LOCALAPPDATA%\MMU-Academic-Agent`).
- **Deadline diff & calendar export**: Detects moved due dates in eBwise assignments and announcements, exports `.ics`, and previews Google Calendar writes before touching any event.
- **Local MCP server (`mmu-ebwise`)**: Read-only stdio MCP tools for local AI assistants (Antigravity, OpenAI Codex, Claude Code).
