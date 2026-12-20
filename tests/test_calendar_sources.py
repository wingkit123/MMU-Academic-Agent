"""Announcement + syllabus calendar sources: timing kinds, corrections, section filtering, all-day export."""
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from mmu_agent import announcement_parser as ap
from mmu_agent import calendar_sync, ics_export, syllabus_calendar as sc

MYT = timezone(timedelta(hours=8))
WK1 = date(2026, 11, 9)  # synthetic trimester Week 1 Monday


def _post(disc_id, title, body, posted, course="MESF6223-SYNTHETIC COURSE", course_id=77):
    return {"discussion_id": disc_id, "course_id": course_id, "course_name": course, "forum_name": "Announcements",
            "title": title, "body_markdown": body, "created_at": int(posted.timestamp()),
            "source_url": f"https://ebwise.mmu.edu.my/mod/forum/discuss.php?d={disc_id}"}


def _notices(posts, sections=None):
    return ap.extract_announcement_notices(posts, week1_monday=WK1, config={}, sections=sections or {})


def test_timing_kinds_timed_date_only_week_and_undated():
    posted = datetime(2026, 11, 20, 9, 0, tzinfo=MYT)
    out = _notices([
        _post(1, "Quiz 1", "Quiz 1 will be held on 5 December 2026, 2:00pm - 3:00pm.", posted),
        _post(2, "Test 2", "Test 2 is on 12 December 2026.", posted),
        _post(3, "Lab Test", "Week: Week 9", posted),
        _post(4, "Presentation", "Details will be announced later.", posted),
    ])
    timing = {n["title"].split(" (")[0]: n["timing"] for n in out["notices"]}
    assert timing["Quiz 1 will be held"] == "timed"
    assert timing["Test 2 is"] == "date_only"
    assert any(n["timing"] == "week" and n["week_num"] == 9 for n in out["notices"])
    assert [u["title"] for u in out["undated"]] == ["Presentation"]


def test_multiline_date_and_time_assessment_block():
    posted = datetime(2026, 12, 10, 9, 0, tzinfo=MYT)
    body = (
        "Dear Students,\n\n"
        "Please be informed that the Mid Term Test will be held as the following schedule:\n\n"
        "Date: 22nd December 2026 (Tuesday)\n\n"
        "Time: 8:15 PM - 9:45 PM\n\n"
        "Mode: Physical\n\n"
        "Venue: CNMX1001, CNMX1002, CNMX1003\n\n"
        "Coverage: Lecture 1 to Lecture 4"
    )
    out = _notices([_post(-184176, "Mid Term Examination Details", body, posted, course="CDS6314-DATA MINING")])
    assert len(out["notices"]) == 1
    notice = out["notices"][0]
    assert notice["event_date"] == "2026-12-22"
    assert notice["timing"] == "timed"
    start = datetime.fromtimestamp(notice["start_epoch"], tz=MYT)
    end = datetime.fromtimestamp(notice["end_epoch"], tz=MYT)
    assert (start.hour, start.minute) == (20, 15)
    assert (end.hour, end.minute) == (21, 45)
    assert "Time: 8:15 PM - 9:45 PM" in notice["excerpt"]
    assert "Mode: Physical" in notice["excerpt"]
    assert "Venue: CNMX1001, CNMX1002, CNMX1003" in notice["excerpt"]
    assert "Coverage:" not in notice["excerpt"]


def test_multiline_time_does_not_bleed_across_assessments():
    posted = datetime(2026, 11, 20, 9, 0, tzinfo=MYT)
    body = (
        "Quiz 1 on 10 December 2026\n\n"
        "Quiz 2 on 20 December 2026\n"
        "Time: 2:00 PM - 3:00 PM\n\n"
        "Test 1\n"
        "Date: 22 December 2026\n"
        "Test 2\n"
        "Date: 25 December 2026\n"
        "Time: 4:00 PM - 5:00 PM"
    )
    out = _notices([_post(99, "Test Schedule", body, posted)])
    by_date = {n["event_date"]: n for n in out["notices"]}
    assert by_date["2026-12-10"]["timing"] == "date_only"
    assert by_date["2026-12-20"]["timing"] == "timed"
    assert datetime.fromtimestamp(by_date["2026-12-20"]["start_epoch"], tz=MYT).hour == 14
    assert by_date["2026-12-22"]["timing"] == "date_only"
    assert by_date["2026-12-25"]["timing"] == "timed"
    assert datetime.fromtimestamp(by_date["2026-12-25"]["start_epoch"], tz=MYT).hour == 16


def test_multiline_time_after_mode_and_venue_is_merged():
    posted = datetime(2026, 11, 20, 9, 0, tzinfo=MYT)
    body = (
        "Midterm Exam\n"
        "- Date: 22 December 2026\n"
        "- Mode: Physical\n"
        "- Venue: AR1001\n"
        "- Time: 9:00 AM - 11:00 AM\n"
    )
    out = _notices([_post(100, "Midterm Exam", body, posted)])
    assert len(out["notices"]) == 1
    notice = out["notices"][0]
    assert notice["timing"] == "timed"
    start = datetime.fromtimestamp(notice["start_epoch"], tz=MYT)
    end = datetime.fromtimestamp(notice["end_epoch"], tz=MYT)
    assert (start.hour, start.minute) == (9, 0)
    assert (end.hour, end.minute) == (11, 0)


