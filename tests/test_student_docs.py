import json
from pathlib import Path
import re
import tomllib

from mmu_agent.offered_classes import import_file
from mmu_agent.timetable_planner import solve

ROOT = Path(__file__).resolve().parents[1]
WIKI = ROOT / "docs/wiki"


def test_wiki_pages_links_and_wrapper_commands():
    expected = set("Home _Sidebar Installation Daily-Workflow AI-Agents-MCP Google-Calendar-and-ICS "
                   "Timetable-Planner Troubleshooting Security-and-Privacy PUBLISH_WIKI".split())
    assert expected <= {p.stem for p in WIKI.glob("*.md")}
    script = (ROOT / "scripts/agent.ps1").read_text(encoding="utf-8-sig")
    actions = set(re.findall("'([^']+)'", next(s for s in script.splitlines() if s.startswith("$knownActions"))))
    flags = set(re.findall(r"\$(\w+)", script.split("$ErrorActionPreference")[0]))
    for page in [ROOT / "README.md", ROOT / "docs/CALENDAR.md", ROOT / "SECURITY.md", *(ROOT / "scripts/preview-video").glob("*.md"), *WIKI.glob("*.md")]:
        content = page.read_text(encoding="utf-8")
        assert r".\scripts\install-schedule.ps1" not in content
        for target in re.findall(r"\]\(([^)]+)\)", content):
            if "://" not in target and not target.startswith("#"):
                assert (page.parent / target.split("#")[0]).is_file(), (page, target)
        if page.parent == WIKI:
            for action, args in re.findall(r"mmu\.cmd ([\w-]+)([^`\n]*)", content):
                assert action in actions, (page, action)
                assert set(re.findall(r" (?<!-)-([A-Z]\w*)", args)) <= flags, (page, args)
    for name in expected - {"Home"}:
        assert f"({name}.md)" in (WIKI / "Home.md").read_text(encoding="utf-8")


def test_read_only_setup_clarifies_direct_calendar_writes():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    setup = (ROOT / "scripts/setup.ps1").read_text(encoding="utf-8")
    for text in (readme, setup):
        assert "authorize or trigger Calendar writes" in text
        assert r".\mmu.cmd calendar-sync" in text
        assert r".\mmu.cmd calendar-sync -Timetable" in text
    assert "asks before writing" in readme


def test_wiki_examples_are_usable(tmp_path):
    guide = (WIKI / "Timetable-Planner.md").read_text(encoding="utf-8")
    data = tmp_path / "sections.csv"
    data.write_text(guide.split("```csv\n")[1].split("```")[0])
    prefs = json.loads(guide.split("```json\n")[1].split("```")[0])
    result = solve(import_file(data), prefs)
    assert len(result["schedules"]) == 1 and result["schedules"][0]["gap_minutes"] == 0
    agents = (WIKI / "AI-Agents-MCP.md").read_text(encoding="utf-8")
    cli = json.loads(agents.split("```json\n")[1].split("```")[0])["mcpServers"]["mmu-ebwise"]
    codex = tomllib.loads(agents.split("```toml\n")[1].split("```")[0])["mcp_servers"]["mmu-ebwise"]
    assert cli == codex

def test_chinese_changelog_mirrors_english_structure():
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_changelog", ROOT / "scripts/build_changelog.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    shape = lambda path: [(rel["version"], bool(rel["summary"]), [(s["heading"], len(s["items"])) for s in rel["sections"]])
                          for rel in module.parse_changelog(path.read_text(encoding="utf-8"))]
    assert shape(ROOT / "CHANGELOG.zh-CN.md") == shape(ROOT / "CHANGELOG.md")
