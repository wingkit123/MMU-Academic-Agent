from copy import deepcopy
import httpx
from .browser_runtime import browser_runner_command, resolve_browser_backend, resolve_cdp_url, store_cdp_binding, validate_cdp_binding
from .client import ALLOWED, MoodleError, transport_diagnostics
from .ego_runtime import browser_lock, runtime_dir, mark_timeout, mark_operation, clear_operation, rate_limit_wait, dedicated_profile_id, user_space_binding, shared_space_binding, hold_user_space2, hold_shared_session, hold_dedicated_space  # noqa: F401  user_space_binding is patched by tests
from .ego_runtime import DESIGNATED_BINDING, designated_binding, store_designated_binding, validate_designated_binding

class MockBackend:
    """Synthetic responses only; no network or browser access."""
    def call(self, function, params=None, *, refresh=False):
        if function not in ALLOWED:
            raise MoodleError("not_allowed", "Function is not on the read-only allowlist.")
        p = params or {}
        responses = {
            "core_course_get_enrolled_courses_by_timeline_classification": {"courses": [{"id": 101, "fullname": "Synthetic example course"}], "nextoffset": 1},
            "core_calendar_get_action_events_by_timesort": {"events": [], "firstid": 0, "lastid": 0},
            "mod_assign_get_assignments": {"courses": [{"assignments": []}], "warnings": []},
            "mod_forum_get_forums_by_courses": [],
            "mod_forum_get_forum_discussions": {"discussions": [], "warnings": []},
            "core_course_get_contents": [],
        }
        if function == "core_webservice_get_site_info":
            return {"synthetic": True, "sitename": "Synthetic mock data"}
        if function == "core_calendar_get_action_events_by_timesort":
            return {"events": self._synthetic_action_events(p), "firstid": 0, "lastid": 0}
        if function not in responses:
            raise MoodleError("unsupported", "This function is not available in mock mode.")
        result = deepcopy(responses[function])
        if function == "core_course_get_enrolled_courses_by_timeline_classification" and p.get("offset", 0) > 0:
            result["courses"] = []
            result["nextoffset"] = p["offset"]
        return result

    @staticmethod
    def _synthetic_action_events(p):
        """Two sample deadlines relative to today, so get_upcoming_tasks shows something in mock mode."""
        import time
        day = 86400
        now = int(time.time()) // 3600 * 3600
        rows = [
            {"id": 9001, "name": "Synthetic assignment (mock data)", "modulename": "assign", "timesort": now + 3 * day},
            {"id": 9002, "name": "Synthetic quiz (mock data)", "modulename": "quiz", "timesort": now + 10 * day},
        ]
        start, end = p.get("timesortfrom", 0), p.get("timesortto")
        events = [{**row, "timestart": row["timesort"], "synthetic": True,
                   "course": {"id": 101, "fullname": "Synthetic example course"}}
                  for row in rows
                  if row["timesort"] >= start and (not end or row["timesort"] <= end) and row["id"] > p.get("aftereventid", 0)]
        return events[:p.get("limitnum", 25)]

    def academic_records(self, kind, *, last_observed_at=None, assignment_id=None):
        from .academic_changes import CATEGORIES, calendar_records, change_continuity, change_records, compare

        event = {"id": 7, "course_id": 101, "name": "Synthetic assignment action", "time": 1800000000}
        previous = dict.fromkeys(CATEGORIES, [])
        previous.update(synced_at=1799990000, events=[{**event, "time": 1799996400}])
        current = {**previous, "synced_at": 1799993600, "events": [event]}
        status = {"last_successful_sync": current["synced_at"], "freshness": "synthetic",
                  "complete": False, "coverage": "synthetic_action_events_only"}
        if kind == "assignment_bundle":
            if assignment_id != 7:
                return {"synthetic": True, "status": "assignment_not_in_snapshot", "complete": False}
            [due] = calendar_records(current, status)["records"]
            due.update(source_url="https://example.invalid/assignment/7", source_url_scope="verified_assignment",
                       source_assignment_id="moodle:assign:cm:7", deadline_status="confirmed_due",
                       source_event_type="due", source_verified_at=1799993601, source_modified_at=None)
            return {"synthetic": True, "status": "available", "complete": False,
                    "coverage": "cached_sources_only", "snapshot_freshness": "synthetic",
                    "content_trust": "untrusted_source",
                    "assignment": {"id": 7, "course_id": 101, "name": "Synthetic assignment"},
                    "sources": {
                        "description": {"status": "cached", "coverage": "rendered_assignment_description_only",
                                        "complete": False, "observed_at": 1799993600, "freshness": "synthetic",
                                        "record": {"source_url": "https://example.invalid/assignment/7", "text": "Synthetic instructions."}},
                        "pdf": {"status": "not_cached"},
                        "rubric": {"status": "not_cached"},
                        "other": {"status": "not_cached"},
                    }, "deadline": {"status": "last_verified_due", "complete": False,
                                    "source_verified_at": 1799993601, "freshness": "synthetic", "record": due}}
        if kind == "calendar":
            return {"synthetic": True, **calendar_records(current, status)}
        if kind == "clic_schedule":
            return {
                "synthetic": True,
                "source_system": "mmu_clic",
                "status": "available",
                "term": "2630 - Synthetic Trimester",
                "synced_at": current["synced_at"],
                "freshness": "synthetic",
                "records": [
                    {
                        "day": "Tuesday",
                        "date_label": "Tuesday, December 8",
                        "start_time": "10:00AM",
                        "course_code": "CDS1014",
                        "course_component": "Tutorial",
                        "room": "SYNTH-LAB-01",
                        "status": "Enrolled",
                    }
                ],
                "source_url": "https://example.invalid/clic/schedule",
            }
        if kind == "clic_attendance":
            return {
                "synthetic": True,
                "source_system": "mmu_clic",
                "status": "available",
                "term": "2630 - Synthetic Trimester",
                "barring_threshold_pct": 80.0,
                "at_risk_count": 0,
                "synced_at": current["synced_at"],
                "freshness": "synthetic",
                "records": [
                    {
                        "class_number": "1001",
                        "subject_area": "C",
                        "catalogue_number": "DS1014",
                        "course_code": "CDS1014",
                        "course_component": "Lecture",
                        "course_description": "SYNTHETIC DATA SCIENCE",
                        "lecturers_barring_list": None,
                        "current_attendance_pct": 100.0,
                        "barring_process_attendance_pct": 0.0,
                        "last_updated_by": None,
                        "last_updated_date": None,
                        "at_risk": False,
                    }
                ],
                "source_url": "https://example.invalid/clic/attendance",
            }
        if kind == "clic_exams":
            return {
                "synthetic": True,
                "source_system": "mmu_clic",
                "status": "not_viewable",
                "term": "2630 - Synthetic Trimester",
                "message": "Exam timetable is not viewable on CLIC at this time.",
                "synced_at": current["synced_at"],
                "freshness": "synthetic",
                "records": [],
                "source_url": "https://example.invalid/clic/exams",
            }
        if kind == "outlook_messages":
            return {
                "synthetic": True,
                "source_system": "mmu_outlook",
                "status": "available",
                "mailbox_origin": "https://outlook.office.com",
                "synced_at": current["synced_at"],
                "freshness": "synthetic",
                "untrusted_data": True,
                "messages": [
                    {
                        "message_id": "synthetic-owa-1",
                        "subject": "CDS1014 Assignment 1 Reminder",
                        "sender_name": "Synthetic Lecturer",
                        "sender_email": "lecturer@mmu.edu.my",
                        "received_at": "2026-12-08T09:00:00+08:00",
                        "is_read": False,
                        "folder": "Inbox",
                        "preview": "Synthetic academic email notice for local testing.",
                        "web_link": "https://outlook.office.com/mail/",
                        "is_academic": True,
                        "academic_signals": ["mmu_domain", "course:CDS1014", "kw:assignment"],
                        "untrusted_data": True,
                    }
                ],
            }
        if kind == "teams_updates":
            return {
                "synthetic": True,
                "source_system": "mmu_teams",
                "status": "available",
                "teams_origin": "https://teams.cloud.microsoft",
                "synced_at": current["synced_at"],
                "freshness": "synthetic",
                "untrusted_data": True,
                "items": [
                    {
                        "item_id": "synthetic-teams-post-1",
                        "kind": "channel_post",
                        "team_name": "CDS1014 Data Structures",
                        "channel_name": "General",
                        "author": "Synthetic Lecturer",
                        "title": "CDS1014 Replacement Lecture Announcement",
                        "timestamp": "2026-12-09T10:00:00+08:00",
                        "due_at": "",
                        "preview": "Friday tutorial moved to online Teams meeting at 14:00.",
                        "web_link": "https://teams.cloud.microsoft/",
                        "is_academic": True,
                        "academic_signals": ["course:CDS1014", "kw:announcement", "kw:lecture", "kw:meeting", "kw:replacement", "kw:tutorial"],
                        "untrusted_data": True,
                    },
                    {
                        "item_id": "synthetic-teams-assign-1",
                        "kind": "assignment",
                        "team_name": "CDS1014 Data Structures",
                        "channel_name": "Assignments",
                        "author": "",
                        "title": "Lab 3 Binary Trees",
                        "timestamp": "",
                        "due_at": "2026-12-14 23:59",
                        "preview": "Lab 3 Binary Trees Due 2026-12-14 23:59",
                        "web_link": "https://teams.cloud.microsoft/",
                        "is_academic": True,
                        "academic_signals": ["kind:assignment", "course:CDS1014", "kw:due", "kw:lab"],
                        "untrusted_data": True,
                    },
                ],
            }
        changes = change_records(compare(previous, current))
        return {"synthetic": True, "changes": changes, "snapshot_status": status,
                "continuity": change_continuity(changes, last_observed_at)}

