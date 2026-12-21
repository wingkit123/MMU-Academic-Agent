"""Tests for extracting calendar notices from Outlook Web academic emails."""
from datetime import datetime, timedelta, timezone

from mmu_agent import calendar_sync, ics_export, outlook_calendar as oc
from mmu_agent import syllabus_calendar as sc

MYT = timezone(timedelta(hours=8))
NOW = int(datetime(2026, 12, 1, 9, 0, tzinfo=MYT).timestamp())
COURSES = [
    {"id": 77, "name": "MESF6223-SOFTWARE EVOLUTION"},
    {"id": 88, "name": "TCP1101-PROGRAMMING FUNDAMENTALS"},
    {"id": 99, "name": "LMPU342K-GENERAL STUDIES"},
]


def _msg(
    msg_id,
    subject,
    preview,
    *,
    sender="lecturer@mmu.edu.my",
    received="2026-12-01T08:00:00+08:00",
    is_academic=True,
    web_link="https://outlook.office.com/mail/id/abc",
):
    return {
        "message_id": msg_id,
        "subject": subject,
        "sender_name": "Lecturer",
        "sender_email": sender,
        "received_at": received,
        "is_read": False,
        "folder": "Inbox",
        "preview": preview,
        "web_link": web_link,
        "is_academic": is_academic,
        "academic_signals": ["mmu_domain"],
    }


def test_extracts_timed_exam_deadline_and_replacement_class():
    messages = [
        _msg(
            "m1",
            "MESF6223 Quiz 2 Schedule",
            "Quiz 2 will be held on 12 December 2026, 2:00pm - 3:00pm in CQAR1001.",
        ),
        _msg(
            "m2",
            "TCP1101 Replacement Class",
            "Replacement lecture on 15 December 2026 at 10:00am - 12:00pm via https://teams.microsoft.com/l/meetup-join/xyz",
        ),
        _msg(
            "m3",
            "LMPU342K Presentation Schedule",
            "Your Presentation is scheduled on 22 December 2026.",
        ),
        _msg(
            "m4",
            "New assessment notice",
            "Final Examination will be held on 24 December 2026, 9:00am - 11:00am.",
            sender="noreply@ebwise.mmu.edu.my",
        ),
    ]
    notices = oc.extract_outlook_notices(messages, courses=COURSES, now=NOW)
    assert len(notices) == 4

    quiz = next(n for n in notices if n["message_id"] == "m1")
    assert quiz["course_id"] == 77
    assert quiz["category"] == "assessment"
    assert quiz["timing"] == "timed"
    assert quiz["event_date"] == "2026-12-12"
    assert quiz["stable_key"] == "77:quiz-2"
    assert quiz["source"] == "outlook"

    rep = next(n for n in notices if n["message_id"] == "m2")
    assert rep["course_id"] == 88
    assert rep["category"] == "class_change"
    assert rep["event_date"] == "2026-12-15"
    assert rep["meeting_url"].startswith("https://teams.microsoft.com/")

    lmpu = next(n for n in notices if n["message_id"] == "m3")
    assert lmpu["course_id"] == 99
    assert lmpu["timing"] == "date_only"
    assert lmpu["event_date"] == "2026-12-22"

    ebwise_mail = next(n for n in notices if n["message_id"] == "m4")
    assert ebwise_mail["course_id"] == "outlook"
    assert ebwise_mail["course_name"] == "MMU eBwise (Outlook)"
    assert ebwise_mail["event_date"] == "2026-12-24"


def test_smart_linkup_matches_course_title_and_lecturer_and_flags_review_candidates():
    discussions = [
        {"course_id": 77, "course_name": "MESF6223-SOFTWARE EVOLUTION", "author": "Dr. Ahmad Faris"},
    ]
    messages = [
        # No course code, but mentions course title -> auto-linked to course 77
        _msg(
            "t1",
            "Software Evolution Online Presentation",
            "Online presentation session on 20 December 2026, 2:00pm - 4:00pm.",
            sender="someone@mmu.edu.my",
        ),
        # No course code or title, but sender is known course lecturer -> auto-linked to course 77
        {
            **_msg(
                "t2",
                "Replacement class next week",
                "Replacement class will be held on 21 December 2026 at 10:00am.",
                sender="ahmad.faris@mmu.edu.my",
            ),
            "sender_name": "Ahmad Faris",
        },
        # Unmatched @mmu.edu.my academic-looking email -> NOT auto-written, surfaced for double-check
        _msg(
            "t3",
            "Important Midterm Update",
            "Midterm test moved to 23 December 2026 at 3:00pm.",
            sender="exam.unit@mmu.edu.my",
        ),
        # Campus club event -> filtered out completely (not even a review candidate)
        _msg(
            "t4",
            "Tech Club Webinar & Demo",
            "Join our online club workshop demo on 25 December 2026 at 8:00pm.",
            sender="club@mmu.edu.my",
        ),
    ]
    notices, review = oc.extract_outlook_notices(
        messages, courses=COURSES, discussions=discussions, now=NOW, return_review=True
    )
    by_id = {n["message_id"]: n for n in notices}
    assert set(by_id) == {"t1", "t2"}
    assert by_id["t1"]["course_id"] == 77 and by_id["t1"]["match_reason"] == "course_title"
    assert by_id["t2"]["course_id"] == 77 and by_id["t2"]["match_reason"] == "lecturer_match"
    assert [r["message_id"] for r in review] == ["t3"]
    assert review[0]["event_date"] == "2026-12-23"


