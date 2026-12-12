"""User-only, atomic DPAPI files alongside (less restricted) runtime logs."""
import json
import os
import tempfile
from pathlib import Path

import ntsecuritycon
import win32crypt
import win32security as security

from .ego_runtime import runtime_dir
from .local_fs import AppDataRedirectedError, atomic_replace, final_path, is_package_redirect
from .snapshot_store import _check_acl, _check_path, _user_sid


def private_path(name, *, create=False):
    directory = _check_path(runtime_dir(create=False))
    if create:
        directory.mkdir(parents=True, exist_ok=True)
    path = _check_path(directory / name)
    if is_package_redirect(final_path(directory)) or is_package_redirect(final_path(path)):
        raise AppDataRedirectedError()
    if path.exists():
        _check_acl(path, _user_sid())
    return path


def save_private(name, data, entropy):
    path = private_path(name, create=True)
    raw = json.dumps(data, ensure_ascii=False).encode()
    if len(raw) > 4_000_000:
        raise ValueError("runtime_data_too_large")
    blob = win32crypt.CryptProtectData(raw, "MMU private runtime", entropy, None, None, 1)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
    try:
        acl = security.ACL()
        acl.AddAccessAllowedAce(security.ACL_REVISION, ntsecuritycon.FILE_ALL_ACCESS, _user_sid())
        security.SetNamedSecurityInfo(str(tmp), security.SE_FILE_OBJECT,
            security.DACL_SECURITY_INFORMATION | security.PROTECTED_DACL_SECURITY_INFORMATION,
            None, None, acl, None)
        _check_acl(tmp, _user_sid())
        with tmp.open("wb") as stream:
            stream.write(blob)
            stream.flush()
            os.fsync(stream.fileno())
        atomic_replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def load_private(name, entropy):
    path = private_path(name)
    if path.stat().st_size > 4_004_096:
        raise ValueError("runtime_data_too_large")
    try:
        raw = win32crypt.CryptUnprotectData(path.read_bytes(), entropy, None, None, 1)[1]
        return json.loads(raw)
    except Exception:
        raise ValueError("runtime_data_invalid") from None
