"""Read-only setup diagnostics: `mmu.cmd doctor`.

Answers "what is set up, what is not, and what to do next" without reading or printing any
course data, URLs, page titles, cookies or the Moodle user ID. It never opens eBwise or CLIC;
it only asks the local Chrome/Edge debugging endpoint which sites are open (counted per site).
"""
import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from .local_fs import AppDataRedirectedError, REDIRECT_HINT, atomic_replace, emit, final_path, is_package_redirect

ROOT = Path(__file__).resolve().parents[1]
SITES = {
    "ebwise": "https://ebwise.mmu.edu.my",
    "clic": "https://clic.mmu.edu.my",
    "outlook": "https://outlook.office.com",
    "teams": "https://teams.cloud.microsoft",
}
SITE_ORIGINS = {
    "ebwise": ("https://ebwise.mmu.edu.my",),
    "clic": ("https://clic.mmu.edu.my",),
    "outlook": ("https://outlook.office.com", "https://outlook.cloud.microsoft"),
    "teams": ("https://teams.cloud.microsoft", "https://teams.microsoft.com"),
}
OK, WARN, FAIL, INFO = "ok", "warn", "fail", "info"


def _check(name, status, detail, hint=None):
    item = {"name": name, "status": status, "detail": detail}
    if hint:
        item["hint"] = hint
    return item


def check_python():
    ok = sys.version_info >= (3, 11)
    if ok and Path(sys.executable).resolve().parent == ROOT / "portable":
        return _check("python", OK, f"Bundled Python {sys.version_info.major}.{sys.version_info.minor}")
    in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
    detail = f"Python {sys.version_info.major}.{sys.version_info.minor}" + (" in a virtual environment" if in_venv else "")
    if not ok:
        return _check("python", FAIL, detail, "Install Python 3.11 or newer and recreate .venv.")
    return _check("python", OK if in_venv else WARN, detail,
                  None if in_venv else "Run commands through mmu.cmd so the project .venv is used.")


def check_node():
    node = shutil.which("node")
    if not node:
        return _check("node", FAIL, "Node.js not found on PATH", "Install Node.js 18+ (needed for the Chrome/Edge driver).")
    try:
        version = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        version = "unknown version"
    driver = ROOT / "node_modules" / "playwright-core" / "package.json"
    if not driver.is_file():
        return _check("node", FAIL, f"Node.js {version}; playwright-core missing",
                      "In the repo folder run: npm.cmd install --omit=dev")
    return _check("node", OK, f"Node.js {version}; playwright-core installed")


def _browser_binary():
    candidates = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft/Edge/Application/msedge.exe",
    ]
    return next((p for p in candidates if p.is_file()), None)


def _get_json(url, timeout=2):
    with urllib.request.urlopen(url, timeout=timeout) as response:  # loopback only, validated by caller
        return json.loads(response.read(2_000_000).decode("utf-8"))


def count_site_tabs(targets):
    """Count open page tabs per MMU site; returns only numbers, never URLs or titles."""
    counts = dict.fromkeys(SITES, 0)
    for target in targets if isinstance(targets, list) else []:
        if not isinstance(target, dict) or target.get("type") != "page":
            continue
        try:
            parts = urlsplit(str(target.get("url", "")))
            origin = f"{parts.scheme}://{parts.hostname}" if parts.hostname else ""
        except ValueError:
            continue
        for name, origins in SITE_ORIGINS.items():
            if origin in origins:
                counts[name] += 1
    return counts


