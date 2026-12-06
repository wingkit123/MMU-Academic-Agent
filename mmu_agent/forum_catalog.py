"""Local-only catalog of visible forum modules; not an announcement listing."""
import argparse
import json
import re

from .account_identity import load_pin
from .backends import EgoBackend
from .client import MoodleError, ORIGIN
from .snapshot_codec import snapshot_status
from .snapshot_store import _acquisition_lock, _read_snapshot
from .snapshot_sync import _courses, _require_sync_opt_in


_ANNOUNCEMENT_NAME = re.compile(r"(?<![A-Za-z])(announcements?|news|notices?)(?![A-Za-z])", re.IGNORECASE)


def catalog(*, local_content=False, course_id=None, announcement_candidates=False, course_offset=0):
    _require_sync_opt_in()
    if course_id is not None and (type(course_id) is not int or not 1 <= course_id <= 2147483647):
        raise MoodleError("invalid_arguments", "Invalid course ID.")
    if type(course_offset) is not int or not 0 <= course_offset <= 10000 or (course_id is not None and course_offset):
        raise MoodleError("invalid_arguments", "Invalid course offset.")
    with _acquisition_lock():
        pin = load_pin()
        snapshot = _read_snapshot(pin)
        if snapshot["paused"] or snapshot_status(snapshot, pin)["freshness"] != "fresh_snapshot":
            return {"status": "fresh_unpaused_snapshot_required"}
        backend = EgoBackend()
        current, enrollment_exhausted = _courses(backend)
        enrolled = {item["id"] for item in current}
        course_ids = [item["id"] for item in snapshot["courses"] if item["id"] in enrolled]
        pagination = {}
        if course_id is not None:
            if course_id not in course_ids:
                return {"status": "course_enrollment_not_observed"}
            course_ids = [course_id]
        else:
            total = len(course_ids)
            pagination = {"course_offset": course_offset, "eligible_courses_observed": total,
                          "next_course_offset": course_offset + 3 if course_offset + 3 < total else None,
                          "enrollment_exhausted": enrollment_exhausted, "snapshot_synced_at": snapshot["synced_at"]}
            course_ids = course_ids[course_offset:course_offset + 3]
        records = []
        for course_id in course_ids:
            data = backend.call("core_courseformat_get_state", {"courseid": course_id}, refresh=True, _forum_metadata=True)
            if (not isinstance(data, dict) or data.get("complete") is not False
                    or data.get("coverage") != "visible_forum_metadata_only" or not isinstance(data.get("forums"), list)
                    or len(data["forums"]) > 1000):
                raise MoodleError("invalid_response", "Forum metadata could not be verified.")
            for forum in data["forums"]:
                if (not isinstance(forum, dict) or set(forum) != {"id", "name"} or type(forum["id"]) is not int
                        or not 1 <= forum["id"] <= 2147483647 or not isinstance(forum["name"], str)
                        or not 1 <= len(forum["name"]) <= 500):
                    raise MoodleError("invalid_response", "Forum metadata could not be verified.")
                records.append({"course_id": course_id, "module_id": forum["id"], "name": forum["name"],
                                "source_url": f"{ORIGIN}/mod/forum/view.php?id={forum['id']}"})
        visible_count = len(records)
        if announcement_candidates:
            records = [record for record in records if _ANNOUNCEMENT_NAME.search(record["name"])]
        return {"status": "ok", "courses_checked": len(course_ids), "forums_observed": visible_count,
                "coverage": "visible_forum_metadata_only", "complete": False,
                **pagination,
                **({"name_candidates": len(records), "candidate_basis": "name_only"} if announcement_candidates else {}),
                **({"records": records} if local_content else {})}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-content", action="store_true")
    parser.add_argument("--course-id", type=int)
    parser.add_argument("--announcement-candidates", action="store_true")
    parser.add_argument("--course-offset", type=int, default=0)
    args = parser.parse_args()
    try:
        print(json.dumps(catalog(local_content=args.local_content, course_id=args.course_id,
                                 announcement_candidates=args.announcement_candidates, course_offset=args.course_offset)))
    except (MoodleError, OSError, ValueError):
        print(json.dumps({"status": "unavailable"}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
