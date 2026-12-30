import json
import time
from datetime import datetime, timedelta, timezone


from mmu_agent import announcement_parser, calendar_sync, deep_sync, server, snapshot_backend
from mmu_agent.snapshot_codec import empty_snapshot

MYT = timezone(timedelta(hours=8))


def test_parse_moodle_date_and_html_to_markdown():
    epoch = deep_sync.parse_moodle_date("Due: Sunday, 20 December 2026, 11:59 PM")
    assert epoch is not None
    dt = datetime.fromtimestamp(epoch, tz=MYT)
    assert (dt.year, dt.month, dt.day, dt.hour, dt.minute) == (2026, 12, 20, 23, 59)

    md = deep_sync.html_to_markdown('<div><p>Submit <a href="https://ebwise.mmu.edu.my/f.pdf">Brief</a></p><ul><li>Part 1</li><li>Part 2</li></ul></div>')
    assert "[Brief](https://ebwise.mmu.edu.my/f.pdf)" in md
    assert "- Part 1" in md and "- Part 2" in md


def test_calendar_plan_project_vs_assignment_and_submitted():
    now = int(datetime(2026, 12, 5, 10, 0, tzinfo=MYT).timestamp())
    assign_due = int(datetime(2026, 12, 20, 23, 59, tzinfo=MYT).timestamp())
    proj_due = int(datetime(2027, 2, 7, 23, 59, tzinfo=MYT).timestamp())
    done_due = int(datetime(2026, 12, 18, 23, 59, tzinfo=MYT).timestamp())

    items = [
        {
            "source_id": "moodle:assign:cm:10",
            "course_id": 16520,
            "course_name": "CDS6224-STATISTICAL DATA ANALYSIS",
            "title": "Assignment 1",
            "module": "assign",
            "due_epoch": assign_due,
            "source_url": "https://ebwise.mmu.edu.my/mod/assign/view.php?id=10",
            "submission_status": "No submissions have been made yet",
            "description": "Solve Q1-Q3",
            "attachments": [{"label": "Q1.pdf", "source_url": "https://ebwise.mmu.edu.my/p.pdf"}],
        },
        {
            "source_id": "moodle:assign:cm:20",
            "course_id": 16564,
            "course_name": "CDS6214-DATA SCIENCE FUNDAMENTALS",
            "title": "Project (40%)",
            "module": "assign",
            "due_epoch": proj_due,
            "source_url": "https://ebwise.mmu.edu.my/mod/assign/view.php?id=20",
            "submission_status": "No submissions have been made yet",
            "description": "",
            "attachments": [],
        },
        {
            "source_id": "moodle:assign:cm:30",
            "course_id": 16572,
            "course_name": "COB6223-ORGANISATIONAL BEHAVIOUR",
            "title": "Done Essay",
            "module": "assign",
            "due_epoch": done_due,
            "source_url": "https://ebwise.mmu.edu.my/mod/assign/view.php?id=30",
            "submission_status": "Submitted for grading",
            "description": "",
            "attachments": [],
        },
    ]

    plan = calendar_sync.build_calendar_plan(items, now=now)
    by_key = {ev["sync_key"]: ev for ev in plan}

    # Assignment 1: due + 7d, 3d, 1d = 4 events
    assert "due:moodle:assign:cm:10" in by_key
    assert "remind-7d:moodle:assign:cm:10" in by_key
    assert "remind-3d:moodle:assign:cm:10" in by_key
    assert "remind-1d:moodle:assign:cm:10" in by_key
    assert "remind-14d:moodle:assign:cm:10" not in by_key
    assert by_key["due:moodle:assign:cm:10"]["summary"] == "[MMU DUE] Statistical Data Analysis - Assignment 1"
    assert by_key["remind-7d:moodle:assign:cm:10"]["summary"] == "[MMU 提前7天] Statistical Data Analysis - Assignment 1 (截止 12/20 23:59)"
    assert by_key["due:moodle:assign:cm:10"]["color"] == "11"

    # Project (40%): due + 14d, 7d, 3d, 1d = 5 events
    assert "remind-14d:moodle:assign:cm:20" in by_key
    assert "remind-7d:moodle:assign:cm:20" in by_key
    assert "remind-1d:moodle:assign:cm:20" in by_key

    # Submitted assignment: due event marked [MMU 已交] in green (10), zero nagging reminders
    assert by_key["due:moodle:assign:cm:30"]["summary"] == "[MMU 已交] Organisational Behaviour - Done Essay"
    assert by_key["due:moodle:assign:cm:30"]["color"] == "10"
    assert "remind-7d:moodle:assign:cm:30" not in by_key