def test_newer_announcement_corrects_the_same_assessment_in_place():
    old = _post(10, "Quiz 1", "Quiz 1 will be on 5 December 2026 at 2pm.", datetime(2026, 11, 20, tzinfo=MYT))
    new = _post(11, "Quiz 1 postponed", "Quiz 1 originally on 5 December 2026 is postponed to 12 December 2026 at 2pm.",
                datetime(2026, 11, 28, tzinfo=MYT))
    notices = _notices([old, new])["notices"]
    quiz = [n for n in notices if ap.canonical_assessment(n["title"]) == "quiz-1"]
    assert len(quiz) == 1 and quiz[0]["event_date"] == "2026-12-12"
    assert quiz[0]["stable_key"] == "77:quiz-1" and quiz[0]["supersedes"] == [10]
    plan = calendar_sync.build_calendar_plan([], notices=notices, now=int(datetime(2026, 11, 29, tzinfo=MYT).timestamp()))
    main = [e for e in plan if e["kind"] == "notice-assessment"]
    assert main[0]["sync_key"] == "notice:77:quiz-1"
    assert "notice:10:" in " ".join(main[0]["legacy_keys"])


def test_distinct_unnumbered_and_section_assessments_are_not_collapsed():
    notices = [
        {"category": "assessment", "course_id": 1, "title": "Quiz", "event_date": "2026-12-03", "posted_at": 1},
        {"category": "assessment", "course_id": 1, "title": "Quiz", "event_date": "2026-12-10", "posted_at": 2},
        {"category": "assessment", "course_id": 1, "title": "TC1L Quiz 1", "posted_at": 3},
        {"category": "assessment", "course_id": 1, "title": "TC2L Quiz 1", "posted_at": 4},
    ]
    result = ap.resolve_corrections(notices)
    assert len(result) == 4 and all(n["review_required"] for n in result)


def test_ambiguous_multiple_corrections_require_review():
    notices = [{"category": "assessment", "course_id": 1, "title": "Quiz 1", "posted_at": i,
                "source_title": "Quiz 1 postponed" if i == 3 else "Quiz 1"} for i in (1, 2, 3)]
    result = ap.resolve_corrections(notices)
    assert len(result) == 3 and all(n["review_required"] for n in result)


def test_ambiguous_reschedule_date_is_reported_for_review():
    post = _post(7, "Quiz 1 postponed", "Quiz 1 on 3 December 2026 is postponed. The date is 4 December 2026.",
                 datetime(2026, 11, 25, tzinfo=MYT))
    result = _notices([post])
    assert not result["notices"]
    assert result["undated"][0]["reason"] == "ambiguous_reschedule"


def test_results_lines_do_not_become_assessments():
    out = _notices([_post(5, "Quiz 1 results", "Quiz 1 marks will be released on 20 December 2026.",
                          datetime(2026, 12, 1, tzinfo=MYT))])
    assert out["notices"] == [] and out["undated"] == []


def test_line_level_section_filter():
    body = "TC1L: Quiz 2 on 3 December 2026 at 10am\nTC2L: Quiz 2 on 4 December 2026 at 10am"
    out = _notices([_post(6, "Quiz 2 schedule", body, datetime(2026, 11, 25, tzinfo=MYT))],
                   sections={"MESF6223": {"TC2L"}})
    assert [n["event_date"] for n in out["notices"]] == ["2026-12-04"]


def test_section_heading_applies_to_following_assessment_lines():
    body = "TC1L:\nQuiz 1 on 3 December 2026 at 10am\nTC2L:\nQuiz 1 on 4 December 2026 at 10am"
    out = _notices([_post(6, "Quiz 1 schedule", body, datetime(2026, 11, 25, tzinfo=MYT))],
                   sections={"MESF6223": {"TC2L"}})
    assert [n["event_date"] for n in out["notices"]] == ["2026-12-04"]


@pytest.mark.parametrize("label,canonical", [
    ("Quiz 1", "quiz-1"), ("QUIZ #2", "quiz-2"), ("Mid-Term Test", "midterm"), ("Midterm Exam", "midterm"),
    ("Final Examination", "final-exam"), ("Lab Test 1", "lab-test-1"), ("Lab exercise", "lab-exercise"), ("Test II", "test-2"), ("Announcement", None),
])
def test_canonical_assessment(label, canonical):
    assert ap.canonical_assessment(label) == canonical


SYLLABUS = """MESF6223 SYNTHETIC COURSE TEACHING PLAN
Assessment Breakdown
Quiz 1 10% Week 4
Mid-Term Test (20%) Week 7
Assignment 1
15%
Week 9 - 10
Test 2 12 December 2026 2:00pm - 4:00pm 15%
Lab Test 18/12/2026 10%
Final Examination 40%
Week 4: Quiz 1
"""


