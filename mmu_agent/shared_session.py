"""Create a blank MMU task space in the explicitly selected Space 2 profile."""
import json
import os
import re
from pathlib import Path
import subprocess
import tempfile
import uuid
from .client import MoodleError
from .ego_runtime import browser_lock, clear_operation, mark_operation, runtime_dir, user_space_binding, shared_space_binding, hold_shared_session
from .local_fs import atomic_replace


def create():
    with browser_lock():
        source = user_space_binding()
        path = runtime_dir() / "shared-space.json"
        if path.exists():
            raise MoodleError("space_already_bound", "A shared-session task space is already bound.")
        name = "MMU Academic shared-" + uuid.uuid4().hex
        pending = runtime_dir() / "shared-pending.json"
        if pending.exists():
            raise MoodleError("recovery_required", "Pending task-space state requires inspection.")
        mark_operation()
        try:
            with pending.open("x", encoding="utf-8") as stream:
                json.dump({"name": name, "profileId": source["profileId"]}, stream)
        except OSError:
            raise MoodleError("recovery_required", "Pending task-space state requires inspection.") from None
        template = Path(__file__).with_name("ego_shared_create.mjs").read_text(encoding="utf-8-sig")
        script = tempfile.NamedTemporaryFile(mode="w", suffix=".mjs", dir=runtime_dir(), encoding="utf-8", delete=False)
        try:
            with script:
                script.write("const INPUT=" + json.dumps({"name": name, "profileId": source["profileId"]}) + ";\n" + template)
            try:
                proc = subprocess.run(["ego-browser", "nodejs", "-e", "await import(" + json.dumps(Path(script.name).as_uri()) + ")"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=25, check=False)
            except OSError:
                pending.unlink(missing_ok=True)
                clear_operation()
                raise MoodleError("ego_unavailable", "Ego Browser could not be started.") from None
            except subprocess.TimeoutExpired:
                raise MoodleError("recovery_required", "Task-space creation is uncertain; inspect the task space before retrying.") from None
        finally:
            Path(script.name).unlink(missing_ok=True)
        lines = [line.removeprefix("MMU_SHARED:") for line in (proc.stdout + "\n" + proc.stderr).splitlines() if line.startswith("MMU_SHARED:")]
        try:
            if proc.returncode or len(lines) != 1: raise ValueError()
            result = json.loads(lines[0])
            if result.get("status") != "created" or type(result.get("id")) is not int or result["id"] <= 0 or result["id"] == 2: raise ValueError()
            with tempfile.NamedTemporaryFile(mode="w", dir=runtime_dir(), encoding="utf-8", delete=False) as stream:
                staged = Path(stream.name)
                json.dump({"id": result["id"], "name": name, "profileId": source["profileId"]}, stream)
                stream.flush()
                os.fsync(stream.fileno())
            if path.exists(): raise ValueError()
            atomic_replace(staged, path)
        except (OSError, ValueError, TypeError, AttributeError):
            raise MoodleError("recovery_required", "Task-space creation is uncertain; inspect the task space before retrying.") from None
        pending.unlink(missing_ok=True)
        clear_operation()
        return {"status": "created_blank"}


def handoff():
    with browser_lock():
        binding = shared_space_binding()
        if (runtime_dir() / "shared-user-control").exists():
            raise MoodleError("user_control", "The shared task space is already paused.")
        template = Path(__file__).with_name("ego_shared_handoff.mjs").read_text(encoding="utf-8-sig")
        script = tempfile.NamedTemporaryFile(mode="w", suffix=".mjs", dir=runtime_dir(), encoding="utf-8", delete=False)
        try:
            with script: script.write("const INPUT=" + json.dumps(binding) + ";\n" + template)
            mark_operation()
            try: hold_shared_session()
            except OSError: raise MoodleError("recovery_required", "Unable to establish the handoff pause marker.") from None
            try:
                proc = subprocess.run(["ego-browser", "nodejs", "-e", "await import(" + json.dumps(Path(script.name).as_uri()) + ")"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15, check=False)
            except OSError:
                (runtime_dir() / "shared-user-control").unlink(missing_ok=True)
                clear_operation()
                raise MoodleError("ego_unavailable", "Ego Browser could not be started.") from None
            except subprocess.TimeoutExpired:
                raise MoodleError("recovery_required", "Handoff state is uncertain; inspect the task space.") from None
        finally:
            Path(script.name).unlink(missing_ok=True)
        lines = [line.removeprefix("MMU_SHARED_HANDOFF:") for line in (proc.stdout + "\n" + proc.stderr).splitlines() if line.startswith("MMU_SHARED_HANDOFF:")]
        try:
            if proc.returncode or len(lines) != 1 or json.loads(lines[0]) != {"status": "handed_off"}: raise ValueError()
        except (ValueError, TypeError):
            raise MoodleError("recovery_required", "Handoff state is uncertain; inspect the task space.") from None
        clear_operation()
        return {"status": "handed_off"}


def prepare():
    create()
    return handoff()


def _write_archive_intent(directory, operation, archive_id, binding):
    intent = directory / "shared-archive-intent.json"
    with tempfile.NamedTemporaryFile(mode="w", dir=directory, encoding="utf-8", delete=False) as stream:
        staged = Path(stream.name)
        json.dump({"operation":operation, "archive_id":archive_id, "binding":binding}, stream)
        stream.flush(); os.fsync(stream.fileno())
    if intent.exists(): raise ValueError()
    os.rename(staged, intent)


def archive_binding(*, confirmed=False, user_finished=False):
    if confirmed is not True or user_finished is not True:
        raise MoodleError("confirmation_required", "Confirm archival and that the user finished using this task space.")
    with browser_lock():
        binding = shared_space_binding()
        directory = runtime_dir()
        latch = directory / "shared-user-control"
        active = directory / "shared-space.json"
        if not latch.is_file():
            raise MoodleError("not_paused", "Only a paused binding can be archived.")
        archive_id = uuid.uuid4().hex
        intent = directory / "shared-archive-intent.json"
        if intent.exists():
            raise MoodleError("recovery_required", "A prior archival requires inspection.")
        try:
            _write_archive_intent(directory, "archive", archive_id, binding)
            archive = directory / ("shared-archive-" + archive_id + ".json")
            with archive.open("x", encoding="utf-8") as stream:
                json.dump({"binding": binding, "paused": True}, stream)
                stream.flush()
                os.fsync(stream.fileno())
            with archive.open(encoding="utf-8") as stream:
                if json.load(stream) != {"binding": binding, "paused": True}: raise ValueError()
            active.unlink()
            latch.unlink()
            intent.unlink()
        except (OSError, ValueError, TypeError):
            raise MoodleError("recovery_required", "Binding archival is incomplete; inspect local runtime state.") from None
        return {"status": "archived", "archive_id": archive_id, "browser_unchanged": True}


def recover_archive(archive_id, *, confirmed=False):
    if confirmed is not True:
        raise MoodleError("confirmation_required", "Explicit confirmation of local archival recovery is required.")
    if not isinstance(archive_id, str) or not re.fullmatch(r"[0-9a-f]{32}", archive_id):
        raise MoodleError("invalid_arguments", "Invalid archive identifier.")
    with browser_lock(allow_recovery=True):
        directory = runtime_dir()
        active, latch, intent = directory / "shared-space.json", directory / "shared-user-control", directory / "shared-archive-intent.json"
        try:
            if (directory / "recovery-required").exists(): raise ValueError()
            with intent.open(encoding="utf-8") as stream: operation = json.load(stream)
            if set(operation) != {"operation","archive_id","binding"} or operation["operation"] not in {"archive","restore"} or operation["archive_id"] != archive_id: raise ValueError()
            binding = operation["binding"]; source = user_space_binding()
            if set(binding) != {"id","profileId","name"} or type(binding["id"]) is not int or binding["id"] <= 0 or binding["id"] == 2 or binding["profileId"] != source["profileId"] or not isinstance(binding["name"],str) or not re.fullmatch(r"MMU Academic shared-[0-9a-f]{32}",binding["name"]): raise ValueError()
            if active.exists():
                with active.open(encoding="utf-8-sig") as stream:
                    if json.load(stream) != binding: raise ValueError()
            if not latch.exists(): hold_shared_session()
            if not active.exists():
                with tempfile.NamedTemporaryFile(mode="w",dir=directory,encoding="utf-8",delete=False) as stream:
                    staged=Path(stream.name); json.dump(binding,stream); stream.flush(); os.fsync(stream.fileno())
                if active.exists(): raise ValueError()
                atomic_replace(staged, active)
            intent.unlink()
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            raise MoodleError("recovery_required", "Archival recovery could not be verified; state remains paused.") from None
        return {"status":"recovered_paused", "browser_unchanged":True}


def restore_binding(archive_id, *, confirmed=False):
    if confirmed is not True:
        raise MoodleError("confirmation_required", "Explicit confirmation of local binding restore is required.")
    if not isinstance(archive_id, str) or not re.fullmatch(r"[0-9a-f]{32}", archive_id):
        raise MoodleError("invalid_arguments", "Invalid archive identifier.")
    with browser_lock():
        directory = runtime_dir()
        active, latch = directory / "shared-space.json", directory / "shared-user-control"
        if active.exists() or latch.exists():
            raise MoodleError("space_already_bound", "An active or paused binding already exists.")
        intent = directory / "shared-archive-intent.json"
        if intent.exists():
            raise MoodleError("recovery_required", "A prior archival operation requires inspection.")
        try:
            with (directory / ("shared-archive-" + archive_id + ".json")).open(encoding="utf-8") as stream: saved = json.load(stream)
            source = user_space_binding()
            binding = saved["binding"]
            if set(saved) != {"binding", "paused"} or saved["paused"] is not True or set(binding) != {"id", "profileId", "name"} or type(binding["id"]) is not int or binding["id"] <= 0 or binding["id"] == 2 or binding["profileId"] != source["profileId"] or not isinstance(binding["name"], str) or not re.fullmatch(r"MMU Academic shared-[0-9a-f]{32}", binding["name"]): raise ValueError()
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            raise MoodleError("archive_invalid", "The local archive is unavailable or invalid.") from None
        try:
            _write_archive_intent(directory, "restore", archive_id, binding)
            with tempfile.NamedTemporaryFile(mode="w", dir=directory, encoding="utf-8", delete=False) as stream:
                staged = Path(stream.name)
                json.dump(binding, stream); stream.flush(); os.fsync(stream.fileno())
            if active.exists() or latch.exists(): raise ValueError()
            hold_shared_session()
            atomic_replace(staged, active)
            intent.unlink()
        except (OSError, ValueError, TypeError):
            raise MoodleError("recovery_required", "Binding restore is incomplete; inspect local runtime state.") from None
        return {"status": "restored_paused", "browser_unchanged": True}


def resume(*, user_finished=False):
    if user_finished is not True:
        raise MoodleError("confirmation_required", "Explicit confirmation that control was returned is required.")
    with browser_lock():
        binding = shared_space_binding()
        latch = runtime_dir() / "shared-user-control"
        if not latch.exists():
            raise MoodleError("not_paused", "The shared task space is not paused.")
        template = Path(__file__).with_name("ego_shared_resume.mjs").read_text(encoding="utf-8-sig")
        script = tempfile.NamedTemporaryFile(mode="w", suffix=".mjs", dir=runtime_dir(), encoding="utf-8", delete=False)
        try:
            with script:
                script.write("const INPUT=" + json.dumps(binding) + ";\n" + template)
            mark_operation()
            try:
                proc = subprocess.run(["ego-browser", "nodejs", "-e", "await import(" + json.dumps(Path(script.name).as_uri()) + ")"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15, check=False)
            except OSError:
                clear_operation()
                raise MoodleError("ego_unavailable", "Ego Browser could not be started; the space remains paused.") from None
            except subprocess.TimeoutExpired:
                raise MoodleError("recovery_required", "Control state is uncertain; the task space remains paused.") from None
        finally:
            Path(script.name).unlink(missing_ok=True)
        lines = [line.removeprefix("MMU_SHARED_RESUME:") for line in (proc.stdout + "\n" + proc.stderr).splitlines() if line.startswith("MMU_SHARED_RESUME:")]
        try:
            if proc.returncode or len(lines) != 1: raise ValueError()
            result = json.loads(lines[0])
            if result not in ({"status": "agent_control"}, {"status": "user_control"}, {"status": "finished_space_unavailable"}): raise ValueError()
        except (ValueError, TypeError):
            raise MoodleError("recovery_required", "Control state is uncertain; the task space remains paused.") from None
        clear_operation()
        if result["status"] == "finished_space_unavailable":
            raise MoodleError("finished_space_unavailable", "The finished space cannot be safely reclaimed automatically.")
        if result["status"] == "user_control":
            raise MoodleError("user_control", "Open Moodle in the task space and return control.")
        latch.unlink()
        return {"status": "resumed"}


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Manage the locally bound shared-session task space.")
    parser.add_argument("action", choices=["prepare", "handoff", "resume", "archive-binding", "restore-binding", "recover-archive"])
    parser.add_argument("--user-finished", action="store_true", help="Confirm the user explicitly returned control")
    parser.add_argument("--confirm-archive", action="store_true", help="Archive the paused local binding without touching browser tabs")
    parser.add_argument("--archive-id", help="Identifier of the local archive to restore")
    args = parser.parse_args()
    try:
        result = prepare() if args.action == "prepare" else handoff() if args.action == "handoff" else archive_binding(confirmed=args.confirm_archive, user_finished=args.user_finished) if args.action == "archive-binding" else restore_binding(args.archive_id, confirmed=args.confirm_archive) if args.action == "restore-binding" else recover_archive(args.archive_id, confirmed=args.confirm_archive) if args.action == "recover-archive" else resume(user_finished=args.user_finished)
        print(json.dumps(result))
    except MoodleError as error:
        parser.exit(1, f"{error.code}: {error.message}\n")


if __name__ == "__main__":
    main()
