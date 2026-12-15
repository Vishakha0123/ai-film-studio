"""AI Script Breakdown and Script Revision Intelligence.

Breakdown: the screenplay (the film's own, or an uploaded script) is split into scenes at its headings
(INT. / EXT.). The story model lists, per scene, the cast, location, time, props, costumes and other
production needs; the lists for the whole film (cast, locations, props …) are then built here, so they
always add up.

Each run is saved as a new version. A scene whose text hasn't changed since the last version keeps its
breakdown without asking the AI again — cheaper, and the comparison between versions only shows real
changes. The comparison ("impact") lists the scenes, characters and locations a revision touched, and
what it means for the budget and the shooting schedule.
"""

from __future__ import annotations

import difflib
import hashlib
import math
import re
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AIJob, Project, ProjectDocument, ScriptBreakdown, User

CHUNK_CHARS = 14_000          # screenplay text per AI call
MAX_SOURCE_CHARS = 400_000    # ~2.5 hours of screenplay
WORDS_PER_PAGE = 200          # rough screenplay page
PAGES_PER_DAY = 4.0           # a typical feature shoots 3–5 pages a day
REQUIREMENT_CATEGORIES = ["Stunts", "Vehicles", "Animals", "Special effects", "VFX", "Makeup", "Sound", "Music",
                          "Set dressing", "Equipment", "Extras", "Other"]
COSTLY = {"Stunts", "VFX", "Special effects", "Vehicles", "Animals", "Extras"}
NIGHT_TIMES = {"NIGHT", "DUSK", "EVENING"}

_HEADING = re.compile(
    r"^[ \t]*(?:\d+[A-Z]?[.)]?[ \t]+)?((?:INT\.?[ \t]*/[ \t]*EXT|EXT\.?[ \t]*/[ \t]*INT|I/E|INT|EXT|INTERIOR|EXTERIOR)\b\.?)[ \t]*[-–—:]?[ \t]*(.*)$",
    re.IGNORECASE | re.MULTILINE)
_MARKER = re.compile(r"^### SCENE (\d+)[ \t]*$", re.MULTILINE)
_TIME_WORDS = ["CONTINUOUS", "MORNING", "EVENING", "NIGHT", "DAWN", "DUSK", "DAY", "LATER", "SUNSET", "SUNRISE", "NOON"]
_TRANSITIONS = re.compile(r"^(FADE (IN|OUT)|CUT TO|DISSOLVE TO|SMASH CUT|MATCH CUT|THE END|INTERCUT|BACK TO|CONTINUED|TITLE)", re.I)


class BreakdownError(Exception):
    """Nothing to break down (no screenplay yet, empty document …): shown to the creator as is."""


# ---------------------------------------------------------------- splitting the script into scenes

@dataclass
class Block:
    heading: str
    text: str            # the heading line and everything up to the next heading

    @property
    def hash(self) -> str:
        return hashlib.sha256(_norm_text(self.text).encode()).hexdigest()[:16]

    @property
    def pages(self) -> float:
        return pages_of(self.text)


def _norm_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def text_hash(text: str) -> str:
    return hashlib.sha256(_norm_text(text).encode()).hexdigest()


def pages_of(text: str) -> float:
    """Length in pages, to the nearest eighth (how scripts are measured on a shoot)."""
    words = len(text.split())
    return max(0.125, round(words / WORDS_PER_PAGE * 8) / 8)


def split_scenes(text: str) -> list[Block]:
    """Scenes at their INT./EXT. headings. No headings (a story or treatment) → one block per ~page group."""
    marks = list(_HEADING.finditer(text))
    if not marks:
        return []
    blocks = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        body = text[m.start():end].strip()
        blocks.append(Block(heading=m.group(0).strip(), text=body))
    return blocks


def parse_heading(heading: str) -> tuple[str, str, str]:
    """"INT. MEERA'S HOUSE - KITCHEN - NIGHT" → ("INT", "MEERA'S HOUSE - KITCHEN", "NIGHT")."""
    m = _HEADING.match(heading)
    if not m:
        return "", heading.strip().upper(), ""
    kind = re.sub(r"[.\s]", "", m.group(1).upper())
    int_ext = "INT/EXT" if "/" in kind else ("EXT" if kind.startswith("EXT") else "INT")
    rest = m.group(2).strip().rstrip(".").upper()
    time = ""
    parts = [p.strip() for p in re.split(r"\s+[-–—]+\s+|\s*[-–—]{2,}\s*", rest) if p.strip()]
    if len(parts) > 1 and any(w in parts[-1] for w in _TIME_WORDS):
        time = next(w for w in _TIME_WORDS if w in parts[-1])
        parts = parts[:-1]
    return int_ext, " - ".join(parts) or rest, time


