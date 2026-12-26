"""The assistant engine — the brain behind every surface.

`run_transcript()` is the single entry point — a thin shim over the
`Engine` object (Q7, Gil-approved 2026-09-06: object structure, identical
logic). The API server hands it text (from the phone, the Mac GUI, the
audit, the pending-retry loop) and gets back the response dict every client
already understands. `Engine` holds `transcript` — which runs once, before the
fast/deep decision — plus the re-runnable `stages`, the judge and the label
step (`assistant/engine/ARCHITECTURE.md` is the map, `DOCUMENTATION/ENGINE.md`
the canonical contract reference):

    X0 -> ingest -X1-> segmentation -X2-> decompose_validate
       -X3-> fastrule -X4-> llmjudge -> commit(+label)

    ingest              ingest/coalesce.py      queueing + coalescing
    transcript          ingest/repair.py        vocabulary repair + the gate
    segment             segmentation/           split into typed items
    decompose_validate  decompose_validate/stage.py  resolve, check, flag
    fastrule            fastrule/stage.py       items → objects to commit
    llmjudge            llmjudge/llmjudge.py    raw text vs. produced objects
    commit + label      here + label/label.py   write and categorise, one step

Re-cut 2026-09-08 with the rewire — decompose+validate became one box,
generate became fastrule, crosscheck became llmjudge, and label moved inside
commit. `state.STAGES` is the authoritative list; this docstring described the
superseded 8-step chain for a year of commits after it stopped being true.

The fast track is the same machinery short-circuited: when the rule parser is
confident about the whole input (`fastrule.objects.fast_propose`), the answer
is committed instantly and the deep track's cross-check runs behind it.

Stages exchange ONLY the EngineState (state.py). Each is replaceable alone;
fixing a weak stage never means touching this orchestrator or another stage.
"""

from __future__ import annotations

import logging
import os
import threading
from typing import Any

from assistant import clock as _clock  # the moment the command was SAID
from assistant import users as _users
from assistant.common.naming import keep_capitals
from assistant.engine import llm as _llm

# ONE ALIAS PER BOX in the chain (DOCUMENTATION/ENGINE_REWIRE.md):
#
#   X0 -> ingest -X1-> segmentation -X2-> decompose_validate -X3-> fastrule
#      -X4-> llmjudge -> commit(+label)
#
# Each is a stage module with the frozen `run(state, cfg) -> state`.
from assistant.engine import segmentation as _segment
from assistant.engine.component import Component, Stage
from assistant.engine.decompose_validate import stage as _decompose_validate
from assistant.engine.fastrule import fast_track as _fast_track
from assistant.engine.fastrule import stage as _fastrule
from assistant.engine.ingest import repair as _transcript
from assistant.engine.ingest.coalesce import coalesce  # noqa: F401  (re-exported: server.py and tests import it from here)
from assistant.engine.label import label as _label
from assistant.engine.llmjudge import llmjudge as _crosscheck
from assistant.engine.state import EngineState, ExecutedAction
from assistant.exceptions import AssistantError, TargetNotFound

logger = logging.getLogger(__name__)


def _brain_version() -> str:
    from assistant.trace import BRAIN_VERSION
    return BRAIN_VERSION

# Step 0, half one: one command at a time. Flask serves requests on threads,
# and two commands interleaving would race the anaphora context ("the one I
# just made") and the per-run trace. Waiting here is the ingest queue — FIFO,
# invisible, and the wait shows up honestly in the trace's total.
_run_lock = threading.Lock()


def load_config():
    """config.yaml is local-only (gitignored); fall back to the example, then
    defaults (CI). The engine owns its config loading — it must never import
    from the API layer, which imports it."""
    from assistant.config import AppConfig, ConfigError
    from assistant.config import load_config as _load
    for path in ("config.yaml", "config.example.yaml"):
        try:
            return _load(path)
        except ConfigError:
            continue
    return AppConfig()


def _no_bg() -> bool:
    """Tests and the audit set MACALENDAR_NO_WARMUP=1: no daemon threads —
    a background model load beside a running suite segfaults the interpreter."""
    return os.environ.get("MACALENDAR_NO_WARMUP") == "1"


