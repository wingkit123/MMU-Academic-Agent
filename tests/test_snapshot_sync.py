import time

import pytest

from mmu_agent import snapshot_store, snapshot_sync
from mmu_agent import snapshot_backend as local_backend
from mmu_agent.client import MoodleError
from mmu_agent.snapshot_codec import empty_snapshot


def _store_under(monkeypatch, tmp_path):
    from types import SimpleNamespace

    monkeypatch.setattr(snapshot_store, "shell", SimpleNamespace(SHGetFolderPath=lambda *args: str(tmp_path)))
    monkeypatch.setattr(snapshot_sync, "load_pin", lambda: "42")
    monkeypatch.setenv("MMU_BACKEND", "ego")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("MMU_EGO_TARGET", "dedicated")


@pytest.mark.parametrize("include_lastid", [True, False])
def test_calendar_pagination_uses_last_event_not_largest_id(monkeypatch, include_lastid):
    monkeypatch.setattr(snapshot_sync, "EVENT_PAGE_SIZE", 2)
    events = [{"id": ident, "name": "Synthetic event", "timesort": 1000 + n, "course": {"id": 1}}
              for n, ident in enumerate([900, 100, 80, 60, 50])]
    cursors = []

    class TimeOrderedBackend:
        def call(self, function, params, *, refresh=True):
            cursor = params["aftereventid"]
            cursors.append(cursor)
            start = 0 if cursor == 0 else next(i + 1 for i, item in enumerate(events) if item["id"] == cursor)
            page = events[start:start + 2]
            result = {"events": page}
            if include_lastid and page:
                result["lastid"] = page[-1]["id"]
            return result

    records, limited = snapshot_sync._events(TimeOrderedBackend(), 1000, 2000)
    assert [item["id"] for item in records] == [900, 100, 80, 60, 50]
    assert cursors == [0, 100, 60]
    assert limited is False


@pytest.mark.parametrize("fault", ["repeated_page", "wrong_lastid"])
def test_calendar_pagination_rejects_ambiguous_progress(monkeypatch, fault):
    monkeypatch.setattr(snapshot_sync, "EVENT_PAGE_SIZE", 2)
    page = [{"id": ident, "name": "Synthetic event", "timesort": 1000 + n, "course": {"id": 1}}
            for n, ident in enumerate([2, 1])]

    class FaultyBackend:
        def call(self, function, params, *, refresh=True):
            return {"events": page, "lastid": 2 if fault == "wrong_lastid" else 1}

    with pytest.raises(MoodleError) as error:
        snapshot_sync._events(FaultyBackend(), 1000, 2000)
    assert error.value.code == "invalid_response"


def test_refresh_commits_validated_local_snapshot_and_reports_partial_coverage(monkeypatch, tmp_path):
    _store_under(monkeypatch, tmp_path)

    class SyntheticEgo:
        def call(self, function, params=None, *, refresh=True):
            if function == "core_webservice_get_site_info":
                return {"session_hint": True}
            if function == "core_course_get_enrolled_courses_by_timeline_classification":
                return {"courses": [{"id": 101, "fullname": "Synthetic course"}], "nextoffset": 1}
            if function == "core_calendar_get_action_events_by_timesort":
                return {"events": [{"id": 7, "name": "Synthetic deadline", "timesort": 1_700_086_400, "course": {"id": 101}}], "lastid": 7}
            if function == "core_courseformat_get_state":
                return {"assignments": [{"id": 12, "name": "Synthetic assignment", "module": "assign", "sectionnumber": 1}], "materials": [{"id": 13, "name": "Synthetic resource", "module": "resource", "sectionnumber": 1}], "complete": False, "coverage": "visible_course_module_metadata_only"}
            raise AssertionError(function)

    result = snapshot_sync.refresh_snapshot(backend=SyntheticEgo(), now=1_700_000_000)
    data = snapshot_store._read_snapshot("42")

    assert result["status"] == "ok"
    assert result["counts"] == {"courses": 1, "events": 1, "assignments": 1, "materials": 1}
    assert result["complete"] is False
    assert data["courses"] == [{"id": 101, "name": "Synthetic course"}]
    assert data["events"] == [{"id": 7, "name": "Synthetic deadline", "time": 1_700_086_400, "course_id": 101}]
    assert data["assignments"][0]["course_id"] == 101
    assert data["materials"][0]["module"] == "resource"


