from mmu_agent import academic_coverage


def test_coverage_deduplicates_sources_and_never_claims_completeness(monkeypatch, tmp_path):
    monkeypatch.setattr(academic_coverage, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(academic_coverage, "load_pin", lambda: "1")
    monkeypatch.setattr(academic_coverage, "_private_directory", lambda **_: tmp_path)
    monkeypatch.setattr(academic_coverage.time, "time", lambda: 10000)
    snapshot = {"synced_at": 9990, "assignments": [{"id": 1}, {"id": 2}, {"id": 3}, {"id": 4}]}
    monkeypatch.setattr(academic_coverage, "_read_snapshot", lambda _: snapshot)
    monkeypatch.setattr(academic_coverage, "snapshot_status", lambda *_: {"freshness": "fresh_snapshot"})
    monkeypatch.setattr(academic_coverage, "load_fingerprints", lambda *a: {
        "assign-card:1": {"observed_at": 9999}, "assign-calendar:1": {"observed_at": 5000},
        "assign-page:999": {"observed_at": 9999}, "assign-rubric:3": {"observed_at": 9999}})
    monkeypatch.setattr(academic_coverage, "load_cache", lambda *a, kind: {
        "2": {"observed_at": 9999}} if kind == "pdf" else {})
    result = academic_coverage.coverage()
    assert result["assignment_count"] == 4 and result["assignments_with_any_observation"] == 3
    assert result["assignments_without_observed_source"] == 1 and result["complete"] is False
    assert result["sources"]["assign-calendar"] == {"observed": 1, "stale": 1}
    assert result["sources"]["assign-page"]["observed"] == 0
    assert result["sources"]["assign-rubric"]["observed"] == 1
    assert result["sources"]["cached-pdf"]["observed"] == 1
