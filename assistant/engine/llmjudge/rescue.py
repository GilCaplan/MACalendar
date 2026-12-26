"""The DEFER consumer — what happens to an Item FastRule could not build.

    rescue(state, cfg, pending) -> None

Gil's box for FastRule: *"it takes the work from segmentation and
decompose_validate … and makes it into an object format the software accepts,
**and if there's an issue it tells LLMVerify**."* This is the receiving end of
that sentence. FastRule reports a `Defer` and carries its partial parse; the
model call happens where the model lives.

**What moved here, and what was left behind on purpose.** The old per-item path
(`fastrule/objects.py::_parse_item`, deleted 2026-09-10) did four things. Only
the last is this module's:

    1. re-ran the WHOLE fast track per item — Atomicity, Gatekeeper, Scorer
    2. re-read the date and time out of `item.spoken()`
    3. re-decided event-vs-task, then RETRIED the model when it disagreed
    4. asked the model to read what the rules could not

1 is gone: segmentation already split the command, so the item is atomic by
contract and asking again re-decides another component's answer on worse
evidence. 2 is gone: `decompose_validate` resolved the values and `build`
copies them — B1 measured that stage reading the when correctly on 573/573 of
the rows FastRule was deferring. 3 is gone: `build` takes segmentation's `tag`
as the kind rather than arguing with it.

**The model is therefore asked a smaller question than it used to be**, and it
is asked it on the ACTION WORDS. The values are not its business — whatever it
returns, `decompose_validate.run_objects` writes this stage's resolved values
onto the intent afterwards, exactly as it always has.

The guards ride along unchanged (`llm_fallback.py`, ported in phase A):
`_guard_inventions` exists because a model once fabricated an event onto the
calendar (cycle 7), and `_honour_refusal` because a REFUSAL may be RESOLVED but
never overturned — a rule this codebase has already broken once, when the
per-item path re-implemented the commit test with the gates omitted.
"""
from __future__ import annotations

import logging
import re

from assistant import clock as _clock  # the moment the command was SAID
from assistant.engine.llmjudge.llm_fallback import _guard_inventions, _honour_refusal, _llm_trace
from assistant.engine.state import EngineState, Item

logger = logging.getLogger(__name__)


def friendly(item_id: str) -> str:
    """item_1 -> "part 1", item_1-2 -> "part 1.2" — legible in the trace chain."""
    return "part " + item_id.replace("item_", "").replace("-", ".")


#: The literal ask that grounds a default title — the noun IS in the words.
_EVENT_ASK = re.compile(
    r"\b(?:set|make|create|add|schedule|book|put)\b[^.!?]*?\b(event|reminder|appointment)\b"
    r"|\b(event|reminder|appointment)\b[^.!?]*?\b(?:set|make|create|add|schedule|book|put)\b",
    re.I)


def _event_fallback(text: str):
    """The event twin of the task fallback (hypothesis #2, cycle 5).

    Fires only after the model also produced nothing: when the words LITERALLY
    ask to set an event/reminder/appointment ("Set a event for the evening",
    "Set reminder for three o'clock") and the date recognizer grounds a when in
    those same words, the honest object is a default-titled event — noun and
    when are both in the transcript, so nothing is invented. No literal ask, or
    no grounded when, returns None and the item stays unknown; a time is never
    guessed.
    """
    m = _EVENT_ASK.search(text)
    if not m:
        return None
    noun = next(g for g in m.groups() if g)
    from assistant.intent.rule_parser import _extract_temporal
    t = _extract_temporal(text, _clock.today())
    if not (t.get("date") or t.get("start_time")):
        return None
    from assistant.actions.calendar.intent import CalendarIntent
    return CalendarIntent(title=noun.capitalize(), date=t.get("date"),
                          start_time=t.get("start_time"),
                          end_time=t.get("end_time"))


def _target_check_fallback(item: Item, verdict) -> tuple | None:
    """Narrow fallback for ONE shape: FastRule already built a valid object
    for this item (a `needs-target-check` DEFER means it did — that reason is
    only reached from a `Built`, see `fastrule/stage.py`) and asked the model
    to confirm it before committing, and the model's own attempt then failed
    validation outright (empty `match_title`, most often — see
    `llmjudge/experiments/RESULTS.md` cycle 17).

    Reusing FastRule's build is cheap (deterministic, no model call) and
    turns a hard failure into whatever that object resolves to — including a
    clean "I couldn't find …" when its title matches nothing, which this
    project already treats as the right answer for an unidentifiable target,
    rather than the generic "I couldn't read this part" a `ParseError`
    produces today. It does NOT replace the model call above: the model is
    still asked first and often improves on FastRule's own reading (measured
    2026-09-15: FastRule's rule parser read "vet appointment" as "calender"
    off "from my calender" — the model corrected it). This only covers the
    model's own attempt failing outright, not a case where the model produced
    a worse-but-valid answer.

    Only for `needs-target-check` — every other Defer reason means FastRule
    could not build an object at all, so there is nothing here to fall back
    to, and re-deriving the reading that already produced a REFUSAL or a
    missing-slots DEFER would not help.
    """
    if verdict is None or getattr(verdict, "reason", None) != "needs-target-check":
        return None
    from assistant.engine import llm as _llm
    from assistant.engine.fastrule import build as _build
    res = _build.build(item, parser=_llm.get_rule_parser())
    if isinstance(res, _build.Built):
        return res.action, res.intent
    return None


