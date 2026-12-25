"""Read-only section planning, with exact top-K ranking and local HTML export."""
import argparse
import base64
import hashlib
from collections import defaultdict, Counter
from html import escape
import json
from pathlib import Path

from . import offered_classes as offered
from .local_fs import emit, failure
from .offered_classes import DAYS, clash, day_name, minutes, normalize
from datetime import UTC

ALPHA = "Timetable Planner · Alpha. Live CLiC compatibility unverified. Check components, linked sections and seats in CLiC."
WEIGHTS = dict(days=180, gap=1, early=50, late=50, transfer=35, morning=0, afternoon=0,
               lecturer=45, avoid=90, building=25)
OPTIONS = {"courses", "day_off", "no_early_before", "no_late_after", "include_full", "required", "excluded",
           "weights", "top", "required_components", "preferred_lecturers", "avoid_lecturers",
           "preferred_buildings", "travel_buffer"}


def _list(value):
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(x, str) and x.strip() for x in value):
        raise ValueError("invalid_preference_list")
    return {v.strip().upper() for v in value}


def _key(section):
    return section["course"], section["component"]


def _compatible(a, b, buffer=0):
    if a["course"] == b["course"]:
        for one, other in ((a, b), (b, a)):
            allowed = one["linked"].get(other["component"])
            if allowed is not None and other["section"] not in allowed:
                return False
    return all(_transition(x, y, buffer) for x in a["slots"] for y in b["slots"])


def _transition(x, y, buffer):
    if clash(x, y):
        return False
    if not buffer or x["day"] != y["day"] or not x["building"] or not y["building"]:
        return True
    gap = max(x["start_min"] - y["end_min"], y["start_min"] - x["end_min"])
    return x["building"].upper() == y["building"].upper() or gap >= buffer


def _intrinsic(section, weights):
    return sum((s["start_min"] < 540) * weights["early"] + (s["end_min"] > 1080) * weights["late"]
               + weights["morning" if s["start_min"] >= 720 else "afternoon"] for s in section["slots"])


def _metrics(plan):
    days = defaultdict(list)
    for section in plan:
        for slot in section["slots"]:
            days[slot["day"]].append(slot)
    gaps = moves = 0
    for slots in days.values():
        slots.sort(key=lambda x: x["start_min"])
        for prev, curr in zip(slots, slots[1:], strict=False):
            gap = curr["start_min"] - prev["end_min"]
            gaps += gap
            if not gap and prev["room"] and curr["room"] and prev["room"] != curr["room"]:
                moves += 1
    return dict(free_days=7 - len(days), gap_minutes=gaps, venue_changes=moves)