class Engine(Component):
    """The brain as an object (Q7, Gil-approved 2026-09-06: "the logic
    doesn't change at all nor should the results, should just be cleaner").

    ONE FLAT CHAIN (Gil, 2026-09-08). A wrapper class used to hold the
    re-runnable stages; it carried no logic of its own and only marked a
    boundary that `judge`'s loop now makes explicit, so it is gone and its two
    methods live here.

        X0 -> ingest -X1-> segmentation -X2-> decompose_validate
           -X3-> fastrule -X4-> llmjudge -> commit(+label)

    `transcript` is deliberately OUTSIDE `stages`: it runs once, before the
    fast/deep decision, and re-running it would re-repair repaired words.
    Config is loaded per run — an Engine never caches what the user can edit
    between commands."""

    def __init__(self) -> None:
        self.transcript = Stage("transcript", _transcript)
        # The RE-RUNNABLE half: items are rebuilt from scratch on every pass,
        # so no field rule can apply twice.
        self.stages: list[Stage] = [
            Stage("segment", _segment),
            Stage("decompose_validate", _decompose_validate),
            Stage("fastrule", _fastrule),
        ]
        self.llmjudge = Stage("llmjudge", _crosscheck)
        # label is part of COMMIT now (Gil): a row is written and categorised
        # in one step, so nothing can be committed and left unlabelled.
        self.label = Stage("label", _label)

    def parse(self, state: EngineState, cfg, frozen: list | None = None,
              round_no: int = 0) -> None:
        """Steps 2→5 + the field rules — re-runnable (fresh items each time;
        loop-back mistakes are already on the state for the stages' prompts).

        FREEZE AND APPEND (Gil, 2026-09-10, `llmjudge/PLAN.md` §6.5). On a
        loop-back, `frozen` holds the objects the judge was happy with. They are
        NOT re-parsed — X1' describes only the failed asks, so re-parsing the
        good ones would either lose them or build them twice — and they are put
        back in front of whatever the retry produced.

        The alternative was committing the good ones mid-loop, which moves
        `_commit` inside the judge loop and buys partial commits, a
        retract-and-re-commit path and memory bookkeeping spanning rounds — for
        no user-visible gain, since the reply is only spoken once at the end
        either way.

        New items are re-identified with a round prefix. Segmentation numbers
        from `item_1` every time, so without this the retry's first item and a
        frozen `item_1` would be the same id — and item id is what per-item
        attribution, the revert specs and the command memory all key on.
        """
        state.items = []
        for stage in self.stages:
            stage.run(state, cfg)
        if frozen:
            for it in state.items:
                it.id = f"r{round_no}_{it.id}"
            state.items = list(frozen) + state.items

    def judge(self, state: EngineState, cfg) -> None:
        """The crosscheck loop alone — split from run() so the Q9 confirm
        gate can sit between parse and judge, exactly where the function
        orchestrator placed it (judging a parse that will only be OFFERED is
        wasted work and can loop-back for no reason)."""
        reentries = 0
        # A re-run starts from the same transcript and runs the same stages,
        # so if it would begin from the SAME items with the SAME complaint, it
        # produces the same answer. Looping again cannot help; it only spends
        # the budget and the user's seconds.
        #
        # Real usage, 2026-09-08: "Let an event to go out for a run now" —
        # one ask, ONE item, and segment was never in doubt (the atomicity
        # model scored it atomic at margin 9.20 against a floor of 0.25). The
        # loop re-ran the whole chain three times to the identical result, its
        # own trace saying "unchanged since the last attempt" each round, and
        # apologised after 30 seconds. Gil: "if it classified as one item, why
        # is it iterating?"
        seen_rounds: set = set()
        while reentries < _crosscheck.MAX_REENTRIES:
            # Fresh findings each round. Carrying earlier rounds' lists
            # forward tells the re-run's prompt not to repeat things it
            # already FIXED — noise that grows with every retry. Cleared
            # HERE (before the check that repopulates it) rather than before
            # the re-parse, which would throw away the mistake the re-parse
            # is supposed to learn from.
            state.mistakes = []
            self.llmjudge.run(state, cfg)
            loop_to = _loop_target(state)
            if loop_to is None:
                self._settle(state)
                return                      # judged and clean — commit it
            # X1' — the judge rewrites the utterance rather than handing the
            # same string back. Re-running a DETERMINISTIC Segmentation on
            # unchanged text returns the identical items, so without a rewrite
            # the loop can only spend the budget. No rewrite, no loop.
            rewritten = _crosscheck.rewrite_for_retry(state, cfg)
            if rewritten is None:
                break
            signature = (tuple(i.text for i in state.items),
                         tuple(sorted(f.detail for f in state.findings)))
            if signature in seen_rounds:
                break            # nothing changed and nothing will — say so
            seen_rounds.add(signature)
            reentries += 1
            state.retries[loop_to] = state.retries.get(loop_to, 0) + 1
            if state.trace:
                from assistant.trace import VERIFY
                state.trace.step(VERIFY, "Looping back",
                                 f"rewrote the command and re-entered at "
                                 f"segmentation "
                                 f"({reentries}/{_crosscheck.MAX_REENTRIES})")
            state.text = rewritten          # re-enter Segmentation on X1'
            self.parse(state, cfg, frozen=_frozen_items(state),
                       round_no=reentries)

        # Budget spent. The parse that will actually be committed is the one
        # from the LAST re-run, and until now it was never judged: the loop
        # exited straight into this message, which was written from findings
        # describing objects that no longer existed. Judge what we are about
        # to commit, then speak from THAT.
        #
        # ONLY WHEN A RE-RUN ACTUALLY HAPPENED. With reentries == 0 nothing has
        # changed since the judge above, so its findings are already the ones
        # we are about to commit against — re-judging the SAME state a second
        # time paid a full schema-constrained LLM extraction for an identical
        # answer, on rows that are already the slowest (p95 ~50 s,
        # dataset/loop_log.csv). This held even before the rewrite went live
        # (when reentries was always 0): the guard is about whether the state
        # changed, not about whether the rewrite exists.
        if reentries:
            self.llmjudge.run(state, cfg)
        _block_unresolved_subjects(state)
        # `state.findings` post-restructure (llmjudge/findings.py): the old
        # "missing" type doesn't exist any more — ungrounded_subject /
        # unsupported_field / not_an_ask replaced it — so ANY finding is now
        # the signal, not a type filter that would silently never match.
        if state.findings:
            state.messages.append(
                "I'm not sure I got every part of that right — worth a glance.")
        self._settle(state)

    def _settle(self, state: EngineState) -> None:
        """What the judge owes the speaker once the loop has stopped moving.

        Only COMMIT_FLAGGED findings produce a sentence, and only here — `run`
        executes on every round, so saying it there would apologise three times
        for one doubt.
        """
        for msg in _crosscheck.notices(state):
            if msg not in state.messages:
                state.messages.append(msg)




    def run(self, text: str, trace: Any = None, source: str = "ios",
            device: str = "", stream: str = "",
            current_view: str = "month", trace_run: str | None = None,
            supports_edit: bool = False, supports_confirm: bool = False) -> dict:
        """Parse and execute one transcript; return the API response dict.

        The response contract is frozen (clients depend on every key):
        message / actions / refresh / parse / transcript / original_transcript /
        corrections / trace / uncertain_words / hint [+ memory_id,
        verify_token, pending_id, needs_edit]. Additive: a client that does
        not know a key ignores it (`hint`, 2026-09-22, is the latest).
        """
        from assistant.trace import Trace

        # Step 0 — is this a command at all? Silence that transcribed to
        # nothing, and a recording that is only the word which ended it
        # ("execute", "that's it"), are not. The check used to live inside
        # stage 1, which meant a non-command first waited on `_run_lock`
        # behind whatever was running (up to ~50 s on a deep command) and
        # loaded the config, to then be thrown away. It is microseconds of
        # regex, so it happens here, before either.
        ignorable = _transcript.is_ignorable(text)

        # A LIVE command stamps the gate BEFORE its first model call, so a
        # running board stops starting new calls while this one parses
        # (`model_protocol.LIVE_QUIET_S`). A test or board source does not.
        from assistant import model_protocol as _mp
        if _mp.priority_for(source) == _mp.LIVE:
            _mp.note_live()

        trace = trace or Trace(source=source)

        if _transcript.another_language(text):
            from assistant.trace import DONE
            trace.step(DONE, "Not in English", _transcript.ENGLISH_ONLY)
            return {"message": _transcript.ENGLISH_ONLY, "actions": [], "refresh": "", "parse": "ignored",
                    "corrections": [], "trace": trace.to_list(), "memory_id": None,
                    "brain": _brain_version()}

        if ignorable:
            from assistant.trace import DONE
            logger.info("Nothing to act on in %r — exiting at ingest", (text or "")[:40])
            trace.step(DONE, "Nothing to do",
                       "Heard a stop word or a false start, nothing to act on.")
            return {"message": "", "actions": [], "refresh": "", "parse": "ignored",
                    "corrections": [], "trace": trace.to_list(), "memory_id": None,
                    "brain": _brain_version()}

        cfg = load_config()

        # STREAM EVERY RUN, not only the ones a caller opened for us.
        #
        # This used to hook `on_step` only when the caller supplied a
        # `trace_run` — which only the Mac GUI ever does. Zero of 47 Swift
        # files pass one, so a phone command published NOTHING for its whole
        # 4-40 seconds and then appeared, already finished, in one line. The
        # card advertises that it "fills in live while a command runs"; across
        # the bus's entire recorded history there is not one `begin` line, for
        # any surface. The live path existed and had never fired.
        #
        # The engine mints its own id when the caller has none, so the HUD sees
        # begin -> step -> step -> result for every command from every surface.
        # The final whole-run `trace` line is still written by `_publish`,
        # because `read_history` returns only those and History would otherwise
        # empty out — the cost is that a streamed run occupies ~10 lines
        # instead of 1, which is why MAX_ENTRIES moves with this change.
        from assistant import trace_bus as _tb
        if not trace_run:
            try:
                # The RAW source ("mac" / "ios"), matching the durable trace
                # line the same run writes at the end. Mapping to a display
                # name here gave one run two labels — begin said "iPhone" and
                # trace said "ios" — and the panel already renders either as
                # "from your iPhone", so the mapping bought nothing and broke
                # the guard that a command is recorded under one source.
                trace_run = _tb.publish_begin(source or "mac")
            except Exception:
                trace_run = None
        if trace_run:
            trace.on_step(lambda st: _tb.publish_step(trace_run, st.to_dict()))
            trace.on_boundary(lambda b: _tb.publish_boundary(trace_run, b))

        # THE LOCK WAIT, MADE VISIBLE. The Trace is constructed above, before
        # the acquire, so queueing time lands inside the trace clock and shows
        # up folded into the first stage — a "Vocabulary" step reading 4 s is
        # usually this. It is a real quantity and nothing named it.
        import time as _t

        from assistant import llm_bus as _bus
        _held = _run_lock.locked()
        _t0 = _t.perf_counter()
        # EVERY model call made below inherits this request's priority.
        #
        # The env var describes a PROCESS, and the API server is one process
        # serving the phone, the Mac and any test curl alike — so a
        # `source: "test"` command was getting LIVE priority purely by arriving
        # at a live process, and could sit in front of a real device's command.
        # Gil, 2026-09-10: *"real device takes precedence over test."*
        from assistant import model_protocol as _mp
        with _mp.serving(source), _run_lock:
            waited = int((_t.perf_counter() - _t0) * 1000)
            if _held and source != "test":
                _bus.note("lock", f"waited {waited} ms behind another command",
                          waited_ms=waited, source=source)
            # So every call this run makes is attributed and test traffic is
            # dropped at the transport rather than here. Only one IntentParser
            # cache exists post-restructure (engine/llm.py) — fastrule/objects.py
            # used to keep an independent second one; it is gone (TASKS.md row 91).
            for _mod in ("assistant.engine.llm",):
                try:
                    import importlib
                    _m = importlib.import_module(_mod)
                    if getattr(_m, "_parser", None) is not None:
                        _m._parser._bus_source = source
                except Exception:
                    pass
            return self._locked(text, trace, source, device, stream,
                                current_view, trace_run, supports_edit,
                                supports_confirm, cfg)

    def _locked(self, text, trace, source, device, stream, current_view,
                trace_run, supports_edit, supports_confirm, cfg) -> dict:
        from assistant.trace import DONE

        state = EngineState(raw_text=text, source=source, device=device,
                            stream=stream, current_view=current_view,
                            supports_edit=supports_edit,
                            supports_confirm=supports_confirm, trace=trace)

        # -- step 1: transcript repair --------------------------------------
        self.transcript.run(state, cfg)
        if state.ignored:
            # Not parsed, not executed, and above all not remembered: a false
            # start in the history teaches the model that junk is normal.
            logger.info("Ignoring a transcript with nothing in it: %r", text[:40])
            return {"message": "", "actions": [], "refresh": "", "parse": "ignored",
                    "corrections": [], "trace": trace.to_list(), "memory_id": None,
                    "brain": _brain_version()}
        if state.needs_edit:
            # The gate: the client shows an editor and resubmits; nothing
            # executes on a transcript the vocabulary doubts.
            trace.step(DONE, "Checking with you",
                       "Some words look off — asking for an edit before acting.")
            return {"message": "I want to be sure I heard you right — please check "
                               "the transcription.",
                    "actions": [], "refresh": "", "parse": "needs_edit",
                    "needs_edit": state.needs_edit,
                    "transcript": state.text, "original_transcript": state.raw_text,
                    "corrections": state.corrections, "trace": trace.to_list(),
                    "uncertain_words": state.needs_edit, "brain": _brain_version()}

        # -- the PARALLEL one-shot engine (measuring instrument, off by
        # default) --------------------------------------------------------
        # MACALENDAR_ONESHOT=1 replaces the whole chain with a single
        # schema-constrained model call (engine/LLM_one_shot). It exists to
        # answer whether the deep track earns its complexity, and it commits
        # through the SAME `_commit` below so the only difference between the
        # two runs is how the objects were decided.
        oneshot = os.environ.get("MACALENDAR_ONESHOT") == "1"

        # -- track selection ------------------------------------------------
        try:
            if oneshot:
                # The whole chain replaced by ONE call. Falls through to the
                # same bookkeeping below — reply, memory, trace, response dict
                # — so the two runs differ in how the objects were decided and
                # in nothing else.
                from assistant.engine import LLM_one_shot as _oneshot
                _oneshot.run(state, cfg)
                _commit(state, cfg)      # labels inside
                fast = False
            else:
                fast = cfg.engine.fast_track and _fast_track.fast_propose(state, cfg)
            if fast:
                _decompose_validate.run_objects(state, cfg)
                # THE FAST TRACK HAS NO X2 OR X3, and the panel should say so
                # rather than showing a gap. The rules read the whole command
                # and produced objects in one move — that IS the fast track —
                # so the boundary it publishes is X4 with a note that the two
                # middle values were never formed.
                try:
                    from assistant.engine import boundary as _b
                    _b.emit_fast(state)
                except Exception:
                    logger.debug("Could not publish the fast-track boundary", exc_info=True)
                # The confirm gate, on THIS branch too (Gil, 2026-09-17). It
                # lived only on the deep side, so a fast row could not ask
                # anything — and the row that most needs to ask is a fast one:
                # a date CHOSEN out of a range ("book yoga next week"), flagged
                # by `fast_propose`. Routing those to the deep track instead
                # would buy the same question for a ~40 s model walk, so the
                # gate moves to meet them. Same two calls the deep branch
                # makes, after run_objects so the offer shows the final
                # objects, and before _commit so nothing is written.
                #
                # No stage is added, renamed or reordered by this, so the chain
                # `trace.CHAINS` publishes is unchanged and BRAIN_VERSION does
                # not move; `test_panel_agreement.py` is the check on that.
                proposal = _confirm_proposal(state)
                if proposal:
                    return _confirm_response(state, cfg, proposal, trace_run)
                _commit(state, cfg)      # labels inside
                # The deep track runs BEHIND the instant answer: extraction-
                # based cross-check against what was just committed, patched
                # through the verify-token contract the clients already speak.
                _start_background_verify(state, cfg)
            elif not oneshot:
                # FAIL FAST (TASKS.md row 92). FastRule declined, so the deep
                # track is about to walk segmentation, decompose_validate and
                # fastrule before the FIRST model call even happens — paying
                # for all of it only to fail at the end on a Mac that was
                # already offline. `start_pending_retry_loop` already checks
                # this before EVERY retry; a live command gets the same
                # question before its FIRST attempt. `_parse_error_response`
                # (below) already knows how to queue on "offline" in the
                # message and give the honest reply — this reuses that path
                # rather than duplicating it.
                from assistant.engine import llm as _reach
                if not _reach.is_reachable(cfg):
                    from assistant.exceptions import OllamaUnavailableError
                    raise OllamaUnavailableError(
                        f"Ollama offline at {cfg.ollama.base_url}")
                no_card = _reach.unavailable(cfg)
                if no_card:
                    from assistant.exceptions import GpuUnavailableError
                    raise GpuUnavailableError(f"No graphics card can take the model now: {no_card}")
                self.parse(state, cfg)
                # The confirm gate (Q9), the same shape as the needs_edit
                # gate: parse finished and validated, nothing written, the
                # client said it can ask. Step 4 flagged the item
                # (slots["confirm_create"]); stop before judge and commit.
                proposal = _confirm_proposal(state)
                if proposal:
                    return _confirm_response(state, cfg, proposal, trace_run)
                # SAVE WHAT IS READY (Gil, 2026-09-24, option 1): the objects
                # the rules built and the judge passes are written NOW, before
                # the model reads the rest — see `_commit_ready`.
                _commit_ready(state, cfg)
                self.judge(state, cfg)
                _commit(state, cfg)      # labels inside
        except AssistantError as e:
            return _parse_error_response(state, cfg, e)

        # -- bookkeeping: reply, memory, logs, trace bus ------------------------
        # A loop-back re-runs generate, and a per-item failure message from each
        # attempt survives on the state — saying "I couldn't read this part"
        # three times is one apology and two bugs. Consecutive duplicates fold.
        deduped: list = []
        for m in state.messages:
            if m and (not deduped or m != deduped[-1]):
                deduped.append(m)
        response_msg = " ".join(deduped)
        action_names = [ex.action for ex in state.executed if ex.ok]
        logger.info("%s Response: %s | refresh=%s | parse=%s",
                    "[mac]" if source == "mac" else "[ios]",
                    response_msg, state.refresh or "none", state.parse_path)

        _log_nlu(state, action_names)
        if state.parse_path == "fast":
            # The fast path has ANSWERED, but a background review still runs — so
            # this is not "Done", it is "answered, reviewing". Saying Done here read
            # as finished when it was not.
            trace.step(DONE, "Fast answer",
                       f"rules answered in {trace.total_ms / 1000:.1f} s · reviewing in the background",
                       path=state.parse_path)
        else:
            trace.step(DONE, "Done",
                       f"deep path · {trace.total_ms / 1000:.1f} s total",
                       path=state.parse_path)
        state.memory_id = _record_memory(state, cfg, response_msg)
        _mine_reformulations(state, cfg)

        resp: dict = {
            "message": response_msg,
            "actions": action_names,
            "refresh": state.refresh,
            "parse": state.parse_path,
            "transcript": state.text,
            "original_transcript": state.raw_text,
            "corrections": state.corrections,
            "trace": trace.to_list(),
            # The X_i values, for the panel's flow strip. A client that does
            # not know the key ignores it; the response contract is additive.
            "boundaries": trace.boundaries_to_list(),
            "uncertain_words": _transcript.uncertain_words(state.text),
            "brain": _brain_version(),
            # One coaching line for the client to draw once, or None. Its own
            # key because `message` is SPOKEN — appended there, a tip would be
            # read aloud on every command.
            "hint": _hint(state),
            # WHAT was written, as row references — so a client can compare a
            # reading of its own against the engine's (assistant/offline).
            "committed": [{"kind": ex.record[0], "id": ex.record[1], "action": ex.action}
                          for ex in state.executed
                          if ex.ok and ex.record and ex.record[1] is not None],
        }
        # An event that is ALSO a to-do (DEVQA Q50/Q51/Q61): both rows and the
        # reason for each, so the card can say why it is two things, not one.
        linked = [it.slots["linked"] for it in state.items if it.slots.get("linked")]
        if linked:
            resp["linked"] = linked
        # WHERE the rows are, for the card's "go to" buttons (2026-12-13).
        go_to = _go_to_rows(state)
        if go_to:
            resp["go_to"] = go_to
        if state.memory_id is not None:
            resp["memory_id"] = state.memory_id
        if state.verify_token:
            resp["verify_token"] = state.verify_token

        _publish(state, resp, trace_run)
        return resp


