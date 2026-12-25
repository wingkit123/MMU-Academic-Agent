"""Domain invariant and deterministic property/fuzz tests for calendar planning and announcement parsing.

Covers regression invariants mined from recent bug history:
- Sync-key determinism & idempotency across repeated build_calendar_plan / build_timetable_plan runs.
- TBA downgrade guard (_is_tba_downgrade / classify_plan).
- Assessment week association & curriculum coverage week ignore.
- Relative date ("tomorrow") deduplication against absolute-date announcements.
- Timetable-clash & admin email deadline filtering.
- Multiline Date/Time/Mode/Venue merging.
- Deterministic fuzz / edge-case crash-freedom on malformed, Unicode/emoji, empty, and huge bodies.
"""
import copy
import random
from datetime import datetime, timedelta, timezone

import pytest

from mmu_agent import announcement_parser, calendar_sync

MYT = timezone(timedelta(hours=8))
CONFIG = {"week1_monday": "2026-11-09"}
COURSE = "CDS6314-DATA MINING"


def _epoch(y, m, d, hh=0, mm=0):
    return int(datetime(y, m, d, hh, mm, tzinfo=MYT).timestamp())


NOW = _epoch(2026, 12, 21, 12, 0)


def _disc(disc_id, title, body, *, created_at=None, modified_at=None, course_id=16522, course_name=COURSE):
    entry = {
        "discussion_id": disc_id,
        "course_id": course_id,
        "course_name": course_name,
        "forum_name": "Announcements",
        "title": title,
        "body_markdown": body,
        "source_url": f"https://ebwise.mmu.edu.my/mod/forum/discuss.php?d={disc_id}",
    }
    if created_at is not None:
        entry["created_at"] = created_at
    if modified_at is not None:
        entry["modified_at"] = modified_at
    return entry


def _item(source_id="moodle:assign:cm:101", title="Lab 1", due_epoch=None, course_id=16522, submission_status=None):
    return {
        "source_id": source_id,
        "course_id": course_id,
        "course_name": COURSE,
        "title": title,
        "module": "assign",
        "due_epoch": _epoch(2026, 12, 30, 23, 59) if due_epoch is None else due_epoch,
        "source_url": f"https://ebwise.mmu.edu.my/mod/assign/view.php?id={source_id.rsplit(':', 1)[-1]}",
        "submission_status": submission_status,
        "description": "Submit PDF report.",
        "attachments": [],
    }


# ---------------------------------------------------------------------------
# 1. Sync-key determinism & idempotency
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("profile", ["active", "balanced", "quiet"])
@pytest.mark.parametrize("lang", ["en", "zh"])
def test_build_calendar_plan_is_deterministic_and_idempotent(profile, lang):
    discussions = [
        _disc(90001, "Midterm Test", "Midterm Test will be held on 28 December 2026, 8:00pm - 10:00pm.",
              created_at=_epoch(2026, 12, 10, 9, 0)),
        _disc(90002, "Blended Learning Weeks", "Blended learning weeks are week 7 and week 11.",
              created_at=_epoch(2026, 12, 1, 9, 0)),
    ]
    items = [
        _item("moodle:assign:cm:101", "Lab 1", _epoch(2026, 12, 30, 23, 59)),
        _item("moodle:assign:cm:102", "Final Project Report", _epoch(2027, 1, 15, 23, 59)),
    ]
    notices = announcement_parser.extract_announcement_notices(discussions, config=CONFIG, sections={})["notices"]

    plan1 = calendar_sync.build_calendar_plan(copy.deepcopy(items), notices=copy.deepcopy(notices), now=NOW, lang=lang, reminder_profile=profile)
    plan2 = calendar_sync.build_calendar_plan(copy.deepcopy(items), notices=copy.deepcopy(notices), now=NOW, lang=lang, reminder_profile=profile)

    assert [(ev["sync_key"], ev["fingerprint"]) for ev in plan1] == [(ev["sync_key"], ev["fingerprint"]) for ev in plan2]
    keys = [ev["sync_key"] for ev in plan1]
    assert len(keys) == len(set(keys))
    for ev in plan1:
        assert f"[MMU-SYNC-KEY: {ev['sync_key']}]" in ev["description"]
        assert len(ev["fingerprint"]) == 64

    existing = calendar_sync._ExistingEvents({
        ev["sync_key"]: {"id": f"evt-{idx}", "summary": ev["summary"], "description": ev["description"]}
        for idx, ev in enumerate(plan1)
    })
    state = {
        ev["sync_key"]: {"event_id": f"evt-{idx}", "fingerprint": ev["fingerprint"]}
        for idx, ev in enumerate(plan1)
    }
    actions = calendar_sync.classify_plan(plan2, existing, state)
    assert {action for action, _ in actions} == {"skip"}