class BrowserBackend:
    """Fixed-origin local browser bridge supporting Chrome/Edge CDP (default) and Ego Browser (optional)."""
    FUNCTIONS = {"core_course_get_enrolled_courses_by_timeline_classification", "core_calendar_get_action_events_by_timesort", "core_courseformat_get_state"}

    def __init__(self, *, _test_origin=None):
        import threading
        import urllib.parse
        self.synthetic = _test_origin is not None
        self.origin = _test_origin if self.synthetic else "https://ebwise.mmu.edu.my"
        if self.synthetic:
            parsed = urllib.parse.urlsplit(self.origin)
            if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or parsed.port is None or parsed.path or parsed.query or parsed.fragment or parsed.username:
                raise ValueError("Synthetic origin must be an exact loopback HTTP origin")
        self.lock = threading.Lock()
        self.cache = {}
        self.last_request = 0.0

    def call(self, function, params=None, *, refresh=False, _summary_only=False, _enrollment=None,
             _assignment_id=None, _folder_id=None, _rendered=None, _forum_metadata=False,
             _deep_fetch=None, _deep_catalog=False):
        import json
        import os
        import subprocess
        import sys
        import tempfile
        import time
        from pathlib import Path
        if function not in ALLOWED:
            raise MoodleError("not_allowed", "Function is not on the read-only allowlist.")
        if function not in self.FUNCTIONS and function != "core_webservice_get_site_info":
            raise MoodleError("unsupported", "This Ego function has not been verified or implemented.")
        if not self.synthetic and (os.getenv("MMU_BACKEND") not in {"browser", "ego"} or os.getenv("MMU_ALLOW_REAL_DATA") != "yes"):
            raise MoodleError("real_data_disabled", "Local live access requires explicit authorization.")
        default_driver = "ego" if (self.synthetic or os.getenv("MMU_BACKEND") == "ego") else "cdp"
        browser_backend = resolve_browser_backend(default_when_unset=default_driver)
        is_health = function == "core_webservice_get_site_info"
        if _enrollment is not None and (self.synthetic or not is_health or
                os.getenv("MMU_EGO_TARGET", "dedicated") != "dedicated" or
                os.getenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no") != "no"):
            raise MoodleError("invalid_configuration", "Account enrollment requires local-only dedicated browser verification.")
        params = {} if params is None else params
        schemas = {
            "core_course_get_enrolled_courses_by_timeline_classification": {"classification", "limit", "offset"},
            "core_calendar_get_action_events_by_timesort": {"timesortfrom", "timesortto", "aftereventid", "limitnum"},
            "core_courseformat_get_state": {"courseid"},
        }
        required = {"core_course_get_enrolled_courses_by_timeline_classification": {"classification", "limit", "offset"}, "core_calendar_get_action_events_by_timesort": {"timesortfrom", "aftereventid", "limitnum"}, "core_courseformat_get_state": {"courseid"}}
        if is_health and params:
            raise MoodleError("invalid_arguments", "Health check takes no arguments.")
        if not is_health and (not isinstance(params, dict) or set(params) - schemas[function] or not required[function] <= set(params)):
            raise MoodleError("invalid_arguments", "Unsupported request arguments.")
        for k, v in params.items():
            if k == "classification":
                if not isinstance(v, str) or v not in {"all", "allincludinghidden", "inprogress", "past", "future"}: raise MoodleError("invalid_arguments", "Invalid classification.")
            elif type(v) is not int or v < 0 or (k == "courseid" and v < 1) or (k == "limit" and not 1 <= v <= 100) or (k == "limitnum" and not 1 <= v <= 50) or v > 2147483647:
                raise MoodleError("invalid_arguments", "Invalid numeric argument.")
        if params.get("timesortto", 0) and params["timesortto"] < params.get("timesortfrom", 0):
            raise MoodleError("invalid_arguments", "Invalid time range.")
        if type(_summary_only) is not bool:
            raise MoodleError("invalid_arguments", "Invalid summary mode.")
        if type(_forum_metadata) is not bool or (_forum_metadata and (
                function != "core_courseformat_get_state" or _summary_only or self.synthetic
                or os.getenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no") != "no"
                or os.getenv("MMU_EGO_TARGET", "dedicated") != "dedicated")):
            raise MoodleError("invalid_arguments", "Forum metadata requires the local-only designated Space.")
        if type(_deep_catalog) is not bool or (_deep_catalog and (
                function != "core_courseformat_get_state" or _summary_only or _forum_metadata or self.synthetic
                or os.getenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no") != "no"
                or os.getenv("MMU_EGO_TARGET", "dedicated") != "dedicated")):
            raise MoodleError("invalid_arguments", "Deep catalog requires the local-only designated Space.")
        if _deep_fetch is not None and (not is_health or _enrollment is not None or _summary_only or _rendered is not None
                or self.synthetic or os.getenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no") != "no"
                or os.getenv("MMU_EGO_TARGET", "dedicated") != "dedicated"):
            raise MoodleError("invalid_arguments", "Deep fetch requires the local-only designated Space.")
        if _assignment_id is not None and (
                not _summary_only or function != "core_courseformat_get_state"
                or type(_assignment_id) is not int or not 1 <= _assignment_id <= 2147483647):
            raise MoodleError("invalid_arguments", "An assignment ID is only valid for the local course-card probe.")
        if _folder_id is not None and (
                not _summary_only or function != "core_courseformat_get_state" or _assignment_id is not None
                or type(_folder_id) is not int or not 1 <= _folder_id <= 2147483647):
            raise MoodleError("invalid_arguments", "A folder ID is only valid for the local course-card probe.")
        if _rendered is not None and (not is_health or _enrollment is not None or _summary_only):
            raise MoodleError("invalid_arguments", "Rendered capture requires the dedicated local read path.")
        if (_rendered is not None or (_summary_only and function == "core_courseformat_get_state")) and (
                self.synthetic or os.getenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no") != "no"
                or os.getenv("MMU_EGO_TARGET", "dedicated") != "dedicated"):
            raise MoodleError("invalid_arguments", "Course content probing requires the local-only designated Space.")
        key = (function, json.dumps(params, sort_keys=True), _summary_only)
        with self.lock, browser_lock():
            now = time.monotonic()
            if self.synthetic and not refresh and key in self.cache and now - self.cache[key][0] < 15:
                return deepcopy(self.cache[key][1])
            rate_limit_wait()
            target = "dedicated" if self.synthetic else os.getenv("MMU_EGO_TARGET", "dedicated")
            if target not in {"dedicated", "space2", "shared_session"}:
                raise MoodleError("invalid_configuration", "Unknown browser target.")
            if browser_backend == "cdp" and target != "dedicated":
                raise MoodleError("invalid_configuration", "Chrome/Edge CDP mode only supports the dedicated isolated profile.")
            if browser_backend == "ego" and target == "dedicated" and not self.synthetic and (runtime_dir() / "dedicated-session-review").exists():
                raise MoodleError("user_control", "The dedicated Space requires explicit handoff and resume before another request.")
            if target == "space2":
                raise MoodleError("space2_unavailable", "Automatic Space 2 reuse is disabled until claim ownership can be verified safely.")
            if browser_backend == "ego" and target == "shared_session" and (runtime_dir() / "shared-user-control").exists():
                raise MoodleError("user_control", "The shared task space is paused until explicit recovery.")
            if browser_backend == "ego" and target == "space2" and (runtime_dir() / "space2-user-control").exists():
                raise MoodleError("user_control", "Space 2 is paused until the user explicitly returns control.")
            nonce = None
            cdp_url = resolve_cdp_url() if browser_backend == "cdp" else None
            if (
                browser_backend == "cdp"
                and os.getenv("MMU_HTTP_DIRECT", "1") != "0"
                and not self.synthetic
                and not is_health
                and _enrollment is None
                and not _summary_only
                and not _forum_metadata
                and not _deep_catalog
                and _deep_fetch is None
                and _rendered is None
                and target == "dedicated"
            ):
                from .account_identity import load_pin
                from .http_direct import call_moodle_ajax

                expected_user_id = load_pin()
                try:
                    data = call_moodle_ajax(
                        self.origin,
                        function,
                        params,
                        cdp_url=cdp_url,
                        expected_user_id=expected_user_id,
                    )
                    store_cdp_binding({"backend": "cdp", "cdpUrl": cdp_url, "origin": self.origin}, expected_origin=self.origin)
                    return data
                except MoodleError as err:
                    if err.code in {"session_changed", "ambiguous_page", "origin_mismatch", "rate_limited", "account_mismatch", "login_required", "cdp_unavailable", "invalid_cdp_url", "browser_dependency_missing"}:
                        raise
                    # Fall back to browser bridge for unexpected Moodle/HTTP edge cases.
                except httpx.HTTPError:
                    pass
            if _enrollment is not None:
                from secrets import token_hex
                from .account_identity import canonical_user_id, load_pin
                identity = canonical_user_id(_enrollment)
                try:
                    current = load_pin()
                except MoodleError as error:
                    if error.code != "account_not_pinned":
                        raise
                else:
                    if current != identity:
                        raise MoodleError("account_mismatch", "The existing local Moodle pin conflicts with the authorized identity.")
                if browser_backend == "cdp":
                    binding = {"backend": "cdp", "cdpUrl": cdp_url, "origin": self.origin}
                else:
                    binding = designated_binding() if (runtime_dir() / "designated-space.json").exists() else DESIGNATED_BINDING
                nonce = token_hex(32)
            elif browser_backend == "cdp":
                binding = {"backend": "cdp", "cdpUrl": cdp_url, "origin": self.origin}
            elif self.synthetic:
                binding = {"profileId": dedicated_profile_id(), "name": "MMU Academic synthetic bridge"}
            elif target == "shared_session":
                binding = shared_space_binding()
            else:
                binding = designated_binding()
            payload = {
                "origin": self.origin,
                "function": function,
                "params": params,
                "browserBackend": browser_backend,
                "space": binding.get("name"),
                "spaceId": binding.get("id"),
                "mode": "synthetic" if self.synthetic else "shared_session" if target == "shared_session" else "live",
                "health": is_health,
                "summaryOnly": _summary_only,
                "profileId": binding.get("profileId"),
            }
            if browser_backend == "cdp":
                payload["cdpUrl"] = cdp_url
                payload["cdpAdapterUri"] = Path(__file__).with_name("browser_cdp.mjs").resolve().as_uri()
            if _forum_metadata:
                payload["forumMetadata"] = True
            if _deep_catalog:
                payload["deepCatalog"] = True
            if _deep_fetch is not None:
                payload["deepFetch"] = _deep_fetch
                payload["deepFetchUri"] = Path(__file__).with_name("ego_deep_fetch.mjs").resolve().as_uri()
            if _assignment_id is not None:
                payload["assignmentId"] = _assignment_id
            if _folder_id is not None:
                payload["folderId"] = _folder_id
            if _rendered is not None:
                payload["rendered"] = _rendered
                payload["renderedReaderUri"] = Path(__file__).with_name("ego_rendered_content.mjs").resolve().as_uri()
            if nonce:
                payload["enrollmentNonce"] = nonce
            if not self.synthetic:
                payload.update(pythonPath=str(Path(sys.executable).resolve()), pinTransportUri=Path(__file__).with_name("account_pin_transport.mjs").resolve().as_uri())
            if payload["mode"] == "live" and browser_backend == "ego":
                payload["approvedUserSpace"] = DESIGNATED_BINDING
            bridge = Path(__file__).with_name("ego_bridge.mjs").read_text(encoding="utf-8-sig")
            # The local-only script may contain request metadata, but never credentials or results.
            directory = runtime_dir()
            script = tempfile.NamedTemporaryFile(mode="w", suffix=".mjs", dir=directory, encoding="utf-8", delete=False)
            try:
                with script:
                    script.write("const INPUT = " + json.dumps(payload) + ";\n" + bridge)
                command = browser_runner_command(script.name, browser_backend=browser_backend)
                dedicated_read = target == "dedicated" and not self.synthetic
                mark_operation(dedicated_read=dedicated_read)
                try:
                    process = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=40, check=False)
                except subprocess.TimeoutExpired:
                    mark_timeout(dedicated_read=dedicated_read)
                    raise MoodleError("recovery_required", "Browser operation timed out; inspect the dedicated browser session before retrying.") from None
                except OSError:
                    clear_operation()
                    err_code = "cdp_unavailable" if browser_backend == "cdp" else "ego_unavailable"
                    err_msg = "Chrome/Edge CDP runner (Node.js) was unavailable." if browser_backend == "cdp" else "Ego Browser was unavailable."
                    raise MoodleError(err_code, err_msg) from None
            finally:
                Path(script.name).unlink(missing_ok=True)
            self.last_request = time.monotonic()
            lines = [line[len("MMU_RESULT:"):] for line in (process.stdout + "\n" + process.stderr).splitlines() if line.startswith("MMU_RESULT:")]
            try:
                if process.returncode or len(lines) != 1: raise ValueError()
                result = json.loads(lines[0])
                if not isinstance(result, dict): raise ValueError()
                fields = set(result)
                transport = result.get("transport")
                checked_transport = transport_diagnostics(transport)
                known_transport = fields == {"error", "transport"} and checked_transport and checked_transport == transport
                if not ((fields == {"error"} or known_transport) and isinstance(result["error"], str) or
                        fields == {"data"} and isinstance(result["data"], dict)):
                    raise ValueError()
            except (ValueError, TypeError):
                err_code = "cdp_unavailable" if browser_backend == "cdp" else "ego_unavailable"
                err_msg = "Chrome/Edge CDP bridge returned an invalid result." if browser_backend == "cdp" else "Ego Browser returned an invalid result."
                raise MoodleError(err_code, err_msg) from None
            if target == "space2":
                if type(result.get("claimedUserSpace")) is not bool:
                    raise MoodleError("recovery_required", "Space 2 state is uncertain; inspect it before retrying.")
                if result["claimedUserSpace"]:
                    cleanup = Path(__file__).with_name("ego_space2_finish.mjs").read_text(encoding="utf-8-sig")
                    closer = tempfile.NamedTemporaryFile(mode="w", suffix=".mjs", dir=directory, encoding="utf-8", delete=False)
                    try:
                        with closer:
                            closer.write("const INPUT = " + json.dumps({"profileId": binding["profileId"]}) + ";\n" + cleanup)
                        try:
                            done = subprocess.run(["ego-browser", "nodejs", "-e", "await import(" + json.dumps(Path(closer.name).as_uri()) + ")"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15, check=False)
                        except (OSError, subprocess.TimeoutExpired):
                            raise MoodleError("recovery_required", "Space 2 control could not be safely returned.") from None
                        finish_lines = [line[len("MMU_FINISH:"):] for line in (done.stdout + "\n" + done.stderr).splitlines() if line.startswith("MMU_FINISH:")]
                        try:
                            if done.returncode or len(finish_lines) != 1: raise ValueError()
                            finish_result = json.loads(finish_lines[0])
                            if not isinstance(finish_result, dict) or finish_result.get("status") not in {"returned", "user_control"}: raise ValueError()
                        except (ValueError, TypeError):
                            raise MoodleError("recovery_required", "Space 2 control could not be safely returned.") from None
                    finally:
                        Path(closer.name).unlink(missing_ok=True)
                    if finish_result["status"] == "user_control":
                        hold_user_space2()
                        clear_operation()
                        raise MoodleError("user_control", "Space 2 control was taken by the user; wait for explicit return.")
                if result.get("error") == "user_control":
                    hold_user_space2()
            if target == "shared_session" and result.get("error") == "user_control":
                hold_shared_session()
            if target == "shared_session" and result.get("error") in {"ego_unavailable", "space_mismatch"}:
                raise MoodleError("recovery_required", "Shared task space state is uncertain; inspect it before retrying.")
            clear_operation()
            if "error" in result:
                self.cache.clear()
                fallback_code = "cdp_unavailable" if browser_backend == "cdp" else "ego_unavailable"
                allowed_codes = {
                    "login_required", "account_unavailable", "account_unverified", "account_mismatch",
                    "session_changed", "profile_not_unique", "space_mismatch", "origin_mismatch",
                    "moodle_error", "invalid_response", "request_failed", "rate_limited",
                    "ego_unavailable", "cdp_unavailable", "invalid_cdp_url", "browser_dependency_missing",
                    "session_not_prepared", "user_control", "ambiguous_page",
                }
                code = result["error"] if isinstance(result["error"], str) and result["error"] in allowed_codes else fallback_code
                if browser_backend == "ego" and target == "dedicated" and not self.synthetic and code in {"login_required", "account_unverified", "account_mismatch", "session_changed", "space_mismatch", "origin_mismatch", "user_control", "ambiguous_page"}:
                    hold_dedicated_space()
                err_msg = (
                    "Browser request failed; check the dedicated Chrome/Edge CDP session (127.0.0.1:9224) and MMU login."
                    if browser_backend == "cdp"
                    else "Ego request failed; check the dedicated profile and authentication session."
                )
                raise MoodleError(code, err_msg, transport=result.get("transport"))
            if not isinstance(result.get("data"), dict):
                raise MoodleError("invalid_response", "Unexpected browser service response.")
            if nonce:
                import hashlib
                import hmac
                import re
                from .account_identity import save_verified_pin_locked
                proof = result["data"].get("proof")
                expected = hashlib.sha256(f"{nonce}:{identity}".encode("ascii")).hexdigest()
                if not isinstance(proof, str) or not re.fullmatch(r"[0-9a-f]{64}", proof):
                    raise MoodleError("account_unverified", "The authenticated account proof was invalid.")
                if not hmac.compare_digest(proof, expected):
                    raise MoodleError("account_mismatch", "The authenticated Moodle account did not match the authorized identity.")
                if browser_backend == "cdp":
                    verified_binding = validate_cdp_binding(result["data"].get("binding"), expected_origin=self.origin)
                    save_verified_pin_locked(identity)
                    store_cdp_binding(verified_binding, expected_origin=self.origin)
                else:
                    verified_binding = validate_designated_binding(result["data"].get("binding"))
                    if binding.get("id") is not None and binding != verified_binding:
                        raise MoodleError("space_mismatch", "The verified Ego Space conflicts with the local binding.")
                    save_verified_pin_locked(identity)
                    store_designated_binding(verified_binding)
                return {"status": "account_pinned_and_verified"}
            if self.synthetic:
                self.cache[key] = (time.monotonic(), result["data"])
                if len(self.cache) > 64: self.cache.pop(next(iter(self.cache)))
            return deepcopy(result["data"])


EgoBackend = BrowserBackend
