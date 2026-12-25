# Design System: MMU Academic Agent
**Scope:** Web Landing & Docs (`docs/`), Local Companion UI, and Programmatic Product Films (`scripts/film/`, `scripts/preview-video/`)

## 1. Visual Theme & Atmosphere
**Swiss Editorial × Technical Instrument.**
Calm, authoritative, and verifiable—designed like a printed university academic bulletin paired with a precision lab telemetry instrument. High-contrast ink on warm alabaster paper creates immediate readability, while a deep obsidian cinema stage isolates product demos, terminal outputs, and film embeds. No decorative gradients, no neon glow, and no "AI slop" card clutter; hierarchy is carried by typography scale, 1px architectural hairlines, and deliberate negative space.

## 2. Color Palette & Roles
All web tokens are defined in `oklch` inside `docs/site.css` (`:root`) for perceptual uniformity.

### Paper & Stage Surfaces
- **Warm Alabaster Paper** (`--paper: oklch(0.974 0.005 88)` / `#F8F7F4` approx): Primary light-mode reading canvas. Softens glare compared to pure `#FFFFFF`.
- **Tinted Paper** (`--paper-tinted: oklch(0.952 0.007 88)`): Subtle secondary bands, alternating table rows, and recessed callouts.
- **Elevated Surface** (`--surface: oklch(0.992 0.002 88)`): Interactive cards, tab panels, and inspector containers.
- **Obsidian Cinema Stage** (`--obsidian: oklch(0.145 0.024 254)` / `#0D1526` theme-color): Dark focal stages for the product film, terminal/MCP inspector, and dark video subtitle bars.
- **Obsidian Secondary & Hairline** (`--obsidian-2: oklch(0.185 0.026 254)`, `--obsidian-line: oklch(0.275 0.026 254)`): Elevated dark surfaces and 1px structural dividers on dark stages.

### Ink & Hairlines
- **Primary Ink** (`--ink: oklch(0.165 0.022 254)`): Deep slate-navy body and heading text on paper.
- **Muted & Faint Ink** (`--ink-muted: oklch(0.36 0.020 254)`, `--ink-faint: oklch(0.44 0.018 254)`): Supporting captions, metadata, and secondary labels.
- **Ink on Dark** (`--ink-on-dark: oklch(0.95 0.006 88)`, `--ink-on-dark-muted: oklch(0.72 0.014 254)`): High-contrast off-white copy on obsidian stages.
- **Architectural Hairlines** (`--line: oklch(0.865 0.009 254)`, `--line-strong: oklch(0.72 0.016 254)`): 1px structural borders separating editorial sections and instrument panels.

### Brand & Semantic Accents (Anchored to MMU & MAA Logo)
- **MMU Royal Blue** (`--mmu-blue: oklch(0.42 0.165 256)`, hover `--mmu-blue-hover: oklch(0.35 0.17 256)`, soft `--mmu-blue-soft: oklch(0.935 0.026 254)`, dark-stage `--mmu-blue-on-dark: oklch(0.75 0.13 250)`): Primary interactive accent, active tabs, deadline emphasis, and primary links.
- **MMU Nucleus Crimson Red** (`--mmu-red: oklch(0.49 0.195 22)`, soft `--mmu-red-soft: oklch(0.945 0.026 20)`, dark-stage `--mmu-red-on-dark: oklch(0.73 0.175 22)`): Attendance threshold warnings (80% CLiC line), clash indicators, and alert emphasis.
- **Verified Safe Green** (`--safe: oklch(0.42 0.12 158)`, soft `--safe-soft: oklch(0.942 0.024 160)`): Passed checks, local-only verification badges, and healthy sync states.
- **Amber Beacon** (`--beacon: oklch(0.68 0.145 72)`, `--beacon-ink: oklch(0.44 0.12 72)`): Temporary schedule clashes and pending MFA/manual gates.

## 3. Typography Rules
Three-voice editorial & telemetry stack (loaded in `docs/index.html`):
- **Editorial Display (`--font-serif`):** `"Source Serif 4", "Noto Sans SC", Georgia, serif`
  - `h1`: `clamp(2.25rem, 4.4vw, 3.85rem)`, `line-height: 1.18`, `font-weight: 500`, `letter-spacing: -0.03em`, `max-width: 28ch`.
  - `h2`: `clamp(1.75rem, 3.1vw, 2.55rem)`, `line-height: 1.24`, `font-weight: 500`, `letter-spacing: -0.03em`, `max-width: 26ch`.
  - Inline editorial emphasis (`.ink-blue`, `.ink-red`): Italic serif in English (`font-style: italic`); upright `font-weight: 600` in Chinese (`html[lang^="zh"]`).