# ---------------------------------------------------------------------------
# The singleton + the compatibility shim (Q7: the server keeps its call)
# ---------------------------------------------------------------------------

_engine = Engine()


def run_transcript(text: str, trace: Any = None, source: str = "ios",
                   device: str = "", stream: str = "",
                   current_view: str = "month", trace_run: str | None = None,
                   supports_edit: bool = False,
                   supports_confirm: bool = False) -> dict:
    """Thin shim over Engine.run — the entry point every caller already has.
    Kept by design (Q7): the server, the audit and the pending-retry loop go
    on calling this; the brain behind it is the Engine object."""
    return _engine.run(text, trace=trace, source=source, device=device,
                       stream=stream,
                       current_view=current_view, trace_run=trace_run,
                       supports_edit=supports_edit,
                       supports_confirm=supports_confirm)



# ---------------------------------------------------------------------------
# Commit — the only place the engine touches the database, via the actions
# ---------------------------------------------------------------------------

def _why_linked(item) -> str:
    """Why the to-do rides with the event, in the speaker's terms. The rule that
    set `linked_todo` says so in `slots["linked_todo_why"]`; an item whose rule
    did not (a reading from before this note existed) gets the honest general
    reason — it repeats, or it is both a thing at a time and a thing to do."""
    said = item.slots.get("linked_todo_why")
    if said:
        return said
    if getattr(item.intent, "recurrence", None):
        return ("it repeats, so one rolling to-do stands for the series and "
                "moves on when you tick it (Q61)")
    return "it happens at a set time and is also something to do"


def _note_linked_todo(state: EngineState, item, record) -> None:
    """When an event was filed with its linked to-do, say so in the trace with
    the reason for BOTH readings, and keep the pair for the response.

    Until 2026-12-13 the card showed one row — "Created event …" — and the
    to-do appeared only as a clause in the reply, so a thing that was an event
    AND a to-do looked like it had been read as one. Reads the row back rather
    than trusting the flag: the to-do is reported only if it exists."""
    if not (record and record[0] == "event" and getattr(item.intent, "linked_todo", False)):
        return
    try:
        from assistant.db import get_db
        todo = get_db().linked_todo(record[1])
    except Exception:  # noqa: BLE001 — the note is a courtesy, never a failure
        return
    if not todo:
        return
    why = _why_linked(item)
    title = getattr(item.intent, "title", "") or ""
    item.slots["linked"] = {"event_id": record[1], "todo_id": todo["id"],
                            "title": title, "why": why}
    if state.trace:
        from assistant.trace import EXECUTE
        state.trace.step(EXECUTE, "Event and to-do",
                         f"Filed as an event (it has a time) and as a to-do: {why}.",
                         item_id=item.id)