def chunk_blocks(blocks: list[Block]) -> list[list[tuple[int, Block]]]:
    """Consecutive scenes (with their numbers) grouped into AI calls of up to CHUNK_CHARS."""
    chunks: list[list[tuple[int, Block]]] = []
    size = 0
    for n, b in blocks_numbered(blocks):
        cost = min(len(b.text), CHUNK_CHARS)
        if chunks and size + cost <= CHUNK_CHARS:
            chunks[-1].append((n, b))
            size += cost
        else:
            chunks.append([(n, b)])
            size = cost
    return chunks


def blocks_numbered(blocks: list[Block]) -> list[tuple[int, Block]]:
    return list(enumerate(blocks, 1))


def chunk_prompt_text(chunk: list[tuple[int, Block]]) -> str:
    return "\n\n".join(f"### SCENE {n}\n{b.text[:CHUNK_CHARS]}" for n, b in chunk)


def chunk_text(text: str) -> list[str]:
    """Text without scene headings, in pieces of up to CHUNK_CHARS (split at blank lines)."""
    pieces, cur = [], ""
    for para in re.split(r"\n\s*\n", text):
        if cur and len(cur) + len(para) + 2 > CHUNK_CHARS:
            pieces.append(cur)
            cur = ""
        cur = f"{cur}\n\n{para}" if cur else para[:CHUNK_CHARS]
    if cur.strip():
        pieces.append(cur)
    return pieces


# ---------------------------------------------------------------- cleaning what the AI wrote

def _name(v: object) -> str:
    s = re.sub(r"\((?:V\.?O\.?|O\.?S\.?|O\.?C\.?|CONT'?D|CONTINUED|[^)]*)\)", "", str(v or ""))
    return re.sub(r"\s+", " ", s).strip(" .:-").upper()[:80]


def _text(v: object, limit: int = 300) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:limit]


def _strings(v: object, limit: int = 40) -> list[str]:
    if isinstance(v, str):
        v = [x for x in re.split(r"[,;\n]", v)]
    if not isinstance(v, list):
        return []
    out, seen = [], set()
    for x in v:
        s = _text(x.get("item") or x.get("name") if isinstance(x, dict) else x, 120)
        if s and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)
    return out[:limit]


def _category(v: object) -> str:
    s = _text(v, 40).lower()
    for c in REQUIREMENT_CATEGORIES:
        if s == c.lower() or s.rstrip("s") == c.lower().rstrip("s"):
            return c
    if "sfx" in s or "special" in s or "rain" in s or "fire" in s:
        return "Special effects"
    if "stunt" in s or "fight" in s:
        return "Stunts"
    if "vehicle" in s or "car" in s:
        return "Vehicles"
    return "Other"


def clean_scene(raw: dict, number: int, block: Block | None) -> dict:
    """One scene in the stored format, whatever shape the model used. The heading, place and time come
    from the script itself when it has a heading; the page count is measured from the text."""
    raw = raw if isinstance(raw, dict) else {}
    heading = block.heading if block else _text(raw.get("heading"), 200)
    int_ext, location, time = parse_heading(heading) if block else ("", "", "")
    ie = _text(raw.get("intExt"), 10).upper().replace(".", "")
    costumes = []
    for c in raw.get("costumes") or []:
        if isinstance(c, dict) and _text(c.get("item")):
            costumes.append({"character": _name(c.get("character")), "item": _text(c.get("item"), 160)})
        elif isinstance(c, str) and c.strip():
            costumes.append({"character": "", "item": _text(c, 160)})
    reqs = []
    for r in raw.get("requirements") or []:
        if isinstance(r, dict) and _text(r.get("item")):
            reqs.append({"category": _category(r.get("category")), "item": _text(r.get("item"), 160)})
        elif isinstance(r, str) and r.strip():
            reqs.append({"category": "Other", "item": _text(r, 160)})
    chars = []
    for c in raw.get("characters") or []:
        n = _name(c.get("name") if isinstance(c, dict) else c)
        if n and n not in chars:
            chars.append(n)
    return {
        "number": number,
        "heading": heading or _text(raw.get("location"), 200).upper() or f"SCENE {number}",
        "intExt": int_ext or (ie if ie in ("INT", "EXT", "INT/EXT") else ""),
        "location": location or _text(raw.get("location"), 160).upper(),
        "time": time or _text(raw.get("time"), 20).upper(),
        "summary": _text(raw.get("summary"), 400),
        "characters": chars[:40],
        "extras": _text(raw.get("extras"), 160),
        "props": _strings(raw.get("props")),
        "costumes": costumes[:40],
        "requirements": reqs[:40],
        "pages": block.pages if block else float(raw.get("pages") or 1),
        "hash": block.hash if block else "",
    }