def test_parse_syllabus_rows_and_split_cells():
    rows = {r["canonical"]: r for r in sc.parse_syllabus_text(SYLLABUS, ref_date=date(2026, 11, 1))}
    assert rows["quiz-1"]["timing"] == "week" and rows["quiz-1"]["week"] == 4 and rows["quiz-1"]["weight"] == "10%"
    assert rows["midterm"]["week"] == 7 and rows["midterm"]["weight"] == "20%"
    assert rows["assignment-1"]["week"] == 9 and rows["assignment-1"]["week_end"] == 10 and rows["assignment-1"]["weight"] == "15%"
    assert rows["test-2"]["timing"] == "timed" and rows["test-2"]["start"] == "14:00"
    assert rows["lab-test"]["timing"] == "date_only" and rows["lab-test"]["event_date"] == "2026-12-18"
    assert rows["final-exam"]["timing"] == "undated"


def test_syllabus_notices_week_mapping_and_announcement_override():
    rows = sc.parse_syllabus_text(SYLLABUS, ref_date=date(2026, 11, 1))
    notices, undated = sc.rows_to_notices("MESF6223", rows, course_id=77, course_name="MESF6223-SYNTHETIC",
                                          week1_monday=WK1, config={}, imported_at=1)
    quiz = next(n for n in notices if n["stable_key"] == "77:quiz-1")
    assert quiz["event_date"] == "2026-11-30" and quiz["timing"] == "week"
    assert [u["title"] for u in undated] == ["Final Examination"]
    announced = _notices([_post(20, "Quiz 1", "Quiz 1 on 2 December 2026 at 9am.", datetime(2026, 11, 25, tzinfo=MYT))])["notices"]
    merged = sc.merge_notices(announced, notices)
    quiz_events = [n for n in merged if ap.canonical_assessment(n["title"]) == "quiz-1"]
    assert len(quiz_events) == 1 and quiz_events[0].get("source") != "syllabus"
    no_week1, undated2 = sc.rows_to_notices("MESF6223", rows, course_id=77, course_name="X", week1_monday=None, config={})
    assert any(u["reason"] == "week1_unknown" for u in undated2)


def test_ics_all_day_for_date_only_and_week_events():
    rows = sc.parse_syllabus_text(SYLLABUS, ref_date=date(2026, 11, 1))
    notices, _ = sc.rows_to_notices("MESF6223", rows, course_id=77, course_name="MESF6223-SYNTHETIC",
                                    week1_monday=WK1, config={}, imported_at=1)
    plan = calendar_sync.build_calendar_plan([], notices=notices, now=int(datetime(2026, 11, 20, tzinfo=MYT).timestamp()))
    text = ics_export.render_ics(plan, now=0)
    assert "DTSTART;VALUE=DATE:20261218" in text and "DTEND;VALUE=DATE:20261219" in text   # date only
    assert "DTSTART;VALUE=DATE:20261130" in text and "DTEND;VALUE=DATE:20261205" in text   # Week 4 Mon-Fri
    assert "DTSTART:20261212T060000Z" in text                                                # timed, 14:00 MYT


def test_syllabus_store_roundtrip_is_encrypted_and_account_bound(monkeypatch):
    from mmu_agent import snapshot_store
    monkeypatch.setattr(snapshot_store, "_read_snapshot", lambda account: {"paused": False})
    rows = sc.parse_syllabus_text(SYLLABUS, ref_date=date(2026, 11, 1))
    sc.save_store("42", {"MESF6223": {"imported_at": 1, "sha256": "a" * 64, "rows": rows}})
    path = snapshot_store._private_directory() / "syllabus-v1.bin"
    assert b"Quiz" not in path.read_bytes()
    assert sc.load_store("42")["MESF6223"]["rows"] == json.loads(json.dumps(rows))
    with pytest.raises(ValueError, match="syllabus_cache_invalid"):
        sc.load_store("43")


def test_set_week1_snaps_to_monday():
    result = sc.set_week1("2026-11-11")
    assert result["week1_monday"] == "2026-11-09" and result["adjusted_to_monday"] is True
    assert ap.load_calendar_config()["week1_monday"] == "2026-11-09"


def test_legacy_key_event_is_reused_and_rekeyed(monkeypatch, tmp_path):
    """Upgrading from per-announcement keys must update the existing event, not add a duplicate."""
    monkeypatch.setattr(calendar_sync, "_state_path", lambda: tmp_path / "state.json")
    plan = [{"sync_key": "notice:77:quiz-1", "legacy_keys": ["notice:10:quiz-1:20261205"], "fingerprint": "f"}]
    monkeypatch.setattr(calendar_sync, "_fetch_existing_mmu_events",
                        lambda cal: calendar_sync._ExistingEvents({"notice:10:quiz-1:20261205": {"id": "evt1"}}))
    existing, _ = calendar_sync._existing_for_plan("primary", plan, {})
    assert existing["notice:77:quiz-1"]["id"] == "evt1"
    assert calendar_sync.classify_plan(plan, existing, {})[0][0] == "update"
