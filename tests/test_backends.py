import pytest
from mmu_agent import server
from mmu_agent.backends import EgoBackend, MockBackend
from mmu_agent.client import MoodleError


def test_default_mock_never_calls_rest_or_ego(monkeypatch):
    monkeypatch.delenv("MMU_BACKEND", raising=False)
    monkeypatch.delenv("MMU_ALLOW_REAL_DATA", raising=False)
    def forbidden(*args, **kwargs):
        raise AssertionError("real backend invoked")
    monkeypatch.setattr(server.client, "call", forbidden)
    monkeypatch.setattr(server.ego_client, "call", forbidden)
    assert server.get_courses()["courses"][0]["fullname"] == "Synthetic example course"
    assert server.get_courses(page=1)["courses"] == []
    assert server.get_assignments(101)["items"] == []
    result = server.get_deadlines()
    assert [e["id"] for e in result["events"]] == [9001, 9002] and all(e["synthetic"] for e in result["events"])
    assert result["coverage"] == "moodle_action_events_only"
    assert result["completeness"] == "not_guaranteed"
    assert server.get_announcements(101)["forums"] == []
    assert server.get_course_materials(101)["items"] == []
    # Review 2026-12-11: mock mode should not look broken at first sight.
    assert [e["id"] for e in server.get_upcoming_tasks()["events"]] == [9001, 9002]
    assert [e["id"] for e in server.get_upcoming_tasks(days=7)["events"]] == [9001]
    health = server.health_check()
    assert health["status"] == "ok" and health["synthetic"] is True and health["mode"] == "mock"


@pytest.mark.parametrize("tool,response", [
    (lambda: server.get_assignments(1), []),
    (lambda: server.get_assignments(1), {"courses": [None]}),
    (lambda: server.get_assignments(1), {"courses": [{"assignments": None}]}),
    (lambda: server.get_announcements(1), {"unexpected": []}),
    (lambda: server.get_announcements(1), [None]),
    (lambda: server.get_announcements(1), [{"type": "news", "id": True}]),
    (lambda: server.get_course_materials(1), {"unexpected": []}),
])
def test_tools_reject_malformed_service_results(monkeypatch, tool, response):
    monkeypatch.setattr(server, "execute", lambda *args, **kwargs: response)
    assert tool()["error"]["code"] == "invalid_response"


@pytest.mark.parametrize("response", [None, {}, {"events": None}, {"events": "invalid"}])
def test_deadlines_reject_malformed_calendar_response(monkeypatch, response):
    monkeypatch.setattr(server, "execute", lambda *args, **kwargs: response)
    assert server.get_deadlines()["error"]["code"] == "invalid_response"
    assert server.get_upcoming_tasks()["error"]["code"] == "invalid_response"


def test_ego_metadata_requires_enrollment_and_reports_partial_coverage(monkeypatch):
    monkeypatch.setenv("MMU_BACKEND", "ego")
    calls = []
    def fake(function, params=None, **kwargs):
        calls.append(function)
        if function == "core_course_get_enrolled_courses_by_timeline_classification":
            assert params["classification"] == "allincludinghidden"
            return {"courses": [{"id": 42}], "nextoffset": 1}
        return {"assignments": [{"id": 1}], "materials": [], "coverage": "visible_course_module_metadata_only", "complete": False}
    monkeypatch.setattr(server, "execute", fake)
    result = server.get_assignments(42)
    assert result["items"] == [{"id": 1}] and result["complete"] is False
    calls.clear()
    monkeypatch.setattr(server, "execute", lambda function, *a, **kw: {"courses": [], "nextoffset": 0} if function.startswith("core_course_get_enrolled") else pytest.fail("state must not be fetched"))
    assert server.get_course_materials(43)["error"]["code"] == "enrollment_unverified"


def test_explicit_mock_overrides_real_data_flag(monkeypatch):
    monkeypatch.setenv("MMU_BACKEND", "mock")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    assert server.get_courses()["error"]["code"] == "invalid_configuration"


