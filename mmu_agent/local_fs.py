"""Local file and CLI helpers shared by every sync command.

- ``atomic_replace`` turns the Windows "cannot move the file to a different disk drive" error
  (WinError 17) into an actionable ``AppDataRedirectedError``. It happens when the command runs
  inside a packaged desktop app (for example the Claude or Codex desktop app terminal): Windows
  redirects writes under ``%LOCALAPPDATA%`` into the app's private package cache, sometimes on
  another drive, so an atomic rename between the two views fails.
- ``error_code`` maps any failure to a stable, non-sensitive snake_case code for JSON output.
- ``emit`` prints ASCII-only JSON so the output parses the same in PowerShell 5.1, PowerShell 7,
  redirected output and Task Scheduler, whatever the console code page is.
"""
import ctypes
import json
import os
import re
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

ERROR_NOT_SAME_DEVICE = 17
REDIRECT_HINT = (
    "Windows redirected this write into a packaged app's private storage (WinError 17). "
    "Run sync commands from a normal PowerShell window or the scheduled task, not from a "
    "desktop app's built-in terminal. Your existing snapshot was not modified."
)
_CODE = re.compile(r"[a-z][a-z0-9_]{2,63}")


class AppDataRedirectedError(OSError):
    """Atomic replace failed because the app data folder is redirected (WinError 17)."""
    code = "app_data_redirected"

    def __init__(self):
        super().__init__(ERROR_NOT_SAME_DEVICE, REDIRECT_HINT)


def atomic_replace(source, target):
    """``os.replace`` with a clear error for redirected app data; the target is left untouched on failure."""
    try:
        os.replace(source, target)
    except OSError as error:
        if getattr(error, "winerror", None) == ERROR_NOT_SAME_DEVICE:
            raise AppDataRedirectedError() from None
        raise


def atomic_write_json(path, data, *, indent=None):
    """Write JSON next to ``path`` and swap it in, so readers never see a half-written file."""
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=Path(path).parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(data, stream, indent=indent)
            if indent is not None:
                stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            atomic_replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def final_path(path):
    """Return the path Windows actually resolves ``path`` to, or ``None`` when it cannot be opened."""
    if os.name != "nt":
        return None
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                     wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel32.GetFinalPathNameByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    file_read_attributes, share_all, open_existing, backup_semantics = 0x80, 0x7, 3, 0x02000000
    handle = kernel32.CreateFileW(str(path), file_read_attributes, share_all, None, open_existing, backup_semantics, None)
    if handle in (None, wintypes.HANDLE(-1).value):
        return None
    try:
        buffer = ctypes.create_unicode_buffer(1024)
        length = kernel32.GetFinalPathNameByHandleW(handle, buffer, 1024, 0)
        return buffer.value.removeprefix("\\\\?\\") if 0 < length < 1024 else None
    finally:
        kernel32.CloseHandle(handle)


def is_package_redirect(resolved):
    """True when a resolved path points into a packaged app's private LocalCache."""
    if not resolved:
        return False
    lowered = resolved.replace("/", "\\").lower()
    return "\\packages\\" in lowered and "\\localcache\\" in lowered


def error_code(error):
    """Stable snake_case code for an exception; never includes paths, IDs or message text."""
    code = getattr(error, "code", None)
    if isinstance(code, str) and _CODE.fullmatch(code):
        return code
    if isinstance(error, ValueError) and _CODE.fullmatch(str(error)):
        return str(error)
    if isinstance(error, OSError):
        number = getattr(error, "winerror", None) or error.errno
        return f"os_error_{number}" if isinstance(number, int) else "local_storage_unavailable"
    return "unexpected_error"


def failure(error, **extra):
    payload = {"status": "unavailable", "error": error_code(error)}
    if isinstance(error, AppDataRedirectedError):
        payload["hint"] = REDIRECT_HINT
    message = getattr(error, "message", None)
    if isinstance(message, str) and message:
        payload["message"] = message
    payload.update(extra)
    return payload


def emit(payload, *, stream=None):
    """Print one line of ASCII-only JSON (non-ASCII text is \\u-escaped, so it survives any code page)."""
    print(json.dumps(payload, ensure_ascii=True), file=stream or sys.stdout, flush=True)