def test_refresh_control_or_account_failure_keeps_last_success_and_records_error(monkeypatch, tmp_path):
    _store_under(monkeypatch, tmp_path)
    now = int(time.time())
    old = empty_snapshot("42", attempted_at=now - 300)
    old.update(synced_at=now - 300, last_error=None, courses=[{"id": 1, "name": "Prior synthetic course"}],
               coverage={"courses": "moodle_timeline_all_exhausted", "events": "moodle_action_events_window_only", "assignments": "visible_course_module_metadata_only", "materials": "visible_course_module_metadata_only", "announcements": "unsupported", "documents": "not_downloaded"},
               window={"from": now - 300, "to": now + 86400})
    snapshot_store._write_snapshot(old, "42")

    class ChangedSession:
        def call(self, function, params=None, *, refresh=True):
            if function == "core_webservice_get_site_info":
                return {"session_hint": True}
            if function == "core_course_get_enrolled_courses_by_timeline_classification":
                return {"courses": [{"id": 101, "fullname": "Uncommitted synthetic course"}], "nextoffset": 1}
            raise MoodleError("session_changed", "Synthetic session transition.")

    with pytest.raises(MoodleError) as error:
        snapshot_sync.refresh_snapshot(backend=ChangedSession(), now=now)

    assert error.value.code == "session_changed"
    data = snapshot_store._read_snapshot("42")
    assert data["courses"] == old["courses"]
    assert data["synced_at"] == old["synced_at"]
    assert data["last_attempt"] == now
    assert data["last_error"] == "session_changed"


def test_first_failed_refresh_records_unavailable_status_without_fabricating_empty_results(monkeypatch, tmp_path):
    _store_under(monkeypatch, tmp_path)

    class ExpiredEgo:
        def call(self, function, params=None, *, refresh=True):
            raise MoodleError("login_required", "Synthetic expiry.")

    with pytest.raises(MoodleError) as error:
        snapshot_sync.refresh_snapshot(backend=ExpiredEgo())

    assert error.value.code == "login_required"
    monkeypatch.setenv("MMU_BACKEND", "snapshot")
    monkeypatch.setattr(local_backend, "load_pin", lambda: "42")
    status = local_backend.SnapshotBackend().call("core_webservice_get_site_info")["snapshot_status"]
    assert status["freshness"] == "unavailable"
    assert status["last_error"] == "login_required"
    assert status["auth_status"] == "auth_required"
    with pytest.raises(MoodleError) as error:
        local_backend.SnapshotBackend().call("core_course_get_enrolled_courses_by_timeline_classification", {"classification": "all", "offset": 0, "limit": 25})
    assert error.value.code == "snapshot_unavailable"


def test_second_refresh_returns_busy_without_acquisition(monkeypatch, tmp_path):
    _store_under(monkeypatch, tmp_path)
    monkeypatch.setattr(snapshot_sync, "_refresh_snapshot", lambda **kwargs: pytest.fail("overlapping refresh reached acquisition"))

    with snapshot_store._acquisition_lock():
        with pytest.raises(MoodleError) as error:
            snapshot_sync.refresh_snapshot()

    assert error.value.code == "sync_busy"
    assert not (tmp_path / "MMU-Academic-Agent" / "snapshots" / "snapshot.bin").exists()


def test_periodic_sync_waits_for_explicit_handoff_and_deduplicates_auth_state(monkeypatch, tmp_path):
    _store_under(monkeypatch, tmp_path)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    seen = []
    delays = []
    calls = []
    now = int(time.time())

    def refresh():
        calls.append(True)
        if len(calls) == 1:
            snapshot_store._record_sync_failure("42", "login_required", now)
            from mmu_agent.ego_runtime import hold_dedicated_space
            hold_dedicated_space()
            raise MoodleError("login_required", "Synthetic expiry.")
        return {"last_successful_sync": now}

    def sleep(delay):
        delays.append(delay)
        if len(delays) == 3:
            from mmu_agent.ego_runtime import clear_dedicated_space_review
            clear_dedicated_space_review()
        elif len(delays) == 4:
            raise KeyboardInterrupt

    monkeypatch.setattr(snapshot_sync, "refresh_snapshot", refresh)
    with pytest.raises(KeyboardInterrupt):
        snapshot_sync._periodic_sync(1800, publish=seen.append, sleep=sleep)

    assert seen == [{"status": "auth_required"}, {"status": "ok", "last_successful_sync": now}]
    assert delays == [15, 15, 15, 1800]
    assert len(calls) == 2


def test_periodic_rate_limit_backoff_returns_to_configured_interval(monkeypatch):
    seen = []
    logged = []
    delays = []
    monkeypatch.setattr(snapshot_sync, "_blocked_status", lambda: None)

    def refresh():
        raise MoodleError("rate_limited", "Synthetic rate limit.",
                          transport={"stage": "moodle_ajax", "http_status": 429, "extra": "ignored"})

    def sleep(delay):
        delays.append(delay)
        if len(delays) == 3:
            raise KeyboardInterrupt

    monkeypatch.setattr(snapshot_sync, "refresh_snapshot", refresh)
    with pytest.raises(KeyboardInterrupt):
        snapshot_sync._periodic_sync(1800, publish=seen.append, sleep=sleep, log=logged.append)

    assert seen == [{"status": "rate_limited"}]
    assert all(entry["transport"] == {"stage": "moodle_ajax", "http_status": 429} for entry in logged)
    assert delays == [60, 120, 1800]
    assert [(entry["status"], entry["attempted"], entry["next_check_seconds"]) for entry in logged] == [
        ("rate_limited", True, 60), ("rate_limited", True, 120), ("rate_limited", True, 1800),
    ]