def test_ego_mcp_dispatch_blocked_until_account_guard_verified(monkeypatch):
    monkeypatch.setenv("MMU_BACKEND", "ego")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "yes")
    monkeypatch.setattr(server.ego_client, "call", lambda *a, **kw: pytest.fail("Ego backend must not be called"))
    assert server.get_courses()["error"]["code"] == "account_guard_unverified"
    assert server.health_check()["error"]["code"] == "account_guard_unverified"


@pytest.mark.parametrize("backend", [MockBackend(), EgoBackend()])
def test_backends_reject_write_and_arbitrary_functions(backend):
    with pytest.raises(MoodleError) as exc:
        backend.call("mod_assign_save_submission")
    assert exc.value.code == "not_allowed"


def test_invalid_backend_fails_closed(monkeypatch):
    monkeypatch.setenv("MMU_BACKEND", "unexpected")
    assert server.get_courses()["error"]["code"] == "invalid_backend"


def test_direct_live_backend_requires_authorization(monkeypatch):
    monkeypatch.delenv("MMU_BACKEND", raising=False)
    monkeypatch.delenv("MMU_ALLOW_REAL_DATA", raising=False)
    with pytest.raises(MoodleError) as error:
        EgoBackend().call("core_course_get_enrolled_courses_by_timeline_classification", {"classification":"all", "limit":1, "offset":0})
    assert error.value.code == "real_data_disabled"


def test_dedicated_live_backend_uses_the_agent_owned_space_guard(monkeypatch, tmp_path):
    import subprocess
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("MMU_BACKEND", "ego")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.delenv("MMU_EGO_TARGET", raising=False)
    calls = []
    def fake(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, 'MMU_RESULT:{"data":{"courses":[],"nextoffset":0}}\n', "")
    monkeypatch.setattr(subprocess, "run", fake)
    data = EgoBackend().call("core_course_get_enrolled_courses_by_timeline_classification", {"classification":"all", "limit":1, "offset":0})
    assert data == {"courses": [], "nextoffset": 0}
    assert len(calls) == 1


def test_dedicated_control_change_latches_until_explicit_session_resume(monkeypatch, tmp_path):
    import subprocess
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("MMU_BACKEND", "ego")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    calls = []
    def fake(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, 'MMU_RESULT:{"error":"user_control"}\n', "")
    monkeypatch.setattr(subprocess, "run", fake)
    backend = EgoBackend()
    args = {"classification":"all", "limit":1, "offset":0}
    with pytest.raises(MoodleError) as error:
        backend.call("core_course_get_enrolled_courses_by_timeline_classification", args)
    assert error.value.code == "user_control"
    assert (tmp_path / "MMU-Academic-Agent" / "runtime" / "dedicated-session-review").exists()
    with pytest.raises(MoodleError) as error:
        backend.call("core_course_get_enrolled_courses_by_timeline_classification", args)
    assert error.value.code == "user_control" and len(calls) == 1

@pytest.mark.parametrize("backend,allow,expected", [
    (None, None, "mock"), (None, "no", "mock"), (None, "yes", "invalid_configuration"),
    ("mock", None, "mock"), ("mock", "no", "mock"), ("mock", "yes", "invalid_configuration"),
    ("rest", None, "real_data_disabled"), ("rest", "no", "real_data_disabled"), ("rest", "yes", "rest"),
    ("ego", None, "real_data_disabled"), ("ego", "no", "real_data_disabled"), ("ego", "yes", "account_guard_unverified"),
    ("", "yes", "invalid_backend"), ("bogus", "yes", "invalid_backend"), ("rest", "true", "invalid_configuration"),
])
def test_backend_authorization_matrix(monkeypatch, backend, allow, expected):
    for name, value in [("MMU_BACKEND", backend), ("MMU_ALLOW_REAL_DATA", allow)]:
        if value is None: monkeypatch.delenv(name, raising=False)
        else: monkeypatch.setenv(name, value)
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "yes" if expected in {"rest", "account_guard_unverified"} else "no")
    for name in ("mock", "rest", "ego"):
        target = {"mock": server.mock_client, "rest": server.client, "ego": server.ego_client}[name]
        monkeypatch.setattr(target, "call", lambda *a, _name=name, **kw: {"selected": _name})
    result = server.execute("core_course_get_contents")
    assert result.get("selected", result.get("error", {}).get("code")) == expected

