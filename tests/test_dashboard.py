"""The dashboard uses only synthetic data and an isolated loopback server here."""
import http.client
import queue
import threading
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import pytest

from mmu_agent import dashboard

MYT = timezone(timedelta(hours=8))
NOW = int(datetime(2026, 12, 23, 9, tzinfo=MYT).timestamp())


def test_model_shows_source_freshness_and_unverified_dates():
    clic = {
        "synced_at": NOW, "section_synced_at": {"class_schedule": NOW, "attendance": NOW - 8 * 86400},
        "class_schedule": {"records": [
            {"day": "Wednesday", "date_label": "Wednesday, December 23", "start_time": "10:00AM", "course_code": "ABC1234"},
            {"day": "Wednesday", "date_label": "Wednesday, December 16", "course_code": "OTHER123"},
            {"day": None, "course_code": "UNKNOWN"},
            {"day": "Wednesday", "date_label": "Wednesday, December 23", "course_code": "DROPPED", "status": "Dropped"},
            {"day": "Wednesday", "date_label": "Wednesday, December 23", "course_code": "WAITLIST", "status": "Waitlisted"},
        ]},
        "attendance": {"records": [{"course_code": "ABC1234", "current_attendance_pct": 75, "at_risk": True}]},
    }
    digest = {"deep_synced_at": NOW, "upcoming_deadlines": [
        {"due_local": "2026-12-24 10:00", "title": "Quiz", "module": "quiz"},
        {"due_local": "2026-12-25 10:00", "title": "Action", "module": "event"},
        {"due_local": "2026-99-99 10:00", "title": "Invalid", "module": "assign"},
    ], "upcoming_announcement_notices": [{"event_date": "2026-12-26", "title": "Announcement"}]}
    model = dashboard.build_model(now=NOW, snapshot={"status": "fresh", "synced_at": NOW},
                                  digest=digest, clic=clic, lang="en")
    assert [c["course"] for c in model["classes"]] == ["ABC1234"]
    assert model["unknown_class_days"] == 1
    assert {s["key"]: s["status"] for s in model["sources"]}["attendance"] == "stale"
    assert [i["verified"] for i in model["calendar"]] == [True, False, False]
    assert model["attendance"][0]["at_risk"] is True


def test_class_dates_resolve_across_years_without_guessing_weekly_recurrence():
    reference = int(datetime(2026, 12, 30, 9, tzinfo=MYT).timestamp())
    assert str(dashboard._class_date({"date_label": "Friday, January 1"}, reference)) == "2027-01-01"
    assert dashboard._class_date({"date_label": "Monday, January 1"}, reference) is None
    assert dashboard._class_date({"day": "Friday"}, reference) is None


def test_missing_data_and_untrusted_titles_are_rendered_safely():
    missing = dashboard.build_model(now=NOW, snapshot={"status": "missing"}, digest=None, clic_error="missing")
    page, _ = dashboard.render_page(missing)
    assert "Not synced yet" in page or "尚未同步" in page
    title = '</script><img src=x onerror=alert(1)>'
    digest = {"upcoming_deadlines": [{"due_local": "2026-12-24 10:00", "module": "assign", "title": title,
                                      "source_url": "javascript:alert(1)"}]}
    model = dashboard.build_model(now=NOW, snapshot={"status": "fresh"}, digest=digest, lang="en")
    page, csp = dashboard.render_page(model)
    assert "&lt;/script&gt;" in page and "\\u003c/script\\u003e" in page
    assert "<img src=x" not in page and 'href="javascript:' not in page
    assert "script-src 'sha256-" in csp and "connect-src 'none'" in csp


def test_failed_or_paused_sync_is_not_reported_as_current(monkeypatch):
    from mmu_agent import snapshot_codec, snapshot_store

    state = {"last_successful_sync": NOW, "freshness": "fresh_snapshot", "last_error": "login_required"}
    monkeypatch.setattr(snapshot_store, "_read_snapshot", lambda pin: {})
    monkeypatch.setattr(snapshot_codec, "snapshot_status", lambda *args, **kwargs: state)
    assert dashboard._snapshot_state("42", NOW)["status"] == "failed"
    state["paused"] = True
    assert dashboard._snapshot_state("42", NOW)["status"] == "paused"


def test_dashboard_refuses_to_read_after_account_changes(monkeypatch):
    from mmu_agent import account_identity

    monkeypatch.setattr(account_identity, "load_pin", lambda: "43")
    monkeypatch.setattr(dashboard, "_digest", lambda *args: pytest.fail("cache read before account check"))
    with pytest.raises(dashboard.MoodleError):
        dashboard.collect(pin="42", now=NOW)


def test_server_requires_private_path_and_host():
    addresses, stop = queue.Queue(), threading.Event()
    thread = threading.Thread(target=dashboard.serve, args=(lambda: ("<p>synthetic</p>", "default-src 'none'"),),
                              kwargs={"open_browser": False, "announce": addresses.put, "stop_event": stop}, daemon=True)
    thread.start()
    try:
        address = urlsplit(addresses.get(timeout=5))
        conn = http.client.HTTPConnection(address.hostname, address.port, timeout=3)
        conn.request("GET", address.path)
        response = conn.getresponse()
        assert response.status == 200 and response.read() == b"<p>synthetic</p>"
        assert response.getheader("Cache-Control") == "no-store, max-age=0"
        conn.close()
        for path, headers, status in (("/", {}, 404), (address.path, {"Host": "evil.example"}, 400),
                                      (address.path, {"Sec-Fetch-Site": "cross-site"}, 403)):
            conn = http.client.HTTPConnection(address.hostname, address.port, timeout=3)
            conn.request("GET", path, headers=headers)
            response = conn.getresponse()
            assert response.status == status
            response.read()
            conn.close()
    finally:
        stop.set()
        thread.join(timeout=3)
    assert not thread.is_alive()
