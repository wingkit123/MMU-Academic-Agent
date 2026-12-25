"""Split checkout and orphaned mmu-agent:// registration detection (doctor) and the guarded protocol repair.

Everything here is local and deterministic: Task Scheduler, wrapper files and the registry are replaced by
in-memory fakes. The PowerShell tests shadow every registry cmdlet with a function backed by a hashtable
and use a fake 'TestReg:' drive, so nothing is written to the real registry and no task is touched.
"""
import base64
import json
import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from mmu_agent import doctor
from mmu_agent import windows_installation as wi

ROOT = Path(__file__).resolve().parents[1]
MAIN, FAST = wi.TASK_NAMES
RUNTIME = r"C:\Users\Test User\AppData\Local\MMU-Academic-Agent\runtime"
CURRENT = r"C:\Users\Test User\MMU-Academic-Agent"
OTHER = r"C:\Users\Test User\Downloads\MMU-Academic-Agent-v0.3.4-windows\MMU-Academic-Agent"
PWSH = r"C:\Program Files\PowerShell\7\pwsh.exe"
WSCRIPT = r"C:\WINDOWS\System32\wscript.exe"
SHELL = r"C:\WINDOWS\System32\WindowsPowerShell\v1.0\powershell.exe"
CUR_HANDLER = CURRENT + r"\scripts\toast-action.ps1"
OLD_HANDLER = r"C:\Users\Test User\Downloads\MMU-Academic-Agent-v0.3.0\scripts\toast-action.ps1"
SECRETS = ("Test User", "Downloads", "v0.3.4", "v0.3.0", "-IncludeOutlook", "-File", ".vbs")


def never_same(_a, _b):
    return False


def task_args(root, extra=""):
    return f'-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "{root}\\scripts\\scheduled-sync.ps1"{extra}'


def make_wrapper(shell, arguments):
    """Byte-for-byte what Write-WindowlessWrapper in install-schedule.ps1 writes."""
    command = '""' + shell.replace('"', '""') + '"" ' + arguments.replace('"', '""')
    lines = ["Option Explicit", "Dim shell, exitCode", 'Set shell = CreateObject("Wscript.Shell")',
             f'exitCode = shell.Run("{command}", 0, True)', "WScript.Quit exitCode"]
    return "\r\n".join(lines) + "\r\n"


def wrapper_action(name, runtime=RUNTIME):
    return {"execute": WSCRIPT, "arguments": f'//B //Nologo "{runtime}\\{wi.wrapper_stem(name)}.vbs"'}


class Wrappers:
    def __init__(self, files=None):
        self.files = {k.casefold(): v for k, v in (files or {}).items()}
        self.calls = []

    def __call__(self, path):
        self.calls.append(path)
        return self.files.get(path.casefold())


def wrapper_files(main_root=CURRENT, fast_root=CURRENT, main_extra=" -IncludeOutlook"):
    return Wrappers({
        f"{RUNTIME}\\{MAIN}.vbs": make_wrapper(PWSH, task_args(main_root, main_extra)),
        f"{RUNTIME}\\{FAST}.vbs": make_wrapper(PWSH, task_args(fast_root, main_extra + " -FastCheck")),
    })


def found(*actions):
    return {"state": "found", "actions": list(actions)}


def inspect(entries, wrappers=None, runtime=RUNTIME):
    return wi.inspect_schedule(CURRENT, runtime_dir=runtime, query=lambda: entries,
                               read_wrapper=wrappers or Wrappers(), same_file=never_same)


# ---- Windows path comparison ---------------------------------------------------------------------

@pytest.mark.parametrize("a,b", [
    (r"C:\Users\Test User\MMU\scripts\scheduled-sync.ps1", r'"c:/users/test user/mmu/scripts/Scheduled-Sync.ps1"'),
    (r"C:\Users\Test User\MMU\\", r"C:\USERS\TEST USER\MMU"),
    (r"\\?\C:\Users\Test User\MMU", r"C:\Users\Test User\MMU"),
    (r"C:\a\.\b\x\..\c", r"C:\a\b\c"),
    (r"  C:\Program Files\MMU  ", r"c:\program files\mmu"),
])
def test_same_windows_path_variants(a, b):
    assert wi.same_windows_path(a, b, same_file=never_same)


@pytest.mark.parametrize("a,b", [
    (r"C:\Users\Test User\MMU", r"C:\Users\Test User\MMU v0.3.4"),
    (r"C:\MMU\scripts\scheduled-sync.ps1", r"D:\MMU\scripts\scheduled-sync.ps1"),
    (r"scripts\scheduled-sync.ps1", r"scripts\scheduled-sync.ps1"),
    (r"C:scripts\scheduled-sync.ps1", r"C:scripts\scheduled-sync.ps1"),
    (r"C:\Users\???\MMU", r"C:\Users\???\MMU"),
    ("", ""),
    (None, None),
])
def test_unusable_or_different_paths_never_match(a, b):
    assert not wi.same_windows_path(a, b, same_file=never_same)


def test_same_file_fallback_is_only_used_for_valid_absolute_paths():
    calls = []

    def same_file(a, b):
        calls.append((a, b))
        return True

    assert wi.same_windows_path(r"C:\PROGRA~1\MMU", r"C:\Program Files\MMU", same_file=same_file)
    assert not wi.same_windows_path(r"relative\MMU", r"C:\Program Files\MMU", same_file=same_file)
    assert calls == [(r"C:\PROGRA~1\MMU", r"C:\Program Files\MMU")]


@pytest.mark.parametrize("path", [
    r"\\server\share\MMU\scripts\scheduled-sync.ps1",
    r"//server/share/MMU/scripts/scheduled-sync.ps1",
    r"\\?\UNC\server\share\MMU\scripts\scheduled-sync.ps1",
    r"\\.\C:\MMU\scripts\scheduled-sync.ps1",
    r"\\.\pipe\mmu",
    r"\\?\Volume{12345678-1234-1234-1234-123456789abc}\MMU",
    r"\\?\GLOBALROOT\Device\HarddiskVolume1\MMU",
    r"\??\C:\MMU",
    r"C:\MMU\file.txt:stream",
])
def test_unc_and_device_paths_are_rejected_without_stat(path):
    calls = []

    def same_file(a, b):
        calls.append((a, b))
        return True

    assert wi.normalize_windows_path(path) is None
    assert not wi.same_windows_path(path, path, same_file=same_file)
    assert calls == []
    assert not wi.is_sync_script(path)


