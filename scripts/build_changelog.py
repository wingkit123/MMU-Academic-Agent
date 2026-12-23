"""Generate docs/changelog.html from CHANGELOG.md (single source of truth)."""
from __future__ import annotations

import html
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHANGELOG_MD = ROOT / "CHANGELOG.md"
CHANGELOG_ZH_MD = ROOT / "CHANGELOG.zh-CN.md"
CHANGELOG_HTML = ROOT / "docs" / "changelog.html"
REPO_URL = "https://github.com/wingkit123/MMU-Academic-Agent"

RELEASE_RE = re.compile(r"^## \[([^\]]+)\]\s*-\s*(\d{4}-\d{2}-\d{2})\s*$")
SECTION_RE = re.compile(r"^###\s+(.+?)\s*$")
BULLET_RE = re.compile(r"^-\s+(.+)$")


def render_inline(text: str) -> str:
    """Convert inline markdown (`code`, **bold**, [label](url), `#N`) to safe HTML."""
    escaped = html.escape(text)
    escaped = re.sub(
        r"\[([^\]]+)\]\((https?://[^)]+)\)",
        r'<a href="\2" target="_blank" rel="noopener noreferrer">\1</a>',
        escaped,
    )
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    escaped = re.sub(
        r"\(#(\d+)\)",
        rf'(<a href="{REPO_URL}/issues/\1" target="_blank" rel="noopener noreferrer">#\1</a>)',
        escaped,
    )
    return escaped


def parse_changelog(md_text: str) -> list[dict]:
    releases: list[dict] = []
    current: dict | None = None
    current_section: dict | None = None

    for raw_line in md_text.splitlines():
        line = raw_line.strip()
        if not line or line == "---":
            continue
        m_rel = RELEASE_RE.match(line)
        if m_rel:
            current = {
                "version": m_rel.group(1),
                "date": m_rel.group(2),
                "summary": "",
                "sections": [],
            }
            releases.append(current)
            current_section = None
            continue
        if current is None:
            continue
        m_sec = SECTION_RE.match(line)
        if m_sec:
            current_section = {"heading": m_sec.group(1), "items": []}
            current["sections"].append(current_section)
            continue
        m_bul = BULLET_RE.match(line)
        if m_bul and current_section is not None:
            current_section["items"].append(m_bul.group(1))
            continue
        if current_section is None and not current["summary"]:
            current["summary"] = line

    return releases


def bilingual(en: str, zh: str | None) -> str:
    """English text plus its Chinese twin; site.css shows the one matching <html lang>."""
    en_html = render_inline(en)
    if not zh:
        return en_html
    return f'<span class="i18n-en" lang="en">{en_html}</span><span class="i18n-zh" lang="zh-Hans">{render_inline(zh)}</span>'


def attach_translations(releases: list[dict], zh_releases: list[dict]) -> None:
    """Pair each English summary/item with the Chinese entry at the same version, section and position."""
    by_version = {rel["version"]: rel for rel in zh_releases}
    for rel in releases:
        zh = by_version.get(rel["version"])
        rel["summary_zh"] = zh["summary"] if zh else None
        zh_sections = {sec["heading"]: sec["items"] for sec in zh["sections"]} if zh else {}
        for sec in rel["sections"]:
            zh_items = zh_sections.get(sec["heading"], [])
            sec["items_zh"] = [zh_items[i] if i < len(zh_items) else None for i in range(len(sec["items"]))]


