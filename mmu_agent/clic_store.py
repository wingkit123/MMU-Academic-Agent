"""Account-bound DPAPI-encrypted store for read-only MMU CLIC snapshots."""
import json
import time

import win32crypt

from .account_identity import canonical_user_id
from .snapshot_store import _check_acl, _private_directory, _read_snapshot, _replace_encrypted, _user_sid, _write_lock

_FILENAME = "clic-v1.bin"
_LIMIT = 4_000_000
CLIC_STALE_AFTER_SECONDS = 7 * 86400


def _entropy(account):
    return f"MMU clic v1:{canonical_user_id(account)}".encode("ascii")


def _valid(payload, account, now):
    if not isinstance(payload, dict) or payload.get("version") != 1:
        return False
    if payload.get("account_id") != canonical_user_id(account):
        return False
    synced_at = payload.get("synced_at")
    if type(synced_at) is not int or not 0 < synced_at <= now + 60:
        return False
    for key in ("class_schedule", "attendance", "exam_timetable"):
        if not isinstance(payload.get(key), dict):
            return False
    return True


def save_clic_cache(account, payload):
    now = int(time.time())
    normalized = {**payload, "version": 1, "account_id": canonical_user_id(account)}
    if not _valid(normalized, account, now):
        raise ValueError("clic_cache_invalid")
    directory = _private_directory()
    with _write_lock(directory):
        if _read_snapshot(account)["paused"]:
            raise ValueError("snapshot_paused")
        raw = json.dumps(normalized, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(raw) > _LIMIT:
            raise ValueError("clic_cache_over_limit")
        blob = win32crypt.CryptProtectData(raw, "MMU local CLIC snapshot", _entropy(account), None, None, 1)
        _replace_encrypted(directory, blob, filename=_FILENAME)
    return "saved"


def load_clic_cache(account, *, now=None):
    now = int(time.time()) if now is None else now
    directory = _private_directory(create=False)
    path = directory / _FILENAME
    path.lstat()
    _check_acl(path, _user_sid())
    try:
        with path.open("rb") as stream:
            blob = stream.read(_LIMIT + 4097)
        if len(blob) > _LIMIT + 4096:
            raise ValueError()
        _, raw = win32crypt.CryptUnprotectData(blob, _entropy(account), None, None, 1)
        payload = json.loads(raw) if len(raw) <= _LIMIT else None
        if not _valid(payload, account, now):
            raise ValueError()
        return payload
    except Exception:
        raise ValueError("clic_cache_invalid") from None


def clic_freshness(synced_at, *, now=None):
    now = int(time.time()) if now is None else now
    return "fresh" if 0 <= now - synced_at <= CLIC_STALE_AFTER_SECONDS else "stale"
