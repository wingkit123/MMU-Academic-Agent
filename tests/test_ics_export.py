import json
from datetime import date

import pytest

from mmu_agent import ics_export
from mmu_agent.client import MoodleError


def test_escape_and_fold_rfc5545_multibyte_safe():
    escaped = ics_export.escape_ics_text("Line 1, with; semi\\slash\nLine 2")
    assert escaped == r"Line 1\, with\; semi\\slash\nLine 2"

    long_line = "SUMMARY:" + ("课程提醒-Assignment-" * 10)
    folded = ics_export.fold_ics_line(long_line)
    chunks = folded.split("\r\n")
    assert len(chunks) > 1
    assert len(chunks[0].encode("utf-8")) <= 75
    for cont in chunks[1:]:
        assert cont.startswith(" ")
        assert len(cont.encode("utf-8")) <= 75
    unfolded = chunks[0] + "".join(c[1:] for c in chunks[1:])
    assert unfolded == long_line


def test_render_ics_is_deterministic_and_rfc5545_compliant():
    events = [
        {
            "sync_key": "due:moodle:assign:101",
            "kind": "due",
            "summary": "[MMU DUE] AI - Lab 1, Part; 2",
            "start": "2026-06-10T23:29:00+08:00",
            "end": "2026-06-10T23:59:00+08:00",
            "description": "Course: AI\nDue soon",
            "location": "Online; eBwise",
            "source_url": "https://ebwise.mmu.edu.my/mod/assign/view.php?id=101",
        },
        {
            "sync_key": "class:2610:MON:CST101:Lecture:10:00",
            "kind": "class-recurring",
            "summary": "[MMU 课表] CST101 Algorithms (Lecture)",
            "start": "2026-06-08T10:00:00+08:00",
            "end": "2026-06-08T12:00:00+08:00",
            "rrule": "RRULE:FREQ=WEEKLY;UNTIL=20260915T155959Z",
            "location": "CQAR1001",
            "description": "Weekly lecture",
        },
    ]
    out1 = ics_export.render_ics(events, now=1780000000)
    out2 = ics_export.render_ics(events, now=1780000000)
    assert out1 == out2
    assert "\r\n" in out1
    assert out1.startswith("BEGIN:VCALENDAR\r\n")
    assert out1.endswith("END:VCALENDAR\r\n")
    assert f"UID:{ics_export.deterministic_uid('due:moodle:assign:101')}" in out1
    assert "DTSTART:20260610T152900Z" in out1
    assert "DTEND:20260610T155900Z" in out1
    assert "RRULE:FREQ=WEEKLY;UNTIL=20260915T155959Z" in out1
    assert "RRULE:RRULE:" not in out1
    assert "BEGIN:VALARM" in out1
    assert r"SUMMARY:[MMU DUE] AI - Lab 1\, Part\; 2" in out1


def test_export_ics_merges_deadlines_and_timetable_and_writes_file(monkeypatch, tmp_path):
    monkeypatch.setattr(ics_export, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(ics_export, "load_pin", lambda: "12345")
    sample_items = [
        {
            "source_id": "moodle:assign:55",
            "course_id": 10,
            "course_name": "CST101 - ALGORITHMS",
            "title": "Assignment 1",
            "module": "assign",
            "due_epoch": 1781000000,
            "source_url": "https://ebwise.mmu.edu.my/mod/assign/view.php?id=55",
            "submission_status": None,
            "description": "Submit PDF",
            "attachments": [],
        }
    ]
    sample_deep = {"discussions": [], "activities": [], "forums": []}
    sample_snapshot = {"courses": [{"id": 10, "name": "CST101 - ALGORITHMS"}]}
    sample_clic = {
        "class_schedule": {
            "term": "2610",
            "records": [
                {
                    "course_code": "CST101",
                    "course_component": "Lecture",
                    "day": "Monday",
                    "start_time": "10:00 AM",
                    "room": "CQAR1001",
                    "status": "Enrolled",
                }
            ],
        }
    }
    monkeypatch.setattr(ics_export, "collect_deadlines", lambda pin, now=None: (sample_items, sample_deep, sample_snapshot))
    monkeypatch.setattr(ics_export, "extract_announcement_notices", lambda discussions: {"notices": [], "week1_monday": None})
    monkeypatch.setattr(ics_export, "load_clic_cache", lambda pin, now=None: sample_clic)

    out_file = tmp_path / "mmu.ics"
    result = ics_export.export_ics(
        scope="all",
        output_path=str(out_file),
        term_end_date=date(2026, 9, 1),
        now=1780000000,
    )
    assert result["status"] == "ok"
    assert result["timetable_included"] is True
    assert result["deadlines_events"] >= 1
    assert result["timetable_events"] == 1
    assert out_file.is_file()
    content = out_file.read_text(encoding="utf-8")
    assert "BEGIN:VCALENDAR" in content
    assert "CST101" in content


def test_export_ics_gracefully_skips_missing_clic_for_all_scope(monkeypatch, tmp_path):
    monkeypatch.setattr(ics_export, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(ics_export, "load_pin", lambda: "12345")
    monkeypatch.setattr(
        ics_export,
        "collect_deadlines",
        lambda pin, now=None: ([], {"discussions": []}, {"courses": []}),
    )
    monkeypatch.setattr(ics_export, "extract_announcement_notices", lambda d: {"notices": [], "week1_monday": None})

    def missing_clic(pin, now=None):
        raise FileNotFoundError("no clic")

    monkeypatch.setattr(ics_export, "load_clic_cache", missing_clic)
    res = ics_export.export_ics(scope="all", dry_run=True, now=1780000000)
    assert res["status"] == "dry_run"
    assert res["timetable_included"] is False
    assert res["events_count"] == 0

    with pytest.raises(MoodleError) as exc:
        ics_export.export_ics(scope="timetable", dry_run=True, now=1780000000)
    assert exc.value.code == "clic_cache_unavailable"