def check_browser(cdp_url):
    binary = _browser_binary()
    if binary is None:
        return [_check("browser", FAIL, "Neither Google Chrome nor Microsoft Edge was found",
                       "Install Chrome or Edge, or use the optional Ego Browser backend.")]
    checks = [_check("browser", OK, f"{'Chrome' if 'chrome' in binary.name.lower() else 'Edge'} found")]
    host = urlsplit(cdp_url).hostname
    if host not in {"127.0.0.1", "localhost"}:
        return checks + [_check("dedicated_window", FAIL, "CDP URL is not loopback", "Use http://127.0.0.1:9224.")]
    try:
        _get_json(cdp_url + "/json/version")
        targets = _get_json(cdp_url + "/json/list")
    except (OSError, ValueError):
        return checks + [_check("dedicated_window", WARN, "Dedicated Chrome/Edge window is not running",
                                "Run: mmu.cmd start-browser   (then sign in to eBwise and CLIC in that window)")]
    checks.append(_check("dedicated_window", OK, f"Dedicated window is running at {cdp_url}"))
    counts = count_site_tabs(targets)
    try:
        from .ego_runtime import load_user_preferences
        prefs = load_user_preferences()
    except Exception:
        prefs = {"clic": {"attendance": True, "class_schedule": True, "examinations": True}, "outlook": True, "teams": True}
    clic_enabled = any(bool(v) for v in (prefs.get("clic") or {}).values())
    outlook_enabled = bool(prefs.get("outlook", True))
    teams_enabled = bool(prefs.get("teams", True))

    n_ebwise = counts["ebwise"]
    if n_ebwise == 1:
        checks.append(_check("ebwise_tab", OK, "1 ebwise tab open"))
    elif n_ebwise == 0:
        checks.append(_check("ebwise_tab", WARN, "No ebwise tab open",
                             f"Open {SITES['ebwise']} in the dedicated window and sign in."))
    else:
        checks.append(_check("ebwise_tab", WARN, f"{n_ebwise} ebwise tabs open",
                             "Close extra ebwise tabs so exactly one is open (otherwise: ambiguous_page)."))

    n_clic = counts["clic"]
    if not clic_enabled:
        checks.append(_check("clic_tab", INFO, "CLiC is disabled in preferences (tab not required)"))
    elif n_clic == 1:
        checks.append(_check("clic_tab", OK, "1 clic tab open"))
    elif n_clic == 0:
        checks.append(_check("clic_tab", WARN, "No clic tab open",
                             f"Open {SITES['clic']} in the dedicated window and sign in."))
    else:
        checks.append(_check("clic_tab", WARN, f"{n_clic} clic tabs open",
                             "Close extra clic tabs so exactly one is open (otherwise: ambiguous_page)."))

    checks.append(_check("outlook_tab", INFO,
                         f"{counts['outlook']} Outlook tab(s) open ({'enabled' if outlook_enabled else 'disabled in preferences'})"))
    checks.append(_check("teams_tab", INFO,
                         f"{counts['teams']} Teams tab(s) open ({'enabled' if teams_enabled else 'disabled in preferences'})"))
    return checks


def check_app_data():
    """Can this Windows session create and atomically replace a file in the app data folder?"""
    base = Path(os.environ.get("LOCALAPPDATA", ""))
    if not base.is_dir():
        return _check("app_data", FAIL, "LOCALAPPDATA is not available")
    probe_dir = base / "MMU-Academic-Agent" / "runtime" / f"doctor-probe-{secrets.token_hex(4)}"
    try:
        probe_dir.mkdir(parents=True)
    except OSError as error:
        return _check("app_data", FAIL, f"Cannot create the app folder (os error {getattr(error, 'winerror', None) or error.errno})",
                      "Check that your Windows account can write to %LOCALAPPDATA%.")
    redirected = is_package_redirect(final_path(probe_dir))
    try:
        target = probe_dir / "probe.bin"
        with tempfile.NamedTemporaryFile(dir=probe_dir, delete=False) as stream:
            stream.write(b"probe")
        atomic_replace(stream.name, target)
        if target.read_bytes() != b"probe":
            raise OSError(0, "probe mismatch")
    except AppDataRedirectedError:
        return _check("app_data", FAIL, "Atomic file replace fails here (WinError 17): this terminal runs inside a "
                      "packaged desktop app whose app data is redirected", REDIRECT_HINT)
    except OSError as error:
        return _check("app_data", FAIL, f"Atomic file replace failed (os error {getattr(error, 'winerror', None) or error.errno})",
                      "Run from a normal PowerShell window; keep DPAPI and folder permissions as they are.")
    finally:
        shutil.rmtree(probe_dir, ignore_errors=True)
    if redirected:
        return _check("app_data", WARN, "Writes work, but this terminal's app data is redirected into a packaged app's "
                      "private storage, so the scheduled task and other terminals will not see what it writes",
                      "Run sync commands from a normal PowerShell window or the scheduled task.")
    return _check("app_data", OK, "App data folder is writable and supports atomic replace")


def check_dpapi():
    try:
        import win32crypt
        secret = secrets.token_bytes(32)
        blob = win32crypt.CryptProtectData(secret, "MMU doctor probe", b"mmu-doctor", None, None, 1)
        _, plain = win32crypt.CryptUnprotectData(blob, b"mmu-doctor", None, None, 1)
    except Exception:  # pywin32 raises its own error types
        return _check("dpapi", FAIL, "Windows DPAPI encrypt/decrypt round trip failed",
                      "Run as your normal Windows user (not elevated / another account).")
    return _check("dpapi", OK if plain == secret else FAIL, "Windows DPAPI round trip works" if plain == secret else "DPAPI returned different data")