def build_html(releases: list[dict]) -> str:
    latest = releases[0]["version"] if releases else "v0.3.0"
    cards_html: list[str] = []

    for idx, rel in enumerate(releases):
        ver = html.escape(rel["version"])
        date = html.escape(rel["date"])
        summary = bilingual(rel["summary"], rel.get("summary_zh"))
        is_latest = idx == 0
        # Badge carries its own newline + indent so non-latest entries emit no whitespace-only line.
        badge = '\n              <span class="cl-badge" data-i18n="clLatest">LATEST</span>' if is_latest else ""
        tag_link = (
            f'<a href="{REPO_URL}/releases/tag/{ver}" class="cl-tag-link" target="_blank" rel="noopener noreferrer">'
            f'<span data-i18n="clViewRelease">GitHub Release</span> ↗</a>'
            if ver != "v0.1.0"
            else f'<a href="{REPO_URL}/commits/main" class="cl-tag-link" target="_blank" rel="noopener noreferrer">'
            f'<span data-i18n="clViewCommits">Commit History</span> ↗</a>'
        )

        sec_blocks: list[str] = []
        for sec in rel["sections"]:
            heading_key = {
                "Added": "clSecAdded",
                "Improved": "clSecImproved",
                "Fixed": "clSecFixed",
            }.get(sec["heading"], "")
            attr = f' data-i18n="{heading_key}"' if heading_key else ""
            tone = {
                "Added": "cl-sec-added",
                "Improved": "cl-sec-improved",
                "Fixed": "cl-sec-fixed",
            }.get(sec["heading"], "")
            items_zh = sec.get("items_zh") or [None] * len(sec["items"])
            items_html = "\n".join(
                f"                <li>{bilingual(item, zh)}</li>" for item, zh in zip(sec["items"], items_zh, strict=True)
            )
            sec_blocks.append(
                f"""            <div class="cl-group {tone}">
              <h3 class="cl-group-title"{attr}>{html.escape(sec["heading"])}</h3>
              <ul class="cl-list">
{items_html}
              </ul>
            </div>"""
            )

        cards_html.append(
            f"""        <article id="{ver}" class="cl-entry{' is-latest' if is_latest else ''}">
          <div class="cl-meta">
            <div class="cl-ver-row">
              <a href="#{ver}" class="cl-version">{ver}</a>{badge}
            </div>
            <time class="cl-date" datetime="{date}">{date}</time>
            {tag_link}
          </div>
          <div class="cl-body">
            <p class="cl-summary">{summary}</p>
{chr(10).join(sec_blocks)}
          </div>
        </article>"""
        )

    entries_markup = "\n\n".join(cards_html)
    count = len(releases)

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Changelog — MMU Academic Agent</title>
  <meta name="description" content="Release history and student-facing improvements for MMU Academic Agent.">
  <meta name="theme-color" content="#0d1526">
  <link rel="icon" href="favicon.ico" sizes="any">
  <link rel="icon" type="image/png" sizes="32x32" href="assets/favicon-32.png">
  <link rel="apple-touch-icon" sizes="180x180" href="assets/apple-touch-icon.png">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&family=Noto+Sans+SC:wght@400;500;600;700&family=Noto+Serif+SC:wght@500;600;700&family=Source+Serif+4:ital,opsz,wght@0,8..60,400..700;1,8..60,400..600&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="site.css?v=0333">
