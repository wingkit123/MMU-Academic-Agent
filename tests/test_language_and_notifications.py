"""Review 2026-12-11 #9/#11: optional English calendar text and actionable, clickable notifications."""
import json
from datetime import date

from mmu_agent import announcement_parser, calendar_sync, syllabus_calendar
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLIC = {"class_schedule": {"term": "T", "records": [
    {"day": "Tuesday", "start_time": "10:00AM", "course_code": "CDS6214", "course_component": "Lecture", "room": "AR1"}]},
    "attendance": {"term": "2630"}}


def test_language_defaults_to_chinese_and_can_switch(monkeypatch, tmp_path):
    monkeypatch.setattr(announcement_parser, "runtime_dir", lambda: tmp_path)
    assert calendar_sync.calendar_language() == "zh"
    result = syllabus_calendar.set_language("en")
    assert result["language"] == "en" and "-AcceptTimetable" in result["note"]
    assert json.loads((tmp_path / "academic-calendar.json").read_text(encoding="utf-8"))["language"] == "en"
    assert calendar_sync.calendar_language() == "en"
    assert "note" not in syllabus_calendar.set_language("en")


def test_english_plan_has_no_chinese_and_same_sync_key():
    zh = calendar_sync.build_timetable_plan(CLIC, start_date=date(2026, 12, 8), term_end_date=date(2027, 2, 14), lang="zh")[0]
    en = calendar_sync.build_timetable_plan(CLIC, start_date=date(2026, 12, 8), term_end_date=date(2027, 2, 14), lang="en")[0]
    assert zh["summary"].startswith("[MMU 课表]") and en["summary"].startswith("[MMU Class]")
    assert en["sync_key"] == zh["sync_key"]
    assert not any("一" <= ch <= "鿿" for ch in en["summary"] + en["description"])
    items = [{"due_epoch": 1780000000 + 9 * 86400, "course_name": "CDS6214 - X", "title": "Report", "module": "assign",
              "source_id": "a1", "source_url": "u", "submission_status": "No attempt"}]
    plan = calendar_sync.build_calendar_plan(items, now=1780000000, lang="en")
    assert plan and not any("一" <= ch <= "鿿" for ev in plan for ch in ev["summary"] + ev["description"])


def test_notifications_follow_language_and_name_the_command():
    text = (ROOT / "scripts/scheduled-sync.ps1").read_text(encoding="utf-8-sig")
    assert "academic-calendar.json" in text and "function L(" in text
    assert 'activationType="protocol"' in text  # clicking opens scheduled-sync.log
    assert text.count(".\\mmu.cmd calendar-sync -Preview") >= 4  # blocked + incomplete, zh and en
    assert "请运行预览并检查原因" not in text