def test_calendar_sync_idempotency_create_skip_update(monkeypatch, tmp_path):
    monkeypatch.setenv("MMU_BACKEND", "snapshot")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    now = int(datetime(2026, 12, 5, 10, 0, tzinfo=MYT).timestamp())
    due1 = int(datetime(2026, 12, 10, 23, 59, tzinfo=MYT).timestamp())
    due2 = int(datetime(2026, 12, 13, 23, 59, tzinfo=MYT).timestamp())

    state_file = tmp_path / "calendar-sync-state.json"
    monkeypatch.setattr(calendar_sync, "_state_path", lambda: state_file)
    monkeypatch.setattr(calendar_sync, "load_pin", lambda: "42")

    current_due = [due1]
    monkeypatch.setattr(calendar_sync, "collect_deadlines", lambda pin, now=None: (
        [{
            "source_id": "moodle:assign:cm:10",
            "course_id": 16520,
            "course_name": "CDS6224-SDA",
            "title": "Assignment 1",
            "module": "assign",
            "due_epoch": current_due[0],
            "source_url": "https://ebwise.mmu.edu.my/mod/assign/view.php?id=10",
            "submission_status": None,
            "description": "",
            "attachments": [],
        }],
        {"activities": [], "discussions": [], "forums": []},
        {"synced_at": now},
    ))

    remote_store = {}
    calls = []

    def fake_gcal(args):
        calls.append(args[:2])
        if args[:2] == ["readonly", "search"]:
            return json.dumps(list(remote_store.values()))
        if args[:2] == ["mutate", "create"]:
            ev_id = f"gcal_{len(remote_store) + 1}"
            desc = args[args.index("--description") + 1]
            summary = args[args.index("--summary") + 1]
            remote_store[ev_id] = {"id": ev_id, "summary": summary, "description": desc, "htmlLink": f"https://cal/{ev_id}"}
            return json.dumps(remote_store[ev_id])
        if args[:2] == ["mutate", "update"]:
            ev_id = args[2]
            remote_store[ev_id]["summary"] = args[args.index("--summary") + 1]
            remote_store[ev_id]["description"] = args[args.index("--description") + 1]
            return ""
        raise AssertionError(f"unexpected args: {args}")

    monkeypatch.setattr(calendar_sync, "_run_gcal", fake_gcal)

    # First run: creates due + 3d + 1d (7d is in the past) = 3 events
    r1 = calendar_sync.sync_to_google_calendar(now=now)
    assert r1["created_count"] == 3 and r1["updated_count"] == 0 and r1["skipped_count"] == 0

    # Second run unchanged: 0 creates, 0 updates, 3 skipped
    r2 = calendar_sync.sync_to_google_calendar(now=now)
    assert r2["created_count"] == 0 and r2["updated_count"] == 0 and r2["skipped_count"] == 3

    # Third run: due date postponed by 2 days -> updates existing 3 events + creates newly-future 7d reminder
    current_due[0] = due2
    r3 = calendar_sync.sync_to_google_calendar(now=now)
    assert r3["updated_count"] == 3 and r3["created_count"] == 1