def _ask_the_model(item: Item, state: EngineState, cfg, verdict) -> list | None:
    """One item the rules could not build → intents, from the model.

    `verdict` is FastRule's `Defer`, so the model starts from the partial parse
    rather than cold, and a REFUSAL is honoured rather than re-litigated.
    """
    from assistant.engine import llm as _llm
    from assistant.engine.fastrule.fastrule import REFUSAL

    parser = _llm.get_parser(cfg)
    partial = getattr(verdict, "partial", None)
    got = (parser.parse_with_context(item.spoken(), partial)
           if partial is not None else parser.parse(item.spoken()))
    _llm_trace(state, parser, cfg, f"Read {friendly(item.id)}")
    got = _guard_inventions(got, item, state)
    if verdict is not None and verdict.reason_class == REFUSAL:
        got = _honour_refusal(got, verdict, item, state)
    return got


def take_deferrals(state: EngineState, cfg) -> None:
    """LLMJudge's FIRST job: answer whatever FastRule could not build.

    FastRule leaves a `Defer` on each item it declined (`slots["fastrule_defer"]`)
    and stops. This is the receiving end. It runs at the top of the llmjudge
    stage, BEFORE the crosscheck, because the crosscheck compares what was
    produced against what was said — and an item still waiting on the model has
    not been produced yet.
    """
    pending = []
    for item in list(getattr(state, "items", []) or []):
        d = (item.slots or {}).pop("fastrule_defer", None)
        if d is None:
            continue
        v = _Verdict(d.get("reason") or "", d.get("reason_class"))
        # `needs-target-check` carries the rule parser's OWN raw_slots forward
        # (fastrule/stage.py) — the model starts from what was already read
        # correctly instead of re-parsing cold. Reconstructed here rather than
        # kept as a live object, because `item.slots` had to stay JSON-safe to
        # cross the stage boundary.
        if d.get("raw_slots") is not None:
            from assistant.intent.rule_parser import RuleParseResult
            v.partial = RuleParseResult(
                confidence=d.get("rule_confidence") or 0.0,
                intents=[],
                missing_slots=d.get("missing_slots") or [],
                raw_slots=d.get("raw_slots") or {},
                transcript=d.get("transcript") or item.spoken())
        pending.append((item, v))
    if not pending:
        return
    rescue(state, cfg, pending)
    _expand(state)
    # The rescued intents still owe decompose_validate's object pass -- they did
    # not exist when the FastRule stage ran it.
    from assistant.engine.decompose_validate import stage as _dv
    _dv.run_objects(state, cfg)


class _Verdict:
    """The DEFER, rebuilt from what rode the item. Only the two fields the
    rescue reads survive the trip, which is deliberate: a partial PARSE object
    cannot be put on an item without making `slots` un-serialisable, and the
    model is given the item's words either way."""

    __slots__ = ("reason", "reason_class", "partial")

    def __init__(self, reason: str, reason_class: str | None) -> None:
        self.reason = reason
        self.reason_class = reason_class
        self.partial = None


def _expand(state: EngineState) -> None:
    """An item whose words parsed into SEVERAL intents becomes one sub-item per
    intent — per-item attribution is what keeps feedback from corrupting a
    neighbour (the row-75 lesson)."""
    from assistant.engine.fastrule.fast_track import kind_for

    out: list = []
    for item in state.items:
        got = (item.slots or {}).pop("_expanded", None)
        if not got:
            out.append(item)
            continue
        for j, (name, intent) in enumerate(got, start=1):
            out.append(Item(id=f"{item.id}-{j}", kind=kind_for(name),
                            text=item.text, slots=dict(item.slots),
                            action=name, intent=intent))
    state.items = out


def _unread(state: EngineState, item: Item, note: str) -> None:
    """The model gave no reading of this item: noted, and said to the speaker."""
    state.add_fix("llmjudge", "item_parse_failed", item.text[:40], "", note=note)
    state.messages.append(f"Sorry, I couldn't read this part: “{item.text[:60]}”.")


