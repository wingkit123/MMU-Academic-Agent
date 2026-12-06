"""Local sanitized snapshot controls; never exposed through MCP."""
import argparse
import json
from collections import Counter
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from .client import ORIGIN, MoodleError
from .snapshot_backend import SnapshotBackend, set_snapshot_paused
from .snapshot_backend import _require_local_opt_in
from .account_identity import load_pin
from .snapshot_codec import snapshot_status
from .snapshot_store import _read_snapshot
from .academic_changes import CATEGORIES, calendar_records, change_continuity, change_records, source_id
from .content_changes import content_status


def local_records(action, *, local_content=False, last_observed_at=None):
    _require_local_opt_in()
    try:
        pin = load_pin()
        data = _read_snapshot(pin)
        status = snapshot_status(data, pin)
    except MoodleError:
        raise
    except FileNotFoundError:
        raise MoodleError("snapshot_unavailable", "No local snapshot is available.") from None
    except Exception:
        raise MoodleError("snapshot_invalid", "The local snapshot could not be validated.") from None
    if not data["synced_at"]:
        raise MoodleError("snapshot_unavailable", "No successful synchronization is available.")
    if action == "deadlines":
        return calendar_records(data, status)
    if action in {"courses", "assignments", "materials"}:
        records = data[action]
        count_key = {"courses": "course_count", "assignments": "assignment_count", "materials": "material_count"}[action]
        return {
            "snapshot_status": status,
            count_key: len(records),
            **({"records": [{
                **item,
                "source_id": source_id(action, item["id"]),
                "source_url": (
                    f"{ORIGIN}/course/view.php?id={item['id']}" if action == "courses"
                    else f"{ORIGIN}/mod/{item['module']}/view.php?id={item['id']}"
                ),
            } for item in records]} if local_content else {}),
        }
    changes = change_records(data.get("changes"))
    if action == "verify-projections":
        records = calendar_records(data, status)["records"]
        ids = {record["source_id"]: record for record in records}
        changed_events = [item for item in (changes or {}).get("items", [])
                          if item["category"] == "events" and item["after_hash"] is not None]
        if len(ids) != len(records) or any(
            item["source_id"] not in ids or ids[item["source_id"]]["content_hash"] != item["after_hash"]
            for item in changed_events
        ):
            raise MoodleError("projection_invalid", "Calendar IDs or current change hashes do not reconcile.")
        for record in records:
            utc = datetime.fromisoformat(record["due_at_utc"].replace("Z", "+00:00"))
            local = datetime.fromisoformat(record["due_at_local"])
            url = urlsplit(record["source_url"])
            if utc != local or utc.timestamp() != record["source_timestamp"] or (
                utc.utcoffset() != timedelta(0) or local.utcoffset() != timedelta(hours=8)
                or record["timezone"] != "Asia/Kuala_Lumpur" or f"{url.scheme}://{url.netloc}" != ORIGIN
            ):
                raise MoodleError("projection_invalid", "Calendar time or source URL failed verification.")
        return {
            "last_successful_sync": status["last_successful_sync"], "freshness": status["freshness"],
            "auth_status": status["auth_status"], "complete": status["complete"],
            "change_baseline_at": changes["baseline_at"] if changes else None,
            "change_counts": dict(Counter(item["state"] for item in (changes or {}).get("items", []))),
            "calendar_records_checked": len(records), "current_event_changes_reconciled": len(changed_events),
        }
    if changes is not None:
        current = {(category, record["id"]): record for category in CATEGORIES for record in data[category]}
        changes = {**changes, "items": [{**item, "current_record": current.get((item["category"], item["id"]))} for item in changes["items"]]}
    return {"changes": changes, "snapshot_status": status, "continuity": change_continuity(changes, last_observed_at),
            "note": "Only the latest successful comparison is retained. Observed new records may have been missed before; not_observed never means deleted. Null changes means a comparison is not yet available."}


def main():
    parser = argparse.ArgumentParser(description="View or change snapshot pause state locally. No browser or network operations are performed.")
    parser.add_argument("action", choices=["status", "pause", "resume", "changes", "content-status", "deadlines", "courses", "assignments", "materials", "verify-projections"])
    parser.add_argument("--local-content", action="store_true", help="Include catalog metadata in the local output.")
    parser.add_argument("--last-observed-at", type=int, help="Unix timestamp of the last consumed changes.observed_at.")
    args = parser.parse_args()
    if args.local_content and args.action not in {"courses", "assignments", "materials", "content-status"}:
        parser.error("--local-content requires a catalog or content-status action")
    if args.last_observed_at is not None and (args.action != "changes" or args.last_observed_at <= 0):
        parser.error("--last-observed-at requires changes and a positive Unix timestamp")
    try:
        if args.action in ("changes", "deadlines", "courses", "assignments", "materials", "verify-projections"):
            result = local_records(args.action, local_content=args.local_content, last_observed_at=args.last_observed_at)
        elif args.action == "content-status":
            _require_local_opt_in()
            try:
                result = content_status(load_pin(), local_content=args.local_content)
            except MoodleError:
                raise
            except Exception:
                raise MoodleError("content_status_unavailable", "The local content baselines could not be validated.") from None
        elif args.action == "status":
            result = SnapshotBackend().call("core_webservice_get_site_info")["snapshot_status"]
        else:
            result = set_snapshot_paused(args.action == "pause")
        print(json.dumps(result))
    except MoodleError as exc:
        parser.exit(1, f"{exc.code}: {exc.message}\n")


if __name__ == "__main__":
    main()