@pytest.mark.parametrize("origin", ["https://ebwise.mmu.edu.my", "http://localhost:1234", "http://127.0.0.1:1234/path", "http://user@127.0.0.1:1234"])
def test_ego_synthetic_rejects_unapproved_origins(origin):
    with pytest.raises(ValueError): EgoBackend(_test_origin=origin)

@pytest.mark.parametrize("params", [
    {}, {"classification": "all", "limit": True, "offset": 0},
    {"classification": "all", "limit": 101, "offset": 0},
    {"classification": "all", "limit": 25, "offset": 0, "url": "https://example.com"},
    {"classification": [], "limit": 25, "offset": 0},
])
def test_ego_rejects_bad_arguments_before_browser(params):
    with pytest.raises(MoodleError) as exc:
        EgoBackend(_test_origin="http://127.0.0.1:18764").call("core_course_get_enrolled_courses_by_timeline_classification", params)
    assert exc.value.code == "invalid_arguments"

@pytest.mark.parametrize("payload", ["null", "[]", "42", "\"secret\""])
def test_ego_rejects_non_object_protocol_results(monkeypatch, tmp_path, payload):
    import subprocess
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a[0], 0, "MMU_RESULT:" + payload + "\n", ""))
    backend = EgoBackend(_test_origin="http://127.0.0.1:12345")
    with pytest.raises(MoodleError) as error:
        backend.call("core_course_get_enrolled_courses_by_timeline_classification", {"classification":"all", "limit":25, "offset":0})
    assert error.value.code == "ego_unavailable"


def test_upcoming_empty_events_are_not_claimed_as_no_tasks(monkeypatch):
    monkeypatch.setenv("MMU_BACKEND", "mock")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "no")
    result = server.get_upcoming_tasks(days=1)  # the synthetic deadlines are 3 and 10 days out
    assert result["events"] == []
    assert result["completeness"] == "not_guaranteed"
    assert "does not establish" in result["coverage_note"]

@pytest.mark.parametrize("backend", ["ego", "rest"])
@pytest.mark.parametrize("value", [None, "no", "invalid"])
def test_live_mcp_output_requires_separate_approval(monkeypatch, backend, value):
    monkeypatch.setenv("MMU_BACKEND", backend)
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    if value is None: monkeypatch.delenv("MMU_ALLOW_MCP_LIVE_OUTPUT", raising=False)
    else: monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", value)
    target = server.ego_client if backend == "ego" else server.client
    monkeypatch.setattr(target, "call", lambda *a, **kw: pytest.fail("backend must not be called"))
    result = server.get_courses()
    assert result["error"]["code"] == ("invalid_configuration" if value == "invalid" else "live_output_not_authorized")


def test_mock_rejects_live_output_flag(monkeypatch):
    monkeypatch.setenv("MMU_BACKEND", "mock")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "no")
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "yes")
    assert server.get_courses()["error"]["code"] == "invalid_configuration"


def test_courses_uses_moodle_nextoffset_after_filtering(monkeypatch):
    offsets = []
    def fake(function, params, **kwargs):
        offsets.append(params["offset"])
        if params["offset"] == 0:
            return {"courses": [{"id": 1}, {"id": 2}], "nextoffset": 5}
        if params["offset"] == 5:
            return {"courses": [{"id": 3}], "nextoffset": 7}
        return {"courses": [{"id": 2}], "nextoffset": 5}
    monkeypatch.setattr(server, "execute", fake)
    result = server.get_courses(page=1, page_size=2, classification="inprogress")
    assert offsets == [0, 5]
    assert result["courses"] == [{"id": 3}]


def test_courses_rejects_nonadvancing_cursor(monkeypatch):
    monkeypatch.setattr(server, "execute", lambda *a, **kw: {"courses": [{"id": 1}], "nextoffset": 0})
    result = server.get_courses(page=1, page_size=1)
    assert result["error"]["code"] == "invalid_pagination"


