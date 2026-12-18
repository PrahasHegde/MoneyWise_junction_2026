"""Groq engine (https://console.groq.com/keys). Same tools, prompt and guardrails as the
Claude engine in agent.py; only the transport differs (OpenAI-style tool calling).

Set GROQ_API_KEY. GROQ_MODEL overrides the model; if it isn't available to the key,
the best tool-capable model the key can see is picked automatically.

Groq's free tier allows about 8,000 tokens a minute and 100 requests a day *per model*.
When one model is rate-limited the engine moves straight to the next model (each has its
own quota) instead of waiting, and only recent history is sent to keep requests small.
"""
from __future__ import annotations

import json
import os

MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
HISTORY = 12  # most recent messages sent with each request
PREFERRED = ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"]  # all support tool calling
_resolved: dict = {}
SESSIONS: dict[str, dict] = {}


def api_key() -> str | None:
    return os.environ.get("GROQ_API_KEY")


def available() -> bool:
    if not api_key():
        return False
    try:
        import groq  # noqa: F401
        return True
    except ImportError:
        return False


def _client():
    from groq import Groq
    # max_retries=0: on a 429 the SDK would sleep for the retry-after delay (often 20 s+);
    # _call switches to another model instead and retries network errors itself.
    return Groq(api_key=api_key(), timeout=45.0, max_retries=0)


def _pick_model(client) -> str:
    """Best tool-capable chat model this key can use."""
    ids = {m.id for m in client.models.list().data if getattr(m, "active", True)}
    for name in PREFERRED:
        if name in ids:
            return name
    chat = sorted(i for i in ids if any(x in i for x in ("gpt-oss", "qwen", "llama", "kimi"))
                  and not any(x in i for x in ("guard", "whisper", "orpheus", "tts")))
    if not chat:
        raise RuntimeError("no tool-capable Groq model available for this API key")
    return chat[-1]


def _tools():
    from .agent import TOOLS
    return [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                              "parameters": t["input_schema"]}} for t in TOOLS]


def _recent(history: list) -> list:
    """The last few messages, starting at a user question (never mid tool exchange)."""
    if len(history) <= HISTORY:
        return history
    for i in range(len(history) - HISTORY, len(history)):
        if history[i]["role"] == "user":
            return history[i:]
    return history[-1:]


def _create(client, model, messages):
    kw = dict(model=model, messages=messages, tools=_tools(), tool_choice="auto",
              temperature=0.3, max_completion_tokens=1500)
    if "gpt-oss" in model:
        kw["reasoning_effort"] = os.environ.get("GROQ_REASONING", "low")  # snappy chat on mobile
    return client.chat.completions.create(**kw)


def _assistant_dict(msg) -> dict:
    d = {"role": "assistant", "content": msg.content or ""}
    if msg.tool_calls:
        d["tool_calls"] = [{"id": tc.id, "type": "function",
                            "function": {"name": tc.function.name, "arguments": tc.function.arguments or "{}"}}
                           for tc in msg.tool_calls]
    return d


def _call(client, model, msgs):
    """One completion, switching model on a rate limit or a retired model name."""
    import groq
    candidates = [model] + [m for m in PREFERRED if m != model]
    last = None
    for i, m in enumerate(candidates):
        try:
            try:
                return _create(client, m, msgs), m
            except groq.BadRequestError as e:
                if "tool_use_failed" not in str(e):  # the model wrote a malformed tool call: one retry
                    raise
                return _create(client, m, msgs), m
            except (groq.APIConnectionError, groq.InternalServerError):
                return _create(client, m, msgs), m  # transient network / server error: one quick retry
        except groq.NotFoundError as e:  # unknown to this key or retired
            last = e
            if i == 0 and "model" not in _resolved:
                try:
                    picked = _pick_model(client)
                    if picked not in candidates:
                        candidates.append(picked)
                except Exception:
                    pass
        except groq.RateLimitError as e:  # this model's quota is used up; each model has its own
            last = e
    raise last


def chat(customer_id: str, message: str, session_id: str, include_other_banks: bool,
         system: str, run_tool, strip, clean) -> dict:
    import groq

    if len(SESSIONS) > 500:  # bound memory: drop the oldest conversation
        SESSIONS.pop(next(iter(SESSIONS)))
    sess = SESSIONS.setdefault(session_id, {"customer": customer_id, "messages": []})
    if sess["customer"] != customer_id or len(sess["messages"]) > 60:  # new customer or very long chat
        sess.update(customer=customer_id, messages=[])
    history = sess["messages"]
    start_len = len(history)
    history.append({"role": "user", "content": message})
    client = _client()
    model = _resolved.get("model", MODEL)
    charts, tools_used, msg = [], [], None
    try:
        for _ in range(8):
            msgs = [{"role": "system", "content": system}] + _recent(history)
            resp, model = _call(client, model, msgs)
            msg = resp.choices[0].message
            history.append(_assistant_dict(msg))
            if not msg.tool_calls:
                break
            for tc in msg.tool_calls:
                name = tc.function.name
                tools_used.append(name)
                try:
                    args = json.loads(tc.function.arguments or "{}")
                    if not isinstance(args, dict):
                        raise ValueError("tool arguments must be a JSON object")
                    if name == "query_spending":
                        args.setdefault("include_other_banks", include_other_banks)
                    out = clean(strip(run_tool(customer_id, name, args, charts)))
                    content = json.dumps(out, ensure_ascii=False, default=str)
                except Exception as ex:  # report tool errors back to the model
                    content = json.dumps({"error": f"{type(ex).__name__}: {ex}"})
                history.append({"role": "tool", "tool_call_id": tc.id, "content": content})
        else:
            if msg is not None and msg.tool_calls:  # ran out of rounds with tool calls still open
                history.append({"role": "assistant", "content": "I need a moment more to work that out."})
    except Exception:
        del history[start_len:]  # keep history consistent for the next turn
        raise
    return {"text": (msg.content or "") if msg and not msg.tool_calls else "", "charts": charts,
            "tools": tools_used, "model": model}