_GO_TO_MAX = 12


def _go_to_rows(state: EngineState) -> list[dict]:
    """The rows this command wrote and left standing, as a client can open them.

    `committed` says WHAT was written, for the phone to compare readings with;
    a "go to" button needs WHERE — a title and the day — and a row that a
    delete just removed is nowhere. So each id is read back from the calendar
    and a row that is gone is left out. An event comes before its to-do, in
    the order the commands were said; a long command's list is capped, because
    the card shows the first few and a menu has to stay readable.

    Additive on purpose: a client that does not know `go_to` ignores it, and
    `committed` (which the offline protocol pins) is unchanged."""
    out: list[dict] = []
    seen: set = set()

    def _add(kind: str, row_id, row: dict | None) -> None:
        if row is None or (kind, row_id) in seen or len(out) >= _GO_TO_MAX:
            return
        seen.add((kind, row_id))
        out.append({"kind": kind, "id": row_id,
                    "title": row.get("title") or "",
                    "date": (row.get("date") if kind == "event" else row.get("due_date")) or "",
                    "start_time": (row.get("start_time") or "") if kind == "event" else ""})

    try:
        from assistant.db import get_db
        db = get_db()
        for it in state.items:
            for ex in state.executed:
                if ex.item_id != it.id or not ex.ok or not ex.record or ex.record[1] is None:
                    continue
                if "delete" in ex.action:
                    continue
                kind, row_id = ex.record[0], ex.record[1]
                _add(kind, row_id, db.get_event(row_id) if kind == "event" else db.get_todo(row_id))
            pair = it.slots.get("linked")
            if pair:
                _add("todo", pair["todo_id"], db.get_todo(pair["todo_id"]))
    except Exception:  # noqa: BLE001 — a button is a courtesy, the answer stands without it
        logger.warning("Could not read back the rows for the go-to buttons", exc_info=True)
        return []
    return out


def _commit_ready(state: EngineState, cfg) -> None:
    """Write, before the model is called, every object already built and clean.

    Gil, 2026-09-24, from his phone: a six-ask command took 48.9 s and showed
    nothing until it finished, although 4 of the 6 objects were built by the
    rules in 1.9 s — they waited for the model to read the other 2, because
    the loop froze good objects and wrote everything at the end (PLAN §6.5).
    Asked to choose, he picked *"save what's ready right away"*, accepting that
    an object written early is not re-litigated by a later round.

    Only when the model is about to be called (some item was deferred and has
    no object yet): with nothing to wait for, the judge is quick and the end
    commit is as fast as this would be. An object is ready when it has an
    intent, is not blocked, and the judge's own `verdict.judge` finds nothing
    against it. It is written through `_commit` itself — same labels, same
    trace steps (the phone refreshes on the first `execute`), same messages —
    and marked `slots["committed_early"]`, which `_commit` then skips.

    Called from the live path only (`_locked`), never from `Engine.judge`:
    Board D and the other boards drive parse and judge themselves on a scratch
    store, and writing mid-judge there would change what later rows find.
    """
    waiting = [it for it in state.items
               if it.intent is None and not it.blocked]
    built = [it for it in state.items
             if it.intent is not None and not it.blocked and it.action
             and it.action != "unknown"]
    if not waiting or not built:
        return
    try:
        from assistant.engine.llmjudge import verdict as _verdict
        found = _verdict.judge(state, _verdict.collect(state))
    except Exception:
        return                      # when in doubt, keep the old order
    flagged = {f.item_id for f in found}
    ready = [it for it in built if it.id not in flagged]
    if not ready:
        return
    everything = state.items
    try:
        state.items = ready
        _commit(state, cfg)
    finally:
        state.items = everything
    for it in ready:
        it.slots["committed_early"] = True


def _report_not_found(state: EngineState, item, pretty: str, message: str) -> None:
    """A target that could not be found: said, recorded as a failed action, traced."""
    from assistant.trace import EXECUTE
    state.messages.append(message)
    state.executed.append(ExecutedAction(
        item_id=item.id, action=item.action, message=message, ok=False))
    if state.trace:
        state.trace.step(EXECUTE, pretty, message, ok=False)


def _commit(state: EngineState, cfg) -> None:
    """Write the objects, then LABEL them — one step (Gil, 2026-09-08).

    Labelling used to be a separate stage after commit, which meant a row could
    be written and left uncategorised if anything between the two raised. A row
    is now written and categorised together, or not at all.
    """
    from assistant.intent.context import ContextMemory
    from assistant.trace import EXECUTE

    registry = _llm.get_registry()
    ctx = ContextMemory()
    refresh_set: set = set()

    idx = len([e for e in state.executed if e.ok])   # continue after anything saved early
    for item in state.items:
        if item.slots.get("committed_early"):
            continue                      # written by `_commit_ready`, before the model
        if item.blocked:
            # Refused, and the refusal explained — never silently dropped.
            title = getattr(item.intent, "title", None) or item.text[:40]
            if item.intent is None:
                # NOT AN OBJECT AT ALL, rather than an object held back. The
                # two want different words: "I didn't book 'thanks'" implies
                # there was something to book. This branch has to come before
                # the `intent is None` skip below, which is what silently
                # swallowed these items until 2026-09-10.
                state.messages.append(
                    f"I left '{item.text[:40]}' alone — {item.blocked}.")
            else:
                state.messages.append(f"I didn't book '{title}': {item.blocked}.")
            if state.trace:
                # `outcome` is the key both panels draw a chip from — the Mac
                # card's `_OUTCOMES`, the phone timeline's switch (2026-09-22).
                state.trace.step(EXECUTE, "Held back", f"{item.id}: {item.blocked}",
                                 ok=False, outcome="held_back", item_id=item.id)
            continue
        if item.intent is None:
            continue                      # dropped by a validate rule (traced there)
        if item.action == "unknown":
            logger.warning("Unknown intent for item %s: %s", item.id, item.text[:60])
            state.messages.append("Sorry, I didn't understand that.")
            if state.trace:
                state.trace.step(EXECUTE, "Unknown intent",
                                 "The model returned no recognisable action", ok=False)
            continue
        action_cls = registry.get(item.action)
        if action_cls is None:
            logger.warning("No action class for: %s", item.action)
            if state.trace:
                state.trace.step(EXECUTE, item.action, "No such action registered", ok=False)
            continue
        pretty = item.action.replace("_", " ").title()
        try:
            ev_before, td_before = ctx.last_event_id, ctx.last_todo_id
            touched_before = ctx.touched_seq
            keep_capitals(item.intent, state.raw_text)
            try:
                result = action_cls().execute(item.intent, cfg)
            except TargetNotFound as nf:
                # Empty slots surface as "I couldn't find …", which is the
                # right answer when the target cannot be identified. Guessing
                # is not. But a parse that matches nothing is the one signature
                # of a misread that only execution can reveal — the rules'
                # "Walk Mark's dog" → complete_todo 'walk mark stalk', and the
                # LLM's "night shift tomorrow 8pm–6am" → update_event on an
                # event that never existed (run 9) — so a single-action command
                # earns one second opinion before the not-found stands,
                # whichever track produced it. Ownership of this recheck moves
                # into step 6 when it absorbs the last of the old bolt-ons.
                # THE OTHER LIST FIRST (2026-09-24): "rename pack for the trip
                # to …" routed to the calendar finds nothing there, while the
                # to-do sits on the to-do list — the biggest group of wrong-
                # kind misses on changes. Deterministic and cheap, so it runs
                # before the model's second opinion, and for every item.
                replacement = _other_store(state, item)
                if replacement is None and len(state.items) == 1 and not state.messages:
                    replacement = _recheck_not_found(state, cfg, item)
                if replacement is None:
                    _report_not_found(state, item, pretty, nf.message)
                    continue
                item.action, item.intent = replacement
                keep_capitals(item.intent, state.raw_text)
                action_cls = registry.get(item.action)
                if action_cls is None:
                    state.messages.append(nf.message)
                    continue
                pretty = item.action.replace("_", " ").title()
                try:
                    result = action_cls().execute(item.intent, cfg)
                except TargetNotFound:
                    # The second reading found nothing either: the FIRST
                    # not-found is the honest answer, not an "Error: …".
                    _report_not_found(state, item, pretty, nf.message)
                    continue
            record = None
            if ctx.last_event_id != ev_before and ctx.last_event_id is not None:
                record = ("event", ctx.last_event_id, item.action, idx)
            elif ctx.last_todo_id != td_before and ctx.last_todo_id is not None:
                record = ("todo", ctx.last_todo_id, item.action, idx)
            # WHAT A CHANGE REPLACED (2026-09-24). An update, delete or
            # complete notes the row as it was just before writing, so the
            # review sheet can show it and "nothing should have been done"
            # can put it back. A delete used to link no record at all — the
            # context forgets a deleted row — so a wrong delete could not
            # even be seen in review, let alone undone.
            if ctx.touched_seq != touched_before and ctx.touched:
                t_kind, t_id, t_row = ctx.touched
                item.slots["before_row"] = {"kind": t_kind, "id": t_id, "row": t_row}
                if record is None or (record[0], record[1]) != (t_kind, t_id):
                    record = (t_kind, t_id, item.action, idx)
            state.messages.append(result or "")
            # A FLAG, NOT A BLOCK (Gil, 2026-09-08; observance and quiet-hours
            # share this mechanism) is only honest if it reaches the speaker —
            # `item.slots["flags"]` was written since the observance gate's
            # 2026-09-08 rewrite but nothing ever read it back until now, so
            # every flagged event committed with no note at all.
            for flag in item.slots.get("flags") or []:
                reason = flag.split(": ", 1)[-1] if ": " in flag else flag
                state.messages.append(f"Note: {reason}.")
            # A BARE 7 OR 8 the speaker was not asked about (no client that
            # can render a prompt). Gil ruled on 2026-09-20 that the genuine
            # ambiguity is worth asking about; when nobody can be asked, the
            # assumption is at least SAID, so the speaker can correct it in
            # one sentence instead of finding the event at the wrong hour.
            hour = item.slots.get("assumed_pm")
            if hour:
                state.messages.append(
                    f"I read \"{hour}\" as {hour} PM — say \"change it to "
                    f"{hour} AM\" if you meant the morning.")
            state.executed.append(ExecutedAction(
                item_id=item.id, action=item.action, message=result or "",
                ok=True, record=record))
            if state.trace:
                state.trace.step(EXECUTE, pretty, result or "done")
            _note_linked_todo(state, item, record)
            if "event" in item.action:
                refresh_set.add("events")
            elif "todo" in item.action:
                refresh_set.add("todos")
            elif getattr(action_cls, "refreshes", None) in ("events", "todos"):
                # An action outside events/todos says what its row redraws
                # (add_occasion: the calendar's banners, DEVQA Q73). Only the
                # two real answers — anything else would reach the reply's JSON.
                refresh_set.add(action_cls.refreshes)
            idx += 1
        except Exception as e:
            logger.exception("Action %s failed: %s", item.action, e)
            state.messages.append(f"Error: {e}")
            state.executed.append(ExecutedAction(
                item_id=item.id, action=item.action, message=str(e), ok=False))
            if state.trace:
                state.trace.step(EXECUTE, pretty, f"Failed: {e}", ok=False)

    # Merged with what an early commit already refreshed (`_commit_ready`).
    if state.refresh == "both":
        refresh_set |= {"events", "todos"}
    elif state.refresh:
        refresh_set.add(state.refresh)
    if "events" in refresh_set and "todos" in refresh_set:
        state.refresh = "both"
    elif refresh_set:
        state.refresh = refresh_set.pop()

    # LABEL, in the same step as the write (Gil): category + colour for events,
    # tags for tasks. Never left for a later stage, so a committed row is never
    # an uncategorised one.
    _label.run(state, cfg)

