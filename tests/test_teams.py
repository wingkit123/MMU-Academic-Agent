import pytest

from mmu_agent import server, snapshot_store, teams_parser, teams_store, teams_sync
from mmu_agent.client import MoodleError


def test_teams_parser_normalizes_sanitizes_and_classifies_academic():
    raw = [
        {
            "item_id": "mid-1",
            "kind": "channel_post",
            "team_name": "CDS1014 Data Structures",
            "channel_name": "General",
            "author": "Dr. Lim",
            "title": "Replacement Lecture\x00 Notice",
            "timestamp": "2026-12-10T09:30:00+08:00",
            "due_at": "",
            "preview": "\ue1bb Class\u034f moved online to Friday 14:00.",
            "web_link": "https://teams.cloud.microsoft/l/message/19:abc",
        },
        {
            "item_id": "assign-1",
            "kind": "assignment",
            "team_name": "CDS1014 Data Structures",
            "channel_name": "Assignments",
            "title": "Lab 4 Graph Traversal",
            "due_at": "2026-12-18 23:59",
            "preview": "Due 2026-12-18 23:59",
            "web_link": "https://teams.microsoft.com/l/entity/assign",
        },
        {
            "item_id": "misc-1",
            "kind": "channel_post",
            "team_name": "Club Social",
            "channel_name": "Random",
            "title": "Pizza night",
            "preview": "See you at the lobby",
            "web_link": "https://evil.example/phish",
        },
    ]
    items = teams_parser.normalize_teams_items(raw, max_items=10)
    assert len(items) == 3
    assert items[0]["is_academic"] is True
    assert "course:CDS1014" in items[0]["academic_signals"]
    assert "\x00" not in items[0]["title"]
    assert "\ue1bb" not in items[0]["preview"]
    assert "\u034f" not in items[0]["preview"]
    assert items[0]["web_link"] == "https://teams.cloud.microsoft/l/message/19:abc"
    assert items[0]["untrusted_data"] is True

    assert items[1]["kind"] == "assignment"
    assert items[1]["is_academic"] is True
    assert "kind:assignment" in items[1]["academic_signals"]

    assert items[2]["is_academic"] is False
    assert items[2]["web_link"] is None

    assert len(teams_parser.filter_teams_items(items, kind="assignment")) == 1
    assert len(teams_parser.filter_teams_items(items, academic_only=True)) == 2
    assert len(teams_parser.filter_teams_items(items, team_query="cds1014")) == 2
    assert len(teams_parser.filter_teams_items(items, query="replacement")) == 1


def test_teams_session_expired_detection():
    assert teams_parser.is_teams_session_expired({"url": "https://login.microsoftonline.com/common/oauth2/authorize"}) is True
    assert teams_parser.is_teams_session_expired({"url": "https://teams.cloud.microsoft/", "title": "Microsoft Teams"}) is False


def test_teams_dpapi_store_roundtrip_account_isolation_and_pause_gate(monkeypatch, tmp_path):
    from types import SimpleNamespace
    monkeypatch.setattr(snapshot_store, "shell", SimpleNamespace(SHGetFolderPath=lambda *args: str(tmp_path)))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(teams_store, "_read_snapshot", lambda account: {"paused": False})

    payload = {
        "synced_at": 1780000000,
        "teams_origin": "https://teams.cloud.microsoft",
        "items": [{"item_id": "t1", "kind": "channel_post", "title": "Quiz 2 postponed", "is_academic": True}],
    }
    assert teams_store.save_teams_cache("123456", payload) == "saved"
    loaded = teams_store.load_teams_cache("123456", now=1780000100)
    assert loaded["account_id"] == "123456"
    assert loaded["items"][0]["title"] == "Quiz 2 postponed"
    assert teams_store.teams_freshness(loaded["synced_at"], now=1780000100) == "fresh"

    with pytest.raises(ValueError, match="teams_cache_invalid"):
        teams_store.load_teams_cache("999999", now=1780000100)

    monkeypatch.setattr(teams_store, "_read_snapshot", lambda account: {"paused": True})
    with pytest.raises(ValueError, match="snapshot_paused"):
        teams_store.save_teams_cache("123456", payload)


