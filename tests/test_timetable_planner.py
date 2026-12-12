import asyncio
import itertools
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from mmu_agent import offered_classes as offered, server
from mmu_agent.timetable_planner import render_html, solve


def row(course="A", code="L1", start="09:00", end="10:00", day="MON", component="Lecture", **extra):
    return dict(course=course, section=code, day=day, start=start, end=end, component=component, **extra)


def codes(plan):
    return {s["section"] for s in plan["sections"]}


def test_overlap_and_touching():
    assert solve([row(), row("B", start="10:00", end="11:00")])["status"] == "ok"
    result = solve([row(), row("B", start="09:59", end="11:00")])
    assert not result["schedules"] and "A lecture / B lecture" in result["conflicts"][0]


def test_multislot_links_and_pins():
    rows = [row(linked={"Tutorial": ["T1"]}), row(code="L2"),
            row(code="T1", component="Tutorial", day="Tue"),
            row(code="T2", component="Tutorial", day="Wed"),
            row(code="P", component="Lab", day="Thu"), row(code="P", component="Lab", day="Fri")]
    assert len(solve(rows)["schedules"]) == 3
    assert codes(solve(rows, {"required": ["L1"]})["schedules"][0]) == {"L1", "T1", "P"}
    assert codes(solve(rows, {"excluded": ["A:T1"]})["schedules"][0]) == {"L2", "T2", "P"}
    assert "day off" in solve(rows, {"day_off": "FRI"})["conflicts"][0]
    assert not solve(rows, {"required": ["L1", "L2"]})["schedules"]
    assert not solve(rows, {"courses": ["A", "B"]})["schedules"]


def test_filters_preserve_required_component():
    rows = [row(), row(code="T", component="Tutorial", start="11:00", end="13:00", seats_open=0)]
    assert "full" in solve(rows)["conflicts"][0]
    assert solve(rows, {"include_full": True})["schedules"]
    assert not solve(rows, {"include_full": True, "no_late_after": "12:30"})["schedules"]
    assert not solve(rows, {"no_early_before": "09:30"})["schedules"]


def test_scoring():
    rows = [row(room="A"), row("B", "other-day", day="Tue"), row("B", "early", "08:00", "09:00"),
            row("B", "gap", "11:00", "12:00"), row("B", "move", "10:00", "11:00", room="B"),
            row("B", "ideal", "10:00", "11:00", room="A")]
    plans = solve(rows)["schedules"]
    assert [p["penalty"] for p in plans] == [180, 215, 230, 240, 360]
    assert plans[1]["venue_changes"] == 1 and plans[3]["gap_minutes"] == 60
    assert "OTHER-DAY" in codes(plans[-1])
    assert "PM" in codes(solve([row(), row(code="PM", start="15:00", end="16:00")],
                                {"weights": {"afternoon": 25}})["schedules"][0])


def test_top_k_matches_exhaustive():
    groups = [[row(str(i), str(n), start=540 + n*30, end=600 + n*30, day=day)
               for n, day in enumerate(("MON", "TUE", "MON", "WED"))] for i in range(3)]
    penalties = []
    for option in itertools.product(*groups):
        slots = [s["slots"][0] for s in offered.normalize(list(option))]
        if any(offered.clash(a, b) for a, b in itertools.combinations(slots, 2)):
            continue
        penalties.append(180 * len({s["day"] for s in slots}))
    actual = solve(sum(groups, []), {"top": 7})["schedules"]
    assert [p["penalty"] for p in actual] == sorted(penalties)[:7]


TABLE = [["Course Code", "Type", "Section", "Days & Times", "Room", "Instructor", "Status"],
         ["MESF6223", "Lec", "TC1L", "Mo 9:00AM - 11:00AM", "AR1", "A Teacher", "Open"]]


def test_import_formats_and_search(tmp_path):
    table = "<table>" + "".join("<tr><td>" + "</td><td>".join(r) + "</td></tr>" for r in TABLE) + "</table>"
    html = "<h1>Class Search Results</h1>" + table
    sections = offered.parse_html(html)
    assert sections[0]["slots"][0]["start_min"] == 540
    for name, content in [("a.csv", "\n".join(",".join(r) for r in TABLE)),
                          ("a.json", json.dumps({"sections": sections})),
                          ("a.txt", "MESF6223 Lecture TC1L Monday 09:00-11:00 AR1 A Teacher Open")]:
        path = tmp_path / name
        path.write_text(content, encoding="utf-8")
        assert offered.import_file(path) == sections
    with pytest.raises(ValueError, match="class_search_required"):
        offered.parse_html(table)
    with pytest.raises(ValueError, match="clic_session_expired"):
        offered.parse_html("Your session has expired" + html)


def test_cache_roundtrip_and_capture_failures(monkeypatch):
    monkeypatch.setattr(offered, "_account", lambda: "42")
    monkeypatch.setattr(offered, "node_executable", lambda: "fake")
    result = dict(status="ok", tables=[TABLE])
    monkeypatch.setattr(offered.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout=json.dumps(result)))
    cached = offered.capture()
    assert offered.cached() == cached
    for code in ("ambiguous_page", "cdp_unavailable", "clic_session_expired", "class_search_required"):
        result["status"] = code
        with pytest.raises(offered.MoodleError) as exc:
            offered.capture()
        assert exc.value.code == code and offered.cached() == cached
    monkeypatch.setattr(offered, "_account", lambda: "43")
    with pytest.raises(ValueError):
        offered.cached()


def test_html_and_mcp(monkeypatch):
    monkeypatch.setenv("MMU_BACKEND", "mock")
    rows = [row("<b>A", "<bad>", lecturer="<script>1</script>", room="<script>2</script>")]
    result = server.plan_timetable(rows)
    html = render_html(result)
    assert "&lt;script&gt;1" in html and "&lt;script&gt;2" in html and "<script>" not in html
    assert "&lt;B&gt;A" in html and "&lt;BAD&gt;" in html and 'class="grid"' in html
    assert server.plan_timetable()["error"]["code"] == "snapshot_output_not_authorized"
    tools = asyncio.run(server.mcp.list_tools())
    assert next(t for t in tools if t.name == "plan_timetable").annotations.readOnlyHint
    js = Path(offered.__file__).with_suffix(".mjs").read_text(encoding="utf-8")
    assert "allowBlank: false" in js and all(x not in js for x in (".click(", ".goto(", ".fill(", ".submit("))


def test_pin_and_pause_before_capture(monkeypatch):
    monkeypatch.setattr(offered, "_require_local_opt_in", lambda: None)
    monkeypatch.setattr(offered, "load_pin", lambda: "42")
    monkeypatch.setattr(offered, "_read_snapshot", lambda pin: {"account_id": "43", "synced_at": 1})
    with pytest.raises(ValueError, match="account_mismatch"):
        offered.capture()
    monkeypatch.setattr(offered, "_read_snapshot", lambda pin: {"account_id": "42", "synced_at": 1, "paused": True})
    with pytest.raises(ValueError, match="snapshot_unavailable"):
        offered.capture()
