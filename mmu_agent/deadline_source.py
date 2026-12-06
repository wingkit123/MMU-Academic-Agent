"""Verify a local snapshot's deadline semantics against pinned Moodle action events."""
import argparse
import hashlib
import json
import os
import re
import time
from collections import Counter
from urllib.parse import urlsplit, parse_qs

from .academic_changes import calendar_records, content_hash, source_id
from .account_identity import load_pin
from .attachment_cache import save as save_cached
from .backends import EgoBackend
from .client import MoodleError, ORIGIN
from .content_changes import track_observations
from .snapshot_codec import snapshot_status
from .snapshot_store import _acquisition_lock, _read_snapshot
from .snapshot_sync import _events, _require_sync_opt_in


def _source_assignment(url, course_id, known_modules):
    if not isinstance(url, str) or len(url) > 2048:
        return None
    try:
        parts = urlsplit(url)
        query = parse_qs(parts.query, keep_blank_values=True, strict_parsing=True, max_num_fields=2)
    except ValueError:
        return None
    ids = query.pop("id", [])
    # Moodle's timeline can target the submission editor. Use its identity to construct a plain activity link.
    if (f"{parts.scheme}://{parts.netloc}" != ORIGIN or parts.path != "/mod/assign/view.php" or parts.fragment
            or query not in ({}, {"forceview": ["1"]}, {"action": ["editsubmission"]})
            or len(ids) != 1 or not ids[0].isascii()
            or not ids[0].isdecimal() or len(ids[0]) > 10):
        return None
    module_id = int(ids[0])
    return module_id if (module_id, course_id) in known_modules else None


def _calendar_intro(source):
    text = source.get("description")
    if not isinstance(text, str) or not text.strip():
        return "not_observed", None
    if len(text) > 32_000:
        return "over_limit", None
    if type(source.get("descriptionformat")) is not int or source["descriptionformat"] != 1:
        return "unsupported_format", None
    try:
        from bs4 import BeautifulSoup, Comment, Tag
        from .content_probe import parse_description

        tree = BeautifulSoup(text, "html.parser")
        for node in tree.find_all(string=lambda value: isinstance(value, Comment)):
            node.extract()
        for node in tree.find_all(["script", "style", "template", "iframe", "form", "button", "input", "img", "object", "svg"]):
            node.decompose()
        for node in tree.find_all(lambda value: isinstance(value, Tag) and (
                value.has_attr("hidden") or str(value.get("aria-hidden", "")).lower() == "true"
                or {"d-none", "hidden"}.intersection(value.get("class", []))
                or re.search(r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)\s*(?:!important\s*)?(?:;|$)",
                             value.get("style", ""), flags=re.IGNORECASE))):
            node.decompose()
        allowed = {"a", "b", "blockquote", "br", "code", "div", "em", "h1", "h2", "h3", "h4", "h5", "h6",
                   "hr", "i", "li", "ol", "p", "pre", "span", "strong", "table", "tbody", "td", "th", "thead", "tr", "ul"}
        for node in tree.find_all(True):
            start = node.get("start", "") if node.name == "ol" else ""
            node.attrs.clear()
            if re.fullmatch(r"[1-9][0-9]{0,3}", start):
                node["start"] = start
            if node.name not in allowed:
                node.unwrap()
        markdown = parse_description(f"<section>{tree}</section>")
    except ImportError:
        return "parser_not_installed", None
    return ("parsed", markdown) if markdown else ("not_observed", None)


def _due_state(cached, event, metadata):
    if event is None:
        return "not_observed"
    if event != cached:
        return "record_changed_since_snapshot"
    source = metadata[event["id"]]
    if source["eventtype"] != "due" or type(source["timestart"]) is not int or source["timestart"] != event["time"]:
        return "deadline_time_unverified"
    return "confirmed_due"


