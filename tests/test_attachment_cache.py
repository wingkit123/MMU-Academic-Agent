from contextlib import nullcontext
import time

import pytest

from mmu_agent import attachment_cache, snapshot_store


def test_cache_is_encrypted_account_bound_and_never_overwrites_newer_data(monkeypatch, tmp_path):
    monkeypatch.setattr(attachment_cache, "_private_directory", lambda **_: tmp_path)
    monkeypatch.setattr(attachment_cache, "_write_lock", lambda _: nullcontext())
    monkeypatch.setattr(attachment_cache, "_read_snapshot", lambda _: {"paused": False})
    monkeypatch.setattr(attachment_cache, "_check_acl", lambda *_: None)
    monkeypatch.setattr(snapshot_store, "_check_acl", lambda *_: None)
    now = int(time.time())
    item = {"source_url": "https://ebwise.mmu.edu.my/pluginfile.php/100/mod_assign/intro/0/file.pdf",
            "sha256": "a" * 64, "observed_at": now - 3, "pages": 3, "text": "Sensitive synthetic text"}
    assert attachment_cache.save("42", 7, item) == "saved"
    blob = (tmp_path / attachment_cache._FILENAME).read_bytes()
    assert b"Sensitive synthetic text" not in blob
    redacted = attachment_cache.read("42", 7, now=now)
    assert redacted["status"] == "cached" and redacted["freshness"] == "fresh"
    assert "Sensitive" not in str(redacted)
    assert attachment_cache.read("42", 7, local_content=True, now=now)["record"]["text"] == item["text"]
    description = {**item, "source_url": "https://ebwise.mmu.edu.my/mod/assign/view.php?id=7", "text": "Description", "pages": 0}
    assert attachment_cache.save("42", 7, description, kind="description") == "saved"
    assert attachment_cache.read("42", 7, local_content=True, now=now, kind="description")["record"]["text"] == "Description"
    with pytest.raises(ValueError, match="attachment_cache_invalid"):
        attachment_cache.save("42", 8, description, kind="description")
    deadline = {**description, "text": "Synthetic verified event"}
    assert attachment_cache.save("42", 7, deadline, kind="deadline") == "saved"
    assert attachment_cache.read("42", 7, local_content=True, now=now, kind="deadline")["record"]["text"] == "Synthetic verified event"
    assert attachment_cache.read("42", 7, local_content=True, now=now, kind="description")["record"]["text"] == "Description"
    text_item = {**item, "text": "Other synthetic text", "pages": 0}
    assert attachment_cache.save("42", 7, text_item, kind="text") == "saved"
    text_blob = (tmp_path / attachment_cache._TEXT_FILENAME).read_bytes()
    assert b"Other synthetic text" not in text_blob
    assert attachment_cache.read("42", 7, local_content=True, now=now, kind="text")["record"]["text"] == "Other synthetic text"
    assert attachment_cache.read("42", 7, local_content=True, now=now)["record"]["text"] == item["text"]
    assert attachment_cache.read("42", 7, now=now + 3601)["freshness"] == "stale"
    assert attachment_cache.save("42", 7, {**item, "observed_at": now - 4, "text": "older"}) == "older_observation"
    assert attachment_cache.save("42", 7, {**item, "text": "conflicting"}) == "observation_time_conflict"
    assert (tmp_path / attachment_cache._FILENAME).read_bytes() == blob
    with pytest.raises(ValueError, match="attachment_cache_invalid"):
        attachment_cache.read("43", 7, now=now)
    monkeypatch.setattr(attachment_cache, "_read_snapshot", lambda _: {"paused": True})
    with pytest.raises(ValueError, match="snapshot_paused"):
        attachment_cache.save("42", 7, item)
    assert (tmp_path / attachment_cache._FILENAME).read_bytes() == blob


def test_cache_rejects_external_and_oversize_records(monkeypatch, tmp_path):
    monkeypatch.setattr(attachment_cache, "_private_directory", lambda **_: tmp_path)
    now = int(time.time())
    item = {"source_url": "https://outside.example/file.pdf", "sha256": "a" * 64,
            "observed_at": now, "pages": 1, "text": "text"}
    with pytest.raises(ValueError, match="attachment_cache_invalid"):
        attachment_cache.save("42", 7, item)
    item["source_url"] = "https://ebwise.mmu.edu.my/pluginfile.php/1/mod_assign/intro/0/file.pdf"
    item["text"] = "a" * 1_000_101
    with pytest.raises(ValueError, match="attachment_cache_invalid"):
        attachment_cache.save("42", 7, item)
    assert not list(tmp_path.iterdir())