# ---------------------------------------------------------------- whole-film lists

def _loc_key(s: dict) -> str:
    """Normalize a location name for deduplication. Keeps Unicode letters (Hindi, Tamil, etc.) and digits."""
    raw = (s.get("location") or "").strip()
    if not raw:
        return ""
    # Keep all Unicode word characters (letters from any script + digits) and collapse separators
    return re.sub(r"[^\w]+", " ", raw, flags=re.UNICODE).strip().upper()


def build(scenes: list[dict], cast: dict[str, str]) -> dict:
    """The breakdown: every scene, plus cast, locations, props, costumes and requirements across the film."""
    chars: dict[str, dict] = {}
    locs: dict[str, dict] = {}
    props: dict[str, dict] = {}
    costumes: dict[tuple, dict] = {}
    reqs: dict[tuple, dict] = {}
    for s in scenes:
        n, pages = s["number"], s.get("pages", 0)
        for c in s["characters"]:
            e = chars.setdefault(c, {"name": c, "description": cast.get(c, ""), "scenes": [], "pages": 0.0})
            e["scenes"].append(n)
            e["pages"] += pages
        if _loc_key(s):
            e = locs.setdefault(_loc_key(s), {"name": s["location"], "intExt": [], "times": [], "scenes": [], "pages": 0.0})
            e["scenes"].append(n)
            e["pages"] += pages
            if s["intExt"] and s["intExt"] not in e["intExt"]:
                e["intExt"].append(s["intExt"])
            if s["time"] and s["time"] not in e["times"]:
                e["times"].append(s["time"])
        for p in s["props"]:
            props.setdefault(p.lower(), {"name": p, "scenes": []})["scenes"].append(n)
        for c in s["costumes"]:
            costumes.setdefault((c["character"], c["item"].lower()), {**c, "scenes": []})["scenes"].append(n)
        for r in s["requirements"] + ([{"category": "Extras", "item": s["extras"]}] if s.get("extras") else []):
            reqs.setdefault((r["category"], r["item"].lower()), {**r, "scenes": []})["scenes"].append(n)
    pages = round(sum(s.get("pages", 0) for s in scenes), 3)
    for e in [*chars.values(), *locs.values()]:
        e["pages"] = round(e["pages"], 3)
    return {
        "scenes": scenes,
        "characters": sorted(chars.values(), key=lambda e: (-len(e["scenes"]), e["name"])),
        "locations": sorted(locs.values(), key=lambda e: (-len(e["scenes"]), e["name"])),
        "props": sorted(props.values(), key=lambda e: (e["scenes"][0], e["name"].lower())),
        "costumes": sorted(costumes.values(), key=lambda e: (e["character"], e["scenes"][0])),
        "requirements": sorted(reqs.values(), key=lambda e: (REQUIREMENT_CATEGORIES.index(e["category"]), e["scenes"][0])),
        "totals": totals(scenes, len(chars), len(locs), pages),
    }


def shoot_days(pages: float) -> int:
    """Simple shoot-day estimate (backward-compatible)."""
    return max(1, math.ceil(pages / PAGES_PER_DAY)) if pages else 0


