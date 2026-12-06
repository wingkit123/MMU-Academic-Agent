import time

import pytest

from mmu_agent import server, snapshot_backend
from mmu_agent.client import MoodleError
from mmu_agent.snapshot_codec import empty_snapshot


def test_snapshot_backend_local_synthetic_and_freshness(monkeypatch):
    monkeypatch.setenv("MMU_BACKEND", "snapshot")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    now = int(time.time())
    data = empty_snapshot("42", attempted_at=now)
    data.update(synced_at=now - 7200, last_error="login_required", paused=True, courses=[{"id": 1, "name": "synthetic"}], events=[{"id": 2, "name": "synthetic task", "time": now + 600, "course_id": 1}], assignments=[{"id": 3, "name": "synthetic assignment", "course_id": 1, "module": "assign", "sectionnumber": 1}], materials=[{"id": 4, "name": "synthetic resource", "course_id": 1, "module": "resource", "sectionnumber": 1}], coverage={"courses": "moodle_timeline_all_exhausted", "events": "moodle_action_events_window_only", "assignments": "visible_course_module_metadata_only", "materials": "visible_course_module_metadata_only", "announcements": "unsupported", "documents": "not_downloaded"}, window={"from": now - 7200, "to": now + 86400})
    monkeypatch.setattr(snapshot_backend, "load_pin", lambda: "42")
    monkeypatch.setattr(snapshot_backend, "_read_snapshot", lambda pin: data)
    backend = snapshot_backend.SnapshotBackend()
    courses = backend.call("core_course_get_enrolled_courses_by_timeline_classification", {"classification": "all", "offset": 0, "limit": 25})
    assert courses["courses"][0]["fullname"] == "synthetic"
    assert courses["snapshot_status"]["freshness"] == "stale"
    assert courses["snapshot_status"]["last_error"] == "login_required"
    assert courses["snapshot_status"]["complete"] is False
    events = backend.call("core_calendar_get_action_events_by_timesort", {"timesortfrom": now, "aftereventid": 0, "limitnum": 25})
    assert events["events"][0]["id"] == 2
    modules = backend.call("core_courseformat_get_state", {"courseid": 1})
    assert modules["assignments"][0]["name"] == "synthetic assignment"
    assert modules["materials"][0]["module"] == "resource"
    with pytest.raises(MoodleError) as error:
        backend.call("mod_assign_get_assignments")
    assert error.value.code == "unsupported"


def test_snapshot_local_backend_rejects_without_explicit_opt_in(monkeypatch):
    monkeypatch.delenv("MMU_BACKEND", raising=False)
    monkeypatch.setattr(snapshot_backend, "load_pin", lambda: pytest.fail("must not access pin"))
    with pytest.raises(MoodleError) as error:
        snapshot_backend.SnapshotBackend().call("core_webservice_get_site_info")
    assert error.value.code == "real_data_disabled"
    with pytest.raises(MoodleError) as error:
        snapshot_backend.set_snapshot_paused(True)
    assert error.value.code == "real_data_disabled"


@pytest.mark.parametrize("output", ["no", "yes"])
def test_snapshot_mcp_output_remains_closed(monkeypatch, output):
    monkeypatch.setenv("MMU_BACKEND", "snapshot")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", output)
    monkeypatch.delenv("MMU_ALLOW_LOCAL_SNAPSHOT_MCP", raising=False)
    result = server.get_courses()
    assert result["error"]["code"] == ("live_output_not_authorized" if output == "no" else "snapshot_output_not_authorized")


