"""Read an already-open assignment, course Page resource or announcement locally."""
import argparse
import hashlib
import json
import os
import time
from collections import Counter

from .academic_changes import content_hash, source_id
from .attachment_cache import save as save_cached
from .account_identity import load_pin
from .backends import EgoBackend
from .client import MoodleError, ORIGIN
from .content_probe import parse_description
from .content_changes import recent_announcement_title_observed, track_observations
from .snapshot_codec import snapshot_status
from .snapshot_store import _acquisition_lock, _read_snapshot
from .snapshot_sync import _require_sync_opt_in


def parse_rubric(html):
    from scrapling import Selector

    rows = Selector(html).css("table.criteria tr.criterion")
    if not 0 < len(rows) <= 80:
        return []
    criteria = []
    for row in rows:
        descriptions = row.css("td.description")
        levels = row.css("td.levels .level")
        if len(descriptions) != 1 or not 0 < len(levels) <= 30:
            return []
        criterion = {"description": descriptions[0].get_all_text(strip=True), "levels": []}
        for node in levels:
            definition, score = node.css(".definition"), node.css(".scorevalue")
            if len(definition) != 1 or len(score) > 1:
                return []
            criterion["levels"].append({
                "definition": definition[0].get_all_text(strip=True),
                "score_display": (score[0].get_all_text(strip=True) or None) if score else None,
            })
        criteria.append(criterion)
    return criteria


def _parse(region, parser):
    if region["status"] != "observed":
        return region["status"], None
    try:
        parsed = parser(region["html"])
    except ImportError:
        return "parser_not_installed", None
    return ("parsed", parsed) if parsed else ("structure_not_recognized", None)


def _announcement(item):
    ident = item["id"]
    return {"id": ident, "title": item["title"], "source_id": f"moodle:forum:discussion:{ident}",
            "source_url": f"{ORIGIN}/mod/forum/discuss.php?d={ident}"}