</head>
<body class="page-changelog">
  <a href="#main-heading" class="skip-link visually-hidden" data-i18n="skipLink">Skip to main content</a>
  <div id="live-announcer" class="visually-hidden" aria-live="polite" aria-atomic="true"></div>

  <header class="site-header">
    <div class="container header-inner">
      <a href="index.html" class="brand">
        <img src="assets/logo-192.png" alt="" class="brand-logo" width="32" height="32">
        <span class="brand-name">MMU Academic Agent</span>
      </a>
      <div class="header-controls">
        <nav id="primary-nav" class="primary-nav" aria-label="Primary">
          <ul>
            <li><a href="index.html"><span class="nav-idx" aria-hidden="true">00</span><span data-i18n="clNavHome">Home</span></a></li>
            <li><a href="index.html#start"><span class="nav-idx" aria-hidden="true">01</span><span data-i18n="navStart">Setup</span></a></li>
            <li><a href="changelog.html" aria-current="page"><span class="nav-idx" aria-hidden="true">02</span><span data-i18n="navChangelog">Changelog</span></a></li>
            <li><a href="{REPO_URL}/releases" target="_blank" rel="noopener noreferrer"><span class="nav-idx" aria-hidden="true">03</span><span data-i18n="footerRelease">Releases</span></a></li>
          </ul>
        </nav>
        <div class="lang-switch" role="group" aria-label="Language">
          <button type="button" class="lang-btn" data-lang-btn="en" aria-pressed="true">EN</button>
          <button type="button" class="lang-btn" data-lang-btn="zh" aria-pressed="false">中文</button>
        </div>
        <button type="button" id="nav-toggle" class="nav-toggle" aria-expanded="false" aria-controls="primary-nav" aria-label="Toggle navigation menu">
          <span class="nav-toggle-bars" aria-hidden="true"><span></span><span></span></span>
        </button>
      </div>
    </div>
  </header>

  <main id="top">
    <section class="cl-hero">
      <div class="container">
        <p class="spec-line">{html.escape(latest)} · <span class="i18n-en" lang="en">{count} RELEASES · GENERATED FROM CHANGELOG.MD</span><span class="i18n-zh" lang="zh-Hans">共 {count} 个版本 · 由 CHANGELOG.MD 生成</span></p>
        <h1 id="main-heading" tabindex="-1" data-i18n-html="clTitleHtml">Release <em class="ink-blue">Changelog.</em></h1>
        <div class="cl-hero-sub">
          <p class="hero-lead" data-i18n="clLead">Every student-facing improvement, performance gain, and Windows reliability fix — synced directly from CHANGELOG.md.</p>
          <div class="hero-actions">
            <a href="{REPO_URL}/releases/download/{html.escape(latest)}/MMU-Academic-Agent-{html.escape(latest)}-windows.zip" class="btn btn-solid" data-i18n="downloadZip">Download Windows ZIP</a>
            <a href="{REPO_URL}/blob/main/CHANGELOG.md" class="btn btn-outline" target="_blank" rel="noopener noreferrer" data-i18n="clSourceMd">View CHANGELOG.md ↗</a>
          </div>
        </div>
      </div>
    </section>

    <section class="cl-timeline-section" aria-label="Release timeline">
      <div class="container">
        <div class="cl-timeline">
{entries_markup}
        </div>
      </div>
    </section>
  </main>

  <footer class="site-footer">
    <div class="container footer-inner">
      <div class="footer-brand">
        <img src="assets/logo-192.png" alt="" width="24" height="24" class="footer-logo">
        <p data-i18n="footerNote">Independent open-source project by Wing Kit · Unaffiliated with Multimedia University · MIT License</p>
      </div>
      <ul class="footer-links">
        <li><a href="index.html" data-i18n="clNavHome">Home</a></li>
        <li><a href="changelog.html" aria-current="page" data-i18n="navChangelog">Changelog</a></li>
        <li><a href="{REPO_URL}" target="_blank" rel="noopener noreferrer" data-i18n="footerRepo">GitHub</a></li>
        <li><a href="{REPO_URL}/releases" target="_blank" rel="noopener noreferrer" data-i18n="footerRelease">Releases</a></li>
        <li><a href="{REPO_URL}/blob/main/SECURITY.md" target="_blank" rel="noopener noreferrer" data-i18n="footerSecurity">Security</a></li>
      </ul>
    </div>
  </footer>

  <script defer src="site.js?v=0320"></script>
</body>
</html>
"""


def main() -> None:
    releases = parse_changelog(CHANGELOG_MD.read_text(encoding="utf-8"))
    if not releases:
        raise SystemExit("No release entries found in CHANGELOG.md")
    if CHANGELOG_ZH_MD.is_file():
        attach_translations(releases, parse_changelog(CHANGELOG_ZH_MD.read_text(encoding="utf-8")))
    CHANGELOG_HTML.write_text(build_html(releases), encoding="utf-8", newline="\n")
    print(f"Generated {CHANGELOG_HTML.relative_to(ROOT)} ({len(releases)} releases, latest={releases[0]['version']})")


if __name__ == "__main__":
    main()