def test_mcp_get_announcements_serves_cached_discussions(monkeypatch):
    monkeypatch.setenv("MMU_BACKEND", "snapshot")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "yes")
    monkeypatch.setenv("MMU_ALLOW_LOCAL_SNAPSHOT_MCP", "yes")
    now = int(time.time())
    data = empty_snapshot("42", attempted_at=now)
    data.update(
        version=3, synced_at=now - 60, last_error=None,
        courses=[{"id": 16520, "name": "CDS6224-SDA"}],
        changes={"baseline_at": now - 1860, "observed_at": now - 60, "items": []},
        coverage={"courses": "moodle_timeline_all_exhausted", "events": "moodle_action_events_window_only", "assignments": "visible_course_module_metadata_only", "materials": "visible_course_module_metadata_only", "announcements": "unsupported", "documents": "not_downloaded"},
        window={"from": now - 60, "to": now + 86400},
    )
    deep = {
        "version": 1, "account_id": "42", "synced_at": now - 30, "active_course_ids": [16520],
        "forums": [{"course_id": 16520, "module_id": 168843, "name": "Announcements", "is_news_forum": True}],
        "discussions": [{"discussion_id": 99, "course_id": 16520, "title": "Midterm Date", "body_markdown": "Midterm on Friday", "source_id": "moodle:forum:discussion:99"}],
        "activities": [],
    }
    monkeypatch.setattr(snapshot_backend, "load_pin", lambda: "42")
    monkeypatch.setattr(snapshot_backend, "_read_snapshot", lambda pin: data)
    monkeypatch.setattr(snapshot_backend, "load_deep_cache", lambda pin: deep)

    res = server.get_announcements(16520)
    assert res["coverage"] == "active_course_forums_cached"
    assert len(res["records"]) == 1
    assert res["records"][0]["title"] == "Midterm Date"


