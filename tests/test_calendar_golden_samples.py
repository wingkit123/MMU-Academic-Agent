"""Golden-sample regression suite and invariants for MMU calendar notice extraction & sync."""
from datetime import date, datetime, timedelta, timezone

from mmu_agent import announcement_parser as ap
from mmu_agent import calendar_sync as cs
from mmu_agent import outlook_calendar as oc
from mmu_agent import syllabus_calendar as sc

MYT = timezone(timedelta(hours=8))
TS = int(datetime(2026, 12, 21, 10, 45, tzinfo=MYT).timestamp())
COURSES = [
    {"id": 16520, "name": "CDS6224-STATISTICAL DATA ANALYSIS"},
    {"id": 16522, "name": "CDS6314-DATA MINING"},
    {"id": 16564, "name": "CDS6214-DATA SCIENCE FUNDAMENTALS"},
]


def _disc(disc_id, course_id, course_name, title, body):
    return {
        "discussion_id": disc_id,
        "course_id": course_id,
        "course_name": course_name,
        "forum_name": "Announcements",
        "title": title,
        "created_at": TS,
        "modified_at": TS,
        "body_markdown": body,
        "source_url": f"https://ebwise.mmu.edu.my/mod/forum/discuss.php?d={disc_id}",
    }


def test_golden_split_date_time_exam_is_timed_not_tba():
    disc = _disc(
        -184176,
        16522,
        "CDS6314-DATA MINING",
        "Mid Term Examination Details",
        (
            "Dear Students,\n\n"
            "Please be informed that the Mid Term Test will be held as the following schedule:\n\n"
            "Date: 22nd December 2026 (Tuesday)\n\n"
            "Time: 8:15 PM - 9:45 PM\n\n"
            "Mode: Physical\n\n"
            "Venue: CNMX1001, CNMX1002, CNMX1003"
        ),
    )
    res = ap.extract_announcement_notices([disc], week1_monday=date(2026, 11, 9))
    assert len(res["notices"]) == 1
    notice = res["notices"][0]
    assert notice["event_date"] == "2026-12-22"
    assert notice["timing"] == "timed"
    start_dt = datetime.fromtimestamp(notice["start_epoch"], tz=MYT)
    end_dt = datetime.fromtimestamp(notice["end_epoch"], tz=MYT)
    assert (start_dt.hour, start_dt.minute) == (20, 15)
    assert (end_dt.hour, end_dt.minute) == (21, 45)
    assert res["unparsed_high_signal"] == []


def test_golden_class_changes_never_silently_dropped():
    discussions = [
        _disc(
            1,
            16564,
            "CDS6214-DATA SCIENCE FUNDAMENTALS",
            "Week 7 Class Replacement",
            (
                "Friday, 25th December 2026 is a public holiday.\n"
                "Date: 24th December 2026, Thursday\n"
                "Time: 2:00-4:00pm\n"
                "Venue: [Online Class Meet Link](https://ebwise.mmu.edu.my/mod/page/view.php?id=173411)"
            ),
        ),
        _disc(
            2,
            16564,
            "CDS6214-DATA SCIENCE FUNDAMENTALS",
            "Week 7 - TT1L",
            "Class on 23th December 2026 will be conducted online as announced by MMU as the online T&L day.",
        ),
        _disc(
            3,
            16520,
            "CDS6224-STATISTICAL DATA ANALYSIS",
            "Week 7 Teaching Calendar & Announcement",
            (
                "Monday, 21 December - Lab 6 (Part 1)\n\n"
                "TT1L: 8:00 AM-10:00 AM\n\n"
                "Replacement Lecture 7\n\n"
                "Wednesday, 23 December 2026 at 8:00 PM\n\n"
                "Section: TC1L\n\n"
                "Class mode: Teams. Link :\n\n"
                "[Replacement Class - Lecture 7](https://teams.microsoft.com/meet/123456)"
            ),
        ),
    ]
    res = ap.extract_announcement_notices(discussions, week1_monday=date(2026, 11, 9))
    by_id = {n["discussion_id"]: n for n in res["notices"]}
    assert set(by_id) == {1, 2, 3}
    assert by_id[1]["event_date"] == "2026-12-24" and by_id[1]["timing"] == "timed"
    assert by_id[2]["event_date"] == "2026-12-23" and by_id[2]["timing"] == "date_only"
    assert by_id[3]["event_date"] == "2026-12-23" and by_id[3]["timing"] == "timed"
    assert by_id[3]["meeting_url"] == "https://teams.microsoft.com/meet/123456"
    assert res["unparsed_high_signal"] == []


def test_invariant_unparsed_high_signal_surfaced_not_silent():
    # Contains both a date and high-signal keywords but structured so existing branches skip it
    # (two distinct dates + non-matching heading) -> must be surfaced in unparsed_high_signal.
    disc = _disc(
        99,
        16522,
        "CDS6314-DATA MINING",
        "Special Notice for Week 7",
        "Note: 23 December 2026 will be conducted online and 26 December 2026 is a holiday.",
    )
    res = ap.extract_announcement_notices([disc], week1_monday=date(2026, 11, 9))
    assert res["notices"] == []
    assert len(res["unparsed_high_signal"]) == 1
    assert res["unparsed_high_signal"][0]["discussion_id"] == 99
    assert res["unparsed_high_signal"][0]["reason"] == "high_signal_unparsed"


