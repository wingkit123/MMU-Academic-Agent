"""Active-course deep sync for eBwise announcements, assignments, and quizzes."""
import argparse
import hashlib
import html as html_mod
import json
import re
import time
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

from .academic_changes import content_hash, source_id
from .account_identity import load_pin
from .announcements_store import load_deep_cache, save_deep_cache
from .attachment_cache import save as save_attachment_cache
from .backends import EgoBackend
from .client import ORIGIN, MoodleError
from .snapshot_codec import snapshot_status
from .snapshot_store import _acquisition_lock, _read_snapshot
from .snapshot_sync import _call, _require_sync_opt_in

MYT = timezone(timedelta(hours=8))
_MOODLE_DATE_RE = re.compile(
    r"(?:(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+)?"
    r"(\d{1,2})\s+(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{4}),?\s+"
    r"(\d{1,2}):(\d{2})\s*(AM|PM)?",
    re.IGNORECASE,
)


class _SimpleMarkdown(HTMLParser):
    def __init__(self):
        super().__init__()
        self._parts = []
        self._link_href = None

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        attr = dict(attrs)
        if tag in {"p", "div", "section", "h1", "h2", "h3", "h4", "h5", "h6", "tr"}:
            self._parts.append("\n")
        elif tag == "br":
            self._parts.append("\n")
        elif tag == "li":
            self._parts.append("\n- ")
        elif tag == "a" and attr.get("href"):
            self._link_href = attr["href"]
            self._parts.append("[")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag == "a" and self._link_href:
            self._parts.append(f"]({self._link_href})")
            self._link_href = None
        elif tag in {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "table"}:
            self._parts.append("\n")

    def handle_data(self, data):
        self._parts.append(data)

    def render(self):
        text = html_mod.unescape("".join(self._parts))
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
        collapsed = []
        blank = False
        for line in lines:
            if not line:
                if not blank and collapsed:
                    collapsed.append("")
                blank = True
            else:
                collapsed.append(line)
                blank = False
        return "\n".join(collapsed).strip()


def html_to_markdown(fragment):
    if not isinstance(fragment, str) or not fragment.strip():
        return ""
    parser = _SimpleMarkdown()
    parser.feed(fragment)
    parser.close()
    return parser.render()


def parse_moodle_date(text):
    """Parse Moodle Malaysia-local date strings like 'Sunday, 20 December 2026, 11:59 PM' into Unix epoch."""
    if not isinstance(text, str) or not text:
        return None
    match = _MOODLE_DATE_RE.search(text)
    if not match:
        return None
    day, month_name, year, hour, minute, ampm = match.groups()
    try:
        if ampm:
            dt = datetime.strptime(f"{day} {month_name} {year} {hour}:{minute} {ampm.upper()}", "%d %B %Y %I:%M %p")
        else:
            dt = datetime.strptime(f"{day} {month_name} {year} {hour}:{minute}", "%d %B %Y %H:%M")
        return int(dt.replace(tzinfo=MYT).timestamp())
    except ValueError:
        return None


def _extract_due_from_dates(dates, *, is_quiz=False):
    due_text = None
    opened_text = None
    due_epoch = None
    for line in dates or []:
        lower = line.lower()
        if lower.startswith("opened:") or lower.startswith("opens:"):
            opened_text = line
        elif (is_quiz and (lower.startswith("closed:") or lower.startswith("closes:"))) or (
            not is_quiz and lower.startswith("due:")
        ):
            due_text = line
            due_epoch = parse_moodle_date(line)
    return opened_text, due_text, due_epoch


