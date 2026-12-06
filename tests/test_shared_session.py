import json
import subprocess
import pytest
from mmu_agent.client import MoodleError
from mmu_agent import shared_session
from mmu_agent.ego_runtime import shared_space_binding
from mmu_agent.backends import EgoBackend
from mmu_agent.ego_metadata_probe import probe


def test_create_binds_only_identifiers_under_local_runtime(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(shared_session, "user_space_binding", lambda: {"id": 2, "profileId": "selected"})
    monkeypatch.setattr(subprocess, "run", lambda args, **kwargs: subprocess.CompletedProcess(args, 0, 'MMU_SHARED:{"status":"created","id":9}\n', ''))
    assert shared_session.create() == {"status": "created_blank"}
    path = tmp_path / "MMU-Academic-Agent" / "runtime" / "shared-space.json"
    result = json.loads(path.read_text())
    assert result["id"] == 9 and result["profileId"] == "selected"
    assert not (path.parent / "recovery-required").exists()
    assert not (path.parent / "shared-pending.json").exists()
    monkeypatch.setattr("mmu_agent.ego_runtime.user_space_binding", lambda: {"id": 2, "profileId": "selected"})
    assert shared_space_binding() == result
    with pytest.raises(MoodleError, match="already bound"):
        shared_session.create()


def test_uncertain_creation_keeps_recovery_marker(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(shared_session, "user_space_binding", lambda: {"id": 2, "profileId": "selected"})
    monkeypatch.setattr(subprocess, "run", lambda args, **kwargs: subprocess.CompletedProcess(args, 0, 'MMU_SHARED:{"error":"space_unavailable"}\n', ''))
    with pytest.raises(MoodleError) as error: shared_session.create()
    assert error.value.code == "recovery_required"
    assert (tmp_path / "MMU-Academic-Agent" / "runtime" / "recovery-required").exists()
    pending = json.loads((tmp_path / "MMU-Academic-Agent" / "runtime" / "shared-pending.json").read_text())
    assert pending["name"].startswith("MMU Academic shared-") and pending["profileId"] == "selected"


def test_shared_user_control_latches_across_requests(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("MMU_BACKEND", "ego"); monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("MMU_EGO_TARGET", "shared_session")
    monkeypatch.setattr("mmu_agent.backends.shared_space_binding", lambda: {"id": 9, "profileId": "selected", "name": "MMU Academic shared-" + "a" * 32})
    calls = []
    def fake(args, **kwargs):
        calls.append(1)
        return subprocess.CompletedProcess(args, 0, 'MMU_RESULT:{"error":"user_control"}\n', '')
    monkeypatch.setattr(subprocess, "run", fake)
    backend = EgoBackend()
    args = {"classification": "all", "limit": 1, "offset": 0}
    for _ in range(2):
        with pytest.raises(MoodleError) as error:
            backend.call("core_course_get_enrolled_courses_by_timeline_classification", args)
        assert error.value.code == "user_control"
    assert len(calls) == 1


def test_shared_metadata_probe_never_accesses_browser_while_paused(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("MMU_BACKEND", "ego"); monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes"); monkeypatch.setenv("MMU_EGO_TARGET", "shared_session")
    directory = tmp_path / "MMU-Academic-Agent" / "runtime"; directory.mkdir(parents=True)
    (directory / "shared-user-control").write_text("paused")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("must not access browser"))
    with pytest.raises(MoodleError) as error: probe()
    assert error.value.code == "user_control"


@pytest.mark.parametrize("payload", ['{}', '{"error":[]}', '{"status":"ok","courses_sampled":1,"assignments":true,"resources":0,"coverage":"visible_module_metadata_only"}'])
def test_shared_metadata_probe_keeps_recovery_on_invalid_envelopes(monkeypatch, tmp_path, payload):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("MMU_BACKEND", "ego"); monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes"); monkeypatch.setenv("MMU_EGO_TARGET", "shared_session")
    monkeypatch.setattr("mmu_agent.backends.shared_space_binding", lambda: {"id":9,"profileId":"selected","name":"bound"})
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(args, 0, 'MMU_RESULT:' + payload + '\n', ''))
    with pytest.raises(MoodleError) as error: probe()
    assert error.value.code == "ego_unavailable"
    assert (tmp_path / "MMU-Academic-Agent" / "runtime" / "recovery-required").exists()


@pytest.mark.parametrize("status,resumed", [("agent_control", True), ("user_control", False)])
def test_explicit_resume_requires_confirmed_matching_agent_control(monkeypatch, tmp_path, status, resumed):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(shared_session, "shared_space_binding", lambda: {"id": 9, "profileId": "selected", "name": "MMU Academic shared-" + "a" * 32})
    directory = tmp_path / "MMU-Academic-Agent" / "runtime"
    directory.mkdir(parents=True)
    latch = directory / "shared-user-control"; latch.write_text("paused")
    calls = []
    def fake(args, **kwargs):
        calls.append(1)
        return subprocess.CompletedProcess(args, 0, 'MMU_SHARED_RESUME:' + json.dumps({"status": status}) + '\n', '')
    monkeypatch.setattr(subprocess, "run", fake)
    with pytest.raises(MoodleError) as error: shared_session.resume()
    assert error.value.code == "confirmation_required" and not calls and latch.exists()
    if resumed:
        assert shared_session.resume(user_finished=True) == {"status": "resumed"}
    else:
        with pytest.raises(MoodleError) as error: shared_session.resume(user_finished=True)
        assert error.value.code == "user_control"
    assert latch.exists() is not resumed


def test_uncertain_resume_preserves_recovery_marker(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(shared_session, "shared_space_binding", lambda: {"id": 9, "profileId": "selected", "name": "MMU Academic shared-" + "a" * 32})
    directory = tmp_path / "MMU-Academic-Agent" / "runtime"; directory.mkdir(parents=True)
    (directory / "shared-user-control").write_text("paused")
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(args, 0, 'MMU_SHARED_RESUME:{"status":"uncertain"}\n', ''))
    with pytest.raises(MoodleError) as error: shared_session.resume(user_finished=True)
    assert error.value.code == "recovery_required"
    assert (directory / "shared-user-control").exists() and (directory / "recovery-required").exists()


def test_finished_space_remains_paused_without_recovery_error(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(shared_session, "shared_space_binding", lambda: {"id":9,"profileId":"selected","name":"bound"})
    directory = tmp_path / "MMU-Academic-Agent" / "runtime"; directory.mkdir(parents=True)
    (directory / "shared-user-control").write_text("paused")
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(args,0,'MMU_SHARED_RESUME:{"status":"finished_space_unavailable"}\n',''))
    with pytest.raises(MoodleError) as error: shared_session.resume(user_finished=True)
    assert error.value.code == "finished_space_unavailable"
    assert (directory / "shared-user-control").exists() and not (directory / "recovery-required").exists()


@pytest.mark.parametrize("status,success", [("handed_off", True), ("uncertain", False)])
def test_handoff_keeps_latch_and_blocks_on_uncertainty(monkeypatch, tmp_path, status, success):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(shared_session, "shared_space_binding", lambda: {"id": 9, "profileId": "selected", "name": "MMU Academic shared-" + "a" * 32})
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(args, 0, 'MMU_SHARED_HANDOFF:' + json.dumps({"status":status}) + '\n', ''))
    if success: assert shared_session.handoff() == {"status":"handed_off"}
    else:
        with pytest.raises(MoodleError) as error: shared_session.handoff()
        assert error.value.code == "recovery_required"
    directory = tmp_path / "MMU-Academic-Agent" / "runtime"
    assert (directory / "shared-user-control").exists()
    assert (directory / "recovery-required").exists() is not success


def test_handoff_start_failure_rolls_back_only_new_markers(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(shared_session, "shared_space_binding", lambda: {"id": 9, "profileId": "selected", "name": "MMU Academic shared-" + "a" * 32})
    def fail(*args, **kwargs): raise FileNotFoundError()
    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(MoodleError) as error: shared_session.handoff()
    assert error.value.code == "ego_unavailable"
    directory = tmp_path / "MMU-Academic-Agent" / "runtime"
    assert not (directory / "shared-user-control").exists() and not (directory / "recovery-required").exists()


def test_handoff_latch_write_failure_leaves_recovery_marker(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(shared_session, "shared_space_binding", lambda: {"id": 9, "profileId": "selected", "name": "MMU Academic shared-" + "a" * 32})
    def fail(): raise OSError("synthetic failure")
    monkeypatch.setattr(shared_session, "hold_shared_session", fail)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("must not start browser"))
    with pytest.raises(MoodleError) as error: shared_session.handoff()
    assert error.value.code == "recovery_required"
    directory = tmp_path / "MMU-Academic-Agent" / "runtime"
    assert (directory / "recovery-required").exists()


def test_creation_pending_write_failure_leaves_recovery_marker(monkeypatch, tmp_path):
    from pathlib import Path
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(shared_session, "user_space_binding", lambda: {"id": 2, "profileId": "selected"})
    original = Path.open
    def fake_open(path, *args, **kwargs):
        if path.name == "shared-pending.json": raise OSError("synthetic failure")
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "open", fake_open)
    with pytest.raises(MoodleError) as error: shared_session.create()
    assert error.value.code == "recovery_required"
    assert (tmp_path / "MMU-Academic-Agent" / "runtime" / "recovery-required").exists()


def test_archive_preserves_paused_binding_without_browser_access(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    directory = tmp_path / "MMU-Academic-Agent" / "runtime"; directory.mkdir(parents=True)
    binding = {"id":9,"profileId":"selected","name":"MMU Academic shared-" + "a" * 32}
    (directory / "user-space-2.json").write_text(json.dumps({"id":2,"profileId":"selected"}))
    (directory / "shared-space.json").write_text(json.dumps(binding))
    (directory / "shared-user-control").write_text("paused")
    monkeypatch.setattr(subprocess,"run",lambda *a,**k:pytest.fail("must not access browser"))
    with pytest.raises(MoodleError) as error: shared_session.archive_binding()
    assert error.value.code == "confirmation_required"
    with pytest.raises(MoodleError) as error: shared_session.archive_binding(confirmed=True)
    assert error.value.code == "confirmation_required"
    result = shared_session.archive_binding(confirmed=True,user_finished=True)
    assert result["status"] == "archived" and result["browser_unchanged"] is True
    archives = list(directory.glob("shared-archive-*.json"))
    assert len(archives) == 1 and json.loads(archives[0].read_text()) == {"binding":binding,"paused":True}
    assert not (directory / "shared-space.json").exists() and not (directory / "shared-user-control").exists()
    assert not (directory / "recovery-required").exists()
    assert shared_session.restore_binding(result["archive_id"],confirmed=True) == {"status":"restored_paused","browser_unchanged":True}
    assert json.loads((directory / "shared-space.json").read_text()) == binding
    assert (directory / "shared-user-control").exists() and archives[0].exists()


@pytest.mark.parametrize("identifier", ["../secret", "A" * 32, "a" * 31, None])
def test_restore_rejects_untrusted_archive_identifiers(tmp_path, monkeypatch, identifier):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    with pytest.raises(MoodleError) as error: shared_session.restore_binding(identifier,confirmed=True)
    assert error.value.code == "invalid_arguments"


def test_archive_fails_closed_if_archive_write_fails(monkeypatch, tmp_path):
    from pathlib import Path
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    directory = tmp_path / "MMU-Academic-Agent" / "runtime"; directory.mkdir(parents=True)
    binding = {"id":9,"profileId":"selected","name":"MMU Academic shared-" + "a" * 32}
    (directory / "user-space-2.json").write_text(json.dumps({"id":2,"profileId":"selected"}))
    (directory / "shared-space.json").write_text(json.dumps(binding), encoding="utf-8-sig")
    (directory / "shared-user-control").write_text("paused")
    original = Path.open
    def fail_archive(path, *args, **kwargs):
        if path.name.startswith("shared-archive-"): raise OSError("synthetic")
        return original(path,*args,**kwargs)
    monkeypatch.setattr(Path,"open",fail_archive)
    with pytest.raises(MoodleError) as error: shared_session.archive_binding(confirmed=True,user_finished=True)
    assert error.value.code == "recovery_required"
    assert (directory / "shared-space.json").exists() and (directory / "shared-user-control").exists()
    assert (directory / "shared-archive-intent.json").exists()
    monkeypatch.setattr(Path,"open",original)
    intent = json.loads((directory / "shared-archive-intent.json").read_text())
    assert shared_session.recover_archive(intent["archive_id"],confirmed=True)["status"] == "recovered_paused"


def test_archive_interruption_after_binding_removal_keeps_archive_and_recovery(monkeypatch, tmp_path):
    from pathlib import Path
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    directory = tmp_path / "MMU-Academic-Agent" / "runtime"; directory.mkdir(parents=True)
    binding = {"id":9,"profileId":"selected","name":"MMU Academic shared-" + "a" * 32}
    (directory / "user-space-2.json").write_text(json.dumps({"id":2,"profileId":"selected"}))
    (directory / "shared-space.json").write_text(json.dumps(binding))
    (directory / "shared-user-control").write_text("paused")
    original = Path.unlink
    def fail_latch(path, *args, **kwargs):
        if path.name == "shared-user-control": raise OSError("synthetic")
        return original(path,*args,**kwargs)
    monkeypatch.setattr(Path,"unlink",fail_latch)
    with pytest.raises(MoodleError) as error: shared_session.archive_binding(confirmed=True,user_finished=True)
    assert error.value.code == "recovery_required"
    archives=list(directory.glob("shared-archive-" + "?"*32 + ".json"))
    assert len(archives)==1 and json.loads(archives[0].read_text()) == {"binding":binding,"paused":True}
    assert not (directory / "shared-space.json").exists()
    assert (directory / "shared-user-control").exists() and (directory / "shared-archive-intent.json").exists()
    intent = json.loads((directory / "shared-archive-intent.json").read_text())
    assert shared_session.recover_archive(intent["archive_id"],confirmed=True) == {"status":"recovered_paused","browser_unchanged":True}
    assert json.loads((directory / "shared-space.json").read_text()) == binding
    assert (directory / "shared-user-control").exists() and not (directory / "shared-archive-intent.json").exists()


def test_archive_recovery_does_not_clear_unrelated_recovery(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    directory = tmp_path / "MMU-Academic-Agent" / "runtime"; directory.mkdir(parents=True)
    (directory / "recovery-required").write_text("other operation")
    with pytest.raises(MoodleError) as error: shared_session.recover_archive("a"*32, confirmed=True)
    assert error.value.code == "recovery_required" and (directory / "recovery-required").exists()


def test_archive_recovery_never_clears_later_browser_marker(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    directory = tmp_path / "MMU-Academic-Agent" / "runtime"; directory.mkdir(parents=True)
    binding = {"id":9,"profileId":"selected","name":"MMU Academic shared-" + "a" * 32}
    (directory / "user-space-2.json").write_text(json.dumps({"id":2,"profileId":"selected"}))
    (directory / "shared-archive-intent.json").write_text(json.dumps({"operation":"archive","archive_id":"a"*32,"binding":binding}))
    (directory / "recovery-required").write_text("browser timeout")
    with pytest.raises(MoodleError) as error: shared_session.recover_archive("a"*32,confirmed=True)
    assert error.value.code == "recovery_required"
    assert (directory / "recovery-required").read_text() == "browser timeout"
    assert (directory / "shared-archive-intent.json").exists() and not (directory / "shared-space.json").exists()


def test_interrupted_restore_recovers_to_paused_state(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    directory = tmp_path / "MMU-Academic-Agent" / "runtime"; directory.mkdir(parents=True)
    binding = {"id":9,"profileId":"selected","name":"MMU Academic shared-" + "a" * 32}
    (directory / "user-space-2.json").write_text(json.dumps({"id":2,"profileId":"selected"}))
    (directory / "shared-space.json").write_text(json.dumps(binding))
    (directory / "shared-user-control").write_text("paused")
    archive_id = shared_session.archive_binding(confirmed=True,user_finished=True)["archive_id"]
    original = shared_session.hold_shared_session
    def fail(): raise OSError("synthetic")
    monkeypatch.setattr(shared_session, "hold_shared_session", fail)
    with pytest.raises(MoodleError) as error: shared_session.restore_binding(archive_id,confirmed=True)
    assert error.value.code == "recovery_required" and not (directory / "shared-space.json").exists()
    assert (directory / "shared-archive-intent.json").exists()
    monkeypatch.setattr(shared_session, "hold_shared_session", original)
    assert shared_session.recover_archive(archive_id,confirmed=True)["status"] == "recovered_paused"
    assert json.loads((directory / "shared-space.json").read_text()) == binding
    assert (directory / "shared-user-control").exists() and not (directory / "shared-archive-intent.json").exists()


def test_archive_rejects_unexpected_binding_fields_before_mutation(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    directory = tmp_path / "MMU-Academic-Agent" / "runtime"; directory.mkdir(parents=True)
    (directory / "user-space-2.json").write_text(json.dumps({"id":2,"profileId":"selected"}))
    binding = {"id":9,"profileId":"selected","name":"MMU Academic shared-" + "a" * 32,"unexpected":True}
    (directory / "shared-space.json").write_text(json.dumps(binding))
    (directory / "shared-user-control").write_text("paused")
    with pytest.raises(MoodleError) as error: shared_session.archive_binding(confirmed=True,user_finished=True)
    assert error.value.code == "space_not_configured"
    assert json.loads((directory / "shared-space.json").read_text()) == binding
    assert not (directory / "recovery-required").exists()
