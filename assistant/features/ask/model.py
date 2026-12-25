"""Ask and the model on this computer: which one, whether it has room, one call to it,
and how much of its room a text takes. The answer, the notes and the translation
all go through here."""
from __future__ import annotations

import json
import os
import re

from assistant.features.ask.progress import GIVES_UP, Progress

#: a context window when none is configured (`context` is the one used)
NUM_CTX = 16384
#: a call's own limit (the gate's wait does not count against it)
CALL_TIMEOUT = GIVES_UP
#: preferred models, best first (`choose_model` says when one is used)
PREFERRED = ("qwen3.6:27b", "qwen3:14b")


# ---------------------------------------------------------------- the model
_installed: dict = {}


def installed(cfg) -> list[str]:
    """The models ollama has, or [] when it is away. Kept 30 s: the screen
    polls while an answer is written, and the list does not change that fast."""
    import time
    hit = _installed.get(cfg.ollama.base_url)
    if hit and time.monotonic() - hit[0] < 30:
        return hit[1]
    try:
        from assistant.gpu.server import the_server
        names = [m.get("name", "") for m in the_server().installed(cfg.ollama.base_url)]
    except Exception:  # noqa: BLE001 - away is an answer
        names = []
    _installed[cfg.ollama.base_url] = (time.monotonic(), names)
    return names


def no_room(cfg, model: str) -> str:
    """Why no graphics card can take `model` now, or "" (assistant/gpu/protocol.py)."""
    from assistant.gpu import placement
    return placement.blocked(model, cfg.ollama.base_url)


def choose_model(cfg, chosen: str, have: list[str] | None = None, blocked=None) -> str:
    """The chosen model when installed; on auto the first preferred one that is
    installed and has room on the cards; else the assistant's own, which is
    loaded for commands anyway. Where it runs, and that it is never the
    processor, is the GPU protocol's business, not this tab's."""
    have = installed(cfg) if have is None else have
    if chosen and chosen != "auto" and chosen in have:
        return chosen
    blocked = blocked or (lambda m: no_room(cfg, m))
    return next((m for m in PREFERRED if m in have and not blocked(m)), cfg.ollama.model)


def context(cfg, model: str) -> int:
    """The one context size this model has in the whole app."""
    try:
        from assistant.gpu import placement
        return placement.context_for(model, cfg)
    except AttributeError:                      # a test's config has no gpu part
        return NUM_CTX


class Cancelled(Exception):
    """The person took the question back while it was being answered."""


def post(cfg, payload: dict, on_part=None) -> dict:
    """One /api/chat call through the gate (model_protocol: one ollama, many
    callers; a model helper may answer it). ``on_part`` hears the answer as it
    is written."""
    if os.getenv("MACALENDAR_LLM_DISABLED") == "1":
        from assistant.exceptions import OllamaUnavailableError
        raise OllamaUnavailableError("model calls are disabled")
    import requests

    from assistant import model_protocol
    from assistant.exceptions import OllamaTimeoutError, OllamaUnavailableError
    try:
        r = model_protocol.route_post("/api/chat", payload, CALL_TIMEOUT, cfg.ollama.base_url, on_part=on_part)
        r.raise_for_status()
        return r.json().get("message") or {}
    except requests.ConnectionError as e:
        raise OllamaUnavailableError("ollama is away") from e
    except requests.Timeout as e:
        raise OllamaTimeoutError("ollama timed out") from e


def load(cfg, model: str, doing: Progress) -> None:
    """Load the model on its own first when it isn't, so the person sees which
    part is slow; an empty prompt writes nothing. One that lands on no card is
    refused here, before a word is written (`placement.after`)."""
    from assistant import model_protocol
    from assistant.exceptions import GpuUnavailableError, OllamaTimeoutError, OllamaUnavailableError
    from assistant.gpu import placement
    base = cfg.ollama.base_url
    said = placement.coming(model, base)
    if not said:
        return
    r = placement.decide(model, base)
    doing.step("Loading " + model, "load", said + ".", (r.why[:1].upper() + r.why[1:] + ".") if r.why else "", model=model)
    import requests
    try:
        model_protocol.route_post("/api/generate", {"model": model, "prompt": "", "stream": False}, CALL_TIMEOUT, base)
    except requests.ConnectionError as e:
        raise OllamaUnavailableError("ollama is away") from e
    except requests.Timeout as e:
        raise OllamaTimeoutError("ollama timed out") from e
    if why := placement.blocked(model, base):
        raise GpuUnavailableError(f"No graphics card can take the model now: {why}")


