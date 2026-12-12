# Compare sections before enrollment

The planner only reads visible results or a file. It cannot select, reserve or enroll in a class. Check availability and official linked-section requirements in CLIC before making your own choices.

## From CLIC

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
  "required": ["MESF6223:TC1L"],
  "excluded": ["MESF6223:TT2L"],
  "day_off": ["FRI"],
  "no_early_before": "09:00",
  "no_late_after": "18:00",
  "weights": {"days": 180, "gap": 1, "morning": 20, "afternoon": 0, "early": 50, "late": 50, "transfer": 35},
  "top": 5
}
```

Each supplied component is required once. The planner cannot infer missing components. Touching end and start times are legal. Full sections are excluded unless you pass `-IncludeFull`. Unknown seats need verification. `-Top` accepts 1–20.

Lower penalties rank first. Weights charge per occupied day, idle minute, start before 09:00, finish after 18:00 and immediate room change. A positive morning preference penalizes afternoon starts and vice versa. For `no_solution` check the conflicts, loosen one constraint at a time and recheck linked groups. For `planner_search_limit` narrow your courses or pin sections. An AI client can use [plan_timetable](AI-Agents-MCP.md) with the same preferences.