def test_invariant_classify_plan_never_downgrades_timed_to_tba():
    planned_tba = {
        "sync_key": "notice:-184176:mid-term-examination-details:20261222",
        "summary": "[MMU 考试/测验] Data Mining - Mid Term Examination Details (时间未公布)",
        "start": "2026-12-22T08:00:00+08:00",
        "end": "2026-12-22T08:30:00+08:00",
        "fingerprint": "new-tba-fp",
    }
    remote_timed = {
        "id": "evt-123",
        "summary": "[MMU 考试/测验] Data Mining - Mid Term Examination Details",
        "start": {"dateTime": "2026-12-22T20:15:00+08:00"},
        "end": {"dateTime": "2026-12-22T21:45:00+08:00"},
    }
    state = {"notice:-184176:mid-term-examination-details:20261222": {"event_id": "evt-123", "fingerprint": "old-timed-fp"}}
    actions = cs.classify_plan([planned_tba], {planned_tba["sync_key"]: remote_timed}, state)
    assert actions == [("skip", planned_tba)]

    # Upgrading TBA -> timed MUST still be allowed ("update").
    planned_timed = {
        **planned_tba,
        "summary": "[MMU 考试/测验] Data Mining - Mid Term Examination Details",
        "start": "2026-12-22T20:15:00+08:00",
        "end": "2026-12-22T21:45:00+08:00",
        "fingerprint": "new-timed-fp",
    }
    remote_tba = {
        "id": "evt-123",
        "summary": "[MMU 考试/测验] Data Mining - Mid Term Examination Details (时间未公布)",
        "start": {"dateTime": "2026-12-22T08:00:00+08:00"},
        "end": {"dateTime": "2026-12-22T08:30:00+08:00"},
    }
    actions_up = cs.classify_plan([planned_timed], {planned_timed["sync_key"]: remote_tba}, state)
    assert actions_up == [("update", planned_timed)]


def test_invariant_ebwise_beats_truncated_outlook_and_syllabus():
    disc = _disc(
        10,
        16564,
        "CDS6214-DATA SCIENCE FUNDAMENTALS",
        "Week 7 Class Replacement",
        "Date: 24th December 2026, Thursday\nTime: 2:00-4:00pm",
    )
    ann_notices = ap.extract_announcement_notices([disc], week1_monday=date(2026, 11, 9))["notices"]
    fwd_msg = {
        "message_id": "fwd-10",
        "subject": "UGRD-FCI-CDS6214-2630: Week 7 Class Replacement",
        "sender_name": "Dr. Lecturer (via eBwise)",
        "sender_email": "noreply@ebwise.mmu.edu.my",
        "received_at": "2026-12-21T10:56:00+08:00",
        "preview": "The coming Friday, 25th December 2026 is a public holiday. Replacement class...",
        "is_academic": True,
    }
    outlook_notices = oc.extract_outlook_notices([fwd_msg], courses=COURSES, discussions=[disc], now=TS)
    assert outlook_notices == []
    merged = sc.merge_notices(ann_notices, [], outlook_notices=outlook_notices)
    assert len(merged) == 1
    assert merged[0]["event_date"] == "2026-12-24"


def test_cob6223_midterm_ignores_timetable_clash_email_deadline():
    disc = _disc(
        98766,
        16572,
        "COB6223-ORGANISATIONAL BEHAVIOUR",
        "Announcement: Mid-Term Test",
        (
            "Dear students,\n\n"
            "Please be informed that the Mid-Term Test will be conducted as follows:\n\n"
            "Date: 28 January 2027 (Thursday)\n"
            "Time: 8:00 PM – 9:15 PM\n"
            "Venue: CNMX1001, CNMX1002 and CNMX1003\n\n"
            "If you have any timetable clashes with the examination, kindly email me by or before 31 December 2026 for further consideration."
        ),
    )
    parsed = ap.extract_announcement_notices([disc], week1_monday=date(2026, 11, 9))
    assert len(parsed["notices"]) == 1
    notice = parsed["notices"][0]
    assert notice["event_date"] == "2027-01-28"
    assert notice["timing"] == "timed"
    assert not notice.get("review_required")
    assert "8:00 PM" in notice["excerpt"]


def test_replacement_test_ignores_past_original_test_date():
    disc = _disc(
        -187123,
        16522,
        "CDS6314-DATA MINING",
        "Replacement Test Schedule",
        (
            "This announcement is for those who could not attend the Mid Term Test which was held on 22nd December 2026. "
            "The replacement test is scheduled as follows:\n"
            "Date: 5th January 2027 (Tuesday)\n"
            "Time: 6:00 PM - 7:30 PM\n"
            "Venue: will confirm later"
        ),
    )
    parsed = ap.extract_announcement_notices([disc], week1_monday=date(2026, 11, 9))
    assert len(parsed["notices"]) == 1
    notice = parsed["notices"][0]
    assert notice["event_date"] == "2027-01-05"
    assert notice["timing"] == "timed"
    assert not notice.get("review_required")
    assert "6:00 PM" in notice["excerpt"]


def test_replacement_test_same_line_keeps_future_date_after_past_reference():
    disc = _disc(
        -187124,
        16522,
        "CDS6314-DATA MINING",
        "Replacement Test Schedule",
        (
            "For those who missed the Mid Term Test which was held on 22nd December 2026, "
            "the replacement test will be conducted on 5th January 2027."
        ),
    )
    parsed = ap.extract_announcement_notices([disc], week1_monday=date(2026, 11, 9))
    assert len(parsed["notices"]) == 1
    assert parsed["notices"][0]["event_date"] == "2027-01-05"
    assert not parsed["notices"][0].get("review_required")