def rescue(state: EngineState, cfg, pending: list) -> None:
    """Consume FastRule's DEFERs. `pending` is [(item, Defer), …].

    Each item is handled on its own: one unreadable item must not kill its
    neighbours (a validation error on "bowling tuesday night" once took a whole
    command down). Honest per-item failure; the rest still executes.

    THE SAME HOLDS FOR THE MODEL GOING AWAY MID-COMMAND (TASKS.md row 92).
    Re-raising `LLMUnavailableError`/`LLMTimeoutError` used to unwind all the
    way past `_commit()` in the orchestrator — so a three-item command where
    the model answered two items and then dropped lost ALL THREE, not just
    the one it never got to. The gate `Engine.parse()`'s caller now runs
    before entering the deep track at all handles the common case (offline
    from the start); this is the narrower one, the model going away partway
    through a batch of deferred items. Once it is confirmed unreachable,
    retrying each remaining item would each pay its own timeout for an
    identical answer, so the rest are marked unread rather than attempted —
    honest per-item failure, same as a ParseError, not a silent auto-retry
    (which would risk the Mac's own pending-command queue and this loop both
    replaying the same words later).
    """
    from assistant.actions.todo.intent import CreateTodoIntent
    from assistant.exceptions import LLMTimeoutError, LLMUnavailableError, ParseError

    model_gone = False
    for item, verdict in pending:
        if item.slots is None:
            item.slots = {}
        item.slots["built_by"] = "model"
        if model_gone:
            _unread(state, item, "the model was unreachable for an earlier item")
            continue
        try:
            got = _ask_the_model(item, state, cfg, verdict)
        except (LLMUnavailableError, LLMTimeoutError) as e:
            model_gone = True
            logger.warning("Model unreachable on item %s: %s", item.id, e)
            _unread(state, item, str(e)[:120])
            continue
        except ParseError as e:
            logger.warning("Item %s failed to parse: %s", item.id, e)
            fb = _target_check_fallback(item, verdict)
            if fb is not None:
                item.action, item.intent = fb
                state.add_fix("llmjudge", "target_fallback", "", item.text[:40],
                              note="the model discarded a target FastRule "
                                   "already resolved; reused FastRule's own "
                                   "build instead of failing the item")
                continue
            _unread(state, item, str(e)[:120])
            continue

        # THE KIND-PRIMED RETRY. Segmentation judged these words an EVENT; a
        # parse that comes back with only todos or unknowns CONTRADICTS that
        # judgement. This is not re-deciding the kind -- it is enforcing the
        # upstream's answer against a model that disagreed with it, which is the
        # opposite relationship. Tasks had a fallback and events silently died
        # instead: the missing-event signature, 72% of event+task failures. One
        # retry, restating segment's own judgement in the words.
        if item.kind == "event" and got is not None and \
                not any(("event" in n or n in ("clarify", "query_schedule"))
                        for n, _ in got if n != "unknown"):
            try:
                from assistant.engine import llm as _llm
                parser = _llm.get_parser(cfg)
                retried = parser.parse(f"set an event: {item.spoken()}")
                _llm_trace(state, parser, cfg,
                           f"Re-read {friendly(item.id)} as an event")
            except Exception:
                retried = None
            # THROUGH THE GUARD, like every other model answer. This retry
            # assigned `got` straight from the parser, so it was a second door
            # into the defect `_guard_inventions` exists to close — and the
            # door most of the fabrications came through: 'Grocery List
            # Review' at Home survived a whole dev-100 run with the guard
            # widened, because it was never asked (found 2026-09-20 by looking
            # for the guard's fixes in the trace and finding none).
            retried = _guard_inventions(retried, item, state) if retried else retried
            if retried and any("event" in n for n, _ in retried if n != "unknown"):
                state.add_fix("generate", "event_kind_retry", "", item.text[:40],
                              note="the parse contradicted the item's event kind")
                got = retried

        # A MUTATION FRAME ANSWERED WITH A CREATE (2026-09-27). The front door
        # deferred "i no longer need to X, so delete it from the list" /
        # "never mind about X, take it off my list" / "X, done" because the
        # words say the thing already EXISTS, and the model then read them as
        # a new to-do — 11 wrong rows on Board D TRAIN (33e5bd9c). One retry,
        # the frame's own operation stated in the words, the same shape as the
        # event-kind retry above, and through the same guard.
        if got and all(n.startswith("create") for n, _ in got if n != "unknown"):
            from assistant.intent.rule_parser import mutation_frame_kind
            frame = mutation_frame_kind(item.spoken())
            if frame:
                ask = {"delete": "remove this from my to-do list",
                       "complete": "mark this to-do as done"}[frame]
                try:
                    from assistant.engine import llm as _llm
                    parser = _llm.get_parser(cfg)
                    retried = parser.parse(f"{ask}: {item.spoken()}")
                    _llm_trace(state, parser, cfg, f"Re-read {friendly(item.id)} as a {frame}")
                except Exception:
                    retried = None
                retried = _guard_inventions(retried, item, state) if retried else retried
                want = "delete_" if frame == "delete" else "complete_"
                if retried and any(n.startswith(want) for n, _ in retried):
                    state.add_fix("generate", "mutation_frame_retry", "create", frame,
                                  note="the words say the thing exists; the parse created it")
                    got = [(n, iv) for n, iv in retried if n.startswith(want)]

        # A CHANGE OR A DELETE ANSWERED WITH A NEW EVENT: the rules' own build,
        # whose missing target is reported as one, or nothing at all.
        from assistant.engine.decompose_validate.object_rules import books_instead
        if got and any(books_instead(item.spoken(), n) for n, _ in got):
            got = [(n, iv) for n, iv in got if not n.startswith("create")]
            if not got:
                from assistant.engine import llm as _llm
                from assistant.engine.fastrule import build as _build
                res = _build.build(item, parser=_llm.get_rule_parser())
                got = [(res.action, res.intent)] if isinstance(res, _build.Built) and not res.action.startswith("create") else []
            state.add_fix("llmjudge", "booked_instead", "create_event", got[0][0] if got else "",
                          note="the words change or remove an event; none is booked for them")

        # THE MIRROR FOR A TASK (2026-09-27). Segmentation read these words as
        # a TO-DO by rule — and a stated clock would have made them an event
        # before this (Q26) — so a model answer of create_event contradicts
        # the upstream judgement exactly as a todo answer does for an event
        # item above. It was accepted, and `_expand` then rewrote the kind
        # from the model's action: "set a reminder to fix the leaky faucet
        # next week" was booked as an event (found when Board D began running
        # ingest, which repairs "remindar" into the words this path reads).
        # Narrowed to the to-do it was judged to be, the model's title kept;
        # `run_objects` writes the resolved due date as for every item.
        if item.kind == "task" and got and any(n == "create_event" for n, _ in got):
            narrowed = []
            for n, iv in got:
                if n == "create_event":
                    title = str(getattr(iv, "title", "") or "").strip() or item.text.strip()
                    try:
                        narrowed.append(("create_todo", CreateTodoIntent(
                            titles=[title], due_date=getattr(iv, "date", None) or None)))
                        continue
                    except Exception:
                        pass
                narrowed.append((n, iv))
            state.add_fix("llmjudge", "task_kind_narrowed", "create_event", "create_todo",
                          note="the parse contradicted the item's task kind")
            got = narrowed

        empty = not got or all(n == "unknown" for n, _ in got)

        # THE TWO KIND-GROUNDED FALLBACKS. Both exist because segmentation
        # already judged what these words are, and a model that comes back
        # empty for them is the model failing the words, not the words failing
        # to be an event or a task.
        if empty and item.kind == "event":
            fb = _event_fallback(item.spoken())
            if fb is not None:
                item.action, item.intent = "create_event", fb
                state.add_fix("llmjudge", "event_fallback", "", item.text[:40],
                              note="literal set-an-event ask with a grounded when")
                continue
        if empty and item.kind == "task":
            # "submit the Haxaga grades" -> unknown, run 12. The item text IS
            # the task.
            try:
                item.action = "create_todo"
                item.intent = CreateTodoIntent(titles=[item.text.strip()])
                state.add_fix("llmjudge", "task_fallback", "", item.text[:40],
                              note="a task-kind item never parses to nothing")
                continue
            except Exception:
                pass

        if not got:
            # NOTHING SURVIVED, and silence is not an answer. An item reaches
            # here when the model produced only fabrications and the guard
            # removed them all — before the guard covered the event-kind
            # retry (2026-09-20) that was rare enough to go unnoticed, and
            # `_commit` skips an item with no intent, so the speaker got an
            # EMPTY reply to a command they had just spoken. The item is
            # flagged the way FastRule flags one it cannot build, which
            # `_commit` already reports and the panel already draws.
            item.blocked = ("I couldn't make out what to create from "
                            f"“{item.text[:40]}”")
            state.add_fix("llmjudge", "nothing_survived", item.text[:40], "",
                          note="every answer the model gave was ungrounded")
            continue
        if len(got) == 1:
            item.action, item.intent = got[0]
            continue
        # An item whose words parse into SEVERAL intents is expanded into
        # sub-items, one intent each — per-item attribution is what keeps
        # feedback from corrupting a neighbour (the row-75 lesson).
        item.slots["_expanded"] = [
            (name, intent) for name, intent in got]