def check_account():
    from .account_identity import load_pin
    from .client import MoodleError
    try:
        load_pin()
    except MoodleError as error:
        if error.code == "account_not_pinned":
            return _check("account", WARN, "No eBwise account is bound yet", "Run: mmu.cmd enroll")
        return _check("account", FAIL, f"Account binding unreadable ({error.code})", "Run: mmu.cmd enroll")
    except Exception:
        return _check("account", FAIL, "Windows Credential Manager could not be read")
    return _check("account", OK, "An eBwise account is bound (ID not shown)",
                  "Run: mmu.cmd verify-account   to confirm the browser is signed in to that same account.")


def _scoped_local_snapshot_env():
    """Temporarily enable local snapshot read-only access for doctor diagnostics only."""
    keys = ("MMU_BACKEND", "MMU_ALLOW_REAL_DATA")
    previous = {k: os.environ.get(k) for k in keys}
    os.environ["MMU_BACKEND"] = "snapshot"
    os.environ["MMU_ALLOW_REAL_DATA"] = "yes"
    try:
        yield
    finally:
        for k, val in previous.items():
            if val is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = val


def evaluate_snapshot_health(snapshot):
    """Unified snapshot health classifier shared by doctor, setup, and diagnostics."""
    if not isinstance(snapshot, dict) or not snapshot:
        return _check("snapshot", WARN, "No local snapshot yet", "Run: mmu.cmd refresh, then deep-sync and clic-sync")
    state = snapshot.get("state")
    error_code = snapshot.get("error")
    if state == "absent" or error_code == "snapshot_unavailable":
        return _check("snapshot", WARN, "No local snapshot yet", "Run: mmu.cmd refresh, then deep-sync and clic-sync")
    if error_code == "account_not_pinned":
        return _check("snapshot", WARN, "No eBwise account is bound yet (account_not_pinned)", "Run: mmu.cmd enroll, then mmu.cmd refresh")
    if error_code == "snapshot_invalid":
        return _check("snapshot", FAIL, "Local snapshot is corrupted or could not be verified (snapshot_invalid)",
                      "Run: mmu.cmd refresh to rebuild the local snapshot.")
    if error_code == "account_mismatch":
        return _check("snapshot", FAIL, "Local snapshot does not match the bound eBwise account (account_mismatch)",
                      "Run: mmu.cmd verify-account, then mmu.cmd refresh.")
    if state == "unavailable" or error_code:
        code_text = f" ({error_code})" if error_code else ""
        return _check("snapshot", FAIL, f"Local snapshot unavailable{code_text}", "Run: mmu.cmd refresh")
    if snapshot.get("paused"):
        return _check("snapshot", WARN, "Snapshot is paused", "Run: mmu.cmd resume")
    if not snapshot.get("last_successful_sync"):
        return _check("snapshot", WARN, "No successful local snapshot sync yet", "Run: mmu.cmd refresh")
    freshness = snapshot.get("freshness")
    detail = f"Snapshot {state or 'present'}" + (f", freshness {freshness}" if freshness else "")
    if snapshot.get("last_error"):
        detail += f", last error {snapshot['last_error']}"
    good = freshness == "fresh_snapshot" and not snapshot.get("last_error")
    return _check("snapshot", OK if good else WARN, detail, None if good else "Run: mmu.cmd refresh")


def check_snapshot():
    from contextlib import contextmanager
    from .sync_status import status
    scoped = contextmanager(_scoped_local_snapshot_env)
    try:
        with scoped():
            result = status()
    except Exception:
        return _check("snapshot", WARN, "No readable local snapshot yet", "Bind the account first, then run: mmu.cmd refresh")
    snapshot = result.get("snapshot", {}) if isinstance(result, dict) else {}
    return evaluate_snapshot_health(snapshot)


def check_gcalendar():
    from .gcal_auth import status
    try:
        info = status()
    except Exception:
        return _check("gcalendar", WARN, "Check Google Calendar configuration.", r".\mmu.cmd calendar-auth -Status")
    native = "connected locally" if info["valid"] or info["refreshable"] else "not connected"
    cli = "found" if info["cli_available"] else "not found"
    return _check("gcalendar", INFO,
                  f"Native OAuth: {native} ({info['credentials_source']}). Optional gcalendar CLI: {cli}.",
                  r".\mmu.cmd calendar-sync (connects first) or .\mmu.cmd export-ics")