def _hint(state: EngineState) -> dict | None:
    """One coaching hint for the client to show after this reply, or None.

    Two codes, both title classes from the real-usage board (Gil,
    2026-09-22 — tips on the phone, keyed on the reply), in priority order:

    - `title_refused` — an item held back because nothing in the words named
      the thing (`_block_unresolved_subjects`, the rescue's nothing-survived
      block). NOT the FastRule flags: 'thanks' left alone is not a title
      problem, and a hint there would coach the speaker for nothing.
    - `bare_title` — a create that COMMITTED with a title that is only the
      kind of thing: 'meeting', 'an appointment'. Q41 keeps committing these
      (the day and time are right, and a refusal would cost the event), so
      the hint is the one thing that can make the next title better.

    The words are `assistant.tips.HINTS`; this only picks the code.
    """
    from assistant import tips as _tips
    for it in state.items:
        if it.blocked and (it.slots or {}).get("fastrule_result") not in (
                "bad_item", "not_an_ask"):
            return _tips.hint("title_refused")
    done = {ex.item_id for ex in state.executed if ex.ok}
    for it in state.items:
        if (it.id in done and it.action in ("create_event", "create_todo")
                and _tips.is_bare_title(getattr(it.intent, "title", "") or "")):
            return _tips.hint("bare_title")
    return None


def _loop_target(state: EngineState) -> str | None:
    """"segment", or None when nothing here earns a loop.

    The decision moved into `llmjudge/findings.py::ROUTE` on 2026-09-10
    (PLAN.md §6.4): the route is a property of the FINDING TYPE, decided in one
    table, rather than a condition spelled out at each call site. Two types earn
    a round and two do not, and the two that do not are the 2026-09-08 loop
    storm in code form — a rewrite cannot invent a date nobody said, and a
    re-run cannot un-produce an extra (segment is under-split-biased, so an
    extra is far more often the matcher's artefact than real over-production;
    run 8 measured 39 loop storms, most of them exactly that).

    The TARGET is still always segment: it is the earliest re-runnable stage and
    a segment re-run rebuilds everything after it. Only stages whose re-run
    rebuilds intents are loopable — re-running the field rules on the SAME
    objects would double-apply them.
    """
    from assistant.engine.llmjudge import findings as _findings
    return "segment" if _findings.wants_rewrite(state.findings) else None


def _block_unresolved_subjects(state: EngineState) -> None:
    """The loop has stopped and a subject that NAMES NOTHING is still standing.
    Hold that object back instead of writing it.

    THE SAME CONTRACT THE FAST PATH HAS, applied to the deep path (Gil's
    plan item 4, dev-100 2026-09-20). `Gatekeeper` REFUSES "create an event
    now to go out for a run" because 'event' is the program's word for a
    calendar entry, not a name for one — and CLAUDE.md records that the
    per-item path once re-committed exactly what the front door had vetoed.
    The judge had the same hole at the other end: it raised the finding every
    round, could not rewrite its way out of it (no rewrite can invent a
    subject nobody said), and then committed the object anyway. Four rows of
    the checkpoint, and one of them written TWICE — an event called
    'remind me', and 'this on my calender', and 'Appointment', and the
    rescue's 'Grocery List Review'.

    NARROW ON PURPOSE, and the narrowness is the measured part:

    * only `ungrounded_subject` — a COORDINATED or UNSPLIT subject has a real
      title and is two asks in one, so blocking it would lose a real event;
    * only a subject `_GENERIC_TARGET_RE` calls a program word or a pronoun.
      A subject that is SPECIFIC but unsupported ("Washington, D.C trip" from
      a command that said Washington) still commits with its notice: a wrong
      title is something the speaker can fix in one tap, a missing event is
      not.

    Deleting is destructive and so is silence; the item carries its reason to
    `_commit`, which says "I didn't book 'X'" in the reply and draws a held-
    back step in the panel.
    """
    from assistant.engine.llmjudge import findings as _findings
    from assistant.engine.llmjudge.gatekeeper import _GENERIC_TARGET_RE

    blamed = {f.item_id for f in state.findings
              if f.type == _findings.UNGROUNDED_SUBJECT and f.item_id}
    if not blamed:
        return
    for it in state.items:
        if it.id not in blamed or it.blocked or it.intent is None:
            continue
        title = (getattr(it.intent, "title", None)
                 or " ".join(getattr(it.intent, "titles", None) or [])
                 or getattr(it.intent, "match_title", None) or "")
        if title and _GENERIC_TARGET_RE.match(title.strip()):
            it.blocked = ("I couldn't tell what to call it, and "
                          f"“{title.strip()}” is my word for a calendar entry, "
                          "not a name for one")
            if state.trace:
                from assistant.trace import VERIFY
                state.trace.step(VERIFY, "Held back",
                                 f"{it.id}: the subject is still unresolved "
                                 f"after {state.retries.get('segment', 0)} "
                                 f"rewrite(s)", ok=False)


def _frozen_items(state: EngineState) -> list:
    """The objects the judge did NOT send back — everything X1' leaves out.

    An item is frozen when no rewrite-routed finding names it. A `missing`
    finding names no item at all (nothing was produced for it), so it freezes
    nothing and simply adds an ask the retry has to recover. An
    `ungrounded_subject` names the object whose subject failed, and that one is
    the object being retried, so it is not frozen.
    """
    from assistant.engine.llmjudge import findings as _findings

    blamed = {f.item_id for f in _findings.rewritable(state.findings) if f.item_id}
    return [it for it in state.items
            if it.id not in blamed and it.intent is not None and it.action]


# ---------------------------------------------------------------------------
# Fast track's background verify — the deep track running behind the answer
# ---------------------------------------------------------------------------

def _verify_store():
    """The token store the clients poll (GET /voice/verify/<token>). It lives
    with the HTTP layer; both sides import lazily so neither owns the other at
    import time."""
    from assistant.api.server import _verify_lock as lock
    from assistant.api.server import _verify_store as store
    return store, lock


