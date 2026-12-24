"""Post-setup module manager: `mmu.cmd configure`.

Allows students to enable/disable individual sync modules, choose whether to keep
or delete local encrypted cache partitions when disabling a module, and keep
background schedule options synchronized without re-running setup or re-binding.
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .account_identity import load_pin
from .calendar_sync import calendar_language
from .clic_store import delete_clic_section
from .client import MoodleError
from .ego_runtime import (EVENT_REMINDER_PRESETS, EVENT_REMINDERS_DEFAULT, MAX_EVENT_REMINDERS, REMINDER_PROFILES,
                          describe_event_reminders, load_user_preferences, normalize_calendar_id,
                          normalize_event_reminders, normalize_reminder_profile, parse_event_reminders,
                          save_user_preferences)
from .local_fs import emit, failure
from .outlook_store import delete_outlook_cache
from .syllabus_calendar import set_language
from .teams_store import delete_teams_cache

ROOT = Path(__file__).resolve().parents[1]

MODULES = [
    {"id": "1", "key": "ebwise", "label": "eBwise", "required": True, "cache_kind": None},
    {"id": "2", "key": "clic.attendance", "label": "CLiC Attendance", "required": False, "cache_kind": "clic:attendance"},
    {"id": "3", "key": "clic.class_schedule", "label": "CLiC Class Timetable", "required": False, "cache_kind": "clic:class_schedule"},
    {"id": "4", "key": "clic.examinations", "label": "CLiC Exam Timetable", "required": False, "cache_kind": "clic:exam_timetable"},
    {"id": "5", "key": "outlook", "label": "Outlook", "required": False, "cache_kind": "outlook"},
    {"id": "6", "key": "teams", "label": "Teams", "required": False, "cache_kind": "teams"},
    {"id": "7", "key": "schedule", "label": "Background Sync", "required": False, "cache_kind": None},
    {"id": "8", "key": "calendar", "label": "Google Calendar", "required": False, "cache_kind": None},
    {"id": "9", "key": "calendar.auto_write", "label": "Calendar Auto-Sync", "required": False, "cache_kind": None},
    {"id": "10", "key": "fast_check", "label": "Fast Check (15m)", "required": False, "cache_kind": None},
]

LANGUAGE_ID = str(len(MODULES) + 1)
LANGUAGE_LABELS = {"en": "English", "zh": "中文 (Chinese)"}
EVENT_REMINDERS_ID = str(len(MODULES) + 2)

_KEY_TO_MODULE = {m["key"]: m for m in MODULES}
_ID_TO_MODULE = {m["id"]: m for m in MODULES}


def _get_state(prefs, key):
    if key == "ebwise":
        return True
    if key.startswith("clic."):
        sub = key.split(".", 1)[1]
        return bool((prefs.get("clic") or {}).get(sub, True))
    if key == "calendar":
        return bool((prefs.get("calendar") or {}).get("enabled", False))
    if key == "calendar.auto_write":
        return bool((prefs.get("calendar") or {}).get("auto_write_authorized", False))
    if key == "fast_check":
        return bool(prefs.get("fast_check", False))
    return bool(prefs.get(key, True))


def _set_state(prefs, key, enabled):
    updated = {
        "clic": dict(prefs.get("clic") or {}),
        "outlook": bool(prefs.get("outlook", True)),
        "teams": bool(prefs.get("teams", True)),
        "schedule": bool(prefs.get("schedule", True)),
        "fast_check": bool(prefs.get("fast_check", False)),
        "calendar": dict(prefs.get("calendar") or {}),
    }
    if key.startswith("clic."):
        sub = key.split(".", 1)[1]
        updated["clic"][sub] = bool(enabled)
    elif key == "calendar":
        updated["calendar"]["enabled"] = bool(enabled)
        if not enabled:
            # Disabling Google Calendar revokes local auto-write authorization without deleting remote events.
            updated["calendar"]["auto_write_authorized"] = False
            updated["calendar"]["manual_write_confirmed"] = False
    elif key == "calendar.auto_write":
        updated["calendar"]["auto_write_authorized"] = bool(enabled)
        if enabled:
            updated["calendar"]["enabled"] = True
            updated["calendar"]["legacy_paused"] = False
    elif key in {"outlook", "teams", "schedule", "fast_check"}:
        updated[key] = bool(enabled)
    return updated


def _delete_module_cache(cache_kind):
    if not cache_kind:
        return "none"
    pin = load_pin()
    if cache_kind.startswith("clic:"):
        return delete_clic_section(pin, cache_kind.split(":", 1)[1])
    if cache_kind == "outlook":
        return delete_outlook_cache(pin)
    if cache_kind == "teams":
        return delete_teams_cache(pin)
    return "none"


def sync_schedule_with_preferences(prefs, *, apply_schedule=True):
    """Align Windows Scheduled Task switches with saved preferences when applicable."""
    if not apply_schedule or os.name != "nt":
        return {"applied": False, "status": "skipped"}
    installer = ROOT / "scripts" / "install-schedule.ps1"
    if not installer.is_file():
        return {"applied": False, "status": "installer_missing"}
    shell = shutil.which("pwsh") or shutil.which("powershell.exe")
    if not shell:
        return {"applied": False, "status": "shell_missing"}

    if not prefs.get("schedule", False):
        cmd = [shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(installer), "-Uninstall"]
    else:
        cmd = [shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(installer), "-ReplaceOptions"]
        if prefs.get("outlook"):
            cmd.append("-IncludeOutlook")
        if prefs.get("teams"):
            cmd.append("-IncludeTeams")
        if prefs.get("fast_check"):
            cmd.append("-FastCheck")
        else:
            cmd.append("-NoFastCheck")
        if not (prefs.get("calendar") or {}).get("auto_write_authorized", False):
            cmd.append("-SkipCalendar")

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"applied": False, "status": "error", "detail": str(exc)}
    if proc.returncode != 0:
        return {"applied": False, "status": "error", "exit_code": proc.returncode, "detail": (proc.stderr or proc.stdout).strip()[:300]}
    return {"applied": True, "status": "ok"}


def apply_module_change(module_key, enabled, *, delete_cache=False, sync_schedule=True):
    """Programmatic entry point for changing a single module preference and optional cache deletion."""
    mod = _KEY_TO_MODULE.get(module_key)
    if not mod:
        raise MoodleError("invalid_arguments", f"Unknown module '{module_key}'.")
    if mod["required"] and not enabled:
        raise MoodleError("module_required", "eBwise is required and cannot be disabled.")

    prefs = load_user_preferences()
    if module_key == "calendar.auto_write" and enabled and not prefs["calendar"]["manual_write_confirmed"]:
        raise MoodleError("confirmation_required", r"Run .\mmu.cmd calendar-sync and review the first changes before enabling automatic updates.")
    next_prefs = _set_state(prefs, module_key, enabled)
    saved = save_user_preferences(next_prefs)

    cache_status = "kept"
    if not enabled and delete_cache and mod["cache_kind"]:
        try:
            cache_status = _delete_module_cache(mod["cache_kind"])
        except Exception as exc:
            cache_status = f"error:{exc}"

    sched_result = {"applied": False, "status": "unchanged"}
    if sync_schedule and module_key in {"outlook", "teams", "schedule", "calendar", "calendar.auto_write", "fast_check"}:
        if saved.get("schedule") or module_key == "schedule":
            sched_result = sync_schedule_with_preferences(saved, apply_schedule=True)

    return {
        "status": "ok" if sched_result.get("status") != "error" else "partial",
        "module": module_key,
        "enabled": bool(enabled),
        "cache": cache_status,
        "schedule_sync": sched_result,
        "preferences": saved,
    }


def apply_calendar_preferences(*, calendar_id=None, reminder_profile=None, event_reminders=None):
    """Save the Google Calendar target, reminder profile and/or per-event notifications locally.

    event_reminders: text such as "7d,1d,30m,0" or "default", or an already normalized value.
    Local only: never contacts Google, creates calendars, writes or deletes events, or changes
    the Windows Scheduled Task. A new target revokes manual-write confirmation and automatic-write
    authorization, so the first write to it is reviewed again with .\\mmu.cmd calendar-sync."""
    if calendar_id is None and reminder_profile is None and event_reminders is None:
        raise MoodleError("invalid_arguments", "Give --calendar-id, --reminder-profile and/or --event-reminders.")
    prefs = load_user_preferences()
    cal = dict(prefs.get("calendar") or {})
    previous_target = cal.get("calendar_id")
    if calendar_id is not None:
        target = normalize_calendar_id(calendar_id)
        if target is None:
            raise MoodleError("invalid_arguments", "Invalid Google Calendar ID. Copy it from Google Calendar > Settings > "
                                                   "your calendar > Integrate calendar > Calendar ID, or use primary.")
        cal["calendar_id"] = target
    if reminder_profile is not None:
        profile = normalize_reminder_profile(reminder_profile)
        if profile is None:
            raise MoodleError("invalid_arguments", f"Unknown reminder profile. Choose one of: {', '.join(REMINDER_PROFILES)}.")
        cal["reminder_profile"] = profile
    if event_reminders is not None:
        parsed = parse_event_reminders(event_reminders) if isinstance(event_reminders, str) else normalize_event_reminders(event_reminders)
        if parsed is None:
            raise MoodleError("invalid_arguments", f"Give 1 to {MAX_EVENT_REMINDERS} reminder times, for example 7d,1d,30m,0.")
        cal["event_reminders"] = parsed
    target_changed = cal.get("calendar_id") != previous_target
    had_consent = bool(cal.get("manual_write_confirmed") or cal.get("auto_write_authorized"))
    if target_changed:
        cal["manual_write_confirmed"] = False
        cal["auto_write_authorized"] = False
    saved = save_user_preferences({**prefs, "calendar": cal})
    notes = []
    if target_changed:
        notes.append("Calendar target saved locally. Nothing was written to Google Calendar. Run .\\mmu.cmd calendar-sync -Preview, "
                     "then .\\mmu.cmd calendar-sync to review and confirm the first write to this calendar. "
                     "Events already in the previous calendar are not moved or deleted.")
    if reminder_profile is not None:
        notes.append("The reminder profile applies to reminders planned from now on. Reminder events already in Google Calendar are not deleted.")
    if event_reminders is not None:
        notes.append("Nothing was written to Google Calendar. The next .\\mmu.cmd calendar-sync lists the MMU events as changed "
                     "once so they get these notifications. Weekly class series already in Google Calendar keep theirs.")
    return {
        "status": "ok",
        "calendar_id": saved["calendar"]["calendar_id"],
        "reminder_profile": saved["calendar"]["reminder_profile"],
        "event_reminders": saved["calendar"].get("event_reminders"),
        "event_notifications": describe_event_reminders(saved["calendar"].get("event_reminders")),
        "target_changed": target_changed,
        "write_authorization_reset": bool(target_changed and had_consent),
        "writes_performed": 0,
        "schedule_sync": {"applied": False, "status": "unchanged"},
        "notes": notes,
        "preferences": saved,
    }


def render_menu(prefs):
    lines = ["", "MMU Academic Agent — Manage Modules", ""]
    for mod in MODULES:
        on = _get_state(prefs, mod["key"])
        state_str = "ON " if on else "OFF"
        suffix = "  Required" if mod["required"] else ""
        if mod["key"] == "calendar" and on:
            cal = prefs.get("calendar") or {}
            if cal.get("auto_write_authorized"):
                suffix = "  Auto-write authorized"
            elif cal.get("connected"):
                suffix = "  Connected (run .\\mmu.cmd calendar-sync once)"
            else:
                suffix = "  Run: .\\mmu.cmd calendar-sync"
        elif mod["key"] == "calendar.auto_write":
            suffix = "  Updates the calendar after each background sync" if on else "  Only when you run calendar-sync"
        elif mod["key"] == "fast_check":
            suffix = "  HTTP-only check every 15m (triggers sync on change)" if on else "  Twice-daily full sync only"
        lines.append(f" [{mod['id']:>2}] {mod['label']:<22} {state_str}{suffix}")
    lang = LANGUAGE_LABELS[calendar_language()]
    lines.append(f" [{LANGUAGE_ID:>2}] {'Language':<22} {lang}  Calendar events and notifications")
    cal = prefs.get("calendar") or {}
    lines.append(f" [{EVENT_REMINDERS_ID:>2}] {'Event notifications':<22} {describe_event_reminders(cal.get('event_reminders'))}"
                 "  Google Calendar alerts on each MMU event")
    lines.append(f"      Calendar target: {cal.get('calendar_id', 'primary')}, reminders: {cal.get('reminder_profile', 'active')}"
                 "  (change with -CalendarId / -ReminderProfile)")
    lines.append("")
    return "\n".join(lines)


def parse_menu_event_reminders(text):
    """Menu input: preset numbers 1-5, own times such as 2d / 4h / 90m / 0m, or D for the calendar default."""
    tokens = [t for t in str(text or "").replace(";", ",").replace(" ", ",").lower().split(",") if t]
    if len(tokens) == 1 and tokens[0] in {"d", EVENT_REMINDERS_DEFAULT}:
        return EVENT_REMINDERS_DEFAULT
    values = []
    for token in tokens:
        if token.isdigit():
            if not 1 <= int(token) <= len(EVENT_REMINDER_PRESETS):
                raise MoodleError("invalid_arguments", f"'{token}' is not on the list. For your own time add d, h or m, "
                                                       "for example 2d, 4h or 90m (0m = when the event starts).")
            values.append(f"{EVENT_REMINDER_PRESETS[int(token) - 1][1]}m")
        elif token in {"d", EVENT_REMINDERS_DEFAULT}:
            raise MoodleError("invalid_arguments", "Choose D on its own, or pick reminder times.")
        else:
            values.append(token)
    return parse_event_reminders(",".join(values))


def prompt_event_reminders(current):
    """Ask for per-event Google Calendar notifications. Returns the new value, or None to keep the current one."""
    print("")
    print("Google Calendar notifications on each MMU event (up to 5)")
    for index, (label, _) in enumerate(EVENT_REMINDER_PRESETS, start=1):
        print(f"  [{index}] {label}")
    print("  Or type your own time before the event: 2d (days), 4h (hours), 90m (minutes), 4 weeks at most.")
    print("  [D] Use the notifications set in Google Calendar (calendar default)")
    print(f"  Current: {describe_event_reminders(current)}")
    while True:
        try:
            raw = input(" Choose numbers and/or your own times, e.g. 1,3,4 or 2,90m (Enter = keep current): ").strip()
        except (EOFError, KeyboardInterrupt):
            print("")
            return None
        if not raw:
            return None
        try:
            return parse_menu_event_reminders(raw)
        except MoodleError as exc:
            print(f"  {exc.message}")


def _choose_event_reminders():
    current = (load_user_preferences().get("calendar") or {}).get("event_reminders")
    chosen = prompt_event_reminders(current)
    if chosen is None or chosen == current:
        print(f"Event notifications unchanged: {describe_event_reminders(current)}.")
        return None
    res = apply_calendar_preferences(event_reminders=chosen)
    print(f"Event notifications: {res['event_notifications']}.")
    for note in res["notes"]:
        print(note)
    return res


def _toggle_language():
    target = "en" if calendar_language() == "zh" else "zh"
    result = set_language(target)
    print(f"Language is now {LANGUAGE_LABELS[target]}.")
    if result.get("note"):
        print(result["note"])


def _interactive_loop(*, sync_schedule=True):
    while True:
        prefs = load_user_preferences()
        print(render_menu(prefs))
        try:
            choice = input(" Select a module to change (or press Enter to finish): ").strip()
        except (EOFError, KeyboardInterrupt):
            print("")
            return 0
        if not choice or choice.lower() in {"q", "quit", "exit"}:
            return 0
        if choice == LANGUAGE_ID:
            _toggle_language()
            continue
        if choice == EVENT_REMINDERS_ID:
            _choose_event_reminders()
            continue
        mod = _ID_TO_MODULE.get(choice)
        if not mod:
            print(f"Invalid selection. Choose a number between 1 and {EVENT_REMINDERS_ID}, or press Enter to finish.")
            continue
        if mod["required"]:
            print("eBwise is required and cannot be turned off.")
            continue

        currently_on = _get_state(prefs, mod["key"])
        if currently_on:
            delete_cache = False
            if mod["cache_kind"]:
                print(f"\nDisable {mod['label']}?\n")
                print(" [1] Keep cached data")
                print(f" [2] Delete cached {mod['label'].lower()} only")
                print(" [3] Cancel\n")
                print("Keeping data allows you to ask about your")
                print("previous data without collecting new data.\n")
                action = input(" Choose [1-3]: ").strip()
                if action == "3" or not action:
                    print("Cancelled. No changes made.")
                    continue
                if action == "2":
                    delete_cache = True
                elif action != "1":
                    print("Invalid option. No changes made.")
                    continue
            result = apply_module_change(mod["key"], False, delete_cache=delete_cache, sync_schedule=sync_schedule)
            print(f"{mod['label']} is now OFF (cache: {result['cache']}).")
            if result["schedule_sync"].get("status") == "error":
                print(f"Warning: preferences saved, but scheduled task update failed: {result['schedule_sync'].get('detail')}")
        else:
            if mod["key"] == "calendar.auto_write" and not prefs["calendar"]["manual_write_confirmed"]:
                print(r"Run .\mmu.cmd calendar-sync once and confirm the changes, then turn on automatic updates.")
                continue
            result = apply_module_change(mod["key"], True, delete_cache=False, sync_schedule=sync_schedule)
            print(f"{mod['label']} is now ON.")
            if mod["key"] == "calendar":
                print("Next: run .\\mmu.cmd calendar-sync (connects Google first, asks before writing).")
            if result["schedule_sync"].get("status") == "error":
                print(f"Warning: preferences saved, but scheduled task update failed: {result['schedule_sync'].get('detail')}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="Print current module preferences.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    parser.add_argument("--enable", metavar="MODULE", help="Enable a module non-interactively.")
    parser.add_argument("--disable", metavar="MODULE", help="Disable a module non-interactively.")
    parser.add_argument("--delete-cache", action="store_true", help="Delete the disabled module's local cache partition.")
    parser.add_argument("--no-schedule-sync", action="store_true", help="Do not update the Windows Scheduled Task.")
    parser.add_argument("--calendar-id", metavar="ID", help="Save the Google Calendar ID to sync to (local only; 'primary' is the default).")
    parser.add_argument("--reminder-profile", metavar="PROFILE", help="Advance reminder profile: active (default), balanced or quiet.")
    parser.add_argument("--event-reminders", metavar="TIMES",
                        help="Google Calendar notifications on each event, e.g. 7d,3d,1d,30m,0 (0 = at start, up to 5), or default.")
    parser.add_argument("--choose-event-reminders", action="store_true",
                        help="Ask for the event notifications interactively (used by setup).")
    args = parser.parse_args(argv)

    if args.enable and args.disable:
        emit(failure(MoodleError("invalid_arguments", "Use either --enable or --disable, not both.")))
        return 1
    calendar_change = args.calendar_id is not None or args.reminder_profile is not None or args.event_reminders is not None
    if calendar_change and (args.enable or args.disable or args.delete_cache):
        emit(failure(MoodleError("invalid_arguments", "Set --calendar-id/--reminder-profile/--event-reminders on their own, without --enable/--disable.")))
        return 1

    try:
        if args.choose_event_reminders:
            if not sys.stdin.isatty():
                raise MoodleError("invalid_arguments", "--choose-event-reminders needs an interactive terminal; use --event-reminders.")
            _choose_event_reminders()
            return 0
        if calendar_change:
            res = apply_calendar_preferences(calendar_id=args.calendar_id, reminder_profile=args.reminder_profile,
                                             event_reminders=args.event_reminders)
            if args.json:
                emit(res)
            else:
                print(f"Calendar target: {res['calendar_id']}")
                print(f"Reminder profile: {res['reminder_profile']}")
                print(f"Event notifications: {res['event_notifications']}")
                if res["write_authorization_reset"]:
                    print("Calendar write confirmation and automatic updates were turned off for the new target.")
                for note in res["notes"]:
                    print(note)
            return 0
        if args.enable:
            res = apply_module_change(args.enable, True, sync_schedule=not args.no_schedule_sync)
            emit(res) if args.json else print(f"{args.enable}: ON")
            return 0 if res["status"] == "ok" else 1
        if args.disable:
            res = apply_module_change(
                args.disable, False, delete_cache=args.delete_cache, sync_schedule=not args.no_schedule_sync
            )
            emit(res) if args.json else print(f"{args.disable}: OFF (cache: {res['cache']})")
            return 0 if res["status"] == "ok" else 1
        if args.list or args.json:
            prefs = load_user_preferences()
            emit({"status": "ok", "preferences": prefs}) if args.json else print(render_menu(prefs))
            return 0
        if not sys.stdin.isatty():
            emit({"status": "ok", "preferences": load_user_preferences()})
            return 0
        return _interactive_loop(sync_schedule=not args.no_schedule_sync)
    except Exception as exc:
        emit(failure(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
