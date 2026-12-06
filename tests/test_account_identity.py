import pytest
from mmu_agent import account_identity as identity
from mmu_agent.client import MoodleError


@pytest.mark.parametrize("value", [0,-1,True,"0","01","+1","1 ","1.0","9007199254740992",[],None])
def test_invalid_user_ids_fail(value):
    with pytest.raises(ValueError): identity.canonical_user_id(value)


@pytest.mark.parametrize("value", [1,"1",42,"42",9007199254740991])
def test_canonical_user_ids(value):
    assert identity.canonical_user_id(value) == str(value)


def test_pin_requires_confirmation_and_refuses_account_change(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    class Store:
        value = None
        def get_password(self, *_): return self.value
        def set_password(self, *args): self.value=args[-1]
    store=Store(); monkeypatch.setattr(identity,"_store",lambda:store)
    with pytest.raises(MoodleError) as e: identity.save_pin(42)
    assert e.value.code == "confirmation_required" and store.value is None
    assert identity.save_pin(42,user_confirmed=True) == {"status":"account_pinned"}
    assert identity.load_pin() == "42"
    with pytest.raises(MoodleError) as e: identity.save_pin(43,user_confirmed=True)
    assert e.value.code == "account_mismatch" and store.value == "42"


def test_pin_fails_without_windows_credential_manager(monkeypatch):
    monkeypatch.setattr(identity.keyring,"get_keyring",lambda:object())
    with pytest.raises(MoodleError) as e: identity.load_pin()
    assert e.value.code == "credential_store"


def test_concurrent_enrollment_never_overwrites_first_pin(tmp_path):
    import os
    import subprocess
    import sys

    script = r'''
import sys, time
from pathlib import Path
from mmu_agent import account_identity as identity
from mmu_agent.client import MoodleError
path = Path(sys.argv[1])
class FakeStore:
    def get_password(self, *_):
        value = path.read_text() if path.exists() else None
        time.sleep(.3)
        return value
    def set_password(self, *args): path.write_text(args[-1])
identity._store = lambda: FakeStore()
try:
    identity.save_pin(sys.argv[2], user_confirmed=True)
    print('stored')
except MoodleError as error:
    print(error.code)
'''
    env = os.environ.copy()
    env["LOCALAPPDATA"] = str(tmp_path / "local")
    vault = tmp_path / "synthetic-vault"
    children = [subprocess.Popen([sys.executable, "-c", script, str(vault), value], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for value in ("42", "43")]
    results = [child.communicate(timeout=20) for child in children]
    assert all(child.returncode == 0 for child in children)
    assert sorted(out.strip() for out, _ in results) == ["account_mismatch", "stored"]
    assert vault.read_text() in {"42", "43"}
