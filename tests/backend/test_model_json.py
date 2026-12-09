"""Reading the story model's JSON: mend small mistakes, never take an inner piece for the whole answer."""

import pytest
import respx
from httpx import Response

from conftest import auth

from app.providers._json import extract_json

FILM = ('{"title": ""Last Bus to Madurai"", "logline": "A teacher races home", '
        '"characters": [{"name": "Meera", "role": "Teacher"}], '
        '"scenes": [{"number": 1, "characters": ["Meera", "Arjun"]}]}')


def test_unescaped_quotes_are_mended_not_replaced_by_a_scene():
    data = extract_json(f"```json\n{FILM}\n```")
    assert data["title"] == "Last Bus to Madurai"
    assert data["characters"] == [{"name": "Meera", "role": "Teacher"}]
    assert data["scenes"][0]["characters"] == ["Meera", "Arjun"]


def test_other_small_mistakes_are_mended():
    assert extract_json('Here it is: {"a": 1, "b": [1, 2,],}') == {"a": 1, "b": [1, 2]}
    assert extract_json("```json\n{'a': 'single quotes'}\n```") == {"a": "single quotes"}
    assert extract_json('```json\n{"title": "T", "scenes": [{"n": 1}') == {"title": "T", "scenes": [{"n": 1}]}  # never closed


def test_strict_mode_refuses_broken_json():
    with pytest.raises(ValueError):
        extract_json('{"title": "T", "scenes": [{"n": 1', repair=False)
    assert extract_json('{"title": "T"}', repair=False) == {"title": "T"}
    with pytest.raises(ValueError):
        extract_json("no json here")


def test_split_answers_still_merge():
    assert extract_json('```json\n{"a": 1}\n```\ntext\n```json\n{"b": 2}\n```') == {"a": 1, "b": 2}
    assert extract_json('{"a": 1}\n\n{"b": 2}') == {"a": 1, "b": 2}


@pytest.mark.asyncio
@respx.mock
async def test_sarvam_mends_a_reply_with_unescaped_quotes(monkeypatch):
    from app.config import get_settings
    from app.providers.sarvam import SarvamStory
    monkeypatch.setattr(get_settings(), "SARVAM_API_KEY", "k")
    route = respx.post("https://api.sarvam.ai/v1/chat/completions").mock(return_value=Response(
        200, json={"choices": [{"message": {"content": f"```json\n{FILM}\n```"}, "finish_reason": "stop"}], "usage": {}}))
    res = await SarvamStory().plan_film({"prompt": 'Write "Last Bus to Madurai"'})
    assert res.data["title"] == "Last Bus to Madurai" and route.call_count == 1


@pytest.mark.asyncio
@respx.mock
async def test_sarvam_asks_again_when_the_reply_was_cut_off(monkeypatch):
    from app.config import get_settings
    from app.providers.sarvam import SarvamStory
    monkeypatch.setattr(get_settings(), "SARVAM_API_KEY", "k")
    route = respx.post("https://api.sarvam.ai/v1/chat/completions").mock(side_effect=[
        Response(200, json={"choices": [{"message": {"content": '```json\n{"title": "T", "scenes": [{"n'}, "finish_reason": "length"}]}),
        Response(200, json={"choices": [{"message": {"content": '{"title": "Whole", "scenes": []}'}, "finish_reason": "stop"}]}),
    ])
    res = await SarvamStory().plan_film({"prompt": "x"})
    assert res.data["title"] == "Whole" and route.call_count == 2  # not a half film mended into place


def test_an_incomplete_plan_is_written_again_once(client, monkeypatch):
    from app.providers.base import ProviderResult
    from app.providers.mock import MockStory
    original, calls = MockStory.plan_film, []

    async def flaky(self, brief):
        calls.append(1)
        if len(calls) == 1:
            return ProviderResult({"number": 1, "characters": ["Meera", "Arjun"]}, provider="mock")
        return await original(self, brief)
    monkeypatch.setattr(MockStory, "plan_film", flaky)
    p = client.post("/api/v1/projects", json={}, headers=auth()).json()
    client.post(f"/api/v1/projects/{p['id']}/brief", json={"prompt": "A teacher races to Madurai"}, headers=auth())
    job = client.post(f"/api/v1/projects/{p['id']}/plan", json={}, headers=auth()).json()
    done = client.get(f"/api/v1/jobs/{job['id']}", headers=auth()).json()
    assert done["status"] == "completed" and len(calls) == 2
    assert client.get(f"/api/v1/projects/{p['id']}", headers=auth()).json()["memory"]["title"]