def test_filters_non_academic_results_noise_and_unmatched_mmu_blasts():
    messages = [
        _msg("n1", "Quiz 1 Results Released", "Quiz 1 marks released on 10 December 2026."),
        _msg("n2", "MESF6223 Policy", "No replacement for missed quiz on 10 December 2026."),
        _msg("n3", "Promo Sale", "Exam prep discount ends 10 December 2026.", sender="deals@example.com"),
        _msg("n4", "General greeting", "See you on 10 December 2026.", is_academic=False),
        _msg("n5", "MESF6223 Quiz 3", "Details will be announced soon."),
        _msg("n6", "Campus Club Online Sharing", "Join our online presentation demo on 19 December 2026 at 8pm.", sender="club@mmu.edu.my"),
        _msg("n7", "XYZ9999 Quiz 1", "Unenrolled course Quiz 1 on 19 December 2026.", sender="other@mmu.edu.my"),
    ]
    assert oc.extract_outlook_notices(messages, courses=COURSES, now=NOW) == []


def test_reschedule_email_picks_new_target_date():
    messages = [
        _msg(
            "r1",
            "MESF6223 Quiz 1 Postponed",
            "Quiz 1 originally on 5 December 2026 has been postponed to 14 December 2026 at 3:00pm.",
        )
    ]
    notices = oc.extract_outlook_notices(messages, courses=COURSES, now=NOW)
    assert len(notices) == 1
    assert notices[0]["event_date"] == "2026-12-14"
    assert notices[0]["stable_key"] == "77:quiz-1"


def test_merge_priority_announcement_beats_outlook_beats_syllabus():
    ann = [{
        "discussion_id": 10,
        "course_id": 77,
        "course_name": "MESF6223-SOFTWARE EVOLUTION",
        "category": "assessment",
        "title": "Quiz 1",
        "event_date": "2026-12-10",
        "start_epoch": int(datetime(2026, 12, 10, 14, 0, tzinfo=MYT).timestamp()),
        "end_epoch": int(datetime(2026, 12, 10, 15, 0, tzinfo=MYT).timestamp()),
        "stable_key": "77:quiz-1",
        "slug": "quiz-1",
    }]
    outlook = oc.extract_outlook_notices([
        _msg("o1", "MESF6223 Quiz 1", "Quiz 1 on 11 December 2026 at 2pm."),
        _msg("o2", "MESF6223 Mid-Term Test", "Mid-Term Test on 18 December 2026, 2:00pm - 4:00pm."),
    ], courses=COURSES, now=NOW)
    syllabus = [{
        "discussion_id": None,
        "course_id": 77,
        "course_name": "MESF6223-SOFTWARE EVOLUTION",
        "category": "assessment",
        "source": "syllabus",
        "title": "Mid-Term Test",
        "event_date": "2026-12-19",
        "start_epoch": int(datetime(2026, 12, 19, 8, 0, tzinfo=MYT).timestamp()),
        "end_epoch": int(datetime(2026, 12, 19, 8, 30, tzinfo=MYT).timestamp()),
        "stable_key": "77:midterm",
        "slug": "midterm",
    }]
    merged = sc.merge_notices(ann, syllabus, outlook_notices=outlook)
    by_key = {n["stable_key"]: n for n in merged}
    assert by_key["77:quiz-1"]["event_date"] == "2026-12-10"  # announcement wins over outlook
    assert by_key["77:midterm"]["event_date"] == "2026-12-18"  # outlook wins over syllabus
    assert by_key["77:midterm"]["source"] == "outlook"


