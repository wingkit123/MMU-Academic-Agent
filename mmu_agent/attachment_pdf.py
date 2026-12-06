"""Read one visible PDF attachment from the exact already-open assignment."""
import argparse
import base64
import binascii
import hashlib
import importlib.util
import json
import subprocess
import sys
import time

from .account_identity import load_pin
from .attachment_cache import read as read_cached, save as save_cached
from .backends import EgoBackend
from .client import MoodleError
from .content_changes import track_observations
from .snapshot_codec import snapshot_status
from .snapshot_store import _acquisition_lock, _read_snapshot
from .snapshot_sync import _require_sync_opt_in


def capture(assignment_id, *, local_content=False, track_changes=False, cache_content=False, probe_other=False, sniff=False, other_text=False):
    import os
    _require_sync_opt_in()
    if os.getenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no") != "no":
        raise MoodleError("invalid_configuration", "Attachment capture is local only.")
    if not probe_other and not other_text and importlib.util.find_spec("pypdf") is None:
        return {"status": "parser_not_installed"}
    with _acquisition_lock():
        pin = load_pin()
        snapshot = _read_snapshot(pin)
        if snapshot["paused"] or snapshot_status(snapshot, pin)["freshness"] != "fresh_snapshot":
            return {"status": "fresh_unpaused_snapshot_required"}
        assignment = next((item for item in snapshot["assignments"] if item["id"] == assignment_id), None)
        if assignment is None:
            return {"status": "assignment_not_in_snapshot"}
        raw = EgoBackend().call("core_webservice_get_site_info", refresh=True, _rendered={
            "courses": [item["id"] for item in snapshot["courses"]],
            "assignments": [item["id"] for item in snapshot["assignments"]],
            "announcementId": None, "assignmentId": assignment_id, "coursePage": None,
            "attachmentPdf": not probe_other and not other_text, "attachmentProbe": probe_other, "attachmentText": other_text,
            "attachmentProbeBytes": sniff,
            "assignmentCourseId": assignment["course_id"],
        })
        if probe_other:
            if raw == {"status": "attachment_signature", "type_group": raw.get("type_group")} and raw.get("type_group") in {"pdf", "zip_container", "ole_container", "rtf", "image", "html", "text_like", "other"}:
                return raw
            if raw == {"status": "attachment_metadata", "type_group": raw.get("type_group")} and raw.get("type_group") in {"pdf", "office", "image", "text", "media", "archive", "binary", "missing", "application_other", "other"}:
                return raw
            allowed = {"target_assignment_page_not_open", "assignment_not_in_snapshot", "assignment_context_not_verified",
                       "attachment_not_observed", "ambiguous_attachment", "other_attachment_not_observed", "attachment_request_failed", "attachment_range_unavailable"}
            return {"status": raw.get("status") if raw.get("status") in allowed else "invalid_response"}
        if other_text:
            if (set(raw) == {"status", "id", "source_url", "size", "text"} and raw.get("status") == "attachment_text"
                    and raw.get("id") == assignment_id and type(raw.get("size")) is int and 0 < raw["size"] <= 2097152
                    and isinstance(raw.get("text"), str) and len(raw["text"].encode("utf-8")) == raw["size"]
                    and isinstance(raw.get("source_url"), str)):
                observed_at = int(time.time())
                receipt = {"status": "parsed", "coverage": "single_other_attachment_utf8_only", "complete": False,
                           "observed_at": observed_at}
                if track_changes:
                    key = f"assign-text:{assignment_id}"
                    receipt["content_change"] = track_observations(pin, {key: {"source_url": raw["source_url"],
                        "text": raw["text"]}}, observed_at=observed_at)[key]
                if cache_content:
                    receipt["cache_status"] = save_cached(pin, assignment_id, {"source_url": raw["source_url"],
                        "sha256": hashlib.sha256(raw["text"].encode("utf-8")).hexdigest(), "observed_at": observed_at,
                        "pages": 0, "text": raw["text"]}, kind="text")
                if local_content:
                    receipt["record"] = {"source_url": raw["source_url"], "text": raw["text"]}
                return receipt
            allowed = {"target_assignment_page_not_open", "assignment_not_in_snapshot", "assignment_context_not_verified",
                       "attachment_not_observed", "ambiguous_attachment", "other_attachment_not_observed", "attachment_request_failed", "attachment_over_limit", "attachment_type_rejected"}
            return {"status": raw.get("status") if raw.get("status") in allowed else "invalid_response"}
        return _project_attachment(raw, assignment_id, pin, local_content=local_content,
                                   track_changes=track_changes, cache_content=cache_content)


