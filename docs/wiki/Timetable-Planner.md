# Timetable Planner · Alpha

Tested with synthetic data only. Live CLiC compatibility has not yet been verified. Always confirm course availability, linked sections and enrollment requirements directly in CLiC. The planner cannot reserve seats or enroll you.

## Try a fictional week without a login

After installing the dependencies, run the example from the repository root. It uses [fictional classes](../assets/sample-sections.csv) and [sample preferences](../assets/sample-preferences.json). Try locking a tutorial and comparing options.

```powershell
.\mmu.cmd plan-timetable -InputPath docs/assets/sample-sections.csv -PreferencesPath docs/assets/sample-preferences.json -HtmlOut "$env:TEMP\demo-week.html"
```

## Start with My Planner

Finish [setup](Installation.md), sign in and approve MFA in the dedicated Chrome or Edge window. Keep one CLiC tab open. Check your identity and select the intended term in **My Planner**. Leave the tab alone while the command runs.

```powershell
.\mmu.cmd plan-timetable -FromPlanner -DayOff FRI -HtmlOut "$env:TEMP\my-week.html"
```

On supported layouts the reader follows your planned courses, expands details and pages through class results. It processes up to 16 courses in sequence. The selected term and a visible account marker must be identifiable. Unknown controls, changes in identity or term, a timeout or a missing page stop capture. Retry from the first page or use a local file. A failed batch does not mix unfinished results into the last successful collection.

## Search by code

Open **Class Search**. Replace the example codes and term with your own. Use the exact term label. A matching term can be selected in a recognized search dropdown. The reader stops on other mismatches.

```powershell
.\mmu.cmd plan-timetable -SearchCourses "MESF6223,ABC1234" -Term "Dec 2026"
.\mmu.cmd plan-timetable -Term "Dec 2026" -Top 3
```

Code searches merge by course within a local account and term. A successful My Planner run replaces that term's list with your current courses. A repeat search replaces the matching course, including a newly empty result. Check each entry in `coverage` for its own capture time, source and status. Earlier search results can be stale. Use `courses` in preferences to limit the comparison. The local cache uses Windows DPAPI.

## Read a visible results table without navigation

1. Complete [setup](Installation.md). Open exactly one signed-in CLIC tab in the dedicated window.
2. Go to **Class Search Results** yourself. Show every course and component you want. Capture reads the current visible tables only. Each capture replaces the previous set. Verify coverage before comparing.
3. Run one of these workflows in the repository folder.

```powershell
.\mmu.cmd capture-offered-classes
.\mmu.cmd plan-timetable -DayOff FRI -NoEarlyBefore 09:00 -Top 5 -HtmlOut "$env:TEMP\options.html"
```

Or refresh and solve in a single command with `.\mmu.cmd plan-timetable -FromClic -NoLateAfter 18:00`. The cache is bound to your local account. Check `captured_at` (Unix seconds) before relying on seat data. The reader expects a results heading and table columns for course, component, section and meeting times. It has been tested on synthetic tables. If your page differs, use offline input.

## From a file

Save this example as `sections.csv` outside the repository. Each line is one meeting. Repeat the course, component and section to add a second compulsory meeting.

```csv
course,component,section,day,start,end,room,lecturer,seats_open
MESF6223,Lecture,TC1L,MON,09:00,11:00,AR1,Teacher A,8
MESF6223,Tutorial,TT1L,MON,11:00,12:00,AR1,Teacher B,2
MESF6223,Tutorial,TT2L,FRI,10:00,11:00,AR2,Teacher B,0
```

```powershell
.\mmu.cmd plan-timetable -InputPath "$env:TEMP\sections.csv" -DayOff FRI -HtmlOut "$env:TEMP\week.html"
```

Use a new HTML filename each time. Open the file locally to compare weekly grids. It contains plaintext academic information. JSON can be an array of the same fields, or an object with `sections`. A section can contain `slots` with `day`, `start_min` and `end_min` (minutes after midnight), `room`, `lecturer` and `seats_open`. To restrict a lecture to specific tutorials add `"linked":{"tutorial":["TT1L","TT2L"]}` to that lecture. A pasted UTF-8 text file can contain tab-separated columns with headers, or one line per meeting such as `MESF6223 Lecture TC1L MON 09:00-11:00 AR1 Teacher A Open`.

## Preferences and results

Save a JSON preferences file, then pass `-PreferencesPath` with its path. CLI options override matching preferences.

```json
{
  "courses": ["MESF6223"],
  "required_components": {"MESF6223": ["lecture", "tutorial"]},
  "preferred_lecturers": ["Teacher A"],
  "avoid_lecturers": [],
  "preferred_buildings": [],
  "travel_buffer": 10,
  "required": ["MESF6223:TC1L"],
  "excluded": ["MESF6223:TT2L"],
  "day_off": ["FRI"],
  "no_early_before": "09:00",
  "no_late_after": "18:00",
  "weights": {"days": 180, "gap": 1, "morning": 20, "afternoon": 0, "early": 50, "late": 50, "transfer": 35},
  "top": 5
}
```

Each supplied component is required once. Include `required_components` from official course details where available. Known missing components produce `incomplete_data` and no timetable. If requirements are unknown, results are marked `unverified`. The status `declared_components_present` only checks supplied requirements. It does not prove enrollment eligibility. A class with a pending time or no offering is flagged separately. Full sections are excluded unless you pass `-IncludeFull`. Unknown seats need verification. `-Top` accepts 1–20.

Instructor and building names match exactly, ignoring case. Each meeting adds a default 45 points for missing a preferred lecturer, 90 for an avoided lecturer and 25 for missing a preferred building when those lists are used. Set weights with `lecturer`, `avoid` and `building`. A `travel_buffer` of 0–180 minutes applies only when both meetings have explicit, different `building` fields. No walking time is inferred from room numbers. Meetings may otherwise start as another ends.

Open the HTML file to switch between ranked options. Locking sections filters the exported shortlist. Clear locks to recover all options. For combinations outside this shortlist, use `required` and rerun the command. Expand **Why this score?** for the penalty breakdown.

Lower penalties rank first. Weights charge per occupied day, idle minute, start before 09:00, finish after 18:00 and immediate room change. A positive morning preference penalizes afternoon starts and vice versa. For `no_solution` check the conflicts, loosen one constraint at a time and recheck linked groups. For `planner_search_limit` narrow your courses or pin sections. An AI client can use [plan_timetable](AI-Agents-MCP.md) with the same preferences.

## Next enrollment window roadmap (Alpha to Beta)

Live CLiC calibration is scheduled for the next MMU enrollment window using sanitized read-only DOM captures (never touching shopping cart or enrollment actions). The primary target is adding read-only support for **Enroll by My Requirements** alongside calibrated **My Planner** and **Class Search** selectors before promoting Timetable Planner from Alpha to Beta.
