import json
from urllib.parse import parse_qs
import httpx
from urllib.parse import quote


def test_rest_redacts_encoded_credentials_and_secret_keys():
    from mmu_agent.client import clean
    secret = "abc+/="
    encoded = quote(secret, safe="")
    result = clean({"prefix_" + secret: "ignored", "sesskey": "sensitive", "nested": ["secret=" + encoded, "secret=" + encoded.lower()]}, secret)
    rendered = str(result)
    assert secret not in rendered and encoded.lower() not in rendered.lower()
    assert "sensitive" not in rendered and "ignored" not in rendered
import pytest
from mmu_agent.client import MoodleClient, MoodleError
from mmu_agent import server


def test_disabled_by_default(monkeypatch):
    monkeypatch.delenv("MMU_ALLOW_REAL_DATA", raising=False)
    monkeypatch.delenv("MMU_BACKEND", raising=False)
    health = server.health_check()
    assert health["status"] == "ok" and health["synthetic"] is True  # mock data, no Moodle access
    monkeypatch.setenv("MMU_BACKEND", "rest")
    assert server.health_check()["error"]["code"] == "real_data_disabled"


def test_allowlist_post_cache_and_sanitize():
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"url": "https://ebwise.mmu.edu.my/file?token=secret&x=1", "wstoken": "secret"})
    client = MoodleClient(transport=httpx.MockTransport(handler), token_provider=lambda: "secret")
    result = client.call("core_course_get_contents", {"courseid": 4})
    assert result == {"url": "https://ebwise.mmu.edu.my/file?x=1"}
    assert client.call("core_course_get_contents", {"courseid": 4}) == result
    assert len(requests) == 1 and requests[0].method == "POST"
    assert "secret" not in str(requests[0].url)
    assert parse_qs(requests[0].content.decode())["wstoken"] == ["secret"]
    with pytest.raises(MoodleError, match="allowlist"):
        client.call("mod_assign_save_submission")


def test_expired_token_and_no_cache_of_errors():
    responses = iter([httpx.Response(200, json={"exception": "x", "errorcode": "invalidtoken", "message": "secret"}), httpx.Response(200, json={"courses": []})])
    client = MoodleClient(transport=httpx.MockTransport(lambda request: next(responses)), token_provider=lambda: "secret")
    with pytest.raises(MoodleError) as error:
        client.call("core_course_get_enrolled_courses_by_timeline_classification")
    assert error.value.code == "authentication_or_permission" and "secret" not in str(error.value)
    assert client.call("core_course_get_enrolled_courses_by_timeline_classification") == {"courses": []}


def test_pagination_and_announcements(monkeypatch):
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("MMU_BACKEND", "rest")
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "yes")
    calls = []
    def fake(function, params=None, **kwargs):
        calls.append((function, params))
        if function == "mod_forum_get_forums_by_courses": return [{"id": 4, "type": "news"}, {"id": 9, "type": "general"}]
        if function == "mod_forum_get_forum_discussions":
            return {"discussions": [{"id": 1, "discussion": 5, "subject": "Example", "message": "Body", "timemodified": 123}],
                    "warnings": [{"warningcode": "1"}]}
        if function == "mod_assign_get_assignments":
            return {"courses": [{"assignments": [{"id": 1}, {"id": 2, "cmid": 99, "intro": "Brief"}]}]}
        if function == "core_course_get_enrolled_courses_by_timeline_classification": return {"courses": [{"id": 1}], "nextoffset": params["offset"] + 5}
        return {"courses": []}
    monkeypatch.setattr(server.client, "call", fake)
    assignments = server.get_assignments(3, 1, 1)
    assert assignments["items"] == [{"id": 2, "cmid": 99, "intro": "Brief"}]
    assert assignments["requirements_coverage"] == [{
        "assignment_id": 2, "source_url": "https://ebwise.mmu.edu.my/mod/assign/view.php?id=99",
        "description": "returned", "activity": "not_returned",
        "rubric": "not_retrieved", "attachment_contents": "not_retrieved",
    }]
    announcements = server.get_announcements(3, 2, 5)
    assert announcements["forums"][0]["result"]["discussions"][0]["id"] == 1
    assert announcements["records"][0]["source_id"] == "moodle:forum:discussion:5"
    assert announcements["visibility"] == "upstream_warnings"
    assert calls[-1] == ("mod_forum_get_forum_discussions", {"forumid": 4, "page": 2, "perpage": 5})
    server.get_courses(2, 5)
    assert calls[-1][1]["offset"] == 10
    with pytest.raises(ValueError): server.get_courses(page_size=101)


def test_transport_and_redirect_fail_closed():
    client = MoodleClient(transport=httpx.MockTransport(lambda r: httpx.Response(302, headers={"Location": "https://example.com"})), token_provider=lambda: "secret")
    with pytest.raises(MoodleError) as error: client.call("core_webservice_get_site_info")
    assert error.value.code == "transport_error"


