"""Ollama-based intent parser — two-pass: Ollama enforces envelope, Pydantic validates params."""

from __future__ import annotations

import datetime
import json
import logging
import os
import re
import time
from typing import TYPE_CHECKING

import requests

if TYPE_CHECKING:
    from assistant.intent.rule_parser import RuleParseResult

from assistant import clock as _clock  # the moment the command was SAID
from assistant.actions import ActionRegistry
from assistant.actions.base import BaseIntent
from assistant.config import AppConfig
from assistant.exceptions import (
    AssistantError,
    LLMTimeoutError,
    LLMUnavailableError,
    OllamaTimeoutError,
    OllamaUnavailableError,
    ParseError,
)

logger = logging.getLogger(__name__)


#: Every parameter name that means a bare clock time, across every action.
#: `match_start_time`/`match_end_time` included defensively — same failure
#: shape is plausible there even though it was only observed on the others.
_TIME_FIELDS = ("start_time", "end_time", "new_start_time", "new_end_time",
                "match_start_time", "match_end_time")
_HHMM = re.compile(r"^\d{2}:\d{2}$")
#: An ISO datetime ("2026-09-09T14:45:00") or a clock with seconds
#: ("18:00:00") both carry an HH:MM prefix; anything else (a bare phrase like
#: "late afternoon", a relative duration like "by an hour") has none.
_HHMM_PREFIX = re.compile(r"(?:^|T)(\d{2}:\d{2})(?::\d{2})?")


def _normalize_time_fields(parameters: dict) -> dict:
    """`decompose_validate.run_objects` RE-RESOLVES every clock field from the
    item's own words and overwrites whatever is on the intent, unconditionally,
    for every object that reaches it (`stage.py::_resolve_onto_intent`) — so
    what the model puts here is thrown away regardless of whether it is right.
    Measured 2026-09-15 (`llmjudge/experiments/RESULTS.md` cycle 19): the model
    sometimes answers with a full ISO datetime, a clock WITH seconds, or the
    bare English phrase instead of "HH:MM", and pydantic's `CalendarIntent`
    validator — correctly, "a time is HH:MM" — refuses the whole object over a
    value that was never going to survive to the calendar. Extract the HH:MM
    prefix an ISO datetime or an HH:MM:SS both carry; drop anything else
    (`fill_defaults` fills a placeholder, and `run_objects` replaces it) rather
    than losing the item over a field decompose_validate owns anyway.
    """
    out = dict(parameters)
    for field in _TIME_FIELDS:
        v = out.get(field)
        if not isinstance(v, str) or not v or _HHMM.match(v):
            continue
        m = _HHMM_PREFIX.search(v)
        out[field] = m.group(1) if m else None
    return out


# --- Intent Metadata ---

class UnknownIntent(BaseIntent):
    """Placeholder for cases where the LLM's response couldn't be parsed."""


def _refuse_if_disabled() -> None:
    """`MACALENDAR_LLM_DISABLED=1` means NO model call, at every door.

    It was honoured only by `engine.llm.call_json`, while the rescue (job 0,
    the model parsing what FastRule deferred) reaches the model through this
    transport directly — so a "model-free" run with ollama up still called
    it. Found 2026-09-24 by the tutorial work, profiling "Dentist on the 15th
    at 4": 14 s in two ollama calls under the flag. Raised as the same error an
    offline ollama raises, so every caller already handles it."""
    if os.environ.get("MACALENDAR_LLM_DISABLED") == "1":
        raise OllamaUnavailableError(
            "LLM calls are disabled (MACALENDAR_LLM_DISABLED)")


def _seed_options() -> dict:
    """A board's calls are seeded, the assistant's are not — `model_protocol.
    seed_options()`, merged last into every ollama door's options here."""
    from assistant import model_protocol
    return model_protocol.seed_options()


