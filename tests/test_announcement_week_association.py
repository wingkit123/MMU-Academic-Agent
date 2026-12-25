"""Regression: a separate blended-learning Week N must not become an assessment date.

All discussions, courses and IDs below are synthetic. Nothing here contacts eBwise, CLiC or Google."""
import copy
from datetime import datetime, timedelta, timezone

import pytest

from mmu_agent import announcement_parser, calendar_sync

MYT = timezone(timedelta(hours=8))
CONFIG = {"week1_monday": "2026-11-09"}
COURSE = "CDS6314-DATA MINING"


def _epoch(*args):
    return int(datetime(*args, tzinfo=MYT).timestamp())


NOW = _epoch(2026, 12, 21, 20, 0)

RELATIVE_98857 = {
    "discussion_id": 98857,
    "course_id": 16522,
    "course_name": COURSE,
    "forum_name": "Announcements",
    "title": "Reminder for test and blended learning week",
    "created_at": _epoch(2026, 12, 21, 18, 0),
    # Edited three days later: must never move what "tomorrow" means.
    "modified_at": _epoch(2026, 12, 24, 10, 0),
    "body_markdown": "The midterm is tomorrow, 8:15 PM–9:45 PM.\n\nBlended learning will be in Week 11.",
    "source_url": "https://ebwise.mmu.edu.my/mod/forum/discuss.php?d=98857",
}
ABSOLUTE_184176 = {
    "discussion_id": 184176,
    "course_id": 16522,
    "course_name": COURSE,
    "forum_name": "Announcements",
    "title": "Midterm Test Arrangement",
    "created_at": _epoch(2026, 12, 15, 10, 0),
    "body_markdown": "The CDS6314 midterm test will be held on 22 December 2026, 8:15 PM - 9:45 PM.",
    "source_url": "https://ebwise.mmu.edu.my/mod/forum/discuss.php?d=184176",
}
BLENDED_96236 = {
    "discussion_id": 96236,
    "course_id": 16522,
    "course_name": COURSE,
    "forum_name": "General Announcements for ALL section",
    "title": "Blended learning Weeks",
    "created_at": _epoch(2026, 12, 2, 10, 48),
    "body_markdown": (
        "Blended learning Weeks\n\n"
        "by [Ms. Maw](https://ebwise.mmu.edu.my/user/view.php?id=2) - Wednesday, 2 December 2026, 10:48 AM\n\n"
        "Please be informed that the blended learning weeks for this course are week 5, week 7 and week 11 across all sections."
    ),
    "source_url": "https://ebwise.mmu.edu.my/mod/forum/discuss.php?d=96236",
}


def _quiz_item(due_epoch=None):
    return {
        "source_id": "moodle:quiz:cm:186299",
        "course_id": 16522,
        "course_name": COURSE,
        "title": "Quiz 2",
        "module": "quiz",
        "due_epoch": _epoch(2026, 12, 31, 23, 59) if due_epoch is None else due_epoch,
        "source_url": "https://ebwise.mmu.edu.my/mod/quiz/view.php?id=186299",
        "submission_status": None,
        "description": "",
        "attachments": [],
    }


MISTAKEN_KEYS = [
    "notice:98857:reminder-for-test-and-blended-le-w11:20270118",
    *(f"notice-remind-{d}d:98857:reminder-for-test-and-blended-le-w11:20270118" for d in (14, 7, 3, 1)),
]
QUIZ_REMINDER_DAYS = {"active": (7, 3, 1), "balanced": (3, 1), "quiet": (1,)}


def _parse(discussions):
    return announcement_parser.extract_announcement_notices(copy.deepcopy(discussions), config=CONFIG, sections={})


def _plan(discussions, items=None, profile="active"):
    parsed = _parse(discussions)
    return calendar_sync.build_calendar_plan(items if items is not None else [_quiz_item()], notices=parsed["notices"],
                                             now=NOW, lang="en", reminder_profile=profile)