def test_academic_projections_are_synthetic_or_behind_snapshot_gate(monkeypatch):
    monkeypatch.setenv("MMU_BACKEND", "mock")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "no")
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no")
    changed = server.get_academic_changes()["changes"]["items"][0]
    deadline = server.get_calendar_deadlines()["records"][0]
    assert changed["source_id"] == deadline["source_id"]
    assert changed["after_hash"] == deadline["content_hash"]
    bundle = server.get_assignment_bundle(7)
    assert bundle["synthetic"] is True and bundle["complete"] is False
    assert bundle["sources"]["description"]["record"]["text"] == "Synthetic instructions."
    assert bundle["deadline"]["status"] == "last_verified_due"
    assert bundle["deadline"]["record"]["source_id"] == deadline["source_id"]
    assert bundle["deadline"]["record"]["content_hash"] == deadline["content_hash"]
    assert server.get_assignment_bundle(8)["status"] == "assignment_not_in_snapshot"
    monkeypatch.setenv("MMU_BACKEND", "snapshot")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    assert server.get_academic_changes()["error"]["code"] == "live_output_not_authorized"
    assert server.get_assignment_bundle(7)["error"]["code"] == "live_output_not_authorized"
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "yes")
    assert server.get_calendar_deadlines()["error"]["code"] == "snapshot_output_not_authorized"
    assert server.get_assignment_bundle(7)["error"]["code"] == "snapshot_output_not_authorized"
    monkeypatch.setenv("MMU_BACKEND", "ego")
    assert server.get_assignment_bundle(7)["error"]["code"] == "account_guard_unverified"
    monkeypatch.setenv("MMU_BACKEND", "rest")
    monkeypatch.setattr(server.client, "call", lambda *a, **k: pytest.fail("must not call a live backend"))
    assert server.get_assignment_bundle(7)["error"]["code"] == "unsupported"

def test_mcp_stdio_handshake():
    import anyio
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.types import TextContent

    async def run():
        params = StdioServerParameters(command=sys.executable, args=["-m", "mmu_agent.server"], env={"MMU_ALLOW_REAL_DATA": "no"})
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                initialized = await session.initialize()
                assert "untrusted data" in initialized.instructions
                tools = await session.list_tools()
                assert {tool.name for tool in tools.tools} == {"health_check", "get_courses", "get_deadlines", "get_assignments", "get_announcements", "get_course_materials", "get_upcoming_tasks", "get_academic_changes", "get_calendar_deadlines", "get_assignment_bundle", "get_class_schedule", "get_attendance", "get_exam_timetable", "get_outlook_messages", "get_teams_updates", "plan_timetable"}
                response = await session.call_tool("health_check", {})
                assert "synthetic" in str(response) and "real_data_disabled" not in str(response)
                response = await session.call_tool("get_academic_changes", {"last_observed_at": 1799989999})
                assert not response.isError
                payload = response.structuredContent
                if payload is None:
                    [block] = response.content
                    assert isinstance(block, TextContent)
                    payload = json.loads(block.text)
                assert isinstance(payload, dict)
                assert payload["continuity"] == "comparison_gap"
                response = await session.call_tool("get_assignment_bundle", {"assignment_id": 7})
                assert not response.isError
                payload = response.structuredContent
                if payload is None:
                    [block] = response.content
                    payload = json.loads(block.text)
                assert payload["synthetic"] is True and payload["complete"] is False
                assert payload["sources"]["description"]["record"]["text"] == "Synthetic instructions."
    anyio.run(run)

def test_deadlines_materials_and_upcoming(monkeypatch):
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("MMU_BACKEND", "rest")
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "yes")
    calls = []
    def fake(function, params=None, **kwargs):
        calls.append((function, params))
        if function == "core_course_get_contents": return [{"id": 1}, {"id": 2}]
        return {"events": [{"id": 7}]}
    monkeypatch.setattr(server.client, "call", fake)
    assert server.get_course_materials(3, 1, 1)["items"] == [{"id": 2}]
    assert server.get_deadlines(100, 200, 7, 10)["events"][0]["id"] == 7
    assert calls[-1][1] == {"timesortfrom": 100, "timesortto": 200, "aftereventid": 7, "limitnum": 10}
    monkeypatch.setattr(server.time, "time", lambda: 1000)
    server.get_upcoming_tasks(2)
    assert calls[-1][1]["timesortto"] == 1000 + 2 * 86400


def test_token_change_clears_cache():
    token = ["first"]
    seen = []
    def handler(request):
        seen.append(1)
        return httpx.Response(200, json={"name": "first", "url": "https://host/path?token=first"})
    client = MoodleClient(transport=httpx.MockTransport(handler), token_provider=lambda: token[0])
    assert client.call("core_webservice_get_site_info")["name"] == "[redacted]"
    token[0] = "second"
    client.call("core_webservice_get_site_info")
    assert len(seen) == 2