def test_announcement_parser_extracts_weeks_exams_quizzes_and_skips_noise():
    discussions = [
        {
            "discussion_id": 91648,
            "course_id": 16564,
            "course_name": "CDS6214-DATA SCIENCE FUNDAMENTALS",
            "forum_name": "Announcements",
            "title": "Welcome Note",
            "created_at": int(datetime(2026, 10, 19, 15, 15, tzinfo=MYT).timestamp()),
            "body_markdown": (
                "Welcome Note\n\n"
                "by [Dr. Ku](https://ebwise.mmu.edu.my/user/view.php?id=1) - Monday, 19 October 2026, 3:15 PM\n\n"
                "Please note that the dates and time for assessments below:\n"
                "- [Lab](https://ebwise.mmu.edu.my/mod/folder/view.php?id=1) exercise (20%) on 16th Jan 2027 (Saturday), 10:00am-2:00pm (Week 10).\n"
                "- Test (40%) on 29th Jan 2027 (Friday), 3:00pm ([lecture](https://ebwise.mmu.edu.my/x) hour on Week 12).\n"
                "There will be no replacement for the Lab exercise and Test.\n\n"
                "[Permalink](https://ebwise.mmu.edu.my/mod/forum/discuss.php?d=91648#p1)"
            ),
            "source_url": "https://ebwise.mmu.edu.my/mod/forum/discuss.php?d=91648",
        },
        {
            "discussion_id": 96236,
            "course_id": 16522,
            "course_name": "CDS6314-DATA MINING",
            "forum_name": "General Announcements for ALL section",
            "title": "Blended learning Weeks",
            "created_at": int(datetime(2026, 12, 2, 10, 48, tzinfo=MYT).timestamp()),
            "body_markdown": (
                "Blended learning Weeks\n\n"
                "by [Ms. Maw](https://ebwise.mmu.edu.my/user/view.php?id=2) - Wednesday, 2 December 2026, 10:48 AM\n\n"
                "Please be informed that the blended learning weeks for this course are week 5, week 7 and week 11 across all sections."
            ),
            "source_url": "https://ebwise.mmu.edu.my/mod/forum/discuss.php?d=96236",
        },
        {
            "discussion_id": 95485,
            "course_id": 16572,
            "course_name": "COB6223-ORGANISATIONAL BEHAVIOUR",
            "forum_name": "Announcements",
            "title": "Quiz 2",
            "created_at": int(datetime(2026, 12, 4, 11, 0, tzinfo=MYT).timestamp()),
            "body_markdown": (
                "Quiz 2\n\n"
                "by [Mr. Firdaus](https://ebwise.mmu.edu.my/user/view.php?id=3) - Friday, 4 December 2026, 11:00 AM\n\n"
                "-\nWeek: Week 8\n-\nChapters Covered: Chapters 3 and 4"
            ),
            "source_url": "https://ebwise.mmu.edu.my/mod/forum/discuss.php?d=95485",
        },
        {
            "discussion_id": 94732,
            "course_id": 16522,
            "course_name": "CDS6314-DATA MINING",
            "forum_name": "TC2L Lecture Section",
            "title": "Replacement Classes",
            "created_at": int(datetime(2026, 12, 4, 11, 30, tzinfo=MYT).timestamp()),
            "body_markdown": (
                "Replacement Classes\n\n"
                "Date: 15/12/2026 (Tuesday)\n"
                "Time: 6pm - 8pm\n"
                "Mode: Online"
            ),
            "source_url": "https://ebwise.mmu.edu.my/mod/forum/discuss.php?d=94732",
        },
        {
            "discussion_id": 91650,
            "course_id": 16564,
            "course_name": "CDS6214-DATA SCIENCE FUNDAMENTALS",
            "forum_name": "Announcements",
            "title": "Attendance and Barring Policy",
            "created_at": int(datetime(2026, 10, 19, 15, 20, tzinfo=MYT).timestamp()),
            "body_markdown": "You must submit the MC within 7 days. Minimum 80% attendance required for final assessment.",
            "source_url": "https://ebwise.mmu.edu.my/mod/forum/discuss.php?d=91650",
        },
    ]

    parsed = announcement_parser.extract_announcement_notices(discussions, config={})
    assert parsed["week1_monday"] == "2026-11-09"
    notices = parsed["notices"]

    # Policy post must produce zero notices
    assert all(n["discussion_id"] != 91650 for n in notices)

    by_slug = {n["slug"]: n for n in notices}
    assert by_slug["blended-w5"]["event_date"] == "2026-12-07"
    assert by_slug["blended-w7"]["event_date"] == "2026-12-21"
    assert by_slug["blended-w11"]["event_date"] == "2027-01-18"
    assert by_slug["quiz-2-w8"]["event_date"] == "2026-12-28"
    assert by_slug["replacement-classes"]["event_date"] == "2026-12-15"
    assert datetime.fromtimestamp(by_slug["replacement-classes"]["start_epoch"], tz=MYT).hour == 18
    assert by_slug["lab-exercise-20"]["event_date"] == "2027-01-16"
    assert datetime.fromtimestamp(by_slug["lab-exercise-20"]["start_epoch"], tz=MYT).hour == 10
    assert datetime.fromtimestamp(by_slug["lab-exercise-20"]["end_epoch"], tz=MYT).hour == 14
    assert by_slug["test-40"]["event_date"] == "2027-01-29"
    assert by_slug["test-40"]["reminder_days"] == [14, 7, 3, 1]

    # Build calendar plan as of Sat 2026-12-05 15:00 MYT
    now = int(datetime(2026, 12, 5, 15, 0, tzinfo=MYT).timestamp())
    plan = calendar_sync.build_calendar_plan([], notices=notices, now=now)
    keys = {ev["sync_key"]: ev for ev in plan}
    assert "notice:96236:blended-w5:20261207" in keys
    assert "notice-remind-1d:96236:blended-w5:20261207" in keys
    assert keys["notice-remind-1d:96236:blended-w5:20261207"]["start"].startswith("2026-12-06T09:00:00+08:00")
    # Unnumbered assessments retain their own announcement identity.
    assert "notice:91648:test-40:20270129" in keys
    assert "notice-remind-14d:91648:test-40:20270129" in keys
    assert "notice:16572:quiz-2" in keys
    assert "notice-remind-7d:16572:quiz-2" in keys