def solve(rows, preferences=None, *, coverage=None):
    prefs = {} if preferences is None else preferences
    if not isinstance(prefs, dict) or set(prefs) - OPTIONS:
        raise ValueError("invalid_preferences")
    top = prefs.get("top", 5)
    custom = prefs.get("weights", {})
    if (type(top) is not int or not 1 <= top <= 20 or not isinstance(custom, dict)
            or set(custom) - WEIGHTS.keys() or any(type(v) is not int or not 0 <= v <= 10000 for v in custom.values())
            or type(prefs.get("include_full", False)) is not bool):
        raise ValueError("invalid_preferences")
    weights = WEIGHTS | custom
    buffer = prefs.get("travel_buffer", 0)
    if type(buffer) is not int or not 0 <= buffer <= 180:
        raise ValueError("invalid_travel_buffer")
    teachers = _list(prefs.get("preferred_lecturers", []))
    avoid = _list(prefs.get("avoid_lecturers", []))
    buildings = _list(prefs.get("preferred_buildings", []))
    wanted = prefs.get("required_components", {})
    if not isinstance(wanted, dict) or any(not isinstance(k, str) or not v for k, v in wanted.items()):
        raise ValueError("invalid_components")

    def components(values):
        return {offered.COMPONENTS.get(c.lower(), c.lower()) for c in _list(values)}

    expected = {k.strip().upper(): components(v) for k, v in wanted.items()}
    off = {day_name(d) for d in _list(prefs.get("day_off", []))}
    start = minutes(prefs.get("no_early_before", 0))
    end = minutes(prefs.get("no_late_after", 1440))
    courses = _list(prefs.get("courses", []))
    required, excluded = (_list(prefs.get(k, [])) for k in ("required", "excluded"))
    sections = [s for s in ([] if coverage and rows == [] else normalize(rows)) if not courses or s["course"] in courses]
    domains = defaultdict(list)
    for i, section in enumerate(sections):
        domains[_key(section)].append(i)
    if len(domains) > 48:
        raise ValueError("select_fewer_courses")
    reasons = Counter()
    supplied = {s["course"] for s in sections}
    coverage = coverage or {}
    target = courses or (supplied | set(coverage) | set(expected))
    unknown, missing = [], []
    for course in sorted(target):
        record = coverage.get(course, {})
        needed = expected.get(course, set()) | components(record.get("required", []))
        if course not in supplied:
            missing.append(f"{course}: {record.get('status', 'not queried or missing')}")
            continue
        if not needed:
            unknown.append(course)
        needed = needed | {c for s in sections if s["course"] == course for c in s["linked"]}
        missing.extend(f"{course}: missing {component}" for component in sorted(needed)
                       if (course, component) not in domains)
    course_records = {k: coverage.get(k, {"status": "provided" if k in supplied else "not_queried"})
                      for k in sorted(target)}
    meta = dict(stage="alpha", warning=ALPHA, unverified_courses=unknown,
                coverage=course_records, courses_supplied=len(supplied), courses_requested=len(target),
                travel_unverified=bool(buffer and any(not t["building"] for s in sections for t in s["slots"])),
                completeness="incomplete" if missing else "unverified" if unknown else "declared_components_present")
    if missing:
        return dict(status="incomplete_data", schedules=[], conflicts=missing, **meta)

    def names(i):
        s = sections[i]
        return {s["section"], s["course"] + ":" + s["section"]}

    pinned = {}
    for pin in sorted(required):
        hits = [i for i in range(len(sections)) if pin in names(i)]
        if len(hits) != 1:
            reasons[f"{pin}: missing or ambiguous pin, use COURSE:SECTION"] += 1
        else:
            key = _key(sections[hits[0]])
            if key in pinned and hits[0] != pinned[key]:
                reasons[f"{key[0]} {key[1]}: more than one required section"] += 1
            pinned[key] = hits[0]

    def reject(i):
        s = sections[i]
        if names(i) & excluded or pinned.get(_key(s), i) != i:
            return "excluded or pinned"
        if any((s["course"], component) not in domains or component == s["component"] for component in s["linked"]):
            return "linked component missing or invalid"
        if buffer and any(not _transition(a, b, buffer)
                          for n, a in enumerate(s["slots"]) for b in s["slots"][:n]):
            return "travel buffer"
        for slot in s["slots"]:
            if slot["seats_open"] == 0 and not prefs.get("include_full"):
                return "full"
            if slot["day"] in off:
                return "day off"
            if slot["start_min"] < start or slot["end_min"] > end:
                return "time window"
        return None

    def cost_for(section):
        cost = _intrinsic(section, weights)
        for slot in section["slots"]:
            teacher = slot["lecturer"].strip().upper()
            if teachers and teacher not in teachers:
                cost += weights["lecturer"]
            if teacher in avoid:
                cost += weights["avoid"]
            if buildings and slot["building"].strip().upper() not in buildings:
                cost += weights["building"]
        return cost

    costs = [cost_for(s) for s in sections]
    days = [frozenset(slot["day"] for slot in s["slots"]) for s in sections]
    for key, choices in domains.items():
        rejected = {i: reject(i) for i in choices}
        domains[key] = sorted((i for i in choices if not rejected[i]), key=costs.__getitem__)
        if not domains[key]:
            reasons[f"{key[0]} {key[1]}: {', '.join(sorted(set(rejected.values())))}"] += 1

    best = []
    conflicts = {}
    visited = 0

    def fits(i, j):
        pair = (min(i, j), max(i, j))
        if pair not in conflicts:
            conflicts[pair] = _compatible(sections[i], sections[j], buffer)
        return conflicts[pair]

    def visit(remaining, chosen, used, cost):
        nonlocal visited
        visited += 1
        if visited > 500_000:
            raise ValueError("planner_search_limit")
        # Used days and additive penalties cannot shrink. Gaps can be filled by later classes.
        bound = cost + len(used) * weights["days"] + sum(costs[v[0]] for v in remaining.values())
        if len(best) == top and bound >= best[-1]["penalty"]:
            return
        if not remaining:
            plan = [sections[i] for i in chosen]
            stats = _metrics(plan)
            score = bound + stats["gap_minutes"] * weights["gap"] + stats["venue_changes"] * weights["transfer"]
            breakdown = dict(days=len(used)*weights["days"], gaps=stats["gap_minutes"]*weights["gap"],
                             transfers=stats["venue_changes"]*weights["transfer"], preferences=cost)
            best.append(dict(penalty=score, sections=plan, breakdown=breakdown, **stats))
            best.sort(key=lambda item: item["penalty"])
            del best[top:]
            return
        key = min(remaining, key=lambda k: len(remaining[k]))
        for i in remaining[key]:
            reduced = {}
            for other, choices in remaining.items():
                if other == key:
                    continue
                reduced[other] = [j for j in choices if fits(i, j)]
                if not reduced[other]:
                    reasons[f"{key[0]} {key[1]} / {other[0]} {other[1]}: time clash, travel buffer or incompatible link"] += 1
                    break
            else:
                visit(reduced, chosen + [i], used | days[i], cost + costs[i])

    if not reasons:
        visit(domains, [], frozenset(), 0)
    return dict(status="ok" if best else "no_solution", schedules=best,
                conflicts=[] if best else [text for text, _ in reasons.most_common(12)], **meta)


