"""DPAPI-protected, account-bound snapshot schema and status reporting."""
import json
import re
import time

import win32crypt

from .account_identity import canonical_user_id

MAX_SNAPSHOT_BYTES = 1_000_000
MAX_RECORDS = 500
STALE_AFTER_SECONDS = 3600
COURSE_FIELDS = {"id", "name"}
EVENT_FIELDS = {"id", "name", "time", "course_id"}
MODULE_FIELDS = {"id", "name", "course_id", "module", "sectionnumber"}
MODULE_TYPES = {"assign", "resource", "folder", "url", "page", "book", "imscp"}
ERRORS = {
    "login_required", "account_mismatch", "account_unverified", "user_control",
    "session_changed", "origin_mismatch", "space_mismatch", "rate_limited",
    "moodle_error", "invalid_response", "request_failed", "recovery_required",
    "browser_busy", "ego_unavailable", "cdp_unavailable", "invalid_cdp_url", "browser_dependency_missing",
    "account_not_pinned", "credential_store", "snapshot_paused", "sync_failed",
}
COVERAGE_FIELDS = {"courses", "events", "assignments", "materials", "announcements", "documents"}
COVERAGE_VALUES = {
    "courses": {"moodle_timeline_all_exhausted", "limit_reached", "unavailable"},
    "events": {"moodle_action_events_window_only", "limit_reached", "unavailable"},
    "assignments": {"visible_course_module_metadata_only", "limit_reached", "unavailable"},
    "materials": {"visible_course_module_metadata_only", "limit_reached", "unavailable"},
    "announcements": {"unsupported", "unavailable"},
    "documents": {"not_downloaded"},
}


def empty_snapshot(account_id, *, attempted_at, error="sync_failed"):
    identity = canonical_user_id(account_id)
    if error not in ERRORS:
        error = "sync_failed"
    return {
        "version": 2,
        "account_id": identity,
        "synced_at": 0,
        "last_attempt": attempted_at,
        "last_error": error,
        "paused": False,
        "courses": [],
        "events": [],
        "assignments": [],
        "materials": [],
        "coverage": {
            "courses": "unavailable",
            "events": "unavailable",
            "assignments": "unavailable",
            "materials": "unavailable",
            "announcements": "unsupported",
            "documents": "not_downloaded",
        },
        "window": {"from": 0, "to": 0},
    }


