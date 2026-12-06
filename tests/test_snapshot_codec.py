import time

import pytest

from mmu_agent.snapshot_codec import decrypt_snapshot, empty_snapshot, encrypt_snapshot, snapshot_status


def _snapshot(account_id, now, *, courses=None, events=None):
    data = empty_snapshot(account_id, attempted_at=now)
    data.update(synced_at=now, last_error=None, courses=courses or [], events=events or [],
                coverage={"courses": "moodle_timeline_all_exhausted", "events": "moodle_action_events_window_only", "assignments": "visible_course_module_metadata_only", "materials": "visible_course_module_metadata_only", "announcements": "unsupported", "documents": "not_downloaded"},
                window={"from": now, "to": now + 86400})
    return data


def test_synthetic_snapshot_dpapi_roundtrip_and_mismatch():
    now = int(time.time())
    data = _snapshot("42", now, courses=[{"id": 1, "name": "synthetic course"}])
    encrypted = encrypt_snapshot(data, "42")
    assert b"synthetic course" not in encrypted
    assert decrypt_snapshot(encrypted, "42") == data
    assert snapshot_status(data, "42", now=now + 3601)["freshness"] == "stale"
    assert snapshot_status(data, "42", now=now)["complete"] is False
    with pytest.raises(ValueError):
        decrypt_snapshot(encrypted, "43")
    with pytest.raises(ValueError):
        decrypt_snapshot(encrypted[:-1], "42")


def test_snapshot_rejects_unexpected_fields():
    now = int(time.time())
    data = _snapshot("42", now, courses=[{"id": 1, "name": "synthetic", "url": "not retained"}])
    with pytest.raises(ValueError):
        encrypt_snapshot(data, "42")
