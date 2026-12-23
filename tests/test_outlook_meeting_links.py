import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from mmu_agent import calendar_sync, outlook_calendar, outlook_parser


def test_outlook_hidden_meeting_link_reaches_calendar_plan():
    url = "https://teams.microsoft.com/meet/123456789?p=demo"
    message = {
        "message_id": "synthetic", "subject": "Online class for TT6L - Organisational Behaviour",
        "preview": "Class on 23/12/2026, 12:00–2:00 PM. Meeting-Join | Microsoft Teams",
        "sender_email": "lecturer@mmu.edu.my", "is_academic": True, "meeting_url": url,
    }
    normalized = outlook_parser.normalize_outlook_messages([message])
    now = int(datetime(2026, 12, 1, tzinfo=timezone(timedelta(hours=8))).timestamp())
    notices = outlook_calendar.extract_outlook_notices(
        normalized, courses=[{"id": 1, "name": "COB6223-ORGANISATIONAL BEHAVIOUR"}], now=now
    )
    assert notices[0]["meeting_url"] == url
    event = next(e for e in calendar_sync.build_calendar_plan([], notices=notices, now=now) if e["kind"] == "notice-class_change")
    assert event["location"] == url
    assert url in event["description"]


def test_meeting_url_validation_and_legacy_messages():
    assert outlook_parser.normalize_meeting_url("https://teams.microsoft.com.evil.example/meet/1") is None
    assert outlook_parser.normalize_meeting_url("http://teams.microsoft.com/meet/1") is None
    assert outlook_parser.normalize_meeting_url("https://campus.zoom.us/j/123") == "https://campus.zoom.us/j/123"
    assert "meeting_url" not in outlook_parser.normalize_outlook_messages([{"subject": "Quiz"}])[0]


def test_outlook_meeting_link_browser_cases():
    result = subprocess.run(["node", str(Path(__file__).with_name("outlook_meeting_links_cases.mjs"))],
                            capture_output=True, text=True, check=False, timeout=30)
    assert result.returncode == 0, result.stderr
