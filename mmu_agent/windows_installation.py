"""Read-only checks of which MMU checkout the Windows scheduled tasks and mmu-agent:// protocol point at.

Nothing here writes to the registry or Task Scheduler, runs a task, or executes a wrapper. The only file
this module reads is a scheduled-task VBS wrapper, and only when it sits in the MMU runtime folder under
the exact name install-schedule.ps1 gives it. Task arguments and paths stay in memory; callers report
state words only.
"""
import base64
import json
import ntpath
import os
import re
import subprocess

TASK_NAMES = ("MMU-eBwise-Academic-Sync", "MMU-eBwise-Academic-Sync-FastCheck")
PROTOCOL_KEY = r"Software\Classes\mmu-agent"
MAX_WRAPPER_BYTES = 16 * 1024

_INVALID_PATH_CHARS = set('"<>|?*\x00\r\n')
_LOCAL_DRIVE_ROOT = re.compile(r"\A[A-Za-z]:\\")
_SHELL_NAMES = {"powershell.exe", "pwsh.exe"}
_WSCRIPT_NAMES = {"wscript.exe", "cscript.exe"}
# Same rule as Test-MmuToastHandlerShape in scripts/toast-protocol.ps1.
_HANDLER_SHAPE = re.compile(r'\A[A-Za-z]:\\(?:[^\\/:*?"<>|\r\n]+\\)*scripts\\toast-action\.ps1\Z', re.IGNORECASE)
_DOT_SEGMENT = re.compile(r"\\\.{1,2}\\")
_VBS_RUN_LINE = re.compile(r'exitCode = shell\.Run\("((?:[^"]|"")*)", 0, True\)\Z')
_WSCRIPT_ARGS = re.compile(r'(?i)\A\s*(?://(?:B|Nologo)\s+)*"([^"]+)"\s*\Z')
_VBS_PREFIX = ("Option Explicit", "Dim shell, exitCode", 'Set shell = CreateObject("Wscript.Shell")')
_VBS_SUFFIX = "WScript.Quit exitCode"


# ---- Windows paths ---------------------------------------------------------------------------------

def normalize_windows_path(value):
    """Case-folded, normalized absolute Windows path, or None when it is not a usable absolute path."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if len(text) >= 2 and text[0] == text[-1] == '"':
        text = text[1:-1].strip()
    text = text.replace("/", "\\")
    # Win32 file namespace prefix on a local drive path (\\?\C:\...) is the same file; every other
    # \\?\ or \\.\ form (UNC, devices, volume GUIDs) and every UNC share is rejected below.
    if text.startswith("\\\\?\\") and _LOCAL_DRIVE_ROOT.match(text[4:]):
        text = text[4:]
    if not text or any(ch in _INVALID_PATH_CHARS for ch in text):
        return None
    if not _LOCAL_DRIVE_ROOT.match(text):
        return None  # relative, drive-relative (C:foo), UNC (\\server\share), device (\\.\, \\?\) paths
    drive, rest = ntpath.splitdrive(text)
    if len(drive) != 2 or ":" in rest:
        return None  # stream syntax (file.txt:stream)
    normalized = ntpath.normpath(text)
    if len(normalized) > 3:
        normalized = normalized.rstrip("\\")
    return normalized.casefold()


_LOCAL_DRIVE_TYPES = {2, 3, 6}  # DRIVE_REMOVABLE, DRIVE_FIXED, DRIVE_RAMDISK (not DRIVE_REMOTE=4 or unknown)


def _drive_type(root):
    """GetDriveTypeW for 'C:\\'; 0 (unknown) off Windows or on error. Does not touch the drive's files."""
    try:
        import ctypes
        return int(ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(root)))
    except Exception:
        return 0


def _local_stat_path(value):
    """The path to stat for the samefile fallback, only when it is on a local (non-network) drive letter."""
    if normalize_windows_path(value) is None:
        return None
    text = value.strip().strip('"').replace("/", "\\")
    if text.startswith("\\\\?\\"):
        text = text[4:]
    return text if _drive_type(text[:3].upper()) in _LOCAL_DRIVE_TYPES else None


def _same_file(a, b):
    # Fallback for 8.3 short names and similar aliases. Never stats UNC, device or mapped network paths.
    local_a, local_b = _local_stat_path(a), _local_stat_path(b)
    if local_a is None or local_b is None:
        return False
    try:
        return os.path.samefile(local_a, local_b)
    except (OSError, ValueError):
        return False


