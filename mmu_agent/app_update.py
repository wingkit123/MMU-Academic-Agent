"""Check GitHub Releases for a newer version and install it: `mmu.cmd update`.

Each version is installed as a complete, self-contained folder (the release ZIP bundles its own
Python and Node runtime) under %LOCALAPPDATA%\\MMU-Academic-Agent\\app\\<tag>. A junction
`app\\current` points at the newest one, so the AI assistant and the scheduled task can use one
path that never changes. The old folder is left untouched and keeps working as a fallback.
Personal data (account binding, snapshots, Calendar token, preferences) already lives in
%LOCALAPPDATA%\\MMU-Academic-Agent\\runtime and is shared by every version.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

from .client import MoodleError
from .local_fs import atomic_replace, emit, failure

REPO = "wingkit123/MMU-Academic-Agent"
LATEST_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
CHECK_EVERY_SECONDS = 24 * 3600
_TAG = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
_ALLOWED_HOSTS = ("github.com", "api.github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com")
_INSTALL_ROOT = Path(__file__).resolve().parents[1]


def _data_root():
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        raise MoodleError("app_data_unavailable", "LOCALAPPDATA is not set.")
    return Path(base) / "MMU-Academic-Agent"


def _cache_path():
    return _data_root() / "runtime" / "update-check.json"


def apps_dir():
    return _data_root() / "app"


def parse_version(text):
    match = _TAG.match(str(text or "").strip())
    return tuple(int(part) for part in match.groups()) if match else None


def current_version(root=None):
    import tomllib

    path = Path(root or _INSTALL_ROOT) / "pyproject.toml"
    try:
        return str(tomllib.loads(path.read_text(encoding="utf-8"))["project"]["version"])
    except (OSError, KeyError, ValueError):
        return "0.0.0"


def _host_ok(url):
    parts = urlsplit(url)
    return parts.scheme == "https" and (parts.hostname or "") in _ALLOWED_HOSTS


def _open(url, timeout):
    if not _host_ok(url):
        raise MoodleError("update_bad_url", "Refusing a download that is not from GitHub.")
    req = urllib.request.Request(url, headers={"User-Agent": "MMU-Academic-Agent-updater",
                                               "Accept": "application/vnd.github+json"})
    resp = urllib.request.urlopen(req, timeout=timeout)
    if not _host_ok(resp.geturl()):
        resp.close()
        raise MoodleError("update_bad_url", "GitHub redirected the download to an unexpected host.")
    return resp


def _load_cache():
    try:
        data = json.loads(_cache_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_cache(data):
    path = _cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    atomic_replace(tmp, path)


def _fetch_latest(timeout):
    try:
        with _open(LATEST_URL, timeout) as resp:
            release = json.loads(resp.read().decode("utf-8"))
    except MoodleError:
        raise
    except Exception:
        raise MoodleError("update_check_failed", "Could not reach GitHub to check for updates. Try again later.") from None
    tag = release.get("tag_name")
    if not parse_version(tag) or release.get("draft") or release.get("prerelease"):
        raise MoodleError("update_check_failed", "GitHub did not return a usable release.")
    assets = {a.get("name"): a.get("browser_download_url") for a in release.get("assets") or [] if isinstance(a, dict)}
    return {"latest": tag, "release_url": release.get("html_url"), "assets": assets}


def check(*, force=False, offline=False, timeout=8, now=None):
    """Return the update status; uses a 24-hour cache so background runs hit GitHub at most daily."""
    now = time.time() if now is None else now
    cache = _load_cache()
    fresh = cache.get("latest") and now - float(cache.get("checked_at") or 0) < CHECK_EVERY_SECONDS
    if not offline and (force or not fresh):
        cache.update(_fetch_latest(timeout), checked_at=now)
        _save_cache(cache)
    current = current_version()
    latest = cache.get("latest")
    newer = bool(parse_version(latest) and parse_version(current) and parse_version(latest) > parse_version(current))
    return {"status": "ok", "current": current, "latest": latest, "update_available": newer,
            "release_url": cache.get("release_url"), "next_step": r".\mmu.cmd update" if newer else None}


def check_for_notification():
    """Background check. `notify` is true once per new version, so the toast does not repeat."""
    res = check()
    cache = _load_cache()
    res["notify"] = bool(res["update_available"] and cache.get("notified") != res["latest"])
    if res["notify"]:
        cache["notified"] = res["latest"]
        _save_cache(cache)
    return res


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _download(url, dest, timeout=60):
    tmp = dest.with_suffix(dest.suffix + ".part")
    with _open(url, timeout) as resp, open(tmp, "wb") as out:
        shutil.copyfileobj(resp, out, 1024 * 1024)
    atomic_replace(tmp, dest)


def _expected_hash(sums_text, zip_name):
    for line in sums_text.splitlines():
        parts = line.strip().split()
        if len(parts) == 2 and parts[1].lstrip("*") == zip_name and re.fullmatch(r"[0-9a-f]{64}", parts[0]):
            return parts[0]
    raise MoodleError("update_checksum_missing", "SHA256SUMS.txt does not list the release ZIP.")


def _safe_extract(zip_path, dest):
    dest = dest.resolve()
    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.infolist():
            target = (dest / member.filename).resolve()
            if target != dest and dest not in target.parents:
                raise MoodleError("update_bad_archive", "The release ZIP contains an unsafe path.")
        archive.extractall(dest)


def _point_current(target):
    link = apps_dir() / "current"
    is_junction = getattr(os.path, "isjunction", lambda _p: False)(link)  # Python 3.12+
    if is_junction or link.is_symlink():
        os.rmdir(link)  # removes only the link, never the folder it points to
    elif link.exists():
        raise MoodleError("update_current_blocked", f"{link} exists and is not a link. Rename it and retry.")
    proc = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise MoodleError("update_link_failed", "Could not create the app\\current link.")
    return link


def install(*, interactive=False, timeout=60):
    status = check(force=True)
    if not status["update_available"]:
        return {"status": "up_to_date", "current": status["current"], "latest": status["latest"]}
    tag = status["latest"]
    if interactive:
        # Prompt on stderr: mmu.cmd reads stdout for the result.
        print(f"Update MMU Academic Agent {status['current']} -> {tag}? [Y/n] ", end="", file=sys.stderr, flush=True)
        try:
            ans = input().strip().lower()
        except (EOFError, KeyboardInterrupt):
            ans = "n"
        if ans not in {"", "y", "yes"}:
            return {"status": "cancelled", "current": status["current"], "latest": tag}
    assets = _load_cache().get("assets") or {}
    zip_name = f"MMU-Academic-Agent-{tag}-windows.zip"
    if not assets.get(zip_name) or not assets.get("SHA256SUMS.txt"):
        raise MoodleError("update_assets_missing", f"Release {tag} has no Windows ZIP or SHA256SUMS.txt.")

    work = _data_root() / "runtime" / "updates" / tag
    work.mkdir(parents=True, exist_ok=True)
    zip_path, sums_path = work / zip_name, work / "SHA256SUMS.txt"
    print(f"Downloading {zip_name} ...", file=sys.stderr, flush=True)
    _download(assets["SHA256SUMS.txt"], sums_path, timeout)
    _download(assets[zip_name], zip_path, timeout)
    if _sha256(zip_path) != _expected_hash(sums_path.read_text(encoding="utf-8"), zip_name):
        zip_path.unlink(missing_ok=True)
        raise MoodleError("update_checksum_mismatch", "The download does not match SHA256SUMS.txt. Nothing was installed.")
    print("Checksum OK. Installing ...", file=sys.stderr, flush=True)

    target = apps_dir() / tag
    staging = apps_dir() / f"{tag}.partial"
    if staging.exists():
        shutil.rmtree(staging)
    _safe_extract(zip_path, staging)
    inner = staging / "MMU-Academic-Agent"
    if not (inner / "mmu.cmd").is_file():
        shutil.rmtree(staging, ignore_errors=True)
        raise MoodleError("update_bad_archive", "The release ZIP does not contain MMU-Academic-Agent\\mmu.cmd.")
    if target.exists():
        shutil.rmtree(target)
    inner.rename(target)
    shutil.rmtree(staging, ignore_errors=True)
    shutil.rmtree(work, ignore_errors=True)
    link = _point_current(target)
    return {"status": "updated", "previous": status["current"], "current": tag.lstrip("v"),
            "install_path": str(link), "previous_path": str(_INSTALL_ROOT),
            "mcp_python": str(link / "portable" / "python.exe")}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "notify-check", "install"))
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.action == "check":
            res = check(force=True)
        elif args.action == "notify-check":
            res = check_for_notification()
        else:
            res = install(interactive=not args.yes and sys.stdin.isatty())
        emit(res)
        return 0
    except (MoodleError, OSError, ValueError, zipfile.BadZipFile) as exc:
        emit(failure(exc, step=f"update-{args.action}"))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
