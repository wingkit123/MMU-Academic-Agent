"""Account-bound local caches for explicitly captured academic text."""
import json
import re
import time
from urllib.parse import urlsplit

import win32crypt

from .account_identity import canonical_user_id
from .client import ORIGIN
from .snapshot_codec import STALE_AFTER_SECONDS
from .snapshot_store import _check_acl, _private_directory, _read_snapshot, _replace_encrypted, _user_sid, _write_lock

_FILENAME = "attachment-text-v1.bin"
_TEXT_FILENAME = "attachment-other-text-v1.bin"
_DESCRIPTION_FILENAME = "assignment-description-v1.bin"
_DEADLINE_FILENAME = "assignment-deadline-v1.bin"
_RUBRIC_FILENAME = "assignment-rubric-v1.bin"
_LIMIT = 4_000_000
_MAX_RECORDS = 32


def _entropy(account, kind="pdf"):
    if kind not in {"pdf", "text", "description", "deadline", "rubric"}:
        raise ValueError("invalid_attachment_kind")
    label = {"pdf": "MMU attachment text v1", "text": "MMU other attachment text v1",
             "description": "MMU assignment description v1", "deadline": "MMU assignment deadline v1",
             "rubric": "MMU assignment rubric v1"}[kind]
    return f"{label}:{canonical_user_id(account)}".encode("ascii")


def _valid(entries, now, kind="pdf"):
    if not isinstance(entries, dict) or len(entries) > _MAX_RECORDS:
        return False
    for key, item in entries.items():
        if not isinstance(key, str) or not re.fullmatch(r"[1-9][0-9]{0,9}", key) or int(key) > 2147483647:
            return False
        if not isinstance(item, dict) or set(item) != {"source_url", "sha256", "observed_at", "pages", "text"}:
            return False
        if not isinstance(item["source_url"], str) or len(item["source_url"]) > 2048:
            return False
        url = urlsplit(item["source_url"])
        path_ok = (url.path == "/mod/assign/view.php" and url.query == f"id={key}" if kind in {"description", "deadline", "rubric"} else
                   url.path == "/pluginfile.php" or url.path.startswith("/pluginfile.php/"))
        if f"{url.scheme}://{url.netloc}" != ORIGIN or not path_ok or url.fragment:
            return False
        if not isinstance(item["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", item["sha256"]):
            return False
        if type(item["observed_at"]) is not int or not 0 < item["observed_at"] <= now + 60:
            return False
        if type(item["pages"]) is not int or not 0 <= item["pages"] <= 100:
            return False
        if not isinstance(item["text"], str) or len(item["text"]) > 1_000_100:
            return False
    return True


def _load(directory, account, now, kind="pdf"):
    path = directory / {"pdf": _FILENAME, "text": _TEXT_FILENAME, "description": _DESCRIPTION_FILENAME, "deadline": _DEADLINE_FILENAME, "rubric": _RUBRIC_FILENAME}[kind]
    try:
        path.lstat()
    except FileNotFoundError:
        return {}
    _check_acl(path, _user_sid())
    try:
        with path.open("rb") as stream:
            blob = stream.read(_LIMIT + 4097)
        if len(blob) > _LIMIT + 4096:
            raise ValueError()
        _, raw = win32crypt.CryptUnprotectData(blob, _entropy(account, kind), None, None, 1)
        entries = json.loads(raw) if len(raw) <= _LIMIT else None
        if not _valid(entries, now, kind):
            raise ValueError()
        return entries
    except Exception:
        raise ValueError("attachment_cache_invalid") from None


def save(account, assignment_id, record, *, kind="pdf"):
    entropy = _entropy(account, kind)
    now = int(time.time())
    key = str(assignment_id)
    if not _valid({key: record}, now, kind):
        raise ValueError("attachment_cache_invalid")
    directory = _private_directory()
    with _write_lock(directory):
        if _read_snapshot(account)["paused"]:
            raise ValueError("snapshot_paused")
        entries = _load(directory, account, now, kind)
        if key not in entries and len(entries) >= _MAX_RECORDS:
            return "capacity_reached"
        previous = entries.get(key)
        if previous and record["observed_at"] < previous["observed_at"]:
            return "older_observation"
        if previous and record["observed_at"] == previous["observed_at"] and record != previous:
            return "observation_time_conflict"
        entries[key] = record
        data = json.dumps(entries, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(data) > _LIMIT:
            return "capacity_reached"
        blob = win32crypt.CryptProtectData(data, "MMU local attachment text", entropy, None, None, 1)
        _replace_encrypted(directory, blob, filename={"pdf": _FILENAME, "text": _TEXT_FILENAME,
                                                     "description": _DESCRIPTION_FILENAME, "deadline": _DEADLINE_FILENAME,
                                                     "rubric": _RUBRIC_FILENAME}[kind])
    return "saved"


def read(account, assignment_id, *, local_content=False, now=None, kind="pdf"):
    _entropy(account, kind)
    now = int(time.time()) if now is None else now
    try:
        directory = _private_directory(create=False)
    except FileNotFoundError:
        return {"status": "not_cached"}
    record = _load(directory, account, now, kind).get(str(assignment_id))
    if record is None:
        return {"status": "not_cached"}
    coverage = {"pdf": "single_visible_pdf_text_only", "text": "single_other_attachment_utf8_only",
                "description": "rendered_assignment_description_only", "deadline": "last_verified_due_event",
                "rubric": "rendered_rubric_preview_only"}[kind]
    receipt = {"status": "cached", "complete": False, "coverage": coverage,
               "observed_at": record["observed_at"],
               "freshness": "fresh" if 0 <= now - record["observed_at"] <= STALE_AFTER_SECONDS else "stale"}
    if kind == "pdf":
        receipt["pages"] = record["pages"]
    if local_content:
        receipt["record"] = {"source_url": record["source_url"], "text": record["text"], "sha256": record["sha256"]}
    return receipt