def _project(result, *, local_content, observed_at, tracking_account=None, cache_account=None, cache_rubric=False):
    status = result["status"]
    receipt = {"status": status, "observed_at": observed_at, "complete": False}
    if "http_status" in result:
        receipt["http_status"] = result["http_status"]
    if "moodle_code" in result:
        receipt["moodle_code"] = result["moodle_code"]
    if status == "course_page":
        body_status, body = _parse(result["body"], parse_description)
        receipt.update(coverage="rendered_course_page_text_only", body_status=body_status)
        if body:
            ident = result["id"]
            if tracking_account is not None:
                key = f"material-page:{ident}"
                states = track_observations(tracking_account, {key: body}, observed_at=observed_at)
                receipt["content_changes"] = {"page_body": states[key]}
            if local_content:
                receipt["record"] = {"source_id": source_id("materials", ident),
                                     "source_url": f"{ORIGIN}/mod/page/view.php?id={ident}",
                                     "body_markdown": body, "content_hash": content_hash(body)}
    elif status in {"recent_news_block", "news_forum_page"}:
        items = result["items"]
        is_forum_page = status == "news_forum_page"
        title_source = "forum-page-title" if is_forum_page else "forum-title"
        title_changes = {}
        receipt.update(coverage="rendered_news_forum_page_only" if is_forum_page else "rendered_recent_news_only",
                       announcements=len(items),
                       item_limit_reached=result["item_limit_reached"])
        if tracking_account is not None and items:
            observations = {f"{title_source}:{item['id']}": item["title"] for item in items}
            title_changes = track_observations(tracking_account, observations, observed_at=observed_at)
            receipt["content_changes"] = {"visible_title_counts": dict(Counter(title_changes.values()))}
        if local_content:
            receipt["records"] = [_announcement(item) for item in items]
            for record in receipt["records"]:
                record["title_content_hash"] = content_hash(record["title"])
                if title_changes:
                    record["title_change"] = title_changes[f"{title_source}:{record['id']}"]
    elif status == "announcement_body":
        body_status, body = _parse(result["body"], parse_description)
        list_source = result.get("list_source", "recent_news_block")
        receipt.update(coverage="first_post_only", body_status=body_status, list_source=list_source)
        if tracking_account is not None and body:
            item = result["item"]
            source = {"news_forum_page": "forum-page-first-post", "rendered_discussion": "forum-rendered-first-post"}.get(
                list_source, "forum-first-post")
            key = f"{source}:{item['id']}"
            content = {"title": item["title"], "body_markdown": body}
            states = track_observations(tracking_account, {key: content}, observed_at=observed_at)
            receipt["content_changes"] = {"first_post": states[key]}
        if local_content and body:
            record = {**_announcement(result["item"]), "body_markdown": body,
                      "source_created_at": result.get("source_created_at"),
                      "source_modified_at": result["source_modified_at"]}
            receipt["record"] = {**record, "content_hash": content_hash(
                {"title": record["title"], "body_markdown": body})}
    elif status == "assignment_page":
        instruction_page = result.get("instruction_page", False)
        attachments = result.get("attachments", {"status": "not_observed", "links": []})
        links = attachments["links"]
        description_status, description = _parse(result["description"], parse_description)
        rubric_status, rubric = _parse(result["rubric"], parse_rubric)
        missing_scores = sum(level["score_display"] is None for row in rubric or [] for level in row["levels"])
        if missing_scores:
            rubric_status = "parsed_with_unobserved_scores"
        coverage = "rendered_assignment_instruction_header" if instruction_page else "rendered_assignment_regions_only"
        receipt.update(coverage=coverage, description_status=description_status, rubric_status=rubric_status,
                       rubric_criteria=len(rubric or []), attachment_status=attachments["status"],
                       attachment_links_observed=len(links))
        if rubric:
            receipt["rubric_scores_unobserved"] = missing_scores
        if tracking_account is not None:
            ident = result["id"]
            prefix = "assign-instruction" if instruction_page else "assign-page"
            keys = {"description": f"{prefix}:{ident}", "rubric": f"assign-rubric:{ident}",
                    "attachments": f"{prefix}-files:{ident}"}
            content = {"description": description, "rubric": rubric,
                       "attachments": sorted(links, key=lambda link: link["source_url"])}
            observations = {key: content[name] for name, key in keys.items() if content[name]}
            if missing_scores:
                observations.pop(keys["rubric"])
            states = track_observations(tracking_account, observations, observed_at=observed_at)
            receipt["content_changes"] = {name: states.get(key, "not_observed") for name, key in keys.items()}
        if cache_account is not None:
            if description and not instruction_page:
                ident = result["id"]
                receipt["cache_status"] = save_cached(cache_account, ident, {
                    "source_url": f"{ORIGIN}/mod/assign/view.php?id={ident}",
                    "sha256": hashlib.sha256(description.encode("utf-8")).hexdigest(),
                    "observed_at": observed_at, "pages": 0, "text": description,
                }, kind="description")
            else:
                receipt["cache_status"] = "description_not_observed"
            if cache_rubric and rubric and not missing_scores and not instruction_page:
                ident = result["id"]
                text = json.dumps(rubric, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                receipt["rubric_cache_status"] = save_cached(cache_account, ident, {
                    "source_url": f"{ORIGIN}/mod/assign/view.php?id={ident}",
                    "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                    "observed_at": observed_at, "pages": 0, "text": text,
                }, kind="rubric")
            elif cache_rubric:
                receipt["rubric_cache_status"] = "scores_unobserved" if missing_scores else "not_observed"
        if local_content and (description or rubric or links):
            ident = result["id"]
            record = {"description_markdown": description, "rubric_criteria": rubric}
            if links:
                record["attachments"] = sorted(links, key=lambda link: link["source_url"])
            source_url = f"{ORIGIN}/mod/assign/view.php?id={ident}"
            receipt["record"] = {
                **record, "source_id": source_id("assignments", ident),
                "source_url": source_url + ("&action=editsubmission" if instruction_page else ""),
                "content_hash": content_hash(record),
            }
    if tracking_account is not None:
        receipt.setdefault("content_changes", {"status": "no_verified_content"})
    return receipt


def capture(*, local_content=False, announcement_id=None, assignment_id=None, page_id=None, track_changes=False, cache_content=False, cache_rubric=False):
    _require_sync_opt_in()
    if os.getenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no") != "no":
        raise MoodleError("invalid_configuration", "Rendered capture is local only.")
    if (cache_content or cache_rubric) and (assignment_id is None or announcement_id is not None or page_id is not None):
        raise MoodleError("invalid_arguments", "Caching requires an exact assignment.")
    with _acquisition_lock():
        pin = load_pin()
        snapshot = _read_snapshot(pin)
        if snapshot["paused"] or snapshot_status(snapshot, pin)["freshness"] != "fresh_snapshot":
            return {"status": "fresh_unpaused_snapshot_required"}
        assignments = [item["id"] for item in snapshot["assignments"]]
        if assignment_id is not None and assignment_id not in assignments:
            return _project({"status": "assignment_not_in_snapshot"}, local_content=False, observed_at=int(time.time()))
        course_page = None
        if page_id is not None:
            page = next((item for item in snapshot["materials"] if item["id"] == page_id and item["module"] == "page"), None)
            if page is None:
                return _project({"status": "course_page_not_in_snapshot"}, local_content=False, observed_at=int(time.time()))
            course_page = {"id": page_id, "courseId": page["course_id"]}
        result = EgoBackend().call("core_webservice_get_site_info", refresh=True, _rendered={
            "courses": [item["id"] for item in snapshot["courses"]],
            "assignments": assignments,
            "announcementId": announcement_id,
            "announcementTitleObserved": isinstance(announcement_id, int) and recent_announcement_title_observed(pin, announcement_id),
            "assignmentId": assignment_id,
            "assignmentCourseId": next((item["course_id"] for item in snapshot["assignments"] if item["id"] == assignment_id), None),
            "coursePage": course_page,
        })
        return _project(result, local_content=local_content, observed_at=int(time.time()),
                        tracking_account=pin if track_changes else None, cache_account=pin if cache_content or cache_rubric else None,
                        cache_rubric=cache_rubric)


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog="Example: scripts/agent.ps1 capture-rendered")
    parser.add_argument("--local-content", action="store_true", help="Include the captured academic content in stdout.")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--assignment-id", type=int, help="Read only the exact assignment already open in the designated Space.")
    selection.add_argument("--page-id", type=int, help="Read only the exact Moodle Page resource already open in the designated Space.")
    selection.add_argument("--announcement-id", type=int, help="Read the root post of an announcement in the already-open list.")
    selection.add_argument("--first-visible-announcement", action="store_const", const="first_visible", dest="announcement_id",
                           help="Read the root post of the first eligible announcement in the already-open list.")
    parser.add_argument("--track-changes", action="store_true",
                        help="Compare observed assignment regions or a selected announcement against encrypted fingerprints.")
    parser.add_argument("--cache-content", action="store_true", help="Cache an exact assignment's observed description locally.")
    args = parser.parse_args()
    if isinstance(args.announcement_id, int) and not 1 <= args.announcement_id <= 2147483647:
        parser.error("--announcement-id must be within 1..2147483647")
    if args.assignment_id is not None and not 1 <= args.assignment_id <= 2147483647:
        parser.error("--assignment-id must be within 1..2147483647")
    if args.page_id is not None and not 1 <= args.page_id <= 2147483647:
        parser.error("--page-id must be within 1..2147483647")
    try:
        print(json.dumps(capture(local_content=args.local_content, announcement_id=args.announcement_id,
                                 assignment_id=args.assignment_id, page_id=args.page_id, track_changes=args.track_changes,
                                 cache_content=args.cache_content, cache_rubric=args.cache_content)))
    except MoodleError as error:
        print(json.dumps({"status": "unavailable", "error": error.code}))
        raise SystemExit(1) from None
    except (OSError, ValueError, TypeError, KeyError):
        print(json.dumps({"status": "unavailable", "error": "capture_unavailable"}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