def assignment_intro_for(backend, snapshot, assignment_id, course_id):
    if snapshot["coverage"]["events"] == "limit_reached":
        return "calendar_window_incomplete", None
    candidates = [event for event in snapshot["events"] if event["course_id"] == course_id]
    if not candidates:
        return "no_cached_course_event", None
    metadata = {}
    window = snapshot["window"]
    events, limited = _events(backend, window["from"], window["to"], source_metadata=metadata, include_intro=True)
    live = {event["id"]: event for event in events}
    known = {(assignment_id, course_id)}
    matches = [
        cached for cached in candidates
        if _due_state(cached, live.get(cached["id"]), metadata) == "confirmed_due"
        and _source_assignment(metadata[cached["id"]].get("action_url"), course_id, known) == assignment_id
    ]
    if limited:
        return "calendar_window_incomplete", None
    if not matches:
        return "verified_event_not_observed", None
    if len(matches) != 1:
        return "ambiguous_calendar_source", None
    [event] = matches
    status, markdown = _calendar_intro(metadata[event["id"]])
    if not markdown:
        return status, None
    observed_at = int(time.time())
    modified = metadata[event["id"]].get("timemodified")
    return status, {
        "source_id": source_id("assignments", assignment_id),
        "source_url": f"{ORIGIN}/mod/assign/view.php?id={assignment_id}",
        "source_event_id": source_id("events", event["id"]),
        "coverage": "calendar_intro_only",
        "observed_at": observed_at,
        "source_modified_at": modified if type(modified) is int and 0 < modified <= observed_at + 60 else None,
        "content_hash": content_hash(markdown),
        "markdown": markdown,
    }