def plan_payload(payload, prefs):
    return dict(solve(payload["sections"], prefs, coverage=payload.get("coverage")),
                captured_at=payload.get("captured_at"), term=payload.get("term"), source=payload.get("source"))


def _clock(n):
    return f"{n // 60:02d}:{n % 60:02d}"


def render_html(result):
    script = Path(__file__).with_name("weekly.mjs").read_text(encoding="utf8")
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    css = Path(__file__).with_name("weekly.css").read_text(encoding="utf8")
    out = [f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';script-src 'sha256-{digest}';base-uri 'none';form-action 'none'">
<title>MMU | Weekly options</title><style>{css}</style>
<header>MMU Academic Agent <span>Timetable Planner · Alpha</span></header>
<main><h1>Compare your week</h1><p>Malaysia time · Live CLiC compatibility unverified. Check seats and linked sections before enrolling.</p>"""]
    if result.get("term"):
        out.append(f'<p>Term · {escape(result["term"])}</p>')
    if result.get("unverified_courses"):
        out.append("<aside>Required components unverified for " + escape(", ".join(result["unverified_courses"])) + ".</aside>")
    if result.get("travel_unverified"):
        out.append("<aside>Some meetings have no building. Verify travel time for these meetings.</aside>")
    if result.get("coverage"):
        from datetime import datetime
        out.append(f'<details><summary>Course coverage · {result["courses_supplied"]} of {result["courses_requested"]}</summary>')
        for code, record in result["coverage"].items():
            label = f'{code} · {record["status"]}'
            if record.get("captured_at"):
                stamp = datetime.fromtimestamp(record["captured_at"], UTC).strftime("%d %b %Y %H:%M UTC")
                label += f' · {record["source"]} · {stamp}'
            out.append("<p>" + escape(label) + "</p>")
        out.append("</details>")
    for reason in result["conflicts"]:
        out.append("<aside>" + escape(reason) + "</aside>")
    if result["schedules"]:
        out.append("""<nav><label>View <select id="view"><option value="">Compare all</option>""")
        for rank, plan in enumerate(result["schedules"], 1):
            out.append(f'<option value="{rank}">Option {rank} · {plan["penalty"]} pts</option>')
        out.append("""</select></label><button id="reset">Clear locks</button></nav>
<p>Lock a section to filter these ranked options. Lower penalties rank first.</p>
<div id="locks"></div><p role="status" id="status"></p>""")
    for rank, plan in enumerate(result["schedules"], 1):
        out.append(f'<section data-rank="{rank}"><h2>Option {rank} <span>{plan["penalty"]} pts</span></h2>'
                   f'<p>{plan["free_days"]} free days · {plan["gap_minutes"]} min between classes · '
                   f'{plan["venue_changes"]} immediate room changes</p>')
        out.append("<details><summary>Why this score?</summary><p>" + " · ".join(
            f"{k.capitalize()} {v}" for k, v in plan["breakdown"].items()) + "</p></details>")
        out.append('<div class="grid">')
        for day in DAYS:
            out.append(f"<article><h3>{day}</h3>")
            slots = [(t, s) for s in plan["sections"] for t in s["slots"] if t["day"] == day]
            if not slots:
                out.append("<p>Free</p>")
            for t, s in sorted(slots, key=lambda pair: pair[0]["start_min"]):
                title = escape(f'{s["course"]} · {s["section"]}')
                detail = escape(" · ".join(v for v in (s["component"], t["building"], t["room"], t["lecturer"]) if v))
                seats = "Full" if t["seats_open"] == 0 else "Seats unknown" if t["seats_open"] is None else "Open"
                key = escape(json.dumps([s["course"], s["component"], s["section"]]))
                out.append(f'<div class="card"><time>{_clock(t["start_min"])}–{_clock(t["end_min"])}</time>'
                           f'<b>{title}</b><small>{detail}</small><small>{seats}</small>'
                           f'<button data-key="{key}" aria-pressed="false">Lock {escape(s["section"])}</button></div>')
            out.append("</article>")
        out.append("</div></section>")
    return "".join(out) + f'</main><script type="module">{script}</script></html>'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "plan"))
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--from-clic", action="store_true")
    source.add_argument("--from-planner", action="store_true")
    source.add_argument("--search-courses")
    parser.add_argument("--term")
    source.add_argument("--input-path", type=Path)
    parser.add_argument("--preferences-path", type=Path)
    parser.add_argument("--html-out", type=Path)
    parser.add_argument("--no-early-before")
    parser.add_argument("--no-late-after")
    parser.add_argument("--day-off", action="append")
    parser.add_argument("--top", type=int)
    parser.add_argument("--include-full", action="store_true", default=None)
    args = parser.parse_args(argv)
    try:
        if args.action == "capture":
            payload = offered.capture()
            emit(dict(status="ok", sections=len(payload["sections"]), captured_at=payload["captured_at"],
                      stage="alpha", warning=ALPHA))
            return
        prefs = json.loads(args.preferences_path.read_text(encoding="utf-8-sig")) if args.preferences_path else {}
        if not isinstance(prefs, dict):
            raise ValueError("invalid_preferences")
        prefs.update({key: value for key, value in vars(args).items() if key in OPTIONS and value is not None})
        if args.term and (args.from_clic or args.input_path):
            raise ValueError("invalid_term_source")
        if args.from_planner or args.search_courses is not None:
            payload = offered.search(planner=args.from_planner, courses=args.search_courses, term=args.term)
        elif args.input_path:
            payload = {"sections": offered.import_file(args.input_path)}
        else:
            payload = offered.capture() if args.from_clic else offered.cached(args.term)
        result = plan_payload(payload, prefs)
        if args.html_out:
            if args.html_out.suffix.lower() not in (".html", ".htm"):
                raise ValueError("html_extension_required")
            with args.html_out.open("x", encoding="utf-8") as file:
                file.write(render_html(result))
        emit(result)
    except Exception as exc:
        emit(failure(exc, stage="alpha", warning=ALPHA))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
