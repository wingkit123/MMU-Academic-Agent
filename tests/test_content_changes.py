from contextlib import nullcontext
import time

import pytest

from mmu_agent import content_changes, snapshot_store


def test_fingerprints_are_encrypted_account_bound_and_partial_observations_keep_the_baseline(monkeypatch, tmp_path):
    monkeypatch.setattr(content_changes, "_private_directory", lambda **kwargs: tmp_path)
    monkeypatch.setattr(content_changes, "_write_lock", lambda path: nullcontext())
    monkeypatch.setattr(content_changes, "_read_snapshot", lambda account: {"paused": False})
    monkeypatch.setattr(content_changes, "_check_acl", lambda path, sid: None)
    monkeypatch.setattr(snapshot_store, "_check_acl", lambda path, sid: None)
    at = int(time.time()) - 5
    rubric = "assign-rubric:9"
    desc = "assign-page:9"
    assert content_changes.content_status("42", now=at)["coverage"] == "no_baselines"
    first = content_changes.track_observations("42", {rubric: "Synthetic rubric", desc: "Synthetic text"}, observed_at=at)
    assert first == {rubric: "baseline_created", desc: "baseline_created"}
    partial = content_changes.track_observations("42", {desc: "Changed text"}, observed_at=at + 1)
    assert partial == {desc: "confirmed_changed"}
    path = tmp_path / content_changes._FILENAME
    before = path.read_bytes()
    assert b"Synthetic rubric" not in before
    status = content_changes.content_status("42", now=at + content_changes.STALE_AFTER_SECONDS + 1)
    assert status["coverage"] == "partial"
    assert status["complete"] is False
    assert status["sources"] == {
        "assign-rubric": {"observed_count": 1, "stale_count": 1,
                          "oldest_observed_at": at, "latest_observed_at": at,
                          "recorded_changed_count": 0, "latest_recorded_change_at": None},
        "assign-page": {"observed_count": 1, "stale_count": 0,
                        "oldest_observed_at": at + 1, "latest_observed_at": at + 1,
                        "recorded_changed_count": 1, "latest_recorded_change_at": at + 1},
    }
    assert "changed_sources" not in status
    assert content_changes.content_status("42", now=at + 2, local_content=True)["changed_sources"] == [
        {"source_key": desc, "last_changed_at": at + 1}
    ]
    with pytest.raises(ValueError, match="content_fingerprints_invalid"):
        content_changes.content_status("43", now=at + 1)
    with pytest.raises(ValueError, match="content_fingerprints_invalid"):
        content_changes.track_observations("43", {rubric: "Different"}, observed_at=at + 2)
    assert path.read_bytes() == before
    assert content_changes.track_observations("42", {rubric: "Synthetic rubric"}, observed_at=at + 2) == {
        rubric: "unchanged",
    }
    assert content_changes.track_observations("42", {desc: "Changed text"}, observed_at=at + 3) == {desc: "unchanged"}
    assert content_changes.content_status("42", now=at + 3, local_content=True)["changed_sources"] == [
        {"source_key": desc, "last_changed_at": at + 1}
    ]
    assert content_changes.track_observations("42", {desc: "Changed again"}, observed_at=at + 4) == {desc: "confirmed_changed"}
    assert content_changes.content_status("42", now=at + 4, local_content=True)["changed_sources"] == [
        {"source_key": desc, "last_changed_at": at + 4}
    ]


def test_unobserved_attempt_preserves_fingerprint_and_stale_observation(monkeypatch, tmp_path):
    monkeypatch.setattr(content_changes, "_private_directory", lambda **_: tmp_path)
    monkeypatch.setattr(content_changes, "_write_lock", lambda _: nullcontext())
    monkeypatch.setattr(content_changes, "_read_snapshot", lambda _: {"paused": False})
    monkeypatch.setattr(content_changes, "_check_acl", lambda *_: None)
    monkeypatch.setattr(snapshot_store, "_check_acl", lambda *_: None)
    at = int(time.time()) - 10
    content_changes.track_observations("42", {"assign-card:9": "text"}, observed_at=at)
    path = tmp_path / content_changes._FILENAME
    before = content_changes._load(path, content_changes._entropy("42"), at + 2)["assign-card:9"]
    content_changes.mark_unobserved_attempt("42", 9, attempted_at=at + 1)
    after = content_changes._load(path, content_changes._entropy("42"), at + 2)["assign-card:9"]
    assert after == {**before, "last_attempt_at": at + 1}
    status = content_changes.content_status("42", now=at + content_changes.STALE_AFTER_SECONDS + 1)
    assert status["sources"]["assign-card"]["stale_count"] == 1
    assert content_changes.track_observations("42", {"assign-card:9": "text"}, observed_at=at + 2) == {"assign-card:9": "unchanged"}
    with pytest.raises(ValueError, match="content_fingerprints_invalid"):
        content_changes.content_status("43", now=at + 2)
    content_changes.track_observations("42", {"assign-calendar:10": "intro"}, observed_at=at)
    content_changes.mark_unobserved_attempt("42", 10, attempted_at=at + 1, source="assign-calendar")
    calendar = content_changes._load(path, content_changes._entropy("42"), at + 2)["assign-calendar:10"]
    assert calendar["observed_at"] == at and calendar["last_attempt_at"] == at + 1