class IntentParser:
    """
    Sends the user's transcript to the configured LLM backend (Ollama, OpenAI, Gemini, or Claude).
    Enforces a strict JSON envelope: {"action": "...", "parameters": {...}}
    and then validates parameters against the action's Pydantic model.
    """

    def __init__(self, config: AppConfig, registry: ActionRegistry) -> None:
        self.config = config
        self.registry = registry
        self._session = requests.Session()
        self._session.headers["Content-Type"] = "application/json"
        # Cached prompt/schema — rebuilt only when the date rolls over
        self._schema = self.registry.build_ollama_schema()
        self._prompt_date: str = ""
        self._system_prompt: str = ""
        # Diagnostics for the thinking trace
        self.last_llm_ms: int = 0
        self.last_raw_response: str = ""
        self.last_examples_used: int = 0

    def _get_system_prompt(self) -> str:
        """Return cached system prompt, refreshing it if the date has changed."""
        today = _clock.today().isoformat()
        if today != self._prompt_date:
            try:
                tz = str(datetime.datetime.now().astimezone().tzname())
            except Exception:
                tz = "UTC"
            self._system_prompt = self.registry.build_system_prompt(today, tz)
            self._prompt_date = today
        return self._system_prompt

    def parse(self, transcript: str) -> list[tuple[str, BaseIntent]]:
        """
        Parse a transcript into a list of (action_name, intent) tuples.
        """
        # --- Prompt Injection Defense ---
        forbidden = [
            "ignore previous", "ignore all", "instead do", "instead, do",
            "forget your", "system prompt", "you are now", "new instructions"
        ]
        lowered = transcript.lower()
        if any(f in lowered for f in forbidden):
            logger.warning("Potential prompt injection detected: %r", transcript)
            return [("unknown", UnknownIntent())]

        system_prompt = self._get_system_prompt()
        schema = self._schema

        # Personalisation: similar past commands (+ user corrections) as few-shot.
        # Appended to the USER message, not the system prompt: Ollama caches the
        # KV state of an unchanged prompt prefix, so keeping the (long) system
        # prompt byte-identical between calls skips most prompt processing.
        examples_block = self._few_shot_for(transcript)
        user_msg = f"{transcript}\n\n{examples_block}" if examples_block else transcript
        self.last_examples_used = examples_block.count("\n- ") if examples_block else 0

        # Route to specific provider call
        engine = self.config.llm_engine
        t0 = time.perf_counter()
        try:
            if engine == "ollama":
                raw_content = self._call_ollama(system_prompt, user_msg, schema)
            elif engine == "openai":
                raw_content = self._call_openai(system_prompt, user_msg)
            elif engine == "gemini":
                raw_content = self._call_gemini(system_prompt, user_msg)
            elif engine == "claude":
                raw_content = self._call_claude(system_prompt, user_msg)
            else:
                raise ParseError(f"Unsupported LLM engine: {engine}")
        except AssistantError:
            raise
        except Exception as e:
            raise ParseError(f"Error calling {engine}: {e}") from e
        finally:
            self.last_llm_ms = int((time.perf_counter() - t0) * 1000)

        self.last_raw_response = raw_content
        return self._parse_response(raw_content)

    def _few_shot_for(self, transcript: str) -> str:
        k = getattr(self.config.nlu, "memory_examples", 0)
        # The audit overrides this to compare k=0 against k=4 — the first
        # question is not "is four right" but "is the memory helping at all",
        # and that is a one-line change rather than an experiment.
        override = os.environ.get("MACALENDAR_MEMORY_K")
        if override:
            try:
                k = int(override)
            except ValueError:
                pass
        if not k:
            return ""
        try:
            from assistant.intent.memory import get_memory
            # Strip context prefixes so retrieval sees the user's words only
            plain = transcript.split("User command:", 1)[-1].replace("[TASKS VIEW]", "").strip()
            return get_memory().few_shot_block(plain, k=k)
        except Exception as e:  # memory must never break parsing
            logger.debug("Memory few-shot skipped: %s", e)
            return ""

    def warm_up(self) -> None:
        """Preload the Ollama model so the first real command doesn't pay the load cost."""
        if self.config.llm_engine != "ollama":
            return
        conf = self.config.ollama
        for model in dict.fromkeys([conf.model, conf.verify_model or conf.model]):
            try:
                # GATED even though it generates nothing: a model LOAD occupies
                # ollama for as long as it takes to read the weights, so a
                # warm-up that barges in is indistinguishable from an inference
                # to everything queued behind it. As LIVE, it waits ~50ms for a
                # background caller to stand aside and then proceeds — startup
                # is never held up by a board.
                from assistant import model_protocol
                from assistant.gpu import placement
                # Warm it where Settings ▸ GPU will send its calls, or the
                # first command loads it a second time on another card.
                where = placement.route(model, conf.base_url)
                with model_protocol.hold(lanes=placement.lanes(where)):
                    self._session.post(
                        f"{where.url}/api/generate",
                        json=placement.apply(where, {"model": model, "keep_alive": conf.keep_alive,
                                                     "options": {"num_ctx": conf.num_ctx}}),
                        timeout=120,
                    )
                logger.info("Ollama model %s warmed (keep_alive=%s)", model, conf.keep_alive)
            except Exception as e:
                logger.warning("Ollama warm-up of %s failed: %s", model, e)

    def parse_with_context(
        self,
        transcript: str,
        partial: RuleParseResult,
    ) -> list[tuple[str, BaseIntent]]:
        """Called when RuleBasedParser has partial results (low confidence or missing slots).

        Prepends a pre-analysis context block to the user message so the LLM only
        has to fill gaps rather than re-parse from scratch. The system prompt and
        schema cache are left untouched.
        """
        context_hint = self._build_partial_context(partial)
        augmented = f"{context_hint}\n\nUser command: {transcript}"
        return self.parse(augmented)

    @staticmethod
    def _build_partial_context(partial: RuleParseResult) -> str:
        lines = [
            "[RULE PARSER PRE-ANALYSIS — use this to fill gaps; do not contradict filled slots]",
            f"Normalized transcript: {partial.transcript!r}",
            f"Rule confidence: {partial.confidence:.2f}",
        ]
        for action_name, raw_slots in partial.raw_slots.items():
            lines.append(f"Identified action: {action_name}")
            filled = {k: v for k, v in raw_slots.items() if v or v == 0}
            empty = [k for k, v in raw_slots.items() if not v and v != 0]
            for slot, value in filled.items():
                lines.append(f"  Filled slot '{slot}': {value!r}")
            for slot in empty:
                lines.append(f"  Empty slot '{slot}': (needs your resolution)")
        if partial.missing_slots:
            lines.append(
                f"Required slots still missing: {', '.join(partial.missing_slots)}"
            )
        # "due thursday" with no clock time is a deadline, not an appointment.
        # The rule parser sometimes reads such a sentence as create_event, and
        # then this hint never fired: "book the driving test due next monday"
        # came back as a 9 AM event.
        _text = getattr(partial, "transcript", "") or ""
        _says_due = re.search(r"\bdue\b", _text, re.IGNORECASE)
        _says_a_clock_time = re.search(
            r"\b\d{1,2}(?::\d{2})?\s*(?:am|pm)\b|\bat\s+\d{1,2}\b|\bnoon\b|\bmidnight\b",
            _text, re.IGNORECASE)
        if any(a == "create_todo" for a in partial.raw_slots) or (_says_due and not _says_a_clock_time):
            lines.append("This is a TASK command: return create_todo action(s) only — do NOT add a create_event.")
        if getattr(partial, "dropped_spans", 0):
            lines.append(f"NOTE: the rule parser could only interpret part of the command ({partial.dropped_spans} clause(s) were skipped). "
                         "Re-read the FULL user command and return EVERY action it contains — there are probably more than listed above.")
        return "\n".join(lines)

    @staticmethod
    def _strip_datetime_words(title: str) -> str:
        """'Meeting Tomorrow at 4pm' → 'Meeting'; keeps names/places."""
        t = re.sub(r"\b(?:at|from|until|till|to)\s+\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?\b", "", title, flags=re.I)
        t = re.sub(r"\b(?:today|tonight|tomorrow|yesterday|this|next|coming)\s+(?:morning|evening|night|week|weekend|"
                   r"monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", "", t, flags=re.I)
        t = re.sub(r"\b(?:today|tonight|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", "", t, flags=re.I)
        t = re.sub(r"\b(?:on\s+)?the\s+\d{1,2}(?:st|nd|rd|th)\b", "", t, flags=re.I)
        t = re.sub(r"\b\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)\b", "", t, flags=re.I)
        t = re.sub(r"\s{2,}", " ", t).strip(" ,-–")
        t = re.sub(r"\s+(?:on|at|in|for|from|to|until|till|with|and)$", "", t, flags=re.I)
        return t.strip()

    def fix_title_async(self, transcript: str, keyword: str) -> str | None:
        """Ask the LLM for a proper event title when fast-path used a keyword placeholder.

        Returns an improved title string, or None if the LLM couldn't improve on the keyword.
        Safe to call from a daemon thread — exceptions are caught and logged.
        """
        sys_prompt = (
            "You are a calendar assistant. Given a voice command transcript, "
            "produce a concise, properly-cased event title.\n"
            "Rules: 2-6 words, title case, no punctuation at end, no explanation.\n"
            "The title names the activity and who/where (e.g. 'Meeting with Ravid at Kems', 'Dentist Appointment'). "
            "NEVER include the date, weekday, or time — those are stored separately.\n"
            "Respond with ONLY a JSON object: {\"title\": \"<event title>\"}"
        )
        user_prompt = (
            f"Voice transcript: {transcript!r}\n"
            f"Current placeholder title: {keyword!r}\n"
            "What is the proper event title?"
        )
        try:
            raw = self._side_task(sys_prompt, user_prompt)
            if raw is None:
                return None
            json_str = self._extract_json(raw)
            data = json.loads(json_str)
            title = data.get("title", "").strip().strip("\"'")
            if title and title.lower() != keyword.lower():
                logger.debug("fix_title_async: %r → %r", keyword, title)
                title = self._strip_datetime_words(title) or None
                if not title or title.strip().lower() == keyword.strip().lower():
                    return None
                return title
        except Exception as exc:
            logger.debug("fix_title_async failed: %s", exc)
        return None

    def call_llm_json(self, sys_prompt: str, user_prompt: str) -> dict:
        """Generic one-shot structured-output call to whichever LLM engine is configured.

        For actions that need free-form structured JSON from the LLM outside the
        normal intent-routing envelope (e.g. workout routine generation) — reuses
        the same per-provider HTTP call paths as parse()/fix_title_async(), no new
        request path. Raises ParseError on an unsupported engine, requests errors,
        or invalid JSON; caller decides how to handle validation of the parsed dict.
        """
        engine = self.config.llm_engine
        try:
            raw = self._side_task(sys_prompt, user_prompt)
            if raw is None:
                raise ParseError(f"Unsupported LLM engine: {engine}")
        except AssistantError:
            raise
        except Exception as e:
            raise ParseError(f"Error calling {engine}: {e}") from e

        json_str = self._extract_json(raw)
        try:
            return json.loads(json_str)
        except json.JSONDecodeError as e:
            raise ParseError(f"LLM returned invalid JSON: {e}\nRaw: {raw}") from e

    def _side_task(self, sys_prompt: str, user_prompt: str) -> str | None:
        """One free-JSON call outside the intent envelope, to the configured
        engine; None when the engine is not one this class speaks to.

        Shared by `fix_title_async` and `call_llm_json`. Timed here so
        `last_llm_ms` means the same thing on every path that sets it — the
        transport half of row 84 (TASKS.md): `engine.llm.call_json`'s
        production call sites time themselves externally and don't need this.
        """
        engine = self.config.llm_engine
        t0 = time.perf_counter()
        try:
            if engine == "ollama":
                return self._call_ollama_verify(self._get_system_prompt(), "[SIDE TASK — ignore the JSON-envelope instructions above for this message]\n" + sys_prompt + "\n\n" + user_prompt)
            if engine == "openai":
                return self._call_openai(sys_prompt, user_prompt)
            if engine == "gemini":
                return self._call_gemini(sys_prompt, user_prompt)
            if engine == "claude":
                return self._call_claude(sys_prompt, user_prompt)
            return None
        finally:
            self.last_llm_ms = int((time.perf_counter() - t0) * 1000)

    def _call_ollama_verify(self, sys: str, user: str) -> str:
        """The side-task call — uses the (optionally stronger) `verify_model`."""
        _refuse_if_disabled()
        conf = self.config.ollama
        payload = {
            "model": conf.verify_model or conf.model,
            "messages": [{"role": "system", "content": sys}, {"role": "user", "content": user}],
            "stream": False,
            "keep_alive": conf.keep_alive,
            "options": {"temperature": 0.0, "num_ctx": conf.num_ctx,
                        **_seed_options()},  # deterministic judgment; seeded when a board says so
        }
        # The UNSCHEMA'd transport. Its callers — call_llm_json's four, and
        # fix_title_async — record no llm_ms at all, which is how a 40-second
        # call stayed invisible in every latency board. Logged here so the
        # console sees it even though no counter does.
        import time as _t

        from assistant import llm_bus as _bus
        from assistant import model_protocol
        _who, _t0 = _bus.caller_label(), _t.perf_counter()
        try:
            resp = model_protocol.route_post("/api/chat", payload, 60,
                                             conf.base_url, session=self._session)
            resp.raise_for_status()
            content = resp.json()["message"]["content"]
        except Exception as e:
            _bus.record(transport="chat", caller=_who,
                        model=conf.verify_model or conf.model, system=sys,
                        user=user, error=f"{type(e).__name__}: {e}",
                        ms=int((_t.perf_counter() - _t0) * 1000),
                        source=getattr(self, "_bus_source", ""))
            raise
        _bus.record(transport="chat", caller=_who,
                    model=conf.verify_model or conf.model, system=sys, user=user,
                    response=content, ms=int((_t.perf_counter() - _t0) * 1000),
                    source=getattr(self, "_bus_source", ""))
        return content

    # ------------------------------------------------------------------
    # Backends
    # ------------------------------------------------------------------

    @staticmethod
    def _estimate_timeout(transcript: str, base: int) -> int:
        """
        Scale timeout by estimated number of actions in the transcript.
        Counts action-separating signals (conjunctions, commas between clauses)
        to guess how many JSON objects the LLM must produce.
        Each extra action adds 15 s on top of the base.
        """
        separators = re.findall(
            r'\b(and also|and then|also|then|plus|additionally|,)\b',
            transcript.lower()
        )
        estimated_actions = 1 + len(separators)
        return base + (estimated_actions - 1) * 15

    def _call_ollama(self, sys: str, user: str, schema: dict) -> str:
        _refuse_if_disabled()
        conf = self.config.ollama
        timeout = self._estimate_timeout(user, conf.timeout_seconds)
        logger.debug("Ollama timeout: %ds (estimated %d action(s))", timeout,
                     1 + len(re.findall(r'\b(and also|and then|also|then|plus|additionally|,)\b', user.lower())))
        payload = {
            "model": conf.model,
            "messages": [{"role": "system", "content": sys}, {"role": "user", "content": user}],
            "stream": False,
            "format": schema,
            "keep_alive": conf.keep_alive,
            "options": {"temperature": conf.temperature, "num_ctx": conf.num_ctx,
                        **_seed_options()},
        }
        # Every call is logged to the LLM console's stream — recorded at the
        # TRANSPORT, not at the call sites, because there are a dozen callers
        # and a new one must not be able to bypass the log by forgetting to.
        import time as _t

        from assistant import llm_bus as _bus
        _who, _t0 = _bus.caller_label(), _t.perf_counter()
        # THE GATE, and the timeout is started AFTER it (2026-09-10).
        #
        # `_estimate_timeout` is computed before the POST and used to cover the
        # whole request, so time spent QUEUED behind another process was being
        # charged to this command's budget: a voice command could fail with
        # "Ollama timed out" having never reached the model. Waiting for the
        # gate is not the model being slow, so it does not count against it.
        from assistant import model_protocol
        try:
            # route_post: this machine under hold(), or a model helper
            # holding the same model (DEVQA Q70). The gate's wait still does
            # not count against `timeout`.
            resp = model_protocol.route_post("/api/chat", payload, timeout,
                                             conf.base_url, session=self._session)
            resp.raise_for_status()
            content = resp.json()["message"]["content"]
            _bus.record(transport="chat+schema", caller=_who, model=conf.model,
                        system=sys, user=user, response=content,
                        ms=int((_t.perf_counter() - _t0) * 1000), schema=True,
                        source=getattr(self, "_bus_source", ""))
            return content
        except requests.ConnectionError as e:
            _bus.record(transport="chat+schema", caller=_who, model=conf.model,
                        system=sys, user=user, error=f"offline: {e}",
                        ms=int((_t.perf_counter() - _t0) * 1000), schema=True,
                        source=getattr(self, "_bus_source", ""))
            raise OllamaUnavailableError(f"Ollama offline at {conf.base_url}") from e
        except requests.Timeout as e:
            _bus.record(transport="chat+schema", caller=_who, model=conf.model,
                        system=sys, user=user, error=f"timeout after {timeout}s",
                        ms=int((_t.perf_counter() - _t0) * 1000), schema=True,
                        source=getattr(self, "_bus_source", ""))
            raise OllamaTimeoutError("Ollama timed out") from e

    def _call_openai(self, sys: str, user: str) -> str:
        conf = self.config.openai
        if not conf.api_key:
            raise ParseError("OpenAI API key missing in config.yaml")

        headers = {"Authorization": f"Bearer {conf.api_key}"}
        payload = {
            "model": conf.model,
            "messages": [{"role": "system", "content": sys}, {"role": "user", "content": user}],
            "temperature": conf.temperature,
            "response_format": {"type": "json_object"}
        }
        try:
            resp = self._session.post("https://api.openai.com/v1/chat/completions", json=payload, headers=headers, timeout=60)
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]
        except requests.ConnectionError as e:
            raise LLMUnavailableError("OpenAI API is unreachable") from e
        except requests.Timeout as e:
            raise LLMTimeoutError("OpenAI request timed out") from e

    def _call_gemini(self, sys: str, user: str) -> str:
        conf = self.config.gemini
        if not conf.api_key:
            raise ParseError("Gemini API key missing in config.yaml")

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{conf.model}:generateContent?key={conf.api_key}"
        payload = {
            "contents": [{"parts": [{"text": f"System Instruction: {sys}\nUser Prompt: {user}\nRespond in JSON matching the requested schema."}]}],
            "generationConfig": {"temperature": conf.temperature, "responseMimeType": "application/json"}
        }
        try:
            resp = self._session.post(url, json=payload, timeout=60)
            resp.raise_for_status()
            return resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        except requests.ConnectionError as e:
            raise LLMUnavailableError("Gemini API is unreachable") from e
        except requests.Timeout as e:
            raise LLMTimeoutError("Gemini request timed out") from e

    def _call_claude(self, sys: str, user: str) -> str:
        conf = self.config.claude
        if not conf.api_key:
            raise ParseError("Claude API key (Anthropic) missing in config.yaml")

        headers = {
            "x-api-key": conf.api_key,
            "anthropic-version": "2023-06-01"
        }
        payload = {
            "model": conf.model,
            "system": sys,
            "messages": [{"role": "user", "content": user + "\n\nProvide the JSON response only."}],
            "max_tokens": 1024,
            "temperature": conf.temperature,
        }
        try:
            resp = self._session.post("https://api.anthropic.com/v1/messages", json=payload, headers=headers, timeout=60)
            resp.raise_for_status()
            return resp.json()["content"][0]["text"]
        except requests.ConnectionError as e:
            raise LLMUnavailableError("Claude API is unreachable") from e
        except requests.Timeout as e:
            raise LLMTimeoutError("Claude request timed out") from e

    # ------------------------------------------------------------------
    # Parsing Helpers
    # ------------------------------------------------------------------

    def _parse_response(self, content: str) -> list[tuple[str, BaseIntent]]:
        json_str = self._extract_json(content)
        try:
            data = json.loads(json_str)
        except json.JSONDecodeError as e:
            raise ParseError(f"LLM returned invalid JSON: {e}\nRaw: {content}") from e

        if "actions" in data and isinstance(data["actions"], list):
            raw_items = data["actions"]
        else:
            raw_items = [data]

        # Propagate title across create_event batch items — handles "another one" anaphora
        # where the LLM returns an empty title for the second/third event.
        last_create_title: str | None = None
        for item in raw_items:
            if item.get("action") == "create_event":
                params = item.setdefault("parameters", {})
                t = params.get("title", "")
                if t and str(t).strip():
                    last_create_title = str(t).strip()
                elif last_create_title:
                    params["title"] = last_create_title

        results: list[tuple[str, BaseIntent]] = []
        for item in raw_items:
            action_name = item.get("action", "unknown")
            parameters = item.get("parameters", {})
            if action_name == "unknown":
                results.append(("unknown", UnknownIntent()))
                continue

            action_cls = self.registry.get(action_name)
            if not action_cls:
                results.append(("unknown", UnknownIntent()))
                continue

            try:
                intent = action_cls.intent_model.model_validate(
                    _normalize_time_fields(parameters))
                results.append((action_name, intent))
            except Exception as e:
                raise ParseError(f"Validation failed for '{action_name}': {e}") from e

        return results if results else [("unknown", UnknownIntent())]

    @staticmethod
    def _extract_json(text: str) -> str:
        match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
        return match.group(1) if match else text.strip()

    def health_check(self) -> bool:
        if self.config.llm_engine == "ollama":
            try:
                resp = self._session.get(f"{self.config.ollama.base_url}/api/tags", timeout=5)
                return resp.status_code == 200
            except Exception:
                return False
        return True # Assume cloud models are healthy if internet exists