def test_build_calendar_plan_renders_outlook_source_and_link():
    notices = oc.extract_outlook_notices([
        _msg("o3", "MESF6223 Lab Test 1", "Lab Test 1 on 16 December 2026, 10:00am - 11:30am.")
    ], courses=COURSES, now=NOW)
    plan_zh = calendar_sync.build_calendar_plan([], notices=notices, now=NOW, lang="zh")
    main_zh = next(e for e in plan_zh if e["kind"] == "notice-assessment")
    assert "来源: Outlook 邮件 — MESF6223 Lab Test 1" in main_zh["description"]
    assert "Outlook 链接: https://outlook.office.com/mail/id/abc" in main_zh["description"]

    plan_en = calendar_sync.build_calendar_plan([], notices=notices, now=NOW, lang="en")
    main_en = next(e for e in plan_en if e["kind"] == "notice-assessment")
    assert "Source: Outlook email — MESF6223 Lab Test 1" in main_en["description"]
    assert "Outlook link: https://outlook.office.com/mail/id/abc" in main_en["description"]


def test_load_outlook_notices_degrades_gracefully_when_disabled_or_missing(monkeypatch):
    monkeypatch.setattr(oc, "is_module_enabled", lambda name: False)
    assert oc.load_outlook_notices("100001", snapshot={"courses": COURSES}, now=NOW) == []

    monkeypatch.setattr(oc, "is_module_enabled", lambda name: True)
    def _missing(*args, **kwargs):
        raise FileNotFoundError("no cache")
    monkeypatch.setattr(oc, "load_outlook_cache", _missing)
    assert oc.load_outlook_notices("100001", snapshot={"courses": COURSES}, now=NOW) == []