def test_local_long_path_prefix_is_kept():
    assert wi.normalize_windows_path(r"\\?\C:\Users\Test User\MMU\\") == r"c:\users\test user\mmu"
    assert wi.normalize_windows_path(r"\\?\c:\\") == "c:\\"


def test_default_same_file_never_stats_network_drives(monkeypatch):
    stats = []
    monkeypatch.setattr(wi.os.path, "samefile", lambda a, b: stats.append((a, b)) or True)
    monkeypatch.setattr(wi.os.path, "exists", lambda p: stats.append(p) or True)
    monkeypatch.setattr(wi, "_drive_type", lambda root: 4 if root == "Z:\\" else 3)  # Z: is a mapped share
    assert not wi._same_file(r"Z:\MMU\scripts\x.ps1", r"C:\MMU\scripts\x.ps1")
    assert wi.local_path_exists(r"Z:\MMU\scripts\toast-action.ps1") is None
    assert wi.local_path_exists(r"\\server\share\scripts\toast-action.ps1") is None
    assert stats == []
    assert wi._same_file(r"\\?\C:\PROGRA~1\MMU", r'"C:\Program Files\MMU"')
    assert stats == [(r"C:\PROGRA~1\MMU", r"C:\Program Files\MMU")]
    assert wi.local_path_exists(r"C:\MMU\scripts\toast-action.ps1") is True


def test_unknown_drive_type_is_not_local(monkeypatch):
    monkeypatch.setattr(wi, "_drive_type", lambda root: 0)
    monkeypatch.setattr(wi.os.path, "samefile", lambda a, b: pytest.fail("must not stat"))
    assert not wi._same_file(r"C:\a", r"C:\b")
    assert wi.local_path_exists(r"C:\a") is None


def test_stale_check_on_network_handler_is_unverified(monkeypatch):
    monkeypatch.setattr(wi, "_drive_type", lambda root: 4)
    monkeypatch.setattr(wi.os.path, "exists", lambda p: pytest.fail("must not stat"))
    handler = r"Z:\Old MMU\scripts\toast-action.ps1"
    registration = {"present": True, "handler": handler, "command": wi.expected_protocol_command(handler, SHELL)}
    assert wi.classify_toast_protocol(registration, CUR_HANDLER, shell=SHELL, same_file=never_same) == ("unverified", "not_local")


# ---- VBS wrapper and -File parsing ---------------------------------------------------------------

def test_unwrap_known_wrapper_with_spaces_round_trips():
    args = task_args(OTHER, " -IncludeOutlook -IncludeTeams")
    command = wi.unwrap_vbs_wrapper(make_wrapper(PWSH, args))
    assert command == f'"{PWSH}" {args}'
    shell, rest = wi.split_shell_command(command)
    assert shell == PWSH
    assert wi.script_from_arguments(rest) == OTHER + r"\scripts\scheduled-sync.ps1"


@pytest.mark.parametrize("mutate", [
    lambda t: t.replace("0, True)", "0, False)"),
    lambda t: t.replace("WScript.Quit exitCode", 'CreateObject("Wscript.Shell").Run "calc"\r\nWScript.Quit exitCode'),
    lambda t: "' comment\r\n" + t,
    lambda t: t.replace("Option Explicit", "Option Explicit : Execute x"),
    lambda t: t.replace('shell.Run("', 'shell.Exec("'),
    lambda t: "",
])
def test_unknown_wrapper_shapes_are_not_unwrapped(mutate):
    assert wi.unwrap_vbs_wrapper(mutate(make_wrapper(PWSH, task_args(CURRENT)))) is None
    assert wi.unwrap_vbs_wrapper(None) is None


@pytest.mark.parametrize("arguments,expected", [
    (task_args(CURRENT), CURRENT + r"\scripts\scheduled-sync.ps1"),
    (r"-file C:\MMU\scripts\scheduled-sync.ps1 -FastCheck", r"C:\MMU\scripts\scheduled-sync.ps1"),
    ('-File "a.ps1" -File "b.ps1"', None),
    ("-Command Get-Date", None),
    ("", None),
])
def test_script_from_arguments(arguments, expected):
    assert wi.script_from_arguments(arguments) == expected


SYNC = CURRENT + r"\scripts\scheduled-sync.ps1"


@pytest.mark.parametrize("arguments", [
    f'-NoProfile -Command "& calc" -File "{SYNC}"',
    f'-NoProfile -File "{SYNC}" -Command "& calc"',
    f'-c "& calc" -File "{SYNC}"',
    f'/Command calc -File "{SYNC}"',
    f'--command calc -File "{SYNC}"',
    f'-EncodedCommand ZQBjAGgAbwA= -File "{SYNC}"',
    f'-enc ZQBjAGgAbwA= -File "{SYNC}"',
    f'-e ZQBjAGgAbwA= -File "{SYNC}"',
    f'-ec ZQBjAGgAbwA= -File "{SYNC}"',
    f'-CommandWithArgs "& $args" -File "{SYNC}"',
    f'-cwa "& $args" -File "{SYNC}"',
    f'-Command "-File {SYNC}"',  # -File only inside the command text
    f'-NoProfile "-File {SYNC}"',  # quoted, so not a -File switch
    f'-f "{SYNC}"',  # abbreviated -File
    f'-File:"{SYNC}"',
    f'-File"{SYNC}"',
    f'-File "{SYNC}',  # unbalanced quote
    "-File",
    "-File -NoProfile",
])
def test_ambiguous_invocation_modes_are_not_a_script(arguments):
    assert wi.script_from_arguments(arguments) is None


def test_command_mode_task_is_never_current():
    action = {"execute": "powershell.exe", "arguments": f'-NoProfile -Command "& calc" -File "{SYNC}"'}
    assert inspect({MAIN: found(action), FAST: {"state": "absent"}})["tasks"][MAIN] == "unverifiable"
    wrappers = Wrappers({f"{RUNTIME}\\{MAIN}.vbs": make_wrapper(PWSH, f'-EncodedCommand ZQBjAGgAbwA= -File "{SYNC}"')})
    assert inspect({MAIN: found(wrapper_action(MAIN)), FAST: {"state": "absent"}}, wrappers)["tasks"][MAIN] == "unverifiable"


@pytest.mark.parametrize("extra", ["", " -IncludeOutlook -IncludeTeams -SkipCalendar -FastCheck", " -NotifyTest"])
def test_real_script_switches_are_not_mistaken_for_invocation_modes(extra):
    assert wi.script_from_arguments(task_args(CURRENT, extra)) == SYNC


