# Troubleshooting

Run commands in a normal PowerShell window in the extracted folder.

| Symptom | Likely cause | Recovery |
| --- | --- | --- |
| `cdp_unavailable` | Dedicated browser closed | `.\mmu.cmd start-browser`, then sign in |
| `login_required` | eBwise session expired | Complete MFA and run `.\mmu.cmd refresh` |
| `ambiguous_page` | More than one matching tab | Close extra tabs and run `.\mmu.cmd doctor` |
| `clic_session_expired` | PeopleSoft timed out | Sign in again and run `.\mmu.cmd clic-sync`. For offerings reopen Class Search and run `.\mmu.cmd capture-offered-classes` |
| `app_data_redirected` or WinError 17 | Packaged app file redirection | Open normal PowerShell and run `.\mmu.cmd doctor` |
| `account_mismatch` | Wrong browser account | Sign in to the originally bound account and run `.\mmu.cmd verify-account` |
| `gcalendar_auth_required` | Missing or revoked authorization | `.\mmu.cmd calendar-sync` (reconnects first) |
| `gcalendar_auth_denied` / `gcalendar_auth_timeout` | OAuth consent cancelled or timed out | Retry `.\mmu.cmd calendar-sync` (use the printed URL if browser launch fails) |
| `module_disabled` | Sync command run for a disabled module | Run `.\mmu.cmd configure` to re-enable the module |
| `gcalendar_unavailable` | No configured provider | `.\mmu.cmd export-ics` or [configure OAuth](Google-Calendar-and-ICS.md) |
| `timetable_update_requires_review` | Existing series differs from local state | `.\mmu.cmd calendar-sync -Timetable -Preview`. Compare with Google. Only when the existing series is correct, run `.\mmu.cmd calendar-sync -AcceptTimetable` to record it locally |
| `partial_failure` | Earlier writes may have succeeded | Inspect Google and run `.\mmu.cmd calendar-sync` (it lists changes and asks first) |
| `class_search_required` | Missing or unsupported results table | `.\mmu.cmd plan-timetable -InputPath "$env:TEMP\sections.csv"` using the [sample format](Timetable-Planner.md) |

Share only error codes and redacted examples when reporting an issue. Keep exported calendars and browser profiles private.
