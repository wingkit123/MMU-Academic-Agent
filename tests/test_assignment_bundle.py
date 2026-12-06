import json

from mmu_agent import assignment_bundle


def test_bundle_combines_partial_sources_without_leaking_content(monkeypatch):
    monkeypatch.setattr(assignment_bundle, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(assignment_bundle, "load_pin", lambda: "1")
    monkeypatch.setattr(assignment_bundle, "_read_snapshot", lambda _: {"assignments": [{"id": 7, "name": "private name"}]})
    monkeypatch.setattr(assignment_bundle, "snapshot_status", lambda *_: {"freshness": "stale"})
    notebook = {"nbformat": 4, "metadata": {}, "cells": [
        {"cell_type": "markdown", "source": "private instruction"},
        {"cell_type": "code", "source": "private code", "outputs": [{"text": "private result"}]},
    ]}
    def read(_pin, _id, *, kind, local_content):
        if kind == "pdf":
            return {"status": "not_cached"}
        value = json.dumps(notebook) if kind == "text" else "private description"
        return {"status": "cached", "observed_at": 1, "freshness": "stale",
                **({"record": {"text": value, "source_url": "https://example.invalid"}} if local_content else {})}
    monkeypatch.setattr(assignment_bundle, "read", read)
    redacted = assignment_bundle.bundle(7)
    assert redacted["status"] == "available" and redacted["complete"] is False
    assert redacted["snapshot_freshness"] == "stale"
    assert "private" not in json.dumps(redacted)
    local = assignment_bundle.bundle(7, local_content=True)
    assert local["sources"]["other"]["record"]["markdown_cells"][0]["text"] == "private instruction"
    assert "private code" not in json.dumps(local) and "private result" not in json.dumps(local)
    assert assignment_bundle.bundle(8)["status"] == "assignment_not_in_snapshot"


def test_live_deadline_requires_exact_unique_match_and_unchanged_snapshot(monkeypatch):
    monkeypatch.setattr(assignment_bundle, "_require_sync_opt_in", lambda: None)
    monkeypatch.setattr(assignment_bundle, "load_pin", lambda: "1")
    snapshot = {"assignments": [{"id": 7}], "synced_at": 100, "paused": False, "coverage": {"events": "moodle_action_events_window_only"}}
    monkeypatch.setattr(assignment_bundle, "_read_snapshot", lambda _: snapshot)
    monkeypatch.setattr(assignment_bundle, "snapshot_status", lambda *_: {"freshness": "fresh_snapshot"})
    monkeypatch.setattr(assignment_bundle, "read", lambda *a, **k: {"status": "not_cached"})
    event = {"source_assignment_id": "moodle:assign:cm:7", "deadline_status": "confirmed_due",
             "source_url_scope": "verified_assignment", "due_at_utc": "private time"}
    result = {"status": "source_checked", "snapshot_at": 100, "source_verified_at": 110,
              "source_limit_reached": False, "records": [event]}
    monkeypatch.setattr(assignment_bundle, "verify_deadline_source", lambda **_: result)
    redacted = assignment_bundle.bundle(7, verify_deadline=True)
    assert redacted["deadline"]["status"] == "verified_due" and "private time" not in json.dumps(redacted)
    assert assignment_bundle.bundle(7, verify_deadline=True, local_content=True)["deadline"]["record"] == event
    result["records"] = [event, event]
    assert assignment_bundle.bundle(7, verify_deadline=True)["deadline"]["status"] == "ambiguous"
    result["records"] = []
    assert assignment_bundle.bundle(7, verify_deadline=True)["deadline"]["status"] == "not_observed"
    result["snapshot_at"] = 101
    assert assignment_bundle.bundle(7, verify_deadline=True)["deadline"]["status"] == "snapshot_changed"


def test_cached_deadline_is_historical_and_reconciled_to_snapshot(monkeypatch):
    from mmu_agent.academic_changes import content_hash
    event = {"id": 9, "course_id": 3, "name": "private", "time": 1000}
    record = {"source_id": "moodle:calendar:event:9", "source_assignment_id": "moodle:assign:cm:7",
              "source_url_scope": "verified_assignment", "deadline_status": "confirmed_due",
              "source_url": "https://ebwise.mmu.edu.my/mod/assign/view.php?id=7", "source_verified_at": 123,
              "source_timestamp": 1000, "content_hash": content_hash(event), "due_at_utc": "private time"}
    cached = {"status": "cached", "observed_at": 123, "freshness": "stale", "record": {"text": json.dumps(record)}}
    monkeypatch.setattr(assignment_bundle, "read", lambda *a, **k: cached)
    assignment = {"id": 7, "course_id": 3}
    result = assignment_bundle._cached_deadline("1", assignment, {"events": [event]}, local_content=False)
    assert result["status"] == "last_verified_due" and result["freshness"] == "stale"
    assert "private" not in json.dumps(result)
    assert assignment_bundle._cached_deadline("1", assignment, {"events": [{**event, "time": 1001}]}, local_content=True)["status"] == "snapshot_mismatch"
    assert "record" not in assignment_bundle._cached_deadline("1", assignment, {"events": []}, local_content=True)


def test_deadline_cache_status_reports_mismatch_without_implying_deletion(monkeypatch, tmp_path):
    from mmu_agent.academic_changes import content_hash
    monkeypatch.setattr(assignment_bundle, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(assignment_bundle, "load_pin", lambda: "1")
    monkeypatch.setattr(assignment_bundle.time, "time", lambda: 10000)
    monkeypatch.setattr(assignment_bundle, "_private_directory", lambda **_: tmp_path)
    event = {"id": 9, "course_id": 3, "name": "private", "time": 1000}
    snapshot = {"assignments": [{"id": 7, "course_id": 3}, {"id": 8, "course_id": 3}], "events": [event]}
    monkeypatch.setattr(assignment_bundle, "_read_snapshot", lambda _: snapshot)
    monkeypatch.setattr(assignment_bundle, "snapshot_status", lambda *_: {"freshness": "fresh_snapshot"})
    def entry(ident, stamp, event_hash):
        record = {"source_id": "moodle:calendar:event:9", "source_assignment_id": f"moodle:assign:cm:{ident}",
                  "source_url_scope": "verified_assignment", "deadline_status": "confirmed_due",
                  "source_url": f"https://ebwise.mmu.edu.my/mod/assign/view.php?id={ident}",
                  "source_verified_at": stamp, "source_timestamp": 1000, "content_hash": event_hash}
        return {"observed_at": stamp, "text": json.dumps(record)}
    entries = {"7": entry(7, 9999, content_hash(event)), "8": entry(8, 9998, "0" * 64),
               "9": entry(9, 5000, content_hash(event))}
    monkeypatch.setattr(assignment_bundle, "_load", lambda *a, **k: entries)
    result = assignment_bundle.deadline_cache_status()
    assert result["counts"] == {"matched_fresh": 1, "snapshot_mismatch": 1, "assignment_not_observed": 1}
    assert result["complete"] is False and "records" not in result and "private" not in json.dumps(result)
    assert len(assignment_bundle.deadline_cache_status(local_content=True)["records"]) == 3
