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


def test_teams_merge_preserves_other_courses_and_updates_existing_ids():
    existing = [
        {"item_id": "a1", "team_name": "CMA6134", "title": "Old title"},
        {"item_id": "b1", "team_name": "CDS6224", "title": "Lab 1 brief"},
    ]
    fresh = [
        {"item_id": "a1", "team_name": "CMA6134", "title": "Updated title"},
        {"item_id": "c1", "team_name": "FCI_StudentHub", "title": "Townhall"},
    ]
    merged = teams_parser.merge_teams_items(existing, fresh, max_items=10)
    assert [m["item_id"] for m in merged] == ["a1", "c1", "b1"]
    assert merged[0]["title"] == "Updated title"
    assert len(teams_parser.merge_teams_items(existing, fresh, max_items=2)) == 2


def test_teams_sync_merges_multi_course_cache_and_reports_teams_scanned_first(monkeypatch):
    monkeypatch.setattr(teams_sync, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(teams_sync, "load_pin", lambda: "42")
    saved = []
    monkeypatch.setattr(teams_sync, "save_teams_cache", lambda pin, payload: saved.append(payload))
    monkeypatch.setattr(
        teams_sync,
        "load_teams_cache",
        lambda *args, **kwargs: {
            "items": [
                {"item_id": "old-course-1", "kind": "channel_post", "team_name": "CMA6134_TC2L", "title": "Week 3 slides", "is_academic": True},
            ]
        },
    )
    monkeypatch.setattr(
        teams_sync,
        "_run_teams_browser",
        lambda **kwargs: {
            "status": "ok",
            "url": "https://teams.cloud.microsoft/",
            "items": [
                {"item_id": "new-course-2", "kind": "channel_post", "team_name": "CDS6224 - TC1L", "title": "Quiz 1 schedule"},
            ],
        },
    )
    res = teams_sync.sync_teams(now=1780000000)
    assert res["items_count"] == 1
    assert res["cached_items_count"] == 2
    assert res["teams_scanned"] == ["CDS6224 - TC1L"]
    assert res["new_academic_count"] == 1
    assert {item["item_id"] for item in saved[0]["items"]} == {"old-course-1", "new-course-2"}


def test_doctor_counts_teams_and_modern_outlook_origins_first():
    from mmu_agent import doctor

    targets = [
        {"type": "page", "url": "https://ebwise.mmu.edu.my/my/"},
        {"type": "page", "url": "https://clic.mmu.edu.my/psc/csprd/"},
        {"type": "page", "url": "https://outlook.cloud.microsoft/mail/inbox"},
        {"type": "page", "url": "https://teams.cloud.microsoft/"},
    ]
    counts = doctor.count_site_tabs(targets)
    assert counts == {"ebwise": 1, "clic": 1, "outlook": 1, "teams": 1}


def test_schedule_and_agent_wire_include_teams():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    agent_ps1 = (root / "scripts/agent.ps1").read_text(encoding="utf-8-sig")
    install_ps1 = (root / "scripts/install-schedule.ps1").read_text(encoding="utf-8-sig")
    sched_ps1 = (root / "scripts/scheduled-sync.ps1").read_text(encoding="utf-8-sig")

    assert "if ($IncludeTeams) { $installArgs += '-IncludeTeams' }" in agent_ps1
    assert "Use -IncludeTeams only with start-browser or schedule." in agent_ps1
    assert "[switch]$IncludeTeams" in install_ps1
    assert "if ($IncludeTeams) { $taskArgs += ' -IncludeTeams' }" in install_ps1
    assert "[switch]$IncludeTeams" in sched_ps1
    assert "Send-WindowsToast -Action 'open-teams'" in sched_ps1


def test_teams_merge_preserves_other_courses_and_updates_existing_first():
    existing = [
        {"item_id": "a1", "team_name": "CMA6134", "title": "Old title"},
        {"item_id": "a2", "team_name": "CMA6134", "title": "Keep me"},
    ]
    incoming = [
        {"item_id": "a1", "team_name": "CMA6134", "title": "Updated title"},
        {"item_id": "b1", "team_name": "CDS6224", "title": "New course post"},
    ]
    merged = teams_parser.merge_teams_items(existing, incoming, max_items=10)
    assert [m["item_id"] for m in merged] == ["a1", "b1", "a2"]
    assert merged[0]["title"] == "Updated title"
    assert len(teams_parser.merge_teams_items(existing, incoming, max_items=2)) == 2


def test_teams_sync_merges_into_previous_cache_and_reports_teams_scanned(monkeypatch):
    monkeypatch.setattr(teams_sync, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(teams_sync, "load_pin", lambda: "42")
    saved = []
    monkeypatch.setattr(teams_sync, "save_teams_cache", lambda pin, payload: saved.append(payload))
    monkeypatch.setattr(
        teams_sync,
        "load_teams_cache",
        lambda *args, **kwargs: {
            "items": [
                {"item_id": "old-cma", "kind": "channel_post", "team_name": "CMA6134", "title": "Old post", "is_academic": True},
            ]
        },
    )
    monkeypatch.setattr(
        teams_sync,
        "_run_teams_browser",
        lambda **kwargs: {
            "status": "ok",
            "origin": "https://teams.cloud.microsoft",
            "url": "https://teams.cloud.microsoft/",
            "items": [
                {"item_id": "new-cds", "kind": "channel_post", "team_name": "CDS6224", "title": "Quiz next week"},
            ],
        },
    )
    res = teams_sync.sync_teams(now=1780000000)
    assert res["items_count"] == 1
    assert res["cached_items_count"] == 2
    assert res["teams_scanned"] == ["CDS6224"]
    assert res["new_academic_count"] == 1
    assert len(saved) == 1
    assert {item["item_id"] for item in saved[0]["items"]} == {"new-cds", "old-cma"}


def test_doctor_and_schedule_scripts_wire_teams_support():
    from pathlib import Path
    from mmu_agent import doctor

    counts = doctor.count_site_tabs([
        {"type": "page", "url": "https://ebwise.mmu.edu.my/my/"},
        {"type": "page", "url": "https://outlook.cloud.microsoft/mail/"},
        {"type": "page", "url": "https://teams.cloud.microsoft/"},
    ])
    assert counts["ebwise"] == 1
    assert counts["outlook"] == 1
    assert counts["teams"] == 1

    root = Path(__file__).resolve().parents[1]
    assert "-IncludeTeams" in (root / "scripts/install-schedule.ps1").read_text(encoding="utf-8")
    scheduled = (root / "scripts/scheduled-sync.ps1").read_text(encoding="utf-8")
    assert "-IncludeTeams" in scheduled or "$IncludeTeams" in scheduled
    assert "open-teams" in scheduled
    assert "teams-sync" in scheduled


def test_teams_merge_items_preserves_other_courses_and_updates_existing():
    existing = [
        {"item_id": "a1", "team_name": "CMA6134", "title": "Old title", "is_academic": True},
        {"item_id": "a2", "team_name": "CMA6134", "title": "Lab 1", "is_academic": True},
    ]
    incoming = [
        {"item_id": "a1", "team_name": "CMA6134", "title": "Updated title", "is_academic": True},
        {"item_id": "b1", "team_name": "CDS6224", "title": "Quiz 1", "is_academic": True},
    ]
    merged = teams_parser.merge_teams_items(existing, incoming, max_items=10)
    assert [m["item_id"] for m in merged] == ["a1", "b1", "a2"]
    assert merged[0]["title"] == "Updated title"
    assert len(teams_parser.merge_teams_items(existing, incoming, max_items=2)) == 2


def test_teams_sync_merges_multi_course_cache_and_reports_teams_scanned(monkeypatch):
    monkeypatch.setattr(teams_sync, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(teams_sync, "load_pin", lambda: "42")
    saved = []
    monkeypatch.setattr(teams_sync, "save_teams_cache", lambda pin, payload: saved.append(payload))
    monkeypatch.setattr(
        teams_sync,
        "load_teams_cache",
        lambda *args, **kwargs: {
            "items": [
                {"item_id": "old-cma", "kind": "channel_post", "team_name": "CMA6134", "title": "Week 1", "is_academic": True}
            ]
        },
    )
    monkeypatch.setattr(
        teams_sync,
        "_run_teams_browser",
        lambda **kwargs: {
            "status": "ok",
            "origin": "https://teams.cloud.microsoft",
            "url": "https://teams.cloud.microsoft/",
            "items": [
                {"item_id": "new-cds", "kind": "channel_post", "team_name": "CDS6224", "title": "Quiz 2"},
            ],
        },
    )
    res = teams_sync.sync_teams(now=1780000000)
    assert res["items_count"] == 1
    assert res["cached_items_count"] == 2
    assert res["new_academic_count"] == 1
    assert res["teams_scanned"] == ["CDS6224"]
    assert [item["item_id"] for item in saved[0]["items"]] == ["new-cds", "old-cma"]


def test_doctor_counts_teams_and_modern_outlook_origins():
    from mmu_agent import doctor

    targets = [
        {"type": "page", "url": "https://ebwise.mmu.edu.my/my/"},
        {"type": "page", "url": "https://outlook.cloud.microsoft/mail/inbox"},
        {"type": "page", "url": "https://teams.cloud.microsoft/"},
        {"type": "page", "url": "https://teams.microsoft.com/v2/"},
    ]
    counts = doctor.count_site_tabs(targets)
    assert counts["ebwise"] == 1
    assert counts["outlook"] == 1
    assert counts["teams"] == 2


def test_schedule_and_agent_scripts_wire_include_teams_first():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    agent_ps1 = (root / "scripts/agent.ps1").read_text(encoding="utf-8-sig")
    install_ps1 = (root / "scripts/install-schedule.ps1").read_text(encoding="utf-8-sig")
    scheduled_ps1 = (root / "scripts/scheduled-sync.ps1").read_text(encoding="utf-8-sig")

    assert "if ($IncludeTeams) { $installArgs += '-IncludeTeams' }" in agent_ps1
    assert "[switch]$IncludeTeams" in install_ps1
    assert "if ($IncludeTeams) { $taskArgs += ' -IncludeTeams' }" in install_ps1
    assert "[switch]$IncludeTeams" in scheduled_ps1
    assert "'open-teams'" in scheduled_ps1
    assert "Invoke-AgentStep @('teams-sync')" in scheduled_ps1


def test_teams_merge_preserves_other_courses_and_updates_existing(monkeypatch):
    monkeypatch.setattr(teams_sync, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(teams_sync, "load_pin", lambda: "42")
    saved = []
    monkeypatch.setattr(teams_sync, "save_teams_cache", lambda pin, payload: saved.append(payload))
    monkeypatch.setattr(
        teams_sync,
        "load_teams_cache",
        lambda *args, **kwargs: {
            "items": [
                {"item_id": "teamA-1", "kind": "channel_post", "team_name": "CMA6134", "title": "Old title", "is_academic": True},
                {"item_id": "teamA-2", "kind": "channel_post", "team_name": "CMA6134", "title": "Exam hint", "is_academic": True},
            ]
        },
    )
    monkeypatch.setattr(
        teams_sync,
        "_run_teams_browser",
        lambda **kwargs: {
            "status": "ok",
            "url": "https://teams.cloud.microsoft/",
            "items": [
                {"item_id": "teamA-1", "kind": "channel_post", "team_name": "CMA6134", "title": "Updated title"},
                {"item_id": "teamB-1", "kind": "channel_post", "team_name": "CDS6224", "title": "Lecture slides posted"},
            ],
        },
    )
    res = teams_sync.sync_teams(now=1780000000)
    assert res["items_count"] == 2
    assert res["cached_items_count"] == 3
    assert res["new_academic_count"] == 1
    assert res["teams_scanned"] == ["CDS6224", "CMA6134"]
    merged = {item["item_id"]: item for item in saved[-1]["items"]}
    assert set(merged) == {"teamA-1", "teamA-2", "teamB-1"}
    assert merged["teamA-1"]["title"] == "Updated title"


def test_doctor_counts_teams_and_outlook_cloud_origins():
    from mmu_agent import doctor

    targets = [
        {"type": "page", "url": "https://ebwise.mmu.edu.my/my/"},
        {"type": "page", "url": "https://clic.mmu.edu.my/psp/csprd/"},
        {"type": "page", "url": "https://outlook.cloud.microsoft/mail/inbox"},
        {"type": "page", "url": "https://teams.cloud.microsoft/"},
        {"type": "page", "url": "https://teams.microsoft.com/v2/"},
    ]
    counts = doctor.count_site_tabs(targets)
    assert counts == {"ebwise": 1, "clic": 1, "outlook": 1, "teams": 2}


def test_schedule_and_agent_scripts_wire_include_teams():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    agent_ps = (root / "scripts/agent.ps1").read_text(encoding="utf-8-sig")
    install_ps = (root / "scripts/install-schedule.ps1").read_text(encoding="utf-8-sig")
    sched_ps = (root / "scripts/scheduled-sync.ps1").read_text(encoding="utf-8-sig")

    assert "if ($IncludeTeams) { $installArgs += '-IncludeTeams' }" in agent_ps
    assert "[switch]$IncludeTeams" in install_ps
    assert "if ($IncludeTeams) { $taskArgs += ' -IncludeTeams' }" in install_ps
    assert "[switch]$IncludeTeams" in sched_ps
    assert "'open-teams'" in sched_ps
    assert "Invoke-AgentStep @('teams-sync')" in sched_ps