def test_announcement_notice_dedups_existing_moodle_deadline():
    now = int(datetime(2026, 12, 5, 15, 0, tzinfo=MYT).timestamp())
    due_epoch = int(datetime(2026, 12, 20, 23, 59, tzinfo=MYT).timestamp())
    items = [{
        "source_id": "moodle:assign:cm:181848",
        "course_id": 16520,
        "course_name": "CDS6224-STATISTICAL DATA ANALYSIS",
        "title": "Quiz 1",
        "module": "quiz",
        "due_epoch": due_epoch,
        "source_url": "https://ebwise.mmu.edu.my/mod/quiz/view.php?id=181848",
        "submission_status": None,
        "description": "",
        "attachments": [],
    }]
    notices = [{
        "discussion_id": 99999,
        "course_id": 16520,
        "course_name": "CDS6224-STATISTICAL DATA ANALYSIS",
        "forum_name": "Announcements",
        "category": "assessment",
        "slug": "quiz-1",
        "title": "Quiz 1",
        "event_date": "2026-12-20",
        "start_epoch": int(datetime(2026, 12, 20, 10, 0, tzinfo=MYT).timestamp()),
        "end_epoch": int(datetime(2026, 12, 20, 11, 0, tzinfo=MYT).timestamp()),
        "reminder_days": [7, 3, 1],
        "excerpt": "Quiz 1 on 20 Dec 2026",
        "source_url": "https://ebwise.mmu.edu.my/mod/forum/discuss.php?d=99999",
        "source_title": "Quiz 1",
    }]
    plan = calendar_sync.build_calendar_plan(items, notices=notices, now=now)
    assert all(not ev["sync_key"].startswith("notice:") for ev in plan)


def test_section_filtering_and_multi_section_teams_extraction():
    discussions = [
        {
            "discussion_id": 96800,
            "course_id": 16520,
            "course_name": "CDS6224-STATISTICAL DATA ANALYSIS",
            "forum_name": "Announcements",
            "title": "Week 5 Teaching Calendar & Announcement",
            "created_at": int(datetime(2026, 12, 7, 9, 30, tzinfo=MYT).timestamp()),
            "body_markdown": (
                "All tutorial classes this week will be conducted ONLINE:\n"
                "Monday, 7 December — Lab 4\n"
                "- TT1L: 8:00–10:00 AM (you may join TT3L or TT2L for replacement)\n"
                "- TT3L: 12:00–2:00 PM ([TT3L Lab 4](https://teams.microsoft.com/meet/111?p=aaa))\n"
                "Tuesday, 8 December — Lab 4\n"
                "- TT2L: 2:00–4:00 PM ([TT2L Lab 4](https://teams.microsoft.com/meet/222?p=bbb))\n"
                "Wednesday, 9 December — Replacement Lecture 5\n"
                "- TC1L: 8:00 PM ([TC1L Replacement](https://teams.microsoft.com/meet/333?p=ccc))\n"
            ),
            "source_url": "https://ebwise.mmu.edu.my/mod/forum/discuss.php?d=96800",
        },
        {
            "discussion_id": 96801,
            "course_id": 16133,
            "course_name": "LMPU342K-CHESS",
            "forum_name": "Announcements",
            "title": "CY2 THU Replacement Class",
            "created_at": int(datetime(2026, 12, 7, 10, 0, tzinfo=MYT).timestamp()),
            "body_markdown": "Date: 10 December 2026\nTime: 5:00pm - 7:00pm\nMode: Online",
            "source_url": "https://ebwise.mmu.edu.my/mod/forum/discuss.php?d=96801",
        },
    ]
    sections = {"CDS6224": {"TC1L", "TT2L"}, "LMPU342K": {"CY1"}}
    res = announcement_parser.extract_announcement_notices(discussions, sections=sections)
    notices = res["notices"]
    assert len(notices) == 2
    assert {n["event_date"] for n in notices} == {"2026-12-08", "2026-12-09"}
    urls = {n["event_date"]: n.get("meeting_url") for n in notices}
    assert urls["2026-12-08"] == "https://teams.microsoft.com/meet/222?p=bbb"
    assert urls["2026-12-09"] == "https://teams.microsoft.com/meet/333?p=ccc"


