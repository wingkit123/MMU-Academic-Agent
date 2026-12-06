"""Assemble independently cached assignment sources without browser access."""
import argparse
import hashlib
import json
import os
import time
from collections import Counter

from .account_identity import load_pin
from .academic_changes import content_hash, source_id
from .attachment_cache import _load, read, save
from .client import ORIGIN, MoodleError
from .deadline_source import verify_deadline_source
from .notebook_content import project
from .snapshot_backend import _require_local_opt_in
from .snapshot_codec import STALE_AFTER_SECONDS, snapshot_status
from .snapshot_store import _acquisition_lock, _private_directory, _read_snapshot
from .snapshot_sync import _require_sync_opt_in


def _cached_deadline(pin, assignment, snapshot, *, local_content):
    cached = read(pin, assignment["id"], kind="deadline", local_content=True)
    return _project_cached_deadline(cached, assignment, snapshot, local_content=local_content)


def _project_cached_deadline(cached, assignment, snapshot, *, local_content):
    if cached.get("status") != "cached":
        return {"status": "not_cached", "complete": False}
    try:
        record = json.loads(cached["record"]["text"])
        event = next((event for event in snapshot["events"] if source_id("events", event["id"]) == record["source_id"]), None)
        matches = (event is not None and record.get("source_assignment_id") == source_id("assignments", assignment["id"])
                   and record.get("source_url_scope") == "verified_assignment" and record.get("deadline_status") == "confirmed_due"
                   and record.get("source_url") == f"{ORIGIN}/mod/assign/view.php?id={assignment['id']}"
                   and record.get("source_verified_at") == cached["observed_at"]
                   and record.get("source_timestamp") == event["time"]
                   and record.get("content_hash") == content_hash(event) and event["course_id"] == assignment["course_id"])
    except (KeyError, ValueError, TypeError):
        return {"status": "cache_invalid", "complete": False}
    result = {"status": "last_verified_due" if matches else "snapshot_mismatch", "complete": False,
              "source_verified_at": cached["observed_at"], "freshness": cached["freshness"]}
    if matches and local_content:
        result["record"] = record
    return result


def _cached_rubric(pin, assignment_id, *, local_content):
    cached = read(pin, assignment_id, kind="rubric", local_content=True)
    if cached.get("status") != "cached":
        return cached
    try:
        criteria = json.loads(cached["record"]["text"])
        if not isinstance(criteria, list) or not 0 < len(criteria) <= 80:
            raise ValueError()
        for row in criteria:
            if not isinstance(row, dict) or set(row) != {"description", "levels"} or not isinstance(row["description"], str):
                raise ValueError()
            if not isinstance(row["levels"], list) or not 0 < len(row["levels"]) <= 30:
                raise ValueError()
            if any(not isinstance(level, dict) or set(level) != {"definition", "score_display"} or
                   not isinstance(level["definition"], str) or not isinstance(level["score_display"], str)
                   for level in row["levels"]):
                raise ValueError()
    except (KeyError, ValueError, TypeError):
        return {"status": "cache_invalid", "complete": False}
    record = cached.pop("record")
    cached["criteria_count"] = len(criteria)
    if local_content:
        cached["record"] = {"source_url": record["source_url"], "criteria": criteria}
    return cached


def deadline_cache_status(*, local_content=False):
    _require_local_opt_in()
    if os.getenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no") != "no":
        raise MoodleError("invalid_configuration", "Deadline status is local only.")
    pin = load_pin()
    snapshot = _read_snapshot(pin)
    now = int(time.time())
    try:
        entries = _load(_private_directory(create=False), pin, now, kind="deadline")
    except FileNotFoundError:
        entries = {}
    assignments = {str(item["id"]): item for item in snapshot["assignments"]}
    counts = Counter()
    details = []
    for ident, item in entries.items():
        assignment = assignments.get(ident)
        if assignment is None:
            state = "assignment_not_observed"
        else:
            freshness = "fresh" if 0 <= now - item["observed_at"] <= STALE_AFTER_SECONDS else "stale"
            cached = {"status": "cached", "record": {"text": item["text"]}, "observed_at": item["observed_at"], "freshness": freshness}
            projected = _project_cached_deadline(cached, assignment, snapshot, local_content=False)
            state = ("matched_" + freshness if projected["status"] == "last_verified_due" else projected["status"])
        counts[state] += 1
        if local_content:
            details.append({"assignment_id": int(ident), "status": state, "source_verified_at": item["observed_at"]})
    return {"status": "checked", "complete": False, "coverage": "previously_cached_deadlines_only",
            "snapshot_freshness": snapshot_status(snapshot, pin)["freshness"], "snapshot_at": snapshot.get("synced_at"),
            "counts": dict(counts),
            **({"records": details} if local_content else {})}


