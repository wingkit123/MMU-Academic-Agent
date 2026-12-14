import json
import time
from pathlib import Path

import pytest

from mmu_agent import clic_store, configure, ego_runtime, outlook_store, teams_store
from mmu_agent.client import MoodleError
from mmu_agent.snapshot_backend import SnapshotBackend


def _setup_fake_dpapi_and_snapshot(monkeypatch, tmp_path, account="12345"):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("MMU_BACKEND", "snapshot")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    priv = tmp_path / "MMU-Academic-Agent" / "private"
    priv.mkdir(parents=True, exist_ok=True)

    # Fake DPAPI roundtrip so tests are fast and self-contained.
    class FakeCrypt:
        @staticmethod
        def CryptProtectData(data, desc, entropy, *args):
            return entropy + b"::" + data

        @staticmethod
        def CryptUnprotectData(blob, entropy, *args):
            prefix = entropy + b"::"
            if not blob.startswith(prefix):
                raise ValueError("wrong entropy")
            return "", blob[len(prefix):]

    from contextlib import contextmanager

    @contextmanager
    def fake_lock(_dir):
        yield

    def fake_replace(directory, blob, *, filename):
        (directory / filename).write_bytes(blob)

    for mod in (clic_store, outlook_store, teams_store):
        monkeypatch.setattr(mod, "win32crypt", FakeCrypt)
        monkeypatch.setattr(mod, "_private_directory", lambda create=True: priv)
        monkeypatch.setattr(mod, "_write_lock", fake_lock)
        monkeypatch.setattr(mod, "_check_acl", lambda p, sid: None)
        monkeypatch.setattr(mod, "_user_sid", lambda: "S-1-5-21-TEST")
        monkeypatch.setattr(mod, "_read_snapshot", lambda acc: {"paused": False, "synced_at": int(time.time()), "courses": [], "assignments": [], "materials": [], "events": []})
        monkeypatch.setattr(mod, "_replace_encrypted", fake_replace)

    from mmu_agent import snapshot_backend
    monkeypatch.setattr(snapshot_backend, "load_pin", lambda: account)
    monkeypatch.setattr(snapshot_backend, "_read_snapshot", lambda acc: {"paused": False, "synced_at": int(time.time()), "courses": [], "assignments": [], "materials": [], "events": []})
    monkeypatch.setattr(snapshot_backend, "snapshot_status", lambda data, pin: {"last_successful_sync": int(time.time()), "freshness": "fresh_snapshot", "paused": False})
    monkeypatch.setattr(configure, "load_pin", lambda: account)
    return priv


