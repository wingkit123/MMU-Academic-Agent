"""Local eBwise course-card reads, outside the MCP and snapshot paths."""
import argparse
import json
import os
import time
from collections import Counter

from .account_identity import load_pin
from .academic_changes import content_hash, source_id
from .backends import EgoBackend
from .client import MoodleError, ORIGIN
from .content_changes import track_observations
from .snapshot_codec import snapshot_status
from .snapshot_store import _acquisition_lock, _read_snapshot
from .snapshot_sync import _courses, _require_sync_opt_in


def parse_description(fragment):
    from markdownify import markdownify
    from scrapling import Selector

    regions = Selector(fragment).css("body > *")
    if len(regions) != 1 or regions[0].tag not in {"div", "section"}:
        return ""
    return markdownify(regions[0].get(), heading_style="ATX").strip()


def probe(*, local_content=False, assignment_id=None, folder_id=None, track_changes=False, include_assignment_intro=False):
    _require_sync_opt_in()
    if folder_id is not None and assignment_id is not None:
        raise MoodleError("invalid_arguments", "Select an assignment or a folder.")
    if (track_changes or include_assignment_intro) and assignment_id is None:
        raise MoodleError("invalid_arguments", "Tracking and Calendar intros require an exact assignment ID.")
    if os.getenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no") != "no":
        raise MoodleError("invalid_configuration", "The probe is local only.")
    with _acquisition_lock():
        pin = load_pin()
        snapshot = _read_snapshot(pin)
        if snapshot["paused"] or snapshot_status(snapshot, pin)["freshness"] != "fresh_snapshot":
            return {"status": "fresh_unpaused_snapshot_required"}
        samples = Counter(item["course_id"] for item in snapshot["assignments"])
        if assignment_id is not None:
            assignment = next((item for item in snapshot["assignments"] if item["id"] == assignment_id), None)
            if assignment is None:
                return {"status": "assignment_not_in_snapshot"}
            samples = Counter({assignment["course_id"]: 1})
        if folder_id is not None:
            folder = next((item for item in snapshot["materials"] if item["id"] == folder_id and item["module"] == "folder"), None)
            if folder is None:
                return {"status": "folder_not_in_snapshot"}
            samples = Counter({folder["course_id"]: 1})
        backend = EgoBackend()
        courses, _ = _courses(backend)
        eligible = {course["id"] for course in courses} & samples.keys()
        receipts = []
        for course_id, _ in samples.most_common():
            if course_id not in eligible:
                continue
            receipt = backend.call("core_courseformat_get_state", {"courseid": course_id},
                                   refresh=True, _summary_only=True, _assignment_id=assignment_id, _folder_id=folder_id)
            fragment = receipt.pop("fragment", None)
            module_id = receipt.pop("module_id", None)
            links = sorted(receipt.pop("file_links", []), key=lambda link: link["source_url"])
            if folder_id is not None:
                if local_content and receipt["status"] in {"inline_folder_observed", "rendered_folder_observed"} and module_id == folder_id:
                    receipt["folder"] = {
                        "source_id": source_id("materials", module_id),
                        "source_url": f"{ORIGIN}/mod/folder/view.php?id={module_id}",
                        "coverage": "module_folder_links_only", "file_links": links,
                    }
                return receipt
            markdown = ""
            if receipt.get("description_present"):
                if fragment is None:
                    receipt["description_parser"] = "fragment_over_limit_or_missing"
                else:
                    try:
                        markdown = parse_description(fragment)
                    except ImportError:
                        receipt["description_parser"] = "scrapling_missing"
                    else:
                        receipt["description_parser"] = "scrapling"
                        receipt["description_lines"] = sum(bool(line.strip()) for line in markdown.splitlines())
            intro = None
            verified_card = receipt["status"] == "verified_course_card" and module_id == assignment_id
            if include_assignment_intro:
                if not verified_card:
                    receipt["calendar_intro_status"] = "card_unverified"
                elif markdown:
                    receipt["calendar_intro_status"] = "card_description_available"
                else:
                    from .deadline_source import assignment_intro_for

                    receipt["calendar_intro_status"], intro = assignment_intro_for(backend, snapshot, assignment_id, course_id)
                    if intro and local_content:
                        receipt["calendar_intro"] = intro
            if track_changes:
                source = f"assign-card:{assignment_id}"
                files_source = f"assign-card-files:{assignment_id}"
                calendar_source = f"assign-calendar:{assignment_id}"
                observations = {source: markdown} if verified_card and markdown else {}
                if verified_card and links and not receipt.get("attachment_link_limit_reached"):
                    observations[files_source] = links
                if intro:
                    observations[calendar_source] = intro["markdown"]
                states = track_observations(pin, observations, observed_at=int(time.time())) if observations else {}
                files_state = ("observation_incomplete" if receipt.get("attachment_link_limit_reached")
                               else states.get(files_source, "not_observed"))
                receipt["content_changes"] = {
                    "description": states.get(source, "not_observed"),
                    "attachment_links": "observed_set_changed" if files_state == "confirmed_changed" else files_state,
                }
                if include_assignment_intro:
                    receipt["content_changes"]["calendar_intro"] = states.get(calendar_source, "not_observed")
            if local_content and (markdown or links):
                content = {"description_markdown": markdown, "attachment_links": links}
                receipt["assignment_description"] = {
                    "source_id": source_id("assignments", module_id),
                    "source_url": f"{ORIGIN}/mod/assign/view.php?id={module_id}",
                    "coverage": "course_card_description_only",
                    "observed_at": int(time.time()),
                    "content_hash": content_hash(content),
                    **content,
                }
            receipts.append(receipt)
            if len(receipts) == 3 or receipt.get("description_present") or receipt.get("status") == "http_error":
                break
        if assignment_id is not None or folder_id is not None:
            return receipts[0] if receipts else {"status": "course_enrollment_not_observed"}
        return {"status": "sampled", "samples": receipts} if receipts else {
            "status": "no_enrolled_course_with_observed_assignment",
        }


def main():
    parser = argparse.ArgumentParser(description="Read eBwise assignment or inline-folder course cards locally.",
                                     epilog="Example: scripts/agent.ps1 probe-content -AssignmentId 123")
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--assignment-id", type=int, metavar="MODULE_ID",
                        help="Read one assignment course-module ID from the pinned snapshot.")
    target.add_argument("--folder-id", type=int, metavar="MODULE_ID",
                        help="Read one folder course-module ID from the pinned snapshot.")
    parser.add_argument("--local-content", action="store_true",
                        help="Include assignment description text in the local terminal output.")
    parser.add_argument("--track-changes", action="store_true",
                        help="Compare the exact assignment description against its last encrypted fingerprint.")
    parser.add_argument("--include-assignment-intro", action="store_true",
                        help="Check for a matched Calendar intro when the exact assignment card has no parsed description.")
    args = parser.parse_args()
    try:
        for ident in (args.assignment_id, args.folder_id):
            if ident is not None and not 1 <= ident <= 2147483647:
                parser.error("The module ID must be within 1..2147483647")
        result = probe(local_content=args.local_content, assignment_id=args.assignment_id, folder_id=args.folder_id,
                       track_changes=args.track_changes, include_assignment_intro=args.include_assignment_intro)
    except MoodleError as error:
        print(json.dumps({"status": "unavailable", "error": error.code}))
        raise SystemExit(1) from None
    except (OSError, ValueError):
        print(json.dumps({"status": "unavailable", "error": "snapshot_unavailable_or_busy"}))
        raise SystemExit(1) from None
    print(json.dumps(result))


if __name__ == "__main__":
    main()