def test_build_timetable_plan_is_deterministic():
    clic = {
        "class_schedule": {
            "term": "2630 - Trimester Nov 2026",
            "records": [
                {"course_code": "CDS6314", "course_component": "Lecture", "day": "Monday", "start_time": "10:00 AM", "room": "CQAR1001", "status": "Enrolled"},
                {"course_code": "CDS6314", "course_component": "Tutorial", "day": "Wednesday", "start_time": "2:00 PM", "room": "CQAR2002", "status": "Enrolled"},
            ],
        }
    }
    start = datetime(2026, 11, 9, tzinfo=MYT).date()
    end = datetime(2027, 2, 14, tzinfo=MYT).date()
    p1 = calendar_sync.build_timetable_plan(clic, start_date=start, term_end_date=end, lang="en")
    p2 = calendar_sync.build_timetable_plan(clic, start_date=start, term_end_date=end, lang="en")
    assert len(p1) == 2
    assert [(ev["sync_key"], ev["fingerprint"]) for ev in p1] == [(ev["sync_key"], ev["fingerprint"]) for ev in p2]


# ---------------------------------------------------------------------------
# 2. TBA downgrade guard
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("tba_summary", [
    "[MMU Exam/Test] Data Mining - Midterm (time TBA)",
    "[MMU 考试/测验] Data Mining - Midterm (时间未公布)",
    "[MMU Exam/Test] Data Mining - Midterm",
])
def test_tba_downgrade_guard_blocks_overwriting_timed_remote_event(tba_summary):
    planned_tba = {
        "sync_key": "notice:16522:midterm",
        "summary": tba_summary,
        "start": "2026-12-22T08:00:00+08:00",
        "end": "2026-12-22T08:30:00+08:00",
        "fingerprint": "fp-tba",
    }
    remote_timed = {
        "id": "gcal-evt-1",
        "summary": "[MMU Exam/Test] Data Mining - Midterm",
        "start": {"dateTime": "2026-12-22T20:15:00+08:00"},
        "end": {"dateTime": "2026-12-22T21:45:00+08:00"},
    }
    assert calendar_sync._is_tba_downgrade(planned_tba, remote_timed) is True

    existing = calendar_sync._ExistingEvents({planned_tba["sync_key"]: remote_timed})
    actions = calendar_sync.classify_plan([planned_tba], existing, state={})
    assert actions == [("skip", planned_tba)]


def test_tba_downgrade_guard_allows_timed_upgrade_and_different_date():
    planned_timed = {
        "sync_key": "notice:16522:midterm",
        "summary": "[MMU Exam/Test] Data Mining - Midterm",
        "start": "2026-12-22T20:15:00+08:00",
        "end": "2026-12-22T21:45:00+08:00",
        "fingerprint": "fp-timed",
    }
    remote_tba = {
        "id": "gcal-evt-1",
        "summary": "[MMU Exam/Test] Data Mining - Midterm (time TBA)",
        "start": {"dateTime": "2026-12-22T08:00:00+08:00"},
        "end": {"dateTime": "2026-12-22T08:30:00+08:00"},
    }
    # Upgrading TBA -> timed is allowed.
    assert calendar_sync._is_tba_downgrade(planned_timed, remote_tba) is False
    existing = calendar_sync._ExistingEvents({planned_timed["sync_key"]: remote_tba})
    assert calendar_sync.classify_plan([planned_timed], existing, state={}) == [("update", planned_timed)]

    # Moving a TBA marker to a different date is NOT a same-day downgrade.
    planned_tba_other_day = {
        "sync_key": "notice:16522:midterm",
        "summary": "[MMU Exam/Test] Data Mining - Midterm (time TBA)",
        "start": "2026-12-25T08:00:00+08:00",
        "end": "2026-12-25T08:30:00+08:00",
        "fingerprint": "fp-tba-25",
    }
    remote_timed = {
        "id": "gcal-evt-1",
        "summary": "[MMU Exam/Test] Data Mining - Midterm",
        "start": {"dateTime": "2026-12-22T20:15:00+08:00"},
        "end": {"dateTime": "2026-12-22T21:45:00+08:00"},
    }
    assert calendar_sync._is_tba_downgrade(planned_tba_other_day, remote_timed) is False
    assert calendar_sync._is_tba_downgrade(planned_tba_other_day, {"id": "gcal-evt-1", "_from_state": True}) is False