def test_courses_bounds_page_walk(monkeypatch):
    monkeypatch.setattr(server, "execute", lambda *a, **kw: pytest.fail("must not call backend"))
    with pytest.raises(ValueError): server.get_courses(page=21)


def test_summary_and_full_cache_are_separate(monkeypatch, tmp_path):
    import subprocess
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    calls = []
    def fake(command, **kwargs):
        calls.append(command)
        output = '{"data":{"item_count":1}}' if len(calls) == 1 else '{"data":{"courses":[{"fullname":"synthetic"}]}}'
        return subprocess.CompletedProcess(command, 0, "MMU_RESULT:" + output + "\n", "")
    monkeypatch.setattr(subprocess, "run", fake)
    backend = EgoBackend(_test_origin="http://127.0.0.1:12345")
    params = {"classification":"all", "limit":1, "offset":0}
    assert backend.call("core_course_get_enrolled_courses_by_timeline_classification", params, _summary_only=True) == {"item_count":1}
    assert backend.call("core_course_get_enrolled_courses_by_timeline_classification", params)["courses"][0]["fullname"] == "synthetic"
    assert len(calls) == 2


@pytest.mark.parametrize("diagnostics, accepted", [
    ('{"stage":"moodle_ajax","http_status":429}', True),
    ('{"stage":"moodle_ajax","http_status":429,"raw_body":"unexpected"}', False),
])
def test_ego_transport_diagnostics_use_the_recovery_envelope(monkeypatch, tmp_path, diagnostics, accepted):
    import subprocess
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    payload = 'MMU_RESULT:{"error":"rate_limited","transport":' + diagnostics + '}\n'
    monkeypatch.setattr(subprocess, "run", lambda command, **_: subprocess.CompletedProcess(command, 0, payload, ""))
    backend = EgoBackend(_test_origin="http://127.0.0.1:12345")
    params = {"classification": "all", "limit": 1, "offset": 0}
    with pytest.raises(MoodleError) as error:
        backend.call("core_course_get_enrolled_courses_by_timeline_classification", params)
    assert error.value.code == ("rate_limited" if accepted else "ego_unavailable")
    assert error.value.transport == ({"stage": "moodle_ajax", "http_status": 429} if accepted else {})
    assert (tmp_path / "MMU-Academic-Agent" / "runtime" / "recovery-required").exists() is not accepted


@pytest.fixture(autouse=True)
def pinned_profile_for_mocked_tests(monkeypatch):
    from mmu_agent.ego_runtime import DESIGNATED_SPACE
    monkeypatch.setattr("mmu_agent.backends.dedicated_profile_id", lambda: "dedicated")
    monkeypatch.setattr("mmu_agent.backends.designated_binding", lambda: {"id": 9, "profileId": "dedicated", "name": DESIGNATED_SPACE})


def test_deadline_limit_over_50_rejected_without_backend(monkeypatch):
    monkeypatch.setattr(server, "execute", lambda *a, **kw: pytest.fail("must not call backend"))
    with pytest.raises(ValueError): server.get_deadlines(limit=51)
    with pytest.raises(MoodleError) as error:
        EgoBackend(_test_origin="http://127.0.0.1:12345").call("core_calendar_get_action_events_by_timesort", {"timesortfrom":0, "aftereventid":0, "limitnum":51})
    assert error.value.code == "invalid_arguments"


@pytest.mark.skip(reason="Space 2 automation disabled pending verifiable claim ownership")
def test_space2_backend_returns_control_after_read(monkeypatch, tmp_path):
    import subprocess
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("MMU_EGO_TARGET", "space2")
    monkeypatch.setattr("mmu_agent.backends.user_space_binding", lambda: {"id":2,"profileId":"selected"}, raising=False)
    calls=[]
    def fake(command, **kwargs):
        calls.append(command)
        output = 'MMU_RESULT:{"data":{"item_count":1},"claimedUserSpace":true}' if len(calls)==1 else 'MMU_FINISH:{"status":"returned"}'
        return subprocess.CompletedProcess(command,0,output+'\n','')
    monkeypatch.setattr(subprocess,"run",fake)
    assert EgoBackend().call("core_course_get_enrolled_courses_by_timeline_classification", {"classification":"all","limit":1,"offset":0}, _summary_only=True) == {"item_count":1}
    assert len(calls)==2
    assert not (tmp_path/"MMU-Academic-Agent"/"runtime"/"recovery-required").exists()