def _assessments(notices):
    return [n for n in notices if n["category"] in {"assessment", "assessment_week"}]


def test_exact_single_line_multi_clause_week_is_not_the_assessment_week():
    title = "Reminder for test and blended learning week"
    line = "Midterm tomorrow; blended learning is in Week 11"
    assert announcement_parser._assessment_week_number(title, line) is None
    assert announcement_parser._assessment_week_number(title, "Midterm tomorrow and blended learning is in Week 11.") is None
    assert announcement_parser._assessment_week_number(title, "Midterm tomorrow, then Week 11 is blended learning.") is None
    assert announcement_parser._assessment_week_number(title, "Midterm blended learning Week 11.") is None
    assert announcement_parser._assessment_week_number(title, "Week: Week 11") is None
    assert announcement_parser._assessment_week_number("Quiz 1", "This is Week 11") is None
    # Positive controls keep working.
    assert announcement_parser._assessment_week_number("Quiz 1 in Week 6", "") == 6
    assert announcement_parser._assessment_week_number("Lab Test", "Week: Week 9") == 9
    assert announcement_parser._assessment_week_number("Quiz 1: Week 6 - Tutorial Class", "") == 6

    base = {"discussion_id": 70001, "course_id": 16522, "course_name": COURSE, "forum_name": "Announcements",
            "title": title, "body_markdown": line, "source_url": "https://ebwise.mmu.edu.my/mod/forum/discuss.php?d=70001"}
    # Without a reliable created_at the relative midterm goes to review, and Week 11 stays blended only.
    undated = _parse([{**base, "modified_at": _epoch(2026, 12, 21, 9, 0)}])
    assert _assessments(undated["notices"]) == []
    assert [n["slug"] for n in undated["notices"]] == ["blended-w11"]
    assert [u["reason"] for u in undated["undated"]] == ["relative_date_unverified"]
    # With created_at the midterm is dated from the posting day, still never Week 11.
    dated = _parse([{**base, "created_at": _epoch(2026, 12, 21, 9, 0)}])
    [midterm] = _assessments(dated["notices"])
    assert (midterm["category"], midterm["event_date"], midterm["timing"]) == ("assessment", "2026-12-22", "date_only")


def test_curriculum_coverage_weeks_are_not_the_assessment_week():
    week = announcement_parser._assessment_week_number
    assert week("Quiz 1", "Quiz 1 covers Week 1 to Week 5 lectures") is None
    assert week("Quiz 1", "Quiz 1 covering Weeks 1-5.") is None
    assert week("Quiz 1", "Quiz 1 includes topics from Week 1 to Week 5.") is None
    # The held-in week still wins when coverage is also stated.
    assert week("Quiz 1", "Quiz 1 in Week 6 covers Week 1 to Week 5 lectures") == 6
    assert week("Quiz 1 in Week 6", "") == 6
    assert week("Quiz 1: Week 6 - Tutorial Class", "") == 6
    parsed = _parse([_disc(70016, "Quiz 1", "Quiz 1 covers Week 1 to Week 5 lectures")])
    assert _assessments(parsed["notices"]) == []


def test_98857_parses_relative_midterm_and_blended_week_only():
    notices = _parse([RELATIVE_98857])["notices"]
    by_cat = {(n["category"], n["slug"]): n for n in notices}
    assert set(by_cat) == {("assessment", "midterm"), ("blended_week", "blended-w11")}
    midterm = by_cat[("assessment", "midterm")]
    assert midterm["event_date"] == "2026-12-22"
    start = datetime.fromtimestamp(midterm["start_epoch"], tz=MYT)
    end = datetime.fromtimestamp(midterm["end_epoch"], tz=MYT)
    assert (start.hour, start.minute, end.hour, end.minute) == (20, 15, 21, 45)
    assert by_cat[("blended_week", "blended-w11")]["event_date"] == "2027-01-18"


