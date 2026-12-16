"""Review 2026-12-11 #9/#11: optional English calendar text and actionable, clickable notifications."""
import json
from datetime import date

from mmu_agent import announcement_parser, calendar_sync, syllabus_calendar
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLIC = {"class_schedule": {"term": "T", "records": [
    {"day": "Tuesday", "start_time": "10:00AM", "course_code": "CDS6214", "course_component": "Lecture", "room": "AR1"}]},
    "attendance": {"term": "2630"}}


def test_language_follows_windows_until_chosen_and_can_switch(monkeypatch, tmp_path):
    monkeypatch.setattr(announcement_parser, "runtime_dir", lambda: tmp_path)
    monkeypatch.setattr(calendar_sync, "runtime_dir", lambda: tmp_path)
    monkeypatch.setattr(calendar_sync, "system_language", lambda: "en")
    assert calendar_sync.calendar_language() == "en"
    monkeypatch.setattr(calendar_sync, "system_language", lambda: "zh")
    assert calendar_sync.calendar_language() == "zh"
    result = syllabus_calendar.set_language("en")
    assert result["language"] == "en" and "-AcceptTimetable" in result["note"]
    assert json.loads((tmp_path / "academic-calendar.json").read_text(encoding="utf-8"))["language"] == "en"
    assert calendar_sync.calendar_language() == "en"
    assert "note" not in syllabus_calendar.set_language("en")


def test_existing_calendar_users_keep_chinese_when_unset(monkeypatch, tmp_path):
    monkeypatch.setattr(announcement_parser, "runtime_dir", lambda: tmp_path)
    monkeypatch.setattr(calendar_sync, "runtime_dir", lambda: tmp_path)
    monkeypatch.setattr(calendar_sync, "system_language", lambda: "en")
    (tmp_path / "calendar-sync-state.json").write_text("{}", encoding="utf-8")
    assert calendar_sync.calendar_language() == "zh"


def test_system_language_reads_windows_display_language():
    from conftest import REAL_SYSTEM_LANGUAGE
    assert REAL_SYSTEM_LANGUAGE() in {"zh", "en"}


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
    assert text.count(".\\mmu.cmd calendar-sync") >= 4  # blocked + incomplete, zh and en
    assert "calendar-sync -Preview" not in text  # one command; it lists changes and asks itself
    assert "请运行预览并检查原因" not in text


def test_toast_xml_without_delivery(tmp_path):
    import subprocess
    import xml.etree.ElementTree as ET

    source = (ROOT / "scripts/scheduled-sync.ps1").read_text(encoding="utf-8-sig")
    functions = source[source.index("function L("):source.index("function Send-WindowsToast")]
    runner = tmp_path / "xml.ps1"
    runner.write_text(functions + r"""
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$logPath = 'C:\MMU & local\scheduled-sync.log'
foreach ($notifyLang in 'zh','en') {
  foreach ($action in 'open-ebwise','start-browser','open-outlook','open-log') {
    Build-ToastXml "title & <ok>" "body > test" $action $true
  }
  Build-ToastXml "fallback" "message" 'open-ebwise' $false
}
""", encoding="utf-8-sig")
    result = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(runner)],
                            capture_output=True, timeout=15, check=True)
    rows = [ET.fromstring(line) for line in result.stdout.decode().splitlines()]
    assert len(rows) == 10
    for group, login, log in [(rows[:5], "打开专用浏览器登录 eBwise", "查看日志"),
                              (rows[5:], "Open eBwise Login", "View Log")]:
        assert group[0].find(".//text").text == "title & <ok>"
        assert group[0].find(".//action").get("content") == login
        for row, action in zip(group, ("open-ebwise", "start-browser", "open-outlook", "open-log"), strict=False):
            buttons = row.findall(".//action")
            assert len(buttons) == (1 if action == "open-log" else 2)
            assert row.get("launch") == buttons[0].get("arguments") == "mmu-agent://action/" + action
            assert buttons[-1].get("content") == log
        assert group[-1].get("launch").startswith("file:///")