def shoot_days_estimate(scenes: list[dict], pages: float, locations: int) -> dict:
    """Realistic min/recommended/max shooting day estimates based on scene complexity.

    Factors: pages, scene count, location count, cast size, day/night ratio,
    interior/exterior ratio, stunts, VFX, travel between locations.
    """
    if not pages:
        return {"min": 0, "recommended": 0, "max": 0, "reasoning": "No pages to estimate",
                "factors": {}}

    total_scenes = len(scenes)
    # Base: pages / pages-per-day (Indian productions average 3–5 pages/day)
    base_days = math.ceil(pages / PAGES_PER_DAY)

    # Complexity factors
    night_scenes = sum(1 for s in scenes if s.get("time") in NIGHT_TIMES)
    ext_scenes = sum(1 for s in scenes if s.get("intExt") in ("EXT", "INT/EXT"))
    costly_reqs = [r for s in scenes for r in s.get("requirements", []) if r.get("category") in COSTLY]
    stunt_scenes = sum(1 for s in scenes for r in s.get("requirements", []) if r.get("category") == "Stunts")
    vfx_scenes = sum(1 for s in scenes for r in s.get("requirements", []) if r.get("category") == "VFX")
    unique_cast = set()
    for s in scenes:
        unique_cast.update(s.get("characters", []))
    cast_count = len(unique_cast)

    # Night scenes take ~30% longer (lighting setup, crew fatigue, restricted hours)
    night_ratio = night_scenes / max(1, total_scenes)
    night_overhead_days = math.ceil(base_days * night_ratio * 0.30)

    # Exterior scenes: weather contingency (Indian monsoon, summer heat)
    ext_ratio = ext_scenes / max(1, total_scenes)
    weather_days = math.ceil(base_days * ext_ratio * 0.15)

    # Location moves: each company move costs ~half a day (packing, travel, setup)
    location_moves = max(0, locations - 1)
    move_days = math.ceil(location_moves * 0.5)

    # Stunt/action sequences need dedicated days (rehearsal + safety + shoot)
    stunt_days = min(5, math.ceil(stunt_scenes * 0.5)) if stunt_scenes else 0

    # VFX-heavy scenes need additional setup time (green screen, tracking markers)
    vfx_days = min(3, math.ceil(vfx_scenes * 0.3)) if vfx_scenes else 0

    # Large cast scenes slow down (more setups, costume, makeup)
    cast_overhead = 1 if cast_count > 15 else 0

    recommended = max(1, base_days + night_overhead_days + weather_days + move_days
                       + stunt_days + vfx_days + cast_overhead)
    min_days = max(1, math.ceil(recommended * 0.75))   # aggressive schedule (experienced crew)
    max_days = math.ceil(recommended * 1.35)            # comfortable with contingency

    factors = {
        "baseDays": base_days, "pages": round(pages, 1), "pagesPerDay": PAGES_PER_DAY,
        "totalScenes": total_scenes, "nightScenes": night_scenes, "exteriorScenes": ext_scenes,
        "locations": locations, "castMembers": cast_count,
        "stuntScenes": stunt_scenes, "vfxScenes": vfx_scenes,
        "nightOverheadDays": night_overhead_days, "weatherDays": weather_days,
        "moveDays": move_days, "stuntDays": stunt_days, "vfxDays": vfx_days,
    }

    parts = [f"{base_days} base days from {pages:.1f} pages ({PAGES_PER_DAY} pages/day)"]
    if night_overhead_days:
        parts.append(f"+{night_overhead_days}d for {night_scenes} night scenes")
    if weather_days:
        parts.append(f"+{weather_days}d weather contingency ({ext_scenes} exteriors)")
    if move_days:
        parts.append(f"+{move_days}d for {location_moves} location moves")
    if stunt_days:
        parts.append(f"+{stunt_days}d for stunts/action")
    if vfx_days:
        parts.append(f"+{vfx_days}d for VFX setup")
    if cast_overhead:
        parts.append(f"+{cast_overhead}d large cast overhead ({cast_count} members)")

    return {"min": min_days, "recommended": recommended, "max": max_days,
            "reasoning": "; ".join(parts), "factors": factors}


def production_phases(shooting_days: int) -> dict:
    """Estimate pre-production, principal photography, and post-production durations in weeks."""
    shoot_weeks = max(1, math.ceil(shooting_days / 5))
    return {
        "preProduction": {"weeks": max(2, shoot_weeks * 2), "notes": "Location scouting, casting, crew hiring, rehearsals"},
        "principalPhotography": {"weeks": shoot_weeks, "notes": f"Based on {shooting_days} shooting days, 5-day weeks"},
        "postProduction": {"weeks": max(4, shoot_weeks * 3), "notes": "Editing, color grading, sound design, VFX, music"},
    }


def totals(scenes: list[dict], characters: int, locations: int, pages: float) -> dict:
    estimate = shoot_days_estimate(scenes, pages, locations)
    return {
        "scenes": len(scenes), "pages": pages, "characters": characters, "locations": locations,
        "dayScenes": sum(1 for s in scenes if s["time"] and s["time"] not in NIGHT_TIMES),
        "nightScenes": sum(1 for s in scenes if s["time"] in NIGHT_TIMES),
        "interiors": sum(1 for s in scenes if s["intExt"] == "INT"),
        "exteriors": sum(1 for s in scenes if s["intExt"] in ("EXT", "INT/EXT")),
        "shootDays": estimate["recommended"],
        "pagesPerDay": PAGES_PER_DAY,
        "shootDaysEstimate": estimate,
        "productionPhases": production_phases(estimate["recommended"]),
    }


# ---------------------------------------------------------------- revision intelligence

