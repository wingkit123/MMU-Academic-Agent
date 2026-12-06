from contextlib import nullcontext

from mmu_agent import forum_catalog


def test_forum_catalog_limits_courses_and_defaults_to_counts(monkeypatch):
    monkeypatch.setattr(forum_catalog, "_require_sync_opt_in", lambda: None)
    monkeypatch.setattr(forum_catalog, "_acquisition_lock", nullcontext)
    monkeypatch.setattr(forum_catalog, "load_pin", lambda: "42")
    monkeypatch.setattr(forum_catalog, "_read_snapshot", lambda _: {
        "paused": False, "synced_at": 123, "courses": [{"id": i} for i in (1, 2, 3, 4, 5)]})
    monkeypatch.setattr(forum_catalog, "snapshot_status", lambda *_: {"freshness": "fresh_snapshot"})
    monkeypatch.setattr(forum_catalog, "_courses", lambda _: ([{"id": i} for i in (1, 3, 4, 5)], True))
    calls = []
    class Backend:
        def call(self, function, params, **kwargs):
            calls.append(params["courseid"])
            assert kwargs == {"refresh": True, "_forum_metadata": True}
            return {"forums": [{"id": 10 + params["courseid"], "name": "Private forum"}],
                    "complete": False, "coverage": "visible_forum_metadata_only"}
    monkeypatch.setattr(forum_catalog, "EgoBackend", Backend)
    result = forum_catalog.catalog()
    assert calls == [1, 3, 4]
    assert result == {"status": "ok", "courses_checked": 3, "forums_observed": 3,
                      "coverage": "visible_forum_metadata_only", "complete": False,
                      "course_offset": 0, "eligible_courses_observed": 4, "next_course_offset": 3,
                      "enrollment_exhausted": True, "snapshot_synced_at": 123}
    calls.clear()
    second = forum_catalog.catalog(course_offset=3)
    assert calls == [5] and second["next_course_offset"] is None and second["courses_checked"] == 1
    calls.clear()
    assert forum_catalog.catalog(course_id=2) == {"status": "course_enrollment_not_observed"}
    assert calls == []
    result = forum_catalog.catalog(course_id=4, local_content=True)
    assert calls == [4] and result["records"][0]["module_id"] == 14
    filtered = forum_catalog.catalog(course_id=4, local_content=True, announcement_candidates=True)
    assert filtered["forums_observed"] == 1 and filtered["name_candidates"] == 0
    assert filtered["candidate_basis"] == "name_only" and filtered["records"] == []


def test_name_filter_is_only_a_candidate_heuristic():
    matches = forum_catalog._ANNOUNCEMENT_NAME
    assert matches.search("Course Announcements")
    assert matches.search("NEWS and notices")
    assert not matches.search("Homework Discussion")
    assert not matches.search("Renewspapers")