def test_space2_disabled_before_any_browser_operation(monkeypatch, tmp_path):
    import subprocess
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("MMU_EGO_TARGET", "space2")
    monkeypatch.setenv("MMU_BACKEND", "ego")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("browser must not be called"))
    with pytest.raises(MoodleError) as error:
        EgoBackend().call("core_course_get_enrolled_courses_by_timeline_classification", {"classification":"all", "limit":1, "offset":0})
    assert error.value.code == "space2_unavailable"


@pytest.mark.skip(reason="Space 2 automation disabled pending verifiable claim ownership")
def test_space2_cleanup_failure_is_fail_closed(monkeypatch, tmp_path):
    import subprocess
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("MMU_EGO_TARGET", "space2")
    monkeypatch.setattr("mmu_agent.backends.user_space_binding", lambda: {"id":2,"profileId":"selected"}, raising=False)
    calls=[]
    def fake(command, **kwargs):
        calls.append(command)
        output = 'MMU_RESULT:{"data":{"item_count":1},"claimedUserSpace":true}' if len(calls)==1 else 'MMU_FINISH:{"status":"failed"}'
        return subprocess.CompletedProcess(command,0,output+'\n','')
    monkeypatch.setattr(subprocess,"run",fake)
    with pytest.raises(MoodleError) as error:
        EgoBackend().call("core_course_get_enrolled_courses_by_timeline_classification", {"classification":"all","limit":1,"offset":0}, _summary_only=True)
    assert error.value.code == "recovery_required"
    assert (tmp_path/"MMU-Academic-Agent"/"runtime"/"recovery-required").exists()


@pytest.mark.skip(reason="Space 2 automation disabled pending verifiable claim ownership")
def test_space2_user_takeover_never_returns_data_and_pauses(monkeypatch, tmp_path):
    import subprocess
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path)); monkeypatch.setenv("MMU_EGO_TARGET", "space2")
    monkeypatch.setattr("mmu_agent.backends.user_space_binding", lambda: {"id":2,"profileId":"selected"}, raising=False)
    calls=[]
    def fake(command, **kwargs):
        calls.append(command)
        response = 'MMU_RESULT:{"data":{"item_count":1},"claimedUserSpace":true}' if len(calls)==1 else 'MMU_FINISH:{"status":"user_control"}'
        return subprocess.CompletedProcess(command,0,response+'\n','')
    monkeypatch.setattr(subprocess,"run",fake)
    backend = EgoBackend(); args={"classification":"all","limit":1,"offset":0}
    with pytest.raises(MoodleError) as error: backend.call("core_course_get_enrolled_courses_by_timeline_classification", args, _summary_only=True)
    assert error.value.code == "user_control"
    assert (tmp_path/"MMU-Academic-Agent"/"runtime"/"space2-user-control").exists()
    with pytest.raises(MoodleError) as error: backend.call("core_course_get_enrolled_courses_by_timeline_classification", args, _summary_only=True)
    assert error.value.code == "user_control" and len(calls) == 2


def test_snapshot_errors_carry_a_next_step_hint(monkeypatch):
    from mmu_agent.client import MoodleError as _Err
    monkeypatch.setenv("MMU_BACKEND", "snapshot")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "yes")
    monkeypatch.setenv("MMU_ALLOW_LOCAL_SNAPSHOT_MCP", "yes")

    def not_pinned(*args, **kwargs):
        raise _Err("account_not_pinned", "The Moodle account identity has not been confirmed locally.")
    monkeypatch.setattr(server.snapshot_client, "call", not_pinned)
    error = server.get_courses()["error"]
    assert error["code"] == "account_not_pinned"
    assert "mmu.cmd setup" in error["hint"] and "mmu.cmd doctor" in error["hint"]
    assert server.with_hint({"error": {"code": "something_else"}}) == {"error": {"code": "something_else"}}