def _align(old: list[dict], new: list[dict]) -> tuple[list[tuple[dict, dict]], list[dict], list[dict], list[tuple[dict, dict]]]:
    """(unchanged pairs, added, removed, changed pairs). Scenes are matched by their text, then by place."""
    sm = difflib.SequenceMatcher(a=[s.get("hash") or s["heading"] for s in old],
                                 b=[s.get("hash") or s["heading"] for s in new], autojunk=False)
    same, added, removed, changed = [], [], [], []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            same += list(zip(old[i1:i2], new[j1:j2]))
            continue
        olds, news = list(old[i1:i2]), list(new[j1:j2])
        # A rewritten scene usually keeps its place: same place and time first, then the same place at another time
        for same_time in (True, False):
            for n in list(news):
                match = next((o for o in olds if _loc_key(o) and _loc_key(o) == _loc_key(n)
                              and (o["time"] == n["time"] or not same_time)), None)
                if match is not None:
                    olds.remove(match)
                    news.remove(n)
                    changed.append((match, n))
        # A scene moved somewhere else still shares its people; a scene with nothing in common is a cut and a new one
        for n in list(news):
            match = next((o for o in olds if set(o["characters"]) & set(n["characters"])), None)
            if match is not None:
                olds.remove(match)
                news.remove(n)
                changed.append((match, n))
        added += news
        removed += olds
    return same, added, removed, changed


def _set_diff(before: list[str], after: list[str]) -> tuple[list[str], list[str]]:
    b, a = {x.lower(): x for x in before}, {x.lower(): x for x in after}
    return [a[k] for k in a if k not in b], [b[k] for k in b if k not in a]


def _scene_changes(o: dict, n: dict) -> list[str]:
    out = []
    if _loc_key(o) != _loc_key(n):
        out.append(f"Location: {o['location'] or '—'} → {n['location'] or '—'}")
    if o["time"] != n["time"]:
        out.append(f"Time: {o['time'] or '—'} → {n['time'] or '—'}")
    plus, minus = _set_diff(o["characters"], n["characters"])
    if plus:
        out.append("Characters added: " + ", ".join(plus))
    if minus:
        out.append("Characters removed: " + ", ".join(minus))
    plus, minus = _set_diff(o["props"], n["props"])
    if plus or minus:
        out.append("Props: " + ", ".join([f"+{p}" for p in plus] + [f"−{p}" for p in minus]))
    plus, minus = _set_diff([r["item"] for r in o["requirements"]], [r["item"] for r in n["requirements"]])
    if plus or minus:
        out.append("Requirements: " + ", ".join([f"+{p}" for p in plus] + [f"−{p}" for p in minus]))
    if abs(o.get("pages", 0) - n.get("pages", 0)) >= 0.125:
        out.append(f"Length: {_eighths(o.get('pages', 0))} → {_eighths(n.get('pages', 0))} pages")
    return out or ["Action or dialogue rewritten"]


def _eighths(pages: float) -> str:
    whole, eighths = int(pages), round((pages - int(pages)) * 8)
    if eighths == 8:
        whole, eighths = whole + 1, 0
    return f"{whole} {eighths}/8" if whole and eighths else (f"{eighths}/8" if eighths else str(whole))


def _brief(s: dict) -> dict:
    return {"number": s["number"], "heading": s["heading"]}