@pytest.mark.parametrize("profile", ["active", "balanced", "quiet"])
def test_full_plan_has_no_mistaken_assessment_keys(profile):
    plan = _plan([RELATIVE_98857, ABSOLUTE_184176, BLENDED_96236], profile=profile)
    keys = [ev["sync_key"] for ev in plan]
    identity_keys = set(keys)
    identity_keys.update(key for ev in plan for key in ev.get("legacy_keys", []))
    assert len(keys) == len(set(keys))
    for key in MISTAKEN_KEYS:
        assert key not in keys
        assert key not in identity_keys
    assert "notice:98857:blended-w11:20270118" in keys
    assert "notice-remind-1d:98857:blended-w11:20270118" in keys
    assert "notice:96236:blended-w7:20261221" in keys
    assert "notice:96236:blended-w11:20270118" in keys
    assert "due:moodle:quiz:cm:186299" in keys
    for days in (7, 3, 1):
        assert (f"remind-{days}d:moodle:quiz:cm:186299" in keys) == (days in QUIZ_REMINDER_DAYS[profile])
    due = next(ev for ev in plan if ev["sync_key"] == "due:moodle:quiz:cm:186299")
    assert due["end"] == "2026-12-31T23:59:00+08:00"
    # Nothing is planned on the Week 11 Monday except the two blended-week markers.
    jan18 = [ev for ev in plan if ev["kind"].startswith("notice-") and ev["start"].startswith("2027-01-18")]
    assert {ev["kind"] for ev in jan18} == {"notice-blended_week"}


@pytest.mark.parametrize("profile", ["active", "balanced", "quiet"])
def test_relative_midterm_matching_absolute_announcement_is_planned_once(profile):
    alone = _plan([ABSOLUTE_184176], items=[], profile=profile)
    full = _plan([RELATIVE_98857, ABSOLUTE_184176, BLENDED_96236], profile=profile)
    exams = [ev for ev in full if ev["kind"] == "notice-assessment"]
    assert len(exams) == 1
    exam = exams[0]
    assert (exam["start"], exam["end"]) == ("2026-12-22T20:15:00+08:00", "2026-12-22T21:45:00+08:00")
    # Same identity, content and legacy keys as when only the absolute announcement exists.
    [alone_exam] = [ev for ev in alone if ev["kind"] == "notice-assessment"]
    assert exam["sync_key"] == alone_exam["sync_key"]
    assert exam["sync_key"].startswith("notice:184176:")
    assert exam["fingerprint"] == alone_exam["fingerprint"]
    assert exam.get("legacy_keys") == alone_exam.get("legacy_keys") == ["notice:16522:midterm"]
    assert not any(":98857:" in ev["sync_key"] and "blended" not in ev["sync_key"] for ev in full)


def test_relative_midterm_without_absolute_source_keeps_its_own_identity():
    keys = {ev["sync_key"] for ev in _plan([RELATIVE_98857, BLENDED_96236])}
    assert "notice:98857:midterm:20261222" in keys
    assert not set(MISTAKEN_KEYS) & keys


def _remote_from(plan):
    existing = calendar_sync._ExistingEvents()
    state = {}
    for idx, ev in enumerate(plan):
        existing[ev["sync_key"]] = {"id": f"synthetic-evt-{idx}", "summary": ev["summary"], "description": ev["description"]}
        state[ev["sync_key"]] = {"event_id": f"synthetic-evt-{idx}", "fingerprint": ev["fingerprint"]}
    return existing, state


def _offline_existing(monkeypatch, existing):
    def no_google(args):
        raise AssertionError("tests must not call Google Calendar")

    monkeypatch.setattr(calendar_sync, "_run_gcal", no_google)
    monkeypatch.setattr(calendar_sync, "_fetch_existing_mmu_events",
                        lambda calendar_id="primary": calendar_sync._ExistingEvents(copy.deepcopy(dict(existing))))


