import os
import subprocess
import sys
import pytest
from mmu_agent.client import MoodleError
from mmu_agent.ego_runtime import browser_lock, mark_timeout
from mmu_agent.backends import EgoBackend


def test_cross_process_lock_rejects_overlap(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    code = "from mmu_agent.ego_runtime import browser_lock; from mmu_agent.client import MoodleError\ntry:\n with browser_lock(timeout=.2): print('acquired')\nexcept MoodleError as e: print(e.code)"
    with browser_lock():
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=10, check=True, env=os.environ.copy())
    assert result.stdout.strip() == "browser_busy"
    with browser_lock(timeout=.2):
        pass


def test_timeout_requires_recovery(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("ego-browser", 25)
    monkeypatch.setattr(subprocess, "run", timeout)
    client = EgoBackend(_test_origin="http://127.0.0.1:12345")
    params = {"classification": "all", "limit": 25, "offset": 0}
    with pytest.raises(MoodleError) as exc:
        client.call("core_course_get_enrolled_courses_by_timeline_classification", params)
    assert exc.value.code == "recovery_required"
    with pytest.raises(MoodleError) as exc:
        client.call("core_course_get_enrolled_courses_by_timeline_classification", params)
    assert exc.value.code == "recovery_required"
    assert not list((tmp_path / "MMU-Academic-Agent" / "runtime").glob("*.mjs"))

def test_rate_limit_shared_between_processes(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    # Compare the request timestamps the processes record, not when each one printed: the gap between
    # writing and printing plus the ~16 ms Windows timer made the old 0.59 s bound flaky.
    code = "from mmu_agent.ego_runtime import browser_lock,rate_limit_wait\nwith browser_lock():\n rate_limit_wait(.6)"
    stamp = tmp_path / "MMU-Academic-Agent" / "runtime" / "last-request"
    subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=10, check=True, env=os.environ.copy())
    first = float(stamp.read_text(encoding="ascii"))
    subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=10, check=True, env=os.environ.copy())
    second = float(stamp.read_text(encoding="ascii"))
    assert second - first >= 0.6 - 0.05


def test_unexpected_process_death_leaves_recovery_gate(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    code = "import os; from mmu_agent.ego_runtime import browser_lock,mark_operation\nwith browser_lock():\n mark_operation(); os._exit(17)"
    child = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=10, env=os.environ.copy())
    assert child.returncode == 17
    with pytest.raises(MoodleError) as error:
        with browser_lock(timeout=.5): pass
    assert error.value.code == "recovery_required"


@pytest.fixture(autouse=True)
def pinned_profile_for_mocked_tests(monkeypatch):
    monkeypatch.setattr("mmu_agent.backends.dedicated_profile_id", lambda: "dedicated")


def test_validate_designated_binding_allows_shared_suffix_but_rejects_foreign(monkeypatch):
    from mmu_agent.ego_runtime import validate_designated_binding
    monkeypatch.delenv("MMU_EGO_SPACE_NAME", raising=False)
    shared = {"id": 2, "profileId": "Profile 1", "name": "MMU Academic shared-abc123"}
    assert validate_designated_binding(shared) == shared
    for bad in (
        {"id": 3, "profileId": "Profile 1", "name": "MMU Academic"},
        {"id": 2, "profileId": "Profile 2", "name": "MMU Academic"},
        {"id": 2, "profileId": "Profile 1", "name": "Personal Space"},
        {"id": 2, "profileId": "Profile 1", "name": "MMU Academic", "extra": True},
    ):
        with pytest.raises(MoodleError) as exc:
            validate_designated_binding(bad)
        assert exc.value.code == "space_mismatch"