def test_legacy_v1_preferences_upgrade_pauses_calendar_auto_write(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    runtime = tmp_path / "MMU-Academic-Agent" / "runtime"
    runtime.mkdir(parents=True)
    (runtime / "user-preferences.json").write_text(
        json.dumps({
            "clic": {"attendance": True, "class_schedule": False, "examinations": True},
            "outlook": False,
            "teams": True,
            "schedule": True,
            "calendar_sync": True,
        }),
        encoding="utf-8",
    )
    prefs = ego_runtime.load_user_preferences()
    assert prefs["version"] == 2
    assert prefs["clic"] == {"attendance": True, "class_schedule": False, "examinations": True}
    assert prefs["outlook"] is False
    assert prefs["teams"] is True
    assert prefs["schedule"] is True
    # Legacy calendar_sync=True must NOT grant auto-write authorization!
    assert prefs["calendar_sync"] is False
    assert prefs["calendar"]["auto_write_authorized"] is False
    assert prefs["calendar"]["manual_write_confirmed"] is False
    assert prefs["calendar"]["legacy_paused"] is True


def test_partitioned_clic_keep_delete_and_resync_lifecycle(monkeypatch, tmp_path):
    _setup_fake_dpapi_and_snapshot(monkeypatch, tmp_path)
    t1 = int(time.time()) - 3600
    t2 = int(time.time()) - 600
    t3 = int(time.time())

    # 1. Initial full CLiC cache at t1
    clic_store.save_clic_cache("12345", {
        "synced_at": t1,
        "attendance": {"records": [{"course": "CS101", "percent": 92}], "at_risk_count": 0},
        "class_schedule": {"records": [{"course": "CS101", "day": "MON"}]},
        "exam_timetable": {"status": "published", "records": [{"course": "CS101", "date": "2026-12-20"}]},
    })

    # 2. Disable class_schedule and KEEP cached data
    res = configure.apply_module_change("clic.class_schedule", False, delete_cache=False, sync_schedule=False)
    assert res["status"] == "ok" and res["cache"] == "kept"

    # 3. Sync only attendance + exam_timetable at t2 -> must NOT wipe class_schedule or bump its timestamp!
    clic_store.update_clic_sections(
        "12345",
        {
            "attendance": {"records": [{"course": "CS101", "percent": 95}], "at_risk_count": 0},
            "exam_timetable": {"status": "published", "records": [{"course": "CS101", "date": "2026-12-21"}]},
        },
        synced_at=t2,
    )
    backend = SnapshotBackend()
    sched = backend.academic_records("clic_schedule")
    assert sched["records"] == [{"course": "CS101", "day": "MON"}]
    assert sched["synced_at"] == t1
    assert sched["module_disabled"] is True

    att = backend.academic_records("clic_attendance")
    assert att["records"][0]["percent"] == 95
    assert att["synced_at"] == t2
    assert "module_disabled" not in att

    # 4. Now DELETE ONLY cached class_schedule partition
    res2 = configure.apply_module_change("clic.class_schedule", False, delete_cache=True, sync_schedule=False)
    assert res2["cache"] == "deleted"
    with pytest.raises(MoodleError) as exc_info:
        backend.academic_records("clic_schedule")
    assert exc_info.value.code == "clic_snapshot_unavailable"
    # Attendance and exams MUST still be intact!
    assert backend.academic_records("clic_attendance")["records"][0]["percent"] == 95
    assert backend.academic_records("clic_exams")["records"][0]["date"] == "2026-12-21"

    # 5. Re-enable class_schedule and re-sync at t3
    configure.apply_module_change("clic.class_schedule", True, sync_schedule=False)
    clic_store.update_clic_sections(
        "12345",
        {"class_schedule": {"records": [{"course": "CS101", "day": "TUE"}]}},
        synced_at=t3,
    )
    sched2 = backend.academic_records("clic_schedule")
    assert sched2["records"] == [{"course": "CS101", "day": "TUE"}]
    assert sched2["synced_at"] == t3
    assert "module_disabled" not in sched2


def test_disabled_outlook_and_teams_block_manual_sync_and_delete_own_cache(monkeypatch, tmp_path):
    priv = _setup_fake_dpapi_and_snapshot(monkeypatch, tmp_path)
    from mmu_agent import outlook_sync, teams_sync

    now = int(time.time())
    outlook_store.save_outlook_cache("12345", {"synced_at": now, "mailbox_origin": "https://outlook.office.com", "messages": [{"id": "1"}]})
    teams_store.save_teams_cache("12345", {"synced_at": now, "teams_origin": "https://teams.cloud.microsoft", "items": [{"id": "1"}]})

    configure.apply_module_change("outlook", False, delete_cache=True, sync_schedule=False)
    assert not (priv / "outlook-v1.bin").exists()
    assert (priv / "teams-v1.bin").exists()

    with pytest.raises(MoodleError) as exc:
        outlook_sync.sync_outlook()
    assert exc.value.code == "module_disabled"

    configure.apply_module_change("teams", False, delete_cache=True, sync_schedule=False)
    assert not (priv / "teams-v1.bin").exists()
    with pytest.raises(MoodleError) as exc2:
        teams_sync.sync_teams()
    assert exc2.value.code == "module_disabled"


def test_configure_cannot_disable_required_ebwise(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    with pytest.raises(MoodleError) as exc:
        configure.apply_module_change("ebwise", False, sync_schedule=False)
    assert exc.value.code == "module_required"