@pytest.mark.parametrize("profile", ["active", "balanced", "quiet"])
def test_replay_is_deterministic_and_skips_everything(monkeypatch, profile):
    discussions = [RELATIVE_98857, ABSOLUTE_184176, BLENDED_96236]
    first = _plan(discussions, profile=profile)
    second = _plan(discussions, profile=profile)
    assert [(ev["sync_key"], ev["fingerprint"]) for ev in first] == [(ev["sync_key"], ev["fingerprint"]) for ev in second]
    assert len({ev["sync_key"] for ev in second}) == len(second)

    existing, state = _remote_from(first)
    _offline_existing(monkeypatch, existing)
    matched, truncated = calendar_sync._existing_for_plan("primary", second, state)
    assert truncated is False
    actions = calendar_sync.classify_plan(second, matched, state)
    assert {action for action, _ in actions} == {"skip"}


def test_moodle_deadline_change_updates_same_key(monkeypatch):
    discussions = [RELATIVE_98857, ABSOLUTE_184176, BLENDED_96236]
    first = _plan(discussions)
    existing, state = _remote_from(first)
    _offline_existing(monkeypatch, existing)
    changed = _plan(discussions, items=[_quiz_item(_epoch(2027, 1, 2, 23, 59))])
    assert {ev["sync_key"] for ev in changed} == {ev["sync_key"] for ev in first}
    matched, _ = calendar_sync._existing_for_plan("primary", changed, state)
    actions = {ev["sync_key"]: action for action, ev in calendar_sync.classify_plan(changed, matched, state)}
    assert actions["due:moodle:quiz:cm:186299"] == "update"
    assert all(actions[f"remind-{d}d:moodle:quiz:cm:186299"] == "update" for d in (7, 3, 1))
    assert "create" not in actions.values()
    assert all(action == "skip" for key, action in actions.items() if key.startswith("notice"))


def test_absolute_midterm_reuses_event_saved_under_legacy_key(monkeypatch):
    plan = _plan([RELATIVE_98857, ABSOLUTE_184176, BLENDED_96236], items=[])
    exam = next(ev for ev in plan if ev["kind"] == "notice-assessment")
    existing = calendar_sync._ExistingEvents({"notice:16522:midterm": {"id": "synthetic-legacy-midterm"}})
    _offline_existing(monkeypatch, existing)
    matched, _ = calendar_sync._existing_for_plan("primary", plan, {})
    assert matched[exam["sync_key"]]["id"] == "synthetic-legacy-midterm"
    actions = {ev["sync_key"]: action for action, ev in calendar_sync.classify_plan(plan, matched, {})}
    assert actions[exam["sync_key"]] == "update"


@pytest.mark.parametrize("created_at", [None, 0, "2026-12-21", True])
def test_relative_date_needs_reliable_created_at(created_at):
    disc = {**RELATIVE_98857, "created_at": created_at}
    if created_at is None:
        disc.pop("created_at")
    assert announcement_parser._reliable_created_date(disc) is None
    parsed = _parse([disc])
    assert _assessments(parsed["notices"]) == []
    assert [n["slug"] for n in parsed["notices"]] == ["blended-w11"]
    assert [u["reason"] for u in parsed["undated"]] == ["relative_date_unverified"]
    keys = {ev["sync_key"] for ev in calendar_sync.build_calendar_plan([], notices=parsed["notices"], now=NOW, lang="en",
                                                                       reminder_profile="active")}
    assert not set(MISTAKEN_KEYS) & keys
    assert not any(key.startswith("notice:98857:midterm") for key in keys)


