"""Claude engine loop, with the API mocked (no network, no cost)."""
from types import SimpleNamespace as NS

import anthropic
import httpx

from coach import agent


def _tool_use_response():
    block = NS(type="tool_use", id="tu_1", name="safe_to_spend", input={})
    return NS(content=[block], stop_reason="tool_use")


def _text_response(text):
    return NS(content=[NS(type="text", text=text)], stop_reason="end_turn")


def _setup(monkeypatch, replies):
    monkeypatch.setattr(agent, "provider", lambda: "claude")
    monkeypatch.setattr(agent, "_client", lambda: object())
    monkeypatch.setattr(agent, "SESSIONS", {})
    it = iter(replies)

    def fake_create(client, **kw):
        r = next(it)
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(agent, "_create", fake_create)


def test_tool_loop_and_followups(monkeypatch):
    _setup(monkeypatch, [_tool_use_response(), _text_response("You can spend **€447**.\nFOLLOWUPS: A? | B?")])
    r = agent.chat("aino", "What is safe this week?", "s1")
    assert r["engine"] == "claude" and r["tools"] == ["safe_to_spend"]
    assert r["text"] == "You can spend **€447**." and r["followups"] == ["A?", "B?"]
    msgs = agent.SESSIONS["s1"]["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]
    assert msgs[2]["content"][0]["type"] == "tool_result" and not msgs[2]["content"][0].get("is_error")


def test_api_error_mid_loop_rolls_back_the_whole_turn(monkeypatch):
    err = anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))
    _setup(monkeypatch, [_tool_use_response(), err])
    r = agent.chat("aino", "What is safe this week?", "s2")
    assert r["engine"] == "offline" and "unavailable" in r["text"]
    assert agent.SESSIONS["s2"]["messages"] == []  # no dangling tool_use / tool_result left behind


def test_empty_model_text_gets_a_friendly_reply(monkeypatch):
    _setup(monkeypatch, [_text_response("")])
    r = agent.chat("aino", "hmm", "s3")
    assert r["text"] and r["followups"]