def same_windows_path(a, b, same_file=_same_file):
    """True when two Windows paths name the same file (case-insensitive, slash/space/quote tolerant)."""
    na, nb = normalize_windows_path(a), normalize_windows_path(b)
    if na is None or nb is None:
        return False
    if na == nb:
        return True
    return bool(same_file and same_file(a.strip().strip('"'), b.strip().strip('"')))


def _basename(value):
    return ntpath.basename(value.strip().strip('"').replace("/", "\\")).casefold()


# ---- Scheduled tasks ---------------------------------------------------------------------------------

def wrapper_stem(task_name):
    """Wrapper file stem used by install-schedule.ps1 (Get-SafeWrapperStem)."""
    return re.sub(r"[^A-Za-z0-9_.-]", "_", task_name)


def default_runtime_dir():
    base = os.environ.get("LOCALAPPDATA")
    return ntpath.join(base, "MMU-Academic-Agent", "runtime") if base else None


def is_known_wrapper_path(path, task_name, runtime_dir):
    """Only the wrapper install-schedule.ps1 writes for this task, in the MMU runtime folder."""
    normalized = normalize_windows_path(path)
    runtime = normalize_windows_path(runtime_dir)
    if normalized is None or runtime is None:
        return False
    return (ntpath.dirname(normalized) == runtime
            and ntpath.basename(normalized) == (wrapper_stem(task_name) + ".vbs").casefold())


def read_wrapper_file(path):
    """Read a small ASCII wrapper. Callers must check is_known_wrapper_path first.

    Only files on a local drive letter are opened; a mapped or unknown drive returns None without any IO.
    """
    local = _local_stat_path(path)
    if local is None:
        return None
    try:
        if not os.path.isfile(local):
            return None
        with open(local, "rb") as stream:
            data = stream.read(MAX_WRAPPER_BYTES + 1)
    except OSError:
        return None
    if len(data) > MAX_WRAPPER_BYTES:
        return None
    try:
        return data.decode("ascii")
    except UnicodeDecodeError:
        return None


def unwrap_vbs_wrapper(text):
    """Command line inside the exact wrapper Write-WindowlessWrapper produces, else None. Never executed."""
    if not isinstance(text, str):
        return None
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    if len(lines) != 5 or tuple(lines[:3]) != _VBS_PREFIX or lines[4] != _VBS_SUFFIX:
        return None
    match = _VBS_RUN_LINE.match(lines[3])
    return match.group(1).replace('""', '"') if match else None


def split_shell_command(command_line):
    """(executable, remaining arguments) for a command line that starts with a quoted or bare executable."""
    text = command_line.strip() if isinstance(command_line, str) else ""
    if text.startswith('"'):
        end = text.find('"', 1)
        if end < 0:
            return None, ""
        return text[1:end], text[end + 1:]
    exe, _, rest = text.partition(" ")
    return (exe or None), rest


_INVOCATION_MODES = ("command", "encodedcommand", "commandwithargs")
_INVOCATION_ALIASES = {"ec", "cwa"}
_ARG_TOKEN = re.compile(r'"[^"]*"|[^\s"]+')


def _tokenize_arguments(arguments):
    """Whitespace-separated tokens with "quoted" spans kept whole; None for unbalanced or glued quotes."""
    if arguments.count('"') % 2:
        return None
    tokens = []
    pos = 0
    for match in _ARG_TOKEN.finditer(arguments):
        gap = arguments[pos:match.start()]
        if gap.strip() or (tokens and not gap):
            return None  # e.g. -File"x" or "a""b": too unusual to interpret
        tokens.append(match.group(0))
        pos = match.end()
    if arguments[pos:].strip():
        return None
    return tokens


def _switch_name(token):
    if token.startswith('"') or not token.startswith(("-", "/")):
        return None
    return token.lstrip("-/").casefold()


def script_from_arguments(arguments):
    """The single -File script path in PowerShell arguments, else None.

    Returns None whenever another invocation mode (-Command, -EncodedCommand, -CommandWithArgs or any
    abbreviation) appears, when -File is abbreviated or repeated, or when the quoting is unusual: in each of
    those cases PowerShell may not run the named file, so the task cannot be verified from the text.
    """
    if not isinstance(arguments, str):
        return None
    tokens = _tokenize_arguments(arguments)
    if not tokens:
        return None
    file_at = []
    for index, token in enumerate(tokens):
        name = _switch_name(token)
        if not name:
            continue
        if name in _INVOCATION_ALIASES or any(mode.startswith(name) for mode in _INVOCATION_MODES):
            return None
        if name == "file":
            file_at.append(index)
        elif "file".startswith(name):
            return None  # -f / -fi / -fil
    if len(file_at) != 1 or file_at[0] + 1 >= len(tokens):
        return None
    value = tokens[file_at[0] + 1]
    if value.startswith('"'):
        value = value[1:-1]
    elif _switch_name(value):
        return None
    return value or None