def test_local_snapshot_mcp_full_tool_surface(monkeypatch):
    from mmu_agent import assignment_bundle

    monkeypatch.setenv("MMU_BACKEND", "snapshot")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "yes")
    monkeypatch.setenv("MMU_ALLOW_LOCAL_SNAPSHOT_MCP", "yes")
    now = int(time.time())
    data = empty_snapshot("42", attempted_at=now)
    data.update(
        version=3,
        synced_at=now - 60,
        last_error=None,
        courses=[{"id": 1, "name": "CS101"}],
        events=[{"id": 2, "name": "Assignment 1 due", "time": now + 3600, "course_id": 1}],
        assignments=[{"id": 3, "name": "Assignment 1", "course_id": 1, "module": "assign", "sectionnumber": 1}],
        materials=[{"id": 4, "name": "Lecture 1", "course_id": 1, "module": "resource", "sectionnumber": 1}],
        changes={"baseline_at": now - 1860, "observed_at": now - 60, "items": []},
        coverage={"courses": "moodle_timeline_all_exhausted", "events": "moodle_action_events_window_only", "assignments": "visible_course_module_metadata_only", "materials": "visible_course_module_metadata_only", "announcements": "unsupported", "documents": "not_downloaded"},
        window={"from": now - 60, "to": now + 86400},
    )
    monkeypatch.setattr(snapshot_backend, "load_pin", lambda: "42")
    monkeypatch.setattr(snapshot_backend, "_read_snapshot", lambda pin: data)
    monkeypatch.setattr(snapshot_backend, "load_deep_cache", lambda pin: (_ for _ in ()).throw(FileNotFoundError()))
    monkeypatch.setattr(assignment_bundle, "read", lambda pin, aid, *, kind, local_content=False: {"status": "not_cached"})

    health = server.health_check()
    assert health["status"] == "ok" and health["backend"] == "snapshot"
    assert health["snapshot_status"]["freshness"] == "fresh_snapshot"

    courses = server.get_courses()
    assert courses["courses"] == [{"id": 1, "fullname": "CS101"}]

    assignments = server.get_assignments(1)
    assert assignments["items"][0]["id"] == 3
    assert assignments["items"][0]["source_id"] == "moodle:assign:cm:3"
    assert assignments["items"][0]["source_url"] == "https://ebwise.mmu.edu.my/mod/assign/view.php?id=3"
    assert assignments["complete"] is False

    materials = server.get_course_materials(1)
    assert materials["items"][0]["id"] == 4
    assert materials["items"][0]["source_id"] == "moodle:material:cm:4"
    assert materials["items"][0]["source_url"] == "https://ebwise.mmu.edu.my/mod/resource/view.php?id=4"

    deadlines = server.get_deadlines(timesort_from=now)
    assert deadlines["events"][0]["id"] == 2
    upcoming = server.get_upcoming_tasks(days=7)
    assert upcoming["events"][0]["id"] == 2

    assert server.get_announcements(1)["error"]["code"] == "unsupported"

    changes = server.get_academic_changes(last_observed_at=now - 60)
    assert changes["continuity"] == "already_current"
    assert changes["changes"]["observed_at"] == now - 60

    cal = server.get_calendar_deadlines()
    assert cal["records"][0]["source_id"] == "moodle:calendar:event:2"
    assert cal["records"][0]["timezone"] == "Asia/Kuala_Lumpur"

    bundle = server.get_assignment_bundle(3)
    assert bundle["status"] == "available" and bundle["assignment"]["id"] == 3
    assert bundle["complete"] is False and bundle["content_trust"] == "untrusted_source"
    assert server.get_assignment_bundle(999)["status"] == "assignment_not_in_snapshot"


def test_local_snapshot_mcp_rejects_http_and_stdio_entry_forces_stdio(monkeypatch):
    import sys
    from mmu_agent import local_snapshot_stdio

    monkeypatch.setenv("MMU_ALLOW_LOCAL_SNAPSHOT_MCP", "yes")
    monkeypatch.setattr(sys, "argv", ["server", "--http"])
    with pytest.raises(SystemExit) as exc:
        server.main()
    assert exc.value.code == 2

    seen = {}
    for var in ("MMU_BACKEND", "MMU_ALLOW_REAL_DATA", "MMU_ALLOW_MCP_LIVE_OUTPUT", "MMU_ALLOW_LOCAL_SNAPSHOT_MCP"):
        monkeypatch.setenv(var, "no")
    monkeypatch.setenv("MMU_TUNNEL_RUNTIME_KEY", "secret-key")
    monkeypatch.setattr(sys, "argv", ["local_snapshot_stdio", "--http"])
    def fake_main():
        import os
        seen["argv"] = list(sys.argv)
        seen["env"] = {k: os.environ.get(k) for k in ("MMU_BACKEND", "MMU_ALLOW_REAL_DATA", "MMU_ALLOW_MCP_LIVE_OUTPUT", "MMU_ALLOW_LOCAL_SNAPSHOT_MCP", "MMU_TUNNEL_RUNTIME_KEY")}
    monkeypatch.setattr(server, "main", fake_main)
    local_snapshot_stdio.main()
    assert seen["argv"] == ["local_snapshot_stdio"]
    assert seen["env"] == {
        "MMU_BACKEND": "snapshot",
        "MMU_ALLOW_REAL_DATA": "yes",
        "MMU_ALLOW_MCP_LIVE_OUTPUT": "yes",
        "MMU_ALLOW_LOCAL_SNAPSHOT_MCP": "yes",
        "MMU_TUNNEL_RUNTIME_KEY": None,
    }