def _start_background_verify(state: EngineState, cfg) -> None:
    """Issue a verify token and run the cross-check behind the instant answer.

    Patch tiers, applied here when the check disagrees:
      • additive (a missing ask): parsed and committed, minor severity —
        "I also added …".
      • title (a placeholder like "meeting"): renamed in place, minor.
      • destructive (an extra row): honoured only when `self_check_apply`
        says so — the old always-on verifier measurably proposed far more
        than it fixed, so removal ships ADVISORY: said, not done.
    """
    # A measurement run (or the test suite) must not spawn an LLM call per
    # fast-committed row: MACALENDAR_NO_WARMUP is the project's "no daemon
    # threads" flag and two of the three spawn sites already honour it. This
    # one did not, and the cost grew with the fast path — the sealed-test
    # eval showed p95 136 s with half the traffic committing fast (engine
    # audit, P8).
    if _no_bg() or state.source == "test":
        return
    reconcile = getattr(cfg.engine, "reconcile", "always")
    if reconcile == "uncertain" and state.rule_confidence >= 0.95:
        return
    import uuid

    token = str(uuid.uuid4())
    store, lock = _verify_store()
    import time as _t
    with lock:
        store[token] = {"ready": False, "correction": None, "expires": _t.time() + 120}
    state.verify_token = token

    def _work() -> None:
        try:
            correction = _background_verify(state, cfg)
        except Exception as e:
            logger.debug("Background verify failed: %s", e)
            correction = None
        with lock:
            if token in store:
                store[token]["ready"] = True
                store[token]["correction"] = correction or {"ok": True}

    # users.thread: the self-check writes the SPEAKER's memory, not whoever
    # the process default is (a new thread starts with no bound user)
    _users.thread(target=_work, daemon=True, name="crosscheck-bg").start()


def _background_verify(state: EngineState, cfg) -> dict | None:
    """The check itself, on the worker thread. Returns the correction payload
    for the verify endpoint (None = agreed)."""
    from assistant.engine.decompose_validate.text_helpers import is_placeholder_title

    speech: list[str] = []
    refresh: set = set()
    reverts: list = []
    severity = "minor"

    # A placeholder title ("meeting") is renamed before anything else — 22 of
    # 37 flagged titles in a week were the bare word "meeting".
    for ex in state.executed:
        if not (ex.ok and ex.record and ex.record[0] == "event"
                and ex.record[2] == "create_event"):
            continue
        from assistant.db import get_db
        ev = get_db().get_event(ex.record[1])
        if ev and is_placeholder_title(ev["title"], cfg):
            try:
                better = _llm.get_parser(cfg).fix_title_async(
                    state.text, ev["title"])
            except Exception:
                better = None
            if better and better.strip().lower() != ev["title"].strip().lower():
                get_db().update_event(ex.record[1], title=better.strip())
                speech.append(f"I named it “{better.strip()}”.")
                refresh.add("events")

    _crosscheck.run(state, cfg)
    # THE `missing` BRANCH IS GONE (2026-09-10). This stage no longer builds an
    # ask list, so it cannot know an ask was dropped, and `_commit_missing_ask`
    # became unreachable with it — the path that added a missed ask behind an
    # instant commit. That capability is given up deliberately along with the
    # extraction; TASKS.md §2 carries the reason and the follow-up, which is to
    # measure on SEGMENTATION's own board how often a real command loses an ask.
    #
    # Removing the branch rather than leaving it dead is the point: a branch on
    # a finding type nothing produces reads as working behaviour to the next
    # person, and this file has been bitten by exactly that before.
    from assistant.engine.llmjudge import findings as _findings
    for f in state.findings:
        if f.type == _findings.NOT_AN_ASK:
            # Run 8's lesson: the check PROPOSES far more than it should
            # apply. Removal lands only under self_check_apply; advisory
            # otherwise, and advisory is the default.
            if getattr(cfg, "self_check_apply", False):
                undone, spec = _remove_extra(state, f)
                if undone:
                    severity = "major"
                    speech.append(undone)
                    if spec:
                        reverts.append(spec)
                    refresh.update(("events", "todos"))
            else:
                severity = "major"
                speech.append(f"Worth a look: {f.detail}.")

    if not speech:
        return None
    # Something was actually applied (a row added or removed) iff `refresh` was
    # touched — advisory "worth a look" notes don't touch it. When it was, echo
    # the change onto the Mac too: the trace's bus listener is still attached
    # from the foreground run, so a late step reaches the HUD, carrying the
    # revert spec for the panel's one-tap Revert. (iOS gets the same via its
    # verify-token poll.) Advisory notes stay poll-only, as before — no Mac
    # noise for a check that only had an opinion.
    applied = bool(refresh)
    both = "both" if len(refresh) > 1 else (refresh.pop() if refresh else "")
    if state.trace is not None and applied:
        from assistant.trace import VERIFY
        state.trace.mark()   # so this late notice reads ~0 s, not the whole gap
        state.trace.step(VERIFY, "Reviewed the answer", " ".join(speech),
                         ok=False, revert=reverts or None)
    result = {"ok": False, "severity": severity, "patch": {},
              "speech": " ".join(speech), "refresh": both}
    if reverts:
        result["revert"] = reverts
    return result


def _revert_spec(kind: str, row: dict | None) -> dict | None:
    """A ready-to-POST body that re-creates a row the background check removed,
    so a client can offer one-tap revert. Shaped for POST /events and POST
    /todos — the endpoints every client already uses — so reverting is just a
    re-create, no new endpoint and no bypass of db.py. None if the row is gone
    or missing the fields a create needs."""
    if not row:
        return None
    if kind == "event":
        keys = ("title", "date", "start_time", "end_time", "attendees",
                "location", "description", "color", "recurrence",
                "recurrence_end", "recur_days", "recur_every", "category")
        body = {k: row[k] for k in keys if row.get(k) not in (None, "")}
        if not all(body.get(k) for k in ("title", "date", "start_time", "end_time")):
            return None
        return {"kind": "event", "body": body}
    body = {
        "title": (row.get("title") or "").strip(),
        "list_name": row.get("list") or "today",     # the column is `list`; POST wants `list_name`
        "priority": row.get("priority") or "none",
        "due_date": row.get("due_date") or "",
        "notes": row.get("notes") or "",
        "tags": row.get("tags") or [],
        "quantity": row.get("quantity") or 1,
    }
    if not body["title"]:
        return None
    # Idempotency key for POST /todos, stable per removed row: a Revert pressed
    # twice (or on two surfaces) puts the task back once, not twice. Only when
    # the row carries an id — a token that isn't unique would be worse than none.
    if row.get("id") is not None:
        body["client_token"] = f"revert-todo-{row['id']}"
    return {"kind": "todo", "body": body}


# ---------------------------------------------------------------------------
# The confirm-create gate (DEVQA Q9) — a question that would create something
# ---------------------------------------------------------------------------

def _create_spec(item) -> list:
    """A validated create intent as ready-to-POST bodies — the same idea as
    `_revert_spec`, and deliberately the same shape: POST /events and POST
    /todos are the endpoints every client already uses, so accepting a
    proposal is a plain create and needs no second way into `db.py`.

    Returns one {"kind", "body", "summary"} per thing that would be created —
    a to-do intent can carry several titles, and offering only the first would
    be the silent drop this gate exists to prevent. Empty when the intent
    cannot make a POSTable body (no title — the one field both endpoints
    require).
    """
    import uuid as _uuid

    from assistant.actions.calendar.action import _fmt_date, _fmt_time

    intent = item.intent
    if intent is None:
        return []
    if item.action == "create_event":
        title = (getattr(intent, "title", "") or "").strip()
        if not title:
            return []
        # `attendees` is a list on the intent and a comma-joined string in the
        # row — POST /events writes what it is handed straight into the column,
        # so it is joined here exactly as `db.create_event` joins it.
        body = {
            "title": title,
            "date": getattr(intent, "date", None) or "",
            "start_time": getattr(intent, "start_time", None) or "",
            "end_time": getattr(intent, "end_time", None) or "",
            "attendees": ", ".join(getattr(intent, "attendees", None) or []),
            "location": getattr(intent, "location", None) or "",
            "description": getattr(intent, "description", None) or "",
            "recurrence": getattr(intent, "recurrence", None) or "",
            "recurrence_end": getattr(intent, "recur_until", None) or "",
        }
        when = " ".join(p for p in (
            _fmt_date(body["date"]) if body["date"] else "",
            f"{_fmt_time(body['start_time'])}–{_fmt_time(body['end_time'])}"
            if body["start_time"] and body["end_time"]
            else (_fmt_time(body["start_time"]) if body["start_time"] else ""),
        ) if p)
        if getattr(intent, "several_days", False):
            # with no hour, as the phone files a trip: with one it would skip Shabbat
            body.update(start_time="", end_time="")
            when = f"{_fmt_date(body['date'])} to {_fmt_date(body['recurrence_end'])}"
        return [{"kind": "event", "body": body,
                 "summary": f"“{title}”" + (f" on {when}" if when else "")}]
    if item.action == "create_todo":
        titles = [str(t).strip() for t in (getattr(intent, "titles", None) or [])
                  if str(t).strip()]
        if not titles:
            return []
        # One proposal per task — a to-do intent can carry several, and this is
        # the gate against silently dropping half of what was asked about.
        specs = []
        for i, title in enumerate(titles):
            body = {
                "title": title,
                "list_name": getattr(intent, "list_name", None) or "today",
                "priority": getattr(intent, "priority", None) or "none",
                "due_date": getattr(intent, "due_date", None) or "",
                "tags": list(getattr(intent, "tags", None) or []),
                "quantity": intent.quantity_for(i) if hasattr(intent, "quantity_for") else 1,
                # Idempotency key for POST /todos, minted once and carried in
                # the proposal, so an Add answered twice — or answered on two
                # surfaces — creates the task once (the same guarantee the
                # revert spec buys, and the only one events cannot have).
                "client_token": f"confirm-todo-{_uuid.uuid4()}",
            }
            due = f" due {_fmt_date(body['due_date'])}" if body["due_date"] else ""
            specs.append({"kind": "todo", "body": body,
                          "summary": f"“{title}”{due}"})
        return specs
    return []