def is_sync_script(path):
    normalized = normalize_windows_path(path)
    return bool(normalized and ntpath.basename(normalized) == "scheduled-sync.ps1"
                and ntpath.basename(ntpath.dirname(normalized)) == "scripts")


def resolve_action_script(action, task_name, runtime_dir, read_wrapper=read_wrapper_file):
    """scheduled-sync.ps1 path a task action runs, or None when it cannot be verified safely."""
    if not isinstance(action, dict):
        return None
    execute, arguments = action.get("execute"), action.get("arguments") or ""
    if not isinstance(execute, str) or not execute.strip() or not isinstance(arguments, str):
        return None
    exe = _basename(execute)
    if exe in _SHELL_NAMES:
        script = script_from_arguments(arguments)
    elif exe in _WSCRIPT_NAMES:
        match = _WSCRIPT_ARGS.match(arguments)
        wrapper = match.group(1) if match else None
        if not wrapper or not is_known_wrapper_path(wrapper, task_name, runtime_dir):
            return None
        command_line = unwrap_vbs_wrapper(read_wrapper(wrapper))
        shell, rest = split_shell_command(command_line)
        if not shell or _basename(shell) not in _SHELL_NAMES:
            return None
        script = script_from_arguments(rest)
    else:
        return None
    return script if is_sync_script(script) else None


def classify_task(entry, task_name, checkout_root, runtime_dir, read_wrapper=read_wrapper_file, same_file=_same_file):
    """'absent', 'current' (runs this checkout), 'other' (another checkout) or 'unverifiable'."""
    if not isinstance(entry, dict):
        return "unverifiable"
    state = entry.get("state")
    if state == "absent":
        return "absent"
    if state != "found":
        return "unverifiable"
    actions = entry.get("actions")
    if isinstance(actions, dict):
        actions = [actions]
    if not isinstance(actions, list) or not actions:
        return "unverifiable"
    expected = ntpath.join(str(checkout_root), "scripts", "scheduled-sync.ps1")
    results = set()
    for action in actions:
        script = resolve_action_script(action, task_name, runtime_dir, read_wrapper)
        if script is None:
            results.add("unverifiable")
        else:
            results.add("current" if same_windows_path(script, expected, same_file) else "other")
    for verdict in ("other", "unverifiable"):
        if verdict in results:
            return verdict
    return "current"