def test_calendar_sync_and_ics_export_include_outlook_notices(monkeypatch):
    outlook_notices = oc.extract_outlook_notices([
        _msg("o4", "MESF6223 Replacement Class", "Replacement class on 17 December 2026, 2:00pm - 4:00pm.")
    ], courses=COURSES, now=NOW)
    snapshot = {"synced_at": NOW, "courses": COURSES, "events": [], "paused": False}
    deep = {"synced_at": NOW, "activities": [], "discussions": [], "forums": [], "active_course_ids": [77]}

    monkeypatch.setattr(calendar_sync, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(calendar_sync, "load_pin", lambda: "100001")
    monkeypatch.setattr(calendar_sync, "collect_deadlines", lambda pin, now=None: ([], deep, snapshot))
    monkeypatch.setattr(calendar_sync, "load_syllabus_notices", lambda *a, **k: ([], []))
    monkeypatch.setattr(calendar_sync, "load_outlook_notices", lambda *a, **k: outlook_notices)
    monkeypatch.setattr(calendar_sync, "_existing_for_plan", lambda *a, **k: ({}, False))

    preview = calendar_sync.sync_to_google_calendar(dry_run=True, now=NOW)
    assert preview["outlook_events"] == 1
    assert any(ev["kind"] == "notice-class_change" for ev in preview["events"])

    monkeypatch.setattr(ics_export, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(ics_export, "load_pin", lambda: "100001")
    monkeypatch.setattr(ics_export, "collect_deadlines", lambda pin, now=None: ([], deep, snapshot))
    monkeypatch.setattr(ics_export, "load_syllabus_notices", lambda *a, **k: ([], []))
    monkeypatch.setattr(ics_export, "load_outlook_notices", lambda *a, **k: outlook_notices)

    ics_preview = ics_export.export_ics(scope="deadlines", dry_run=True, now=NOW)
    assert any(ev["kind"] == "notice-class_change" for ev in ics_preview["events"])


def test_class_replacement_multiline_calendar_body_online_and_24h_sender_match():
    from mmu_agent import announcement_parser as ap

    courses = [
        {"id": 16520, "name": "CDS6224-STATISTICAL DATA ANALYSIS"},
        {"id": 16564, "name": "CDS6214-DATA SCIENCE FUNDAMENTALS"},
    ]
    ts = int(datetime(2026, 12, 21, 10, 45, tzinfo=MYT).timestamp())
    discussions = [
        {
            "discussion_id": 98679,
            "course_id": 16564,
            "course_name": "CDS6214-DATA SCIENCE FUNDAMENTALS",
            "forum_name": "Announcements",
            "title": "Week 7 Class Replacement",
            "created_at": ts,
            "modified_at": ts,
            "body_markdown": (
                "The coming Friday, 25th December 2026 is a public holiday.\n"
                "Date: 24th December 2026, Thursday\n"
                "Time: 2:00-4:00pm\n"
                "Venue: [Online Class Meet Link](https://ebwise.mmu.edu.my/mod/page/view.php?id=173411)"
            ),
            "source_url": "https://ebwise.mmu.edu.my/mod/forum/discuss.php?d=98679",
        },
        {
            "discussion_id": 98680,
            "course_id": 16564,
            "course_name": "CDS6214-DATA SCIENCE FUNDAMENTALS",
            "forum_name": "Announcements",
            "title": "Week 7 - TT1L",
            "created_at": ts,
            "modified_at": ts,
            "body_markdown": (
                "Class on 23th December 2026 will be conducted online as announced by MMU as the online T&L day."
            ),
            "source_url": "https://ebwise.mmu.edu.my/mod/forum/discuss.php?d=98680",
        },
        {
            "discussion_id": 98686,
            "course_id": 16520,
            "course_name": "CDS6224-STATISTICAL DATA ANALYSIS",
            "forum_name": "Announcements",
            "title": "Week 7 Teaching Calendar & Announcement",
            "created_at": ts,
            "modified_at": ts,
            "body_markdown": (
                "Monday, 21 December - Lab 6 (Part 1)\n\n"
                "TT1L: 8:00 AM-10:00 AM\n\n"
                "Replacement Lecture 7\n\n"
                "Wednesday, 23 December 2026 at 8:00 PM\n\n"
                "Section: TC1L\n\n"
                "Class mode: Teams. Link :\n\n"
                "[Replacement Class (PH: Christmas) - Lecture 7](https://teams.microsoft.com/meet/490159189467995?p=abc)"
            ),
            "source_url": "https://ebwise.mmu.edu.my/mod/forum/discuss.php?d=98686",
        },
    ]
    from datetime import date
    res = ap.extract_announcement_notices(discussions, week1_monday=date(2026, 11, 9))
    by_disc = {n["discussion_id"]: n for n in res["notices"]}

    assert 98679 in by_disc
    assert by_disc[98679]["event_date"] == "2026-12-24"
    assert by_disc[98679]["timing"] == "timed"

    assert 98680 in by_disc
    assert by_disc[98680]["event_date"] == "2026-12-23"
    assert by_disc[98680]["category"] == "class_change"
    assert by_disc[98680]["timing"] == "date_only"

    assert 98686 in by_disc
    assert by_disc[98686]["event_date"] == "2026-12-23"
    assert by_disc[98686]["timing"] == "timed"
    assert by_disc[98686]["meeting_url"].startswith("https://teams.microsoft.com/")

    # Outlook course group email with term prefix and 24-hour range
    msg = {
        **_msg(
            "grp1",
            "Replacement Class (PH: Christmas) - Lecture 7",
            "没有预览。 周三 2026-12-23 20:00 - 22:00 无冲突 回复",
            sender="2630CDS6224-TC1L@mmu.edu.my",
            received="2026-12-21T10:55:00+08:00",
        ),
        "sender_name": "[2630] CDS6224 - TC1L",
    }
    outlook_notices, review = oc.extract_outlook_notices([msg], courses=courses, now=ts, return_review=True)
    assert len(outlook_notices) == 1
    assert review == []
    assert outlook_notices[0]["course_id"] == 16520
    assert outlook_notices[0]["match_reason"] == "sender_course_code"
    assert outlook_notices[0]["timing"] == "timed"
    start_dt = datetime.fromtimestamp(outlook_notices[0]["start_epoch"], tz=MYT)
    end_dt = datetime.fromtimestamp(outlook_notices[0]["end_epoch"], tz=MYT)
    assert (start_dt.hour, start_dt.minute) == (20, 0)
    assert (end_dt.hour, end_dt.minute) == (22, 0)

    # eBwise-forwarded Outlook email must ignore the Moodle "by ... - Monday, 21 Dec 2026, 10:42 AM" header
    fwd_msg = {
        **_msg(
            "fwd1",
            "UGRD-FCI-CDS6214-2630: Week 7 - TT1L",
            "UGRD-FCI-CDS6214-2630 » Forums » Announcements » Week 7 - TT1L DK Week 7 - TT1L "
            "by Dr. Ku Day Chyi - Monday, 21 December 2026, 10:42 AM Dear students, "
            "Class on 23th December 2026 will be conducted online as announced by MMU as the online T&L day.",
            sender="noreply@ebwise.mmu.edu.my",
            received="2026-12-21T10:58:00+08:00",
        ),
        "sender_name": "Dr. Ku Day Chyi (via eBwise)",
    }
    fwd_notices = oc.extract_outlook_notices([fwd_msg], courses=courses, now=ts)
    assert len(fwd_notices) == 1
    assert fwd_notices[0]["event_date"] == "2026-12-23"
    assert fwd_notices[0]["timing"] == "date_only"

