"""Versioned prompt templates (report: keep prompt versions traceable)."""

from pathlib import Path

_DIR = Path(__file__).parent

PLAN_FILM = "plan_film.v4"  # v4: several songs; v3: families/characters may speak their own language (dialogue + subtitles)
EDIT = "edit.v2"
TRANSLATE_FILM = "translate_film.v1"
FILM_OUTLINE = "film_outline.v1"      # long film: scenes in batches
SCENE_BREAKDOWN = "scene_breakdown.v1"
FILM_TREATMENT = "film_treatment.v1"  # long film: one scene → script + shots


def render(name: str, **values: object) -> str:
    text = (_DIR / f"{name}.md").read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace("{" + key + "}", str(value))
    return text
ONE_PART = "one_part.v1"              # only the story, only the screenplay (with dialogue) or only the songs
SCRIPT_BREAKDOWN = "script_breakdown.v1"  # production: scenes, cast, locations, props, costumes, requirements
ANALYZE_SONGS = "analyze_songs.v1"        # AI song recommendations from screenplay analysis
SUGGEST_LOCATIONS = "suggest_locations.v1" # filming location suggestions based on breakdown + region
GENERATE_BUDGET = "generate_budget.v1"    # AI budget scenarios (low/standard/high)
GENERATE_PRODUCTION_PLAN = "generate_production_plan.v1"  # AI production plan with schedule/tasks/risks
