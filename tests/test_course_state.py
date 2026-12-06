import json
import pytest
from mmu_agent.course_state import parse_course_state


def fixture():
    return {"course":{"id":42,"statekey":"secret"}, "cm":[
        {"id":1,"name":"Synthetic assignment","module":"assign","sectionnumber":2,"visible":True,"uservisible":True,"url":"https://example.test/?token=secret"},
        {"id":2,"name":"Synthetic notes","module":"resource","sectionnumber":2,"visible":True,"uservisible":True},
        {"id":3,"name":"Hidden","module":"resource","sectionnumber":2,"visible":False,"uservisible":True},
        {"id":4,"name":"Not accessible","module":"assign","sectionnumber":2,"visible":True,"uservisible":False},
        {"id":5,"name":"Other","module":"forum","sectionnumber":2,"visible":True,"uservisible":True},
    ]}


def test_extracts_only_visible_minimal_metadata():
    result = parse_course_state(json.dumps(fixture()), 42)
    assert [x["id"] for x in result["assignments"]] == [1]
    assert [x["id"] for x in result["materials"]] == [2]
    assert result["complete"] is False
    assert "secret" not in json.dumps(result)
    assert "url" not in json.dumps(result)


@pytest.mark.parametrize("raw,course", [("{}",42), ("not-json",42), (json.dumps(fixture()),43), (json.dumps({"course":{"id":42},"cm":{}}),42)])
def test_invalid_state_rejected(raw, course):
    with pytest.raises(ValueError): parse_course_state(raw, course)


def test_duplicate_visible_modules_rejected():
    data = fixture(); data["cm"].append(data["cm"][0])
    with pytest.raises(ValueError, match="Duplicate"): parse_course_state(json.dumps(data), 42)


def test_invalid_types_fail_closed():
    data = fixture(); data["cm"][0]["module"] = []
    with pytest.raises(ValueError): parse_course_state(json.dumps(data), 42)
    data = {"course":{"id":True}, "cm":[]}
    with pytest.raises(ValueError): parse_course_state(json.dumps(data), 1)


def test_canonical_string_course_id_is_accepted():
    data = fixture(); data["course"]["id"] = "42"
    assert parse_course_state(json.dumps(data), 42)["assignments"][0]["id"] == 1


def test_noncanonical_numeric_string_course_id_rejected():
    data = fixture(); data["course"]["id"] = "042"
    with pytest.raises(ValueError, match="identity"): parse_course_state(json.dumps(data), 42)


def test_missing_visibility_fails_instead_of_claiming_no_modules():
    data = fixture(); del data["cm"][0]["uservisible"]
    with pytest.raises(ValueError, match="visibility"): parse_course_state(json.dumps(data), 42)
