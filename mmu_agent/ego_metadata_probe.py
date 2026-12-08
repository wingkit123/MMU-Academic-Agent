"""Local read-only single-course metadata counts; never an MCP tool."""
import json
from pathlib import Path
import subprocess
import tempfile
from .browser_runtime import browser_runner_command, resolve_browser_backend, resolve_cdp_url
from .client import MoodleError
from .ego_runtime import browser_lock, clear_operation, dedicated_profile_id, mark_operation, mark_timeout, rate_limit_wait, runtime_dir


def _live_probe(max_courses):
    from .backends import EgoBackend
    from .snapshot_sync import _course_modules
    client = EgoBackend()
    result = client.call("core_course_get_enrolled_courses_by_timeline_classification", {
        "classification": "inprogress", "limit": max_courses, "offset": 0,
    }, refresh=True)
    courses = result.get("courses")
    if (not isinstance(courses, list) or len(courses) > max_courses or
            any(not isinstance(course, dict) or type(course.get("id")) is not int or
                not 0 < course["id"] <= 2147483647 for course in courses)):
        raise MoodleError("invalid_response", "The local course sample was invalid.")
    if not courses:
        return {"status": "no_active_courses"}
    assignments, materials, truncated = _course_modules(client, courses)
    return {"status": "ok", "courses_sampled": len(courses), "assignments": len(assignments),
            "resources": len(materials), "coverage": "limit_reached" if truncated else "visible_module_metadata_only"}


def probe(*, max_courses=1, _test_origin=None, _test_space=None):
    if type(max_courses) is not int or not 1 <= max_courses <= 5:
        raise ValueError("max_courses must be 1..5")
    if _test_origin is None:
        return _live_probe(max_courses)
    from urllib.parse import urlsplit
    parsed = urlsplit(_test_origin)
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or parsed.port is None or parsed.path or parsed.query or parsed.fragment or parsed.username:
        raise ValueError("Invalid synthetic origin")
    template = Path(__file__).with_name("ego_metadata_probe_v2.mjs").read_text(encoding="utf-8-sig")
    browser_backend = resolve_browser_backend(default_when_unset="ego")
    with browser_lock():
        payload = {"origin": _test_origin, "space": _test_space or "MMU Academic Agent",
                   "mode": "synthetic", "browserBackend": browser_backend, "maxCourses": max_courses}
        if browser_backend == "cdp":
            payload["cdpUrl"] = resolve_cdp_url()
            payload["cdpAdapterUri"] = Path(__file__).with_name("browser_cdp.mjs").resolve().as_uri()
        else:
            payload["profileId"] = dedicated_profile_id()
        rate_limit_wait()
        script = tempfile.NamedTemporaryFile(mode="w", suffix=".mjs", dir=runtime_dir(), encoding="utf-8", delete=False)
        try:
            with script: script.write("const INPUT=" + json.dumps(payload) + ";\n" + template)
            command = browser_runner_command(script.name, browser_backend=browser_backend)
            mark_operation()
            try:
                proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=40, check=False)
            except subprocess.TimeoutExpired:
                mark_timeout(); raise MoodleError("recovery_required", "Inspect the dedicated browser session before retrying.") from None
            except OSError:
                clear_operation()
                err_code = "cdp_unavailable" if browser_backend == "cdp" else "ego_unavailable"
                raise MoodleError(err_code, "Browser runner is unavailable.") from None
        finally:
            Path(script.name).unlink(missing_ok=True)
        lines = [x.removeprefix("MMU_METADATA:") for x in (proc.stdout + "\n" + proc.stderr).splitlines() if x.startswith("MMU_METADATA:")]
        try:
            if proc.returncode or len(lines) != 1: raise ValueError()
            result = json.loads(lines[0])
            if not isinstance(result, dict): raise ValueError()
        except (ValueError, TypeError):
            err_code = "cdp_unavailable" if browser_backend == "cdp" else "ego_unavailable"
            raise MoodleError(err_code, "Invalid browser response; inspect the dedicated browser session.") from None
        safe = {"account_unavailable", "profile_mismatch", "space_unavailable", "user_control", "page_unavailable", "ambiguous_page", "cdp_unavailable", "invalid_cdp_url", "browser_dependency_missing", "origin_mismatch", "login_required", "account_unverified", "session_changed", "request_failed", "invalid_response", "moodle_error", "course_schema", "course_id_schema", "state_type_schema", "state_identity_schema", "state_modules_schema", "module_schema", "invalid_arguments"}
        if "error" in result:
            error = result["error"]
            if set(result) != {"error"} or not isinstance(error, str) or error not in safe:
                raise MoodleError("recovery_required", "Metadata probe returned an invalid error envelope.")
            clear_operation()
            raise MoodleError(error, "Metadata probe unavailable or not permitted.")
        if result == {"status":"no_active_courses"}:
            clear_operation()
            return result
        if set(result) != {"status", "courses_sampled", "assignments", "resources", "coverage"} or result.get("coverage") != "visible_module_metadata_only" or result.get("status") != "ok" or type(result.get("courses_sampled")) is not int or not 1 <= result["courses_sampled"] <= max_courses:
            raise MoodleError("recovery_required", "Invalid metadata summary; inspect the task space.")
        a, r = result.get("assignments"), result.get("resources")
        if type(a) is not int or type(r) is not int or min(a, r) < 0 or a + r > 10000 * result["courses_sampled"]:
            raise MoodleError("recovery_required", "Invalid metadata counts; inspect the task space.")
        clear_operation()
        return {"status":"ok", "courses_sampled":result["courses_sampled"], "assignments":a, "resources":r, "coverage":"visible_module_metadata_only"}


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-courses", type=int, choices=range(1, 6), default=1)
    args = parser.parse_args()
    try: print(json.dumps(probe(max_courses=args.max_courses)))
    except MoodleError as error: raise SystemExit(f"{error.code}: {error.message}") from None

if __name__ == "__main__": main()
