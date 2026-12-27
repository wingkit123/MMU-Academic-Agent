import io
import json

from mmu_agent import calendar_sync, cli_human, ego_runtime


def _render(action, payload):
    out = io.StringIO()
    stream = cli_human._JsonToText(out, action)
    stream.write("Progress line\n")
    stream.write(json.dumps(payload, ensure_ascii=True) + "\n")
    stream.finish()
    return out.getvalue()


def test_teams_result_is_plain_text():
    text = _render("teams-sync", {"status": "ok", "browser_backend": "cdp", "items_count": 6,
                                  "new_academic_count": 3, "teams_scanned": ["[2630] CDS6224 - TC1L"]})
    assert "Progress line" in text
    assert "Teams synced: 6 posts, 3 new course updates." in text
    assert "{" not in text and "browser_backend" not in text


def test_calendar_result_lists_changes_without_ids():
    text = _render("calendar-sync", {
        "status": "ok", "created_count": 1, "updated_count": 0, "skipped_count": 27,
        "created": [{"sync_key": "due:x", "event_id": "abc123", "summary": "[MMU DUE] Data Mining - Task"}],
        "skipped": [{"sync_key": "due:y", "event_id": "def456", "summary": "old"}],
    })
    assert "Google Calendar updated: 1 new, 0 changed, 27 unchanged." in text
    assert "[MMU DUE] Data Mining - Task" in text
    assert "abc123" not in text and "due:x" not in text and "{" not in text


def test_error_shows_message_and_next_step():
    text = _render("calendar-sync", {"status": "blocked", "error": "calendar_write_blocked",
                                     "reason": "ambiguous_correction", "hint": "Review the announcements."})
    assert "Google Calendar failed: ambiguous correction" in text
    assert "Next: Review the announcements." in text
    assert "{" not in text


def test_schedule_run_shows_steps_even_when_failed():
    text = _render("schedule", {
        "status": "failed", "steps": [
            {"step": "outlook-sync", "status": "ok"},
            {"step": "calendar-write", "status": "error", "error": "gcalendar_auth_required",
             "events_may_exist_in_calendar": True},
        ], "hint": "Review the calendar.",
    })
    assert "outlook sync: ok" in text
    assert "calendar write: error" in text
    assert "gcalendar auth required" in text
    assert "check Google Calendar" in text
    assert "Next: Review the calendar." in text
    assert "{" not in text


def test_generic_output_hides_json_and_formats_times():
    text = _render("outlook-sync", {"status": "ok", "synced_at": 1797442460, "items_count": 4,
                                    "folders": ["Inbox"], "items": [{"a": 1}]})
    assert text.startswith("Progress line\nOutlook sync: done.")
    assert "Items: 4" in text and "Folders: Inbox" in text
    assert "1797442460" not in text and "{" not in text


def test_prompt_without_newline_is_shown_on_flush():
    out = io.StringIO()
    stream = cli_human._JsonToText(out, "calendar-sync")
    stream.write("Write these to Google Calendar? [y/N] ")
    stream.flush()
    assert out.getvalue() == "Write these to Google Calendar? [y/N] "


def _preview(create=0, update=0, skip=28, comp_status="ok", error=None):
    comp = {"status": comp_status, "would_create": create, "would_update": update, "would_skip": skip}
    if error:
        comp = {"status": "unavailable", "error": error}
    events = [{"action": "create", "start": "2026-12-20T23:29:00+08:00", "summary": "[MMU DUE] A"}] * create
    return {"status": "dry_run", "remote_comparison": comp, "events": events, "write_gate": {"status": "open"}}


def test_no_changes_means_no_write_question(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("MMU_CALENDAR_AUTO_ANSWER", raising=False)
    calls, prompts = [], []
    monkeypatch.setattr(calendar_sync, "sync_to_google_calendar",
                        lambda *, calendar_id="primary", dry_run=False, now=None: calls.append(dry_run) or _preview())
    monkeypatch.setattr("builtins.input", lambda p="": prompts.append(p) or "n")
    res = calendar_sync._interactive_calendar_sync("primary")
    assert res["status"] == "up_to_date" and res["writes_performed"] == 0
    assert calls == [True]
    assert not any("Write these" in p for p in prompts)


def test_not_connected_connects_then_continues(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("MMU_CALENDAR_AUTO_ANSWER", "n")
    previews = iter([_preview(error="gcalendar_auth_required"), _preview(create=1, skip=0)])
    calls, connected = [], []

    def fake_sync(*, calendar_id="primary", dry_run=False, now=None, expected_preview_hash=None):
        calls.append(dry_run)
        return next(previews) if dry_run else {"status": "ok", "created_count": 1, "updated_count": 0, "skipped_count": 0}

    from mmu_agent import gcal_auth
    monkeypatch.setattr(calendar_sync, "sync_to_google_calendar", fake_sync)
    monkeypatch.setattr(gcal_auth, "connect", lambda path=None, *, interactive=False: connected.append(interactive))
    monkeypatch.setattr("builtins.input", lambda p="": "y")
    res = calendar_sync._interactive_calendar_sync("primary")
    assert connected == [True]
    assert calls == [True, True, False]
    assert res["status"] == "ok" and "auto_write_authorized" not in res
    assert ego_runtime.load_user_preferences()["calendar"]["auto_write_authorized"] is False


def test_setup_answer_skips_second_auto_write_question(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("MMU_CALENDAR_AUTO_ANSWER", "y")
    prompts = []

    def fake_sync(*, calendar_id="primary", dry_run=False, now=None, expected_preview_hash=None):
        return _preview(update=1, skip=0) if dry_run else {"status": "ok", "created_count": 0, "updated_count": 1, "skipped_count": 0}

    monkeypatch.setattr(calendar_sync, "sync_to_google_calendar", fake_sync)
    monkeypatch.setattr("builtins.input", lambda p="": prompts.append(p) or "y")
    res = calendar_sync._interactive_calendar_sync("primary")
    assert res["auto_write_authorized"] is True
    assert len(prompts) == 1 and "Write these" in prompts[0]
