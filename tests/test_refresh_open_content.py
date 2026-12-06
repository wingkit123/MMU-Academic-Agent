from mmu_agent import refresh_open_content as module


def test_refreshes_only_cached_sources_of_the_open_assignment(monkeypatch):
    monkeypatch.setattr(module, "_require_sync_opt_in", lambda: None)
    monkeypatch.setattr(module, "_blocked_status", lambda: None)
    monkeypatch.setattr(module, "load_pin", lambda: "1")
    calls = []
    def rendered(**kwargs):
        calls.append(("rendered", kwargs))
        if not kwargs.get("assignment_id"):
            return {"status": "assignment_page", "record": {"source_id": "moodle:assign:cm:7"}}
        assert kwargs["assignment_id"] == 7 and kwargs["cache_content"]
        return {"status": "assignment_page", "cache_status": "saved", "content_changes": {"description": "unchanged"}}
    def attachment(ident, **kwargs):
        calls.append(("attachment", kwargs))
        assert ident == 7 and kwargs["other_text"] and kwargs["cache_content"]
        return {"status": "parsed", "cache_status": "saved", "content_change": "unchanged"}
    monkeypatch.setattr(module, "capture_rendered", rendered)
    monkeypatch.setattr(module, "capture_attachment", attachment)
    monkeypatch.setattr(module, "read", lambda pin, ident, *, kind: {"status": "not_cached" if kind == "pdf" else "cached"})
    result = module.refresh()
    assert result == {"status": "ok", "coverage": "partial", "attempted": 2,
                      "sources": {"description": "refreshed", "text": "refreshed"}}
    assert len(calls) == 3


def test_stops_at_control_gate_or_failed_source(monkeypatch):
    monkeypatch.setattr(module, "_require_sync_opt_in", lambda: None)
    gates = iter([None, "handoff_required"])
    monkeypatch.setattr(module, "_blocked_status", lambda: next(gates))
    monkeypatch.setattr(module, "load_pin", lambda: "1")
    monkeypatch.setattr(module, "capture_rendered", lambda **_: {"status": "assignment_page", "record": {"source_id": "moodle:assign:cm:7"}})
    monkeypatch.setattr(module, "read", lambda *a, **k: {"status": "cached"})
    monkeypatch.setattr(module, "capture_attachment", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not fetch")))
    result = module.refresh()
    assert result["status"] == "handoff_required" and result["attempted"] == 0


def test_periodic_open_refresh_is_opt_in_and_log_is_redacted(monkeypatch):
    from mmu_agent import snapshot_sync
    import pytest
    monkeypatch.setattr(snapshot_sync, "_blocked_status", lambda: None)
    monkeypatch.setattr(snapshot_sync, "refresh_snapshot", lambda: {"last_successful_sync": 123})
    calls, logged = [], []
    monkeypatch.setattr(module, "refresh", lambda: calls.append(True) or {
        "status": "ok", "coverage": "partial", "attempted": 1, "sources": {"description": "refreshed"}, "private": "must not log"})
    def stop(_):
        raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        snapshot_sync._periodic_sync(1800, publish=lambda _: None, sleep=stop, log=logged.append)
    assert calls == []
    with pytest.raises(KeyboardInterrupt):
        snapshot_sync._periodic_sync(1800, publish=lambda _: None, sleep=stop, log=logged.append, track_open_content=True)
    assert calls == [True]
    entry = logged[-1]
    assert entry["status"] == "open_content_refresh" and entry["outcome"] == "ok" and entry["attempted"] == 1
    assert "private" not in str(entry)
