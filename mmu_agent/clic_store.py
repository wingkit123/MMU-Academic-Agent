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


CLIC_SECTION_KEYS = ("class_schedule", "attendance", "exam_timetable")


def _empty_section(key):
    if key == "attendance":
        return {"records": [], "at_risk_count": 0}
    if key == "class_schedule":
        return {"records": []}
    return {"status": "not_published", "records": []}


def _valid(payload, account, now):
    if not isinstance(payload, dict) or payload.get("version") != 1:
        return False
    if payload.get("account_id") != canonical_user_id(account):
        return False
    synced_at = payload.get("synced_at")
    if type(synced_at) is not int or not 0 < synced_at <= now + 60:
        return False
    for key in CLIC_SECTION_KEYS:
        if not isinstance(payload.get(key), dict):
            return False
    sec_ts = payload.get("section_synced_at")
    if sec_ts is not None:
        if not isinstance(sec_ts, dict):
            return False
        for k, v in sec_ts.items():
            if k not in CLIC_SECTION_KEYS:
                return False
            if v is not None and (type(v) is not int or not 0 < v <= now + 60):
                return False
    deleted = payload.get("deleted_sections")
    if deleted is not None:
        if not isinstance(deleted, list) or any(k not in CLIC_SECTION_KEYS for k in deleted):
            return False
    return True


def _write_clic_payload(account, normalized, now):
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


def save_clic_cache(account, payload):
    now = int(time.time())
    synced_at = payload.get("synced_at", now)
    sec_ts = payload.get("section_synced_at")
    if sec_ts is None:
        sec_ts = {k: synced_at for k in CLIC_SECTION_KEYS}
    normalized = {
        **payload,
        "version": 1,
        "account_id": canonical_user_id(account),
        "section_synced_at": sec_ts,
        "deleted_sections": list(payload.get("deleted_sections") or []),
    }
    return _write_clic_payload(account, normalized, now)


def update_clic_sections(account, updates, *, synced_at=None):
    """Merge only the specified CLiC partitions while preserving untouched partitions and their timestamps."""
    now = int(time.time())
    ts = now if synced_at is None else int(synced_at)
    if not isinstance(updates, dict) or not updates or any(k not in CLIC_SECTION_KEYS for k in updates):
        raise ValueError("clic_cache_invalid")
    try:
        existing = load_clic_cache(account, now=max(now, ts))
    except (FileNotFoundError, ValueError):
        existing = None

    if existing is not None:
        base_ts = existing.get("section_synced_at") or {k: existing["synced_at"] for k in CLIC_SECTION_KEYS}
        merged = {
            "version": 1,
            "account_id": canonical_user_id(account),
            "synced_at": ts,
            "class_schedule": existing["class_schedule"],
            "attendance": existing["attendance"],
            "exam_timetable": existing["exam_timetable"],
            "section_synced_at": {k: base_ts.get(k) for k in CLIC_SECTION_KEYS},
            "deleted_sections": [k for k in (existing.get("deleted_sections") or []) if k not in updates],
        }
    else:
        merged = {
            "version": 1,
            "account_id": canonical_user_id(account),
            "synced_at": ts,
            "class_schedule": _empty_section("class_schedule"),
            "attendance": _empty_section("attendance"),
            "exam_timetable": _empty_section("exam_timetable"),
            "section_synced_at": {k: None for k in CLIC_SECTION_KEYS},
            "deleted_sections": [k for k in CLIC_SECTION_KEYS if k not in updates],
        }

    for k, val in updates.items():
        merged[k] = val
        merged["section_synced_at"][k] = ts

    _write_clic_payload(account, merged, max(now, ts))
    return merged


def delete_clic_section(account, section_key):
    """Delete a single CLiC partition for the bound account without touching other partitions."""
    if section_key not in CLIC_SECTION_KEYS:
        raise ValueError("clic_section_invalid")
    now = int(time.time())
    try:
        existing = load_clic_cache(account, now=now)
    except FileNotFoundError:
        return "absent"
    directory = _private_directory()
    with _write_lock(directory):
        base_ts = existing.get("section_synced_at") or {k: existing["synced_at"] for k in CLIC_SECTION_KEYS}
        deleted = list(dict.fromkeys([*(existing.get("deleted_sections") or []), section_key]))
        if set(deleted) >= set(CLIC_SECTION_KEYS):
            (directory / _FILENAME).unlink(missing_ok=True)
            return "deleted_all"
        updated = {
            **existing,
            section_key: _empty_section(section_key),
            "section_synced_at": {**base_ts, section_key: None},
            "deleted_sections": deleted,
        }
        raw = json.dumps(updated, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        blob = win32crypt.CryptProtectData(raw, "MMU local CLIC snapshot", _entropy(account), None, None, 1)
        _replace_encrypted(directory, blob, filename=_FILENAME)
    return "deleted"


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