def _confirm_proposal(state: EngineState) -> list | None:
    """The proposals step 4 held back for confirmation, as POSTable bodies.

    None means commit as usual — either nothing was flagged, or the flagged
    intent could not be turned into a body, in which case the honest answer is
    the pre-ruling one (the question creates nothing) rather than a dialog
    offering to create something the client cannot actually POST.
    """
    flagged = [it for it in state.items
               if it.slots.get("confirm_create") and it.intent is not None
               and not it.blocked]
    if not flagged:
        return None
    per_item = [_create_spec(it) for it in flagged]
    if not all(per_item):
        for it in flagged:
            it.intent = None
        return None
    return [spec for specs in per_item for spec in specs]


def _confirm_response(state: EngineState, cfg, proposal: list, trace_run) -> dict:
    """parse: "confirm_create" — nothing executed, the parse offered instead.

    The memory record is written now, unsuccessful, so the client's YES/NO can
    file its verdict against it through the normal feedback path: a declined
    proposal is a `rejected` example, which is exactly what the review flows
    are for.
    """
    from assistant.trace import DONE

    what = "; ".join(s["summary"] for s in proposal)
    prompt = f"Want me to add {what}?"
    if state.trace:
        state.trace.step(DONE, "Checking with you",
                         "That reads as a question about creating something "
                         f"— asking before adding {what}.")
    state.memory_id = _record_memory(state, cfg, prompt, success=False)
    resp: dict = {
        "message": prompt,
        "actions": [],
        "refresh": "",
        "parse": "confirm_create",
        "proposal": proposal,
        "transcript": state.text,
        "original_transcript": state.raw_text,
        "corrections": state.corrections,
        "trace": state.trace.to_list() if state.trace else [],
        "uncertain_words": _transcript.uncertain_words(state.text),
        "brain": _brain_version(),
    }
    if state.memory_id is not None:
        resp["memory_id"] = state.memory_id
    _publish(state, resp, trace_run)
    return resp


def _remove_extra(state: EngineState, finding) -> tuple[str | None, dict | None]:
    """Delete a committed row the words never asked for (self_check_apply on).

    Returns (spoken note, revert spec). The spec captures the row *before* the
    delete, so the review panel and the phone can offer one-tap revert; None if
    the row couldn't be captured (then the note stands but revert isn't offered)."""
    from assistant.db import get_db
    db = get_db()
    for ex in state.executed:
        if ex.item_id == finding.item_id and ex.ok and ex.record:
            kind, row_id = ex.record[0], ex.record[1]
            try:
                if kind == "event":
                    spec = _revert_spec("event", db.get_event(row_id))
                    db.delete_event(row_id)
                    return "I removed an event I created by mistake.", spec
                spec = _revert_spec("todo", db.get_todo(row_id))
                db.delete_todo(row_id)
                return "I removed a task I created by mistake.", spec
            except Exception:
                return None, None
    return None, None


def _has_candidates(item) -> bool:
    """Does the store hold ANY row of the kind this item's target would be?

    A cheap existence check, not a real match — "is the well not empty", not
    "is the water the right one". Row 85 (TASKS.md): with no candidate rows
    at all the model cannot read a target into existence either, so the
    ~40 s recheck call was pure cost on 25 of 30 slow fast-path rows.
    """
    from assistant.db import get_db
    db = get_db()
    return db.has_events() if "event" in (item.action or "") else db.has_todos()


_ANAPHOR_TARGETS = frozenset(
    "it that this them those these the one that one this one the last one "
    "the event the task that event this event that task this task".split(" "))


def _other_store(state: EngineState, item) -> tuple | None:
    """The same change, on the OTHER list, when that list holds exactly one
    clear match — else None (the not-found stands, or the model rechecks).

    A change or delete aimed at the calendar whose target is a to-do (or the
    reverse) used to answer "I couldn't find …". Now: if the other store has
    exactly ONE item whose title contains the named words or is contained in
    them — the matchers' own strong match, not their any-word-overlap — the
    change runs there. Deliberately narrower than the matchers: a wrong
    DELETE is the costliest mistake this engine can make (harm weight 4), so
    two candidates, an anaphor, or a field only one side has (a clock on a
    to-do; a list or priority on an event) all refuse. Completing is to-dos
    only and never crosses.
    """
    import re as _re

    from assistant.common.naming import says
    from assistant.trace import RULE
    action, intent = item.action or "", item.intent
    target = (getattr(intent, "match_title", None) or "").strip()
    if not target or target.lower() in _ANAPHOR_TARGETS:
        return None

    def norm(t: str) -> str:
        return " ".join(_re.findall(r"[a-z0-9']+", (t or "").lower()))

    needle = norm(target)
    if not needle:
        return None

    def strong(title: str) -> bool:
        t = norm(title)
        return bool(t) and (says(needle, t) or says(t, needle))

    try:
        from assistant.db import get_db
        db = get_db()
        if action in ("update_event", "delete_event"):
            if action == "update_event" and any(getattr(intent, f, None) for f in
                                                ("new_start_time", "new_end_time", "new_location",
                                                 "shift_minutes", "stretch_minutes", "length_minutes")):
                return None                 # a clock or a place is the calendar's alone
            hits = {t["title"] for t in db.get_todos(include_completed=False) if strong(t["title"])}
            if len(hits) != 1:
                return None
            title = hits.pop()
            from assistant.actions.todo.intent import DeleteTodoIntent, UpdateTodoIntent
            if action == "delete_event":
                new = ("delete_todo", DeleteTodoIntent(match_title=title))
            else:
                if not (getattr(intent, "new_title", None) or getattr(intent, "new_date", None)):
                    return None
                new = ("update_todo", UpdateTodoIntent(
                    match_title=title, new_title=getattr(intent, "new_title", None),
                    new_due_date=getattr(intent, "new_date", None)))
            where = "your to-do list"
        elif action in ("update_todo", "delete_todo"):
            if action == "update_todo" and any(getattr(intent, f, None) for f in
                                               ("new_list", "new_priority", "new_notes")):
                return None                 # a list or a priority is the to-do list's alone
            hits = {t for t in db.upcoming_event_titles(_clock.today().isoformat())
                    if strong(t)}
            if len(hits) != 1:
                return None
            title = hits.pop()
            from assistant.actions.calendar.intent import DeleteEventIntent, UpdateEventIntent
            if action == "delete_todo":
                new = ("delete_event", DeleteEventIntent(match_title=title))
            else:
                if not (getattr(intent, "new_title", None) or getattr(intent, "new_due_date", None)):
                    return None
                new = ("update_event", UpdateEventIntent(
                    match_title=title, new_title=getattr(intent, "new_title", None),
                    new_date=getattr(intent, "new_due_date", None)))
            where = "your calendar"
        else:
            return None
    except Exception:
        return None
    if state.trace:
        state.trace.step(RULE, "Found it on the other list",
                         f"'{title}' is on {where} — {new[0].replace('_', ' ')}")
    return new


def _recheck_not_found(state: EngineState, cfg, item) -> tuple | None:
    """One LLM second opinion on a confident parse whose target is missing.
    Returns (action, intent) to run instead, or None to let the not-found
    stand — including when the LLM agrees the target really is absent."""
    from assistant.engine.decompose_validate.object_rules import books_instead
    from assistant.trace import LLM, RULE

    if not _has_candidates(item):
        # Nothing of this kind exists at all — a recheck earns its place only
        # where candidates DO exist (row 85: it changed the outcome on 5 of 32
        # slow sealed rows, including the "Walk Mark's dog" case it was built
        # for), and `scripts/checkpoint_sweep.py` resets the store before every
        # replayed row, which is exactly the condition that made this finding.
        if state.trace:
            state.trace.step(LLM, "LLM",
                             "Skipped — nothing of that kind exists to find", ok=False)
        return None

    if state.trace:
        state.trace.step(RULE, "Nothing matched — rechecking",
                         f"{(item.action or '').replace('_', ' ')} found no target "
                         "— asking the LLM instead")
    parser = _llm.get_parser(cfg)
    try:
        retried = parser.parse(state.text) or []
    except Exception as e:
        if state.trace:
            state.trace.step(LLM, "LLM", f"Unavailable ({e}) — keeping the answer", ok=False)
        return None
    # Every other LLM caller does this (llm_fallback.py, llmjudge.py, decompose.py,
    # text_repair.py, LLM_one_shot, old_seg/segment.py); this was the one that
    # didn't, so a fast-path row that spent ~40 s here recorded `llm_ms: 0`
    # against `total_ms: ~40,000` on every latency board (row 84, TASKS.md).
    state.llm_ms += parser.last_llm_ms
    candidates = [(n, i) for n, i in retried if n != "unknown"]
    if candidates and books_instead(state.text, candidates[0][0]):
        candidates = []
    if len(candidates) == 1 and candidates[0][0] != item.action:
        if state.trace:
            state.trace.step(LLM, "LLM",
                             f"Re-read it as {candidates[0][0].replace('_', ' ')}")
        action, intent = candidates[0]
        item.slots.pop("assumed_pm", None)       # the first reading's hour, not this one's
        if action == "create_todo":
            # nothing checks this reading's day: "remove the splinter tomorrow" had none,
            # "... by the end of the month" was due a month late (2026-12-26)
            from assistant import clock
            from assistant.engine.decompose_validate.resolve import resolve_date
            from assistant.intent.rule_parser import named_other_list, todo_list_for
            intent.due_date = resolve_date(state.text, clock.today()) or intent.due_date
            if not named_other_list(state.text):
                intent.list_name = todo_list_for(state.text, intent.due_date, clock.today())
        if action == "create_event":
            # nor its details: "move the couch on sunday" was 9 to 5, at "Home"
            import re

            from assistant.engine.decompose_validate.object_rules import _states_its_end
            if intent.location and not all(w in state.text.lower() for w in re.findall(r"\w{3,}", intent.location.lower())):
                intent.location = None
            if intent.start_time and not _states_its_end(state.text) and not re.search(r"\b(?:morning|afternoon|evening|night|day)\b", state.text, re.I):
                hour, minute = intent.start_time.split(":")[:2]
                intent.end_time = f"{int(hour) + 1:02d}:{minute}" if int(hour) < 23 else "23:59"
        return action, intent
    if candidates and state.trace:
        state.trace.step(LLM, "LLM", "Agrees — the target really is missing", ok=False)
    return None