def check_schedule():
    if os.name != "nt":
        return _check("schedule", INFO, "Scheduled task check is Windows only")
    try:
        proc = subprocess.run(["schtasks", "/Query", "/TN", "MMU-eBwise-Academic-Sync"], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return _check("schedule", INFO, "Could not query Task Scheduler")
    if proc.returncode != 0:
        return _check("schedule", INFO, "Background sync is not scheduled (optional)",
                      "Install and test it once: .\\mmu.cmd schedule -RunNow (runs daily at 09:00 and 21:00)")
    return _check("schedule", INFO, "Background sync task is installed",
                  "Verify a run any time: .\\mmu.cmd schedule -RunNow")


def check_version():
    # Offline: reads only the cache the background sync refreshes once a day.
    from .app_update import check
    try:
        res = check(offline=True)
    except Exception:
        return _check("version", INFO, "Version unknown")
    if res.get("update_available"):
        return _check("version", INFO, f"Version {res['current']} (update {res['latest']} available)", r"Run: .\mmu.cmd update")
    return _check("version", INFO, f"Version {res['current']}")


def run(cdp_url="http://127.0.0.1:9224"):
    from concurrent.futures import ThreadPoolExecutor

    # Run independent diagnostic probes concurrently to cut wall-clock latency while preserving order.
    tasks = [
        check_python,
        check_node,
        lambda: check_browser(cdp_url),
        check_app_data,
        check_dpapi,
        check_account,
        check_snapshot,
        check_gcalendar,
        check_schedule,
        check_version,
    ]
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(fn) for fn in tasks]
        results = [f.result() for f in futures]
    checks = []
    for item in results:
        if isinstance(item, list):
            checks.extend(item)
        else:
            checks.append(item)

    sched = next((c for c in checks if c["name"] == "schedule"), None)
    win = next((c for c in checks if c["name"] == "dedicated_window"), None)
    if sched and "installed" in sched.get("detail", "") and win and win["status"] == WARN:
        win["detail"] = "Dedicated Chrome/Edge window is not running (needed for scheduled 09:00/21:00 sync)"
        win["hint"] = "Run: mmu.cmd start-browser   (keep it open/minimized for background sync, and sign in to eBwise)"
    blocking = [c for c in checks if c["status"] == FAIL]
    pending = [c for c in checks if c["status"] == WARN]
    first = (blocking or pending or [None])[0]
    return {
        "status": "blocked" if blocking else "action_needed" if pending else "ready",
        "checks": checks,
        "next_step": first.get("hint") if first else "All set. Ask your AI assistant: What is due this week?",
    }


_CHECK_LABELS = {
    "python": "Python",
    "node": "Node.js",
    "browser": "Browser",
    "dedicated_window": "Dedicated window",
    "ebwise_tab": "eBwise tab",
    "clic_tab": "CLiC tab",
    "outlook_tab": "Outlook tab",
    "teams_tab": "Teams tab",
    "app_data": "Local storage",
    "dpapi": "Windows encryption",
    "account": "eBwise account",
    "snapshot": "Cached snapshot",
    "gcalendar": "Google Calendar",
    "schedule": "Background sync",
    "version": "Version",
}

_STATUS_LABELS = {
    "ready": "Ready",
    "action_needed": "Action needed",
    "blocked": "Blocked",
}


def _enable_windows_vt():
    if os.name != "nt":
        return True
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        if handle in (0, -1):
            return False
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        if mode.value & 0x0004:
            return True
        return bool(kernel32.SetConsoleMode(handle, mode.value | 0x0004))
    except Exception:
        return False


def render_text(report, *, color=None):
    if color is None:
        use_color = bool(sys.stdout.isatty() and not os.getenv("NO_COLOR") and _enable_windows_vt())
    else:
        use_color = bool(color)
    status_label = _STATUS_LABELS.get(report["status"], report["status"])
    if use_color:
        marks = {
            OK: "\033[32m[ OK ]\033[0m",
            WARN: "\033[33m[TODO]\033[0m",
            FAIL: "\033[31m[FAIL]\033[0m",
            INFO: "\033[36m[info]\033[0m",
        }
        status_color = {"ready": "\033[32m", "action_needed": "\033[33m", "blocked": "\033[31m"}.get(report["status"], "")
        reset = "\033[0m"
        lines = [f"\033[1mMMU Academic Agent Doctor\033[0m — {status_color}{status_label}{reset}"]
    else:
        marks = {OK: "[ OK ]", WARN: "[TODO]", FAIL: "[FAIL]", INFO: "[info]"}
        lines = [f"MMU Academic Agent Doctor — {status_label}"]
    for c in report["checks"]:
        label = _CHECK_LABELS.get(c["name"], c["name"])
        lines.append(f"  {marks[c['status']]} {label:<19} {c['detail']}")
        if c.get("hint") and c["status"] in {WARN, FAIL}:
            lines.append(f"         -> {c['hint']}")
    lines.append("")
    lines.append(f"Next: {report['next_step']}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cdp-url", default=os.getenv("MMU_CDP_URL") or "http://127.0.0.1:9224")
    parser.add_argument("--json", action="store_true", help="Print one line of JSON instead of a checklist.")
    args = parser.parse_args(argv)
    report = run(args.cdp_url.rstrip("/"))
    if args.json:
        emit(report)
    else:
        print(render_text(report))
    return 1 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())
