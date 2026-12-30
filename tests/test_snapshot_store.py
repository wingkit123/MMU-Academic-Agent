import time
from types import SimpleNamespace

import pytest
import ntsecuritycon
import win32security

from mmu_agent import snapshot_store
from mmu_agent.snapshot_codec import empty_snapshot


def test_local_encrypted_snapshot_atomic_replacement(monkeypatch, tmp_path):
    monkeypatch.setattr(snapshot_store, "shell", SimpleNamespace(SHGetFolderPath=lambda *args: str(tmp_path)))
    now = int(time.time())
    data = empty_snapshot("42", attempted_at=now)
    data.update(synced_at=now, last_error=None, courses=[{"id": 1, "name": "synthetic course"}], coverage={"courses": "moodle_timeline_all_exhausted", "events": "moodle_action_events_window_only", "assignments": "visible_course_module_metadata_only", "materials": "visible_course_module_metadata_only", "announcements": "unsupported", "documents": "not_downloaded"}, window={"from": now, "to": now + 86400})
    snapshot_store._write_snapshot(data, "42")
    path = tmp_path / "MMU-Academic-Agent" / "snapshots" / "snapshot.bin"
    assert b"synthetic course" not in path.read_bytes()
    assert snapshot_store._read_snapshot("42") == data
    snapshot_store._set_paused("42", True)
    assert snapshot_store._read_snapshot("42")["paused"] is True
    with pytest.raises(ValueError, match="snapshot_paused"):
        snapshot_store._write_snapshot(data, "42")
    assert snapshot_store._read_snapshot("42")["paused"] is True
    snapshot_store._set_paused("42", False)
    assert snapshot_store._read_snapshot("42") == data
    older = {**data, "synced_at": now - 10, "last_attempt": now - 10}
    with pytest.raises(ValueError, match="snapshot_regression"):
        snapshot_store._write_snapshot(older, "42")
    assert snapshot_store._read_snapshot("42") == data
    with pytest.raises(ValueError):
        snapshot_store._read_snapshot("43")
    invalid = {**data, "unexpected": "do not persist"}
    with pytest.raises(ValueError):
        snapshot_store._write_snapshot(invalid, "42")
    assert snapshot_store._read_snapshot("42") == data
    path.write_bytes(b"corrupt")
    with pytest.raises(ValueError):
        snapshot_store._read_snapshot("42")


def test_directory_without_inheritable_acl_is_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(snapshot_store, "shell", SimpleNamespace(SHGetFolderPath=lambda *args: str(tmp_path)))
    directory = snapshot_store._private_directory()
    dacl = win32security.ACL()
    dacl.AddAccessAllowedAce(win32security.ACL_REVISION, ntsecuritycon.FILE_ALL_ACCESS, snapshot_store._user_sid())
    win32security.SetNamedSecurityInfo(str(directory), win32security.SE_FILE_OBJECT, win32security.DACL_SECURITY_INFORMATION | win32security.PROTECTED_DACL_SECURITY_INFORMATION, None, None, dacl, None)
    with pytest.raises(ValueError, match="snapshot_permissions_unsafe"):
        snapshot_store._private_directory()


def test_snapshot_with_additional_principal_is_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(snapshot_store, "shell", SimpleNamespace(SHGetFolderPath=lambda *args: str(tmp_path)))
    now = int(time.time())
    data = empty_snapshot("42", attempted_at=now)
    data.update(synced_at=now, last_error=None, coverage={"courses": "moodle_timeline_all_exhausted", "events": "moodle_action_events_window_only", "assignments": "visible_course_module_metadata_only", "materials": "visible_course_module_metadata_only", "announcements": "unsupported", "documents": "not_downloaded"}, window={"from": now, "to": now + 86400})
    snapshot_store._write_snapshot(data, "42")
    path = tmp_path / "MMU-Academic-Agent" / "snapshots" / "snapshot.bin"
    acl = win32security.ACL()
    acl.AddAccessAllowedAce(win32security.ACL_REVISION, ntsecuritycon.FILE_ALL_ACCESS, snapshot_store._user_sid())
    everyone = win32security.CreateWellKnownSid(win32security.WinWorldSid, None)
    acl.AddAccessAllowedAce(win32security.ACL_REVISION, ntsecuritycon.FILE_GENERIC_READ, everyone)
    win32security.SetNamedSecurityInfo(str(path), win32security.SE_FILE_OBJECT, win32security.DACL_SECURITY_INFORMATION | win32security.PROTECTED_DACL_SECURITY_INFORMATION, None, None, acl, None)
    with pytest.raises(ValueError, match="snapshot_permissions_unsafe"):
        snapshot_store._read_snapshot("42")


def test_elevated_admin_owner_accepted_by_non_elevated_reader_when_dacl_is_strict(monkeypatch, tmp_path):
    monkeypatch.setattr(snapshot_store, "shell", SimpleNamespace(SHGetFolderPath=lambda *args: str(tmp_path)))
    now = int(time.time())
    data = empty_snapshot("42", attempted_at=now)
    data.update(synced_at=now, last_error=None, coverage={"courses": "moodle_timeline_all_exhausted", "events": "moodle_action_events_window_only", "assignments": "visible_course_module_metadata_only", "materials": "visible_course_module_metadata_only", "announcements": "unsupported", "documents": "not_downloaded"}, window={"from": now, "to": now + 86400})
    snapshot_store._write_snapshot(data, "42")
    path = tmp_path / "MMU-Academic-Agent" / "snapshots" / "snapshot.bin"
    user_sid = snapshot_store._user_sid()
    admins_sid = snapshot_store._admins_sid()
    everyone_sid = win32security.CreateWellKnownSid(win32security.WinWorldSid, None)
    real_get_sec = win32security.GetNamedSecurityInfo

    class _FakeSec:
        def __init__(self, inner, owner):
            self._inner = inner
            self._owner = owner

        def GetSecurityDescriptorOwner(self):
            return self._owner

        def GetSecurityDescriptorDacl(self):
            return self._inner.GetSecurityDescriptorDacl()

        def GetSecurityDescriptorControl(self):
            return self._inner.GetSecurityDescriptorControl()

    # Simulate a non-elevated Task Scheduler process (TokenOwner == TokenUser) reading a file
    # whose owner is BUILTIN\Administrators because an elevated process wrote it earlier.
    monkeypatch.setattr(snapshot_store, "_token_owner_sid", lambda: user_sid)
    monkeypatch.setattr(
        win32security,
        "GetNamedSecurityInfo",
        lambda p, *a, **kw: _FakeSec(real_get_sec(p, *a, **kw), admins_sid if p == str(path) else user_sid),
    )
    assert snapshot_store._read_snapshot("42") == data

    # Any other unexpected owner (e.g. Everyone) is still rejected even with a strict DACL.
    monkeypatch.setattr(
        win32security,
        "GetNamedSecurityInfo",
        lambda p, *a, **kw: _FakeSec(real_get_sec(p, *a, **kw), everyone_sid if p == str(path) else user_sid),
    )
    with pytest.raises(ValueError, match="snapshot_permissions_unsafe"):
        snapshot_store._read_snapshot("42")