def impact(old: dict, new: dict, from_version: int, to_version: int) -> dict:
    """What a revision changed: scenes, characters, locations, props, and what it means for budget and schedule."""
    same, added, removed, changed = _align(old.get("scenes", []), new.get("scenes", []))
    touched_new = added + [n for _, n in changed]
    touched_old = removed + [o for o, _ in changed]

    def entity(kind: str, key) -> dict:
        before = {key(e): e for e in old.get(kind, [])}
        after = {key(e): e for e in new.get(kind, [])}
        return {"added": [after[k]["name"] for k in after if k not in before],
                "removed": [before[k]["name"] for k in before if k not in after]}

    chars = entity("characters", lambda e: e["name"])
    locs = entity("locations", lambda e: re.sub(r"[^A-Z0-9]+", " ", e["name"].upper()).strip())
    affected_chars: dict[str, set] = {}
    for s in touched_new:
        for c in s["characters"]:
            affected_chars.setdefault(c, set()).add(s["number"])
    for s in touched_old:
        for c in s["characters"]:
            affected_chars.setdefault(c, set())
    affected_locs: dict[str, set] = {}
    for s in touched_new:
        if s["location"]:
            affected_locs.setdefault(s["location"], set()).add(s["number"])
    for s in touched_old:
        if s["location"]:
            affected_locs.setdefault(s["location"], set())
    props_plus, props_minus = _set_diff([p["name"] for p in old.get("props", [])], [p["name"] for p in new.get("props", [])])
    cost_plus, cost_minus = _set_diff([f"{c['character']}: {c['item']}".strip(": ") for c in old.get("costumes", [])],
                                      [f"{c['character']}: {c['item']}".strip(": ") for c in new.get("costumes", [])])
    old_reqs = {(r["category"], r["item"].lower()): r for r in old.get("requirements", [])}
    new_reqs = {(r["category"], r["item"].lower()): r for r in new.get("requirements", [])}
    req_plus = [new_reqs[k] for k in new_reqs if k not in old_reqs]
    req_minus = [old_reqs[k] for k in old_reqs if k not in new_reqs]

    t0, t1 = old.get("totals", {}), new.get("totals", {})
    production = {k: {"before": t0.get(k, 0), "after": t1.get(k, 0)}
                  for k in ("scenes", "pages", "shootDays", "characters", "locations", "nightScenes", "exteriors")}

    budget, schedule = [], []
    for name in locs["added"]:
        budget.append(f"New location “{name}”: location fee, permits and a unit move.")
        schedule.append(f"“{name}” needs to be scheduled (a new set-up or shoot day).")
    for name in locs["removed"]:
        budget.append(f"Location “{name}” is no longer used: cancel its booking and permits.")
        schedule.append(f"Days planned at “{name}” can be freed.")
    for name in chars["added"]:
        budget.append(f"New character {name}: casting, fee and costume.")
        schedule.append(f"Add {name}'s availability to the schedule.")
    for name in chars["removed"]:
        budget.append(f"{name} no longer appears: their fee and costume can be dropped.")
        schedule.append(f"Release {name}'s shoot dates.")
    for r in req_plus:
        if r["category"] in COSTLY:
            budget.append(f"New {r['category'].lower()} need: {r['item']} (scene {', '.join(map(str, r['scenes']))}).")
    for r in req_minus:
        if r["category"] in COSTLY:
            budget.append(f"No longer needed: {r['category'].lower()} — {r['item']}.")
    night = t1.get("nightScenes", 0) - t0.get("nightScenes", 0)
    if night:
        budget.append(f"{abs(night)} {'more' if night > 0 else 'fewer'} night scene{'s' if abs(night) != 1 else ''}: "
                      f"{'extra lighting and night rates' if night > 0 else 'less night lighting and overtime'}.")
    for o, n in changed:
        if o["time"] and n["time"] and o["time"] != n["time"]:
            schedule.append(f"Scene {n['number']} moved from {o['time']} to {n['time']}.")
        if _loc_key(o) and _loc_key(n) and _loc_key(o) != _loc_key(n):
            schedule.append(f"Scene {n['number']} moved from {o['location']} to {n['location']}.")
    pages_delta = round(t1.get("pages", 0) - t0.get("pages", 0), 3)
    if abs(pages_delta) >= 0.125:
        days = f" (about {t0.get('shootDays', 0)} → {t1.get('shootDays', 0)} shoot days)" if t0.get("shootDays") != t1.get("shootDays") else ""
        schedule.append(f"The script is {_eighths(abs(pages_delta))} page{'s' if abs(pages_delta) > 1 else ''} "
                        f"{'longer' if pages_delta > 0 else 'shorter'}{days}.")
        if t0.get("shootDays") != t1.get("shootDays"):
            budget.append(f"Shoot days change from about {t0.get('shootDays', 0)} to {t1.get('shootDays', 0)}: "
                          "crew, equipment and location days follow.")

    parts = []
    if changed:
        parts.append(f"{len(changed)} scene{'s' if len(changed) != 1 else ''} changed")
    if added:
        parts.append(f"{len(added)} added")
    if removed:
        parts.append(f"{len(removed)} removed")
    summary = (", ".join(parts).capitalize() + f". {len(affected_chars)} character{'s' if len(affected_chars) != 1 else ''} "
               f"and {len(affected_locs)} location{'s' if len(affected_locs) != 1 else ''} affected.") if parts \
        else "No scene changes since the previous breakdown."
    return {
        "fromVersion": from_version, "toVersion": to_version, "summary": summary,
        "scenes": {"added": [_brief(s) for s in added], "removed": [_brief(s) for s in removed],
                   "changed": [{**_brief(n), "before": o["number"], "changes": _scene_changes(o, n)}
                               for o, n in sorted(changed, key=lambda pair: pair[1]["number"])],
                   "unchanged": len(same)},
        "characters": {**chars, "affected": [{"name": k, "scenes": sorted(v)} for k, v in sorted(affected_chars.items())]},
        "locations": {**locs, "affected": [{"name": k, "scenes": sorted(v)} for k, v in sorted(affected_locs.items())]},
        "props": {"added": props_plus, "removed": props_minus},
        "costumes": {"added": cost_plus, "removed": cost_minus},
        "requirements": {"added": [f"{r['category']}: {r['item']}" for r in req_plus],
                         "removed": [f"{r['category']}: {r['item']}" for r in req_minus]},
        "production": production,
        "budget": budget,
        "schedule": schedule,
    }


# ---------------------------------------------------------------- where the script comes from

