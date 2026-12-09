import json
import re

import json_repair

_DECODER = json.JSONDecoder()


def _objects(text: str) -> tuple[list[dict], bool]:
    """The complete JSON objects in `text`, one after another at the top level (text between them is skipped),
    and whether all of it parsed. Stops at the first object that doesn't parse: its inner pieces (a scene,
    a character) are never taken for the whole answer."""
    found, i = [], text.find("{")
    while i != -1:
        try:
            obj, end = _DECODER.raw_decode(text, i)
        except json.JSONDecodeError:
            return found, False
        if isinstance(obj, dict):
            found.append(obj)
        i = text.find("{", end)
    return found, True


def _merge(objs: list[dict]) -> dict:
    """Pieces of one answer split over several blocks → one object (a key's first non-empty value wins)."""
    merged: dict = {}
    for obj in objs:
        for k, v in obj.items():
            if k not in merged or merged[k] in ("", None, [], {}):
                merged[k] = v
    return merged


def _repaired(text: str) -> dict | None:
    """Mend the usual model mistakes — unescaped quotes ("title": ""Last Bus""), trailing commas,
    comments, single quotes, a missing closing bracket — and parse."""
    start = text.find("{")
    if start == -1:
        return None
    try:
        obj = json_repair.loads(text[start:])
    except Exception:  # noqa: BLE001 — json_repair is best effort
        return None
    if isinstance(obj, list):  # one object followed by more text can come back as a list
        obj = _merge([o for o in obj if isinstance(o, dict)]) if any(isinstance(o, dict) for o in obj) else None
    return obj if isinstance(obj, dict) and obj else None


def extract_json(text: str, *, repair: bool = True) -> dict:
    """Parse a JSON object from an LLM reply. Tolerates <think> blocks, ``` fences and an answer split over
    several fenced blocks or several objects (those are merged). With `repair`, JSON the model got slightly
    wrong is mended; without it, ValueError — e.g. to ask again when the reply was cut off."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    text = re.sub(r"<think>.*\Z", "", text, flags=re.S).strip()  # thinking that never closed (cut-off reply)
    fences = re.findall(r"```(?:json)?\s*(.*?)```", text, flags=re.S)
    if not fences and "```" in text:  # an opening fence that was never closed (cut-off reply)
        fences = [re.split(r"```(?:json)?", text, maxsplit=1)[1]]
    chunks = fences or [text]

    objs: list[dict] = []
    broken: list[str] = []
    for chunk in chunks:
        got, whole = _objects(chunk)
        if got and whole:
            objs += got
        elif "{" in chunk:
            broken.append(chunk)
    if objs and not broken:
        return objs[0] if len(objs) == 1 else _merge(objs)
    if not objs and not broken:
        raise ValueError("No JSON object in model reply")
    if not repair:
        raise ValueError("The model reply isn't valid JSON")
    for chunk in broken:
        if (fixed := _repaired(chunk)) is not None:
            objs.append(fixed)
    if not objs:
        raise ValueError("The model reply isn't valid JSON, even after repair")
    return objs[0] if len(objs) == 1 else _merge(objs)