# ---- scheduled task classification ---------------------------------------------------------------

def test_wrapped_tasks_targeting_this_checkout_are_current():
    wrappers = wrapper_files()
    report = inspect({MAIN: found(wrapper_action(MAIN)), FAST: found(wrapper_action(FAST))}, wrappers)
    assert report == {"state": "current", "tasks": {MAIN: "current", FAST: "current"}}
    assert len(wrappers.calls) == 2


def test_wrapped_tasks_targeting_extracted_release_are_another_checkout():
    report = inspect({MAIN: found(wrapper_action(MAIN)), FAST: found(wrapper_action(FAST))},
                     wrapper_files(main_root=OTHER, fast_root=OTHER))
    assert report == {"state": "other", "tasks": {MAIN: "other", FAST: "other"}}


def test_one_task_on_another_checkout_makes_the_whole_schedule_other():
    report = inspect({MAIN: found(wrapper_action(MAIN)), FAST: found(wrapper_action(FAST))},
                     wrapper_files(main_root=CURRENT, fast_root=OTHER))
    assert report["state"] == "other" and report["tasks"] == {MAIN: "current", FAST: "other"}


def test_direct_file_action_with_case_and_slash_variants_is_current():
    action = {"execute": r'"C:\WINDOWS\System32\WindowsPowerShell\v1.0\PowerShell.exe"',
              "arguments": '-NoProfile -File "c:/users/test user/mmu-academic-agent/Scripts/scheduled-sync.ps1"'}
    assert inspect({MAIN: found(action), FAST: {"state": "absent"}})["state"] == "current"


def test_main_current_and_fast_absent_is_current():
    report = inspect({MAIN: found(wrapper_action(MAIN)), FAST: {"state": "absent"}}, wrapper_files())
    assert report == {"state": "current", "tasks": {MAIN: "current", FAST: "absent"}}


@pytest.mark.parametrize("fast_root", [CURRENT, OTHER])
def test_fast_task_without_main_task_is_partial_not_current(fast_root):
    report = inspect({MAIN: {"state": "absent"}, FAST: found(wrapper_action(FAST))}, wrapper_files(fast_root=fast_root))
    assert report == {"state": "partial", "tasks": {MAIN: "absent", FAST: "current" if fast_root == CURRENT else "other"}}
    item = doctor.schedule_check(report)
    assert item["status"] == doctor.WARN and MAIN in item["detail"]
    assert "Manual option" in item["hint"] and "-RunNow" not in item["hint"]


def test_fast_unverifiable_without_main_is_partial():
    report = inspect({MAIN: {"state": "absent"}, FAST: found({"execute": "cmd.exe", "arguments": "/c x"})})
    assert report["state"] == "partial"


class _NoIO:
    def __init__(self, monkeypatch):
        self.calls = []
        monkeypatch.setattr(wi.os.path, "isfile", lambda p: self.calls.append(("isfile", p)) or True)
        monkeypatch.setattr("builtins.open", lambda *a, **k: self.calls.append(("open", a[0])) or pytest.fail("must not open"))


@pytest.mark.parametrize("drive_type", [4, 0, 5])  # DRIVE_REMOTE, unknown, CD-ROM
def test_wrapper_reader_never_touches_mapped_or_unknown_drives(monkeypatch, drive_type):
    monkeypatch.setattr(wi, "_drive_type", lambda root: drive_type)
    io = _NoIO(monkeypatch)
    path = f"Z:\\AppData\\Local\\MMU-Academic-Agent\\runtime\\{MAIN}.vbs"
    assert wi.read_wrapper_file(path) is None
    assert io.calls == []


@pytest.mark.parametrize("path", [rf"\\server\share\runtime\{MAIN}.vbs", rf"\\?\UNC\server\share\{MAIN}.vbs", "relative.vbs"])
def test_wrapper_reader_never_touches_unc_or_relative_paths(monkeypatch, path):
    monkeypatch.setattr(wi, "_drive_type", lambda root: 3)
    io = _NoIO(monkeypatch)
    assert wi.read_wrapper_file(path) is None
    assert io.calls == []


def test_mapped_localappdata_wrapper_is_unverifiable_without_io(monkeypatch):
    monkeypatch.setattr(wi, "_drive_type", lambda root: 4)
    io = _NoIO(monkeypatch)
    runtime = r"Z:\Users\Test User\AppData\Local\MMU-Academic-Agent\runtime"
    report = wi.inspect_schedule(CURRENT, runtime_dir=runtime, query=lambda: {
        MAIN: found(wrapper_action(MAIN, runtime)), FAST: {"state": "absent"}}, same_file=never_same)
    assert report == {"state": "unverifiable", "tasks": {MAIN: "unverifiable", FAST: "absent"}}
    assert io.calls == []


def test_wrapper_reader_reads_local_drive_through_helper(monkeypatch):
    monkeypatch.setattr(wi, "_drive_type", lambda root: 3 if root == "C:\\" else 4)
    seen = []
    monkeypatch.setattr(wi.os.path, "isfile", lambda p: seen.append(p) or True)

    class Stream:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self, _n):
            return make_wrapper(PWSH, task_args(CURRENT)).encode("ascii")

    monkeypatch.setattr("builtins.open", lambda p, mode: seen.append((p, mode)) or Stream())
    path = f"{RUNTIME}\\{MAIN}.vbs"
    assert wi.unwrap_vbs_wrapper(wi.read_wrapper_file('"\\\\?\\' + path + '"')) is not None
    assert seen == [path, (path, "rb")]


def test_no_tasks_is_absent_and_reads_nothing():
    wrappers = Wrappers()
    assert inspect({MAIN: {"state": "absent"}, FAST: {"state": "absent"}}, wrappers)["state"] == "absent"
    assert wrappers.calls == []


def test_failed_query_is_never_current():
    assert wi.inspect_schedule(CURRENT, runtime_dir=RUNTIME, query=lambda: None)["state"] == "query_failed"