# ---------------------------------------------------------------------------
# Failure, memory, logging, publishing
# ---------------------------------------------------------------------------

def _parse_error_response(state: EngineState, cfg, e: AssistantError) -> dict:
    from assistant.trace import ERROR

    logger.warning("Parse error: %s", e)
    state.parse_path = "error"
    msg = str(e)
    pending_id = None
    from assistant.exceptions import GpuUnavailableError
    no_card = isinstance(e, GpuUnavailableError)
    retryable = no_card or any(w in msg.lower() for w in ("offline", "timed out", "timeout", "connection"))
    if retryable:
        try:
            from assistant.intent.memory import get_memory
            pending_id = get_memory().add_pending(state.text, msg,
                                                  source=state.source,
                                                  device=state.device,
                                                  stream=state.stream)
        except Exception as pe:
            logger.warning("Could not queue command: %s", pe)
    if no_card:
        msg = f"{msg}. I saved this command and will run it when there is room, unless you remove it."
    elif "offline" in msg.lower():
        msg = ("The AI model on your Mac (Ollama) is offline. I saved this command and "
               "will run it automatically when the model is back — or tap Retry.")
    elif retryable:
        msg = "The model took too long. I saved this command — tap Retry to try again."
    if state.trace:
        state.trace.step(ERROR, "Parse failed", str(e)
                         + (" — queued for retry" if pending_id else ""), ok=False)
    _log_nlu(state, [], failure=f"parse_error: {e}")
    state.memory_id = _record_memory(state, cfg, msg, success=False)
    resp = {"message": msg, "actions": [], "refresh": "", "parse": "error",
            "transcript": state.text, "original_transcript": state.raw_text,
            "corrections": state.corrections,
            "trace": state.trace.to_list() if state.trace else [],
            "uncertain_words": _transcript.uncertain_words(state.text),
            "brain": _brain_version()}
    if pending_id:
        resp["pending_id"] = pending_id
        state.pending_id = pending_id
    return resp


def _record_memory(state: EngineState, cfg, result_msg: str,
                   success: bool | None = None) -> int | None:
    if not getattr(cfg.nlu, "memory_enabled", True):
        return None
    if success is None:
        success = any(ex.ok for ex in state.executed)
    try:
        from assistant.intent.memory import get_memory
        return get_memory().record(
            transcript=state.text, raw_transcript=state.raw_text, source=state.source,
            parse_path=state.parse_path,
            # NOT the blocked ones. A held-back object was refused and the
            # speaker was told so ("I didn't book 'this on my calender'") —
            # recording it here said the assistant DID it. The memory feeds
            # the review flows and the weekly board, and the dataset scorer
            # reads this same list, so a refusal counted as an action both
            # misled the review and inflated every board that reads it
            # (found 2026-09-20, the first run where anything was held back).
            actions=[(it.action, it.intent) for it in state.items
                     if it.intent is not None and it.action
                     and it.action != "unknown" and not it.blocked],
            result=result_msg, success=success, llm_ms=state.llm_ms,
            total_ms=state.trace.total_ms if state.trace else 0,
            records=[ex.record for ex in state.executed if ex.record],
            before=_before_rows(state),
            confidence=state.rule_confidence,
            # The identity the SERVER concluded, not the one claimed, so a
            # spoofed id cannot put a name on a command (TASKS 63, Q97).
            device=state.stream or state.device,
        )
    except Exception as e:
        logger.warning("Memory record failed: %s", e)
        return None


def _before_rows(state: EngineState) -> dict:
    """{(kind, row id): the row as it was} for every row a change touched."""
    out = {}
    for it in state.items:
        b = (it.slots or {}).get("before_row")
        if b:
            out[(b["kind"], int(b["id"]))] = b["row"]
    return out


def _log_nlu(state: EngineState, action_names: list, failure: str = "") -> None:
    """NLU_TRACKING.md — appended after every action, success and failure.

    Except test traffic: the file is the record of real usage, and the audit's
    89 synthetic commands per run would drown it — the same lesson the trace
    bus taught (its History filters "test" for the same reason)."""
    if state.source == "test":
        return
    try:
        from assistant.pipeline import Pipeline
        success = bool(action_names)
        reason = failure or ("" if success else (
            "unknown_intent" if not any(it.action and it.action != "unknown"
                                        for it in state.items if it.intent is not None)
            else "action_failed"))
        _users.thread(
            target=Pipeline._append_nlu_log,
            args=(state.text, state.parse_path, state.parse_path == "fast",
                  action_names or [it.action for it in state.items
                                   if it.action and it.action != "unknown"],
                  state.messages if success else [],
                  success, reason, state.source),
            daemon=True,
        ).start()
    except Exception:
        logger.warning("Could not record the command in memory", exc_info=True)


def _mine_reformulations(state: EngineState, cfg) -> None:
    """A retry is a correction the speaker already gave, by doing it again.
    Daemon thread; nothing waits on it; idempotent."""
    if _no_bg() or state.source == "test" or not getattr(cfg.nlu, "memory_enabled", True):
        return

    def _was_a_retry(wrong: str, right: str) -> bool:
        parser = _llm.get_parser(cfg)
        answer = parser.call_llm_json(
            "You judge whether a second voice command was a RETRY of the first — "
            "the speaker being misheard or misunderstood, and saying it again — "
            "or a SEPARATE thing they also wanted. Answer only with JSON: "
            '{"retry": true} or {"retry": false}. '
            "Say false unless it is clearly the same request restated.",
            f"FIRST (was deleted): {wrong}\nSECOND: {right}",
        )
        return bool(answer.get("retry") is True)

    def _mine() -> None:
        try:
            from assistant.intent.memory import get_memory
            for pair in get_memory().learn_from_reformulations(verify=_was_a_retry):
                logger.info("Learned from a retry: %r -> %r (%.0fs apart)",
                            pair["wrong"][:48], pair["right"][:48], pair["gap_sec"])
        except Exception as exc:
            logger.debug("Reformulation pass failed: %s", exc)

    _users.thread(target=_mine, daemon=True, name="reformulations").start()


def _publish(state: EngineState, resp: dict, trace_run: str | None) -> None:
    """Let the HUD see this run — live, and then durably.

    BOTH lines are written. `publish_result` closes the live run the card is
    already drawing, and `publish` appends the whole-run `trace` line, which is
    the ONLY shape `read_history` returns. Writing just the first left History
    empty the moment every run began streaming, because `trace_run` was then
    always set and the durable branch stopped being reached.
    """
    try:
        from assistant import trace_bus
        payload = {
            "transcript": state.text,
            "boundaries": (state.trace.boundaries_to_list()
                           if state.trace is not None else []),
            "message": resp["message"],
            "actions": resp["actions"],
            "corrections": state.corrections,
            "memory_id": state.memory_id,
            "brain": _brain_version(),
        }
        # The card's "go to" buttons and its event-and-to-do note read these;
        # the HUD sees only this payload, never the HTTP response.
        for key in ("go_to", "linked"):
            if resp.get(key):
                payload[key] = resp[key]
        if trace_run:
            trace_bus.publish_result(trace_run, payload)
        # ALWAYS the durable line too. `read_history` returns only `trace`
        # entries, so a run that streamed and never wrote one is invisible to
        # History — including the error and confirm paths, which return early
        # and would otherwise be dropped from the record entirely. The HUD
        # dedups by run id, so writing both renders once.
        trace_bus.publish(state.trace.source if state.trace else state.source,
                          resp.get("trace") or [], payload, run=trace_run)
    except Exception:
        # The card's History would silently miss this command.
        logger.warning("Could not write the command to the trace bus", exc_info=True)