def _inprogress_courses(backend, snapshot):
    result = _call(backend, "core_course_get_enrolled_courses_by_timeline_classification", {
        "classification": "inprogress", "limit": 50, "offset": 0,
    })
    courses = result.get("courses") if isinstance(result, dict) else None
    if isinstance(courses, list) and courses:
        out = []
        seen = set()
        for c in courses:
            if isinstance(c, dict) and type(c.get("id")) is int and c["id"] > 0 and c["id"] not in seen:
                seen.add(c["id"])
                name = c.get("fullname") or c.get("name") or f"Course {c['id']}"
                out.append({"id": c["id"], "name": html_mod.unescape(str(name))})
        if out:
            return out
    return [{"id": c["id"], "name": html_mod.unescape(c["name"])} for c in snapshot.get("courses", [])]


def deep_sync(*, course_ids=None, max_discussions_per_forum=10, force_refresh_posts=False, backend=None):
    _require_sync_opt_in()
    with _acquisition_lock():
        pin = load_pin()
        snapshot = _read_snapshot(pin)
        if snapshot["paused"]:
            raise MoodleError("snapshot_paused", "Snapshot synchronization is paused.")
        if snapshot_status(snapshot, pin)["freshness"] != "fresh_snapshot":
            raise MoodleError("stale_snapshot", "Run refresh before deep-sync so the snapshot is fresh.")

        try:
            prior = load_deep_cache(pin)
            prior_discussions = {d["discussion_id"]: d for d in prior.get("discussions", []) if isinstance(d, dict) and "discussion_id" in d}
        except (FileNotFoundError, ValueError):
            prior_discussions = {}

        selected = backend if backend is not None else EgoBackend()
        active_courses = _inprogress_courses(selected, snapshot)
        if course_ids:
            wanted = set(course_ids)
            active_courses = [c for c in active_courses if c["id"] in wanted]
            if not active_courses:
                snap_map = {c["id"]: html_mod.unescape(c["name"]) for c in snapshot.get("courses", [])}
                active_courses = [{"id": cid, "name": snap_map[cid]} for cid in course_ids if cid in snap_map]

        now = int(time.time())
        forums_out = []
        discussions_out = []
        activities_out = []
        seen_discussions = set()
        errors = []
        posts_fetched = 0
        posts_reused = 0
        snapshot_events_by_course = {}
        for ev in snapshot.get("events", []):
            snapshot_events_by_course.setdefault(ev["course_id"], []).append(ev)

        for course in active_courses:
            cid = course["id"]
            cname = course["name"]
            catalog = selected.call("core_courseformat_get_state", {"courseid": cid}, refresh=True, _deep_catalog=True)
            if not isinstance(catalog, dict) or catalog.get("coverage") != "visible_active_course_catalog":
                errors.append({"course_id": cid, "stage": "catalog", "error": "invalid_response"})
                continue

            # 1. Forums & Announcements
            for forum in catalog.get("forums", []):
                f_id = forum["id"]
                f_name = html_mod.unescape(forum["name"])
                try:
                    listed = selected.call("core_webservice_get_site_info", refresh=True, _deep_fetch={
                        "op": "forum_discussions", "forumModuleId": f_id, "maxDiscussions": max_discussions_per_forum,
                    })
                except MoodleError as exc:
                    errors.append({"course_id": cid, "forum_id": f_id, "stage": "forum_list", "error": exc.code})
                    continue
                is_news = bool(listed.get("is_news_forum"))
                rows = listed.get("discussions") or []
                forums_out.append({
                    "course_id": cid, "course_name": cname, "module_id": f_id, "name": f_name,
                    "is_news_forum": is_news, "discussion_count": len(rows),
                    "source_url": f"{ORIGIN}/mod/forum/view.php?id={f_id}",
                })
                for row in rows[:max_discussions_per_forum]:
                    did = row.get("discussion_id")
                    if type(did) is not int or did <= 0 or did in seen_discussions:
                        continue
                    seen_discussions.add(did)
                    cached = prior_discussions.get(did)
                    row_mod = row.get("modified_at")
                    if (not force_refresh_posts and cached and cached.get("body_markdown") is not None
                            and row_mod is not None and cached.get("modified_at") == row_mod):
                        discussions_out.append({**cached, "course_name": cname, "forum_name": f_name, "is_news_forum": is_news})
                        posts_reused += 1
                        continue
                    try:
                        post = selected.call("core_webservice_get_site_info", refresh=True, _deep_fetch={
                            "op": "discussion_post", "discussionId": did,
                        })
                    except MoodleError as exc:
                        errors.append({"course_id": cid, "discussion_id": did, "stage": "discussion_post", "error": exc.code})
                        continue
                    posts_fetched += 1
                    body_md = html_to_markdown(post.get("body_html", ""))
                    title = html_mod.unescape(post.get("subject") or row.get("title") or f"Discussion {did}")
                    author = html_mod.unescape(post.get("author") or row.get("author") or "")
                    created_at = post.get("created_at") or row.get("created_at")
                    modified_at = post.get("modified_at") or row.get("modified_at") or created_at
                    attachments = post.get("attachments") or []
                    record_core = {"title": title, "author": author, "body_markdown": body_md, "modified_at": modified_at}
                    discussions_out.append({
                        "discussion_id": did,
                        "course_id": cid,
                        "course_name": cname,
                        "forum_module_id": f_id,
                        "forum_name": f_name,
                        "is_news_forum": is_news,
                        "pinned": bool(row.get("pinned")),
                        "title": title,
                        "author": author,
                        "created_at": created_at,
                        "modified_at": modified_at,
                        "body_markdown": body_md,
                        "attachments": attachments,
                        "source_id": f"moodle:forum:discussion:{did}",
                        "source_url": f"{ORIGIN}/mod/forum/discuss.php?d={did}",
                        "content_hash": content_hash(record_core),
                        "observed_at": now,
                    })

            # 2. Assignments / Projects
            for assign in catalog.get("assignments", []):
                aid = assign["id"]
                aname = html_mod.unescape(assign["name"])
                mod_type = assign.get("module", "assign")
                detail = {}
                if mod_type == "assign":
                    try:
                        detail = selected.call("core_webservice_get_site_info", refresh=True, _deep_fetch={
                            "op": "assignment_detail", "assignmentId": aid,
                        })
                    except MoodleError as exc:
                        errors.append({"course_id": cid, "assignment_id": aid, "stage": "assignment_detail", "error": exc.code})
                opened_text, due_text, due_epoch = _extract_due_from_dates(detail.get("dates"), is_quiz=False)
                if due_epoch is None:
                    # Fallback: match exact title prefix in snapshot calendar events for this course
                    for ev in snapshot_events_by_course.get(cid, []):
                        ev_name = html_mod.unescape(ev.get("name", "")).lower()
                        if aname.lower() in ev_name:
                            due_epoch = ev.get("time")
                            break
                desc_md = html_to_markdown(detail.get("description_html", ""))
                status_rows = detail.get("status_rows") or {}
                rubric = detail.get("rubric_criteria") or []
                attachments = detail.get("attachments") or []
                assign_url = f"{ORIGIN}/mod/{mod_type}/view.php?id={aid}"
                if mod_type == "assign" and desc_md:
                    try:
                        save_attachment_cache(pin, aid, {
                            "source_url": assign_url,
                            "sha256": hashlib.sha256(desc_md.encode("utf-8")).hexdigest(),
                            "observed_at": now,
                            "pages": 0,
                            "text": desc_md,
                        }, kind="description")
                    except ValueError:
                        pass
                if mod_type == "assign" and rubric:
                    try:
                        r_text = json.dumps(rubric, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                        save_attachment_cache(pin, aid, {
                            "source_url": assign_url,
                            "sha256": hashlib.sha256(r_text.encode("utf-8")).hexdigest(),
                            "observed_at": now,
                            "pages": 0,
                            "text": r_text,
                        }, kind="rubric")
                    except ValueError:
                        pass
                activities_out.append({
                    "id": aid,
                    "course_id": cid,
                    "course_name": cname,
                    "module": mod_type,
                    "name": aname,
                    "source_id": source_id("assignments", aid),
                    "source_url": assign_url,
                    "opened_text": opened_text,
                    "due_text": due_text,
                    "due_at_epoch": due_epoch,
                    "submission_status": status_rows.get("Submission status"),
                    "grading_status": status_rows.get("Grading status"),
                    "time_remaining": status_rows.get("Time remaining"),
                    "status_rows": status_rows,
                    "description_markdown": desc_md,
                    "rubric_present": bool(rubric),
                    "rubric_criteria_count": len(rubric),
                    "attachments": attachments,
                    "observed_at": now,
                })

            # 3. Quizzes / Tests
            for quiz in catalog.get("quizzes", []):
                qid = quiz["id"]
                qname = html_mod.unescape(quiz["name"])
                try:
                    qdetail = selected.call("core_webservice_get_site_info", refresh=True, _deep_fetch={
                        "op": "quiz_detail", "quizId": qid,
                    })
                except MoodleError as exc:
                    errors.append({"course_id": cid, "quiz_id": qid, "stage": "quiz_detail", "error": exc.code})
                    qdetail = {}
                opened_text, due_text, due_epoch = _extract_due_from_dates(qdetail.get("dates"), is_quiz=True)
                desc_md = html_to_markdown(qdetail.get("description_html", ""))
                info = qdetail.get("info") or []
                if info and not desc_md:
                    desc_md = "\n".join(info)
                activities_out.append({
                    "id": qid,
                    "course_id": cid,
                    "course_name": cname,
                    "module": "quiz",
                    "name": qname,
                    "source_id": f"moodle:quiz:cm:{qid}",
                    "source_url": f"{ORIGIN}/mod/quiz/view.php?id={qid}",
                    "opened_text": opened_text,
                    "due_text": due_text,
                    "due_at_epoch": due_epoch,
                    "submission_status": None,
                    "grading_status": None,
                    "time_remaining": None,
                    "status_rows": {},
                    "description_markdown": desc_md,
                    "rubric_present": False,
                    "rubric_criteria_count": 0,
                    "attachments": [],
                    "observed_at": now,
                })

        discussions_out.sort(key=lambda d: (d.get("modified_at") or d.get("created_at") or 0, d["discussion_id"]), reverse=True)
        payload = {
            "version": 1,
            "account_id": pin,
            "synced_at": now,
            "active_course_ids": [c["id"] for c in active_courses],
            "forums": forums_out,
            "discussions": discussions_out,
            "activities": activities_out,
        }
        save_deep_cache(pin, payload)
        return {
            "status": "ok",
            "synced_at": now,
            "active_courses": len(active_courses),
            "forums_scanned": len(forums_out),
            "discussions_cached": len(discussions_out),
            "posts_fetched": posts_fetched,
            "posts_reused": posts_reused,
            "activities_cached": len(activities_out),
            "assignments_cached": sum(1 for a in activities_out if a["module"] != "quiz"),
            "quizzes_cached": sum(1 for a in activities_out if a["module"] == "quiz"),
            "activities_with_due_date": sum(1 for a in activities_out if a.get("due_at_epoch")),
            "errors": errors,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--course-id", type=int, action="append", help="Restrict sync to specific course ID(s).")
    parser.add_argument("--max-discussions", type=int, default=10, help="Max discussions per forum (1..30).")
    parser.add_argument("--force-refresh-posts", action="store_true", help="Re-fetch discussion bodies even if modified_at is unchanged.")
    args = parser.parse_args()
    if not 1 <= args.max_discussions <= 30:
        parser.error("--max-discussions must be 1..30")
    try:
        receipt = deep_sync(
            course_ids=args.course_id,
            max_discussions_per_forum=args.max_discussions,
            force_refresh_posts=args.force_refresh_posts,
        )
        print(json.dumps(receipt, ensure_ascii=False))
    except MoodleError as exc:
        print(json.dumps({"status": "unavailable", "error": exc.code, "message": exc.message}))
        raise SystemExit(1) from None
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "unavailable", "error": str(exc)}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
