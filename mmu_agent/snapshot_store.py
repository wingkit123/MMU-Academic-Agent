"""Local encrypted snapshot storage; no browser acquisition or MCP registration."""
import os
from pathlib import Path
import tempfile
import time
import msvcrt
from contextlib import contextmanager

import ntsecuritycon
import win32api
import win32con
import win32security
from win32com.shell import shell, shellcon

from .snapshot_codec import decrypt_snapshot, empty_snapshot, encrypt_snapshot
from .local_fs import atomic_replace


def _user_sid():
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32security.TOKEN_QUERY)
    return win32security.GetTokenInformation(token, win32security.TokenUser)[0]


def _token_owner_sid():
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32security.TOKEN_QUERY)
    return win32security.GetTokenInformation(token, win32security.TokenOwner)


def _admins_sid():
    return win32security.CreateWellKnownSid(win32security.WinBuiltinAdministratorsSid, None)


def _check_path(path):
    path = Path(os.path.abspath(path))
    for component in (path, *path.parents):
        try:
            attributes = os.lstat(component).st_file_attributes
        except FileNotFoundError:
            continue
        if attributes & win32con.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("snapshot_path_unsafe")
    for name, value in os.environ.items():
        if name.lower().startswith("onedrive") and value:
            root = Path(os.path.abspath(value))
            if path == root or root in path.parents:
                raise ValueError("snapshot_path_unsafe")
    return path


def _check_acl(path, sid, *, directory=False):
    _check_path(path)
    security = win32security.GetNamedSecurityInfo(str(path), win32security.SE_FILE_OBJECT, win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION)
    acl = security.GetSecurityDescriptorDacl()
    control, _ = security.GetSecurityDescriptorControl()
    # Elevated Windows processes assign TokenOwner (BUILTIN\Administrators) to new files/dirs
    # while TokenUser remains the signed-in user. A later non-elevated process (e.g. Task Scheduler)
    # has TokenOwner == sid and still needs to read those files; DACL below strictly restricts
    # access to sid.
    if security.GetSecurityDescriptorOwner() not in (sid, _token_owner_sid(), _admins_sid()) or acl is None or acl.GetAceCount() != 1:
        raise ValueError("snapshot_permissions_unsafe")
    ace = acl.GetAce(0)
    flags = ace[0][1]
    required = win32security.OBJECT_INHERIT_ACE | win32security.CONTAINER_INHERIT_ACE
    if ace[0][0] != win32security.ACCESS_ALLOWED_ACE_TYPE or ace[2] != sid or ace[1] != ntsecuritycon.FILE_ALL_ACCESS:
        raise ValueError("snapshot_permissions_unsafe")
    if directory and (not (control & win32security.SE_DACL_PROTECTED) or flags & required != required or flags & win32security.INHERIT_ONLY_ACE):
        raise ValueError("snapshot_permissions_unsafe")


def _private_directory(*, create=True):
    base = Path(shell.SHGetFolderPath(0, shellcon.CSIDL_LOCAL_APPDATA, 0, 0))
    parent = _check_path(base / "MMU-Academic-Agent")
    path = _check_path(parent / "snapshots")
    sid = _user_sid()
    if not create:
        path.lstat()
        _check_acl(path, sid, directory=True)
        return path
    parent.mkdir(exist_ok=True)
    try:
        path.mkdir()
    except FileExistsError:
        pass
    else:
        dacl = win32security.ACL()
        dacl.AddAccessAllowedAceEx(win32security.ACL_REVISION, win32security.OBJECT_INHERIT_ACE | win32security.CONTAINER_INHERIT_ACE, ntsecuritycon.FILE_ALL_ACCESS, sid)
        win32security.SetNamedSecurityInfo(str(path), win32security.SE_FILE_OBJECT, win32security.DACL_SECURITY_INFORMATION | win32security.PROTECTED_DACL_SECURITY_INFORMATION, None, None, dacl, None)
    _check_acl(path, sid, directory=True)
    return _check_path(path)


@contextmanager
def _snapshot_lock(directory, name):
    lock_path = _check_path(directory / name)
    with lock_path.open("a+b") as stream:
        _check_acl(Path(stream.name), _user_sid())
        if os.fstat(stream.fileno()).st_size == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        # Only sibling portal writers may queue. Acquisition and manual operations stay fail-fast.
        wait = name == "snapshot.lock" and os.getenv("MMU_PORTAL_GROUP") == "1"
        deadline = time.monotonic() + (2 if wait else 0)
        while True:
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise ValueError("snapshot_busy") from None
                time.sleep(0.05)
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def _write_lock(directory):
    return _snapshot_lock(directory, "snapshot.lock")


def _acquisition_lock():
    return _snapshot_lock(_private_directory(), "acquisition.lock")


def _periodic_lock():
    return _snapshot_lock(_private_directory(), "periodic.lock")


def _write_snapshot(data, account_id):
    encrypted = encrypt_snapshot(data, account_id)
    directory = _private_directory()
    with _write_lock(directory):
        try:
            existing = _read_snapshot(account_id)
        except FileNotFoundError:
            existing = None
        if (existing is not None and existing["paused"]) or data["paused"]:
            raise ValueError("snapshot_paused")
        if existing is not None and (data["synced_at"] < existing["synced_at"] or data["last_attempt"] < existing["last_attempt"]):
            raise ValueError("snapshot_regression")
        _replace_encrypted(directory, encrypted)


def _record_sync_failure(account_id, error_code, attempted_at):
    directory = _private_directory()
    with _write_lock(directory):
        try:
            current = _read_snapshot(account_id)
        except FileNotFoundError:
            current = empty_snapshot(account_id, attempted_at=attempted_at, error=error_code)
        if current["paused"]:
            raise ValueError("snapshot_paused")
        current["last_attempt"] = max(current["last_attempt"], attempted_at)
        current["last_error"] = error_code
        _replace_encrypted(directory, encrypt_snapshot(current, account_id))


def _replace_encrypted(directory, encrypted, *, filename="snapshot.bin"):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, prefix="snapshot-", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            sid = _user_sid()
            if _token_owner_sid() != sid:
                try:
                    win32security.SetNamedSecurityInfo(
                        str(temporary),
                        win32security.SE_FILE_OBJECT,
                        win32security.OWNER_SECURITY_INFORMATION,
                        sid,
                        None,
                        None,
                        None,
                    )
                except win32security.error:
                    pass
            _check_acl(temporary, sid)
            stream.write(encrypted)
            stream.flush()
            os.fsync(stream.fileno())
        atomic_replace(temporary, directory / filename)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _set_paused(account_id, paused):
    if type(paused) is not bool:
        raise ValueError("invalid_snapshot")
    directory = _private_directory()
    with _write_lock(directory):
        current = _read_snapshot(account_id)
        current["paused"] = paused
        _replace_encrypted(directory, encrypt_snapshot(current, account_id))


def _read_snapshot(account_id):
    path = _private_directory(create=False) / "snapshot.bin"
    os.lstat(path)
    _check_acl(path, _user_sid())
    with path.open("rb") as stream:
        encrypted = stream.read(1_004_097)
    return decrypt_snapshot(encrypted, account_id)