def verify_deadline_source(*, local_content=False, include_assignment_intro=False, track_changes=False, cache_deadlines=False):
    _require_sync_opt_in()
    if track_changes and not include_assignment_intro:
        raise MoodleError("invalid_arguments", "Tracking requires assignment introductions.")
    if os.getenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no") != "no":
        raise MoodleError("invalid_configuration", "Live deadline source verification is local only.")
    with _acquisition_lock():
        pin = load_pin()
        snapshot = _read_snapshot(pin)
        status = snapshot_status(snapshot, pin)
        if snapshot["paused"] or status["freshness"] != "fresh_snapshot":
            return {"status": "fresh_unpaused_snapshot_required"}
        metadata = {}
        window = snapshot["window"]
        events, limit_reached = _events(EgoBackend(), window["from"], window["to"], source_metadata=metadata,
                                       include_intro=include_assignment_intro)
        observed_at = int(time.time())
    counts = Counter()
    verified = []
    modified_count = 0
    assignment_links = 0
    intro_counts = Counter()
    intro_candidates = {}
    assignment_event_counts = Counter()
    deadline_candidates = {}
    known_modules = {(item["id"], item["course_id"]) for item in snapshot["assignments"]}
    live = {event["id"]: event for event in events}
    for cached in snapshot["events"]:
        event = live.get(cached["id"])
        state = _due_state(cached, event, metadata)
        counts[state] += 1
        if state != "confirmed_due":
            continue
        source = metadata[event["id"]]
        modified = source["timemodified"]
        value = modified if type(modified) is int and 0 < modified <= observed_at + 60 else None
        modified_count += value is not None
        assignment = _source_assignment(source.get("action_url"), event["course_id"], known_modules)
        assignment_links += assignment is not None
        if assignment is not None:
            assignment_event_counts[assignment] += 1
        intro = None
        if include_assignment_intro and assignment is not None:
            intro_status, intro = _calendar_intro(source)
            intro_counts[intro_status] += 1
            if intro:
                intro_candidates[assignment] = intro
        if local_content or (cache_deadlines and assignment is not None):
            [record] = calendar_records({"events": [event]}, status)["records"]
            if assignment is not None:
                record["source_url"] = f"{ORIGIN}/mod/assign/view.php?id={assignment}"
                record["source_url_scope"] = "verified_assignment"
                record["source_assignment_id"] = source_id("assignments", assignment)
            projection = {
                **record,
                "deadline_status": "confirmed_due",
                "source_event_type": "due",
                "source_modified_at": value,
                "source_verified_at": observed_at,
            }
            if cache_deadlines and assignment is not None:
                deadline_candidates[assignment] = projection
            if local_content:
                if intro:
                    projection["assignment_intro"] = {
                        "coverage": "calendar_intro_only", "markdown": intro, "content_hash": content_hash(intro),
                    }
                verified.append(projection)
    tracking = {}
    if track_changes:
        if limit_reached or snapshot.get("coverage", {}).get("events") == "limit_reached":
            tracking = {"status": "calendar_window_incomplete"}
        else:
            observations = {f"assign-calendar:{assignment}": intro for assignment, intro in intro_candidates.items()
                            if assignment_event_counts[assignment] == 1}
            ambiguous = sum(1 for assignment in intro_candidates if assignment_event_counts[assignment] != 1)
            with _acquisition_lock():
                current = _read_snapshot(pin)
                if (load_pin() != pin or current.get("paused") or current.get("synced_at") != status["last_successful_sync"]
                        or snapshot_status(current, pin)["freshness"] != "fresh_snapshot"):
                    raise MoodleError("snapshot_changed", "The local snapshot changed during source verification.")
                changes = track_observations(pin, observations, observed_at=observed_at)
            tracking = {"status": "checked", "changes": dict(Counter(changes.values())), "ambiguous_assignments": ambiguous}
    caching = {}
    if cache_deadlines:
        if limit_reached or snapshot.get("coverage", {}).get("events") == "limit_reached":
            caching = {"status": "calendar_window_incomplete"}
        else:
            outcomes = Counter()
            ambiguous = sum(count > 1 for count in assignment_event_counts.values())
            with _acquisition_lock():
                current = _read_snapshot(pin)
                if (load_pin() != pin or current.get("paused") or current.get("synced_at") != status["last_successful_sync"]
                        or snapshot_status(current, pin)["freshness"] != "fresh_snapshot"):
                    raise MoodleError("snapshot_changed", "The local snapshot changed during source verification.")
                for assignment, projection in deadline_candidates.items():
                    if assignment_event_counts[assignment] != 1:
                        continue
                    # Calendar introductions have independent coverage and are not stored in the deadline cache.
                    projection = {key: value for key, value in projection.items() if key != "assignment_intro"}
                    text = json.dumps(projection, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                    try:
                        result = save_cached(pin, assignment, {"source_url": projection["source_url"],
                            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(), "observed_at": observed_at,
                            "pages": 0, "text": text}, kind="deadline")
                    except (OSError, ValueError):
                        outcomes["unavailable"] += 1
                        break
                    outcomes[result] += 1
            caching = {"status": "incomplete" if outcomes["unavailable"] else "checked", "outcomes": dict(outcomes),
                       "ambiguous_assignments": ambiguous}
    return {
        "status": "source_checked",
        "snapshot_at": status["last_successful_sync"],
        "source_verified_at": observed_at,
        "source_limit_reached": limit_reached,
        "complete": False,
        "snapshot_events": len(snapshot["events"]),
        "confirmed_due_with_source_modified_at": modified_count,
        "confirmed_due_with_assignment_link": assignment_links,
        "counts": dict(counts),
        **({"assignment_intro_counts": dict(intro_counts)} if include_assignment_intro else {}),
        **({"assignment_intro_tracking": tracking} if track_changes else {}),
        **({"deadline_caching": caching} if cache_deadlines else {}),
        **({"records": verified} if local_content else {}),
    }


def main():
    parser = argparse.ArgumentParser(
        description="Verify snapshot action-event deadlines against current eBwise data.",
        epilog="Example: scripts/agent.ps1 verify-deadline-source",
    )
    parser.add_argument("--local-content", action="store_true", help="Include verified deadline records.")
    parser.add_argument("--include-assignment-intro", action="store_true",
                        help="Check visible assignment introductions supplied by the verified Calendar events.")
    parser.add_argument("--track-changes", action="store_true", help="Track unambiguous Calendar introductions locally.")
    parser.add_argument("--cache-deadlines", action="store_true", help="Cache unique verified assignment due events locally.")
    args = parser.parse_args()
    try:
        print(json.dumps(verify_deadline_source(local_content=args.local_content,
                                                include_assignment_intro=args.include_assignment_intro,
                                                track_changes=args.track_changes, cache_deadlines=args.cache_deadlines)))
    except MoodleError as error:
        print(json.dumps({"status": "unavailable", "error": error.code}))
        raise SystemExit(1) from None
    except (OSError, ValueError):
        print(json.dumps({"status": "unavailable", "error": "snapshot_unavailable_or_busy"}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
