import json

import pytest

from mmu_agent import outlook_parser, outlook_store, outlook_sync, server, snapshot_store
from mmu_agent.client import MoodleError


def test_outlook_parser_normalizes_sanitizes_and_classifies_academic():
    raw = [
        {
            "message_id": "conv-1",
            "subject": "CDS1014 Quiz 2 Replacement\x00 Notice",
            "sender_name": "Dr. Lee",
            "sender_email": "lee@mmu.edu.my",
            "received_at": "2026-12-08T10:15:00+08:00",
            "is_read": False,
            "folder": "Inbox",
            "preview": "\ue1bb Please note\u034f quiz moved to Friday.",
            "web_link": "https://outlook.office.com/mail/inbox/id/conv-1",
        },
        {
            "message_id": "conv-2",
            "subject": "Weekend Sale",
            "sender_name": "Promo",
            "sender_email": "promo@shop.example",
            "received_at": "2026-12-07T08:00:00+08:00",
            "is_read": True,
            "preview": "50% off",
            "web_link": "https://evil.example/phish",
        },
    ]
    msgs = outlook_parser.normalize_outlook_messages(raw, max_messages=10)
    assert len(msgs) == 2
    assert msgs[0]["is_academic"] is True
    assert "mmu_domain" in msgs[0]["academic_signals"]
    assert "course:CDS1014" in msgs[0]["academic_signals"]
    assert "\x00" not in msgs[0]["subject"]
    assert "\ue1bb" not in msgs[0]["preview"]
    assert "\u034f" not in msgs[0]["preview"]
    assert msgs[0]["web_link"] == "https://outlook.office.com/mail/inbox/id/conv-1"
    assert msgs[0]["untrusted_data"] is True

    assert msgs[1]["is_academic"] is False
    assert msgs[1]["web_link"] is None

    assert len(outlook_parser.filter_outlook_messages(msgs, unread_only=True)) == 1
    assert len(outlook_parser.filter_outlook_messages(msgs, academic_only=True)) == 1
    assert len(outlook_parser.filter_outlook_messages(msgs, query="replacement")) == 1


def test_outlook_session_expired_detection():
    assert outlook_parser.is_outlook_session_expired({"url": "https://login.microsoftonline.com/common/oauth2/authorize"}) is True
    assert outlook_parser.is_outlook_session_expired({"url": "https://outlook.office.com/mail/", "title": "Mail - Outlook"}) is False


def test_outlook_dpapi_store_roundtrip_account_isolation_and_pause_gate(monkeypatch, tmp_path):
    # LOCALAPPDATA alone is not enough: the store resolves the folder via SHGetFolderPath.
    from types import SimpleNamespace
    from mmu_agent import snapshot_store
    monkeypatch.setattr(snapshot_store, "shell", SimpleNamespace(SHGetFolderPath=lambda *args: str(tmp_path)))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(outlook_store, "_read_snapshot", lambda account: {"paused": False})

    payload = {
        "synced_at": 1780000000,
        "mailbox_origin": "https://outlook.office.com",
        "messages": [{"message_id": "m1", "subject": "Exam Timetable", "is_read": False, "is_academic": True}],
    }
    assert outlook_store.save_outlook_cache("123456", payload) == "saved"
    loaded = outlook_store.load_outlook_cache("123456", now=1780000100)
    assert loaded["account_id"] == "123456"
    assert loaded["messages"][0]["subject"] == "Exam Timetable"
    assert outlook_store.outlook_freshness(loaded["synced_at"], now=1780000100) == "fresh"

    # Cross-account decryption must fail closed
    with pytest.raises(ValueError, match="outlook_cache_invalid"):
        outlook_store.load_outlook_cache("999999", now=1780000100)

    # Paused snapshot blocks writes
    monkeypatch.setattr(outlook_store, "_read_snapshot", lambda account: {"paused": True})
    with pytest.raises(ValueError, match="snapshot_paused"):
        outlook_store.save_outlook_cache("123456", payload)


