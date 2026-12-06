from contextlib import nullcontext
from unittest.mock import Mock

import pytest

from mmu_agent import content_probe
from mmu_agent.content_probe import parse_description


def test_assignment_description_preserves_mixed_text_lists_and_table():
    pytest.importorskip("scrapling")
    pytest.importorskip("markdownify")
    result = parse_description(
        "<div>Lead<p>Before <b>bold</b> after.</p><ul><li>Outer<ul><li>Inner</li></ul></li></ul>"
        "<table><tr><th>Criterion</th></tr><tr><td>Scoring</td></tr></table>Tail</div>"
    )
    fragments = ["Lead", "Before **bold** after.", "Outer", "Inner", "| Criterion |", "| Scoring |", "Tail"]
    positions = [result.index(fragment) for fragment in fragments]
    assert positions == sorted(positions)


def test_card_tracks_only_uncapped_attachment_observations(monkeypatch):
    monkeypatch.setattr(content_probe, "_require_sync_opt_in", lambda: None)
    monkeypatch.setattr(content_probe, "_acquisition_lock", nullcontext)
    monkeypatch.setattr(content_probe, "load_pin", lambda: "42")
    monkeypatch.setattr(content_probe, "_read_snapshot", lambda _: {
        "paused": False, "assignments": [{"id": 9, "course_id": 7}],
    })
    monkeypatch.setattr(content_probe, "snapshot_status", lambda *_: {"freshness": "fresh_snapshot"})
    monkeypatch.setattr(content_probe, "_courses", lambda _: ([{"id": 7}], False))
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no")
    track = Mock(return_value={"assign-card-files:9": "confirmed_changed"})
    monkeypatch.setattr(content_probe, "track_observations", track)
    backend = Mock()
    monkeypatch.setattr(content_probe, "EgoBackend", lambda: backend)
    links = [{"source_url": f"https://local.example/{letter}", "label": letter} for letter in "ba"]
    card = {"status": "verified_course_card", "module_id": 9, "file_links": links}

    backend.call.return_value = card.copy()
    receipt = content_probe.probe(assignment_id=9, track_changes=True)
    assert receipt["content_changes"] == {"description": "not_observed", "attachment_links": "observed_set_changed"}
    assert track.call_args.args == ("42", {"assign-card-files:9": list(reversed(links))})
    assert "file_links" not in receipt

    track.reset_mock()
    backend.call.return_value = {**card, "attachment_link_limit_reached": True}
    receipt = content_probe.probe(assignment_id=9, track_changes=True)
    assert receipt["content_changes"]["attachment_links"] == "observation_incomplete"
    track.assert_not_called()