def test_build_timetable_plan_recurring_events():
    from datetime import date
    clic = {
        "class_schedule": {
            "term": "Trimester Oct/Nov 2026",
            "records": [
                {"day": "Tuesday", "start_time": "10:00AM", "course_code": "CDS6214", "course_component": "Tutorial", "room": "AR2006", "status": "Enrolled"},
                {"day": "Friday", "start_time": "3:00PM", "course_code": "CDS6214", "course_component": "Lecture", "room": "AR1006", "status": "Enrolled"},
                {"day": "Monday", "start_time": "8:00AM", "course_code": "DROP101", "course_component": "Lecture", "room": "X", "status": "Dropped"},
            ],
        },
        "attendance": {"term": "2630 - Trimester Oct/Nov 2026"},
    }
    plan = calendar_sync.build_timetable_plan(
        clic,
        courses_map={"CDS6214": "Data Science Fundamentals"},
        start_date=date(2026, 12, 8),
        term_end_date=date(2027, 2, 14),
        duration_minutes=120,
    )
    assert len(plan) == 2
    by_key = {e["sync_key"]: e for e in plan}
    assert "class:2630:TUE:CDS6214:Tutorial:10:00" in by_key
    assert "class:2630:FRI:CDS6214:Lecture:15:00" in by_key
    assert by_key["class:2630:TUE:CDS6214:Tutorial:10:00"]["color"] == "1"
    assert by_key["class:2630:FRI:CDS6214:Lecture:15:00"]["color"] == "9"
    assert by_key["class:2630:FRI:CDS6214:Lecture:15:00"]["rrule"] == "RRULE:FREQ=WEEKLY;UNTIL=20270214T155959Z"
    next_week = calendar_sync.build_timetable_plan(clic, courses_map={"CDS6214": "Data Science Fundamentals"},
        start_date=date(2026, 12, 15), term_end_date=date(2027, 2, 14), duration_minutes=120)
    assert {e["sync_key"]: e["fingerprint"] for e in plan} == {e["sync_key"]: e["fingerprint"] for e in next_week}


def test_detect_time_change_reports_deadline_shift_and_ignores_reminders_and_status_only():
    ev_due = {
        "sync_key": "due:moodle:assign:cm:187189",
        "kind": "due",
        "summary": "[MMU DUE] Data Mining - Assignment (Submission)",
        "start": "2027-01-02T23:29:00+08:00",
        "end": "2027-01-02T23:59:00+08:00",
        "description": "Course: CDS6314-DATA MINING",
    }
    local_old = {
        "start": "2026-12-31T23:29:00+08:00",
        "end": "2026-12-31T23:59:00+08:00",
    }
    change = calendar_sync._detect_time_change(ev_due, local_old, None)
    assert change is not None
    assert change["summary"] == "Data Mining - Assignment (Submission)"
    assert change["old_label"] == "12/31 23:59"
    assert change["new_label"] == "01/02 23:59"
    assert change["direction"] == "later"
    assert change["delta_days"] == 2.0

    # Pulled-forward deadline is marked earlier
    ev_earlier = {**ev_due, "start": "2026-12-29T23:29:00+08:00", "end": "2026-12-29T23:59:00+08:00"}
    earlier = calendar_sync._detect_time_change(ev_earlier, local_old, None)
    assert earlier is not None and earlier["direction"] == "earlier"

    # Reminder duplicates are ignored
    ev_remind = {**ev_due, "sync_key": "remind-1d:moodle:assign:cm:187189", "kind": "reminder"}
    assert calendar_sync._detect_time_change(ev_remind, local_old, None) is None

    # Status-only update (same start/end, e.g. [MMU DUE] -> [MMU 已交]) produces no time_change
    ev_same_time = {**ev_due, "summary": "[MMU 已交] Data Mining - Assignment (Submission)",
                    "start": local_old["start"], "end": local_old["end"]}
    assert calendar_sync._detect_time_change(ev_same_time, local_old, None) is None

    # Description note appends cleanly without mutating original event dict
    noted = calendar_sync._with_time_change_note(
        ev_due, change, now_ts=int(datetime(2026, 12, 30, 15, 0, tzinfo=MYT).timestamp())
    )
    assert "12/31 23:59" in noted["description"] and "01/02 23:59" in noted["description"]
    assert "12/31 23:59" not in ev_due["description"]