def film_screenplay(db: Session, project: Project) -> tuple[list[Block], str]:
    """The film's own screenplay as scenes: a full-length film's scene scripts, or the screenplay section."""
    from app.services.film_production import production_of
    prod = production_of(db, project.id)
    if prod is not None and any(sc.script.strip() for sc in prod.scenes):
        blocks = []
        for sc in prod.scenes:
            text = sc.script.strip() or sc.summary.strip()
            m = _HEADING.search(text)
            heading = m.group(0).strip() if m else (sc.location or sc.title or f"Scene {sc.number}").upper()
            blocks.append(Block(heading=heading, text=text if m else f"{heading}\n{text}"))
        return blocks, "\n\n".join(b.text for b in blocks)
    text = ((project.memory or {}).get("screenplay") or "").strip()
    return split_scenes(text), text


def source_material(db: Session, project: Project, source: str, document_id: str | None) -> tuple[list[Block], str, str]:
    """(scenes, full text, name of the source). Raises BreakdownError when there's nothing to read."""
    if source == "document":
        doc = db.get(ProjectDocument, document_id) if document_id else None
        if doc is None or doc.project_id != project.id:
            raise BreakdownError("That file isn't attached to this film any more.")
        text = (doc.extracted_text or "").strip()
        if len(text.split()) < 20:
            raise BreakdownError(f"“{doc.filename}” has no readable script text. Upload the screenplay as PDF, Word or text.")
        text = text[:MAX_SOURCE_CHARS]
        return split_scenes(text), text, doc.filename
    blocks, text = film_screenplay(db, project)
    if len(text.split()) < 20:
        raise BreakdownError("This film has no screenplay yet. Write it with the AI Director, or upload a screenplay file.")
    return blocks, text[:MAX_SOURCE_CHARS], "Film screenplay"


def latest(db: Session, project_id: str) -> ScriptBreakdown | None:
    return db.scalars(select(ScriptBreakdown).where(ScriptBreakdown.project_id == project_id)
                      .order_by(ScriptBreakdown.version.desc())).first()


def is_stale(db: Session, project: Project, row: ScriptBreakdown) -> bool:
    """The film's screenplay changed since this breakdown (only for breakdowns of the film's own screenplay)."""
    if row.source != "screenplay":
        return False
    _, text = film_screenplay(db, project)
    return bool(text.strip()) and text_hash(text[:MAX_SOURCE_CHARS]) != row.source_hash


# ---------------------------------------------------------------- the job

async def task_breakdown(db: Session, job: AIJob, project: Project) -> dict:
    from app.providers import story_provider
    from app.services.pipeline import NeedsReview, record_usage, set_progress, with_retry

    source, document_id = job.params.get("source", "screenplay"), job.params.get("documentId")
    try:
        blocks, text, name = source_material(db, project, source, document_id)
    except BreakdownError as e:
        raise NeedsReview(str(e)) from e
    prev = latest(db, project.id)
    reuse = {s["hash"]: s for s in (prev.data.get("scenes", []) if prev else []) if s.get("hash")}
    cast: dict[str, str] = {c["name"]: c.get("description", "") for c in (prev.data.get("characters", []) if prev else [])}
    provider = story_provider()
    scenes: list[dict] = []

    if blocks:
        todo = [b for b in blocks if b.hash not in reuse]
        chunks = chunk_blocks(blocks)
        written: dict[int, dict] = {}
        pending = [c for c in chunks if any(b.hash not in reuse for _, b in c)]
        for i, chunk in enumerate(pending, 1):
            ask = [(n, b) for n, b in chunk if b.hash not in reuse]
            set_progress(db, job, f"Reading scenes {ask[0][0]}–{ask[-1][0]} of {len(blocks)}", 5 + round(85 * (i - 1) / max(1, len(pending))))
            res = await with_retry(lambda ask=ask: provider.break_down_script(chunk_prompt_text(ask), first_scene=ask[0][0], numbered=True), job, db)
            record_usage(db, job, res)
            data = res.data if isinstance(res.data, dict) else {}
            got = [s for s in data.get("scenes") or [] if isinstance(s, dict)]
            by_number = {}
            for s in got:
                try:
                    by_number[int(s.get("number"))] = s
                except (TypeError, ValueError):
                    pass
            for k, (n, _) in enumerate(ask):  # numbers the model skipped: take its entries in order
                written[n] = by_number.get(n) or (got[k] if len(got) == len(ask) else {})
            for c in data.get("cast") or []:
                if isinstance(c, dict) and _name(c.get("name")) and _text(c.get("description")):
                    cast[_name(c.get("name"))] = _text(c.get("description"), 200)
        for n, b in blocks_numbered(blocks):
            if b.hash in reuse:
                scenes.append({**reuse[b.hash], "number": n})
            else:
                scenes.append(clean_scene(written.get(n, {}), n, b))
        reused = len(blocks) - len(todo)
    else:  # no scene headings (a story or treatment): the model finds the scenes itself
        pieces = chunk_text(text)
        for i, piece in enumerate(pieces, 1):
            set_progress(db, job, f"Reading part {i} of {len(pieces)}", 5 + round(85 * (i - 1) / len(pieces)))
            first = len(scenes) + 1
            res = await with_retry(lambda piece=piece, first=first: provider.break_down_script(piece, first_scene=first, numbered=False), job, db)
            record_usage(db, job, res)
            data = res.data if isinstance(res.data, dict) else {}
            for s in data.get("scenes") or []:
                if isinstance(s, dict):
                    scenes.append(clean_scene(s, len(scenes) + 1, None))
            for c in data.get("cast") or []:
                if isinstance(c, dict) and _name(c.get("name")) and _text(c.get("description")):
                    cast[_name(c.get("name"))] = _text(c.get("description"), 200)
        reused = 0
    if not scenes:
        raise NeedsReview("No scenes were found in the script. Check that it's a screenplay with scene headings (INT. / EXT.).")

    set_progress(db, job, "Building the cast, locations and props lists", 92)
    data = build(scenes, cast)
    version = (db.scalar(select(func.max(ScriptBreakdown.version)).where(ScriptBreakdown.project_id == project.id)) or 0) + 1
    user = db.get(User, job.user_id)
    row = ScriptBreakdown(project_id=project.id, version=version, source=source, document_id=document_id if source == "document" else None,
                          source_name=name, source_hash=text_hash(text), data=data,
                          impact=impact(prev.data, data, prev.version, version) if prev else {},
                          created_by=user.email if user else "")
    db.add(row)
    db.commit()
    return {"version": version, "scenes": len(scenes), "reused": reused}


