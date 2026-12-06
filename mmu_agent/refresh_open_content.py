"""Refresh previously cached sources for the assignment already open in Ego."""
import json
import re

from .account_identity import load_pin
from .attachment_cache import read
from .attachment_pdf import capture as capture_attachment
from .client import MoodleError
from .rendered_content import capture as capture_rendered
from .snapshot_sync import _blocked_status, _require_sync_opt_in


def refresh():
    _require_sync_opt_in()
    blocked = _blocked_status()
    if blocked:
        return {"status": blocked, "coverage": "partial", "attempted": 0}
    opened = capture_rendered(local_content=True)
    if opened.get("status") != "assignment_page":
        status = "no_open_assignment" if opened.get("status") in {"no_supported_page", "target_assignment_page_not_open"} else "unavailable"
        return {"status": status, "coverage": "partial", "attempted": 0}
    source = opened.get("record", {}).get("source_id", "")
    match = re.fullmatch(r"moodle:assign:cm:([1-9][0-9]{0,9})", source)
    if not match or int(match[1]) > 2147483647:
        return {"status": "assignment_not_identified", "coverage": "partial", "attempted": 0}
    assignment_id = int(match[1])
    pin = load_pin()
    cached = [kind for kind in ("description", "pdf", "text")
              if read(pin, assignment_id, kind=kind).get("status") == "cached"]
    results = {}
    for kind in cached:
        blocked = _blocked_status()
        if blocked:
            return {"status": blocked, "coverage": "partial", "attempted": len(results), "sources": results}
        try:
            if kind == "description":
                result = capture_rendered(assignment_id=assignment_id, track_changes=True, cache_content=True)
                change = result.get("content_changes", {}).get("description")
                ok = result.get("status") == "assignment_page" and result.get("cache_status") == "saved"
            else:
                result = capture_attachment(assignment_id, track_changes=True, cache_content=True, other_text=kind == "text")
                change = result.get("content_change")
                ok = result.get("status") == "parsed" and result.get("cache_status") == "saved"
            ok = ok and change in {"unchanged", "confirmed_changed", "baseline_created"}
        except (MoodleError, OSError, ValueError):
            results[kind] = "unavailable"
            return {"status": "incomplete", "coverage": "partial", "attempted": len(results), "sources": results}
        results[kind] = "refreshed" if ok else "not_refreshed"
        if not ok:
            return {"status": "incomplete", "coverage": "partial", "attempted": len(results), "sources": results}
    return {"status": "ok" if cached else "no_cached_sources", "coverage": "partial",
            "attempted": len(results), "sources": results}


def main():
    try:
        receipt = refresh()
    except (MoodleError, OSError, ValueError):
        receipt = {"status": "unavailable", "coverage": "partial", "attempted": 0}
    print(json.dumps(receipt))
    if receipt["status"] not in {"ok", "no_open_assignment", "no_cached_sources"}:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