@pytest.mark.parametrize("entry", [
    {"state": "error", "actions": []},
    {"state": "found", "actions": []},
    {"state": "weird"},
    "not a dict",
    found({"execute": "", "arguments": ""}),  # COM handler action
    found({"execute": r"C:\Windows\System32\cmd.exe", "arguments": "/c " + task_args(CURRENT)}),
    found({"execute": "pwsh.exe", "arguments": r"-File scripts\scheduled-sync.ps1"}),
    found({"execute": "pwsh.exe", "arguments": f'-File "{CURRENT}\\scripts\\other.ps1"'}),
    found({"execute": "pwsh.exe", "arguments": '-File "a.ps1" -File "b.ps1"'}),
    found({"execute": WSCRIPT, "arguments": "//B //Nologo"}),
])
def test_unknown_task_shapes_are_unverifiable(entry):
    report = inspect({MAIN: entry, FAST: {"state": "absent"}}, wrapper_files())
    assert report["state"] == "unverifiable" and report["tasks"][MAIN] == "unverifiable"


def test_missing_task_entry_is_unverifiable_not_absent():
    assert inspect({FAST: {"state": "absent"}})["tasks"][MAIN] == "unverifiable"


@pytest.mark.parametrize("arguments", [
    r'//B //Nologo "C:\Users\Test User\Documents\MMU-eBwise-Academic-Sync.vbs"',  # outside the runtime folder
    f'//B //Nologo "{RUNTIME}\\{FAST}.vbs"',  # the other task's wrapper
    f'//B //Nologo "{RUNTIME}\\notes.txt"',
    f'//B //Nologo "{RUNTIME}\\..\\{MAIN}.vbs"',
])
def test_unknown_wrapper_files_are_never_read(arguments):
    wrappers = wrapper_files()
    report = inspect({MAIN: found({"execute": WSCRIPT, "arguments": arguments}), FAST: {"state": "absent"}}, wrappers)
    assert report["tasks"][MAIN] == "unverifiable"
    assert wrappers.calls == []


def test_missing_runtime_dir_means_wrappers_are_unverifiable():
    wrappers = wrapper_files()
    report = wi.inspect_schedule(CURRENT, runtime_dir="", query=lambda: {MAIN: found(wrapper_action(MAIN))},
                                 read_wrapper=wrappers, same_file=never_same)
    assert report["tasks"][MAIN] == "unverifiable" and wrappers.calls == []


@pytest.mark.parametrize("text", [
    None,
    make_wrapper(r"C:\Windows\System32\cmd.exe", "/c " + task_args(CURRENT)),
    make_wrapper(PWSH, "-NoProfile -Command Get-Date"),
    make_wrapper(PWSH, r"-File C:\Users\???\MMU\scripts\scheduled-sync.ps1"),  # ASCII-mangled path
])
def test_unreadable_or_unknown_wrapper_contents_are_unverifiable(text):
    wrappers = Wrappers({f"{RUNTIME}\\{MAIN}.vbs": text})
    assert inspect({MAIN: found(wrapper_action(MAIN)), FAST: {"state": "absent"}}, wrappers)["tasks"][MAIN] == "unverifiable"


@pytest.mark.skipif(os.name != "nt", reason="real local-drive wrapper read is Windows only")
def test_wrapper_reader_only_reads_small_ascii_files(tmp_path):
    good = tmp_path / "w.vbs"
    good.write_bytes(make_wrapper(PWSH, task_args(CURRENT)).encode("ascii"))
    assert wi.read_wrapper_file(str(good)).startswith("Option Explicit")
    big = tmp_path / "big.vbs"
    big.write_bytes(b"x" * (wi.MAX_WRAPPER_BYTES + 1))
    assert wi.read_wrapper_file(str(big)) is None
    binary = tmp_path / "bin.vbs"
    binary.write_bytes("Option Explicit \u738b".encode("utf-8"))
    assert wi.read_wrapper_file(str(binary)) is None
    assert wi.read_wrapper_file(str(tmp_path / "missing.vbs")) is None
    assert wi.read_wrapper_file(str(tmp_path)) is None


# ---- Task Scheduler query ------------------------------------------------------------------------

def fake_run(stdout=b"", returncode=0, calls=None):
    def run(cmd, **kwargs):
        if calls is not None:
            calls.append((cmd, kwargs))
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=b"")
    return run


def test_query_is_read_only_powershell_with_utf8_output():
    calls = []
    payload = [{"name": MAIN, "state": "found", "actions": [{"execute": "pwsh.exe", "arguments": "-File \"C:\\Users\\\u738b\\MMU\\scripts\\scheduled-sync.ps1\""}]},
               {"name": FAST, "state": "absent", "actions": []}]
    entries = wi.query_scheduled_tasks(run=fake_run(json.dumps(payload, ensure_ascii=False).encode("utf-8"), calls=calls))
    assert entries[MAIN]["actions"][0]["arguments"].endswith("\\\u738b\\MMU\\scripts\\scheduled-sync.ps1\"")
    assert entries[FAST]["state"] == "absent"
    cmd, kwargs = calls[0]
    assert cmd[0].lower().endswith(r"windowspowershell\v1.0\powershell.exe")
    assert cmd[1:4] == ["-NoProfile", "-NonInteractive", "-EncodedCommand"] and kwargs["capture_output"]
    script = base64.b64decode(cmd[4]).decode("utf-16-le")
    assert "UTF8Encoding" in script and "Get-ScheduledTask" in script
    for verb in ("Register-ScheduledTask", "Unregister-ScheduledTask", "Set-ScheduledTask", "Start-ScheduledTask",
                 "Enable-ScheduledTask", "Disable-ScheduledTask", "Stop-ScheduledTask", "schtasks", "Get-Content"):
        assert verb not in script


@pytest.mark.parametrize("run", [
    fake_run(b"", returncode=3),
    fake_run(b"not json"),
    fake_run(b"\xff\xfe\x00bad"),
    fake_run(b'"just a string"'),
])
def test_failed_or_garbled_query_returns_none(run):
    assert wi.query_scheduled_tasks(run=run) is None


def test_query_accepts_single_object_and_ignores_unknown_tasks():
    out = json.dumps({"name": MAIN, "state": "absent", "actions": []}).encode("utf-8")
    assert wi.query_scheduled_tasks(run=fake_run(out)) == {MAIN: {"name": MAIN, "state": "absent", "actions": []}}
    other = json.dumps([{"name": "Evil", "state": "found", "actions": []}]).encode("utf-8")
    assert wi.query_scheduled_tasks(run=fake_run(other)) == {}


def test_query_timeout_returns_none():
    def run(*_a, **_k):
        raise subprocess.TimeoutExpired("powershell", 30)
    assert wi.query_scheduled_tasks(run=run) is None


# ---- doctor schedule check -----------------------------------------------------------------------

