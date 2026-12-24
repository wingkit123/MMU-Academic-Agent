"""One bounded eBwise Microsoft 365 sign-in attempt in the dedicated Chrome/Edge profile.

Called only by scripts/scheduled-sync.ps1 after eBwise confirmed ``login_required`` and the script
verified that the 127.0.0.1 debugging listener is the dedicated browser profile. The browser work is
done by ``ebwise_sso.mjs`` over the existing loopback CDP connection (playwright-core), which clicks
eBwise's own Microsoft 365 link and never touches Microsoft pages.

Output is one state word and nothing else (no URLs, titles, cookies, tokens or page content):
  signed_in             eBwise shows a verified signed-in Moodle page; the caller retries once
  user_action_required  Microsoft is waiting for the user (password, MFA, account choice, consent ...)
  user_action_pending   an eBwise Microsoft sign-in tab was already open; nothing was changed
  ambiguous_tabs        several eBwise tabs, or an unidentified Microsoft tab; nothing was changed
  sso_failed            the attempt did not reach a signed-in page
  cdp_unavailable / browser_dependency_missing
"""
import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from .account_identity import load_pin
from .browser_runtime import node_executable, run_configured_script, validate_cdp_url
from .client import MoodleError
from .ego_runtime import browser_lock
from .local_fs import emit

STATES = ("signed_in", "user_action_required", "user_action_pending", "ambiguous_tabs",
          "account_mismatch", "verification_inconclusive", "sso_failed", "cdp_unavailable",
          "browser_dependency_missing", "account_not_pinned")
_SCRIPT = Path(__file__).with_name("ebwise_sso.mjs")
_CONFIG_GLOBAL = "__MMU_EBWISE_SSO_CFG__"
_PREFIX = "MMU_EBWISE_SSO:"
_TIMEOUT_SEC = 90

_LISTENER_CHECK = r'''
$ErrorActionPreference = 'Stop'
$port = [int]$env:MMU_SSO_PORT
$profile = [IO.Path]::GetFullPath($env:MMU_SSO_PROFILE)
$listeners = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction Stop)
if (-not $listeners.Count -or @($listeners | Where-Object { $_.LocalAddress -ne '127.0.0.1' }).Count) { exit 2 }
$owners = @($listeners | ForEach-Object { [int]$_.OwningProcess } | Select-Object -Unique)
if ($owners.Count -ne 1 -or $owners[0] -le 0) { exit 2 }
$proc = Get-CimInstance Win32_Process -Filter ("ProcessId = " + $owners[0]) -ErrorAction Stop
if (-not $proc -or $proc.Name -notin @('chrome.exe', 'msedge.exe')) { exit 2 }
$cmd = [string]$proc.CommandLine
$profilePattern = '(?<!\S)--user-data-dir="' + [regex]::Escape($profile) + '"(?=\s|$)'
$portPattern = '(?<!\S)--remote-debugging-port=' + $port + '(?=\s|$)'
$addressPattern = '(?<!\S)--remote-debugging-address=127\.0\.0\.1(?=\s|$)'
if ([regex]::Matches($cmd, $profilePattern).Count -ne 1 -or
    [regex]::Matches($cmd, $portPattern).Count -ne 1 -or
    [regex]::Matches($cmd, $addressPattern).Count -ne 1) { exit 2 }
[Console]::Out.Write('verified')
'''


def dedicated_listener_matches(endpoint, *, runner=subprocess.run, executable=None):
    """Fail closed unless this exact loopback port belongs to the dedicated browser profile."""
    try:
        parsed = urlsplit(endpoint)
        if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or parsed.port is None:
            return False
        local = os.environ.get("LOCALAPPDATA")
        if not local or os.name != "nt":
            return False
        profile = str(Path(local) / "MMU-Academic-Agent" / "browser-profile")
        shell = executable or shutil.which("pwsh") or shutil.which("powershell.exe")
        if not shell:
            return False
        env = os.environ.copy()
        env["MMU_SSO_PORT"] = str(parsed.port)
        env["MMU_SSO_PROFILE"] = profile
        result = runner([shell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _LISTENER_CHECK],
                        capture_output=True, text=True, env=env, timeout=8, check=False)
        return result.returncode == 0 and result.stdout.strip() == "verified"
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def parse_result(stdout):
    """Map the script's last result line to a known state; anything else is ``sso_failed``."""
    for line in reversed((stdout or "").splitlines()):
        text = line.strip()
        if not text.startswith(_PREFIX):
            continue
        try:
            payload = json.loads(text[len(_PREFIX):])
        except ValueError:
            return "sso_failed"
        state = payload.get("state") if isinstance(payload, dict) else None
        return state if state in STATES else "sso_failed"
    return "sso_failed"


def attempt(cdp_url="http://127.0.0.1:9224", *, runner=run_configured_script,
            listener_check=dedicated_listener_matches, timeout=_TIMEOUT_SEC):
    try:
        endpoint = validate_cdp_url(cdp_url)
    except MoodleError:
        return "cdp_unavailable"
    try:
        exe = node_executable()
    except MoodleError:
        return "browser_dependency_missing"
    try:
        with browser_lock():
            if not listener_check(endpoint):
                return "cdp_unavailable"
            try:
                expected_user_id = int(load_pin())
            except MoodleError as error:
                return "account_not_pinned" if error.code == "account_not_pinned" else "verification_inconclusive"
            proc = runner(exe, _SCRIPT, _CONFIG_GLOBAL,
                          {"cdpUrl": endpoint, "expectedUserId": expected_user_id}, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "sso_failed"
    except (MoodleError, OSError):
        return "sso_failed"
    if getattr(proc, "returncode", 1) != 0:
        return "sso_failed"
    return parse_result(getattr(proc, "stdout", ""))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cdp-url", default=os.environ.get("MMU_CDP_URL") or "http://127.0.0.1:9224")
    args = parser.parse_args(argv)
    emit({"status": "ok", "sso_state": attempt(args.cdp_url)})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
