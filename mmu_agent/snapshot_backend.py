"""Read-only local snapshot adapter for local CLI and stdio-only MCP output."""
import os
from datetime import datetime, timedelta, timezone
from .academic_changes import CATEGORIES, calendar_records, change_continuity, change_records, content_hash
from .account_identity import load_pin
from .announcements_store import cache_freshness, load_deep_cache
from .clic_store import clic_freshness, load_clic_cache
from .client import MoodleError
from .outlook_store import load_outlook_cache, outlook_freshness
from .teams_store import load_teams_cache, teams_freshness
from .snapshot_codec import snapshot_status
from .snapshot_store import _read_snapshot, _set_paused


def _require_local_opt_in():
    if os.getenv("MMU_BACKEND") != "snapshot" or os.getenv("MMU_ALLOW_REAL_DATA") != "yes":
        raise MoodleError("real_data_disabled", "Local snapshot access requires explicit backend and real-data settings.")


class SnapshotBackend:
    def call(self, function, params=None, *, refresh=False):
        _require_local_opt_in()
        if function not in {"core_webservice_get_site_info", "core_course_get_enrolled_courses_by_timeline_classification", "core_calendar_get_action_events_by_timesort", "core_courseformat_get_state"}:
            raise MoodleError("unsupported", "This snapshot does not support the requested data.")
        try:
            pin = load_pin()
            data = _read_snapshot(pin)
            status = snapshot_status(data, pin)
        except MoodleError:
            raise
        except FileNotFoundError:
            raise MoodleError("snapshot_unavailable", "No validated local snapshot is available.") from None
        except Exception:
            raise MoodleError("snapshot_invalid", "The local snapshot could not be validated.") from None
        if function == "core_webservice_get_site_info":
            return {"snapshot_status": status}
        if not data["synced_at"]:
            raise MoodleError("snapshot_unavailable", "No successful local synchronization is available.")
        p = params or {}
        if not isinstance(p, dict):
            raise MoodleError("invalid_arguments", "Invalid snapshot arguments.")
        if function == "core_course_get_enrolled_courses_by_timeline_classification":
            if set(p) != {"classification", "limit", "offset"} or p["classification"] != "all":
                raise MoodleError("unsupported", "The snapshot supports only all-course classification.")
            if type(p["offset"]) is not int or p["offset"] < 0 or type(p["limit"]) is not int or not 1 <= p["limit"] <= 100:
                raise MoodleError("invalid_arguments", "Invalid snapshot pagination.")
            offset, limit = p["offset"], p["limit"]
            courses = [{"id": c["id"], "fullname": c["name"]} for c in data["courses"][offset:offset + limit]]
            return {"courses": courses, "nextoffset": offset + len(courses), "snapshot_status": status}
        if function == "core_courseformat_get_state":
            if set(p) != {"courseid"} or type(p["courseid"]) is not int or p["courseid"] not in {c["id"] for c in data["courses"]}:
                raise MoodleError("invalid_arguments", "The course is not present in the pinned account snapshot.")
            return {
                "assignments": [r for r in data["assignments"] if r["course_id"] == p["courseid"]],
                "materials": [r for r in data["materials"] if r["course_id"] == p["courseid"]],
                "coverage": "visible_course_module_metadata_only",
                "complete": False,
                "snapshot_status": status,
            }
        if set(p) - {"timesortfrom", "timesortto", "aftereventid", "limitnum"} or not {"timesortfrom", "aftereventid", "limitnum"} <= set(p):
            raise MoodleError("invalid_arguments", "Invalid snapshot calendar arguments.")
        if any(type(v) is not int or v < 0 for v in p.values()) or not 1 <= p["limitnum"] <= 50 or (p.get("timesortto") and p["timesortto"] < p["timesortfrom"]):
            raise MoodleError("invalid_arguments", "Invalid snapshot calendar arguments.")
        events = sorted((e for e in data["events"] if e["time"] >= p["timesortfrom"] and (not p.get("timesortto") or e["time"] <= p["timesortto"])), key=lambda e: (e["time"], e["id"]))
        cursor = p["aftereventid"]
        if cursor:
            indices = [i for i, event in enumerate(events) if event["id"] == cursor]
            if len(indices) != 1:
                raise MoodleError("invalid_cursor", "Snapshot event cursor is unavailable or ambiguous.")
            events = events[indices[0] + 1:]
        events = events[:p["limitnum"]]
        return {"events": events, "firstid": events[0]["id"] if events else 0, "lastid": events[-1]["id"] if events else 0, "snapshot_status": status}

    def academic_records(self, kind, *, last_observed_at=None, assignment_id=None):
        _require_local_opt_in()
        try:
            pin = load_pin()
            data = _read_snapshot(pin)
            status = snapshot_status(data, pin)
        except MoodleError:
            raise
        except FileNotFoundError:
            raise MoodleError("snapshot_unavailable", "No validated local snapshot is available.") from None
        except Exception:
            raise MoodleError("snapshot_invalid", "The local snapshot could not be validated.") from None
        if not data["synced_at"]:
            raise MoodleError("snapshot_unavailable", "No successful local synchronization is available.")
        if kind == "calendar":
            base = calendar_records(data, status)
            try:
                deep = load_deep_cache(pin)
            except (FileNotFoundError, ValueError):
                return base
            seen_assign_ids = set()
            for r in base["records"]:
                for a in deep.get("activities", []):
                    if a.get("course_id") == r.get("course_id") and a.get("due_at_epoch") == r.get("source_timestamp"):
                        seen_assign_ids.add(a["source_id"])
            extra = []
            for act in deep.get("activities", []):
                epoch = act.get("due_at_epoch")
                if not isinstance(epoch, int) or epoch <= 0 or act.get("source_id") in seen_assign_ids:
                    continue
                instant = datetime.fromtimestamp(epoch, timezone.utc)
                rec_core = {"id": act["id"], "course_id": act["course_id"], "name": act["name"], "time": epoch, "module": act["module"]}
                extra.append({
                    "source_id": act["source_id"],
                    "source_url": act["source_url"],
                    "source_url_scope": f"verified_{act['module']}",
                    "title": act["name"],
                    "course_id": act["course_id"],
                    "course_name": act.get("course_name"),
                    "source_timestamp": epoch,
                    "source_kind": f"moodle_{act['module']}_page",
                    "deadline_status": "confirmed_due",
                    "submission_status": act.get("submission_status"),
                    "due_at_utc": instant.isoformat().replace("+00:00", "Z"),
                    "due_at_local": instant.astimezone(timezone(timedelta(hours=8))).isoformat(),
                    "timezone": "Asia/Kuala_Lumpur",
                    "content_hash": content_hash(rec_core),
                })
            if extra:
                merged = sorted(base["records"] + extra, key=lambda r: (r["source_timestamp"], r["source_id"]))
                return {**base, "records": merged, "deep_activities_included": len(extra)}
            return base
        if kind == "changes":
            changes = change_records(data.get("changes"))
            if changes is not None:
                current = {(category, record["id"]): record for category in CATEGORIES for record in data[category]}
                changes = {**changes, "items": [{**item, "current_record": current.get((item["category"], item["id"]))} for item in changes["items"]]}
            return {
                "changes": changes,
                "snapshot_status": status,
                "continuity": change_continuity(changes, last_observed_at),
                "note": "Only the latest successful comparison is retained. Observed new records may have been missed before; not_observed never means deleted. Null changes means a comparison is not yet available.",
            }
        if kind == "assignment_bundle":
            if type(assignment_id) is not int or not 1 <= assignment_id <= 2147483647:
                raise MoodleError("invalid_arguments", "assignment_id must be a positive integer.")
            from .assignment_bundle import _assemble_cached_bundle
            result = _assemble_cached_bundle(pin, data, assignment_id, local_content=True)
            try:
                deep = load_deep_cache(pin)
                act = next((a for a in deep.get("activities", []) if a.get("id") == assignment_id), None)
                if act and result.get("status") == "available":
                    result["activity_details"] = {
                        "opened_text": act.get("opened_text"),
                        "due_text": act.get("due_text"),
                        "due_at_epoch": act.get("due_at_epoch"),
                        "submission_status": act.get("submission_status"),
                        "grading_status": act.get("grading_status"),
                        "time_remaining": act.get("time_remaining"),
                        "attachments": act.get("attachments") or [],
                        "observed_at": act.get("observed_at"),
                    }
            except (FileNotFoundError, ValueError):
                pass
            return result
        if kind == "announcements":
            try:
                deep = load_deep_cache(pin)
            except FileNotFoundError:
                raise MoodleError("unsupported", "No local announcements cache is available. Run deep-sync first.") from None
            except ValueError:
                raise MoodleError("snapshot_invalid", "The local announcements cache could not be validated.") from None
            course_id = assignment_id
            discussions = [d for d in deep.get("discussions", []) if d.get("course_id") == course_id]
            forums = [f for f in deep.get("forums", []) if f.get("course_id") == course_id]
            return {
                "forums": forums,
                "discussions": discussions,
                "synced_at": deep["synced_at"],
                "freshness": cache_freshness(deep["synced_at"]),
                "snapshot_status": status,
            }
        if kind in {"clic_schedule", "clic_attendance", "clic_exams"}:
            from .ego_runtime import is_module_enabled

            section_map = {
                "clic_schedule": ("class_schedule", "clic.class_schedule"),
                "clic_attendance": ("attendance", "clic.attendance"),
                "clic_exams": ("exam_timetable", "clic.examinations"),
            }
            section_key, pref_key = section_map[kind]
            try:
                clic = load_clic_cache(pin)
            except FileNotFoundError:
                raise MoodleError("clic_snapshot_unavailable", "No local CLIC snapshot is available. Run clic-sync after logging into CLIC.") from None
            except ValueError:
                raise MoodleError("clic_snapshot_invalid", "The local CLIC snapshot could not be validated.") from None
            if section_key in (clic.get("deleted_sections") or []):
                raise MoodleError("clic_snapshot_unavailable", f"The cached {section_key} partition was deleted.")
            section = clic[section_key]
            sec_ts = (clic.get("section_synced_at") or {}).get(section_key) or clic["synced_at"]
            disabled = not is_module_enabled(pref_key)
            result = {
                **section,
                "synced_at": sec_ts,
                "freshness": clic_freshness(sec_ts),
                "source_system": "mmu_clic",
            }
            if disabled:
                result["module_disabled"] = True
                result["note"] = "This CLiC module is currently disabled; showing previously cached data without collecting new updates."
            return result
        if kind == "outlook_messages":
            from .ego_runtime import is_module_enabled

            try:
                outlook = load_outlook_cache(pin)
            except FileNotFoundError:
                raise MoodleError("outlook_snapshot_unavailable", "No local Outlook snapshot is available. Run outlook-sync after logging into Outlook Web.") from None
            except ValueError:
                raise MoodleError("outlook_snapshot_invalid", "The local Outlook snapshot could not be validated.") from None
            result = {
                "status": "available",
                "source_system": "mmu_outlook",
                "mailbox_origin": outlook["mailbox_origin"],
                "synced_at": outlook["synced_at"],
                "freshness": outlook_freshness(outlook["synced_at"]),
                "messages": outlook["messages"],
                "untrusted_data": True,
            }
            if not is_module_enabled("outlook"):
                result["module_disabled"] = True
                result["note"] = "Outlook is currently disabled; showing previously cached data without collecting new updates."
            return result
        if kind == "teams_updates":
            from .ego_runtime import is_module_enabled

            try:
                teams = load_teams_cache(pin)
            except FileNotFoundError:
                raise MoodleError("teams_snapshot_unavailable", "No local Teams snapshot is available. Run teams-sync after logging into Teams Web.") from None
            except ValueError:
                raise MoodleError("teams_snapshot_invalid", "The local Teams snapshot could not be validated.") from None
            result = {
                "status": "available",
                "source_system": "mmu_teams",
                "teams_origin": teams["teams_origin"],
                "synced_at": teams["synced_at"],
                "freshness": teams_freshness(teams["synced_at"]),
                "items": teams["items"],
                "untrusted_data": True,
            }
            if not is_module_enabled("teams"):
                result["module_disabled"] = True
                result["note"] = "Microsoft Teams is currently disabled; showing previously cached data without collecting new updates."
            return result
        raise MoodleError("unsupported", "This snapshot does not support the requested projection.")


def set_snapshot_paused(paused):
    _require_local_opt_in()
    if type(paused) is not bool:
        raise MoodleError("invalid_arguments", "Invalid snapshot pause state.")
    try:
        _set_paused(load_pin(), paused)
    except MoodleError:
        raise
    except FileNotFoundError:
        raise MoodleError("snapshot_unavailable", "No validated local snapshot is available.") from None
    except Exception:
        raise MoodleError("snapshot_invalid", "The local snapshot could not be validated or updated.") from None
    return {"paused": paused, "note": "No synchronization or browser takeover was performed."}