- **UI & Body (`--font-sans`):** `"Figtree", "Noto Sans SC", "PingFang SC", "Microsoft YaHei", sans-serif`
  - Base `16px`, `line-height: 1.6`, `-webkit-font-smoothing: antialiased`.
- **Telemetry & Code (`--font-mono`):** `"JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`
  - Used for `.mono-kicker` (`0.74rem`, `letter-spacing: 0.08em`), numbered navigation indices (`00`–`05`), CLI commands, timestamps, and MCP tool names.

## 4. Component Stylings
- **Buttons & Interactive Controls:** Crisp, restrained geometry (`border-radius: 5px` to `7px`). Solid obsidian or MMU Blue for primary actions; 1px hairline outline on `--surface` for secondary actions. Focus rings are always visible (`2px solid var(--accent)`, `outline-offset: 3px`).
- **Cards & Instrument Panels:** Flat elevation separated by `1px solid var(--line)` rather than heavy drop shadows. Subtle corner rounding (`5px`–`7px`). Sticky header uses `color-mix(in oklch, var(--paper) 92%, transparent)` with `backdrop-filter: blur(10px)` and a 1px bottom hairline.
- **Navigation & Tabs:** Single-row editorial masthead (`00 Film` through `05 FAQ`) plus bilingual `EN / 中文` pill toggle and accessible keyboard-navigable setup tabs (`role="tablist"` with ArrowLeft/Right/Home/End support).

## 5. Layout Principles
- **Container & Rhythm:** Centered `--max-width: 1160px` with `width: min(100% - 2.5rem, var(--max-width))`. Vertical section padding scales fluidly via `clamp(3rem, 6vw, 6rem)`.
- **Responsive Breakpoints:** Collapse editorial multi-column grids cleanly at `820px` and `720px` without horizontal overflow.
- **Strict Readability:** Prose line lengths constrained (`26ch`–`28ch` for display headings, `~65ch` for body).

## 6. Motion & Instrument Micro-Interactions
Governed by `impeccable` + `emilkowalski` + `jakubkrehel` motion engineering standards:
- **Durations (100 / 200 / 300ms Ladder):**
  - `100–150ms`: Instant tactile feedback (button press, hover tint, lang toggle, focus state).
  - `200–300ms`: Panel/tab switches, inspector state changes, mobile nav drawer.
  - `300–500ms`: Layout/accordion reveals (`grid-template-rows: 0fr → 1fr` instead of animating `height`).
- **Easing Curves (No generic `ease`, no bounce/elastic overshoot):**
  - Default / Entrances (`--ease-out-quart`): `cubic-bezier(0.25, 1, 0.5, 1)`
  - Snappy / Instrument Detents (`--ease-out-expo`): `cubic-bezier(0.16, 1, 0.3, 1)`
  - Exits (`--ease-in`): `cubic-bezier(0.7, 0, 0.84, 0)` (~75% of enter duration)
- **GPU-Only Properties:** Animate **only** `transform` and `opacity` (plus lightweight color/border-color transitions). Never animate `width`, `height`, `top`, or `left` on layout elements.
- **Accessibility:** Always honor `@media (prefers-reduced-motion: reduce)` by disabling spatial travel and keeping instant or short crossfade feedback.

## 7. Cross-Media Video Direction (`scripts/film/`, `scripts/preview-video/`, Remotion)
Product films and UI walkthroughs share the exact same identity as the web docs:
- **Canvas & Safe Area:** `1920×1080` (30 fps teaser / 60 fps main film), minimum `110px` horizontal safe margin, subtitle baseline locked at `y=999` inside an obsidian subtitle bar.
- **Cut & Camera Grammar:** Frame-indexed deterministic timing. Prefer crisp hard cuts or `240ms` wipes on the beat; camera scales UI content independently of captions.
- **Semantic Alignment:** Use `#091B3B` / `#174BE9` / `#F2F6FF` (or `--paper` / `--obsidian` / `--mmu-blue`) for UI stages, mint/safe-green for verified checks, and amber/red for clashes and manual MFA gates. Never use real student portal data in renders—only synthetic fixtures.
