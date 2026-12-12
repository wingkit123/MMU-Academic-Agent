import json
from types import SimpleNamespace

import pytest

from mmu_agent import offered_classes as offered
from mmu_agent.timetable_planner import plan_payload, solve, render_html


def item(code="L1", **kwargs):
    return {"course": "AA1234", "component": "Lecture", "day": "MON",
            "section": code, "start": "09:00", "end": "10:00"} | kwargs


def batch(code="AA1234", section="TC1", time="Mo 09:00-10:00", seats="Open"):
    table = [["Course", "Component", "Section", "Days & Times", "Status"],
             [code, "Lecture", section, time, seats]]
    return dict(course=code, status="ok", tables=[table], required=["lecture"])


@pytest.fixture
def catalog(monkeypatch):
    monkeypatch.setattr(offered, "_account", lambda: "42")

    def save(*groups, term="Dec", identity="student", source="search"):
        return offered.merge_catalog("42", dict(term=term, identity=identity, results=groups), source)
    return save


def test_alpha_missing_and_unknown():
    assert solve([item()])["completeness"] == "unverified"
    result = solve([item()], {"required_components": {"AA1234": ["lec", "tut", "lab"]}})
    assert result["status"] == "incomplete_data" and not result["schedules"]
    assert set(result["conflicts"]) == {"AA1234: missing lab", "AA1234: missing tutorial"}
    assert "Alpha" in render_html(result)
    assert solve([item(linked={"lab": ["L2"]})])["status"] == "incomplete_data"
    assert solve([item()], {"courses": ["AA1234", "BB1234"]})["status"] == "incomplete_data"


def test_component_header_and_text_links(catalog):
    group = batch()
    group["detail"] = "AA1234"
    group["tables"] = [[
        ["Component", "Section", "Days & Times", "Linked Sections", "Seats Available", "Required Components"],
        ["Lecture", "TC1", "Mo 10:00-11:00", "Tutorial: TT2", "4 of 30", "Lecture / Tutorial"],
        ["Tutorial", "TT1", "Tu 10:00-11:00", "", "Open", ""],
        ["Tutorial", "TT2", "We 10:00-11:00", "", "6", ""],
    ]]
    payload = catalog(group)
    assert payload["sections"][0]["slots"][0]["seats_open"] == 4
    result = plan_payload(payload, {})
    assert result["completeness"] == "declared_components_present"
    assert len(result["schedules"]) == 1
    assert {s["section"] for s in result["schedules"][0]["sections"]} == {"TC1", "TT2"}
    group["tables"][0] = group["tables"][0][:2]
    assert plan_payload(catalog(group), {})["status"] == "incomplete_data"


def test_cache_merge_replacement_and_isolation(catalog, monkeypatch):
    catalog(batch())
    catalog(batch("BB1234"))
    catalog(batch(section="TC2"))
    data = offered.cached()
    assert [s["section"] for s in data["sections"]] == ["TC2", "TC1"]
    assert set(data["coverage"]) == {"AA1234", "BB1234"}
    assert "identity" not in data
    with pytest.raises(ValueError, match="account_mismatch"):
        catalog(batch(), identity="different")
    assert offered.cached() == data
    catalog(batch("CC1234"), term="Jan")
    assert offered.cached("Dec") == data
    assert list(offered.cached()["coverage"]) == ["CC1234"]
    catalog(batch(), source="planner")
    assert list(offered.cached()["coverage"]) == ["AA1234"]
    monkeypatch.setattr(offered, "_account", lambda: "43")
    with pytest.raises(FileNotFoundError):
        offered.cached("Dec")


def test_catalog_incomplete_and_full(catalog):
    data = catalog(batch(time="TBA"), dict(course="BB1234", status="no_offering"))
    assert data["coverage"]["AA1234"]["status"] == "time_pending"
    result = plan_payload(data, {})
    assert result["status"] == "incomplete_data" and len(result["conflicts"]) == 2
    data = catalog(batch(seats="Closed"), source="planner")
    assert data["coverage"]["AA1234"]["status"] == "full"
    assert plan_payload(data, {})["status"] == "no_solution"
    assert plan_payload(data, {"include_full": True})["schedules"]
    with pytest.raises(ValueError, match="incomplete_page"):
        catalog(batch(section="TC3"), dict(course="BB1234", status="failed"))
    assert offered.cached() == data


def test_preference_cost_and_travel():
    a = item(lecturer="Ada", building="North")
    b = item("L2", lecturer="Bo", building="South")
    c = item(course="BB1234", building="South", start="10:05", end="11:00")
    result = solve([a, b, c], {"preferred_lecturers": ["Ada"], "preferred_buildings": ["North"]})
    first = result["schedules"][0]
    assert first["sections"][1]["section"] == "L1"
    assert sum(first["breakdown"].values()) == first["penalty"]
    assert len(solve([a,b,c], {"travel_buffer": 10})["schedules"]) == 1
    assert solve([a,b], {"avoid_lecturers": ["Ada"]})["schedules"][0]["sections"][0]["section"] == "L2"
    assert solve([a,c], {"travel_buffer": 5})["schedules"]
    assert not solve([a,c], {"travel_buffer": 6})["schedules"]
    with pytest.raises(ValueError):
        solve([a], {"travel_buffer": -1})


def test_search_stops_before_cache(catalog, monkeypatch):
    original = catalog(batch())
    monkeypatch.setattr(offered, "node_executable", lambda: "test")
    def run(*a, **kw):
        assert json.loads(kw["input"])["courses"] == ["AA1234"]
        return SimpleNamespace(stdout=json.dumps({"status": "incomplete_page"}))
    monkeypatch.setattr(offered.subprocess, "run", run)
    with pytest.raises(offered.MoodleError):
        offered.search(courses="AA1234", term="Dec")
    assert offered.cached() == original
    for bad in ["", "not a course", "AA1234,@@", "AA1234,"]:
        with pytest.raises(ValueError):
            offered.search(courses=bad, term="Dec")
