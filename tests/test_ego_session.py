import subprocess
import pytest
from mmu_agent.client import MoodleError
from mmu_agent.ego_session import session_action

@pytest.mark.parametrize("backend,allowed", [(None, None), ("mock", "yes"), ("ego", "no"), (None, "yes")])
def test_session_rejects_without_both_gates(monkeypatch, backend, allowed):
    for name, value in (("MMU_BACKEND", backend), ("MMU_ALLOW_REAL_DATA", allowed)):
        if value is None: monkeypatch.delenv(name, raising=False)
        else: monkeypatch.setenv(name, value)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("must not launch browser"))
    with pytest.raises(MoodleError) as error: session_action("prepare")
    assert error.value.code == "real_data_disabled"


@pytest.mark.parametrize("action", ["resume", "claim"])
def test_control_change_requires_explicit_user_return(monkeypatch, action):
    monkeypatch.setenv("MMU_BACKEND", "ego")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("must not launch browser"))
    with pytest.raises(MoodleError) as error: session_action(action)
    assert error.value.code == "invalid_action"


def test_session_action_returns_only_sanitized_status(monkeypatch, tmp_path):
    monkeypatch.setenv("MMU_BACKEND", "ego")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a[0], 0, "MMU_SESSION:{\"status\":\"handed_off\"}\n", "secret debug output"))
    assert session_action("prepare") == {"status": "handed_off"}
    assert not list((tmp_path / "MMU-Academic-Agent" / "runtime").glob("*.mjs"))


def test_explicit_resume_clears_dedicated_review_latch(monkeypatch, tmp_path):
    monkeypatch.setenv("MMU_BACKEND", "ego")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    runtime = tmp_path / "MMU-Academic-Agent" / "runtime"
    runtime.mkdir(parents=True)
    latch = runtime / "dedicated-session-review"
    latch.write_text("requires explicit resume")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a[0], 0, 'MMU_SESSION:{"status":"agent_control"}\n', ""))
    assert session_action("resume", user_finished=True) == {"status": "agent_control"}
    assert not latch.exists()


@pytest.mark.parametrize("payload", ["{}", '{"status":"unexpected"}', '{"status":"agent_control"}', '{"error":"unknown"}', '{"error":"user_control","extra":"private"}'])
def test_uncertain_session_result_retains_recovery_marker(monkeypatch, tmp_path, payload):
    monkeypatch.setenv("MMU_BACKEND", "ego")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a[0], 0, "MMU_SESSION:" + payload + "\n", ""))
    with pytest.raises(MoodleError) as error:
        session_action("prepare")
    assert error.value.code == "recovery_required"
    assert (tmp_path / "MMU-Academic-Agent" / "runtime" / "recovery-required").exists()


@pytest.mark.parametrize("action,code", [("prepare", "space_mismatch"), ("recover", "wrong_page"), ("resume", "space_mismatch")])
def test_session_error_after_possible_mutation_retains_recovery_marker(monkeypatch, tmp_path, action, code):
    monkeypatch.setenv("MMU_BACKEND", "ego")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a[0], 0, 'MMU_SESSION:{"error":"' + code + '"}\n', ""))
    with pytest.raises(MoodleError):
        session_action(action, user_finished=True)
    assert (tmp_path / "MMU-Academic-Agent" / "runtime" / "recovery-required").exists()


@pytest.mark.parametrize("action", ["resume", "claim"])
@pytest.mark.parametrize("dedicated_read", [True, False])
def test_explicit_return_recovers_only_a_known_dedicated_read(monkeypatch, tmp_path, dedicated_read, action):
    from mmu_agent.ego_runtime import DESIGNATED_BINDING, mark_operation, runtime_dir, store_designated_binding
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("MMU_BACKEND", "ego")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    store_designated_binding(DESIGNATED_BINDING)
    mark_operation(dedicated_read=dedicated_read)
    def resume(command, **kwargs):
        assert dedicated_read
        return subprocess.CompletedProcess(command, 0, 'MMU_SESSION:{"status":"agent_control"}\n', "")
    monkeypatch.setattr(subprocess, "run", resume)
    marker = runtime_dir() / "recovery-required"
    if dedicated_read:
        assert session_action(action, user_finished=True) == {"status": "agent_control"}
        assert not marker.exists()
    else:
        with pytest.raises(MoodleError) as error:
            session_action(action, user_finished=True)
        assert error.value.code == "recovery_required" and marker.exists()


@pytest.mark.parametrize("action", ["resume", "claim"])
@pytest.mark.parametrize("blocker", ["missing_binding", "archive_intent"])
def test_return_does_not_clear_unverifiable_recovery(monkeypatch, tmp_path, action, blocker):
    from mmu_agent.ego_runtime import DESIGNATED_BINDING, mark_operation, runtime_dir, store_designated_binding
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("MMU_BACKEND", "ego")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    if blocker == "archive_intent":
        store_designated_binding(DESIGNATED_BINDING)
        (runtime_dir() / "shared-archive-intent.json").write_text("{}")
    mark_operation(dedicated_read=True)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("must not launch browser"))
    with pytest.raises(MoodleError) as error:
        session_action(action, user_finished=True)
    assert error.value.code == "recovery_required"
    assert (runtime_dir() / "recovery-required").exists()