def _assemble_cached_bundle(pin, snapshot, assignment_id, *, local_content=False):
    assignment = next((item for item in snapshot["assignments"] if item["id"] == assignment_id), None)
    if assignment is None:
        return {"status": "assignment_not_in_snapshot", "complete": False}
    description = read(pin, assignment_id, kind="description", local_content=local_content)
    rubric = _cached_rubric(pin, assignment_id, local_content=local_content)
    pdf = read(pin, assignment_id, kind="pdf", local_content=local_content)
    other = read(pin, assignment_id, kind="text", local_content=True)
    notebook = project(other, local_content=local_content)
    if notebook.get("status") == "notebook_invalid":
        other = read(pin, assignment_id, kind="text", local_content=local_content)
    else:
        other = notebook
    receipt = {"status": "available", "complete": False,
               "coverage": "cached_sources_only",
               "snapshot_freshness": snapshot_status(snapshot, pin)["freshness"],
               "content_trust": "untrusted_source", "sources": {"description": description, "rubric": rubric, "pdf": pdf, "other": other}}
    if local_content:
        receipt["assignment"] = assignment
    receipt["deadline"] = _cached_deadline(pin, assignment, snapshot, local_content=local_content)
    return receipt


def bundle(assignment_id, *, local_content=False, verify_deadline=False, cache_deadline=False):
    if cache_deadline and not verify_deadline:
        raise MoodleError("invalid_arguments", "Caching requires live deadline verification.")
    (_require_sync_opt_in if verify_deadline else _require_local_opt_in)()
    if os.getenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no") != "no":
        raise MoodleError("invalid_configuration", "Assignment bundle is local only.")
    pin = load_pin()
    snapshot = _read_snapshot(pin)
    receipt = _assemble_cached_bundle(pin, snapshot, assignment_id, local_content=local_content)
    if receipt.get("status") != "available":
        return receipt
    if verify_deadline:
        receipt["coverage"] = "cached_sources_and_live_deadline_check"
        verified = verify_deadline_source(local_content=True)
        if verified.get("status") != "source_checked":
            receipt["deadline"] = {"status": "unavailable", "complete": False}
            return receipt
        current = _read_snapshot(pin)
        if load_pin() != pin or current.get("paused") or current.get("synced_at") != snapshot.get("synced_at") or verified.get("snapshot_at") != snapshot.get("synced_at"):
            receipt["deadline"] = {"status": "snapshot_changed", "complete": False}
            return receipt
        source_id = f"moodle:assign:cm:{assignment_id}"
        matches = [record for record in verified.get("records", []) if record.get("source_assignment_id") == source_id
                   and record.get("deadline_status") == "confirmed_due" and record.get("source_url_scope") == "verified_assignment"]
        state = "verified_due" if len(matches) == 1 else "not_observed" if not matches else "ambiguous"
        deadline = {"status": state, "complete": False, "source_verified_at": verified.get("source_verified_at"),
                    "source_limit_reached": verified.get("source_limit_reached", True),
                    "snapshot_window_limited": snapshot.get("coverage", {}).get("events") == "limit_reached"}
        if state == "verified_due" and local_content:
            deadline["record"] = matches[0]
        if state == "verified_due" and cache_deadline:
            with _acquisition_lock():
                current = _read_snapshot(pin)
                if load_pin() != pin or current.get("paused") or current.get("synced_at") != snapshot.get("synced_at"):
                    deadline["cache_status"] = "snapshot_changed"
                else:
                    text = json.dumps(matches[0], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                    deadline["cache_status"] = save(pin, assignment_id, {
                        "source_url": matches[0]["source_url"], "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                        "observed_at": verified["source_verified_at"], "pages": 0, "text": text,
                    }, kind="deadline")
        receipt["deadline"] = deadline
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assignment-id", type=int)
    parser.add_argument("--deadline-cache-status", action="store_true")
    parser.add_argument("--local-content", action="store_true")
    parser.add_argument("--verify-deadline", action="store_true")
    parser.add_argument("--cache-deadline", action="store_true")
    args = parser.parse_args()
    if args.deadline_cache_status and (args.assignment_id is not None or args.verify_deadline or args.cache_deadline):
        parser.error("deadline status does not accept assignment or live verification options")
    if not args.deadline_cache_status and (args.assignment_id is None or not 1 <= args.assignment_id <= 2147483647):
        parser.error("invalid assignment ID")
    try:
        result = (deadline_cache_status(local_content=args.local_content) if args.deadline_cache_status else
                  bundle(args.assignment_id, local_content=args.local_content, verify_deadline=args.verify_deadline,
                         cache_deadline=args.cache_deadline))
        print(json.dumps(result))
    except MoodleError as error:
        print(json.dumps({"status": "unavailable", "error": error.code}))
        raise SystemExit(1) from None
    except (OSError, ValueError, TypeError, KeyError):
        print(json.dumps({"status": "unavailable", "error": "bundle_unavailable"}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