# ---------------------------------------------------------------------------
# 3. Assessment week association & curriculum coverage week ignore
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("title,body", [
    ("Quiz 1", "Quiz 1 covers Week 1 to Week 5 lectures."),
    ("Midterm Test", "Midterm syllabus: Weeks 1-6 topics."),
    ("Lab Test", "Based on Week 2 through Week 5 practicals."),
    ("Test 1 and Blended Learning", "Test 1 details TBA; blended learning is in Week 11."),
    ("Midterm & Replacement Class", "Replacement class is in Week 9."),
    ("Quiz 2", "Consultation hours are in Week 10."),
    ("Midterm", "Mid-semester break is in Week 8."),
])
def test_non_assessment_and_coverage_weeks_never_become_exam_weeks(title, body):
    assert announcement_parser._assessment_week_number(title, body) is None
    parsed = announcement_parser.extract_announcement_notices(
        [_disc(91001, title, body, created_at=_epoch(2026, 12, 1, 9, 0))],
        config=CONFIG,
        sections={},
    )
    assessment_weeks = [n for n in parsed["notices"] if n["category"] == "assessment_week"]
    assert assessment_weeks == []


def test_held_week_still_wins_when_coverage_weeks_are_also_mentioned():
    assert announcement_parser._assessment_week_number(
        "Quiz 2",
        "Quiz 2 will be held in Week 8 and covers Week 1 to Week 5 lectures.",
    ) == 8


# ---------------------------------------------------------------------------
# 4. Relative date ("tomorrow") deduplication against absolute announcements
# ---------------------------------------------------------------------------


def test_relative_tomorrow_deduplicates_against_absolute_exam_only_when_matching():
    abs_midterm = _disc(
        92001,
        "Midterm Test Schedule",
        "Midterm Test will be held on 22 December 2026, 8:15pm - 9:45pm.",
        created_at=_epoch(2026, 12, 15, 10, 0),
    )
    rel_midterm = _disc(
        92002,
        "Midterm Reminder",
        "Midterm Test is tomorrow, 8:15pm - 9:45pm.",
        created_at=_epoch(2026, 12, 21, 18, 0),
    )
    rel_other_quiz = _disc(
        92003,
        "Quiz 2 Reminder",
        "Quiz 2 is tomorrow, 2:00pm - 3:00pm.",
        created_at=_epoch(2026, 12, 21, 18, 0),
    )

    parsed = announcement_parser.extract_announcement_notices(
        [abs_midterm, rel_midterm, rel_other_quiz],
        config=CONFIG,
        sections={},
    )
    assessments = [n for n in parsed["notices"] if n["category"] == "assessment"]
    assert len(assessments) == 2
    by_disc = {n["discussion_id"]: n for n in assessments}
    assert set(by_disc) == {92001, 92003}
    assert by_disc[92001]["event_date"] == "2026-12-22"
    assert by_disc[92003]["event_date"] == "2026-12-22"


# ---------------------------------------------------------------------------
# 5. Timetable-clash & admin email deadline filtering
# ---------------------------------------------------------------------------


def test_timetable_clash_and_admin_email_deadlines_are_filtered_out():
    disc = _disc(
        93001,
        "Midterm Examination Arrangement",
        (
            "Midterm Examination will be held on 12 January 2027, 8:00pm - 10:00pm.\n"
            "If you have any timetable clash with the examination, please email Dr. Lee by 5 January 2027.\n"
            "Kindly notify the coordinator before 6 January 2027 if you need special arrangement."
        ),
        created_at=_epoch(2026, 12, 20, 9, 0),
    )
    parsed = announcement_parser.extract_announcement_notices([disc], config=CONFIG, sections={})
    assessments = [n for n in parsed["notices"] if n["category"] == "assessment"]
    assert len(assessments) == 1
    assert assessments[0]["event_date"] == "2027-01-12"
    assert assessments[0]["timing"] == "timed"


def test_only_clash_deadline_produces_no_assessment_event():
    disc = _disc(
        93002,
        "Exam Timetable Clash Notice",
        "Students with exam clashes must kindly email the faculty office by 8 January 2027.",
        created_at=_epoch(2026, 12, 20, 9, 0),
    )
    parsed = announcement_parser.extract_announcement_notices([disc], config=CONFIG, sections={})
    assert [n for n in parsed["notices"] if n["category"] == "assessment"] == []


# ---------------------------------------------------------------------------
# 6. Multiline Date/Time/Mode/Venue assessment merging
# ---------------------------------------------------------------------------


