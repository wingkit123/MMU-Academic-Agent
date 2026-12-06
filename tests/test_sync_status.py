import json

from mmu_agent import sync_status


def test_periodic_status_uses_bounded_redacted_log_tail_and_ignores_partial_entry(tmp_path, monkeypatch):
    log = tmp_path / "periodic.log"
    entries = [
        {"status": "ok", "last_successful_sync": 91, "ignored": "private value"},
        {"status": "rate_limited", "logged_at": 95, "next_check_seconds": 60,
         "transport": {"stage": "moodle_ajax", "http_status": 429, "raw_body": "private value"}},
    ]
    body = "".join(json.dumps(entry) + "\n" for entry in entries)
    partial = '{"status":"auth_required"}'
    log.write_bytes(("x" * 300 + "\n" + body + partial).encode())
    monkeypatch.setattr(sync_status, "_LOG_TAIL_BYTES", len(body + partial) + 10)
    assert sync_status._log_status(log, 100) == {
        "state": "readable",
        "latest": {"status": "rate_limited", "logged_at": 95, "next_check_seconds": 60,
                   "transport": {"stage": "moodle_ajax", "http_status": 429}},
        "last_successful_sync": 91,
    }


def test_content_receipt_is_reported_separately_from_snapshot_success(tmp_path):
    log = tmp_path / "periodic.log"
    entries = [
        {"status": "ok", "last_successful_sync": 91},
        {"status": "content_refresh", "outcome": "ok", "attempted": 2,
         "logged_at": 95, "snapshot_sync": 91, "raw": "private"},
    ]
    log.write_text("".join(json.dumps(entry) + "\n" for entry in entries), encoding="utf-8")
    result = sync_status._log_status(log, 100)
    assert result["latest"] == {"status": "ok"}
    assert result["last_successful_sync"] == 91
    assert result["latest_content_refresh"] == {"outcome": "ok", "attempted": 2, "logged_at": 95, "snapshot_sync": 91}


def test_calendar_receipt_does_not_replace_snapshot_or_leak_log_fields(tmp_path):
    log = tmp_path / "periodic.log"
    entries = [{"status": "ok", "last_successful_sync": 91},
               {"status": "calendar_intro_refresh", "outcome": "checked", "logged_at": 96,
                "snapshot_sync": 91, "body": "private"}]
    log.write_text("".join(json.dumps(item) + "\n" for item in entries), encoding="utf-8")
    result = sync_status._log_status(log, 100)
    assert result["last_successful_sync"] == 91
    assert result["latest_calendar_intro_refresh"] == {"outcome": "checked", "logged_at": 96, "snapshot_sync": 91}
    assert "private" not in str(result)


def test_open_content_receipt_is_independent_and_redacted(tmp_path):
    log = tmp_path / "periodic.log"
    entries = [{"status": "ok", "last_successful_sync": 91},
               {"status": "open_content_refresh", "outcome": "ok", "logged_at": 96,
                "attempted": 3, "body": "private"}]
    log.write_text("".join(json.dumps(item) + "\n" for item in entries), encoding="utf-8")
    result = sync_status._log_status(log, 100)
    assert result["last_successful_sync"] == 91
    assert result["latest_open_content_refresh"] == {"outcome": "ok", "logged_at": 96, "attempted": 3}
    assert "private" not in str(result)


def test_deadline_refresh_receipt_does_not_replace_metadata_success(tmp_path):
    log = tmp_path / "periodic.log"
    entries = [{"status": "ok", "last_successful_sync": 91},
               {"status": "deadline_cache_refresh", "outcome": "checked", "logged_at": 96,
                "snapshot_sync": 91, "private": "do not emit"}]
    log.write_text("".join(json.dumps(item) + "\n" for item in entries), encoding="utf-8")
    result = sync_status._log_status(log, 100)
    assert result["last_successful_sync"] == 91
    assert result["latest_deadline_cache_refresh"] == {"outcome": "checked", "logged_at": 96, "snapshot_sync": 91}
    assert "private" not in str(result)


def test_deadline_cache_error_does_not_hide_metadata_status(monkeypatch, tmp_path):
    from mmu_agent import assignment_bundle
    monkeypatch.setattr(sync_status, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(sync_status, "runtime_dir", lambda **_: tmp_path)
    monkeypatch.setattr(sync_status, "_private_directory", lambda **_: tmp_path)
    monkeypatch.setattr(sync_status, "_lock_state", lambda _: "free")
    monkeypatch.setattr(sync_status, "_log_status", lambda *a: {"last_successful_sync": 91})
    monkeypatch.setattr(sync_status, "_blocked_status", lambda **_: None)
    class Backend:
        def call(self, _):
            return {"snapshot_status": {"last_successful_sync": 91, "last_attempt": 91, "last_error": None,
                    "paused": False, "freshness": "fresh_snapshot", "auth_status": "last_sync_verified", "age_seconds": 0}}
    monkeypatch.setattr(sync_status, "SnapshotBackend", Backend)
    monkeypatch.setattr(assignment_bundle, "deadline_cache_status", lambda: (_ for _ in ()).throw(ValueError("private")))
    result = sync_status.status()
    assert result["snapshot_matches_periodic_success"] is True
    assert result["deadline_cache"] == {"status": "unavailable", "complete": False}
    assert "private" not in str(result)