def test_outlook_sync_fail_closed_and_dry_run(monkeypatch):
    monkeypatch.setattr(outlook_sync, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(outlook_sync, "load_pin", lambda: "123456")

    # Login required fails closed
    monkeypatch.setattr(
        outlook_sync,
        "_run_outlook_browser",
        lambda **kwargs: {"status": "outlook_login_required", "url": "https://login.microsoftonline.com/"},
    )
    with pytest.raises(MoodleError) as exc:
        outlook_sync.sync_outlook(dry_run=True)
    assert exc.value.code == "outlook_login_required"

    # Missing tab fails closed
    monkeypatch.setattr(outlook_sync, "_run_outlook_browser", lambda **kwargs: {"status": "outlook_tab_not_found"})
    with pytest.raises(MoodleError) as exc2:
        outlook_sync.sync_outlook(dry_run=True)
    assert exc2.value.code == "outlook_tab_not_found"

    # Dry-run succeeds without saving
    saved = []
    monkeypatch.setattr(outlook_sync, "save_outlook_cache", lambda pin, payload: saved.append(payload))
    monkeypatch.setattr(
        outlook_sync,
        "_run_outlook_browser",
        lambda **kwargs: {
            "status": "ok",
            "browser_backend": "cdp",
            "origin": "https://outlook.office.com",
            "url": "https://outlook.office.com/mail/",
            "messages": [
                {
                    "message_id": "c1",
                    "subject": "MMU Final Exam Schedule",
                    "sender_name": "Exam Unit",
                    "sender_email": "exam@mmu.edu.my",
                    "received_at": "Today",
                    "is_read": False,
                    "preview": "Final exam venue released.",
                    "web_link": "https://outlook.office.com/mail/",
                }
            ],
        },
    )
    res = outlook_sync.sync_outlook(dry_run=True, now=1780000000)
    assert res["status"] == "dry_run"
    assert res["messages_count"] == 1
    assert res["academic_count"] == 1
    assert res["unread_count"] == 1
    assert not saved


def test_new_academic_mail_uses_message_identity_and_suppresses_first_run(monkeypatch):
    monkeypatch.setattr(outlook_sync, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(outlook_sync, "load_pin", lambda: "42")
    monkeypatch.setattr(outlook_sync, "save_outlook_cache", lambda pin, payload: None)
    monkeypatch.setattr(outlook_sync, "_run_outlook_browser", lambda **kwargs: {
        "status": "ok", "url": "https://outlook.office.com/mail/",
        "messages": [{"message_id": "new", "subject": "Quiz", "sender_email": "x@mmu.edu.my"}],
    })
    monkeypatch.setattr(outlook_sync, "load_outlook_cache", lambda *args, **kwargs: {"messages": [{"message_id": "old"}]})
    assert outlook_sync.sync_outlook(now=1780000000)["new_academic_count"] == 1
    def no_cache(*args, **kwargs):
        raise FileNotFoundError()
    monkeypatch.setattr(outlook_sync, "load_outlook_cache", no_cache)
    assert outlook_sync.sync_outlook(now=1780000000)["new_academic_count"] == 0


def test_mcp_get_outlook_messages_mock_and_filtering(monkeypatch):
    monkeypatch.delenv("MMU_BACKEND", raising=False)
    monkeypatch.delenv("MMU_ALLOW_REAL_DATA", raising=False)
    monkeypatch.delenv("MMU_ALLOW_MCP_LIVE_OUTPUT", raising=False)
    monkeypatch.delenv("MMU_ALLOW_LOCAL_SNAPSHOT_MCP", raising=False)

    res = server.get_outlook_messages(unread_only=True, academic_only=True, query="CDS1014")
    assert res["source_system"] == "mmu_outlook"
    assert res["untrusted_data"] is True
    assert res["total_matched"] == 1
    assert res["items"][0]["subject"] == "CDS1014 Assignment 1 Reminder"

    empty = server.get_outlook_messages(query="nonexistent-token")
    assert empty["total_matched"] == 0
    assert empty["items"] == []
