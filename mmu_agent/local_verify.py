"""Local, count-only verification after scoped live approval; not an MCP tool."""
import json
import os
import time
from .backends import EgoBackend
from .client import MoodleError


def main():
    if os.getenv("MMU_BACKEND") not in {"browser", "ego"} or os.getenv("MMU_ALLOW_REAL_DATA") != "yes":
        raise SystemExit("Set MMU_BACKEND=browser (or ego) and MMU_ALLOW_REAL_DATA=yes only after explicit live-access approval.")
    backend = EgoBackend()
    now = int(time.time())
    try:
        courses = backend.call("core_course_get_enrolled_courses_by_timeline_classification", {"classification":"all", "limit":100, "offset":0}, refresh=True, _summary_only=True)
        events = backend.call("core_calendar_get_action_events_by_timesort", {"timesortfrom":now, "timesortto":now + 14 * 86400, "aftereventid":0, "limitnum":50}, refresh=True, _summary_only=True)
        course_count, event_count = courses.get("item_count"), events.get("item_count")
        if type(course_count) is not int or type(event_count) is not int or min(course_count, event_count) < 0 or course_count > 100 or event_count > 50:
            raise MoodleError("invalid_response", "Unexpected Moodle response structure.")
    except MoodleError as error:
        raise SystemExit(f"{error.code}: {error.message}") from None
    print(json.dumps({"courses_returned": course_count, "events_returned": event_count, "course_page_limit": 100, "event_page_limit": 50, "note": "First pages only; calendar action events may not include all tasks. Compare with Moodle in the browser."}))

if __name__ == "__main__":
    main()