def busy(cfg, model: str) -> bool:
    """Is the card this model is on answering something else right now?"""
    from assistant import model_protocol
    from assistant.gpu import placement
    try:
        return any(model_protocol.local_busy(lane) for lane in placement.lanes(placement.decide(model, cfg.ollama.base_url)))
    except Exception:  # noqa: BLE001 - only words
        return False


def where(cfg, model: str) -> str:
    """The card this model answers on, as a person knows it."""
    from assistant.gpu import cards, placement
    try:
        r = placement.decide(model, cfg.ollama.base_url)
        if r.where == "all":
            return f"{model}, split over the graphics cards."
        name = next((c["name"] for c in cards.read() if c["id"] == r.where), "")
        return f"{model}, on the {name}." if name else f"{model}."
    except Exception:  # noqa: BLE001 - only words
        return f"{model}."


def payload(model: str, messages: list, num_predict: int, tools: list | None, ctx: int = NUM_CTX) -> dict:
    """One call. The context size and how long the model stays loaded are set
    again by the GPU protocol, the same for every caller of this model."""
    from assistant import model_protocol
    p = {"model": model, "messages": messages, "stream": False,
         "options": {"num_ctx": ctx, "num_predict": num_predict, "temperature": 0.4,
                     **model_protocol.seed_options()}}
    if tools:
        p["tools"] = tools
    # Thinking off for EVERY model, as Translate sends it: only qwen3 was named,
    # and gemma4 spent the whole budget thinking and wrote "" (300 of 300 in the
    # Hebrew bench, 2026-12-22); a model that cannot think ignores it.
    p["think"] = False
    return p


def shortened(text: str, room: int) -> tuple[str, bool]:
    """The picked rows cut to `room` tokens, at a line."""
    size = tokens(text)
    if size <= room:
        return text, False
    return text[:len(text) * room // size].rsplit("\n", 1)[0] + "\n(the rest did not fit: say so)", True


_LETTERS = re.compile(r"[A-Za-z ]+")
_NEAR = re.compile(r"[\u0080-\u052f\u2000-\u206f]+")               # accented Latin, Greek, Cyrillic, curly quotes
_PLAIN = re.compile(r"[\x00-\x7f]+")


def tokens(text: str) -> int:
    """About how many tokens a text is, never far under. Measured on the 8B
    model (2026-12-21), characters to a token: English 4.9, rows of dates 2.4,
    Russian 3.2, Hebrew 1.05. Four for everything let a Hebrew conversation
    grow to four times the room it was given, and Ollama then drops the start
    of it without a word."""
    letters = sum(map(len, _LETTERS.findall(text)))
    plain = sum(map(len, _PLAIN.findall(text)))
    near = sum(map(len, _NEAR.findall(text)))
    return round(letters / 4.5 + (plain - letters) / 1.5 + near / 2.5 + (len(text) - plain - near) / 1.0)


def tokens_of(messages: list) -> int:
    """What messages come to, with what a lookup was asked and the few tokens around each."""
    return sum(4 + tokens(str(m.get("content") or "")) + (tokens(json.dumps(m["tool_calls"], ensure_ascii=False)) if m.get("tool_calls") else 0)
               for m in messages)


def within(messages: list[dict], room: int) -> tuple[list[dict], bool]:
    """The messages cut to `room` tokens, and whether anything was left out.
    Ollama drops what does not fit without a word, the system prompt's data
    first; here the oldest turns go first, then the longest tool result is
    shortened, and the screen says so."""
    size, out, cut = tokens_of, list(messages), False
    asked = max((i for i, m in enumerate(out) if m["role"] == "user"), default=0)
    while size(out) > room and asked > 1:
        del out[1]
        asked -= 1
        cut = True
        while asked > 1 and out[1]["role"] == "tool":    # its call went with the turn before it
            del out[1]
            asked -= 1
    while size(out) > room:
        rows = [i for i, m in enumerate(out) if m["role"] == "tool" and len(m["content"]) > 400]
        if not rows:
            break
        i = max(rows, key=lambda k: len(out[k]["content"]))
        out[i] = {**out[i], "content": out[i]["content"][:len(out[i]["content"]) // 2] + " ...(cut: narrow the search)"}
        cut = True
    return out, cut