@pytest.mark.parametrize("report,status,installed", [
    ({"state": "absent", "tasks": {MAIN: "absent", FAST: "absent"}}, doctor.INFO, False),
    ({"state": "current", "tasks": {MAIN: "current", FAST: "absent"}}, doctor.OK, True),
    ({"state": "other", "tasks": {MAIN: "other", FAST: "current"}}, doctor.WARN, True),
    ({"state": "unverifiable", "tasks": {MAIN: "unverifiable", FAST: "absent"}}, doctor.WARN, True),
    ({"state": "query_failed", "tasks": {}}, doctor.INFO, False),
    (None, doctor.INFO, False),
])
def test_schedule_check_states(report, status, installed):
    item = doctor.schedule_check(report)
    assert item["name"] == "schedule" and item["status"] == status
    assert ("installed" in item["detail"]) is installed
    assert not any(s in json.dumps(item) for s in SECRETS)
    if status == doctor.WARN:
        assert "mmu.cmd schedule" in item["hint"]


def test_unknown_schedule_is_never_reported_as_current():
    for state in ("other", "unverifiable", "query_failed", "bogus"):
        item = doctor.schedule_check({"state": state, "tasks": {MAIN: state}})
        assert item["status"] != doctor.OK
        assert "runs this folder" not in item["detail"]
    other = doctor.schedule_check({"state": "other", "tasks": {MAIN: "current", FAST: "other"}})
    assert FAST in other["detail"] and MAIN not in other["detail"].replace(FAST, "")


@pytest.mark.skipif(os.name != "nt", reason="doctor schedule check is Windows only")
def test_check_schedule_never_guesses_when_inspection_fails(monkeypatch):
    def boom(_root):
        raise RuntimeError("boom")
    monkeypatch.setattr(wi, "inspect_schedule", boom)
    assert doctor.check_schedule()["detail"] == "Could not query Task Scheduler"
    monkeypatch.setattr(wi, "inspect_schedule", lambda _root: {"state": "other", "tasks": {MAIN: "other"}})
    assert doctor.check_schedule()["status"] == doctor.WARN


def test_doctor_report_links_other_checkout_schedule_to_dedicated_window(monkeypatch):
    for name in ("check_python", "check_node", "check_app_data", "check_dpapi", "check_account", "check_snapshot",
                 "check_gcalendar", "check_version", "check_toast_protocol"):
        monkeypatch.setattr(doctor, name, lambda n=name: doctor._check(n, doctor.OK, "ok"))
    monkeypatch.setattr(doctor, "check_browser", lambda url: [
        doctor._check("dedicated_window", doctor.WARN, "unavailable", "Run: mmu.cmd start-browser")])
    monkeypatch.setattr(doctor, "check_schedule", lambda: doctor.schedule_check({"state": "other", "tasks": {MAIN: "other"}}))
    report = doctor.run()
    assert report["status"] == "action_needed"
    assert "09:00/21:00" in next(c for c in report["checks"] if c["name"] == "dedicated_window")["detail"]


# ---- toast protocol classification ----------------------------------------------------------------

def cmd(handler):
    return wi.expected_protocol_command(handler, SHELL)


def reg(handler, command, present=True):
    return {"present": present, "handler": handler, "command": command}


class Exists:
    def __init__(self, *paths):
        self.paths = {p.casefold() for p in paths}
        self.calls = []

    def __call__(self, path):
        self.calls.append(path)
        return path.casefold() in self.paths


def classify(registration, exists=None):
    return wi.classify_toast_protocol(registration, CUR_HANDLER, shell=SHELL, path_exists=exists or Exists(), same_file=never_same)


def test_expected_command_matches_installer_format():
    assert cmd(OLD_HANDLER) == f'"{SHELL}" -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{OLD_HANDLER}" -Uri "%1"'
    assert '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{1}" -Uri "%1"' in (ROOT / "scripts/toast-protocol.ps1").read_text()


@pytest.mark.parametrize("registration,expected", [
    (None, ("unverified", "read_error")),
    (reg(None, None, present=False), ("absent", None)),
    (reg(CUR_HANDLER, cmd(CUR_HANDLER)), ("current", None)),
    (reg(CUR_HANDLER.upper(), cmd(CUR_HANDLER.upper())), ("current", None)),
    (reg(CUR_HANDLER.replace("\\", "/"), cmd(CUR_HANDLER.replace("\\", "/"))), ("current", None)),
    (reg(CUR_HANDLER, None), ("unverified", "command_mismatch")),
    # Marker says "this checkout" but the command still runs the old one: the old false positive.
    (reg(CUR_HANDLER, cmd(OLD_HANDLER)), ("unverified", "command_mismatch")),
    (reg(CUR_HANDLER, cmd(CUR_HANDLER) + " -Extra"), ("unverified", "command_mismatch")),
    (reg(OLD_HANDLER, cmd(OLD_HANDLER)), ("stale", None)),
    (reg(OLD_HANDLER, cmd(OLD_HANDLER).upper()), ("stale", None)),
    (reg(OLD_HANDLER, cmd(CUR_HANDLER)), ("unverified", "stale_command_mismatch")),
    (reg(OLD_HANDLER, 'notepad.exe "%1"'), ("unverified", "stale_command_mismatch")),
    (reg(OLD_HANDLER, None), ("unverified", "stale_command_mismatch")),
    (reg(None, 'notepad.exe "%1"'), ("unverified", "no_marker")),
    (reg(42, cmd(CUR_HANDLER)), ("unverified", "no_marker")),
])
def test_classify_toast_protocol(registration, expected):
    assert classify(registration) == expected


def test_live_other_installation_is_not_stale():
    exists = Exists(OLD_HANDLER)
    assert classify(reg(OLD_HANDLER, cmd(OLD_HANDLER)), exists) == ("other", None)
    assert exists.calls == [OLD_HANDLER]


@pytest.mark.parametrize("handler", [
    r"scripts\toast-action.ps1",
    r"\\server\share\MMU\scripts\toast-action.ps1",
    r"C:\MMU\..\Old\scripts\toast-action.ps1",
    r"C:\MMU\.\scripts\toast-action.ps1",
    r"C:\Old\scripts\evil.ps1",
    r"C:\Old\toast-action.ps1",
    "C:/Old/scripts/toast-action.ps1",
    r"C:\Old\scripts\toast-action.ps1 & calc",
])
def test_malformed_or_foreign_markers_are_unverified_without_touching_the_filesystem(handler):
    exists = Exists()
    assert classify(reg(handler, cmd(handler)), exists) == ("unverified", "foreign")
    assert exists.calls == []


