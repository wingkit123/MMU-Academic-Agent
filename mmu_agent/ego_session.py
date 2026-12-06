"""Explicit local commands for manual login handoff. Never exposed as MCP tools."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
from .client import MoodleError
from .ego_runtime import DEDICATED_READ_MARKER, DESIGNATED_BINDING, browser_lock, runtime_dir, mark_timeout, mark_operation, clear_operation, designated_binding, clear_dedicated_space_review


def session_action(action, user_finished=False):
    if os.getenv("MMU_BACKEND") != "ego" or os.getenv("MMU_ALLOW_REAL_DATA") != "yes":
        raise MoodleError("real_data_disabled", "Explicit Ego backend and authorization are required.")
    if action not in {"status", "prepare", "resume", "recover", "claim"} or (action in {"claim", "resume"} and not user_finished):
        raise MoodleError("invalid_action", "Resume requires explicit confirmation that the user finished sign-in.")
    template = Path(__file__).with_name("ego_session.mjs").read_text(encoding="utf-8-sig")
    read_only = action == "status"
    with browser_lock(allow_recovery=read_only or action in {"resume", "claim"}):
        directory = runtime_dir()
        if action in {"resume", "claim"}:
            marker = directory / "recovery-required"
            try:
                recorded_read = not marker.exists() or marker.read_text(encoding="utf-8") == DEDICATED_READ_MARKER
            except (OSError, UnicodeError):
                recorded_read = False
            if (directory / "shared-archive-intent.json").exists() or (
                marker.exists() and (
                    not recorded_read or not (directory / "designated-space.json").exists()
                )
            ):
                raise MoodleError("recovery_required", "The interrupted operation is not a verified dedicated read.")
        binding = designated_binding() if (directory / "designated-space.json").exists() else DESIGNATED_BINDING
        script = tempfile.NamedTemporaryFile(mode="w", suffix=".mjs", dir=runtime_dir(), encoding="utf-8", delete=False)
        try:
            with script:
                script.write("const INPUT = " + json.dumps({"action": action, **binding, "approvedUserSpace": DESIGNATED_BINDING}) + ";\n" + template)
            cmd = ["ego-browser", "nodejs", "-e", "await import(" + json.dumps(Path(script.name).as_uri()) + ")"]
            if not read_only:
                mark_operation()
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, check=False)
            except subprocess.TimeoutExpired:
                if not read_only:
                    mark_timeout()
                raise MoodleError("recovery_required", "Operation timed out; inspect the dedicated Task Space.") from None
            except OSError:
                if not read_only:
                    clear_operation()
                raise MoodleError("ego_unavailable", "Ego Browser is unavailable.") from None
        finally:
            Path(script.name).unlink(missing_ok=True)
        lines = [x.removeprefix("MMU_SESSION:") for x in (proc.stdout + "\n" + proc.stderr).splitlines() if x.startswith("MMU_SESSION:")]
        try:
            if proc.returncode or len(lines) != 1: raise ValueError()
            result = json.loads(lines[0])
            if not isinstance(result, dict): raise ValueError()
        except (ValueError, TypeError):
            raise MoodleError("ego_unavailable", "Ego returned an invalid result.") from None
        if read_only:
            if set(result) != {"status"} or result["status"] not in {
                "missing", "ambiguous", "binding_mismatch", "user_owned", "handoff_required",
                "agent_control", "unsupported_creator",
            }:
                raise MoodleError("ego_unavailable", "The designated Ego Space could not be checked.")
            return result
        if result.get("error") == "recovery_required":
            raise MoodleError("recovery_required", "Inspect the dedicated Task Space before recovery.")
        if "error" in result:
            allowed = {"profile_not_unique", "space_mismatch", "session_not_prepared", "user_control", "wrong_page", "not_waiting_for_user", "invalid_action", "ambiguous_page"}
            if set(result) != {"error"} or not isinstance(result["error"], str) or result["error"] not in allowed:
                raise MoodleError("recovery_required", "Inspect the dedicated Task Space before recovery.")
            code = result["error"]
            raise MoodleError(code, "Inspect the dedicated Task Space and recovery marker before retrying.")
        expected = "agent_control" if action in {"resume", "claim"} else "handed_off"
        if result != {"status": expected}:
            raise MoodleError("recovery_required", "Inspect the dedicated Task Space before recovery.")
        if action in {"resume", "claim"}:
            clear_dedicated_space_review()
        clear_operation()
        return {"status": result["status"]}


def main():
    parser = argparse.ArgumentParser(description="Prepare or resume the dedicated Ego session after explicit approval.")
    parser.add_argument("action", choices=["status", "prepare", "resume", "recover", "claim"])
    parser.add_argument("--user-finished", action="store_true", help="Confirm the user inspected the Space and returned control after sign-in or recovery")
    args = parser.parse_args()
    try:
        print(json.dumps(session_action(args.action, args.user_finished)))
    except MoodleError as error:
        parser.exit(1, f"{error.code}: {error.message}\n")

if __name__ == "__main__":
    main()
