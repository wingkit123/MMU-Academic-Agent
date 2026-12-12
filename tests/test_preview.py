import json
from pathlib import Path
import struct


def test_preview_manifest_and_poster():
    root = Path(__file__).resolve().parents[1]
    source = root / "scripts/preview-video"
    data = json.loads((source / "storyboard.json").read_text(encoding="utf-8"))
    assert (data["width"], data["height"], data["fps"]) == (1920, 1080, 30)
    scenes = data["scenes"]
    assert [s["id"] for s in scenes] == ["cover", "setup", "sync", "calendar", "toast", "planner", "outro"]
    assert [s["seconds"] for s in scenes] == [4, 6, 7, 7, 6, 8, 4]
    assert all(s["label"] and s["caption"] and 0 <= s["key"] < s["seconds"] for s in scenes)
    assert scenes[0]["key"] == 0
    agent = (root / "scripts/agent.ps1").read_text(encoding="utf-8-sig")
    for scene in scenes:
        for command in scene.get("commands", []):
            if command == r".\bootstrap.cmd":
                assert (root / "bootstrap.cmd").is_file()
            else:
                wrapper, action, *args = command.split()
                assert wrapper == r".\mmu.cmd" and f"'{action}'" in agent
                assert all("$" + arg[1:] in agent for arg in args if arg.startswith("-"))
    for name in ("art.js", "render.mjs", "STYLE.md", "README.md", "production-pack.md"):
        assert (source / name).stat().st_size > 0
    png = (root / "docs/assets/preview-poster.png").read_bytes()
    assert png.startswith(b"\x89PNG\r\n\x1a\n") and len(png) > 10000
    assert struct.unpack(">II", png[16:24]) == (1920, 1080)