class FakeKey:
    def __init__(self, values=None, children=None):
        self.values = values or {}
        self.children = children or {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeWinreg:
    """Only the read API: any write call would raise AttributeError."""
    HKEY_CURRENT_USER = "HKCU"
    KEY_READ = 0x20019
    REG_SZ = 1
    REG_DWORD = 4

    def __init__(self, tree, error=None):
        self.tree = tree
        self.error = error
        self.access = []

    def OpenKey(self, parent, sub, reserved, access):
        self.access.append(access)
        if self.error:
            raise self.error
        node = self.tree if parent == self.HKEY_CURRENT_USER else parent
        for part in sub.split("\\"):
            node = node.children.get(part) if isinstance(node, FakeKey) else None
            if node is None:
                raise FileNotFoundError(sub)
        return node

    def QueryValueEx(self, key, name):
        if name not in key.values:
            raise FileNotFoundError(name)
        return key.values[name]


_DEFAULT_COMMAND = object()


def protocol_tree(handler=(OLD_HANDLER, 1), command=_DEFAULT_COMMAND, with_command=True):
    if command is _DEFAULT_COMMAND:
        command = (cmd(OLD_HANDLER), 1)
    values = {"": ("URL:MMU Academic Agent", 1), "URL Protocol": ("", 1)}
    if handler is not None:
        values["MMUHandler"] = handler
    command_key = FakeKey({"": command} if command is not None else {})
    shell = FakeKey(children={"open": FakeKey(children={"command": command_key})}) if with_command else FakeKey()
    agent = FakeKey(values, {"shell": shell})
    return FakeKey(children={"Software": FakeKey(children={"Classes": FakeKey(children={"mmu-agent": agent})})})


def test_read_toast_protocol_is_read_only_and_typed():
    fake = FakeWinreg(protocol_tree())
    assert wi.read_toast_protocol(fake) == {"present": True, "handler": OLD_HANDLER, "command": cmd(OLD_HANDLER)}
    assert set(fake.access) == {FakeWinreg.KEY_READ}
    assert wi.read_toast_protocol(FakeWinreg(FakeKey())) == {"present": False, "handler": None, "command": None}
    assert wi.read_toast_protocol(FakeWinreg(protocol_tree(with_command=False)))["command"] is None
    assert wi.read_toast_protocol(FakeWinreg(protocol_tree(handler=(7, 4))))["handler"] is None
    assert wi.read_toast_protocol(FakeWinreg(protocol_tree(handler=None)))["handler"] is None
    assert wi.read_toast_protocol(FakeWinreg(FakeKey(), error=PermissionError("denied"))) is None


def test_inspect_toast_protocol_never_guesses_on_read_failure():
    def boom():
        raise RuntimeError("no winreg")
    assert wi.inspect_toast_protocol(CUR_HANDLER, read=boom, shell=SHELL) == ("unverified", "read_error")
    stale = wi.inspect_toast_protocol(CUR_HANDLER, read=lambda: reg(OLD_HANDLER, cmd(OLD_HANDLER)), shell=SHELL,
                                      path_exists=Exists())
    assert stale == ("stale", None)


@pytest.mark.parametrize("state,reason,status", [
    ("absent", None, doctor.INFO),
    ("current", None, doctor.OK),
    ("stale", None, doctor.WARN),
    ("other", None, doctor.WARN),
    ("unverified", "command_mismatch", doctor.WARN),
    ("unverified", "foreign", doctor.WARN),
    ("unverified", "read_error", doctor.WARN),
    ("bogus", None, doctor.WARN),
])
def test_toast_protocol_check_states(state, reason, status):
    item = doctor.toast_protocol_check(state, reason)
    assert item["name"] == "toast_protocol" and item["status"] == status
    if status == doctor.OK:
        assert "hint" not in item
    else:
        assert item.get("hint")
        assert_safe_hint(item["hint"])
    assert not any(s in json.dumps(item) for s in SECRETS)
    assert doctor._CHECK_LABELS["toast_protocol"]


def assert_safe_hint(hint):
    # Doctor never suggests a command that syncs (schedule -RunNow can write Google Calendar) or removing
    # another installation.
    assert "-RunNow" not in hint and "uninstall" not in hint.casefold() and "remove" not in hint.casefold(), hint


@pytest.mark.parametrize("state,reason", [("absent", None), ("stale", None), ("unverified", "command_mismatch")])
def test_repairable_protocol_hints_give_the_protocol_only_command(state, reason):
    hint = doctor.toast_protocol_check(state, reason)["hint"]
    assert ". .\\scripts\\toast-protocol.ps1; Set-MmuToastProtocol" in hint
    assert "-ExecutionPolicy Bypass" in hint and "only" in hint
    assert "mmu.cmd schedule" not in hint


@pytest.mark.parametrize("state,reason", [("other", None), ("unverified", "foreign"), ("unverified", "not_local"),
                                          ("unverified", "read_error"), ("unverified", "stale_command_mismatch")])
def test_live_or_unknown_protocol_owners_get_no_change_command(state, reason):
    item = doctor.toast_protocol_check(state, reason)
    assert item["status"] == doctor.WARN
    assert "Set-MmuToastProtocol" not in item["hint"] and "mmu.cmd" not in item["hint"]
    assert_safe_hint(item["hint"])


@pytest.mark.parametrize("state", ["absent", "current", "partial", "other", "unverifiable", "query_failed"])
def test_schedule_hints_never_run_a_sync(state):
    item = doctor.schedule_check({"state": state, "tasks": {MAIN: state}})
    if item["status"] == doctor.OK:
        assert "hint" not in item
    if item.get("hint"):
        assert_safe_hint(item["hint"])
    if item["status"] == doctor.WARN:
        assert "Manual option" in item["hint"] and "does not start a sync" in item["hint"]


def test_doctor_never_recommends_run_now():
    assert "-RunNow" not in (ROOT / "mmu_agent/doctor.py").read_text(encoding="utf-8")


def test_doctor_sources_never_write_registry_or_tasks():
    for rel in ("mmu_agent/doctor.py", "mmu_agent/windows_installation.py"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        for needle in ("SetValue", "CreateKey", "DeleteKey", "DeleteValue", "Register-ScheduledTask", "schtasks /Change",
                       "schtasks /Delete", "schtasks /Create"):
            assert needle not in text, (rel, needle)
    # Doctor only prints the protocol command as a manual option; the inspection module never names it.
    assert "Set-MmuToastProtocol" not in (ROOT / "mmu_agent/windows_installation.py").read_text(encoding="utf-8")


# ---- PowerShell: guarded repair and the scheduled-sync protocol check ----------------------------

_PS_FAKE_REGISTRY = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
$global:Reg = @{}
$global:Calls = New-Object System.Collections.ArrayList
function Test-Path {
  param($LiteralPath, $Path, $PathType)
  $p = if ($LiteralPath) { [string]$LiteralPath } else { [string]$Path }
  if ($p -like 'TestReg:*' -or $p -like 'HKCU:*') { return $global:Reg.ContainsKey($p) }
  return [IO.File]::Exists($p)
}
function Get-Item {
  param($LiteralPath, $ErrorAction)
  $p = [string]$LiteralPath
  if (-not $global:Reg.ContainsKey($p)) { throw "missing key" }
  $item = [pscustomobject]@{ KeyPath = $p }
  $item | Add-Member -MemberType ScriptMethod -Name GetValue -Value {
    param($n)
    $k = $global:Reg[$this.KeyPath]
    if ($n -eq '') { return $k.default }
    return $k.props[$n]
  }
  return $item
}
function Get-ItemPropertyValue {
  param($LiteralPath, $Name, $ErrorAction)
  $k = $global:Reg[[string]$LiteralPath]
  if (-not $k -or -not $k.props.ContainsKey($Name)) { throw 'no value' }
  return $k.props[$Name]
}
function New-Item {
  param($Path, [switch]$Force)
  [void]$global:Calls.Add('new-item')
  if (-not $global:Reg.ContainsKey([string]$Path)) { $global:Reg[[string]$Path] = @{ props = @{}; default = $null } }
}
function New-ItemProperty {
  param($LiteralPath, $Name, $Value, $PropertyType, [switch]$Force)
  [void]$global:Calls.Add("prop:$Name")
  $global:Reg[[string]$LiteralPath].props[$Name] = $Value
}
function Set-Item {
  param($LiteralPath, $Value)
  [void]$global:Calls.Add('set')
  $global:Reg[[string]$LiteralPath].default = $Value
}
function Remove-Item {
  param($LiteralPath, [switch]$Recurse, [switch]$Force, $ErrorAction)
  [void]$global:Calls.Add('remove')
  foreach ($k in @($global:Reg.Keys)) { if ($k -eq $LiteralPath -or $k.StartsWith("$LiteralPath\")) { $global:Reg.Remove($k) } }
}
function Write-Warning { param($Message) [void]$global:Calls.Add('warning') }
"""

_PS_INSTALL_CASES = _PS_FAKE_REGISTRY + r"""
. $env:MMU_TEST_PROTOCOL
$handler = Join-Path (Split-Path -Parent $env:MMU_TEST_PROTOCOL) 'toast-action.ps1'
$base = 'TestReg:\mmu-agent'
$key = "$base\shell\open\command"
$cases = $env:MMU_TEST_CASES | ConvertFrom-Json
$results = @()
foreach ($c in $cases) {
  $global:Reg = @{}
  $global:Calls = New-Object System.Collections.ArrayList
  $owner = $null
  if ($null -ne $c.owner) { $owner = ([string]$c.owner).Replace('{CURRENT_UPPER}', $handler.ToUpperInvariant()).Replace('{CURRENT}', $handler) }
  $command = $null
  if ($null -ne $c.command) { $command = ([string]$c.command).Replace('{EXPECTED}', (Get-MmuToastProtocolCommand -Handler $owner)) }
  if ($c.exists) {
    $props = @{}
    if ($null -ne $owner) { $props['MMUHandler'] = $owner }
    $global:Reg[$base] = @{ props = $props; default = 'URL:MMU Academic Agent' }
    if ($null -ne $command) { $global:Reg[$key] = @{ props = @{}; default = $command } }
  }
  $before = Test-MmuToastProtocolCurrent -Base $base -Handler $handler
  Set-MmuToastProtocol -Base $base -Remove:([bool]$c.remove)
  $after = Test-MmuToastProtocolCurrent -Base $base -Handler $handler
  $ownerAfter = $null
  if ($global:Reg.ContainsKey($base)) { $ownerAfter = $global:Reg[$base].props['MMUHandler'] }
  $commandAfter = $null
  if ($global:Reg.ContainsKey($key)) { $commandAfter = $global:Reg[$key].default }
  $results += [pscustomobject]@{
    id = [string]$c.id; base_exists = $global:Reg.ContainsKey($base)
    owner_before = $owner; command_before = $command; owner = $ownerAfter; command = $commandAfter
    calls = @($global:Calls); current_before = [bool]$before; current_after = [bool]$after
    handler = $handler; expected = (Get-MmuToastProtocolCommand -Handler $handler)
  }
}
[Console]::Out.Write((ConvertTo-Json -InputObject $results -Depth 5 -Compress))
"""


def _shell(shell):
    if os.name != "nt":
        pytest.skip("Windows PowerShell test")
    exe = shutil.which(shell)
    if not exe:
        pytest.skip(f"{shell} not installed")
    return exe


def _run_ps(exe, script, env):
    result = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
                            env={**os.environ, **env}, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stdout.decode("utf-8", "replace") + result.stderr.decode("utf-8", "replace")
    return json.loads(result.stdout.decode("utf-8").strip())


@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh"])
def test_installer_repairs_only_orphaned_mmu_registration(tmp_path, shell):
    exe = _shell(shell)
    gone = str(tmp_path / "MMU-Academic-Agent v0.3.0" / "scripts" / "toast-action.ps1")
    live = tmp_path / "MMU live copy" / "scripts" / "toast-action.ps1"
    live.parent.mkdir(parents=True)
    live.write_text("# other installation", encoding="ascii")
    cases = [
        {"id": "absent", "exists": False},
        {"id": "current_ok", "exists": True, "owner": "{CURRENT}", "command": "{EXPECTED}"},
        {"id": "current_case", "exists": True, "owner": "{CURRENT_UPPER}", "command": "{EXPECTED}"},
        {"id": "current_bad_command", "exists": True, "owner": "{CURRENT}", "command": 'notepad.exe "%1"'},
        {"id": "orphan", "exists": True, "owner": gone, "command": "{EXPECTED}"},
        {"id": "orphan_command_mismatch", "exists": True, "owner": gone, "command": "{EXPECTED} -Extra"},
        {"id": "orphan_no_command", "exists": True, "owner": gone},
        {"id": "live_other", "exists": True, "owner": str(live), "command": "{EXPECTED}"},
        {"id": "no_marker", "exists": True, "command": 'notepad.exe "%1"'},
        {"id": "relative", "exists": True, "owner": r"scripts\toast-action.ps1", "command": "{EXPECTED}"},
        {"id": "unc", "exists": True, "owner": r"\\server\share\MMU\scripts\toast-action.ps1", "command": "{EXPECTED}"},
        {"id": "dotdot", "exists": True, "owner": r"C:\MMU\..\gone\scripts\toast-action.ps1", "command": "{EXPECTED}"},
        {"id": "wrong_name", "exists": True, "owner": str(tmp_path / "gone" / "scripts" / "evil.ps1"), "command": "{EXPECTED}"},
        {"id": "remove_orphan", "exists": True, "owner": gone, "command": "{EXPECTED}", "remove": True},
        {"id": "remove_other", "exists": True, "owner": str(live), "command": "{EXPECTED}", "remove": True},
        {"id": "remove_current", "exists": True, "owner": "{CURRENT}", "command": "{EXPECTED}", "remove": True},
        {"id": "remove_absent", "exists": False, "remove": True},
    ]
    env = {"MMU_TEST_PROTOCOL": str(ROOT / "scripts" / "toast-protocol.ps1"), "MMU_TEST_CASES": json.dumps(cases)}
    rows = _run_ps(exe, _PS_INSTALL_CASES, env)
    rows = {r["id"]: r for r in (rows if isinstance(rows, list) else [rows])}
    assert set(rows) == {c["id"] for c in cases}

    def calls(r):
        return r["calls"] or []

    def installed(r):
        assert r["owner"].casefold() == r["handler"].casefold() and r["command"] == r["expected"] and r["current_after"], r
        assert "remove" not in calls(r) and "warning" not in calls(r), r

    def untouched(r):
        assert r["base_exists"] and r["owner"] == r["owner_before"] and r["command"] == r["command_before"], r
        assert not {"prop:MMUHandler", "set", "remove", "new-item"} & set(calls(r)), r
        assert "warning" in calls(r) and not r["current_after"], r

    installed(rows["absent"])
    assert rows["current_ok"]["current_before"] and rows["current_ok"]["current_after"]
    installed(rows["current_ok"])
    installed(rows["current_case"])
    assert rows["current_case"]["current_before"]
    # The marker alone no longer counts: the old command must be rewritten to run this checkout.
    assert not rows["current_bad_command"]["current_before"]
    installed(rows["current_bad_command"])
    assert not rows["orphan"]["current_before"]
    installed(rows["orphan"])
    assert "prop:MMUHandler" in calls(rows["orphan"])
    for name in ("orphan_command_mismatch", "orphan_no_command", "live_other", "no_marker", "relative", "unc",
                 "dotdot", "wrong_name", "remove_orphan", "remove_other"):
        untouched(rows[name])
    assert not rows["remove_current"]["base_exists"] and "remove" in calls(rows["remove_current"])
    assert not rows["remove_absent"]["base_exists"] and calls(rows["remove_absent"]) == []


_PS_SYNC_CHECK = _PS_FAKE_REGISTRY + r"""
$tokens = $null; $errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($env:MMU_TEST_SYNC, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw 'parse error' }
$fn = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq 'Test-ToastProtocolRegistered' }, $true) | Select-Object -First 1
Invoke-Expression $fn.Extent.Text
$toastHandlerPath = Join-Path (Split-Path -Parent $env:MMU_TEST_PROTOCOL) 'toast-action.ps1'
$out = [ordered]@{}
$out['no_helper'] = [bool](Test-ToastProtocolRegistered)
. $env:MMU_TEST_PROTOCOL
$base = 'HKCU:\Software\Classes\mmu-agent'
$key = "$base\shell\open\command"
$old = 'C:\Old MMU\scripts\toast-action.ps1'
$global:Reg = @{}
$out['absent'] = [bool](Test-ToastProtocolRegistered)
$global:Reg[$base] = @{ props = @{ MMUHandler = $toastHandlerPath }; default = 'URL:MMU Academic Agent' }
$out['marker_only'] = [bool](Test-ToastProtocolRegistered)
$global:Reg[$key] = @{ props = @{}; default = 'notepad.exe "%1"' }
$out['wrong_command'] = [bool](Test-ToastProtocolRegistered)
$global:Reg[$key].default = Get-MmuToastProtocolCommand -Handler $old
$out['old_handler_command'] = [bool](Test-ToastProtocolRegistered)
$global:Reg[$key].default = Get-MmuToastProtocolCommand -Handler $toastHandlerPath
$out['matching'] = [bool](Test-ToastProtocolRegistered)
$global:Reg[$base].props['MMUHandler'] = $old
$out['other_marker'] = [bool](Test-ToastProtocolRegistered)
$out['writes'] = $global:Calls.Count
[Console]::Out.Write((ConvertTo-Json -InputObject ([pscustomobject]$out) -Compress))
"""


@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh"])
def test_scheduled_sync_protocol_check_verifies_the_real_command(shell):
    exe = _shell(shell)
    env = {"MMU_TEST_PROTOCOL": str(ROOT / "scripts" / "toast-protocol.ps1"), "MMU_TEST_SYNC": str(ROOT / "scripts" / "scheduled-sync.ps1")}
    out = _run_ps(exe, _PS_SYNC_CHECK, env)
    assert out == {"no_helper": False, "absent": False, "marker_only": False, "wrong_command": False,
                   "old_handler_command": False, "matching": True, "other_marker": False, "writes": 0}


def test_scheduled_sync_reuses_the_protocol_helper():
    text = (ROOT / "scripts/scheduled-sync.ps1").read_text(encoding="utf-8-sig")
    assert "Test-MmuToastProtocolCurrent -Handler $toastHandlerPath" in text
    assert "Join-Path $PSScriptRoot 'toast-protocol.ps1'" in text
    protocol = (ROOT / "scripts/toast-protocol.ps1").read_text()
    # Repair never deletes keys: Remove-Item stays inside the owned uninstall branch only.
    assert protocol.count("Remove-Item") == 1
    assert "if ($Remove) { throw 'Protocol belongs to another installation.' }" in protocol
