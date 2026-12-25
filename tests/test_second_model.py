"""Gemini, then Groq, then the word list. Fake providers."""
import asyncio
import json

import httpx
import psycopg

from app.agent import understand as llm
from tests.desk_world import desk_world

LABEL = {"intent": "reschedule", "day": "tomorrow", "day_of_month": None, "slot": "evening", "question": "none",
         "language": "en", "abusive": False}


def providers(groq_status, seen):
    def handler(request):
        seen.append(request.url.host)
        if request.url.host != "api.groq.com":
            return httpx.Response(429, json={"error": {"details": [{"retryDelay": "600s"}]}})
        body = json.loads(request.content)
        assert body["response_format"]["json_schema"]["strict"] and body["model"] == llm.GROQ_MODEL
        assert request.headers["authorization"] == "Bearer fake-groq-key"
        return httpx.Response(groq_status, json={"choices": [{"message": {"content": json.dumps(LABEL)}}]})
    return httpx.MockTransport(handler)


def paths(world):
    return [u["path"] for (u,) in world.rows("SELECT understanding FROM messages WHERE sender='customer' ORDER BY id")]


def converse(url, monkeypatch, groq_status, key="fake-groq-key"):
    seen = []
    monkeypatch.setattr("tests.desk_world.llm", lambda _delay: providers(groq_status, seen))
    with desk_world(url, monkeypatch, GROQ_API_KEY=key) as w:
        case = w.start()
        reply = w.say(case, "Please come tomorrow in the evening")
        return reply, paths(w), seen


def test_groq_answers_when_gemini_fails(empty_database, monkeypatch):
    reply, path, seen = converse(empty_database, monkeypatch, 200)
    assert path == ["groq"] and reply[0].endswith("Is that correct?") and seen[-1] == "api.groq.com"


def test_the_word_list_is_used_when_both_fail(empty_database, monkeypatch):
    reply, path, seen = converse(empty_database, monkeypatch, 503)
    assert path == ["backup"] and reply[0].endswith("Is that correct?") and "api.groq.com" in seen


def test_without_a_key_groq_is_never_called(empty_database, monkeypatch):
    _, path, seen = converse(empty_database, monkeypatch, 200, key="")
    assert path == ["backup"] and "api.groq.com" not in seen
