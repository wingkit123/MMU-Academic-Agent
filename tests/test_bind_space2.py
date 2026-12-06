import json
import subprocess
import pytest
from mmu_agent import bind_space2
from mmu_agent.client import MoodleError


def fake_cli(monkeypatch, profile="profile-a"):
    value = "MMU_BIND:" + json.dumps([{"id":2,"profileId":profile}]) + "\n"
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a[0], 0, value, ""))


def test_binding_is_local_and_never_prints_profile(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path)); fake_cli(monkeypatch)
    assert bind_space2.bind() == {"status":"bound"}
    path=tmp_path/"MMU-Academic-Agent"/"runtime"/"user-space-2.json"
    assert json.loads(path.read_text()) == {"id":2,"profileId":"profile-a"}
    assert bind_space2.bind() == {"status":"bound"}


def test_binding_change_does_not_overwrite(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path)); fake_cli(monkeypatch)
    bind_space2.bind(); fake_cli(monkeypatch,"profile-b")
    with pytest.raises(MoodleError) as error: bind_space2.bind()
    assert error.value.code == "space_binding_changed"
    path=tmp_path/"MMU-Academic-Agent"/"runtime"/"user-space-2.json"
    assert json.loads(path.read_text())["profileId"] == "profile-a"
