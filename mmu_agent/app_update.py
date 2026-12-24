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
import html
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
# Release notes are untrusted text from GitHub: keep a few short plain-text lines only.
NOTES_MAX_ITEMS = 3
NOTES_MAX_CHARS = 120
_NOTES_MAX_INPUT = 20_000
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff]")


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


def _clean_note(text):
    """One plain-text line: no markup, links, URLs or control characters; bounded length."""
    text = html.unescape(str(text))
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"<[^>]*>", " ", text)
    text = re.sub(r"\bhttps?://\S+", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\*\*|__|`|~~", "", text)
    text = " ".join(_CONTROL.sub(" ", text).split())
    if len(text) > NOTES_MAX_CHARS:
        text = text[:NOTES_MAX_CHARS - 1].rstrip() + "\u2026"
    return text


def summarize_release_notes(body):
    """Short summary of a GitHub release body: the first few bullet or text lines, never headings or code."""
    if not isinstance(body, str):
        return []
    text = re.sub(r"<!--.*?-->", " ", body[:_NOTES_MAX_INPUT], flags=re.DOTALL)
    lines = text.splitlines()
    heading = re.compile(r"^\s*(#{1,6})\s+(.+?)\s*#*\s*$")
    changes = re.compile(r"^(?:changes|what(?:'|’)?s (?:new|changed)|features|fixes|improvements|更新内容|变更|新增|修复)$",
                         re.IGNORECASE)
    for index, line in enumerate(lines):
        match = heading.match(line)
        if match and changes.fullmatch(_clean_note(match[2])):
            end = index + 1
            while end < len(lines):
                following = heading.match(lines[end])
                if following and len(following[1]) <= len(match[1]):
                    break
                end += 1
            lines = lines[index + 1:end]
            break
    notes, in_code = [], False
    for raw in lines:
        line = raw.strip()
        if line.startswith(("```", "~~~")):
            in_code = not in_code
            continue
        if in_code or not line or line.startswith(("#", "|", "<details", "</details")):
            continue
        line = re.sub(r"^(?:[-*+]|\d+[.)])\s+", "", line).lstrip("> ").strip()
        line = _clean_note(line)
        if len(line) < 3 or not re.search(r"\w", line) or line.endswith(":"):
            continue
        if line not in notes:
            notes.append(line)
        if len(notes) >= NOTES_MAX_ITEMS:
            break
    return notes


def _cached_notes(cache):
    """Notes for the cached latest tag only. Old caches without notes, or tampered values, give []."""
    notes = cache.get("notes")
    if cache.get("notes_for") != cache.get("latest") or not isinstance(notes, list):
        return []
    cleaned = []
    for note in notes[:NOTES_MAX_ITEMS]:
        if isinstance(note, str):
            line = _clean_note(note)
            if line:
                cleaned.append(line)
    return cleaned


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
    return {"latest": tag, "release_url": release.get("html_url"), "assets": assets,
            "notes": summarize_release_notes(release.get("body")), "notes_for": tag}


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
            "release_url": cache.get("release_url"), "release_notes": _cached_notes(cache),
            "next_step": r".\mmu.cmd update" if newer else None}


def prepare_notification():
    """Return a pending update notice without marking it delivered."""
    res = check()
    cache = _load_cache()
    res["notify"] = bool(res["update_available"] and cache.get("notified") != res["latest"])
    return res


def acknowledge_notification(version):
    """Mark only the cached release as notified after Windows accepts the toast."""
    cache = _load_cache()
    if not parse_version(version) or cache.get("latest") != version:
        raise MoodleError("update_notice_invalid", "The update notice no longer matches the cached release.")
    cache["notified"] = version
    _save_cache(cache)
    return {"status": "acknowledged", "version": version}


def check_for_notification():
    """Check and immediately acknowledge, for callers that deliver notices themselves."""
    res = prepare_notification()
    if res["notify"]:
        acknowledge_notification(res["latest"])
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
            "mcp_python": str(link / "portable" / "python.exe"),
            "release_notes": status.get("release_notes") or []}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "notify-check", "notify-ack", "install"))
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--version")
    args = parser.parse_args(argv)
    try:
        if args.action == "check":
            res = check(force=True)
        elif args.action == "notify-check":
            res = prepare_notification()
        elif args.action == "notify-ack":
            res = acknowledge_notification(args.version)
        else:
            res = install(interactive=not args.yes and sys.stdin.isatty())
        emit(res)
        return 0
    except (MoodleError, OSError, ValueError, zipfile.BadZipFile) as exc:
        emit(failure(exc, step=f"update-{args.action}"))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