def _project_attachment(raw, assignment_id, pin, *, local_content, track_changes, cache_content):
    if raw.get("status") != "attachment_pdf":
        allowed = {"target_assignment_page_not_open", "assignment_not_in_snapshot", "assignment_context_not_verified",
                   "attachment_not_observed", "ambiguous_pdf", "pdf_not_observed", "attachment_request_failed",
                   "attachment_type_rejected", "attachment_over_limit"}
        return {"status": raw.get("status") if raw.get("status") in allowed else "invalid_response"}
    try:
        if set(raw) != {"status", "id", "source_url", "size", "base64"} or raw["id"] != assignment_id:
            raise ValueError()
        data = base64.b64decode(raw["base64"], validate=True)
        if type(raw["size"]) is not int or len(data) != raw["size"] or len(data) > 2097152 or not data.startswith(b"%PDF-"):
            raise ValueError()
        process = subprocess.run([sys.executable, "-m", "mmu_agent.pdf_extract"], input=data,
                                 capture_output=True, timeout=20, check=False)
        if process.returncode or len(process.stdout) > 6000000:
            raise ValueError()
        result = json.loads(process.stdout)
        if not isinstance(result, dict) or result.get("status") not in {
            "invalid_pdf", "encrypted_pdf", "page_limit_exceeded", "text_limit_exceeded", "parsed", "no_text", "parser_not_installed"
        }:
            raise ValueError()
    except (ValueError, TypeError, KeyError, binascii.Error, subprocess.TimeoutExpired, OSError):
        return {"status": "attachment_parse_failed"}
    receipt = {"status": result["status"], "coverage": "single_visible_pdf_text_only", "complete": False,
               "observed_at": int(time.time())}
    if result["status"] in {"parsed", "no_text"}:
        if type(result.get("pages")) is not int or not isinstance(result.get("text"), str):
            return {"status": "attachment_parse_failed"}
        receipt["pages"] = result["pages"]
        digest = hashlib.sha256(data).hexdigest()
        if track_changes:
            key = f"assign-pdf:{assignment_id}"
            receipt["content_change"] = track_observations(pin, {key: {
                "source_url": raw["source_url"], "sha256": digest
            }}, observed_at=receipt["observed_at"])[key]
        if cache_content and result["status"] == "parsed":
            receipt["cache_status"] = save_cached(pin, assignment_id, {"source_url": raw["source_url"],
                "sha256": digest, "observed_at": receipt["observed_at"], "pages": result["pages"], "text": result["text"]})
        if local_content:
            receipt["record"] = {"source_url": raw["source_url"], "text": result["text"]}
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assignment-id", type=int, required=True)
    parser.add_argument("--local-content", action="store_true")
    parser.add_argument("--track-changes", action="store_true")
    parser.add_argument("--cache-content", action="store_true")
    parser.add_argument("--cached", action="store_true")
    parser.add_argument("--probe-other", action="store_true")
    parser.add_argument("--sniff", action="store_true")
    parser.add_argument("--other-text", action="store_true")
    parser.add_argument("--description", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.assignment_id <= 2147483647:
        parser.error("invalid assignment ID")
    if args.cached and (args.track_changes or args.cache_content):
        parser.error("cached reads do not accept capture options")
    if args.probe_other and (args.cached or args.track_changes or args.cache_content or args.local_content):
        parser.error("metadata probe does not accept content options")
    if args.sniff and not args.probe_other:
        parser.error("--sniff requires --probe-other")
    if args.other_text and args.probe_other:
        parser.error("other text does not accept probe options")
    if args.description and (not args.cached or args.other_text or args.probe_other):
        parser.error("--description requires a cached assignment description")
    try:
        if args.cached:
            import os
            from .snapshot_backend import _require_local_opt_in
            _require_local_opt_in()
            if os.getenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no") != "no":
                raise MoodleError("invalid_configuration", "Cached attachment access is local only.")
            print(json.dumps(read_cached(load_pin(), args.assignment_id, local_content=args.local_content,
                                         kind="description" if args.description else "text" if args.other_text else "pdf")))
        else:
            print(json.dumps(capture(args.assignment_id, local_content=args.local_content,
                                     track_changes=args.track_changes, cache_content=args.cache_content,
                                     probe_other=args.probe_other, sniff=args.sniff, other_text=args.other_text)))
    except MoodleError as error:
        print(json.dumps({"status": "unavailable", "error": error.code}))
        raise SystemExit(1) from None
    except ValueError as error:
        print(json.dumps({"status": "unavailable", "error": "sync_busy" if str(error) == "snapshot_busy" else "attachment_unavailable"}))
        raise SystemExit(1) from None
    except (OSError, TypeError, KeyError):
        print(json.dumps({"status": "unavailable", "error": "attachment_unavailable"}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
