"""Mock providers — deterministic, free, no network. Used by default and in tests."""

import copy
import json
import math
import struct
from html import escape
from pathlib import Path

from app.providers.base import ImageProvider, ProviderResult, StoryProvider, STTProvider, TTSProvider, VideoProvider

SAMPLE = json.loads((Path(__file__).parent / "data" / "sample_film.json").read_text(encoding="utf-8"))

SAMPLE_LYRICS = {
    "title": "Between the Rests",
    "style": "Dark Classical",
    "verse": "Between the rests, I still remain\nIn the silence after rain\nEvery measure, every note\nThe words that you could never quote",
    "preChorus": "Listen close — the score explains\nWhat the living can't contain",
    "chorus": "I am the music in the walls\nThe echo down your hallway's halls\nPlay the final page and see\nI never left — I cannot leave",
    "bridge": "Andante — slow, like grief descends\nFortissimo — where longing ends",
}


MOCK_SONG_STYLES = ["Love Ballad", "Folk Chorus", "Farewell Lament", "Dance Number"]


class MockStory(StoryProvider):
    async def break_down_script(self, text, *, first_scene, numbered):
        from app.services.breakdown import heuristic_breakdown
        return ProviderResult(heuristic_breakdown(text, first_scene, numbered), provider="mock")

    async def write_treatment(self, bible, *, minutes, language):
        return await _mock_treatment(bible, minutes)

    async def outline_scenes(self, bible, *, first, last, total, target_seconds, story_so_far, language):
        return await _mock_outline(bible, first, last, total, target_seconds)

    async def break_down_scene(self, bible, scene, *, total, shot_count, shot_seconds, previous, next_scene, language, direction=""):
        res = await _mock_breakdown(scene, shot_count, shot_seconds,
                                    {c["name"]: c["language"] for c in bible.get("characters", []) if c.get("language")})
        if direction:  # stand-in for the AI following the creator's direction
            mark = f" [Revised: {direction.splitlines()[0][:60]}]"
            res.data["script"] += mark
            for s in res.data["shots"]:
                s["description"] += mark
        return res

    async def plan_film(self, brief: dict) -> ProviderResult:
        if "[slow]" in str(brief.get("prompt", "")):  # lets tests refresh the page while a film is being written
            import asyncio
            await asyncio.sleep(6)
        film = copy.deepcopy(SAMPLE)
        if brief.get("genres"):
            film["genre"] = " / ".join(brief["genres"][:2])
        film["dialogue"] = [
            {"character": "Elena", "text": "Thomas… you told me the score was finished.", "tone": "Grief"},
            {"character": "Elena", "text": "The notation changed. This isn't what I wrote.", "tone": "Horror"},
        ]
        film["lyrics"] = copy.deepcopy(SAMPLE_LYRICS)
        film["songs"] = [{**copy.deepcopy(SAMPLE_LYRICS), "title": f"Song {n}", "style": style, "scene": n, "singer": ""}
                         for n, style in zip(range(2, int(brief.get("songs") or 1) + 1), MOCK_SONG_STYLES * 4)]
        _mock_families(film, str(brief.get("prompt", "")), brief.get("language") or "en")
        return ProviderResult(film, provider="mock", model="sample-film")

    async def write_part(self, brief: dict, part: str) -> ProviderResult:
        """Offline: the sample film's story, screenplay or songs (only that part)."""
        from app.services.one_part import PART_FIELDS
        film = (await self.plan_film(brief)).data
        if part == "lyrics":
            moments = ["Opening", "The first meeting", "Leaving home", "The climax", "The ending", "A memory", "The festival", "Farewell"]
            songs = [film["lyrics"], *film["songs"]]
            for song, moment in zip(songs, moments):
                song["moment"] = moment
                song.pop("scene", None)
            film["lyrics"], film["songs"] = songs[0], songs[1:]
        return ProviderResult({k: film[k] for k in PART_FIELDS[part] if k in film}, provider="mock", model="sample-film")

    async def translate_film(self, memory: dict, language: str) -> ProviderResult:
        # No translation without a model: keep the text and mark the title so the version is recognisable.
        from app.services.languages import native_name
        film = copy.deepcopy(memory)
        film["title"] = f"{film.get('title', 'Untitled')} ({native_name(language)})"
        return ProviderResult(film, provider="mock", model="echo")

    # --- AI-enhanced production features (mock) ---

    async def analyze_songs(self, screenplay: str, *, title: str, genre: str, tone: str, language: str) -> ProviderResult:
        songs = [
            {"title": "Theme of the Heart", "purpose": "Theme Song", "mood": "Hopeful yet melancholic",
             "moment": "Opening credits", "style": "Soft Ballad", "singer": "Narrator",
             "sceneDescription": "Sets the emotional tone for the entire film"},
            {"title": "Shadows Fall", "purpose": "Emotional Peak", "mood": "Dark and intense",
             "moment": "The revelation scene", "style": "Orchestral Drama", "singer": "Chorus",
             "sceneDescription": "Accompanies the major twist in the story"},
            {"title": "Light Returns", "purpose": "Resolution", "mood": "Uplifting",
             "moment": "Final scene / Closing credits", "style": "Folk Chorus", "singer": "Narrator",
             "sceneDescription": "Brings emotional closure to the story"},
        ]
        return ProviderResult({"totalSongs": 3, "reasoning": "The film's emotional arc supports three key musical moments.",
                               "songs": songs}, provider="mock", model="echo")

    async def suggest_locations(self, locations: list[dict], *, country: str, state: str, city: str,
                                genre: str, tone: str) -> ProviderResult:
        suggestions = []
        for loc in locations[:10]:
            suggestions.append({
                "scriptLocation": loc.get("name", "Unknown"),
                "suggestions": [{"name": f"Suggested location near {city}", "address": f"{city}, {state}",
                                 "reason": f"Matches the visual requirements for {loc.get('name', '')}",
                                 "permitNotes": "Standard filming permit required", "estimatedCostLevel": "medium"}]
            })
        days = max(5, len(locations) * 2)
        return ProviderResult({
            "locationSuggestions": suggestions,
            "shootingDays": {"min": max(3, days - 3), "recommended": days, "max": days + 5,
                             "reasoning": f"Based on {len(locations)} locations and scene complexity"},
            "productionPhases": {
                "preProduction": {"weeks": 4, "notes": "Location scouting, casting, crew hiring"},
                "principalPhotography": {"weeks": max(1, days // 5), "notes": "Based on shooting schedule"},
                "postProduction": {"weeks": 6, "notes": "Editing, color grading, sound design, VFX"}
            },
            "shootingSchedule": [{"locationGroup": loc.get("name", "Location"), "scriptLocations": [loc.get("name", "")],
                                  "scenes": loc.get("scenes", [])[:3], "estimatedDays": 2,
                                  "notes": "Group nearby scenes"} for loc in locations[:8]]
        }, provider="mock", model="echo")

    async def generate_budget(self, *, title: str, genre: str, language: str, total_scenes: int,
                              total_pages: float, shooting_days: int, cast_count: int,
                              location_count: int, locations: str, cast: str,
                              production_base: str, currency: str) -> ProviderResult:
        base = shooting_days * 50000
        scenarios = []
        for level, label, mult in [("low", "Low Budget", 0.5), ("standard", "Standard", 1.0), ("high", "High Budget", 2.0)]:
            total_budget = int(base * mult)
            desc = "Indie" if level == "low" else "Professional" if level == "standard" else "Premium"
            scenarios.append({
                "level": level,
                "label": label,
                "totalBudget": total_budget,
                "currency": currency,
                "assumptions": f"{desc} production with {shooting_days} shoot days in {production_base}",
                "categories": [
                    {"name": cat, "subtotal": int(total_budget * pct), "items": [
                        {"name": f"{cat} - General",
                         "quantity": 1, "unit": "flat", "rate": int(total_budget * pct), "total": int(total_budget * pct),
                         "rateRequired": False, "notes": ""}
                    ]} for cat, pct in [
                        ("Story & Rights", 0.03), ("Producers & Direction", 0.08), ("Cast & Talent", 0.15),
                        ("Extras & Stand-ins", 0.02), ("Crew & Labor", 0.12), ("Production Design", 0.05),
                        ("Art & Set Construction", 0.04), ("Costumes & Wardrobe", 0.03), ("Camera & Equipment", 0.08),
                        ("Lighting & Electrical", 0.05), ("Sound & Music", 0.06), ("Locations & Permits", 0.07),
                        ("Transportation & Travel", 0.07), ("Post-Production", 0.15),
                    ]
                ]
            })
        return ProviderResult({"scenarios": scenarios, "recommendations": [
            f"Recommended budget for {shooting_days} shoot days with {cast_count} cast members",
            "Consider weather cover days in the schedule"]}, provider="mock", model="echo")

    async def generate_production_plan(self, *, title: str, genre: str, total_scenes: int,
                                       shooting_days: int, cast_count: int, location_count: int,
                                       locations: str, cast: str, budget_status: str) -> ProviderResult:
        from datetime import date, timedelta
        today = date.today()
        prod_weeks = max(1, shooting_days // 5)

        def _date(week_offset: int) -> str:
            return (today + timedelta(weeks=week_offset)).isoformat()

        return ProviderResult({
            "overview": {
                "totalDuration": f"{prod_weeks + 16} weeks",
                "startDate": _date(-6),
                "endDate": _date(prod_weeks + 10),
                "summary": f"Production plan for '{title}' — a {genre} film with {total_scenes} scenes across {location_count} locations.",
            },
            "milestones": [
                {"name": "Script Lock", "phase": "pre_production", "targetDate": _date(-6), "dependencies": [], "status": "pending"},
                {"name": "Cast Finalized", "phase": "pre_production", "targetDate": _date(-4), "dependencies": ["Script Lock"], "status": "pending"},
                {"name": "Locations Secured", "phase": "pre_production", "targetDate": _date(-3), "dependencies": ["Script Lock"], "status": "pending"},
                {"name": "Principal Photography Begins", "phase": "production", "targetDate": _date(0), "dependencies": ["Cast Finalized", "Locations Secured"], "status": "pending"},
                {"name": "Principal Photography Wraps", "phase": "production", "targetDate": _date(prod_weeks), "dependencies": ["Principal Photography Begins"], "status": "pending"},
                {"name": "Rough Cut", "phase": "post_production", "targetDate": _date(prod_weeks + 4), "dependencies": ["Principal Photography Wraps"], "status": "pending"},
                {"name": "Final Delivery", "phase": "post_production", "targetDate": _date(prod_weeks + 10), "dependencies": ["Rough Cut"], "status": "pending"},
            ],
            "tasks": [
                {"title": "Location scouting", "description": "Scout and secure all filming locations", "department": "Production", "phase": "pre_production", "priority": "high", "assignee": "Location Manager", "dueDate": _date(-5)},
                {"title": "Casting sessions", "description": "Auditions for supporting roles and extras", "department": "Casting", "phase": "pre_production", "priority": "high", "assignee": "Casting Director", "dueDate": _date(-4)},
                {"title": "Crew hiring", "description": "Hire department heads and key crew", "department": "Production", "phase": "pre_production", "priority": "high", "assignee": "Line Producer", "dueDate": _date(-3)},
                {"title": "Equipment rental", "description": "Secure camera, lighting, and sound equipment", "department": "Camera", "phase": "pre_production", "priority": "medium", "assignee": "DOP", "dueDate": _date(-2)},
                {"title": "Wardrobe prep", "description": "Design and procure costumes", "department": "Wardrobe", "phase": "pre_production", "priority": "medium", "assignee": "Costume Designer", "dueDate": _date(-1)},
                {"title": "Edit assembly", "description": "Rough cut assembly from dailies", "department": "Post-Production", "phase": "post_production", "priority": "high", "assignee": "Editor", "dueDate": _date(prod_weeks + 3)},
                {"title": "Color grading", "description": "Color correction and grading", "department": "Post-Production", "phase": "post_production", "priority": "medium", "assignee": "Colorist", "dueDate": _date(prod_weeks + 6)},
                {"title": "Sound design", "description": "Sound effects, foley, and mixing", "department": "Sound", "phase": "post_production", "priority": "medium", "assignee": "Sound Designer", "dueDate": _date(prod_weeks + 7)},
            ],
            "shootSchedule": [{"day": i + 1, "date": (today + timedelta(days=i)).isoformat(),
                               "location": f"Location {(i % max(1, location_count)) + 1}",
                               "scenes": [i * 2 + 1, i * 2 + 2], "callTime": "06:00", "estimatedWrap": "18:00",
                               "notes": ""} for i in range(min(shooting_days, 20))],
            "risks": [
                {"risk": "Weather delays for exterior shoots", "severity": "medium", "mitigation": "Build 2 weather cover days", "phase": "production"},
                {"risk": "Cast scheduling conflicts", "severity": "high", "mitigation": "Confirm availability before locking schedule", "phase": "pre_production"},
                {"risk": "Budget overrun on locations", "severity": "medium", "mitigation": "Have backup locations identified", "phase": "pre_production"},
            ],
            "approvals": [
                {"title": "Final shooting schedule", "description": "Approve the complete day-by-day shooting schedule", "requiredFrom": "Production", "deadline": _date(-1), "status": "pending"},
                {"title": "Budget sign-off", "description": "Final budget approval before production begins", "requiredFrom": "Finance", "deadline": _date(-1), "status": "pending"},
                {"title": "Location permits", "description": "All filming permits secured and verified", "requiredFrom": "Locations", "deadline": _date(-2), "status": "pending"},
            ]
        }, provider="mock", model="echo")

    async def edit(self, memory: dict, target: str, instruction: str, *, language: str = "en") -> ProviderResult:
        value = copy.deepcopy(memory.get(target))
        if target == "characters" and isinstance(value, list):
            # Deterministic stand-ins for the AI: "Add one new character: …" and "Rewrite only the character with id "N" …"
            import re
            if instruction.startswith("Add one new character"):
                idea = instruction.split(":", 1)[-1].split(". Write", 1)[0].strip() or "a new character"
                value.append({"id": str(len(value) + 1), "name": idea.split(",")[0][:40].strip().title() or "New Character",
                              "role": "Supporting", "age": "", "personality": idea, "appearance": f"Look inspired by: {idea}",
                              "arc": "", "relationships": ""})
            elif m := re.search(r'id "([^"]+)"', instruction):
                for c in value:
                    if str(c.get("id")) == m.group(1):
                        c["personality"] = f"{c.get('personality', '')} [Revised: {instruction[:60]}]"
            return ProviderResult(value, provider="mock", model="echo")
        if target in ("dialogue", "shots") and isinstance(value, list):
            # Stand-ins for the AI: "Add N more…" appends; a targeted rewrite ("line 2", 'id "3"') marks that item.
            import re
            key = "text" if target == "dialogue" else "description"
            if instruction.lower().startswith(("add", "write")) and target == "dialogue":
                who = value[0]["character"] if value else "Narrator"
                scene = re.search(r"scene (\d+)", instruction)
                value.append({"character": who, "text": f"[New line: {instruction[:50]}]", "tone": "New",
                              **({"scene": int(scene.group(1))} if scene else {})})
            else:
                m = re.search(r'(?:line |id ")(\d+)', instruction)
                for i, item in enumerate(value):
                    if not m or str(i + 1) == m.group(1) or str(item.get("id")) == m.group(1):
                        item[key] = f"{item.get(key, '')} [Revised: {instruction[:50]}]"
            return ProviderResult(value, provider="mock", model="echo")
        if target == "lyrics":
            value = value or copy.deepcopy(SAMPLE_LYRICS)
            if instruction and memory.get(target):
                value["verse"] = f"{value.get('verse', '')}\n[Revised: {instruction}]"
            return ProviderResult(value, provider="mock", model="echo")
        if isinstance(value, str) and instruction:
            value = f"{value}\n\n[Revised: {instruction}]"
        return ProviderResult(value, provider="mock", model="echo")


_MOCK_LANGS = {"punjabi": "pa", "tamil": "ta", "hindi": "hi", "telugu": "te", "kannada": "kn", "malayalam": "ml",
               "bengali": "bn", "marathi": "mr", "gujarati": "gu", "english": "en"}


def _mock_families(film: dict, prompt: str, film_language: str) -> None:
    """Stand-in for the AI reading "a Punjabi family and a Tamil family": two families, each speaking its language;
    their lines are marked with that language and keep the original as the subtitle."""
    import re
    found = [code for word, code in sorted(((m.start(), _MOCK_LANGS[m.group(1)]) for m in
                                            re.finditer(r"\b(" + "|".join(_MOCK_LANGS) + r")\b", prompt.lower())))]
    langs = list(dict.fromkeys(found))
    if len(langs) < 2 or "famil" not in prompt.lower():
        return
    chars = film["characters"]
    half = (len(chars) + 1) // 2
    for i, c in enumerate(chars):
        lang = langs[0] if i < half else langs[1]
        c["family"] = f"{c['name'].split()[-1]} family" if i < half else f"{chars[half]['name'].split()[-1]} family"
        c["language"] = "" if lang == film_language else lang
    speaks = {c["name"].split()[0]: c["language"] for c in chars}
    for line in film["dialogue"]:
        lang = speaks.get(str(line.get("character", "")).split()[0], "")
        if lang:
            line["subtitle"], line["language"], line["text"] = line["text"], lang, f"({lang}) {line['text']}"


# Long-film mock: a deterministic outline and shot list, so the whole pipeline runs without a story model
# Offline long-film writer: deterministic, but reads like a real outline and script (used without a story model,
# in tests and in the demo recording). Built from the film's own characters, logline and locations.
_MOCK_BEATS = [
    ("arrives", "{a} arrives, and the silence of the place feels heavier than {a} remembered."),
    ("finds a clue", "{a} finds something that should not be there — and {b} sees it too."),
    ("argues", "{a} and {b} argue; old resentments surface that neither has said out loud before."),
    ("is followed", "Someone is watching. {a} senses it but cannot prove it."),
    ("hides the truth", "{a} hides what really happened, even from {b}."),
    ("confesses", "{a} finally tells {b} the truth, and nothing between them is the same."),
    ("is trapped", "Everything closes in on {a}; there is no easy way out."),
    ("breaks free", "{a} breaks free, with {b}'s help, at a cost neither expected."),
    ("faces the truth", "{a} faces what was hidden all along."),
    ("makes a choice", "{a} makes the choice that decides how this story ends."),
]
_MOCK_LOCATIONS = ["INT. HOUSE — NIGHT", "EXT. STREET — DAY", "INT. OLD HALL — DUSK"]
_MOCK_LINES = [
    "I keep telling myself it's nothing. It isn't.",
    "You heard it too, didn't you?",
    "We can't go back now.",
    "Tell me the truth — all of it.",
    "Not here. Not tonight.",
    "Whatever happens, we do this together.",
    "I should have listened to you.",
    "Look at this. It changes everything.",
]


def mock_line_text(scene: int, shot: int) -> str:
    """The offline writer's dialogue for a scene's shot (index from 0)."""
    return _MOCK_LINES[(scene * 3 + shot) % len(_MOCK_LINES)]


async def _mock_outline(bible: dict, first: int, last: int, total: int, target_seconds: int) -> ProviderResult:
    names = [c["name"] for c in bible.get("characters", [])] or ["The hero"]
    scenes = []
    for n in range(first, last + 1):
        who = [names[(n - 1) % len(names)]] + ([names[n % len(names)]] if len(names) > 1 else [])
        act = 1 if n <= max(1, round(total * 0.25)) else 2 if n <= max(2, round(total * 0.75)) else 3
        beat, summary = _MOCK_BEATS[(n - 1) % len(_MOCK_BEATS)]
        first_name = lambda full: full.split()[0] if full.split()[0].lower() not in ("dr.", "mr.", "mrs.", "ms.") else full  # noqa: E731
        scenes.append({"number": n, "act": act, "title": f"{first_name(who[0])} {beat}",
                       "summary": summary.format(a=who[0], b=who[-1]),
                       "location": _MOCK_LOCATIONS[n % 3], "characters": who, "seconds": round(target_seconds / total)})
    return ProviderResult({"scenes": scenes}, provider="mock", model="outline")


_MOCK_CAST = [("Ravi Kumar", "45", "male", "Ally"), ("Lakshmi", "62", "female", "Mentor"), ("Inspector Rao", "50", "male", "Antagonist"),
              ("Kavya", "11", "female", "Friend"), ("Arun", "28", "male", "Rival"), ("Meena", "35", "female", "Neighbour"),
              ("Old Fisherman", "70", "male", "Witness"), ("Priya", "17", "female", "Messenger")]
_MOCK_STORY = [
    "At first {a} tells no one. But the questions will not stay quiet, and every answer seems to lead somewhere darker.",
    "{b} is the first to notice the change in {a}, and the first to be pushed away.",
    "An old friend, {c}, offers help — though it is never clear whose side {c} is really on.",
    "The more {a} uncovers, the more the past refuses to stay buried; a single detail no one else noticed opens a door.",
    "Halfway through, everything turns: what {a} believed was a warning turns out to be an invitation.",
    "{b} and {a} fall out bitterly, and for a while each faces the mystery alone.",
    "A second discovery changes the stakes — this is no longer about the past, but about who will survive the present.",
    "{c}'s secret comes out at the worst possible moment, and trust breaks completely.",
    "At the lowest point, {a} nearly gives up — until a small, forgotten memory points the way forward.",
    "{a} and {b} come back together, wiser and more afraid, and make a plan.",
    "The climax brings everyone to the same place on the same night, where every lie is tested.",
    "{a} faces the truth at last, and has to choose between what was lost and what can still be saved.",
    "In the quiet that follows, {b} understands what {a} gave up.",
    "The final image returns to where it all began — the same place, seen with new eyes.",
    "The story ends not with an answer but with peace: {a} can finally let go.",
]


async def _mock_treatment(bible: dict, minutes: int) -> ProviderResult:
    """Deterministic stand-in: a longer story in three acts and a few supporting characters."""
    base = bible.get("story", "") or bible.get("logline", "")
    paragraphs = max(4, min(16, round(minutes / 8)))
    names = [c["name"] for c in bible.get("characters", [])] or ["The hero"]
    existing = {c.get("name") for c in bible.get("characters", [])}
    cast = [{"name": n, "age": a, "gender": g, "role": r, "personality": f"{r} in the longer story",
             "appearance": f"{a}-year-old {'woman' if g == 'female' else 'man'}", "arc": "", "relationships": ""}
            for n, a, g, r in _MOCK_CAST if n not in existing][: max(1, min(8, round(minutes / 12)))]
    who = {"a": names[0].split()[0], "b": names[min(1, len(names) - 1)].split()[0],
           "c": (cast[0]["name"] if cast else names[-1]).split()[0]}
    story = "\n\n".join([base] + [_MOCK_STORY[i % len(_MOCK_STORY)].format(**who) for i in range(paragraphs - 1)])
    return ProviderResult({"story": story, "acts": [{"act": i, "summary": f"Act {i} of the feature."} for i in (1, 2, 3)],
                           "subplots": ["A family secret", "A rivalry that turns into trust"], "characters": cast},
                          provider="mock", model="treatment")


def _mock_line(who: str, text: str, languages: dict) -> dict:
    lang = languages.get(who, "")
    return {"character": who, "text": f"({lang}) {text}", "language": lang, "subtitle": text} if lang else {"character": who, "text": text}


async def _mock_breakdown(scene: dict, shot_count: int, shot_seconds: int, languages: dict | None = None) -> ProviderResult:
    languages = languages or {}
    who = scene.get("characters") or ["The hero"]
    cameras = ["Wide", "Medium", "Close-up"]
    looks = ["Wide: {w} alone, the space around them still and tense", "{w}'s face as the moment sinks in",
             "Close on {w}'s hands, unsteady"]
    shots = [{"description": looks[i % 3].format(w=who[i % len(who)]),
              "camera": cameras[i % 3], "movement": ["Static", "Slow push-in", "Pan"][i % 3],
              "characters": [who[i % len(who)]],
              "dialogue": [_mock_line(who[i % len(who)], mock_line_text(scene["number"], i), languages)] if i % 2 == 0 else [],
              "seconds": shot_seconds} for i in range(shot_count)]
    script = [scene.get("location", ""), "", scene.get("summary", ""), ""]
    for i, sh in enumerate(shots):
        for d in sh["dialogue"]:
            script += [d["character"].upper(), d.get("subtitle") or d["text"], ""]
    return ProviderResult({"script": "\n".join(script).strip(),
                           "continuity": f"After scene {scene['number']}: {scene.get('title', '')}.", "shots": shots},
                          provider="mock", model="breakdown")


class MockImage(ImageProvider):
    async def generate_image(self, prompt: str, *, size: str = "1536x1024", references=None,
                             negative_prompt: str = "") -> ProviderResult:
        w, h = (int(x) for x in size.split("x"))
        hue = sum(map(ord, prompt)) % 360
        label = escape(prompt[:90])
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
<defs><radialGradient id="g" cx="50%" cy="45%" r="70%"><stop offset="0" stop-color="hsl({hue},18%,24%)"/>
<stop offset="1" stop-color="#09090b"/></radialGradient></defs>
<rect width="100%" height="100%" fill="url(#g)"/>
<text x="50%" y="88%" fill="#a1a1aa" font-family="Georgia, serif" font-size="{max(14, w // 50)}" text-anchor="middle">{label}</text>
</svg>"""
        return ProviderResult(svg.encode(), provider="mock", model="svg-placeholder")


class MockVideo(VideoProvider):
    async def generate_video(self, prompt: str, *, image_url: str, duration: int, quality: str, aspect_ratio: str) -> ProviderResult:
        return ProviderResult(None, provider="mock", model="none")  # no motion in mock mode


def _tone_wav(seconds: float = 1.0, freq: float = 220.0, rate: int = 16000) -> bytes:
    n = int(seconds * rate)
    frames = b"".join(struct.pack("<h", int(3000 * math.sin(2 * math.pi * freq * i / rate) * min(1, (n - i) / 800))) for i in range(n))
    header = b"RIFF" + struct.pack("<I", 36 + len(frames)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16) + b"data" + struct.pack("<I", len(frames))
    return header + frames


class MockTTS(TTSProvider):
    async def generate_voice(self, text: str, *, language: str = "en-IN", speaker: str | None = None,
                             pace: float = 1.0) -> ProviderResult:
        return ProviderResult(_tone_wav(min(3.0, 0.4 + len(text) / 40)), provider="mock", model="tone")


class MockSTT(STTProvider):
    async def transcribe(self, audio: bytes, *, filename: str, language: str = "en-IN") -> ProviderResult:
        return ProviderResult("", provider="mock", model="none")