def test_multiline_date_time_venue_merges_into_timed_assessment():
    disc = _disc(
        94001,
        "Quiz 1 Details",
        "Date: 29 December 2026\nTime: 3:00pm - 4:00pm\nMode: Physical\nVenue: CQAR1001",
        created_at=_epoch(2026, 12, 18, 9, 0),
    )
    parsed = announcement_parser.extract_announcement_notices([disc], config=CONFIG, sections={})
    [quiz] = [n for n in parsed["notices"] if n["category"] == "assessment"]
    assert quiz["event_date"] == "2026-12-29"
    assert quiz["timing"] == "timed"
    start = datetime.fromtimestamp(quiz["start_epoch"], tz=MYT)
    end = datetime.fromtimestamp(quiz["end_epoch"], tz=MYT)
    assert (start.hour, start.minute, end.hour, end.minute) == (15, 0, 16, 0)
    assert "CQAR1001" in quiz["excerpt"]


# ---------------------------------------------------------------------------
# 7. Deterministic fuzz / edge-case crash-freedom
# ---------------------------------------------------------------------------


def test_deterministic_fuzz_and_edge_cases_never_crash():
    rng = random.Random(20260401)
    tokens = [
        "Quiz 1", "Midterm", "Final Exam", "Lab Test", "Blended learning", "Replacement class",
        "Week 1", "Week 11", "Week 99", "Weeks 1-5", "covers Week 1 to Week 5",
        "tomorrow", "22 December 2026", "31/02/2026", "2026-12-25", "2.10pm", "8:15pm - 9:45pm",
        "25:99 - 99:99", "timetable clash", "please email by 5 Jan 2027",
        "Date: 15 Jan 2027", "Time: 10:00am - 12:00pm", "Venue: Lab 3",
        "TC1L", "TT2L", "All sections", "🎉📚考试提醒🔥", "中文测试\u00a0空格",
        "[broken](https://teams.microsoft.com/l/meetup-join/abc?id=12/31/2026)",
        "-\n", "\r\n", "", "postponed from 1 Jan 2027 to 9 Jan 2027",
    ]
    edge_discussions = [
        {},
        {"discussion_id": None, "course_id": None, "title": None, "body_markdown": None},
        _disc(95001, "", "", created_at=0),
        _disc(95002, "🎉 考试通知", "🚨\n" * 200 + "Quiz 1 on 28 December 2026, 10:00am - 11:00am", created_at=_epoch(2026, 12, 20, 9, 0)),
        _disc(95003, "Huge Announcement", ("Note: check eBwise.\n" * 3000) + "Final Exam on 20 January 2027, 9:00am - 11:00am",
              created_at=_epoch(2026, 12, 20, 9, 0)),
        _disc(95004, "Bad timestamps", "Quiz 1 is tomorrow.", created_at=True, modified_at=10**18),
        _disc(95005, "Negative timestamp", "Midterm is tomorrow.", created_at=-500, modified_at="not-a-ts"),
    ]
    for i in range(60):
        line_count = rng.randint(1, 8)
        body = "\n".join(" ".join(rng.choices(tokens, k=rng.randint(1, 7))) for _ in range(line_count))
        title = " ".join(rng.choices(tokens, k=rng.randint(1, 4)))
        ts_choices = [None, 0, -1, True, "bad", _epoch(2026, 12, 21, 9, 0), _epoch(2026, 11, 15, 14, 0)]
        edge_discussions.append(
            _disc(
                96000 + i,
                title,
                body,
                created_at=rng.choice(ts_choices),
                modified_at=rng.choice(ts_choices),
                course_id=rng.choice([16522, 16523, None]),
                course_name=rng.choice([COURSE, "CPT111-PRINCIPLES OF PROGRAMMING", "", None]),
            )
        )

    parsed = announcement_parser.extract_announcement_notices(edge_discussions, config=CONFIG, sections={})
    assert isinstance(parsed["notices"], list)
    assert isinstance(parsed["undated"], list)
    assert isinstance(parsed["unparsed_high_signal"], list)

    for notice in parsed["notices"]:
        assert isinstance(notice["start_epoch"], int)
        assert isinstance(notice["end_epoch"], int)
        assert notice["start_epoch"] <= notice["end_epoch"]
        assert isinstance(notice["slug"], str) and notice["slug"]
        assert isinstance(notice["event_date"], str) and len(notice["event_date"]) == 10

    plan = calendar_sync.build_calendar_plan([], notices=parsed["notices"], now=NOW, lang="en", reminder_profile="active")
    sync_keys = [ev["sync_key"] for ev in plan]
    assert len(sync_keys) == len(set(sync_keys))
    for ev in plan:
        assert len(ev["fingerprint"]) == 64
        assert f"[MMU-SYNC-KEY: {ev['sync_key']}]" in ev["description"]
