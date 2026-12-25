import time

from mmu_agent import clic_parser, clic_sync, server, snapshot_backend
from mmu_agent.snapshot_codec import empty_snapshot


def test_clic_session_expired_detection():
    assert clic_parser.is_clic_session_expired("https://clic.mmu.edu.my/psp/csprd/EMPLOYEE/SA/?cmd=expire", "")
    assert clic_parser.is_clic_session_expired("https://clic.mmu.edu.my/psc/csprd/", "Your session has expired.")
    assert not clic_parser.is_clic_session_expired(clic_parser.CLIC_URLS["attendance"], "My Class Attendance")


def test_parse_attendance_and_barring_risk():
    headers = [
        "Class Number",
        "Subject Area",
        "Subject/Catalogue#",
        "Course Component",
        "Course Description",
        "Lecturer's Barring List",
        "Current Attendance %",
        "Barring Process Attendance %",
        "Last Updated By",
        "Last Updated Date",
    ]
    rows = [
        ["3725", "Subject AreaC", "Subject/Catalogue#DS6214", "Course ComponentLecture", "Course DescriptionDATA SCIENCE FUNDAMENTALS", "Lecturer's Barring List", "Current Attendance %100.000", "Barring Process Attendance %0.000", "Last Updated By", "Last Updated Date"],
        ["3728", "C", "DS6224", "Tutorial", "STATISTICAL DATA ANALYSIS", "", "75.000", "0.000", "", ""],
    ]
    parsed = clic_parser.parse_attendance(headers, rows, body_text="Term2630 Trimester Oct/Nov 2026 Enrolled Classes")
    assert parsed["status"] == "available"
    assert parsed["term"] == "2630 - Trimester Oct/Nov 2026"
    assert parsed["at_risk_count"] == 1
    assert parsed["records"][0]["course_code"] == "CDS6214"
    assert parsed["records"][0]["at_risk"] is False
    assert parsed["records"][1]["course_code"] == "CDS6224"
    assert parsed["records"][1]["current_attendance_pct"] == 75.0
    assert parsed["records"][1]["at_risk"] is True


def test_parse_class_schedule_slots():
    body = (
        "Class Schedule Trimester Oct/Nov 2026 Undergraduate "
        "Tuesday December 8 "
        "10:00AM C DS6214 Tutorial Room: CQAR2006-FCI CISCO IP C.I. C1 Status: Enrolled "
        "12:00PM C OB6223 Lecture Room: CQCR2001-FCI Classroom Status: Enrolled "
        "Wednesday December 9 "
        "10:00AM C DS6314 Tutorial Room: CQAR3002-FCI Computing Lab Status: Enrolled"
    )
    parsed = clic_parser.parse_class_schedule(body)
    assert parsed["status"] == "available"
    assert parsed["term"] == "Trimester Oct/Nov 2026"
    assert len(parsed["records"]) == 3
    assert parsed["records"][0]["day"] == "Tuesday"
    assert parsed["records"][0]["course_code"] == "CDS6214"
    assert parsed["records"][0]["room"] == "CQAR2006-FCI CISCO IP C.I. C1"
    assert parsed["records"][2]["day"] == "Wednesday"
    assert parsed["records"][2]["course_code"] == "CDS6314"


def test_parse_exam_timetable_not_viewable_and_available():
    not_open = clic_parser.parse_exam_timetable(
        [], [], body_text="My Exam Timetable Your Exam Timetable is not viewable at this time."
    )
    assert not_open["status"] == "not_viewable"
    assert not_open["records"] == []

    opened = clic_parser.parse_exam_timetable(
        ["Course", "Date", "Time", "Venue"],
        [["CDS6214", "2027-02-20", "09:00 AM", "Exam Hall A"]],
        body_text="Term2630 Trimester Oct/Nov 2026 My Exam Timetable",
    )
    assert opened["status"] == "available"
    assert len(opened["records"]) == 1
    assert opened["records"][0]["venue"] == "Exam Hall A"


def test_mcp_clic_tools_mock_and_snapshot(monkeypatch):
    monkeypatch.delenv("MMU_BACKEND", raising=False)
    monkeypatch.delenv("MMU_ALLOW_REAL_DATA", raising=False)
    monkeypatch.delenv("MMU_ALLOW_MCP_LIVE_OUTPUT", raising=False)
    monkeypatch.delenv("MMU_ALLOW_LOCAL_SNAPSHOT_MCP", raising=False)

    assert server.get_class_schedule()["synthetic"] is True
    assert server.get_attendance()["synthetic"] is True
    assert server.get_exam_timetable()["status"] == "not_viewable"

    monkeypatch.setenv("MMU_BACKEND", "snapshot")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "yes")
    monkeypatch.setenv("MMU_ALLOW_LOCAL_SNAPSHOT_MCP", "yes")
    now = int(time.time())
    snap = empty_snapshot("42", attempted_at=now)
    snap.update(
        version=3,
        synced_at=now - 30,
        last_error=None,
        changes={"baseline_at": now - 1860, "observed_at": now - 30, "items": []},
        coverage={"courses": "moodle_timeline_all_exhausted", "events": "moodle_action_events_window_only", "assignments": "visible_course_module_metadata_only", "materials": "visible_course_module_metadata_only", "announcements": "unsupported", "documents": "not_downloaded"},
        window={"from": now - 60, "to": now + 86400},
    )
    clic_payload = {
        "version": 1,
        "account_id": "42",
        "synced_at": now - 15,
        "class_schedule": {"status": "available", "term": "2630", "records": [{"course_code": "CDS6214"}]},
        "attendance": {"status": "available", "term": "2630", "at_risk_count": 0, "records": [{"course_code": "CDS6214", "current_attendance_pct": 100.0}]},
        "exam_timetable": {"status": "not_viewable", "term": "2630", "records": []},
    }
    monkeypatch.setattr(snapshot_backend, "load_pin", lambda: "42")
    monkeypatch.setattr(snapshot_backend, "_read_snapshot", lambda pin: snap)
    monkeypatch.setattr(snapshot_backend, "load_clic_cache", lambda pin: clic_payload)

    assert server.get_class_schedule()["records"][0]["course_code"] == "CDS6214"
    assert server.get_attendance()["records"][0]["current_attendance_pct"] == 100.0
    assert server.get_exam_timetable()["status"] == "not_viewable"


def test_sync_clic_fails_closed_on_expired_session(monkeypatch):
    monkeypatch.setenv("MMU_BACKEND", "snapshot")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("MMU_CLIC_FORCE_BROWSER", "1")
    monkeypatch.setattr(clic_sync, "load_pin", lambda: "42")
    monkeypatch.setattr(clic_sync, "_run_ego_clic", lambda **kwargs: {"status": "session_expired"})
    try:
        clic_sync.sync_clic(dry_run=True)
        raise AssertionError("expected MoodleError")
    except Exception as exc:
        assert getattr(exc, "code", None) == "clic_session_expired"
