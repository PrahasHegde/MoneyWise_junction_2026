"""Groq engine with the API mocked (no network, no quota used)."""
from types import SimpleNamespace as NS

import groq
import httpx
import pytest

from coach import agent
from coach import groq_engine as G


def _msg(content="", calls=None):
    tcs = [NS(id=f"c{i}", function=NS(name=n, arguments=a)) for i, (n, a) in enumerate(calls or [])]
    return NS(choices=[NS(message=NS(content=content, tool_calls=tcs or None))])


def _rate_limit():
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    return groq.RateLimitError("rate limited", response=httpx.Response(429, request=req), body=None)


@pytest.fixture
def fake(monkeypatch):
    calls = []
    replies = []

    def create(**kw):
        calls.append(kw)
        r = replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    client = NS(chat=NS(completions=NS(create=create)), models=NS(list=lambda: NS(data=[])))
    monkeypatch.setattr(G, "_client", lambda: client)
    monkeypatch.setattr(G, "SESSIONS", {})
    monkeypatch.setattr(agent, "provider", lambda: "groq")
    return calls, replies


def test_tool_loop(fake):
    calls, replies = fake
    replies += [_msg(calls=[("spender_profile", "{}")]), _msg("You are a **Small-Ticket Leaker**.\nFOLLOWUPS: A? | B?")]
    r = agent.chat("aino", "What kind of spender am I?", "g1")
    assert r["engine"] == "groq" and r["tools"] == ["spender_profile"] and r["followups"] == ["A?", "B?"]
    roles = [m["role"] for m in G.SESSIONS["g1"]["messages"]]
    assert roles == ["user", "assistant", "tool", "assistant"]
    assert calls[0]["tools"][0]["type"] == "function" and calls[0]["messages"][0]["role"] == "system"


def test_bad_tool_arguments_are_reported_to_the_model(fake):
    _, replies = fake
    replies += [_msg(calls=[("what_if", "not json")]), _msg("Sorry, let me rephrase.")]
    agent.chat("aino", "cut coffee", "g2")
    tool_msg = G.SESSIONS["g2"]["messages"][2]
    assert tool_msg["role"] == "tool" and "error" in tool_msg["content"]


def test_rate_limit_switches_model(fake):
    calls, replies = fake
    replies += [_rate_limit(), _msg("Answer from the backup model.")]
    r = agent.chat("aino", "hi", "g3")
    assert r["engine"] == "groq" and r["model"] != calls[0]["model"] == G.MODEL


def test_all_models_limited_falls_back_offline_and_rolls_back(fake):
    _, replies = fake
    replies += [_rate_limit() for _ in G.PREFERRED]
    r = agent.chat("aino", "What is safe for me to spend this week?", "g4")
    assert r["engine"] == "offline" and "usage limit" in r["text"] and "this week" in r["text"]
    assert G.SESSIONS["g4"]["messages"] == []


def test_recent_history_starts_at_a_user_message():
    h = [{"role": "user", "content": "q"}, {"role": "assistant", "content": "", "tool_calls": []},
         {"role": "tool", "content": "{}"}] * 6
    out = G._recent(h)
    assert len(out) <= G.HISTORY and out[0]["role"] == "user"
