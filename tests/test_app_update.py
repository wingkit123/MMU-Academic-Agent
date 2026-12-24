import hashlib
import io
import zipfile

import pytest

from mmu_agent import app_update
from mmu_agent.client import MoodleError


@pytest.fixture
def appdata(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(app_update, "current_version", lambda root=None: "0.3.2")
    return tmp_path


def _release(tag="v0.3.3"):
    zip_name = f"MMU-Academic-Agent-{tag}-windows.zip"
    return {"latest": tag, "release_url": f"https://github.com/x/releases/{tag}",
            "assets": {zip_name: f"https://github.com/dl/{zip_name}", "SHA256SUMS.txt": "https://github.com/dl/SHA256SUMS.txt"}}


def _zip_bytes(names=("MMU-Academic-Agent/mmu.cmd", "MMU-Academic-Agent/pyproject.toml")):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name in names:
            archive.writestr(name, "x")
    return buf.getvalue()


def test_version_compare_and_cache(appdata, monkeypatch):
    calls = []
    monkeypatch.setattr(app_update, "_fetch_latest", lambda timeout: calls.append(1) or _release())
    res = app_update.check(now=1000)
    assert res["update_available"] is True and res["latest"] == "v0.3.3" and res["next_step"] == r".\mmu.cmd update"
    app_update.check(now=1000 + 3600)  # within a day: cache only
    assert calls == [1]
    app_update.check(now=1000 + 25 * 3600)
    assert calls == [1, 1]
    assert app_update.parse_version("v0.3.10") > app_update.parse_version("0.3.9")
    assert app_update.parse_version("v1.0.0-beta.1") is None


def test_offline_check_never_calls_github(appdata, monkeypatch):
    monkeypatch.setattr(app_update, "_fetch_latest", lambda timeout: pytest.fail("network used"))
    res = app_update.check(offline=True)
    assert res["update_available"] is False and res["latest"] is None


def test_notification_only_once_per_version(appdata, monkeypatch):
    monkeypatch.setattr(app_update, "_fetch_latest", lambda timeout: _release())
    assert app_update.check_for_notification()["notify"] is True
    assert app_update.check_for_notification()["notify"] is False


def test_release_notes_are_bounded_plain_text():
    body = "## Changes\n- **Faster** [sync](https://example.org)\n- <b>Fix</b> &amp; improve\n```\nsecret code\n```\n- " + "x" * 300
    notes = app_update.summarize_release_notes(body)
    assert notes[:2] == ["Faster sync", "Fix & improve"]
    assert len(notes) == 3 and len(notes[2]) <= app_update.NOTES_MAX_CHARS
    assert app_update.summarize_release_notes(None) == []


def test_release_summary_uses_changes_section_before_install_instructions():
    body = "## Release v1\nDownload and install the Windows ZIP.\n### Changes\n- New dashboard\n- Fix notices\n### Upgrading\nRun update."
    assert app_update.summarize_release_notes(body) == ["New dashboard", "Fix notices"]


def test_notice_retries_until_acknowledged(appdata, monkeypatch):
    monkeypatch.setattr(app_update, "_fetch_latest", lambda timeout: {
        **_release(), "notes": ["<b>New</b> feature"], "notes_for": "v0.3.3",
    })
    first = app_update.prepare_notification()
    assert first["notify"] and first["release_notes"] == ["New feature"]
    assert app_update.prepare_notification()["notify"]  # delivery failed or was not attempted
    with pytest.raises(MoodleError):
        app_update.acknowledge_notification("v0.3.2")
    app_update.acknowledge_notification("v0.3.3")
    assert not app_update.prepare_notification()["notify"]


def test_same_version_is_up_to_date(appdata, monkeypatch):
    monkeypatch.setattr(app_update, "_fetch_latest", lambda timeout: _release("v0.3.2"))
    assert app_update.install()["status"] == "up_to_date"


def _fake_downloads(monkeypatch, payload, digest):
    def fake(url, dest, timeout=60):
        if url.endswith("SHA256SUMS.txt"):
            dest.write_text(f"{digest}  MMU-Academic-Agent-v0.3.3-windows.zip\n", encoding="utf-8")
        else:
            dest.write_bytes(payload)
    monkeypatch.setattr(app_update, "_download", fake)


def test_install_verifies_checksum_and_points_current(appdata, monkeypatch):
    payload = _zip_bytes()
    monkeypatch.setattr(app_update, "_fetch_latest", lambda timeout: _release())
    _fake_downloads(monkeypatch, payload, hashlib.sha256(payload).hexdigest())
    linked = []
    monkeypatch.setattr(app_update, "_point_current", lambda target: linked.append(target) or target.parent / "current")
    res = app_update.install()
    target = appdata / "MMU-Academic-Agent" / "app" / "v0.3.3"
    assert res["status"] == "updated" and res["previous"] == "0.3.2" and res["current"] == "0.3.3"
    assert (target / "mmu.cmd").is_file() and linked == [target]
    assert not (appdata / "MMU-Academic-Agent" / "app" / "v0.3.3.partial").exists()


def test_install_refuses_bad_checksum(appdata, monkeypatch):
    monkeypatch.setattr(app_update, "_fetch_latest", lambda timeout: _release())
    _fake_downloads(monkeypatch, _zip_bytes(), "0" * 64)
    monkeypatch.setattr(app_update, "_point_current", lambda target: pytest.fail("must not link"))
    with pytest.raises(MoodleError) as exc:
        app_update.install()
    assert exc.value.code == "update_checksum_mismatch"
    assert not (appdata / "MMU-Academic-Agent" / "app" / "v0.3.3").exists()


def test_install_refuses_unsafe_zip(appdata, monkeypatch):
    payload = _zip_bytes(("MMU-Academic-Agent/mmu.cmd", "../evil.txt"))
    monkeypatch.setattr(app_update, "_fetch_latest", lambda timeout: _release())
    _fake_downloads(monkeypatch, payload, hashlib.sha256(payload).hexdigest())
    with pytest.raises(MoodleError) as exc:
        app_update.install()
    assert exc.value.code == "update_bad_archive"
    assert not (appdata / "MMU-Academic-Agent" / "app" / "evil.txt").exists()


def test_only_github_hosts_are_allowed():
    assert app_update._host_ok("https://github.com/wingkit123/x/releases/download/v1/a.zip")
    assert app_update._host_ok("https://release-assets.githubusercontent.com/a")
    assert not app_update._host_ok("http://github.com/a")
    assert not app_update._host_ok("https://github.com.evil.example/a")


def test_update_text_has_no_json():
    from mmu_agent import cli_human
    lines = cli_human.render("update", {"status": "updated", "previous": "0.3.2", "current": "0.3.3",
                                        "install_path": r"C:\A\app\current", "previous_path": r"C:\old",
                                        "mcp_python": r"C:\A\app\current\portable\python.exe", "schedule_moved": True})
    text = "\n".join(lines)
    assert "Updated 0.3.2 -> 0.3.3." in text and "Background sync now runs the new version." in text
    assert "{" not in text
