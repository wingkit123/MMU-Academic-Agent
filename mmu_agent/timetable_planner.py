"""Read-only section planning, with exact top-K ranking and local HTML export."""
import argparse
from collections import defaultdict, Counter
from html import escape
import json
from pathlib import Path

from . import offered_classes as offered
from .local_fs import emit, failure
from .offered_classes import DAYS, clash, day_name, minutes, normalize

WEIGHTS = dict(days=180, gap=1, early=50, late=50, transfer=35, morning=0, afternoon=0)
OPTIONS = {"courses", "day_off", "no_early_before", "no_late_after", "include_full", "required", "excluded",
           "weights", "top"}


def _list(value):
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(x, str) and x.strip() for x in value):
        raise ValueError("invalid_preference_list")
    return {v.strip().upper() for v in value}


def _key(section):
    return section["course"], section["component"]


def _compatible(a, b):
    if a["course"] == b["course"]:
        for one, other in ((a, b), (b, a)):
            allowed = one["linked"].get(other["component"])
            if allowed is not None and other["section"] not in allowed:
                return False
    return not any(clash(x, y) for x in a["slots"] for y in b["slots"])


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
        for prev, curr in zip(slots, slots[1:]):
            gap = curr["start_min"] - prev["end_min"]
            gaps += gap
            if not gap and prev["room"] and curr["room"] and prev["room"] != curr["room"]:
                moves += 1
    return dict(free_days=7 - len(days), gap_minutes=gaps, venue_changes=moves)


def solve(rows, preferences=None):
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
    off = {day_name(d) for d in _list(prefs.get("day_off", []))}
    start = minutes(prefs.get("no_early_before", 0))
    end = minutes(prefs.get("no_late_after", 1440))
    courses = _list(prefs.get("courses", []))
    required, excluded = (_list(prefs.get(k, [])) for k in ("required", "excluded"))
    sections = [s for s in normalize(rows) if not courses or s["course"] in courses]
    domains = defaultdict(list)
    for i, section in enumerate(sections):
        domains[_key(section)].append(i)
    if len(domains) > 48:
        raise ValueError("select_fewer_courses")
    reasons = Counter()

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
    for course in sorted(courses - {s["course"] for s in sections}):
        reasons[f"{course}: no sections supplied"] += 1

    def reject(i):
        s = sections[i]
        if names(i) & excluded or pinned.get(_key(s), i) != i:
            return "excluded or pinned"
        if any((s["course"], component) not in domains or component == s["component"] for component in s["linked"]):
            return "linked component missing or invalid"
        for slot in s["slots"]:
            if slot["seats_open"] == 0 and not prefs.get("include_full"):
                return "full"
            if slot["day"] in off:
                return "day off"
            if slot["start_min"] < start or slot["end_min"] > end:
                return "time window"
        return None

    costs = [_intrinsic(s, weights) for s in sections]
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
            conflicts[pair] = _compatible(sections[i], sections[j])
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
            best.append(dict(penalty=score, sections=plan, **stats))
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
                    reasons[f"{key[0]} {key[1]} / {other[0]} {other[1]}: time clash or incompatible link"] += 1
                    break
            else:
                visit(reduced, chosen + [i], used | days[i], cost + costs[i])

    if not reasons:
        visit(domains, [], frozenset(), 0)
    return dict(status="ok" if best else "no_solution", schedules=best,
                conflicts=[] if best else [text for text, _ in reasons.most_common(12)])


def _clock(n):
    return f"{n // 60:02d}:{n % 60:02d}"


def render_html(result):
    out = ["""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline'">
<title>MMU | Weekly options</title><style>
*{box-sizing:border-box}body{font:16px/1.5 system-ui;color:#132340;margin:auto;max-width:1440px;padding:4vw}
h1{letter-spacing:-.04em}p{color:#405175}section{margin:40px 0}p{overflow-wrap:anywhere}article{min-width:0}
.grid{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:8px}
h3{border-bottom:2px solid #2256b7;font-size:.85rem;letter-spacing:.1em;padding:8px 0}
div.card{border-left:4px solid #2463d4;border-radius:5px;background:#eef4ff;padding:12px;margin:8px 0;overflow-wrap:anywhere}
time{display:block;color:#174591;font-weight:650}small{display:block}
@media(max-width:1050px){.grid{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media(max-width:640px){.grid{grid-template-columns:1fr}h3{margin:0}}
</style><h1>Weekly options</h1><p>Planning only · Malaysia time · Check seats and linked sections in CLIC before enrolling.</p>"""]
    for reason in result["conflicts"]:
        out.append("<p>" + escape(reason) + "</p>")
    for rank, plan in enumerate(result["schedules"], 1):
        out.append(f'<section><h2>Option {rank}</h2><p>{plan["free_days"]} free days · '
                   f'{plan["gap_minutes"]} min between classes · {plan["venue_changes"]} immediate room changes</p><div class="grid">')
        for day in DAYS:
            out.append(f"<article><h3>{day}</h3>")
            slots = [(t, s) for s in plan["sections"] for t in s["slots"] if t["day"] == day]
            if not slots:
                out.append("<p>Free</p>")
            for t, s in sorted(slots, key=lambda pair: pair[0]["start_min"]):
                title = escape(f'{s["course"]} · {s["section"]}')
                detail = escape(" · ".join(v for v in (s["component"], t["room"], t["lecturer"]) if v))
                seats = "Full" if t["seats_open"] == 0 else "Seats unknown" if t["seats_open"] is None else "Open"
                out.append(f'<div class="card"><time>{_clock(t["start_min"])}–{_clock(t["end_min"])}</time>'
                           f'<b>{title}</b><small>{detail}</small><small>{seats}</small></div>')
            out.append("</article>")
        out.append("</div></section>")
    return "".join(out) + "</html>"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "plan"))
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--from-clic", action="store_true")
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
            emit(dict(status="ok", sections=len(payload["sections"]), captured_at=payload["captured_at"]))
            return
        prefs = json.loads(args.preferences_path.read_text(encoding="utf-8-sig")) if args.preferences_path else {}
        if not isinstance(prefs, dict):
            raise ValueError("invalid_preferences")
        prefs.update({key: value for key, value in vars(args).items() if key in OPTIONS and value is not None})
        if args.input_path:
            payload = {"sections": offered.import_file(args.input_path)}
        else:
            payload = offered.capture() if args.from_clic else offered.cached()
        result = solve(payload["sections"], prefs)
        if args.html_out:
            if args.html_out.suffix.lower() not in (".html", ".htm"):
                raise ValueError("html_extension_required")
            with args.html_out.open("x", encoding="utf-8") as file:
                file.write(render_html(result))
        emit(dict(result, captured_at=payload.get("captured_at")))
    except Exception as exc:
        emit(failure(exc))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
