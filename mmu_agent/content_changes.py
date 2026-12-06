"""Account-bound fingerprints of successful local content observations."""
import json
import re
import time

import win32crypt

from .academic_changes import content_hash
from .account_identity import canonical_user_id
from .snapshot_codec import STALE_AFTER_SECONDS
from .snapshot_store import _check_acl, _private_directory, _read_snapshot, _replace_encrypted, _user_sid, _write_lock


_FILENAME = "content-fingerprints-v1.bin"
_MAX_BYTES = 180_000
_MAX_RECORDS = 1000
_KEY = re.compile(
    r"(?:assign-calendar|assign-(?:card|page|instruction)(?:-files)?|assign-rubric|assign-pdf|assign-text|material-page|forum-(?:(?:page-)?(?:first-post|title)|rendered-first-post)):[1-9][0-9]{0,9}"
)
_HASH = re.compile(r"[0-9a-f]{64}")


def _valid(entries, now):
    return isinstance(entries, dict) and len(entries) <= _MAX_RECORDS and all(
        _KEY.fullmatch(key) and isinstance(record, dict) and {"hash", "observed_at"} <= set(record) <= {"hash", "observed_at", "last_changed_at", "last_attempt_at"}
        and isinstance(record["hash"], str) and _HASH.fullmatch(record["hash"])
        and type(record["observed_at"]) is int and 0 < record["observed_at"] <= now + 60
        and ("last_changed_at" not in record or (type(record["last_changed_at"]) is int
             and 0 < record["last_changed_at"] <= record["observed_at"]))
        and ("last_attempt_at" not in record or (key.startswith(("assign-card:", "assign-calendar:")) and type(record["last_attempt_at"]) is int
             and 0 < record["last_attempt_at"] <= now + 60))
        for key, record in entries.items()
    )


def _load(path, entropy, now):
    try:
        path.lstat()
    except FileNotFoundError:
        return {}
    _check_acl(path, _user_sid())
    try:
        with path.open("rb") as stream:
            blob = stream.read(_MAX_BYTES + 4097)
        if len(blob) > _MAX_BYTES + 4096:
            raise ValueError()
        _, raw = win32crypt.CryptUnprotectData(blob, entropy, None, None, 1)
        entries = json.loads(raw) if len(raw) <= _MAX_BYTES else None
        if not _valid(entries, now):
            raise ValueError()
    except Exception:
        raise ValueError("content_fingerprints_invalid") from None
    return entries


def _entropy(account_id):
    return f"MMU content fingerprints v1:{canonical_user_id(account_id)}".encode("ascii")


def recent_announcement_title_observed(account_id, discussion_id):
    now = int(time.time())
    try:
        directory = _private_directory(create=False)
    except FileNotFoundError:
        return False
    entries = _load(directory / _FILENAME, _entropy(account_id), now)
    sources = (f"forum-title:{discussion_id}", f"forum-page-title:{discussion_id}")
    return any(key in entries and now - entries[key]["observed_at"] <= STALE_AFTER_SECONDS for key in sources)


def content_status(account_id, *, now=None, local_content=False):
    """Report the age of independently observed fields without revealing records."""
    now = int(time.time()) if now is None else now
    try:
        directory = _private_directory(create=False)
    except FileNotFoundError:
        entries = {}
    else:
        entries = _load(directory / _FILENAME, _entropy(account_id), now)
    sources = {}
    for key, record in entries.items():
        source = key.split(":", 1)[0]
        sources.setdefault(source, []).append(record)
    return {
        "coverage": "partial" if entries else "no_baselines",
        "complete": False,
        "as_of": now,
        "stale_after_seconds": STALE_AFTER_SECONDS,
        "change_history": "latest_recorded_change_per_source_since_feature_enabled",
        "sources": {
            source: {
                "observed_count": len(records),
                "stale_count": sum(now - record["observed_at"] > STALE_AFTER_SECONDS for record in records),
                "oldest_observed_at": min(record["observed_at"] for record in records),
                "latest_observed_at": max(record["observed_at"] for record in records),
                "recorded_changed_count": sum("last_changed_at" in record for record in records),
                "latest_recorded_change_at": max((record["last_changed_at"] for record in records if "last_changed_at" in record), default=None),
            }
            for source, records in sorted(sources.items())
        },
        **({"changed_sources": [{"source_key": key, "last_changed_at": record["last_changed_at"]}
                                for key, record in sorted(entries.items()) if "last_changed_at" in record]}
           if local_content else {}),
    }


def mark_unobserved_attempt(account_id, module_id, *, attempted_at, source="assign-card"):
    """Rotate a verified but unobserved source without changing its observation."""
    if type(module_id) is not int or not 1 <= module_id <= 2147483647:
        raise ValueError("invalid_module_id")
    if source not in {"assign-card", "assign-calendar"}:
        raise ValueError("invalid_source")
    now = int(time.time())
    if type(attempted_at) is not int or not 0 < attempted_at <= now + 60:
        raise ValueError("invalid_attempt_time")
    key = f"{source}:{module_id}"
    entropy = _entropy(account_id)
    directory = _private_directory()
    with _write_lock(directory):
        if _read_snapshot(account_id)["paused"]:
            raise ValueError("snapshot_paused")
        entries = _load(directory / _FILENAME, entropy, now)
        record = entries.get(key)
        if not record or attempted_at <= max(record["observed_at"], record.get("last_attempt_at", 0)):
            return
        record["last_attempt_at"] = attempted_at
        raw = json.dumps(entries, separators=(",", ":")).encode("ascii")
        if len(raw) > _MAX_BYTES:
            raise ValueError("content_fingerprints_too_large")
        blob = win32crypt.CryptProtectData(raw, "MMU local content fingerprints", entropy, None, None, 1)
        _replace_encrypted(directory, blob, filename=_FILENAME)


def track_observations(account_id, observations, *, observed_at):
    """Accept only available source fields and return per-field change states."""
    if not observations:
        return {}
    candidates = {key: {"hash": content_hash(content), "observed_at": observed_at}
                  for key, content in observations.items()}
    now = int(time.time())
    if not _valid(candidates, now):
        raise ValueError("content_observation_invalid")
    entropy = _entropy(account_id)
    directory = _private_directory()
    with _write_lock(directory):
        if _read_snapshot(account_id)["paused"]:
            raise ValueError("snapshot_paused")
        entries = _load(directory / _FILENAME, entropy, now)
        states = {}
        for key, candidate in candidates.items():
            previous = entries.get(key)
            if previous is None and len(entries) == _MAX_RECORDS:
                states[key] = "tracking_capacity_reached"
                continue
            if previous and (observed_at < previous["observed_at"] or (
                    observed_at == previous["observed_at"] and candidate["hash"] != previous["hash"])):
                states[key] = "observation_time_conflict"
                continue
            states[key] = ("baseline_created" if previous is None else
                           "unchanged" if previous["hash"] == candidate["hash"] else "confirmed_changed")
            if states[key] == "confirmed_changed":
                candidate["last_changed_at"] = observed_at
            elif previous and "last_changed_at" in previous:
                candidate["last_changed_at"] = previous["last_changed_at"]
            entries[key] = candidate
        if any(state in {"baseline_created", "unchanged", "confirmed_changed"} for state in states.values()):
            raw = json.dumps(entries, separators=(",", ":")).encode("ascii")
            if len(raw) > _MAX_BYTES:
                raise ValueError("content_fingerprints_too_large")
            blob = win32crypt.CryptProtectData(raw, "MMU local content fingerprints", entropy, None, None, 1)
            _replace_encrypted(directory, blob, filename=_FILENAME)
    return states