# ---------------------------------------------------------------- offline breakdown (mock provider, tests)

_PROP_WORDS = ["phone", "letter", "gun", "knife", "car keys", "keys", "camera", "photo", "photograph", "suitcase", "bag",
               "ring", "necklace", "book", "diary", "laptop", "bottle", "glass", "cup", "umbrella", "violin", "guitar",
               "money", "cash", "map", "candle", "lamp", "mirror", "flowers", "garland", "bicycle", "motorbike", "notebook"]
_REQ_WORDS = {"rain": ("Special effects", "Rain"), "fire": ("Special effects", "Fire"), "smoke": ("Special effects", "Smoke"),
              "explosion": ("VFX", "Explosion"), "fight": ("Stunts", "Fight"), "falls": ("Stunts", "Fall"),
              "chase": ("Stunts", "Chase"), "car": ("Vehicles", "Car"), "bus": ("Vehicles", "Bus"), "auto": ("Vehicles", "Auto-rickshaw"),
              "dog": ("Animals", "Dog"), "horse": ("Animals", "Horse"), "crowd": ("Extras", "Crowd"), "song": ("Music", "Song playback"),
              "blood": ("Makeup", "Blood"), "wound": ("Makeup", "Wound")}


def heuristic_scene(text: str, number: int) -> dict:
    """A plain reading of one scene (no AI): cue names, a few common props and needs. For offline use."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    heading = lines[0] if lines and _HEADING.match(lines[0]) else ""
    body = "\n".join(lines[1:] if heading else lines)
    # Extract location, intExt, time from the heading (so even without clean_scene these are populated)
    int_ext, location, time = parse_heading(heading) if heading else ("", "", "")
    chars = []
    for ln in lines[1:] if heading else lines:
        cue = _name(ln)
        if (2 <= len(cue) <= 30 and ln.upper() == ln and re.fullmatch(r"[A-Z][A-Z .'\-]*", cue)
                and not _HEADING.match(ln) and not _TRANSITIONS.match(ln) and cue not in chars):
            chars.append(cue)
    low = body.lower()
    props = [w for w in _PROP_WORDS if re.search(rf"\b{re.escape(w)}\b", low)]
    reqs = [{"category": c, "item": i} for w, (c, i) in _REQ_WORDS.items() if re.search(rf"\b{w}\b", low)]
    first = next((ln for ln in (lines[1:] if heading else lines) if ln.upper() != ln), "")
    return {"number": number, "heading": heading, "intExt": int_ext, "location": location, "time": time,
            "summary": first[:200], "characters": chars,
            "props": props, "costumes": [], "requirements": reqs, "extras": ""}


def heuristic_breakdown(text: str, first_scene: int, numbered: bool) -> dict:
    if numbered:
        parts = _MARKER.split(text)
        scenes = [heuristic_scene(parts[i + 1], int(parts[i])) for i in range(1, len(parts) - 1, 2)]
    else:
        blocks = split_scenes(text) or [Block(heading="", text=text)]
        scenes = [heuristic_scene(b.text, first_scene + i) for i, b in enumerate(blocks)]
    return {"scenes": scenes, "cast": []}
