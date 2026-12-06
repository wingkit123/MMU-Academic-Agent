"""Local, conservative comparison of consecutive successful observations."""
import hashlib
import json
from datetime import datetime, timedelta, timezone

from .client import ORIGIN

CATEGORIES = ("courses", "events", "assignments", "materials")
SOURCE_KINDS = {"courses": "course", "events": "calendar:event", "assignments": "assign:cm", "materials": "material:cm"}


def source_id(category, ident):
    return f"moodle:{SOURCE_KINDS[category]}:{ident}"


def change_records(changes):
    if changes is None:
        return None
    return {
        **changes,
        "items": [{**item, "source_id": source_id(item["category"], item["id"])} for item in changes["items"]],
    }


def change_continuity(changes, last_observed_at):
    if last_observed_at is None:
        return "checkpoint_not_provided"
    if changes is None:
        return "comparison_unavailable"
    if last_observed_at == changes["observed_at"]:
        return "already_current"
    if last_observed_at > changes["observed_at"]:
        return "checkpoint_ahead"
    if last_observed_at == changes["baseline_at"]:
        return "next_comparison_available"
    return "comparison_gap"


def content_hash(record):
    raw = json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def compare(previous, current):
    if not previous or not previous["synced_at"]:
        return {"baseline_at": None, "observed_at": current["synced_at"], "items": []}
    items = []
    for category in CATEGORIES:
        before = {r["id"]: r for r in previous[category]}
        after = {r["id"]: r for r in current[category]}
        for ident in sorted(before.keys() | after.keys()):
            old, new = before.get(ident), after.get(ident)
            old_hash = content_hash(old) if old else None
            new_hash = content_hash(new) if new else None
            if old_hash == new_hash:
                continue
            state = "observed_new" if old is None else "not_observed" if new is None else "confirmed_changed"
            items.append({"category": category, "id": ident, "state": state,
                          "before_hash": old_hash, "after_hash": new_hash})
    return {"baseline_at": previous["synced_at"], "observed_at": current["synced_at"], "items": items}


def calendar_records(snapshot, status):
    records = []
    for event in snapshot["events"]:
        instant = datetime.fromtimestamp(event["time"], timezone.utc)
        records.append({
            "source_id": source_id("events", event["id"]),
            "source_url": f"{ORIGIN}/calendar/view.php?view=upcoming",
            "source_url_scope": "calendar_listing",
            "title": event["name"], "course_id": event["course_id"],
            "source_timestamp": event["time"], "source_kind": "moodle_action_event",
            "deadline_status": "unverified_action_event",
            "due_at_utc": instant.isoformat().replace("+00:00", "Z"),
            "due_at_local": instant.astimezone(timezone(timedelta(hours=8))).isoformat(),
            "timezone": "Asia/Kuala_Lumpur", "content_hash": content_hash(event),
        })
    return {"records": records, "snapshot_status": status,
            "note": "Calendar action-event timestamps are candidates. Confirm due semantics before treating them as deadlines."}