def test_teams_sync_fail_closed_privacy_guard_and_dry_run(monkeypatch):
    monkeypatch.setattr(teams_sync, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(teams_sync, "load_pin", lambda: "123456")

    monkeypatch.setattr(
        teams_sync,
        "_run_teams_browser",
        lambda **kwargs: {"status": "teams_login_required", "url": "https://login.microsoftonline.com/"},
    )
    with pytest.raises(MoodleError) as exc:
        teams_sync.sync_teams(dry_run=True)
    assert exc.value.code == "teams_login_required"

    monkeypatch.setattr(teams_sync, "_run_teams_browser", lambda **kwargs: {"status": "teams_private_chat_excluded"})
    with pytest.raises(MoodleError) as exc_chat:
        teams_sync.sync_teams(dry_run=True)
    assert exc_chat.value.code == "teams_private_chat_excluded"

    monkeypatch.setattr(teams_sync, "_run_teams_browser", lambda **kwargs: {"status": "teams_tab_not_found"})
    with pytest.raises(MoodleError) as exc_tab:
        teams_sync.sync_teams(dry_run=True)
    assert exc_tab.value.code == "teams_tab_not_found"

    saved = []
    monkeypatch.setattr(teams_sync, "save_teams_cache", lambda pin, payload: saved.append(payload))
    monkeypatch.setattr(
        teams_sync,
        "_run_teams_browser",
        lambda **kwargs: {
            "status": "ok",
            "browser_backend": "cdp",
            "origin": "https://teams.cloud.microsoft",
            "url": "https://teams.cloud.microsoft/",
            "items": [
                {
                    "item_id": "p1",
                    "kind": "channel_post",
                    "team_name": "CDS1014 Data Structures",
                    "channel_name": "General",
                    "title": "Midterm room change",
                    "preview": "Moved to FCI Hall 2",
                    "web_link": "https://teams.cloud.microsoft/",
                },
                {
                    "item_id": "m1",
                    "kind": "meeting",
                    "team_name": "CDS1014 Data Structures",
                    "channel_name": "Calendar",
                    "title": "Online Lecture Week 9",
                    "timestamp": "2026-12-15T10:00:00+08:00",
                    "preview": "Online Lecture Week 9",
                    "web_link": "https://teams.cloud.microsoft/",
                },
            ],
        },
    )
    res = teams_sync.sync_teams(dry_run=True, now=1780000000)
    assert res["status"] == "dry_run"
    assert res["items_count"] == 2
    assert res["channel_posts_count"] == 1
    assert res["meetings_count"] == 1
    assert res["academic_count"] == 2
    assert not saved


def test_teams_new_academic_count_tracks_previous_cache(monkeypatch):
    monkeypatch.setattr(teams_sync, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(teams_sync, "load_pin", lambda: "42")
    monkeypatch.setattr(teams_sync, "save_teams_cache", lambda pin, payload: None)
    monkeypatch.setattr(teams_sync, "_run_teams_browser", lambda **kwargs: {
        "status": "ok",
        "url": "https://teams.cloud.microsoft/",
        "items": [{"item_id": "new-post", "kind": "channel_post", "team_name": "CDS1014", "title": "Quiz reminder"}],
    })
    monkeypatch.setattr(teams_sync, "load_teams_cache", lambda *args, **kwargs: {"items": [{"item_id": "old-post"}]})
    assert teams_sync.sync_teams(now=1780000000)["new_academic_count"] == 1

    def no_cache(*args, **kwargs):
        raise FileNotFoundError()

    monkeypatch.setattr(teams_sync, "load_teams_cache", no_cache)
    assert teams_sync.sync_teams(now=1780000000)["new_academic_count"] == 0


def test_mcp_get_teams_updates_mock_and_filtering(monkeypatch):
    monkeypatch.delenv("MMU_BACKEND", raising=False)
    monkeypatch.delenv("MMU_ALLOW_REAL_DATA", raising=False)
    monkeypatch.delenv("MMU_ALLOW_MCP_LIVE_OUTPUT", raising=False)
    monkeypatch.delenv("MMU_ALLOW_LOCAL_SNAPSHOT_MCP", raising=False)

    res = server.get_teams_updates(kind="channel_post", academic_only=True, team_query="CDS1014", query="Replacement")
    assert res["source_system"] == "mmu_teams"
    assert res["untrusted_data"] is True
    assert res["total_matched"] == 1
    assert res["items"][0]["kind"] == "channel_post"

    assign = server.get_teams_updates(kind="assignment")
    assert assign["total_matched"] == 1
    assert assign["items"][0]["title"] == "Lab 3 Binary Trees"

    bad = server.get_teams_updates(kind="private_chat")
    assert bad["error"]["code"] == "invalid_arguments"