def test_mocked_full_calendar_preview_does_not_propose_stale_false_keys(monkeypatch):
    discussions = [RELATIVE_98857, ABSOLUTE_184176, BLENDED_96236]
    items = [_quiz_item()]
    stale = calendar_sync._ExistingEvents({key: {"id": f"stale-{idx}"} for idx, key in enumerate(MISTAKEN_KEYS)})

    monkeypatch.setattr(calendar_sync, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(calendar_sync, "resolve_calendar_id", lambda calendar_id=None: "primary")
    monkeypatch.setattr(calendar_sync, "resolve_reminder_profile", lambda value=None: "active")
    monkeypatch.setattr(calendar_sync, "load_pin", lambda: "synthetic")
    monkeypatch.setattr(calendar_sync, "collect_deadlines", lambda pin, now=None: (
        items, {"discussions": copy.deepcopy(discussions)}, {}))
    monkeypatch.setattr(calendar_sync, "_announcement_dates",
                        lambda pin, deep, now: _parse(deep["discussions"]))
    monkeypatch.setattr(calendar_sync, "load_outlook_notices", lambda *args, **kwargs: ([], []))
    monkeypatch.setattr(calendar_sync, "load_syllabus_notices", lambda *args, **kwargs: ([], []))
    monkeypatch.setattr(calendar_sync, "saved_event_reminders", lambda: None)
    monkeypatch.setattr(calendar_sync, "write_gate", lambda snapshot, pin: None)
    monkeypatch.setattr(calendar_sync, "_read_state", lambda calendar_id: {})
    monkeypatch.setattr(calendar_sync, "_fetch_existing_mmu_events", lambda calendar_id="primary": stale)

    def no_google(args):
        raise AssertionError("preview must not call Google Calendar")

    monkeypatch.setattr(calendar_sync, "_run_gcal", no_google)
    preview = calendar_sync.sync_to_google_calendar(dry_run=True, now=NOW)
    keys = [event["sync_key"] for event in preview["events"]]

    assert preview["status"] == "dry_run"
    assert preview["writes_performed"] == 0
    assert preview["remote_comparison"]["status"] == "ok"
    assert preview["remote_comparison"]["would_update"] == 0
    assert len(keys) == len(set(keys))
    assert not set(MISTAKEN_KEYS) & set(keys)
    assert "notice:98857:blended-w11:20270118" in keys
    assert "due:moodle:quiz:cm:186299" in keys


@pytest.mark.parametrize("line", [
    "Quiz 1 is tomorrow or the day after.",
    "Quiz 1 is tomorrow (Wednesday), 10:00am - 11:00am.",
    "Tomorrow we will discuss the quiz.",
    "Quiz 1 is tomorrow, not tomorrow week.",
])
def test_ambiguous_relative_wording_goes_to_review(line):
    disc = {"discussion_id": 70002, "course_id": 16522, "course_name": COURSE, "forum_name": "Announcements",
            "title": "Quiz 1 Reminder", "created_at": _epoch(2026, 12, 21, 9, 0), "body_markdown": line,
            "source_url": "https://ebwise.mmu.edu.my/mod/forum/discuss.php?d=70002"}
    parsed = _parse([disc])
    assert parsed["notices"] == []
    assert [u["reason"] for u in parsed["undated"]] == ["relative_date_unverified"]


def test_tomorrow_uses_kuala_lumpur_posting_day():
    # 00:30 MYT on 22 Dec is still 21 Dec in UTC; "tomorrow" is 23 Dec.
    disc = {"discussion_id": 70003, "course_id": 16522, "course_name": COURSE, "forum_name": "Announcements",
            "title": "Quiz 1 Reminder", "created_at": _epoch(2026, 12, 22, 0, 30),
            "body_markdown": "Quiz 1 is tomorrow, 10:00am - 11:00am.",
            "source_url": "https://ebwise.mmu.edu.my/mod/forum/discuss.php?d=70003"}
    [quiz] = _parse([disc])["notices"]
    assert (quiz["category"], quiz["title"], quiz["event_date"], quiz["timing"]) == ("assessment", "Quiz 1", "2026-12-23", "timed")
    assert datetime.fromtimestamp(quiz["start_epoch"], tz=MYT).hour == 10


def _disc(disc_id, title, body):
    return {"discussion_id": disc_id, "course_id": 16522, "course_name": COURSE, "forum_name": "Announcements",
            "title": title, "created_at": _epoch(2026, 12, 1, 9, 0), "body_markdown": body,
            "source_url": f"https://ebwise.mmu.edu.my/mod/forum/discuss.php?d={disc_id}"}


def test_positive_controls_keep_assessment_dates():
    parsed = _parse([
        _disc(70010, "Quiz 1 in Week 6", "Please revise chapters 1 to 3."),
        _disc(70011, "Lab Test", "Week: Week 9\nVenue: Lab 2"),
        _disc(70012, "Quiz 3", "Quiz 3 will be held on 5 January 2027, 2:00pm - 3:00pm."),
        _disc(70013, "Test 1 and blended learning", "Test 1 will be held in Week 6.\nBlended learning will be in Week 11."),
    ])
    found = {(n["discussion_id"], n["category"], n["event_date"]) for n in parsed["notices"]}
    assert (70010, "assessment_week", "2026-12-14") in found
    assert (70011, "assessment_week", "2027-01-04") in found
    assert (70012, "assessment", "2027-01-05") in found
    assert (70013, "assessment_week", "2026-12-14") in found
    assert (70013, "blended_week", "2027-01-18") in found
    assert (70013, "assessment_week", "2027-01-18") not in found
    quiz3 = next(n for n in parsed["notices"] if n["discussion_id"] == 70012)
    assert datetime.fromtimestamp(quiz3["start_epoch"], tz=MYT).hour == 14
    assert parsed["undated"] == []


def test_body_week_field_with_moodle_list_markers_remains_assessment_week():
    parsed = _parse([_disc(70014, "Quiz 2", "-\nWeek: Week 8\n-\nChapters Covered: Chapters 3 and 4")])
    [notice] = _assessments(parsed["notices"])
    assert (notice["category"], notice["event_date"], notice["week_num"]) == ("assessment_week", "2026-12-28", 8)


def test_tomorrow_with_dotted_time_is_not_read_as_a_date():
    # "2.10pm" also looks like 2 October; the only date here is tomorrow from created_at.
    disc = {"discussion_id": 70004, "course_id": 16522, "course_name": COURSE, "forum_name": "Announcements",
            "title": "Quiz 1 Reminder", "created_at": _epoch(2026, 12, 21, 9, 0),
            "body_markdown": "Quiz 1 is tomorrow, 2.10pm - 3.10pm.",
            "source_url": "https://ebwise.mmu.edu.my/mod/forum/discuss.php?d=70004"}
    [quiz] = _parse([disc])["notices"]
    assert (quiz["title"], quiz["event_date"], quiz["timing"], quiz.get("relative_date")) == (
        "Quiz 1", "2026-12-22", "timed", "tomorrow")
    start = datetime.fromtimestamp(quiz["start_epoch"], tz=MYT)
    end = datetime.fromtimestamp(quiz["end_epoch"], tz=MYT)
    assert (start.hour, start.minute, end.hour, end.minute) == (14, 10, 15, 10)


@pytest.mark.parametrize("title", ["Online Quiz 1", "Quiz 1 - Tutorial Class"])
def test_venue_word_in_title_keeps_body_week_field(title):
    parsed = _parse([_disc(70015, title, "-\nWeek: Week 6")])
    [notice] = _assessments(parsed["notices"])
    assert (notice["category"], notice["event_date"], notice["week_num"]) == ("assessment_week", "2026-12-14", 6)


def test_section_filter_and_ambiguous_reschedule_still_apply():
    sections = {"CDS6314": {"TC1L"}}
    parsed = announcement_parser.extract_announcement_notices([
        _disc(70020, "TC2L Quiz 1 in Week 6", ""),
        _disc(70021, "TC1L Quiz 1 in Week 6", ""),
        _disc(70022, "Quiz 4 postponed", "Quiz 4 postponed from 5 January 2027 and 12 January 2027."),
    ], config=CONFIG, sections=sections)
    assert {n["discussion_id"] for n in parsed["notices"]} == {70021}
    assert [(u["title"], u["reason"]) for u in parsed["undated"]] == [("Quiz 4 postponed", "ambiguous_reschedule")]
