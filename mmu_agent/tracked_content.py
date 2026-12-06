"""Bounded, local refresh of previously tracked assignment-card observations."""
from collections import Counter
import json
import time

from .account_identity import load_pin
from .client import MoodleError
from .content_changes import _entropy, _FILENAME, _load, mark_unobserved_attempt
from .content_probe import probe
from .snapshot_codec import snapshot_status
from .snapshot_store import _private_directory, _read_snapshot
from .snapshot_sync import _blocked_status, _require_sync_opt_in


def refresh_tracked_cards(limit=3):
    """Refresh up to three oldest tracked assignments; never emit IDs or content."""
    if type(limit) is not int or not 1 <= limit <= 3:
        raise ValueError("invalid_limit")
    _require_sync_opt_in()
    blocked = _blocked_status()
    if blocked:
        return {"status": blocked, "attempted": 0, "coverage": "partial"}
    pin = load_pin()
    snapshot = _read_snapshot(pin)
    if snapshot.get("paused") or snapshot_status(snapshot, pin)["freshness"] != "fresh_snapshot":
        return {"status": "fresh_unpaused_snapshot_required", "attempted": 0, "coverage": "partial"}
    entries = _load(_private_directory(create=False) / _FILENAME, _entropy(pin), int(time.time()))
    enrolled = {item["id"] for item in snapshot["assignments"]}
    ages = {}
    for key, record in entries.items():
        if not key.startswith(("assign-card:", "assign-calendar:")):
            continue
        module_id = int(key.split(":", 1)[1])
        if module_id in enrolled:
            last_checked = max(record["observed_at"], record.get("last_attempt_at", 0))
            ages[module_id] = min(last_checked, ages.get(module_id, last_checked))
    candidates = sorted((checked, module_id) for module_id, checked in ages.items())
    counts = Counter()
    calendar_counts = Counter()
    attempted = 0
    for _, module_id in candidates[:limit]:
        blocked = _blocked_status()
        if blocked:
            return {"status": blocked, "attempted": attempted, "coverage": "partial", "changes": dict(counts)}
        try:
            result = probe(assignment_id=module_id, track_changes=True, include_assignment_intro=True)
        except MoodleError:
            return {"status": "unavailable", "attempted": attempted, "coverage": "partial", "changes": dict(counts)}
        attempted += 1
        if result.get("status") != "verified_course_card":
            return {"status": "incomplete", "attempted": attempted, "coverage": "partial", "changes": dict(counts)}
        state = result.get("content_changes", {}).get("description", "not_observed")
        if state not in {"unchanged", "confirmed_changed", "baseline_created", "not_observed", "observation_time_conflict", "tracking_capacity_reached"}:
            return {"status": "incomplete", "attempted": attempted, "coverage": "partial", "changes": dict(counts)}
        if state == "not_observed":
            mark_unobserved_attempt(pin, module_id, attempted_at=int(time.time()))
        counts[state] += 1
        calendar_state = result.get("content_changes", {}).get("calendar_intro", "not_observed")
        if calendar_state not in {"unchanged", "confirmed_changed", "baseline_created", "not_observed", "observation_time_conflict", "tracking_capacity_reached"}:
            return {"status": "incomplete", "attempted": attempted, "coverage": "partial", "changes": dict(counts)}
        if calendar_state == "not_observed" and f"assign-calendar:{module_id}" in entries:
            mark_unobserved_attempt(pin, module_id, attempted_at=int(time.time()), source="assign-calendar")
        calendar_counts[calendar_state] += 1
    return {"status": "ok", "attempted": attempted, "eligible": len(candidates), "coverage": "partial", "changes": dict(counts), "calendar_changes": dict(calendar_counts)}


def main():
    try:
        receipt = refresh_tracked_cards()
    except (MoodleError, OSError, ValueError):
        receipt = {"status": "unavailable", "coverage": "partial"}
    print(json.dumps(receipt))
    if receipt["status"] != "ok":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