def validate_snapshot(data, account_id, *, now=None):
    required = {
        "version", "account_id", "synced_at", "last_attempt", "last_error", "paused",
        "courses", "events", "assignments", "materials", "coverage", "window",
    }
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] not in (2, 3):
        raise ValueError("invalid_snapshot")
    if set(data) != (required | ({"changes"} if data["version"] == 3 else set())):
        raise ValueError("invalid_snapshot")
    if not isinstance(data["account_id"], str) or canonical_user_id(data["account_id"]) != canonical_user_id(account_id):
        raise ValueError("account_mismatch")
    now = int(time.time()) if now is None else now
    if type(data["synced_at"]) is not int or not 0 <= data["synced_at"] <= now + 60:
        raise ValueError("invalid_snapshot")
    if type(data["last_attempt"]) is not int or data["last_attempt"] < data["synced_at"] or data["last_attempt"] > now + 60:
        raise ValueError("invalid_snapshot")
    if data["last_error"] is not None and data["last_error"] not in ERRORS:
        raise ValueError("invalid_snapshot")
    if type(data["paused"]) is not bool:
        raise ValueError("invalid_snapshot")
    if data["synced_at"] == 0 and (data["last_error"] is None or any(data[key] for key in ("courses", "events", "assignments", "materials"))):
        raise ValueError("invalid_snapshot")
    if not isinstance(data["coverage"], dict) or set(data["coverage"]) != COVERAGE_FIELDS:
        raise ValueError("invalid_snapshot")
    for key, allowed in COVERAGE_VALUES.items():
        if data["coverage"][key] not in allowed:
            raise ValueError("invalid_snapshot")
    window = data["window"]
    if not isinstance(window, dict) or set(window) != {"from", "to"} or any(type(v) is not int or v < 0 for v in window.values()):
        raise ValueError("invalid_snapshot")
    if data["synced_at"] == 0 and window != {"from": 0, "to": 0}:
        raise ValueError("invalid_snapshot")
    if data["synced_at"] and (window["from"] <= 0 or window["to"] < window["from"] or window["to"] > 4102444800):
        raise ValueError("invalid_snapshot")

    courses = data["courses"]
    if not isinstance(courses, list) or len(courses) > MAX_RECORDS:
        raise ValueError("invalid_snapshot")
    course_ids = set()
    for record in courses:
        if not isinstance(record, dict) or set(record) != COURSE_FIELDS:
            raise ValueError("invalid_snapshot")
        if type(record["id"]) is not int or not 0 < record["id"] <= 2147483647 or record["id"] in course_ids:
            raise ValueError("invalid_snapshot")
        if not isinstance(record["name"], str) or not 1 <= len(record["name"]) <= 500:
            raise ValueError("invalid_snapshot")
        course_ids.add(record["id"])

    for category in ("events", "assignments", "materials"):
        records = data[category]
        if not isinstance(records, list) or len(records) > MAX_RECORDS:
            raise ValueError("invalid_snapshot")
        ids = set()
        for record in records:
            fields = EVENT_FIELDS if category == "events" else MODULE_FIELDS
            if not isinstance(record, dict) or set(record) != fields:
                raise ValueError("invalid_snapshot")
            if type(record["id"]) is not int or not 0 < record["id"] <= 2147483647 or record["id"] in ids:
                raise ValueError("invalid_snapshot")
            if not isinstance(record["name"], str) or not 1 <= len(record["name"]) <= 500:
                raise ValueError("invalid_snapshot")
            if type(record["course_id"]) is not int or record["course_id"] < (0 if category == "events" else 1) or record["course_id"] > 2147483647:
                raise ValueError("invalid_snapshot")
            if category != "events" and record["course_id"] not in course_ids:
                raise ValueError("invalid_snapshot")
            if category == "events" and (type(record["time"]) is not int or not 0 < record["time"] <= 4102444800):
                raise ValueError("invalid_snapshot")
            if category != "events" and (record["module"] not in MODULE_TYPES or (category == "assignments" and record["module"] != "assign") or type(record["sectionnumber"]) is not int or record["sectionnumber"] < 0):
                raise ValueError("invalid_snapshot")
            ids.add(record["id"])
    if data["version"] == 3:
        changes = data["changes"]
        if not isinstance(changes, dict) or set(changes) != {"baseline_at", "observed_at", "items"}:
            raise ValueError("invalid_snapshot")
        if changes["observed_at"] != data["synced_at"] or (changes["baseline_at"] is not None and (type(changes["baseline_at"]) is not int or not 0 < changes["baseline_at"] <= changes["observed_at"])):
            raise ValueError("invalid_snapshot")
        if not isinstance(changes["items"], list) or len(changes["items"]) > MAX_RECORDS * 8 or (changes["baseline_at"] is None and changes["items"]):
            raise ValueError("invalid_snapshot")
        seen = set()
        for item in changes["items"]:
            if not isinstance(item, dict) or set(item) != {"category", "id", "state", "before_hash", "after_hash"}:
                raise ValueError("invalid_snapshot")
            key = (item["category"], item["id"])
            if item["category"] not in ("courses", "events", "assignments", "materials") or type(item["id"]) is not int or not 0 < item["id"] <= 2147483647 or key in seen:
                raise ValueError("invalid_snapshot")
            seen.add(key)
            old, new = item["before_hash"], item["after_hash"]
            valid_hash = lambda value: isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None
            if not ((item["state"] == "observed_new" and old is None and valid_hash(new)) or (item["state"] == "not_observed" and valid_hash(old) and new is None) or (item["state"] == "confirmed_changed" and valid_hash(old) and valid_hash(new) and old != new)):
                raise ValueError("invalid_snapshot")
    return data


def snapshot_status(data, account_id, *, now=None):
    now = int(time.time()) if now is None else now
    validate_snapshot(data, account_id, now=now)
    synced_at = data["synced_at"]
    age = None if not synced_at else max(0, now - synced_at)
    return {
        "last_successful_sync": synced_at or None,
        "last_attempt": data["last_attempt"] or None,
        "last_error": data["last_error"],
        "auth_status": {
            "login_required": "auth_required",
            "account_mismatch": "account_mismatch",
            "account_unverified": "account_unverified",
            "session_changed": "handoff_required",
            "user_control": "handoff_required",
        }.get(data["last_error"], "last_sync_verified" if synced_at and not data["last_error"] else "unknown"),
        "paused": data["paused"],
        "freshness": "unavailable" if not synced_at else "stale" if age > STALE_AFTER_SECONDS else "fresh_snapshot",
        "age_seconds": age,
        "coverage": data["coverage"],
        "complete": False,
        "counts": {key: len(data[key]) for key in ("courses", "events", "assignments", "materials")},
        "window": data["window"],
        "note": "Action events and visible module metadata are partial views; empty results do not prove that no other academic tasks exist.",
    }


def encrypt_snapshot(data, account_id):
    validate_snapshot(data, account_id)
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAX_SNAPSHOT_BYTES:
        raise ValueError("invalid_snapshot")
    return win32crypt.CryptProtectData(raw, "MMU local snapshot", None, None, None, 1)


def decrypt_snapshot(blob, account_id):
    if not isinstance(blob, bytes) or len(blob) > MAX_SNAPSHOT_BYTES + 4096:
        raise ValueError("invalid_snapshot")
    try:
        _, raw = win32crypt.CryptUnprotectData(blob, None, None, None, 1)
        if len(raw) > MAX_SNAPSHOT_BYTES:
            raise ValueError()
        data = json.loads(raw.decode("utf-8"))
        return validate_snapshot(data, account_id)
    except Exception:
        raise ValueError("invalid_snapshot") from None