_TASK_QUERY_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
if (-not (Get-Command Get-ScheduledTask -ErrorAction SilentlyContinue)) { exit 3 }
$result = @()
foreach ($name in @('MMU-eBwise-Academic-Sync', 'MMU-eBwise-Academic-Sync-FastCheck')) {
  try {
    $actions = @()
    foreach ($task in @(Get-ScheduledTask -TaskPath '\' -TaskName $name -ErrorAction Stop)) {
      foreach ($action in @($task.Actions)) {
        $actions += [pscustomobject]@{ execute = [string]$action.Execute; arguments = [string]$action.Arguments }
      }
    }
    $result += [pscustomobject]@{ name = $name; state = 'found'; actions = $actions }
  } catch {
    $notFound = $_.Exception.GetType().Name -eq 'CimException' -and [string]$_.CategoryInfo.Category -eq 'ObjectNotFound'
    $result += [pscustomobject]@{ name = $name; state = $(if ($notFound) { 'absent' } else { 'error' }); actions = @() }
  }
}
[Console]::Out.Write((ConvertTo-Json -InputObject $result -Compress -Depth 4))
"""


def _windows_powershell():
    root = os.environ.get("SystemRoot") or r"C:\Windows"
    return ntpath.join(root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")


def parse_task_query_output(stdout):
    """{task name: entry} from the query's UTF-8 JSON, or None when it is not the expected shape."""
    if isinstance(stdout, bytes):
        try:
            stdout = stdout.decode("utf-8-sig")
        except UnicodeDecodeError:
            return None
    if not isinstance(stdout, str):
        return None
    try:
        data = json.loads(stdout.strip())
    except ValueError:
        return None
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        return None
    entries = {}
    for item in data:
        if isinstance(item, dict) and item.get("name") in TASK_NAMES and item.get("state") in {"found", "absent", "error"}:
            entries[item["name"]] = item
    return entries


def query_scheduled_tasks(run=subprocess.run, timeout=30):
    """Read-only Get-ScheduledTask for the two MMU task names. None when Task Scheduler could not be read."""
    encoded = base64.b64encode(_TASK_QUERY_SCRIPT.encode("utf-16-le")).decode("ascii")
    try:
        proc = run([_windows_powershell(), "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                   capture_output=True, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    if proc.returncode != 0:
        return None
    return parse_task_query_output(proc.stdout)


def inspect_schedule(checkout_root, *, runtime_dir=None, query=query_scheduled_tasks,
                     read_wrapper=read_wrapper_file, same_file=_same_file):
    """{'state': 'absent'|'current'|'partial'|'other'|'unverifiable'|'query_failed', 'tasks': {name: state}}."""
    entries = query()
    if entries is None:
        return {"state": "query_failed", "tasks": {}}
    runtime_dir = runtime_dir if runtime_dir is not None else default_runtime_dir()
    tasks = {name: classify_task(entries.get(name, {"state": "error"}), name, checkout_root, runtime_dir, read_wrapper, same_file)
             for name in TASK_NAMES}
    present = {state for state in tasks.values() if state != "absent"}
    if not present:
        overall = "absent"
    elif tasks[TASK_NAMES[0]] == "absent":
        overall = "partial"  # the main task is required; a FastCheck task on its own is an incomplete install
    elif "other" in present:
        overall = "other"
    elif "unverifiable" in present:
        overall = "unverifiable"
    else:
        overall = "current"
    return {"state": overall, "tasks": tasks}


# ---- mmu-agent:// toast protocol ---------------------------------------------------------------------

def expected_protocol_command(handler, shell=None):
    """Exact command the installer in scripts/toast-protocol.ps1 registers for a handler path."""
    shell = shell or _windows_powershell()
    return f'"{shell}" -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{handler}" -Uri "%1"'


def is_mmu_handler_shape(handler):
    """Absolute local path ending in \\scripts\\toast-action.ps1 with no . or .. segments."""
    return isinstance(handler, str) and bool(_HANDLER_SHAPE.match(handler)) and not _DOT_SEGMENT.search(handler)


def _same_text(a, b):
    return isinstance(a, str) and isinstance(b, str) and a.casefold() == b.casefold()


def local_path_exists(path):
    """os.path.exists for paths on a local drive letter; None (unknown) for anything that would touch the network."""
    local = _local_stat_path(path)
    return None if local is None else os.path.exists(local)


def classify_toast_protocol(registration, current_handler, *, shell=None, path_exists=local_path_exists, same_file=_same_file):
    """(state, reason): state is 'absent', 'current', 'stale', 'other' or 'unverified'."""
    if registration is None:
        return "unverified", "read_error"
    if not registration.get("present"):
        return "absent", None
    handler, command = registration.get("handler"), registration.get("command")
    if not isinstance(handler, str) or not handler.strip():
        return "unverified", "no_marker"
    if same_windows_path(handler, str(current_handler), same_file):
        if _same_text(command, expected_protocol_command(handler, shell)):
            return "current", None
        return "unverified", "command_mismatch"
    if not is_mmu_handler_shape(handler):
        return "unverified", "foreign"
    try:
        exists = path_exists(handler)
    except (OSError, ValueError):
        return "unverified", "read_error"
    if exists is None:
        return "unverified", "not_local"
    if exists:
        return "other", None
    if _same_text(command, expected_protocol_command(handler, shell)):
        return "stale", None
    return "unverified", "stale_command_mismatch"


def read_toast_protocol(winreg_module=None):
    """Read-only HKCU lookup: {'present', 'handler', 'command'}; None when the key exists but cannot be read."""
    if winreg_module is None:
        import winreg as winreg_module
    reg = winreg_module

    def string_value(key, name):
        try:
            value, kind = reg.QueryValueEx(key, name)
        except FileNotFoundError:
            return None
        return value if kind == reg.REG_SZ and isinstance(value, str) else None

    try:
        base = reg.OpenKey(reg.HKEY_CURRENT_USER, PROTOCOL_KEY, 0, reg.KEY_READ)
    except FileNotFoundError:
        return {"present": False, "handler": None, "command": None}
    except OSError:
        return None
    try:
        with base:
            handler = string_value(base, "MMUHandler")
            try:
                command_key = reg.OpenKey(base, r"shell\open\command", 0, reg.KEY_READ)
            except FileNotFoundError:
                command = None
            else:
                with command_key:
                    command = string_value(command_key, "")
    except OSError:
        return None
    return {"present": True, "handler": handler, "command": command}


def inspect_toast_protocol(current_handler, *, read=read_toast_protocol, shell=None, path_exists=local_path_exists):
    try:
        registration = read()
    except Exception:  # winreg unavailable or unexpected error: never guess
        registration = None
    return classify_toast_protocol(registration, current_handler, shell=shell, path_exists=path_exists)
