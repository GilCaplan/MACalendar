# Task tracker

Running list of user-reported issues and feature requests, with status. Update when working on the app.

| # | Item | Status | Where |
|---|------|--------|-------|
| 1 | Event categories with per-category colours; adjacent events never the same colour | done 2026-08-26 | `assistant/actions/calendar/categories.py`, iOS Settings → Event colours |
| 2 | Binder-style stacking of overlapping events (tap to pop out, tap again to edit) | done 2026-08-26 | `assistant/calendar_ui/stack_layout.py`, `EventStacking.swift` |
| 3 | iOS Timer tab synced with the Mac (timers, sessions, counters, cash-out) | done 2026-08-26 | `/timers`, `/counters`, `TimerView.swift` |
| 4 | Review screen shows real event dates; dismiss stale backlog | done 2026-08-26 | `/memory/unreviewed`, `AssistantReviewView.swift` |
| 5 | Review banner overlapping screen titles | done 2026-08-26 | `ContentView.swift` |
| 6 | Mic / + buttons misaligned when the "Show what it did" chip shows | done 2026-08-27 | `VoiceButton.swift` (chip is an overlay) |
| 7 | "Wrong" on review shows a spurious "unreachable (cancelled)" error | done 2026-08-27 | ignore cancelled requests |
| 8 | Timer sync latency: 3 s poll while a timer runs; Mac reloads its Timer tab on DB change | done 2026-08-27 | `TimerView.swift`, `window.py` |
| 9 | Adaptive sync: 1 s polling for 45 s after a voice command / 10 s after an edit, else 30 s | done 2026-08-27 | `APIClient.burstRefresh`, `ContentView` poll loop |
| 10 | Voice edit changed the wrong event ("the event I just made") | done 2026-08-27 | `_normalise_intents` anaphor/date guard; `_find_event` scores distinctive words only |
| 11 | Recording: Redo / Add more / Send after stop; option to disable silence auto-stop | done 2026-08-27 | `VoiceButton.swift`, Settings → Voice |
| 12 | Guests on events: names from voice, Contacts lookup, invite via Messages / WhatsApp / Mail / .ics share | done 2026-08-27 | `GuestsSection.swift` |
| 13 | Swift Sendable warnings (AVFoundation, UserNotifications) | done 2026-08-27 | `@preconcurrency import` |
| 14 | Verify every claim in the .md docs against the code | standing — last full reconciliation 2026-09-14 | a 15-agent adversarial audit (file:line over doc assertions); its findings are folded into this file, `STATUS.md` and `FEATURES.md` |
| 15 | Weekly assistant review | scheduled 2026-09-02 | `scripts/weekly_review.py`, LaunchAgent |
| 16 | Mac gets the iOS thinking timeline: live stage-by-stage panel, result card, tap-a-word fix, 👍/👎 | done 2026-08-27 | `assistant/calendar_ui/thinking_panel.py`, `Pipeline` trace |
| 17 | Mac "Review commands" backlog (👍 / 👎 / Fix…) — was iOS-only | done 2026-08-27 | `assistant/calendar_ui/review_dialog.py` |
| 18 | Mac "Event Colours & Categories" editor — was iOS-only | done 2026-08-27 | `assistant/calendar_ui/categories_dialog.py` |
| 19 | Mac dropped voice commands when the LLM was offline (phone queued them); now queued + retryable | done 2026-08-27 | `Pipeline._queue_pending`, `retry_pending` |
| 20 | Leaving the iOS app mid-command killed the stream and froze the timeline | done 2026-08-27 | `BackgroundAssertion`, `VoiceButton.recoverLostStream` |
| 21 | Mac Assistant Settings overflowed: the Font Sizes grid rendered at zero height | done 2026-08-27 | `window.py` settings dialog now scrolls |
| 22 | Mac Assistant Settings regrouped into the iPhone's sections (Appearance / Tabs / Hebrew / Voice / Assistant) | done 2026-08-27 | `window.py` `_on_settings_popup` |
| 23 | Redo / Add more / Send bar on the Mac; a spoken stop word ("execute") sends with no wait, on both apps | done 2026-08-27 | `Pipeline._await_review`, `ReviewBar`, `VoiceRecorder.stopReason` |
| 24 | Thinking panel placement configurable (auto-open vs chip only, which corner) | done 2026-08-27 | Settings → Assistant |
| 25 | iOS could not edit a timer/counter after creating it, or log time it forgot to start | done 2026-08-27 | `POST /timers/<id>/sessions`, `LogPastTimeSheet`, edit mode in `NewTimerSheet` |
| 26 | iOS Tasks had no calendar→tasks sync (endpoint existed, was never called) | done 2026-08-27 | `syncTodosFromCalendar`, Tasks toolbar menu |
| 27 | **iOS never polled at all**: `.task` captured `scenePhase`, frozen at `.inactive`, so the 30 s sync loop was dead — Mac changes only appeared after backgrounding the app | done 2026-08-27 | `ContentView` polls `UIApplication.shared.applicationState` |
| 28 | Cross-device latency 30 s → ~2 s via a cheap change token instead of blind refetching | done 2026-08-27 | `GET /changes`, `APIClient.changeToken` |
| 29 | "August 12 2026" (a past date) became *today*; "the 12th of August" became 12 Sep | done 2026-08-27 | `server.py` past-date bump + month-aware ordinal guard |
| 30 | The test suite wrote "buy milk" / gibberish into the real command memory and vocabulary on every run | done 2026-08-27 | `MACALENDAR_VOCAB` / `MACALENDAR_CATEGORIES` + scratch paths in `tests/conftest.py` |
| 31 | Redundant `@Published` writes re-rendered the whole app on every failed poll | done 2026-08-27 | `APIClient.request` assigns only on change |
| 32 | **Offline queue lost work**: a change made offline to an item *created* offline (tick off a new task) referenced a temporary negative id, 404'd on replay, and — since sync stopped at the first failure — blocked every later change for ever | done 2026-08-28 | `LocalStore.remapTemporaryID`, `syncPending` drops un-retryable entries |
| 33 | Offline-created rows appeared twice after syncing (local placeholder + the Mac's copy) | done 2026-08-28 | `cacheTodos`/`cacheEvents` drop a placeholder whose twin arrived |
| 34 | Voice commands spoken while the Mac was away were thrown away; now queued, replayed on reconnect, with a banner, a "Queued commands" screen and a local notification | done 2026-08-28 | `PendingVoiceCommand`, `syncPendingVoice`, `VoiceQueueView` |
| 35 | Stop-word listener fell back to Apple's servers when on-device recognition wasn't available, against the local-only rule | done 2026-08-28 | `VoiceRecorder` requires `supportsOnDeviceRecognition` |
| 36 | Queued work waited up to 30 s after reconnect; now flushes the moment the Mac answers | done 2026-08-28 | `APIClient.request` offline→online transition |
| 37 | The Mac's thinking panel was blind to commands run from the phone (separate processes); it now tails a trace bus and labels them "from your iPhone" | done 2026-08-28 | `assistant/trace_bus.py`, `CalendarWindow._poll_phone_traces` |
| 38 | Editing the same event on both devices while apart silently lost one side's change; the Mac now refuses a stale edit (409) and the phone says so | done 2026-08-28 | `base_updated_at` on `PATCH /events/<id>`, `updated_at` stamped at creation |
| 39 | The review bar's raw status string ("3\|add lunch…") leaked into the Mac's toast | done 2026-08-28 | `_handle_status` handles STATUS_REVIEW before toasting |
| 40 | Optimistic-concurrency guard extended from events to tasks | done 2026-08-28 | `base_updated_at` on `PATCH /todos/<id>` |
| 41 | **A spoken "7am" was booked at 7 PM.** The exemption for an explicit morning time tested `\b(am\|a.m.)\b`, which cannot match "7am" (no boundary after the digit) or "a.m." (none after the dot). Morning words had no say either, so Shacharit at 7 became 7 PM | done 2026-08-28 | `rule_parser._extract_temporal`, 15 regression tests |
| 42 | `scripts/audit_assistant.py` wrote replayed transcripts and learned aliases into the real vocabulary; it now audits against a copy | done 2026-08-28 | `MACALENDAR_VOCAB` copy in the audit harness |
| 43 | **"from 9 to 10" crashed the rule parser** with an unhandled AttributeError (the recogniser returns a match with no resolution). Callers only caught `RuleParserSkip`, so the command died instead of falling back to the LLM | done 2026-08-28 | `rule_parser._extract_temporal` guards; both callers now fall back on any parser error |
| 44 | "lunch from 12 to 1" produced 12:00–01:00 — an event ending before it starts | done 2026-08-28 | end-before-start post-pass (leaves genuine overnight ranges alone) |
| 45 | "rename X to Y" answered "No changes specified" — even "rename gym to workout". Read literally now, with a guard so "rename the meeting to 3pm" stays a reschedule | done 2026-08-28 | `_RENAME_RE` in `rule_parser._fill_slots` |
| 46 | **Voice edits hit the wrong event.** "the meeting with Ima" reached the matcher as just "meeting", so it scored a generic word and took the nearest meeting (Shaul's) | done 2026-08-28 | `_extend_title_with_whom` keeps the person in `match_title` |
| 47 | **Naming an event that isn't on the day given edited whatever else was.** "move the gym on Sunday" moved "Meeting with Ima". A named-but-missing event now reports not-found; the day fallback only applies to a generic title ("the event on Sunday") | done 2026-08-28 | `_find_event` gates the date fallback on `meaningful_words` |
| 48 | **A multi-item task command made one task.** "buy chicken and rice" became one task — the LLM merged it (sometimes into an invented "buy groceries"), the rule path kept the verb only on the first. One task per item now, verb shared out, tag inferred from each title | done 2026-08-31 | `assistant/intent/list_split.py`, `assistant/actions/todo/tagging.py` |
| 49 | **The trace was only visible if you were looking at the calendar** — which you are not when you speak to the assistant from your phone. It is its own always-on-top app now: never takes focus, translucent until hovered, works with the calendar closed | done 2026-08-31 | `assistant/thinking_hud.py`, streaming `assistant/trace_bus.py` |

| 50 | Same brain for both devices: the GUI stopped parsing locally and now POSTs to `assistant.api` like the phone does; ~1,200 lines of duplicated orchestration deleted | done 2026-09-01 | `assistant/pipeline.py`, `assistant/api/server.py` |
| 51 | The LLM now validates **every** command, not only low-confidence ones — a confident wrong parse was the one case nothing was checking | done 2026-09-01 | `verify_fast_path` in `config.example.yaml`, `server._run_transcript` |
| 52 | Thinking panel: stopped re-popping, keeps a searchable history of every run, filters by device / kind / outcome, and separates test traffic from real use | done 2026-09-01 | `assistant/calendar_ui/thinking_panel.py`, `assistant/thinking_hud.py`, `trace_bus.read_history` |
| 53 | Repeating events understand "every day at 7pm until Oct 6" — "until" exclusive unless stated, and occurrences on Shabbat and chag are skipped using locally-computed sundown (meals excepted, fasts not) | done 2026-09-01 | `assistant/db.py` `_skip_for_observance`, `assistant/observance.py` |
| 54 | Personal vocabulary gained two more powers beyond spelling fixes: expand an acronym, and carry a label used for task tags and event colours | done 2026-09-01 | `assistant/stt/vocab.py`, `assistant/actions/todo/tagging.py` |
| 55 | **Settings UI for the vocabulary** — view, edit and clear labels and acronyms on both iOS and macOS, with the user's permission required before anything is added | done 2026-09-03 | `VocabularyView.swift`, Mac Settings |
| 56 | **The harness** — `--memory` replays against a copy of the real history and `--memory-k N` changes the retrieval count, so k=0 vs k=4 is one flag. Originally: a memory-aware audit mode so the personalisation layer can be measured at all — does history help, is `k=4` right, are verified examples better | done 2026-09-03 | `scripts/audit_assistant.py --memory` |
| 57 | **Confidence calibration IS fast-path coverage — one job that was being tracked from two ends, merged here 2026-09-14 so it is not built twice.** The knobs are hand-picked and have never been checked against outcomes: `rule_parser.py:102 RULE_THRESHOLD = 0.80`, `objects.py:46 SUBITEM_RULE_THRESHOLD = 0.60`, and the four multipliers in `_compute_confidence` (`*= 0.95`, `*= 0.85`, `*= 0.80`, `*= 0.7`). The checkpoint retrospective arrived at the same work from the other side and calls it the highest-leverage lever available (`DOCUMENTATION/experiments/checkpoints/RECOMMENDATIONS.md` §2), and `fastrule.py:83 CONFIDENCE_SIGNALS` names itself its target. Three things bind it. **(a) The hypothesis may not come from the boards that motivated it** — every row of the sealed 300 and the personas 300 is `split:"test"`, so re-derive on `fastrule-v1` vs `main` over dev-fast-250, which is freely mineable; expect that re-derivation to be most of the cost. **(b) The instrument is stale:** `scripts/calibration.py` hardcodes 0.85 as the routing line in five places (`:93,:99,:100,:102,:112`) while the live threshold is 0.80 — and its original "waiting on a week of real use" blocker is satisfied, the read has simply never been done. **(c) The multipliers are pinned to a published page** at `tests/unit/test_artifact_claims.py:128-142`, so changing them goes red by design — that is the guard working, not a problem. **Blocked on a ruling, not on work:** `STATUS.md:302-306` fences fast-rule mining behind *"only after the deep track is improved"*, and this points straight at it. **Unblocked 2026-09-26 (DEVQA Q58):** Gil retired that fence — FastRule mining is now ordinary cycle work under four standing conditions (train-only, boarded alone, no harm/DESTRUCTIVE regression, Board D `--product` confirms) — so the ruling this row was waiting on has been made; the calibration re-derivation itself (a)–(c) above is still not done. Note also `objects.py:46 SUBITEM_RULE_THRESHOLD` no longer exists — `objects.py` was deleted in the row-91 merge (2026-09-15); the sub-item bar (0.60) is now a comment beside `RULE_THRESHOLD` at `rule_parser.py:102` | todo — the calibration read itself, not the ruling | `assistant/intent/rule_parser.py`, `assistant/engine/fastrule/fastrule.py`, `scripts/calibration.py` |
| 58 | Two-level label hierarchy (Exercise → Running / Gym) and promoting the planner's ad-hoc categories into the registry | **superseded 2026-09-10, executed 2026-09-22 (`9733efa7`)** — Gil folded `Running`/`Gym` into ONE flat `Fitness` category instead of a two-level hierarchy (see "categories — Running and Gym are not in the palette" below); `categories.py` now carries `Fitness` as a single entry with its own keywords, and a data migration renamed the 38 live rows still carrying the old labels. The hierarchy half of this row was not what shipped and is moot | `assistant/actions/calendar/categories.py` |
| 59 | Ask for 👍/👎 only when the self-check is unsure, instead of on every command. **This is TWO jobs and the first was never started.** The row names `scratchpad/flag_precision.py` — the measurement of whether the self-check's opinion agrees with the user's — as its own prerequisite, and that file **does not exist and never did**: `git log --all -- "*flag_precision*"` is empty and there is no `scratchpad/` directory in the checkout. Write the measurement first; gating the prompt before it is building on an unmeasured assumption | todo (the measurement) · blocked (the gate) | review flow |
| 60 | Few-shot pool: prefer verified examples, and stop recency from evicting corrections. **Genuinely unwritten** — `memory.py:461-475` only *labels* corrected rows after retrieval — **but the path it would improve is dormant**: `config.example.yaml:188` ships `memory_examples: 0`, `config.yaml` sets no value at all, and `FEATURES.md:325-328` records few-shot injection as *"measured to hurt the engine"*. Ranking a pool that nothing reads buys nothing | closed 2026-09-14 as superseded — reopen only paired with a decision to turn k>0 back on | `assistant/intent/parser.py` `_few_shot_for` |
| 61 | Three iOS fixes committed but not installed on the device — poll storm, counter history sheet, speech continuing after it was turned off | done 2026-09-02 | `xcrun devicectl device install app` |
| 62 | Explainer artifacts: big-picture done; internals page still needs genericising, a first-time-reader rewrite, and interactive figures | done 2026-09-03 | `DOCUMENTATION/ARTIFACT_BUILDER.md` |
| 63 | **"pasta times 5" made five identical tasks.** Neither parse path could represent a count, so the only way the LLM could say "five" was to repeat the title five times — and five identical rows mean ticking one tells you nothing. Counts are now read from the words, repeats are folded, and the number shows on the task row | done 2026-09-02 | `assistant/intent/quantity.py`, `todos.quantity`, `TaskRowView.swift`, `todo_view.py` |
| 64 | **Sundown was computed for a hardcoded place.** `ObservanceSettings` defaults and the `observance:` config block held the same values but nothing connected them, so any call without an explicit settings object — including the recurrence Shabbat skipping — ignored the configuration | done 2026-09-03 | `observance.current_settings()`, `tests/unit/test_observance_settings.py` |
| 65 | Device location: the phone reports its coordinates so sundown follows you, off by default, with a Settings toggle that also clears it | done 2026-09-03 | `observance.set_location`, `/observance/location`, `DeviceLocation.swift` |
| 66 | Sundown verified against published times rather than trusted: fetched once from an authority, checked in, compared offline. 126 comparisons over 6 cities, worst disagreement 28 s — no fix needed | done 2026-09-03 | `scripts/fetch_zmanim_reference.py`, `tests/unit/test_zmanim_accuracy.py` |
| 67 | **Misheard names could never be learned.** Every failed name was already in the word list, but the matcher compared letters while speech fails phonetically, so no correction was made, none was learned, and the same command failed forever. A sound-code gate recovers 5 of 6 on first encounter, up from 1 | done 2026-09-03 | `vocab.phonetic_key`, `tests/unit/test_vocab_phonetic.py` |
| 68 | Third explainer: an explorable drawing rather than 6,600 words of prose | done — row closed 2026-09-14, bookkeeping only: the page is 235 KB, last touched by `2930186` (2026-09-13) and maintained alongside the other three artifact pages, and its two child defect rows (69, 70) were both closed *after* it | `DOCUMENTATION/artifacts/explorer.html` |
| 69 | Explorer: the trace log opened the review panel's text (both carried the same panel id); storage panel too long to read; nothing described how several events in one sentence, or a queue of recordings, are handled | done 2026-09-03 | `DOCUMENTATION/artifacts/explorer.html` |
| 70 | Explorer named the deciding process "the brain" and the model host "model server", so a reader concluded the server held all three models. It holds one — spaCy and Whisper load inside the deciding process, which the drawing hid | done 2026-09-03 | `explorer.html`, `test_artifact_claims.py` |
| 71 | **Reformulation mining**: when a command is deleted and a near-identical one succeeds moments later, the pair is a correction the user already gave for free. Runs after every command, on a daemon thread. Finds nothing in the current history — the loose version found three pairs and two were nonsense | done 2026-09-03 | `assistant/intent/memory.py` |
| 72 | Four false starts ("Execute.", "No.", "I need a b-") were parsed, executed and remembered as real commands, teaching the model that junk is normal | done 2026-09-03 | `server.is_trivial_transcript` |
| 73 | **Ran the memory comparison.** k=4 98% vs k=0 97% over 89 commands — but the LLM path, the only place examples enter the prompt, is 100% in both arms, so the corpus cannot detect an effect on it. No measurable difference, and the instrument is the limitation | done 2026-09-03 | `ASSISTANT_AUDIT_SUMMARY.md` run 7 |
| 74 | Build a corpus from the real history's *failures* to measure the memory — the hand-written one is at ceiling on the path that matters, so it can only detect harm | **delivered, and the follow-on work is DROPPED** (Gil, 2026-09-14: *"dont do the real speech dataset then"*) | It shipped under another name: `dataset/realspeech/` — 1,200 rows, a generator, a board and `REALSPEECH.md`, with a baseline banked at `RESULTS.md:2103` (realspeech faithful/test: handled 70.3% before `643b01f`). **The built artefacts stay on disk; what is dropped is further work on them.** Do not schedule realspeech cycles, and read `RESULTS.md`'s citation of it as a record, not a live target |
| 75 | **Found and fixed while mining row 74**: editing one event in a same-typed batch ("book gym, then a meeting, then dinner") applied that edit's fields to every same-typed action in the batch, corrupting the others' stored correction — `example_records` only tracked action *type*, not which specific action a record came from. Two real corpus cases added from the same mining pass (duration arithmetic, a dropped self-correction), both still reproduce live | done 2026-09-03 | `assistant/intent/memory.py` `feedback_for_record`, `tests/unit/test_vocab_memory_trace.py` |
| 76 | **Memory scaling study, in progress overnight**: does retrieval pool *size* matter, and is any k>0 effect about personalisation specifically or just "having more examples"? Real history (74 commands, 65% from one day) can't grow, so built a second pool from HWU-64 (Liu et al. IWSDS 2019, CC BY 4.0) — 3000 real calendar/reminder utterances run through the actual parser against scratch DBs, nested tiers at 60/300/1000/3000. Comparing k-sweep on the real history, a held-out slice (dominant day + the row 75 bug's corrupted correction removed), and each external tier. Fixture and build script checked in, `.db` outputs regenerable and gitignored. **Answered**: real history +3pts at k=4 (95% vs 92%), survives the held-out slice; external pool flat 91–93% at every size — personalisation, not volume. Keep k=4; don't grow the pool with non-personal data. Full write-up: `ASSISTANT_AUDIT_SUMMARY.md` § "The memory-scaling study" (unnumbered — the engine-v2 sessions took run numbers 8–13) | done 2026-09-04 | `scripts/fetch_hwu64_sample.py`, `scripts/build_memory_scaling_pool.py`, `DOCUMENTATION/experiments/memory_scaling/` — results land in `ASSISTANT_AUDIT_SUMMARY.md` |
| 77 | **The audit's headline "N% accurate" collapsed two different failure modes**: missing something asked for vs. producing something extra. `_check()` now tracks each expected item individually and counts extra actions/task rows explicitly, so the report gets recall and precision — overall, by area, by parse path — plus a dedicated "produced more than expected" section. Confirmed it surfaces something real: tasks area is 95% recall but 79% precision, driven by the row 75/76-adjacent duplicate-task bug. Headline number also now labelled explicitly as case-level exact match against the hand-written corpus, not a real-usage or human-judged figure. `A_k0`/`A_k1` of the overnight run predate this and lack the breakdown — cheap to backfill (~15-20 min each) once the rest finishes | done 2026-09-03 | `scripts/audit_assistant.py` `_check`, `_recall_precision` |
| 78 | **Linux/PC host migration checked, deferred.** Core (parser, Ollama, spaCy, API, DB, GUI via PyQt6, default STT) is already cross-platform — no work needed. One real blocker: TTS shells out to macOS `say` directly, on by default, in the live voice pipeline (not just dev tooling) — needs swapping for a cross-platform engine (`pyttsx3` / `espeak`) before a Linux host would actually speak replies. Minor, non-blocking degradations: the thinking HUD's "join all Spaces" polish is an AppKit best-effort layer with no Linux equivalent yet (falls back to a normal always-on-top window); optional macOS Calendar.app import wouldn't apply; launch script and weekly-review scheduling are trivially cron-able | todo | `assistant/tts/speaker.py` | — **2026-09-29:** the server app (`assistant.host`, Q69) is Qt and cross-platform, with Open-at-login for all three; still to do here: `say` → a cross-platform voice, and a Linux/Windows installer — **2026-09-29 (Q70):** the one-file installer covers Linux and Windows (`install/`), planned and dry-run-tested; a first real run on each is the remaining check
| 79 | **Dataset redefined by actual spec, and a reusable scorer built.** "Complex" means genuine multi-action (event+event/task+task/event+task compounds, constructed by joining real utterances — HWU-64 is one action per utterance, so this doesn't occur naturally and had to be built), not just longer sentences. `scripts/score_dataset_run.py` scores a `dummy_<N>.db` with no hand-written ground truth — compound provenance gives free deterministic expectations (a task+task compound should yield ≥2 task rows) — and diffs two runs (which prompts flipped pass/fail). About half its metrics are dataset-specific (need `hwu64_sample.json`'s provenance); half are fully general and will run against real production traffic once there is any, unchanged. First real findings (1000/3000 partial build): complex 28% correct vs simple/medium 91%/89%; event+task failures are specifically a dropped *event* (68%), not a random mix; the earlier date-collapse fix accounts for only ~3% of event+event failures, so most of that failure mode is still unexplained; hybrid parse path underperforms both pure rule and pure LLM (57% vs 75%/77%) | done — row closed 2026-09-14 | `scripts/score_dataset_run.py` is live and is the scorer `scripts/checkpoint_sweep.py:555,633` imports. **One known debt rides on it**, still open under cycle B in `dataset/RESULTS.md`: `score_dataset_run.py:43 _GARBAGE_TITLES` is still the old `{"then","and","also","and then","so","please","now"}` set that the FastRule board already outgrew (`fastrule_shape.py:115-119 _EMPTY_TITLE_RE`), and `checkpoint_sweep.py` inherits the blind spot by importing it — the five-word edit is trivial, the open debt is the re-measure the prediction existed to produce. **Numbering collision:** this row and the Engine-v2 row below were both written as 79 and are both cited by number elsewhere, so neither is renumbered — read the title, not the digit. Also `DOCUMENTATION/experiments/memory_scaling/METRICS.md` |

| 79 | **Engine v2 — the brain rebuilt as the 7-step deep track** (branch `engine-v2`). The old `_run_transcript` (~800 lines of interleaved heuristics, plus four background bolt-ons) retired and replaced by `assistant/engine/`: frozen per-stage contracts (`state.py`, `ENGINE.md`, `test_engine_contracts.py`), fast track (instant rule-parser commit) + deep track (segment → decompose → validate → generate → commit → label → crosscheck), every old named rule ported into `validate.py` with its regression tests, observance gate for AI-created events (leyning/meals/davening on holy days, fasts exclude meals), `needs_edit` transcript-confirmation round-trip gated on `supports_edit`. All eight stages live and stage-gated (LLM gates for segment/decompose/crosscheck passed against real Ollama); step-1 gate + learning loop + Mac dialog/settings done; ingest lock + coalescing done (pending-retry loop batches its backlog); per-stage audit lines added. **Primary instrument now the verification dataset (user decision 2026-09-04): improve against its metrics (count-correct by complexity/compound-kind, missing-half, garbage titles, date collapse); the hand corpus is the regression floor.** Pilot: engine 73% vs old 70% (compounds 2-3x better); full-3000 comparison running overnight → its per-metric report becomes the improvement backlog. Merged to `main` 2026-09-04 (bce502e); iOS edit sheet, one-tap revert, versioned panel all shipped; dataset-driven tune cycles continue as the improvement loop (see below) | done 2026-09-04 | `assistant/engine/`, `DOCUMENTATION/ENGINE.md` |

| 80 | **Voice lead-times (notifications phase 3, inline shape)** — "book gym tomorrow at 6:30 and give me a heads-up half an hour before" / "with a 15 minute reminder" attaches `reminder_minutes` to the created event. Design: decompose strips the reminder clause into `slots["reminder_minutes"]` BEFORE validate (its `_EXCLUSIVE_END` regex reads a bare "before" as a recurrence-end marker — the C-design catch); generate's `_apply_slots` maps the slot onto `CalendarIntent.reminder_minutes` (new optional field, pinned in `test_engine_contracts.py` in the same change). Standalone-update shape ("remind me 30 min before my meeting" as its own command) deferred to a follow-up row. | done 2026-09-06 | `engine/decompose_validate/decompose.py`, `engine/generate/generate.py`, `actions/calendar/intent.py` | run 14 (run 14: board flat as predicted, fieldq 85.3 best-ever; behavioral goal delivered) |

| 81 | **The review panel was cluttered — measured, not felt.** `scripts/shoot_panel.py` (new) renders the real `ThinkingPanel` against a real engine trace, writes a PNG and prints content-vs-card; it exists because the two defects this row fixes were invisible to every assertion and obvious in a picture. Findings and fixes: (a) the chain rail drew the word **"skipped"** into the 14×14 box it shares with the ✓ and the spinner, so it rendered as **"pp"** — and `test_thinking_hud` pinned the bug by reading the label's text back. Now one glyph (`_ChainRail.SKIP_MARK`) plus a tooltip, with a test that measures the label against the box. (b) The rail drew **all 8 slots on every run** however few the command walked — 4 dead rows on a fast-lane answer. It still shows every slot *while the run is in flight* (the unlit ones are what's ahead); on `finish()` a run of ≥2 unreached slots folds into one "N steps not needed" line, and clicking it puts them back. (c) Row metrics: the ⓘ carried the default font, a point taller than the label beside it, setting the height of all 8 rows; step rows spent 14px of bottom gap each (98px over 7 rows) on top of the painted connector that already separates them; the result card's "Click a word to fix it" was a permanent line for an occasional action, now folded into the "I heard" heading. **Measured on the shooter, dark/light:** "book gym tomorrow at 7 and remind me to buy milk" — content 825px→704px in a 395px viewport (2.09×→1.78×), rail 192px→134px (−30%, 5 of 8 slots shown); "thanks so much" — 614px→475px (1.55×→1.20×), rail 192px→98px (−49%, 3 of 8). Rail unchanged in kind: it is still the map above the journey, per Gil's "improve the implementation, don't restructure". | done 2026-09-11 | `assistant/calendar_ui/thinking_panel.py`, `scripts/shoot_panel.py`, `tests/unit/test_thinking_hud.py` |

| 82 | **The panel could not tell "this wasn't calendar work" from "this reached me damaged".** Both are items that leave the object stage without an object, and they are opposite kinds of event — one is the engine reading correctly, one is an upstream defect. Neither was visible AT ALL: both were recorded only in `state.fixes`, which nothing outside decompose_validate traces (ENGINE_AUDIT P6), so `"play some music"` drew a card that looked like the assistant had done nothing — verified with `shoot_panel` before changing anything. Fix: `objects._trace_outcome` emits a per-item trace step tagged `data["outcome"]` (`NOT_AN_ASK` / `BAD_ITEM`, `ok=False` only for the defect), titled `Read part N` like the per-item steps beside it; the panel's `_StepRow._OUTCOMES` draws a chip — muted for the correct reading, amber for the defect, red still reserved for the error stage. `test_panel_agreement` now fails the build if the engine gains an outcome the panel has no wording for. No chain change, so no BRAIN_VERSION bump. **The first cut pushed the row wider than the 400px card and clipped the end of every line** — invisible in the text assertions, caught in the picture; `shoot_panel` now reports any row wider than the card, and a test measures it. **Not done: iOS**, which has no equivalent badge — this container has no Swift toolchain and the rule here is that unbuilt Swift does not ship (row 83). Also noted: `"thanks so much"` is NOT currently tagged `other` by fastseg (bare `"thanks"` is), so it reaches this path as an event — a segmentation gap, not a panel one. | done 2026-09-11 | `assistant/engine/fastrule/objects.py`, `assistant/calendar_ui/thinking_panel.py`, `tests/unit/test_panel_agreement.py` |

| 83 | **iOS ThinkingView lags the Mac panel** — no outcome badge (row 82) and no folded chain rail (row 81). **Re-verified 2026-09-14, and it has not moved:** `ThinkingView.swift:341-345 stateMark()` still returns the literal string `"skipped"` into the 14×14 box it shares with the ✓ and the spinner, so it draws as "pp" — precisely the defect the Mac fixed at `thinking_panel.py:456 SKIP_MARK = "·"` and pinned in `test_thinking_hud.py`; and a grep for `outcome|NOT_AN_ASK|BAD_ITEM` across `MACalendar-iOS/` returns nothing engine-related, so there is no outcome chip and no "N steps not needed" fold either. Three commits touched the file after the Mac fixes landed and none added them. CLAUDE.md's rule is that the panel is downstream of the pipeline, so this is a real divergence rather than cosmetics. Needs a machine with Xcode: `swiftc -parse` is not enough, it missed three real errors last session. **Outcome-badge half done 2026-09-22 (`9733efa7`, "the held-back chip has its outcome"):** `trace.NON_OBJECT_OUTCOMES` is now the one registry the Mac card and the phone timeline are both held to by `test_panel_agreement`, and the commit message says explicitly "the phone timeline mirrors it" — confirmed in code, `ThinkingView.swift::flagBadge` now renders `bad_item`/`not_an_ask`/`held_back` ("reached me damaged" / "not calendar work" / "held back — names nothing"), so the outcome-chip gap from row 82 is closed on both platforms. **Re-checked 2026-09-26, and the SKIP_MARK half has NOT moved**: `stateMark()` (now at `ThinkingView.swift:412-416`, same defect, moved lines) still returns the literal string `"skipped"` into the same 14×14 box (`.frame(width: 14, height: 14)` at line 284) it shares with the ✓ and the spinner — the exact bug this row named, unfixed. No "N steps not needed" fold either (grep for "fold"/"steps not needed" in the file returns nothing). So the row narrows to: fix `stateMark`'s skip glyph, and build the chain-rail fold | todo — narrowed to the SKIP_MARK glyph and the chain-rail fold | `MACalendar-iOS/MACalendar-iOS/Views/ThinkingView.swift` |

The rows below were opened 2026-09-14 out of the reconciliation audit. Each one
was already true in the code and recorded nowhere a person would look — most of
them only in `DOCUMENTATION/experiments/checkpoints/`, which until today nothing
in the repo linked to.

| # | Item | Status | Where |
|---|------|--------|-------|
| 84 | **`llm_ms` is never recorded on the fast path, so every latency board is wrong there.** `engine/__init__.py:907-931 _recheck_not_found` calls the model and never adds to `state.llm_ms`. Verified by grep: `llm_ms +=` has exactly six sites (`llmjudge/llm_fallback.py:41`, `llmjudge/llmjudge.py:121`, `segmentation/old_seg/segment.py:631`, `LLM_one_shot/__init__.py:231`, `decompose_validate/decompose.py:88`, `decompose_validate/text_repair.py:57`) and this is not one of them, though every other model caller does it. Rows that spent ~40 s record `llm_ms 0` against `total_ms ~40,000`. A second half sits in the transport, which indicts itself at `intent/parser.py:515-518`: *“Its callers — call_llm_json's four, and fix_title_async — record no llm_ms at all, which is how a 40-second call stayed invisible in every latency board.”* **Do this before row 85** — it is the instrument row 85 is judged with, and `RECOMMENDATIONS.md` §3 says this gap is *why* row 85 went unnoticed for weeks. One line for the recheck, a handful for the transport | done 2026-09-15 | `_recheck_not_found` now reads `parser.last_llm_ms` after the retry call; `call_llm_json` and `fix_title_async` now time their dispatch the same way `parse()` already did (`t0`/`finally`), so `last_llm_ms` means the same thing on every path that sets it, not just the one that happened to first. `assistant/engine/__init__.py`, `assistant/intent/parser.py`. Not yet re-measured against a board — that's row 85's job, which this unblocks |
| 85 | **Gate `_recheck_not_found` on candidates actually existing.** Same function, and there is no store query anywhere in it — it goes from the trace step straight to `_generate._get_parser(cfg).parse(state.text)`. When the target store holds no candidate rows the model cannot read a target into existence, so the ~40 s call is pure cost: measured at 25 of the 30 slow fast-path rows, ~20% of fast-path traffic (`checkpoints/RECOMMENDATIONS.md` §1). **Two things must ride in the commit message.** (a) `scripts/checkpoint_sweep.py:178` calls `reset_calendar()` before every row, so *every* delete in that board targeted an empty store — the measurement was taken under exactly the condition that guarantees the finding. (b) The recheck earns its place where candidates DO exist: the sealed run's own row detail shows it changed the outcome on 5 of 32 slow rows, including the run-9 `“Walk Mark's dog”` case it was built for. **Gate it; do not delete it.** A count check in one ~25-line function | done 2026-09-15 | `_has_candidates` in `assistant/engine/__init__.py`: `SELECT 1 FROM events/todos LIMIT 1` (table picked from `item.action`) before the LLM call, kept as a genuinely cheap existence check rather than a real match. Verified against a scratch store both ways (empty → skipped, one row added → proceeds); full suite still 1650 green |
| 86 | **FastRule's PRIMARY board has never once reported its “NOW rows” section.** `fastrule/experiments/fastrule_shape.py:121` reads `re.compile(r"\\b(?:right\\s+now|now|immediately|asap)\\b", re.I)` — doubled backslashes inside a raw string, so the compiled pattern hunts for literal backslashes, `NOW_N` stays 0, and line 341's `if NOW_N:` silently omits the whole section. The correct sibling is `decompose_validate/object_rules.py:30`, single-escaped. The check exists specifically because ~152 rows saying “now” were landing at midnight and scoring as fine, and CLAUDE.md makes this board FastRule's primary instrument. One character class | **STALE. Re-checked 2026-09-15 and found already fixed** — `fastrule_shape.py:132` is single-escaped (`r"\b(?:right\s+now|now|immediately|asap)\b"`) with a comment recording the exact doubled-backslash defect this row describes, so the fix landed at some point without the row being closed. Verified by RUNNING `--split train`, not by reading it: `booked at midnight 0.0% (0/33)` prints — the section reports | — |
| 87 | **The decompose_validate traceability board's vocabulary is hand-maintained and has drifted seven times.** `decompose_validate/eval_metrics/score.py:216-232` indicts itself — *“SEVENTH TIME… The vocabulary below is hand-maintained and drifts behind the resolver every time a form is added (this round: yearly/annually)… Not done here because it is a board refactor”* — and then at `:230-232` ships yet another hand-maintained alternation. Two recorded instances of the cost: 115 correct weekly recurrences reported as invented because the board had never heard of “twice a week”, and every correct 21:00 from “tomorrow night” reported as invented because “night” was missing. Fix is to derive the vocabulary from `normalization.py`'s closed tables — the gold's own words — which keeps the board independent of `resolve.py` while removing the drift. **Timing is load-bearing:** do it BEFORE the next batch of forms lands. What it manufactures is false *invention* failures, and a whole cycle can be spent chasing a defect that does not exist. (Same item as decompose_validate carried-forward #4 below; tracked here so it is visible from the tracker rather than only from a stage note) | done 2026-09-15 | **Re-checked first, per CLAUDE.md's own rule: the specific gap the row's quote names (this round: yearly/annually) was already closed** — `score.py`'s vocabulary already had `yearly\|annually\|annual` and the `twice a`/`once a` pattern before this session touched it, presumably fixed alongside row 90's `yearly` work. What was still genuinely missing was the STRUCTURAL fix the row asks for and the code's own comment says "Not done here". **Ran into a real constraint doing it literally**: `score.py`'s own docstring states it is stdlib-only — "safe to import from inside a process that already holds a model" — and any import reaching into `assistant.engine.*` (even a leaf module with zero heavy deps of its own, like `normalization.py`) unavoidably runs `assistant/engine/__init__.py` first, which imports the whole stage chain. A live import would violate that constraint for real, not just its letter. Built the same enforcement this project already uses for exactly this shape of problem (`test_panel_agreement.py`): the vocabulary is now a named, importable constant (`RECURRENCE_VOCAB`) instead of an inline literal, and a new test (`test_decompose_validate_score_vocab.py`) imports the GOLD's closed table (`normalization.RECURRENCES`) — tests may import what score.py itself may not — and asserts every phrase it can produce is recognised, going red the moment a new form is added without a matching board update. Verified the test has teeth: reverting the vocab to a version missing "yearly" reproduces exactly the failure the row describes. Also verified independence from `resolve.py` is still true, and pinned it as its own assertion. score.py's self-test still passes | `assistant/engine/decompose_validate/eval_metrics/score.py`, `tests/unit/test_decompose_validate_score_vocab.py` |
| 88 | **`scripts/engine_stage_check.py` — closed 2026-09-15, riding row 91's merge.** The `crosscheck` import and the `STAGES` dict had already been fixed by the time row 91 landed (the `llmjudge as crosscheck` import and the seven-stage dict were already correct, unclear exactly when) — verified by RUNNING `--stage all`, not by reading it. What was still broken: two cases in `_cases_generate`/`_cases_crosscheck` tested behaviour the 2026-09-10 restructure changed on purpose. `update_event` no longer commits at the FastRule stage alone (`stage._COMMITTABLE = ("create", "query")` — a target-taking action always defers to LLMJudge now, since confirming it names a real record needs a store lookup the stage cannot do), so the case was rewritten to assert the defer instead of a committed action. The "dropped ask" case asserted `finding.type == "missing"`, a type the RE-CUT judge (PLAN.md §6, ask extraction removed) no longer produces at all — removed, not fixed, same as the identical case in row 91's own test fixes. `--stage all` is clean now except one fixture artifact (see row 91) | done 2026-09-15 | `scripts/engine_stage_check.py` |
| 89 | **Ingest has no dataset and no board — the only stage with neither.** `assistant/engine/ingest/` holds `ARCHITECTURE.md`, `__init__.py`, `coalesce.py`, `repair.py` and nothing else, on HEAD and on `engine-component-folders` alike; its own doc says so at `ARCHITECTURE.md:51` (*“Not yet dug into. Moved here for structure; no dataset, no board of its own”*) and `STAGE_ISOLATION_PLAN.md`'s stage table still carries it under its old name `transcript`, status **not started**. It is the FIRST stage in the chain, so anything it gets wrong is charged to every stage below it, and the vocabulary rewrite happens before every parse — a regression here is invisible to every downstream board yet changes what the whole engine sees. **The one stage-isolation item that is neither frozen nor already done on the branch.** Constraint: the (word, corrected word) pairs come from the real `~/.assistant_tools/vocab.json`, which CLAUDE.md rules is hand-curated personal data — point `MACALENDAR_VOCAB` at scratch | todo | `assistant/engine/ingest/` |
| 90 | **The fast path can still book a MONTHLY series for a YEARLY ask.** `assistant/intent/recurrence.py:41` is still `(r"\bevery\s+year\b|\byearly\b|\bannually\b", "monthly", True)`, and `rule_parser.py:1327-1329` writes that cadence straight into the slots. `resolve.py:481-483` added `yearly` on 2026-09-08 to fix exactly this; **the second reader was never updated**, and it is not fixed on `engine-component-folders` either. CLAUDE.md is explicit that yearly is the one cadence rounding could not honestly cover — twelve times wrong, firing eleven times nobody asked for. **This is a live user-visible wrong answer, not a metric line.** Two stale dependants fall out of the same duplication: `decompose_validate/text_helpers.py:41` still announces a rounding for “every tuesday and thursday” that no longer happens (`recur_days` is supported end to end — `db.py:110,460-478,923`), and `object_rules.py:266`'s reply still tells the user *“I can only repeat daily, weekly or monthly”*, omitting the fourth cadence | done 2026-09-15 | `recurrence.py:40` now maps `every year\|yearly\|annually` to `("yearly", False)` — no rounding needed, so no false "rounded" announcement either. **Verified live, not just unit-tested**: `run_transcript("block my anniversary every year on september 20th at 7pm for dinner")` commits on the FAST path with `recurrence: yearly` in the row and the reply says "Created recurring yearly event". The "recur_days supported end to end" half of the original claim was checked and found TRUE only for the deep track (`resolve.py`) — the fast path's own `Recurrence` class has no slot for a second weekday at all (verified: `detect("every tuesday and thursday")` silently drops "thursday", `rounded_from` stays `None`) — so `text_helpers.py`'s "two days a week" entry is still load-bearing there; fixed `object_rules.py`'s `_rule_cadence_round_and_announce` to skip it only when the committed object's own `recur_days` already has 2+ entries (the deep-track case), rather than deleting the check. Also fixed two more places a reader would see "yearly" is missing and be wrong: the LLM-facing schema description in `actions/calendar/action.py` (the model was never told yearly is a valid value to propose), and — the one with real user impact — the Mac GUI's event-edit recurrence dropdown (`calendar_ui/event_dialog.py`) had no "Yearly" option at all, so opening a yearly event's edit dialog showed "None" selected and **saving after editing any other field silently converted it to a one-off event**. Panel text (`trace.py`'s current `engine-v3` entry + iOS `ThinkingView.swift`'s matching `v3` block, left the frozen `engine-v2` historical entries untouched) also updated. Full suite green throughout: 1650 unit + 32 integration | `assistant/intent/recurrence.py`, `assistant/engine/decompose_validate/{resolve.py,text_helpers.py,object_rules.py}`, `assistant/actions/calendar/action.py`, `assistant/calendar_ui/event_dialog.py`, `assistant/trace.py`, `MACalendar-iOS/MACalendar-iOS/Views/ThinkingView.swift` |
| 91 | **`engine-component-folders` merged into `main`, 2026-09-15.** Gil's call: merge. Brought in FastRule's restructure (`fastrule/build.py` the converter, `fast_track.py` the front door; `objects.py` deleted), LLMJudge's stage-isolation rebuild (`rewrite.py` — the loop-back is now LIVE, not a stub — plus `verdict.py`, `rescue.py`, `findings.py`, `render.py`), Label's two learned classifiers, and the `engine/llm.py` accessor consolidation (one `IntentParser` cache, not two). **Not mechanical — ~23 files conflicted**, resolved by reading both sides' intent rather than picking one blind (docs superseded by whichever side was chronologically later; code reconciled by tracing actual callers, e.g. `_call_ollama`/`_call_ollama_verify` needed BOTH sides' independent additions, `llm_bus` logging and `model_protocol` gating, not one or the other). **One real regression found and fixed**: the branch's `objects.py` deletion would have silently reintroduced a HEAD-only bugfix (`_fast_item_words` — a two-item fast-path command giving both items the whole transcript instead of just their own words); ported into `fast_track.py`, tested. **One more found fixing it**: `fastrule/stage.py`'s `_flag()` tagged trace steps `fastrule_result=` but the review panel reads `data["outcome"]` — two independently-written pieces of the merge that never agreed on a key name, so a flagged item never rendered on the panel; fixed by also writing `outcome=`. A second suspected regression (`asked_fastrule` keying) turned out to be moot — the per-item FastRule recheck it protected was deliberately removed by the restructure, not lost by accident (see STATUS.md for the full trace). Full suite green: 1650 unit + 32 integration. `scripts/engine_stage_check.py` (row 88, also fixed here — it was already mostly right, just needed `--stage all`'s case set updated for the new `_COMMITTABLE` restriction on updates/deletes) still flags one case (`Shabbat gym refused`) that traces to a `SimpleNamespace` test fixture not behaving like a real `CalendarIntent`, not a real defect — the 79 real observance/Shabbat tests in the pytest suite are all green | done 2026-09-15 | `assistant/engine/fastrule/`, `assistant/engine/llmjudge/`, `assistant/engine/label/`, `assistant/engine/llm.py`, `assistant/engine/__init__.py` |
| 92 | **The deep track drives the whole pipeline before learning the LLM is unreachable, and discards resolved sibling items when one item's LLM call fails.** Found 2026-09-15 tracing the phone's offline voice queue against a live simulation (scratch server, `MACALENDAR_LLM_DISABLED`/a real disconnected-Ollama POST to `/voice/text`), then verified by reading the two functions directly rather than guessing. **(a) The retry loop already does the right thing; the first attempt doesn't.** `start_pending_retry_loop` (`api/server.py:207-248`) checks `_llm_reachable(cfg)` — a 1.5 s ping to `{base_url}/api/tags`, `api/server.py:197-204` — before ever re-calling `run_transcript` on a queued command, and skips the whole batch if it's down. But a LIVE command has no equivalent gate: `_run_locked` (`engine/__init__.py:131-209`) walks the entire deep track — segmentation, decompose_validate, generate.py's real Ollama call — before the failure surfaces, on every command needing the deep track while the model is down, paying for both the deterministic stages and however long the doomed HTTP call takes to time out. **(b) A multi-item command loses more than the failing item.** `generate.run()`'s per-item loop re-raises `LLMUnavailableError`/`LLMTimeoutError` (`generate.py:255` `except (LLMUnavailableError, LLMTimeoutError): raise`) out of the whole function, so `_commit()` never runs at all — an already-resolved sibling item (parsed by `rule_parser`, no LLM needed) is thrown away along with the one that actually failed. **Agreed fix, not yet built:** gate `_deep_parse` behind the same `_llm_reachable()` check `start_pending_retry_loop` already uses, so a known-offline Mac queues immediately instead of walking the pipeline first; and let resolved items reach `_commit()` independently of a sibling's LLM failure, so only the item(s) that actually needed the model get deferred. **Explicitly rejected as over-scoped:** persisting a partial `EngineState` at queue time and resuming specifically at llmjudge on reconnect — the stages it would skip are milliseconds, not worth the complexity of serializing state across a reconnect (and a possible Mac restart); reconnect stays "re-run the queued transcript from scratch", unchanged. A related but separate bug was found and fixed the same session on the phone side (not engine, so tracked in the app-features worktree, uncommitted as of this writing): `syncPendingVoice` was marking a queued voice command `.done` — and telling the user "Ran your queued command" — for exactly the `parse:"error"`/`pendingId` response this row's case (a) produces, when the Mac had actually only queued it server-side; left uncorrected, retrying that command in the old (30 s timeout) code path would have handed the Mac a second copy of the same transcript, which `start_pending_retry_loop` could then execute twice | done 2026-09-15 | Both halves built against the post-merge code (`generate.py` no longer exists; the equivalent logic is now `fastrule/stage.py` + `llmjudge/rescue.py`, per row 91). **(a)** `is_reachable(cfg)` moved from `api/server.py`'s private `_llm_reachable` into `engine/llm.py` (one shared implementation, not two); `_locked` now calls it right before `self.parse(state, cfg)` and raises `OllamaUnavailableError` immediately on a known-offline model, reusing `_parse_error_response`'s existing queue-and-apologize path rather than duplicating it. **Verified live, not just mocked**: the exact compound sentence that took 9.6 s to run for real earlier this session now fails in 1.49 s with a known-offline model, `parse: "error"`, a `pending_id`, and the honest message. **(b)** `rescue()`'s per-item loop no longer re-raises `LLMUnavailableError`/`LLMTimeoutError` out of the whole function — it marks the failing item AND any remaining un-attempted ones as "couldn't read this part" (no point paying a fresh timeout per item once the model's confirmed gone) while items already resolved earlier in the same loop keep their result and reach `_commit()`. Two new tests prove it: a two-item batch where item 1 succeeds and item 2 fails still commits item 1; a three-item batch stops asking the model after the first failure rather than retrying items 2 and 3 individually. Full suite green: 1653 unit + 32 integration | `assistant/engine/llm.py`, `assistant/engine/__init__.py`, `assistant/engine/llmjudge/rescue.py`, `assistant/api/server.py` |
| 93 | **The day panel replaced pre-event notifications** (Gil, 2026-09-11: "more of a panel that nicely shows what i have today and not when something is about to pop up… it's on or off"). One summary of today at `notifications.digest_time`, delivered once. `notify.digest_verdict` decides when (held through Shabbat/yom tov on DEVQA Q6's ruling, fails open); `notify.build_digest` decides what it SAYS as well as what is in it, so the Mac banner and the phone read identically. Mac delivery reuses `reminder_log`'s UNIQUE row with a negative sentinel id as the once-a-day guard rather than adding a table. Pre-event banners are dormant, not deleted — `pre_event: false`. A late panel is not caught up, unlike a late reminder: a summary arriving at 4pm is the noise this replaced. | done 2026-09-11 | `assistant/notify.py`, `assistant/notifier.py`, `GET /digest`, `tests/unit/test_digest.py` |
| 94 | **iOS half of the day panel (row 93).** The server side is done: `GET /digest` serves today's events + tasks with the wording already decided, `notifications.daily_digest` is the on/off through the existing `PATCH /config`, and the Mac fires it. The phone still schedules up to 55 per-event reminders in `ReminderScheduler.swift` and still shows lead-time controls in `SettingsView`; it needs to schedule ONE daily notification from the digest and show ONE toggle. Needs a machine with Xcode — unbuilt Swift does not ship (same constraint as row 83). | done 2026-09-17 | `ReminderScheduler` now schedules ONE panel per day from the Mac's finished wording, and Settings shows ONE switch. **A new endpoint was needed and the row did not anticipate it**: iOS notifications are SCHEDULED, not pushed, so the phone must hold tomorrow's panel before tomorrow morning and cannot ask at 06:59 — `GET /digest/upcoming?days=7` returns the week in one round trip (cached in `mc_digests.json`, re-fetched on cold start, foreground and every `/changes` token move). **One live bug found by driving it rather than reading it**: the panel ships ON, and nothing on this path had ever asked for notification authorization — a clean install fetched the week, called `add` seven times, and iOS rejected all seven silently (the adds are fire-and-forget). The feature was dead on arrival unless the user happened to open Settings and find the permission row. It now asks at the first moment it has a real panel to lodge; `DayPanelUITests` is the regression test, and it fails if the ask stops happening. **Verified end to end on the simulator against the live Mac**, not by reading Swift: of the seven days served, four were scheduled and three correctly were not — today (07:00 already past), Saturday (`shabbat`) and Monday (`yom_tov:Yom Kippur`). Then `digest_time` was moved to two minutes out, the app was CLOSED, and `panel-2026-09-17` arrived in the simulator's DeliveredNotifications store reading "Thursday 17 September — 3 events · 9 tasks" — the Mac's wording, delivered with the app not running. Suppression is sundown-bounded and it shows: at 19:14 the Yom Kippur day is no longer held, where at 07:00 it was. The retired `evt-*` per-event requests are still swept on every reconcile, because an app updating from an older build has up to 55 of them lodged that no code owns any more | `ReminderScheduler.swift`, `Views/SettingsView.swift`, `API/{APIClient,Models}.swift`, `LocalStore.swift`, `Views/ContentView.swift`, `assistant/api/server.py`, `MACalendarUITests/DayPanelUITests.swift` |
| 101 | **The lock-screen card said "elapsed"** (Gil, 2026-09-17: *"Remove the elapsed. I don't want to see that it says elapsed time"*). While an event was running the Up Next card counted UP from the start under the label "elapsed". Time already spent is not something a lock-screen card can act on; how long is left is. Both phases now count DOWN — to the start, then to the end — under one label, "to go". | done 2026-09-17 | `MACalendarWidgets/UpNextLiveActivity.swift`, `Shared/UpNextActivityAttributes.swift` |
| 95 | **Jude integration rebuilt** — the old one was laggy and thin. Two causes: the Mac app relaid out the whole document per token (2,000 tokens = 2,000 relayouts), and Jude's ollama calls were unarbitrated, racing voice commands. Now `assistant/jude/` on top of a new `assistant/integrations/` convention, with an ollama gate taking `model_protocol.hold()` per call. Old version in `retired/jude-bridge-v1/`, tagged. | done 2026-09-17 | `assistant/integrations/CONVENTION.md`, `assistant/jude/ARCHITECTURE.md` |
| 96 | **`assistant/integrations/` — the convention for hosting an external program.** Jude is its first consumer. Covers discovery, supervised spawn, a status shape that never raises, an ollama gate, and a `sitecustomize` shim for children we may not edit. | done 2026-09-17 | `assistant/integrations/CONVENTION.md` |
| 97 | **`assistant/features/` — the convention for OUR OWN tabs/panels.** Deliberately NOT an Integration (a tab has no checkout, port or subprocess). One declaration per feature replaces three hand-synced iOS lists and five Mac wiring sites; visibility is one `features:` map in config.yaml served by `GET /features`, replacing three separate systems. | done 2026-09-17 | `assistant/features/CONVENTION.md` |
| 98 | **Mac panels now keep a declared contract** (`FeaturePanel`: `reload` / `apply_theme` / `apply_ui_config`). Fixed a live bug: the DB-change poll reloaded Tasks and, as a bolted-on special case, Timer — **Coursework and Workout went stale until restart** when the phone changed them. | done 2026-09-17 | `assistant/calendar_ui/feature_panel.py`, `window.py` |
| 99 | **Coursework offline writes were silently dropped — FIXED (`bbe7892`), verified 2026-09-18.** `/courses` and `/assignments` now enqueue on `APIError.offline`, each create carries a `client_token` so a replay cannot duplicate, and `LocalStore.remapTemporaryID` repoints anything queued behind a placeholder id. `CourseworkView`'s `try?` is gone — a refused delete puts the row back. Regression-tested by `tests/unit/test_ios_offline.py` (`test_the_coursework_paths_are_actually_queued`) plus the offline-queue and idempotency suites: 53 passing. The row said NOT FIXED for a day after it was fixed, which is how a cleared blocker sends the next person looking for work already in the tree. | done | `CourseStore.swift`, `CourseworkView.swift`, `APIClient.swift` |
| 100 | **Jude's data prerequisites.** Its retriever hardcodes `nomic-embed-text`, and the local `chroma_db` had lost `data_level0.bin` (924 MB of vectors) so the index would not load at all. | done 2026-09-17 — model pulled; index restored from Hugging Face in 30s rather than re-embedding for ~70min; Hebrew text migrated INTO the index so `chroma_db` is now the only artifact Jude needs, and the absolute `he_path` that made the published dataset work on one machine only is gone (HF `dbc22305`, GitHub `f6917c3`). | `assistant/jude/ARCHITECTURE.md` |

**Q4 (Gil 2026-09-06, app stream) — RULED IN, STILL UNBUILT.** Mac
notification settings gains a "remind me even when the calendar is closed"
option; the LaunchAgent detach ships BEHIND that toggle, default off (it
changes the launch model: --reload, HUD, shutdown ownership — the plan's
riskiest phase, which is exactly why it is opt-in). Checked 2026-09-14: neither
half exists. `settings_dialog.py:218-266` has exactly four notification
controls — "Pre-event notifications", the lead-time spin, "Spoken heads-up",
"Hold on Shabbat & yom tov" — and none of them is this; `find . -name "*.plist"`
finds no launchd plist for `assistant.api`. **It has been unblocked since
2026-09-06** and two docs went on calling it blocked. Carried in the order of
play as notifications phase 5.

**Q9 confirm-prompt flow (Gil 2026-09-07, app stream) — SHIPPED 2026-09-07**,
and this note said "IN BUILD" until 2026-09-14 while the paragraph 29 lines
below already recorded it as shipped. An interrogative create ("should i add
yoga…?") pops a confirmation box with the parsed proposal — yes creates, no
discards. Response-contract pattern of the transcript gate: the server returns
`parse:"confirm_create"` + a proposal payload only when the request declares
`supports_confirm` (`api/server.py:379,387`), `POST /voice/confirm`
(`server.py:598`) executes or discards, older clients keep deep-decides. Mac
dialog + iOS sheet. Dataset: 16 interrogative families relabeled
action="propose" (251 rows) — a fast commit on them now scores as a violation.

**Client + engine work, 2026-09-17** (branch
`claude/ios-macos-perf-features-lh6du9`), all shipped:

1. **Discard a recording** — a trash button beside the mic while it listens
   and in the review bar, on both platforms. The phone had no way out of a
   recording at all; the Mac's was a 400 ms double-tap.
2. **Step 0 in the engine** — `repair.is_ignorable()` runs before the run lock
   and the config load, and now catches the stop-word-only transcripts the old
   single-strip check missed ("that's it", "set events").
3. **Offline is instant** — an offline circuit breaker on the phone, one
   `GET /sync/bootstrap` for a cold start, cached holidays, and `loadMonth`
   painting the cache before it awaits. `DOCUMENTATION/SYNC_PROTOCOL.md` is
   the protocol, written down for the first time.
4. **Task tags offline** — `GET /tags/rules` + `TagClassifier.swift`, the
   Mac's classifier running on the phone over a table the Mac serves. The
   phone's answer is a preview; the Mac's is what lands.
5. **Timer drift** — the Mac writes six fractional digits and iOS parses
   three, so the phone's live counter sat at 00:00 and its total ran
   backwards. Parser fixed; `start_epoch`/`end_epoch` served beside the
   strings.
6. **Jude** — the Judaic study assistant wired in as a separate repository
   (`assistant/jude/ARCHITECTURE.md`): iOS tab (off by default), its own Mac app, LLM
   calls pinned to the assistant's local Ollama, reached only through
   `/jude/*` on 8080.

**Open for Gil:** Jude's `jude.enabled` is false in `config.example.yaml`, so
nothing turns on until the checkout is in place and the flag is flipped.
Merged into this branch 2026-09-17 (PR #3); the wording above and
`DOCUMENTATION/TASKS.md`'s row numbers were reconciled against the
reconciliation-audit rows (84–94) added the same week on this side.

## How we are working right now (2026-09-20)

**THE IMPROVEMENT LOOP, resumed** (Gil, 2026-09-20, DEVQA Q31). Stage
isolation (`DOCUMENTATION/STAGE_ISOLATION_PLAN.md`, 2026-09-07) did its job —
every stage has its own dataset, board and test file — and the day it ended
showed why the loop had to come back: five changes that each moved a stage
board by nothing or two rows moved the whole chain from 74% to 85%
count-correct on dev-100 (runs 22–26, `dataset/RESULTS.md`), because the
misses were seams no stage corpus holds. The working slice is dev-100
(direction, ±3 pt), dev-fast-250 confirms, the sealed 300 is milestone-only;
a stage-internal change is still boarded alone on its stage before it is read
on dev-100. `dataset/loop_log.csv` runs to 26. The queue is "THE CHECKPOINT'S
QUEUE" below: item 4 next, three rulings for Gil in item 8.

*What used to stand here said "cycle 5 in flight 2026-09-06". There was no
cycle 5; the epoch reset of 2026-09-05 was followed by four era-2 cycles and
then the pause. The branch it named, `loop-cycle-1`, is not where work happens
any more.*

**Where the live queue actually lives.** The checkpoint retrospective is at
`DOCUMENTATION/experiments/checkpoints/` — `RECOMMENDATIONS.md` (what is worth
fixing, 2026-09-13) and `RUN_STATUS.md` (the six-checkpoint boards). Until
2026-09-14 a repo-wide grep for either filename returned **zero** hits outside
that folder: it was unreachable from CLAUDE.md → STATUS.md → TASKS.md, which is
how rows 84, 85 and the other half of row 57 survived unnoticed for weeks. This
file is the link now. Its three surviving recommendations are **row 85** (gate
the not-found recheck), **row 57** (fast-path coverage) and **row 84** (the
`llm_ms` recording gap); a fourth — A/B the segmentation swap via
`MACALENDAR_SEGMENTATION` — was dropped by Gil on 2026-09-13 as not relevant.

**Two streams, two checkouts — and the branch positions below were stale.** App
features and cleanups still happen in `../MACalendar-app` (branch
`app-features`), merged between cycles, never during a measurement run.

**Corrected 2026-09-17:** `app-features` is MERGED into `main` (its Live Activity
agenda design is what shipped, on Gil's choice between the two designs), and
`jude-status-wording` is retired rather than merged — its one commit patched a
file the Feature-convention refactor had already moved the code out of, so the
fix was re-applied at the new location instead. The `origin/main is at 5561883`
and `local main is stale at 18f95d9` readings above are both wrong now; both
`main` and `origin/main` are checked with `git log -1`, not from this paragraph.
The lesson the old text was trying to teach still stands: a stale local ref is a
fetch, not work, and never "176 commits behind".

### Standing rulings recorded here 2026-09-14 because they exist nowhere else

These came out of a working session and the audit could not find them anywhere
in the repo. They are real, and two of them contradict what other docs still
say, so they belong in the tracker rather than in a chat log.

- **The real-speech dataset is DROPPED.** Gil, verbatim: *"dont do the real
  speech dataset then."* The built artefacts stay on disk — `dataset/realspeech/`
  (1,200 rows, generator, board, `REALSPEECH.md`) — and what is dropped is
  further work on it. `dataset/RESULTS.md` still cites its baseline as though it
  were a live target; read that as a record. See row 74.
- **The segmentation freeze is PARTIALLY LIFTED.** Gil, verbatim: *"well
  segmentation as long as the structure remains the same, and just fixing
  implementations then its fine. same for fastrules."* So **implementation fixes
  inside `assistant/engine/segmentation/` are allowed; structure and design
  changes are not.** This supersedes the blanket *"no edits to
  `assistant/engine/segmentation/` at all"* gloss the segmentation section below
  used to carry, and it retroactively explains the two commits the audit flagged
  as freeze breaches — see that section.
- **Prefer not to restructure.** Gil: *"i don't really want to make structural
  changes if i don't have to."* Read every open row through that: a fix inside a
  module beats a reshaping of the chain, and CLAUDE.md's rule that stage I/O
  contracts are frozen is the same instinct written down.

**The app stream's Gil-approved queue shipped 2026-09-06** (243d99f → 3b89809):
.ics share, search + jump-to-date, duplicate event, week numbers, Timer CSV,
agenda view, observance checkbox, iOS heartbeat/share/search, ThinkingView file
move; two bugs found and fixed (settings-dialog imports; pydantic dropping
`observance.enabled`).

**Notifications is NOT "planned only, blocked on DEVQA Q4–Q6".** Q4, Q5 and Q6
were all answered 2026-09-06 (`DEVQA.md:178-190`; Q6 re-confirmed at `:90`
2026-09-11), and phases 1, 2 and 4 shipped and merged: `assistant/notify.py`
(155 lines), `assistant/notifier.py` (225), the DB column and `reminder_log`
table, `NotificationsConfig`, the Mac settings section, `ReminderScheduler.swift`,
`LiveActivityManager.swift`. Phase 3 shipped its inline half as row 80. What is
genuinely left is phase 5 — see the order of play. The pre-Shabbat digest in
that row is **closed, not deferred** (`DEVQA.md:90-92`).

**Both platforms now show the day panel and nothing else** (2026-09-17, row
94). The pre-event machinery is dormant on the phone as well as the Mac —
`notifications.pre_event` ships `false`, so `notify_at` comes back null on
every event payload and the phone's per-event mirror had been running empty
for six days before it was replaced. Turning `pre_event` back on restores the
Mac's half whole; the PHONE's half is now retired rather than dormant, so
that switch alone would no longer bring the banners back to iOS.

**The confirm-create gate (DEVQA Q9) shipped 2026-09-07** — an interrogative
create is offered rather than executed or dropped (`parse: "confirm_create"` +
`proposal`, `POST /voice/confirm`, Mac Add/No box, iOS alert); see FEATURES.md
and ENGINE.md.

**The dentist bug is fixed, 2026-09-11** — it was queued here and in STATUS.md
as an open engine bug ("queries can emit mutations"). `object_rules.py:183
_rule_question_mutates_nothing` is the rule, with the imperative-wearing-a-
question-mark discrimination beside it, pinned by `test_engine_checks.py:319-354`
and written up in `8fa8e72`. Residue: `HYPOTHESES.md:247` still wants a
full-engine run to confirm the 14 sweep hits are gone — that can ride any future
sweep, it is not its own job.

Previous thread, as of 2026-09-03 — history, kept because the k=4 finding still
binds:

**Row 76 landed** (2026-09-04, overnight): the full A/B/C comparison is
written up as run 8 in `ASSISTANT_AUDIT_SUMMARY.md`, and `k` is no longer an
open question — k=4 stays, on evidence. The external dataset's own parser
findings (compound commands 29%, dropped-event failure mode) are in
`DOCUMENTATION/experiments/memory_scaling/METRICS.md` and feed whichever
session works the compound-parsing problem next. Note for tooling: every join
against the pool keys on `raw_transcript` (verbatim input), because the
pipeline can rewrite a transcript before storing it.

Decisions that were "waiting on a number" then, and where each actually stands
now (2026-09-14):

- **The eviction policy (row 60)** — moot rather than answered. Run 8 said
  protect real, reviewed examples and that bulk data has no measured value; the
  few-shot path then shipped at `memory_examples: 0` and `FEATURES.md:325-328`
  records it measured to HURT the engine. Row 60 is closed as superseded.
- **The confidence weights (row 57)** — the blocker is gone and the read was
  never done. A read-only run during the 2026-09-14 audit reported 91 real
  commands, 69 with a human verdict, 13 of those also carrying a confidence, and
  4 of 6 buckets too thin to read. n=13 is thin, but "waiting on a week of real
  use" is no longer the reason nothing has happened. Row 57 now carries this together with the
  retrospective's fast-path-coverage job.
- **Whether labelling should move to the LLM** — partly overtaken by
  `117dd69` (2026-09-13), which moved task/event labelling INTO the store:
  `create_todo` infers when `tags is None`, and `update_todo`/`update_event`
  relabel on rename. That settles *where* labelling happens; it does not settle
  *what decides*. The Label stage's two learned classifiers exist on
  `engine-component-folders` (row 91) and would.

## CLOSED 2026-09-08 — the order-dependent unit test (was: open bug)

`tests/unit/test_mixed_commands.py::test_a_list_of_things_to_buy_makes_exactly_its_items`
fails in the full suite and passes on its own. It had been dismissed as an
Ollama flake in chat more than once, including by me; it is not.

What the bisect establishes:

- **Deterministic, not random.** 4/4 failures inside `pytest tests/unit`,
  8/8 passes running the test alone.
- **Not caused by the segment splitter** (a222f60). It reproduces identically
  with `segment.py` and `coordination.py` checked out at `a222f60~1`.
- **The trigger is `tests/unit/test_command_source.py` running first** —
  that file alone, before this test, reproduces it. Files 1-11 of the suite
  before it do not.
- **Ruled out**: few-shot memory injection (`nlu.memory_examples` is 0);
  background verify threads (`_no_bg()` gates them and conftest sets
  `MACALENDAR_NO_WARMUP=1`); an LLM exception swallowed by `_llm_segments`
  (Ollama returns 200 on every call in the failing run).

What is left: the model gives a different segmentation for the same prompt
after `test_command_source` has posted six commands through `/voice/text` in
the same process. The remaining suspect is Ollama-side session state (the
project already has a `keep_alive` gotcha on record), which would make this a
test-isolation problem rather than an engine defect — but that is a
hypothesis, not a finding.

Why it matters beyond the red tick: if prior traffic in the same process can
change a later parse of the same words, that is worth knowing about the
product, not just the suite.

**Closed by the kind fix (bb2b80c), not by touching the test.** "add buy milk
and buy bread to my list" now reads as a TASK — `_TASK_RE` recognises the list
destination — so decompose's list splitter runs on it, instead of generate
failing to route an event and returning no actions. The suite is 1311 passed,
0 failed, in full-suite order.

The diagnosis above still stands as the reason it was order-dependent, and the
underlying question is NOT answered: it remains unexplained why the model
returned a different segmentation for the same prompt after earlier commands
had gone through the same process. That row was removed from the failing path
rather than the mechanism being understood, so if a later cycle sees the same
shape again, start from here.

## Segmentation — PAUSED 2026-09-09, and where it got to

`assistant/engine/segmentation/PLAN.md` §0 is the status; `ARCHITECTURE.md` §0 is
the standing overview and §2 is FastSeg phase by phase with the flow chart.

    exact-row        51.3% -> 68.2% train, 66.5% SEALED
    spoken time      73.4% -> 91.9% train, 93.5% sealed
    tag              87.3% -> 89.7% train, 90.2% sealed
    END TO END       51.6% -> 85.9%
    inventions           0 -> 0

The sealed 660 rows were read once, aggregates only, and land within 1-4 points of
train while being better on five metrics — weakest on item count, which is exactly
where the work stopped.

**FROZEN by Gil, 2026-09-09** — *"for now segmentation we leave, I don't want to
edit or make changes there."* The list below is where it resumes, kept intact so
nothing has to be re-derived.

**PARTIALLY LIFTED — Gil, 2026-09-14**, and this is the ruling that matters when
reading everything below. Verbatim: *"well segmentation as long as the structure
remains the same, and just fixing implementations then its fine. same for
fastrules."* So the line is **STRUCTURE, not the folder**:

- **Allowed:** implementation fixes inside `assistant/engine/segmentation/` — a
  regex that reads a case wrong, a rule that fires where it shouldn't, a board
  that miscounts.
- **Not allowed:** structure and design — adding or removing a component,
  changing what FastSeg and LLMSeg are to each other, changing the stage's
  contract or its place in the chain. Those are DESIGN decisions and go to Gil.

This supersedes the earlier gloss that read *"no edits to
`assistant/engine/segmentation/` at all"*, which was a tightening this file added
on top of what Gil actually said. **It also settles the two commits the
2026-09-14 audit flagged as freeze breaches: both were implementation, so both
were permitted.** `8fa8e72` (2026-09-11) changed nine lines of
`fastseg/fastseg.py` so that "thanks so much" tags as `other` — a closed list of
intensifiers riding the greeting group — and measured both sides: exact-set
76.6%, right item count 85.3%, item F1 94.6%, over-split 46 / under-split 108
rows, IDENTICAL either way on the segmentation train corpus. `b7687ea`
(2026-09-13) added 25 lines to `llmseg/llmseg.py` so that its model calls appear
in the new LLM console — observability, no behaviour. **One real piece of
bookkeeping survives:** `segmentation/experiments/RESULTS.md` was last written
2026-09-08 and does not carry `8fa8e72`'s measurement, so the board's own record
is two fixes behind the code it describes.

**When it resumes in full, pick it up at PLAN.md §0's ordered list.** First is
3b, the under-split compounds (`PLAN.md:42-43`: 108 under-split rows;
`and_compound` 53.6%, `joiner` 50.0%, `remind_then` 45.8%; multi-ask rows 17
points behind single-ask on the segmentation train corpus) — the biggest
remaining lever and the risky half, because over-split is garbage immediately.
Second was **re-testing LLMSeg** — **DONE 2026-09-16**, same verdict on the
current FastSeg: the oracle-gate ceiling (the best ANY routing rule could do,
even a cheating one) fell from the historical +3.8% to +0.0% on 204 fresh
rows — 0 fixed, 57 broken. Two new task shapes designed against the old
failure modes (`word-index`: absolute position output instead of verbatim
copying; `mark`/`mark2`: local true/false at each candidate join instead of
either) were also tried and also lost, `mark2` on a full 293-row
trap-stratified sample (exact-row 64.8% -> 57.0%, fixes 13 / breaks 36). Board
D still has not run — moot while the ceiling is 0%. Full numbers:
`assistant/engine/segmentation/ARCHITECTURE.md` §3 and §6. The next lever, if
this is picked up again, is a different local model, not another prompt.

Two items in that list need a ruling before anyone picks them up. **§8.3, the
injected date floor** (`fastseg.py:352` writes the literal word "today" into
`time`, costing two live workarounds at `state.py:108-115` and
`stage.py:100-106`, and one past audit failure) is the only frozen item actively
costing something today — but it needs the dataset regenerated, which makes it a
cycle of its own rather than an implementation fix. And **a board for the `other`
tag** is arguably exempt from the freeze entirely, since a board measures
segmentation without editing it and could live in `scripts/` — but it needs a
dataset of unusable inputs built first. Ask rather than assume.

## The measurement that set the priority (2026-09-09)

`decompose_validate/eval_metrics/end_to_end.py` settles which stage to work on. On
its 1,924 train rows, running the REAL segmenter:

- **decompose_validate makes 0 value errors of its own.** All 1,445 value errors on
  matched items are cases where different WORDS arrived; the resolver computed each
  correctly from what it was given.
- **Segmentation loses 265 of 2,557 items** (recall 89.6%), invents 162, and emits
  106 provably malformed ones (54 with two clocks in one item, 52 with an action
  ending in a joiner) — the last two countable without any gold.

So end-to-end row accuracy is **51.6%** against 99.9% gold-fed, and the gap is
segmentation's. **Segmentation is the next stage to work on, not FastRule** —
whose own board would be read through the same lossy input. Its §8.1 already names
the two defects, and §7b now carries these numbers from the receiving end.

**A second measurement, 2026-09-13, points somewhere else, and both are true.**
The checkpoint sweep scored `main`'s two paths on the SAME 170 sealed rows:
fast path (rules only) **93.1%** count-correct, deep path (six stages + the
model) **65.3%** — 28 points apart, on identical rows, with the cheap path
ahead. It reproduces on 300 persona rows that share nothing with the sealed set
(`RUN_STATUS.md`: `main` +5 to +7 on simple and −8 on complex against
`fastrule-v1`). These do not contradict each other: this section says
segmentation is where items are LOST, and the sweep says that everything
downstream of the loss does worse than not going there at all. **Both boards are
`split:"test"`, so neither may pick the next thing to work on** — see row 57 for
the legal re-derivation route.

## decompose_validate — carried forward (2026-09-08)

The stage is rebuilt, measured and wired; v1 is retired and tagged
(`decompose-validate-v1`). What is deliberately NOT done, in the order it is
worth doing:

| # | item | why it is not blocking |
|---|---|---|
| 1 | **`decompose.py` is the last v1 file** (194 lines: item splitting). This stage's settled design says it does NOT split — segmentation does. | **Partly answered 2026-09-08**: disabled, the 25-case audit is IDENTICAL (76% / 81%) and all 1336 tests pass. Three of four probe cases are identical and the fourth is *worse with it* (see below). Evidence says removable; it deserves the FULL audit corpus both ways before deleting, not a 25-case slice — the slice is events-only and the splitter's list path is a task path. |
| 2 | **FastRule re-parses instead of reading `item.slots`.** | Behaviour is already right (values reach the intents in `run_objects`), so this is duplicated parsing rather than a wrong answer. **WRITTEN, not merged (2026-09-14):** it is phase B3 on `engine-component-folders` — *"83.5% of atomic train rows built through the real chain, operation 90.8%, title 55.5%, all eight values copied"* — and its 32 tests caught two real defects on the way. This is now merge work (row 91), not implementation work. |
| 3 | **11 sealed rows still fail** (of 840; date 99.1%). | They sit in a construction class **train has no failing instance of**, so fixing them means growing train speculatively — and the sealing rule forbids reading the test rows. Below the noise floor. |
| 4 | **The traceability board's vocabulary is hand-maintained** and has drifted 7 times. | **Done 2026-09-15, see row 87** for the full account. Stayed hand-maintained (a live import of the gold's closed table would violate `score.py`'s own stdlib-only constraint) but is now a named constant with a parity test enforcing agreement with `normalization.RECURRENCES`, so drift #8 fails a test instead of shipping quietly. |
| 4b | ~~**`"walk the dog at 9 and 2:30"` is broken BOTH ways**~~ — **STALE. Do not schedule a fix against this row.** | **Re-checked and found already fixed, 2026-09-11 (`8fa8e72`)**, which took this recorded-but-unfixed list in order and checked each case before touching it: the command now produces exactly two events, both titled "walk the dog", at 09:00 and 14:30. Cycle A part 1's clause-boundary splitter fixed it downstream and nobody closed the note. Kept here rather than deleted because the shape still teaches: a recorded defect can be fixed by unrelated work, so **check before you schedule**. |
| 5 | **Segmentation §8.1 / §8.2 / §8.3** are recorded for Gil, §8.3 being the date FLOOR injected into `time` as a word. | Another stage's work. §8.3 already costs two workarounds and caused one live audit failure, so it is the one with a price attached. |

## FastRule + LLMJudge — phase A on HEAD, B and C on a branch (corrected 2026-09-14)

**This section said "PLANNED, not started… no code has been touched" until
2026-09-14. That was false twice over**, and the cost of leaving it standing is
that anyone told to start phase B writes it a second time.

| phase | actual state, verified 2026-09-14 |
|---|---|
| **A · PORT OUT** | **LANDED ON HEAD** at `46f7967` (*"Port Gatekeeper and the LLM fallback to llmjudge/, before FastRule is broken up"*). `class Gatekeeper` now exists at `assistant/engine/llmjudge/gatekeeper.py:106` **and nowhere else** — `grep -rn "class Gatekeeper" assistant/` returns exactly that one line — and `fastrule.py:47-55` carries the `PORTED OUT 2026-09-09 (Gil)` import redirect, which is the plan's own design: the code moved, the call sites did not, behaviour unchanged. |
| **B · RESTRUCTURE** | **DONE 2026-09-10 on `engine-component-folders`**, not on HEAD. That branch has `fastrule/build.py`, `fast_track.py` and the B-phase boards (`experiments/b1_ceiling.py`, `b3_live_chain.py`, `stage_board.py`); HEAD's `fastrule/` still has `objects.py` and no `build.py`. Its own PLAN.md marks B1–B4 and B6 done, B3 reading: *"83.5% of atomic train rows built through the real chain, operation 90.8%, title 55.5%, all eight values copied."* |
| **C · MEASURE** | **DONE on the same branch** (C0–C3 marked done), together with LLMJudge's stage-isolation work — `rewrite.py`, `verdict.py`, `rescue.py`, `findings.py`, `render.py`, `datasets/` and six boards, **none of which exist on HEAD**. |
| **D · STOP** | Not reached, because B and C were never merged. |

**So the open work here is a MERGE DECISION, not implementation — row 91.** Two
specific things that look open on HEAD and are not: `rewrite_for_retry` is
`return None` here but is a 286-line `rewrite.py` on the branch, already
embodying Gil's 2026-09-09 TRIM ruling; and LLMJudge's 0.25 ask-matching
threshold, which an earlier audit said "should be swept", **must not be swept** —
the branch deletes the matcher it belongs to, because ask extraction was removed
on Gil's instruction (*"that defeats the point of what segmentation →
decompose_validate → FastRule did"*).

**Q13 is ruled and the carve-out stays** (Gil, 2026-09-07, re-confirmed
2026-09-14: *"Q13 seems like that is fine"*). A fast commit on a compound that
the parse fully covers is FINE: `_parse_covers_the_compound`
(`fastrule.py:188`, used at `:268`) is deliberate, not a leak. The
non-atomic bucket is a DIAGNOSTIC split — covered / half-executed / deferred —
with no single "violation" number; the primary metrics are atomic handle-rate
and correct-on-handled. See `DEVQA.md:116-127`.

**FastRule's own freeze is lifted on the same terms as segmentation's** (Gil,
2026-09-14: *"same for fastrules"*) — implementation fixes yes, structure no.
Rows 86 and 57 are both implementation.

The plan below is kept because it is still the record of WHY the box is shaped
the way it is, and because the merge decision is judged against it. Gil's
definition of the box is what it was measured against:

> *"FastRule's job is only to take each Item and make it into an object format the
> system accepts, so we can commit when ready."*

Against that, ~423 of ~890 lines in `fastrule.py` + `objects.py` belong elsewhere,
and the function doing the job the stage exists for is **eleven lines** copying
**two of eight** available values. The plan's target is one entry point,
`build(item, *, today) -> BuildResult`, with no model, no database and no opinion
about whether to commit.

**Four phases, in this order** (Gil, 2026-09-09) — `fastrule/PLAN.md` §3, with
where each one actually is as of 2026-09-14:

| | | where | state |
|---|---|---|---|
| **A · PORT OUT** | `Gatekeeper` + the LLM fallback into `llmjudge/` — a move with an import redirect, behaviour identical, **no number moves** | `llmjudge/PLAN.md` §1.0 | ✅ on HEAD, `46f7967` |
| **B · RESTRUCTURE** | measure the ceiling → `build(item, today)` proven alone → **B3 WIRE IT INTO THE ENGINE** (five touch-points, the format, and the md files) → `Atomicity`+`fast_propose` → a new `fast_track.py` → delete the call sites and the dead code | `fastrule/PLAN.md` §3 | ✅ on `engine-component-folders`, unmerged |
| **C · MEASURE** | fix the generator, add gold Items, rewrite the board to feed `build()`, iterate until satisfied | `fastrule/PLAN.md` §3 | ✅ on `engine-component-folders`, unmerged |
| **D · STOP** | report to Gil. **LLMJudge's own work does not start before this** | — | not reached — blocked on row 91 |

Phase A exists because Gil asked for it directly — *"before we start breaking
FastRule code, port what's relevant to the LLMJudge folder"* — and the reason holds
up: trim first and the ported guards exist only in git history, so "port" becomes
"rewrite from memory". `_guard_inventions` is the one that would be lost first, and
it exists because a model once fabricated an event onto the calendar (cycle 7).

**Two things B3 settles that are easy to get wrong.** `BuildResult` is **internal**
— X4 stays `item.action` + `item.intent` on the frozen `Item`, so most of the
pipeline needs no change at all; what changes is that the values are COPIED from
`item.slots` instead of re-parsed. Making `BuildResult` the stage's real output
would be an `Item`-contract change and therefore a design decision for this file,
not a step inside phase B. And **`fastrule/objects.py` is the engine's shared
accessor** for the action registry and both parsers — six call sites outside the
stage, including `server.py`'s warm-up — so those need a home (`engine/llm.py`)
*before* anything deletes the file, not during.

**The branch did that (B6) and HEAD still carries the duplication it removes.**
On HEAD there are two independent `IntentParser` caches of the same object —
`engine/llm.py:17` and `fastrule/objects.py:65`, both `global _parser`, both
built from `get_registry()` — and `engine/__init__.py:274` has to reset both in
a loop (`for _mod in ("assistant.engine.llm", "assistant.engine.fastrule.objects")`)
because of it. That loop is the tell: a single accessor would not need it. Not a
live wrong answer, but a real piece of what row 91 buys.

**Phase C is mandatory, not polish** — B2 invalidates the instrument. The 7,200-row
board feeds raw TEXT into `FastRule.run(text)`; the restructured box takes an
`Item`. So the moment `build()` lands, the primary board cannot run at all, and
FastRule would be unmeasurable exactly when it has just been rewritten.

*The branch solved this by ADDING rather than rewriting* (C3): `fastrule_shape.py`
stays as the FRONT-DOOR board — `FastRule(0.80).run(text)`, which the restructure
does not touch — and `experiments/stage_board.py` is a new board for the box,
taking `--input gold` or `--input chain`. Worth knowing before the merge, because
it means row 86's fix to `fastrule_shape.py` is not thrown away by it.

✅ **The phase-C blocker is GONE — verified 2026-09-11.** This paragraph used to
read that `scripts/gen_fastrule_dataset.py:56-57` still pointed at
`dataset/fastrule/banks/` and raised `FileNotFoundError`, so the 7,200-row
dataset could not be rebuilt or extended. It was fixed at some point and this
entry was not. Checked by RUNNING it, per "before trusting any board, run it":
it builds 7,200 rows, exits 0, and regenerates the committed jsonl
**byte-identically** (md5 `c387bb6de818f7f36ca9f9f6b2628e82`) — deterministic,
and the committed dataset is exactly what the generator produces.

All four sites of the rot class are healthy as of 2026-09-11: segmentation's
generator, FastRule's primary board, `fit_route_models.py` and
`gen_fastrule_dataset.py`. **Mind the `ROOT = parents[1]` inversion when
checking them** — it is the repo root for the two under `scripts/` and the
STAGE folder for `fastrule_shape.py`, so a naive sweep reports the board as
broken when its path is correct. That false positive was hit, and corrected,
during this very check.

⚠️ **There was a FIFTH site, and the same lesson applies to it** (found
2026-09-14, now row 88): `scripts/engine_stage_check.py` — the per-stage gate
CLAUDE.md points at — imports `assistant.engine.llmjudge.crosscheck`, which does
not exist, and lists a stage set three renames out of date. The identical defect
in `assistant/cli.py` was found and fixed the day before (`c82d5f8`) and this
copy was not, because **finding some of these is not finding all of them** — and
once again the survivor is the one living in `scripts/` rather than in the folder
that owns it. Healthy *as of a date* means checked on that date, in that sweep,
against that list.

**Segmentation is FROZEN — Gil, 2026-09-09**: *"For now segmentation we leave, I
don't want to edit or make changes there."* The order is FastRule → LLMJudge →
Gil decides. This supersedes the "segmentation is the next stage to work on"
verdict below **as an order of work**; it does not touch it as a measurement,
which still stands and still says where the score is lost.
**Amended 2026-09-14:** the freeze now bars STRUCTURE, not the folder —
implementation fixes are allowed in both segmentation and FastRule (Gil: *"same
for fastrules"*). See the segmentation section above for the full ruling and for
what it says about the two commits that were flagged as breaches.

**What the freeze changes is the instrument.** With segmentation fixed, its
265-item loss is a permanent ceiling rather than a thing to fix, so a whole-engine
number is no longer evidence about FastRule at all:

- **Use `fastrule/experiments/fastrule_shape.py`** — the 7,200 product-shape set
  feeds FastRule directly, so segmentation is not in the path and the board is
  unaffected by the freeze.
- **Not `scripts/engine_dataset_compare.py`** for judging this work — it runs the
  real segmenter, so it measures the upstream loss we have agreed not to touch.

Reporting the second as a FastRule result would break the dataset/metric/meaning
rule in its most expensive direction: blaming this stage for another's loss.

**`BRAIN_VERSION` is not bumped by any of it.** `Gatekeeper`, the fallback and
`Atomicity` are Components, not Stages; the chain's shape is unchanged. This is the
`old_seg -> FastSeg` case, not the rename case.

## DONE 2026-09-22 — the review panel must SHOW the flagged items (Gil, 2026-09-10)

**Built as part of "THE SOFTWARE LIST" below, `9733efa7`** ("the held-back chip
has its outcome"): `trace.NON_OBJECT_OUTCOMES` is the one registry the object
stage's flags, the commit's refusal and the Mac card's `_OUTCOMES` are held to
by `test_panel_agreement`, and the commit message records that "the phone
timeline mirrors it" — confirmed directly in `ThinkingView.swift::flagBadge`,
which renders `bad_item` / `not_an_ask` / `held_back` on iOS too. This section
was never updated to point at that fix, so it sat reading "OPEN" and "Not
started" for four days after it landed. Kept below for the original spec
(what each flag means and why the two are distinct), which the fix followed.

FastRule now returns THREE kinds of result, and the panel has to tell them
apart. Gil, 2026-09-10: *"for a valid item make a relevant object; for a bad
item a bad item object is expected — not expecting to fix a bad item; an item
tagged as other and not event/task/review is a DIFFERENT object which we will
use to show on the review panel later."*

| `item.slots["fastrule_result"]` | when | what the panel should say |
|---|---|---|
| *(absent)* | a valid item | the object, as today |
| `bad_item` | the item ARRIVED malformed | *this part reached me damaged* — and WHICH upstream stage, once that is attributable at runtime |
| `not_an_ask` | segmentation tagged it `other` | *this wasn't something for the calendar* |

The two flags share a carrier (`item.blocked`) but mean different things: one is
an upstream defect, the other is a correct reading of a non-ask. Collapsing them
in the UI would lose exactly the distinction the user needs.

The ENGINE side is done (`fastrule/build.py::NotAnObject`, flagged onto
`item.blocked`, reported by `_commit` as *"I left 'X' alone — …"* and pinned by
`test_every_item_leaves_the_stage_either_built_or_flagged`). **The CLIENT side
is not.** The thinking panel and the iOS timeline draw a command's chain from
its trace, and a flagged item currently has no place in that drawing — so the
user sees the reply sentence but not *which part* of what they said was set
aside, or why.

What this needs, per CLAUDE.md's *"the review panel is downstream of the
pipeline"* rule:

- a trace step for a flagged item, distinguishable from a REFUSAL (which is a
  correct reading held back) and from a DEFER (which the model then answered)
- the Mac `thinking_panel.py` and the iOS `ThinkingView` rendering it — an item
  that produced nothing should be *visible* as a decision, not an absence
- check whether this is a `CHAINS`/`BRAIN_VERSION` matter: it is a new step
  KIND, not a new stage, so probably not — but `test_panel_agreement.py` is the
  arbiter and should be run before assuming either way

**Why it matters more than it looks:** the silent version of this was a real
defect. Before 2026-09-10 an `other` item was set to `intent=None` and the
execute loop skipped an empty intent before it looked at anything else, so the
speaker was told *nothing at all* — indistinguishable from success. The engine
now says something; the panel should show it.

## Deferred, filed 2026-09-10 — three things found while working elsewhere

Each one is real, each was found by a board rather than by reading, and none is
being fixed in the change that found it.

### 1 · decompose_validate — an invalid clock time reaches the database

`start_time = '30:00'` on live rows **1993 ("Walk Val")** and **1994 ("shool")**,
both written at `18:41:59` on 2026-09-09 — the same second as row 1995
("Walk Mark"), so ONE compound command produced all three and two came out
corrupt.

`30:00` is not a time. `CalendarIntent`'s validator rejects hours > 23, so these
reached the DB down a path that skipped it. Gil, 2026-09-10: *"this is something
that should be fixed in the decompose_validate step."*

**To do:** reproduce from the compound that made them, find which path writes a
clock without validating, fix it there. Check whether other rows carry
out-of-range values — the query that found these is in `label/experiments/`.

### 2 · segmentation — does a DROPPED ASK ever actually happen?

LLMJudge stopped extracting the asks from the raw text (2026-09-10, Gil: *"that
defeats the point of what segmentation → decompose_validate → FastRule did"*).
It was re-deriving segmentation's answer with a weaker instrument and blaming
segmentation when the two disagreed — and the one false flag on its own board
was exactly that, the extraction inventing an ask from *"i already handled it"*.

**What was given up:** nothing in this engine now notices when segmentation
MERGES two asks into one. A well-grounded object built from half a command looks
perfect to a per-object check.

**Two places it bites, not one:**

- the foreground loop can no longer raise `missing`, so X1' is never triggered by
  a dropped ask;
- the fast track's BACKGROUND patcher loses the same finding, which makes
  `_commit_missing_ask` unreachable — the path that added a missed ask behind an
  instant commit.

**To do (Gil: "mark to test later in segmentation and see if it requires
fixing"):** measure on segmentation's OWN board how often a real command loses an
ask. If it is rare, this was free. If it is not, the fix belongs in segmentation,
not in a downstream stage second-guessing it.

### 3 · categories — `Running` and `Gym` are not in the palette

40 of 54 live events carry one of them; neither is one of the 13 defaults, and
`~/.assistant_tools/categories.json` does not exist — so `color_for()` falls back
to Personal's colour for all of them, and they are invisible to every
per-category setting.

**Ruled (Gil, 2026-09-10): both fold into ONE category, and it is `Fitness`** —
already in the palette, so nothing new is introduced.

**To do:** find where the training planner stamps `Running`/`Gym`, change it to
`Fitness`, add the keywords so `classify()` agrees, and migrate the existing rows.

## explorer.html — BOTTOM PRIORITY, filed 2026-09-10 (Gil)

The published explainer is downstream of the code, and the code moved. Three
things, none urgent, all real.

### 1 · the LLMJudge box is out of date

The stage was re-cut on 2026-09-10: the ask extraction is gone, it makes ONE
model call instead of two, and the findings are now three per-object types
(`ungrounded_subject` → X1' · `unsupported_field` → commit and say so ·
`not_an_ask` → review panel) instead of four. The page still describes the
extract-and-diff design.

Check `tests/unit/test_artifact_claims.py` first — the model-calling-stage count
is read out of the code and the page must agree with it.

### 2 · the stage-to-stage arrow TOOLTIP renders wrong

**Specifically `X_i`.** The input/output tooltip on the arrows between stages
does not render the subscript correctly. Reproduce by hovering an arrow in the
chain diagram; compare against the `X0 / X1 / X2 …` naming the engine's own
`ARCHITECTURE.md` uses.

### 3 · COMMIT + LABEL is missing its labels, and should say where they are going

Gil, 2026-09-10: *"i think its missing labels, i want it to be a ML model."*

Two separate things to write there:

- **what it does today** — an event gets a CATEGORY (13 of them, keyword-scored
  by `actions/calendar/categories.py::classify`) and its colour; a task gets
  TAGS (multi-label, `actions/todo/tagging.py`). The page should show the label
  as part of the commit step, since a row is written and categorised together.
- **where it is going** — both classifiers become ML models. **The measured
  state, and the honest reason it has not happened yet**, is in
  `assistant/engine/label/experiments/RESULTS.md`: the rules currently BEAT
  every model on real data (events 71.4% vs 50%, tasks 88.6% vs 81.4%) because
  the only labels this project owns are the rules' own output. The blocker is
  data, not model choice. A page that shows an ML classifier shipping today
  would be claiming something untrue.

## decompose_validate — three malformed values reaching the intents (2026-09-10)

Found as free diagnostics in **Board D's stderr**, not by looking for them: 25
rows out of the first ~600 built an intent that pydantic then REFUSED, so the
row silently produced nothing. All three are value-shape defects upstream of
FastRule, and none is LLMJudge's to fix.

    18   delete_event   "Either match_title or match_start_time must be provided"
    10                  "time must be HH:MM, got '09:59:59'"
     2   create_event   "Event title cannot be empty"

The middle one is a SIBLING of the already-filed `start_time = '30:00'`: a clock
value reaching the intent with seconds on it. Both say the resolver is emitting
a shape the intent contract does not accept, and the contract is right — a time
is HH:MM. Fix the producer, not the validator.

The first is the larger count and the more interesting one: a delete built with
BOTH identifiers empty is a delete aimed at nothing, and this project's rule is
that when the engine cannot identify what to delete, empty slots surfacing as
"I couldn't find …" is the right answer. It is currently surfacing as a
swallowed exception instead, which is the same outcome by accident rather than
by design — and an accident that stops being safe the moment the fields are
half-populated.

**Reproduce:** any `board_d` run prints them to stderr; `-n 200` is enough.

**The first line (`delete_event`, empty match_title/match_start_time) is FIXED
— 2026-09-15, `llmjudge/experiments/RESULTS.md` cycle 18 — and the "upstream of
FastRule, none is LLMJudge's to fix" framing above was wrong for this one.**
Traced stage-by-stage rather than assumed: `decompose_validate` and FastRule's
`build()` both already resolve the target correctly; the model's OWN
confirmation re-parse (`needs-target-check` → `llmjudge/rescue.py`) was
occasionally discarding it, because the hand-off designed to show the model
that answer (`Defer.partial`, "what WAS read, so LLMJudge starts warm") was
dead code — `rescue.py`'s `_Verdict.partial` hardcoded to `None`, nothing else
in `assistant/engine/` ever setting it. Two fixes, each tested and measured on
its own: the hint is wired through (`fastrule/build.py`, `fastrule/stage.py`,
`llmjudge/rescue.py`), and a deterministic fallback reuses FastRule's own build
when the model still fails after being given it. Measured on the full
update/delete/complete pool (884 rows, 552 reaching `needs-target-check`): raw
model failure rate 0.4% (far below the ~40-60% three hand-picked adversarial
rows suggested), 94.4% → 94.7% after the fallback. Full unit suite green
(1655 passed). Not yet committed.

**The HH:MM:SS/ISO-datetime/bare-phrase line is FIXED too — 2026-09-15,
`llmjudge/experiments/RESULTS.md` cycle 19, and it was never
`decompose_validate`'s bug either.** `decompose_validate.run_objects`
already unconditionally re-resolves and overwrites `start_time`/`end_time`
on every intent that reaches it — the model's own guess was always
throwaway. The actual producer was `assistant/intent/parser.py::
_parse_response`, constructing the model's raw JSON straight into pydantic
without normalizing it first. Fixed with `_normalize_time_fields`: extract
the HH:MM prefix an ISO datetime or HH:MM:SS carries, drop anything
unparseable (a bare phrase, a relative duration like `"by an hour"`) to
`None` rather than crash the item. Measured on the full create_event/
update_event population (1,963 rows, ~54% of the eligible pool): 187 rows
(9.5%) would have hit this; 79.9% → 88.6% correct overall, 171/187 of the
recovered rows score fully correct. **Corrected same day**: the first
measurement pass scored `update_event`/`delete_event` rows by reading
`.title` (an attribute those intents don't have — they carry `.match_title`),
silently undercounting BOTH sides; the originally reported 73.6%→79.8%
(122/199 recovered) is retracted — see `llmjudge/experiments/RESULTS.md`
cycle 19 for the full account. Full unit suite green (1664 passed).
Committed (`b0cc371`, `a46fed1`).

**Empty create_event title is the one line still unfixed** from the
original 2026-09-10 filing — smallest count (2/30) of the three, not yet
traced.

## A phantom "Reminder" event — TRACED, and it's a design decision, not a bug fix (2026-09-15)

    "book flu shot new year's eve at 9:15, notify me 15 minutes before"

Traced stage by stage, same method as cycles 18/19. The full mechanism,
confirmed:

    after segment:              item_1 "book flu shot" (time="…9:15")
                                 item_2 "notify me" (time="today 15 minutes before")
    after decompose_validate:   item_1.slots: date/start_time resolved, NO reminder_minutes
                                 item_2.slots: reminder_minutes=15 (correctly resolved!)
    after fastrule:             item_1 builds fine; item_2 -> action=None (no title, no route)
    final (model rescues item_2): item_1 "flu shot", reminder_minutes STILL None
                                 item_2 becomes a fabricated "Notification"/"Reminder"
                                 event, flagged unsupported_field (a made-up start_time) —
                                 or, on a different sample, loops via ungrounded_subject
                                 and the fabricated event gets an `r1_` id instead. Which
                                 one happens varies with the model's own sampling; the root
                                 cause is upstream of both.

**This is not a bug in any one stage — `decompose_validate` computes
`reminder_minutes` correctly on `item_2`; the problem is nothing ever
transfers it onto `item_1`, the event it is actually about.** `item_2` has
no title, no action, and nothing to build on its own, so whatever handles it
downstream (FastRule's Defer path, then the model) has no honest option
except inventing something — the reminder value is real, computed
correctly, and stranded on an item nothing knows how to attach to its
neighbor.

**Why this is filed as a decision, not fixed outright**: segmentation
DELIBERATELY produced two items here — that is what its "STRUCTURE" gate is
for when a command's words describe more than one component. Fixing this
means either (a) segmentation should recognize a bare lead-time clause
("notify me N minutes before") as a modifier of the PRECEDING item rather
than a second ask, or (b) `decompose_validate` gets a new cross-item merge
step that folds a reminder-only item's `reminder_minutes` onto its
predecessor and drops the orphan. (a) is squarely a segmentation STRUCTURE
change, which the 2026-09-12 ruling reserves for Gil's say-so
(`STATUS.md`). (b) touches how many items reach FastRule, which is the same
category of call — decompose_validate's own contract says "it never
splits; segmentation already decided the boundaries," and merging two of
segmentation's items back into one sits right against that line. Recorded
here rather than implemented, per the standing rule to read every proposal
against *"I don't really want to make structural changes if I don't have
to"* and to route exactly this kind of call to Gil rather than decide it
solo.

**If Gil rules in favor of a fix**: search the fastrule_7200 train split for
more real rows shaped like this ("notify me"/"remind me"/"alert me" ...
"before", combined with another ask) to see how common the pattern is
before choosing (a) or (b) — one repro is not enough to size the fix.

## Empty create_event title — CONCLUDED, not a bug (2026-09-15)

Found real reproducing rows before deciding anything, same method as cycles
18/19: scanned 500 create_event train rows, one model call each. **Exactly
1 hit (0.2%)** — consistent with the original 2026-09-10 filing's 2/~600
(≈0.3%), so the rate itself isn't in question, only whether it's fixable.

    "i owe Blake a conversation, let's do on the 15th"

FastRule's deterministic rule parser found NO route at all here (`skip`,
`had_partial: False`) — this phrasing has no verb+object shape any pattern
recognizes. The model, asked cold, ALSO produced no usable title. Both
readers independently found nothing, which is the tell: unlike the two
lines fixed this session, there is no known-correct answer sitting
unused anywhere in the pipeline to recover — `decompose_validate` never
re-derives a title the way it re-derives `start_time`/`end_time`, so there
is nothing to fall back to.

**Verdict: this is not a bug to fix, at this frequency, with this evidence.**
Inventing a title ("conversation with Blake"?) would be exactly the kind of
invention this project's architecture exists to refuse. Today's "I couldn't
read this part" is honest, if generic. Not pursuing a special-cased message
for a 0.2% edge case with no derivable answer — the cost of the abstraction
would exceed the value of the fix.

## A venue name after a comma still splits into a second event (2026-09-15)

Surfaced verifying the period-clock fix above, on the SAME real utterance —
fixing the clock reading exposed this as the remaining half of what Gil
saw, exactly as CLAUDE.md's own lesson warns ("fixing a stage exposes the
next one").

    "Movie at Lincoln Square tomorrow, AMC, 11.15 AM tomorrow"

now correctly resolves 11:15 (was 15:00) — but still becomes TWO events:
"Movie at Lincoln Square" and "AMC", because segmentation splits at the
comma before "AMC". One event, spoken with a venue name set off by commas
as an aside, reads as two asks.

**Where this lives**: `assistant/intent/coordination.py`'s `ASK_JOINER_RE`
has a bare `[;,]` fallback — ANY comma counts as a possible ask-joiner,
independent of the NP-vs-clause-coordination check this same module
already does properly for "and" (spaCy dependency parse: a VERB conjunct is
a second ask, a NOUN/PROPN conjunct is a longer noun phrase, per this
module's own docstring). The comma path does not get that check at all.
The module's own comment says this is a KNOWN, deliberate trade-off ("A
comma inside a single ask over-counts, which is the safe direction... the
downstream consumer prefers to defer") — meaning today's design expects
FastRule's compound gate to catch an over-split comma and defer rather than
build two objects, and evidently doesn't, at least not for this shape.

**Not investigated further this session** — this is a candidate STRUCTURE
change (how commas are read for coordination), squarely inside the
segmentation-adjacent freeze, and deserves its own trace (does
`_parse_covers_the_compound` see this case and fail to catch it, or does it
never get asked) before anyone decides whether extending the NP/clause
check to commas is an implementation fix or a structure change. Same method
next time: find more real rows shaped like "X [location/name set off by
commas], time" before touching anything.

## Deferred — a structural convolution sweep over the engine (queued 2026-09-15)

Gil asked for a pass over `assistant/engine/`'s seven areas (orchestrator +
shared infra, ingest, segmentation, decompose_validate, fastrule, llmjudge,
label) specifically for STRUCTURAL convolution — not correctness bugs, but
places where the code's actual behavior has drifted from what its own
comments/docstrings claim, fields/functions that exist but nothing reads or
writes, a stage reaching into another's internals outside the documented
Item/Defer boundary, or logic duplicated where it should be shared. Cycle
18/19's own findings are the calibration example: `Defer.partial` existed,
was documented ("what WAS read, so LLMJudge starts warm"), and was never
wired end to end; `fastrule/stage.py` had a comment describing behavior the
code next to it did not implement.

**Deferred, not abandoned** — a 7-finder-plus-verifier workflow was launched
and then stopped immediately (`wf_d0b846f7-7a5`, no findings produced) because
weekly session quota was at 8% remaining at the time
(`claude-session.py --advise`: "one lane only — finish what's in flight,
don't start a wide batch"). Re-run once quota resets. The workflow script
that was about to run is banked at
`.claude/.../workflows/scripts/engine-structure-review-wf_d0b846f7-7a5.js`
(session-local path, not in the repo) — re-invoke with that `scriptPath`
rather than re-authoring it from scratch.

## iPad view renders like the iPhone view — DEFERRED, not investigated (queued 2026-09-15)

Gil, reported verbally, not yet reproduced or traced: the iPad layout looks
like the iPhone layout rather than using the extra screen — sounds like a
missing size-class / `UIUserInterfaceIdiom.pad` adaptation somewhere in
`MACalendar-iOS/`, but that is a guess, not a finding; nobody has opened it
on an iPad or the iPad simulator yet to confirm which views are affected.
Belongs to the app stream (`../MACalendar-app` worktree, `app-features`
branch) when picked up, not this checkout. Whoever starts this: the iOS
simulator's own tap-automation isn't reliable for this project, so plan on a
real device or manual simulator inspection rather than scripting it.

## A queued command's "tomorrow" means the wrong day — DECISION NEEDED (2026-09-10)

Found while making the offline queue behave. Not a bug with an obvious fix: a
question about what the speaker meant, which is Gil's to answer.

`decompose_validate.resolve_values(state, anchor=None)` falls back to
`dt.date.today()`, and `run()` passes no anchor. So a relative date resolves
against **when the command was FLUSHED**, not when it was spoken:

    spoken Monday, phone in a tunnel until Thursday
    "book gym tomorrow"   ->  books FRIDAY

Both queues have this. The phone's `LocalStore` holds commands that never
reached the Mac; the server's `pending` table holds commands that arrived while
ollama was down. Either can span a day boundary.

**Three readings, and they disagree about a real case:**

1. **Anchor on when it was SPOKEN.** Truest to intent — they meant Tuesday. But
   by Thursday that date is in the past, so `past_date_bump` fires and moves it
   somewhere else anyway; we would have traded one wrong day for another.
2. **Anchor on the flush (today's behaviour).** Never books the past, always
   books a day the speaker did not mean.
3. **Announce it.** This project's own idiom for exactly this shape — *"the
   rounding is announced in the reply rather than done quietly"*, and the same
   rule that makes a recurrence round out loud. The command runs, and the reply
   says the relative date was read against today because it was queued for N
   days.

I lean 3, and it needs no new semantics — but it is a product decision about
what the user is told, so it is filed rather than chosen.

**Reproduce:** queue a row with a `ts` a few days old and a relative date word,
then run `retry_pending_once`. `tests/unit/test_offline_queue_scenarios.py` has
the harness.

## A bare-imperative multi-object task silently drops every object but the first — FIXED (2026-09-17)

**Fixed.** `_dobj_conjunct_title` (`rule_parser.py`, next to `_extract_title`)
walks the coordination chain from the root verb's direct object — spaCy
attaches a coordinated object's conjunct EITHER to the object noun ("buy
notes, APPLES, and PAPER") or to the root verb directly ("call the dentist
and the VET"), both real outputs, so both are walked — and slices the
ORIGINAL text from the first object to the last, keeping the speaker's own
commas and "and" rather than rebuilding them. One guard: a `prep` child of
the root verb sitting between the dobj and a candidate conjunct means the
candidate belongs to THAT prepositional phrase's own coordination ("buy milk
FROM THE STORE and the MARKET" — market pairs with store, not milk), found
by exactly that case over-including "from the store and the market" before
the guard was added. Verified live via `run_transcript` on all three
examples below (now keep every object); 6 new cases in
`test_todo_item_splitting.py`; zero change on the FastRule 7,200-row board,
both halves, output byte-identical before/after (this board's own TITLE
QUALITY metric only flags empty/generic titles, not missing coordinated
objects, so an unchanged score here is the expected confirmation of no
regression, not evidence the board captured the fix).

**A related tension, found but NOT resolved**: `_todo_titles_from_text`/
`list_split.split_items` — the mechanism `_TODO_LEAD`-prefixed commands use
("remind me to buy chicken and rice" → TWO tasks, tested and intentional,
`test_the_reported_command_makes_two_tasks`) — still SPLITS a shared-verb
bare object list into multiple tasks, the opposite of DEVQA's Q14 reversal
(a bare "buy chicken and rice" with NO lead-in now correctly stays ONE task
after this fix). So the same shape currently resolves two different ways
depending only on whether a framing phrase like "remind me to" precedes it
— not touched here, since reconciling it means either changing `split_items`
tested, intentional multi-task behavior (a bigger, riskier change touching
the FastRule corpus's own gold expectations for that shape) or accepting
the inconsistency as a real product-level question for a ruling, the same
way Q14 and `wrapper-phrase` got one. Whoever picks this up: get a ruling
first.

Found while testing whether `decompose_validate` handles a multi-object
segmentation item correctly, after DEVQA.md's Q14 reversal (same date,
above) — it doesn't get the chance to. Confirmed live via
`assistant.engine.run_transcript`:

    "buy eight sticky notes, apples, and printer paper"
       -> saved as "buy sticky notes ×8"        (apples, printer paper GONE)
    "buy shampoo and apples"
       -> saved as "buy shampoo"                (apples GONE)
    "pick up envelopes and sellotape from the stationers"
       -> saved as "pick up envelopes"          (sellotape GONE)

**Root cause, traced to the exact function**: `assistant/intent/
rule_parser.py::_extract_title` (lines 1250-1261). For a bare imperative
with no lead-in phrase ("buy X and Y", not "remind me to buy X and Y"),
`_TODO_LEAD` (lines 1189-1198) doesn't match, so the CORRECT multi-item
splitter (`_todo_titles_from_text` -> `list_split.split_items`, already
capable of handling this — verified directly: `"I want to buy shampoo and
apples"` -> `['buy shampoo', 'buy apples']`, correct) never runs. Code
falls to `_extract_title`'s fallback, which walks spaCy `noun_chunks` and
returns only the FIRST chunk whose `root.dep_ == "dobj"` — "apples" is a
SEPARATE chunk with `dep_="conj"`, never looked at. This one truncated
title then reaches `CreateTodoAction` via FastRule's instant fast-track
(`fastrule/fast_track.py::fast_propose`, confidence 0.95 >= threshold)
before segmentation or `decompose_validate` ever run — confirmed via trace,
only "Rule parser Confident (0.95) — instant" then "execute". The "×8" on
the sticky-notes case is `quantity.split_quantity` correctly parsing the
ALREADY-TRUNCATED title; `quantity.py` is not the bug.

**Long-standing, not introduced by today's session** — `_extract_title`/
`_TODO_LEAD` predate the 2026-09-10 fast-track restructure that made this
path instantly committable without a second look. `tests/unit/
test_todo_item_splitting.py` already covers this exact class of bug, but
every multi-object case in it is prefixed with a lead-in phrase ("I want
to", "I need to", "remind me to", "add a task to") — the bare-imperative
form is the untested gap.

**Why it matters now, more than it looked like it did before today**: DEVQA
Q14 reversal (above) makes "buy shampoo and apples"-shaped bare imperatives
the OFFICIALLY correct, one-item segmentation behavior going forward, not
just the `np_decoy` family's quiet exception — and this is an extremely
common, natural way to give a real shopping-list voice command with no
lead-in phrase at all. This bug has likely been silently losing items on
real usage all along; it just had no segmentation-level gold checking the
FULL downstream title to surface it.

**Not fixed this session** — traced precisely, not touched, per standing
guidance to test and note rather than bundle an unrelated stage's fix into
the same change. Candidate fix directions for whoever picks this up: either
widen `_TODO_LEAD` to also match on bare-imperative + NP-coordination (so
`_todo_titles_from_text` fires without needing a lead-in), or make
`_extract_title`'s fallback itself NP-coordination-aware (collect every
`dobj`-or-sibling-`conj` chunk, not just the first `dobj`). Either needs the
same test-and-measure discipline as everything else this session — a
dedicated bare-imperative test class added to `test_todo_item_splitting.py`
first, then the fix, then the whole FastRule dataset re-run to confirm no
regression on the 7,200-row corpus.

## `wrapper-phrase` gold contradicts its own SPEC.md example — NOT FIXED, filed (2026-09-16)

Found while pushing FastSeg v1's exact-row further (see
`assistant/engine/segmentation/ARCHITECTURE.md` §0b for the full session).
`SPEC.md`'s own `wrapper-phrase` trap row uses **"add buy milk and buy bread
to my list"** as its canonical MUST-NOT-SPLIT example — "one verb + one
destination over both" — and `DEVQA.md`'s 2026-09-16 Q14 entry explicitly
says this exact sentence was "already correct… already never split." The
actual gold row (`ns-0049` in `nosplit_traps.jsonl`) splits it into two
items, and two sibling rows in the same `wrapper-phrase-to-my-list` family
(`ns-0050`, `ns-0052`) do too.

This is the same SHAPE as the Q14 conflict (a documented ruling the dataset
doesn't actually match) — it just wasn't caught by Q14's own fix, because
`has_clause_coordination("add buy milk and buy bread to my list")` is TRUE
here (two real "buy" VERB conjuncts, not a bare coordinated noun list),
which correctly excluded these three rows from Q14's filter but says
nothing about which reading is actually intended: wrapper-phrase's
documented rule, or the row's own gold.

**Not fixed** — this needs the same kind of explicit ruling Q14 got (see
DEVQA.md), not a unilateral code or dataset change either way. Whoever picks
this up: get a ruling first, then either (a) fix the 3 gold rows to match
SPEC.md's documented rule (merge to one item each), or (b) reverse
wrapper-phrase's own SPEC.md row and DEVQA.md's Q14 annotation to match the
gold that's actually there. FastSeg v1's code should not change either way
— like Q14, this is a labelling question, not an implementation one.

## A todo's relative due-date silently falls back to today for some phrasings — NOT FIXED, filed (2026-09-17)

Found while verifying claims for the new "how to talk to me" tips (below)
against the live engine, before writing them down — not chased further,
since it's unrelated to that task.

    "renew the passport in two weeks"   -> due_date SILENTLY = today
    "renew the passport the 15th"       -> due_date SILENTLY = today
    "renew the passport ON the 15th"    -> due_date = the 15th, correct
    "call mom next tuesday"             -> due_date = next tuesday, correct

No error, no flag — the todo is just created with today's date, the same
outcome as if no date had been said at all. `"on the 15th"` works;
`"the 15th"` alone and `"in two weeks"` do not, from a very small,
unsystematic sample (3 phrasings tried, not a real audit). Worth someone
tracing `_fill_slots`'s `create_todo` branch's `temporal.get("date")` path
(`rule_parser.py`) against a proper set of relative-date phrasings before
trusting due dates on tasks generally.

## The bare-ordinal due date is FIXED; two defects found beside it are NOT (2026-09-17)

The filed defect above (*"a todo's relative due-date silently falls back to
today for some phrasings"*) is **half fixed**. `"the 15th"` / `"the 30th"` now
resolve — `assistant/intent/rule_parser.py`, `_BARE_ORDINAL_DATE` +
`_ordinal_to_date`, measured in `assistant/engine/fastrule/experiments/
RESULTS.md` cycle 20 (handle-rate 68.2% → 70.4% on the FastRule 7,200 train
half's 3,200 atomic rows). **`"in two weeks"` and `"by friday"` are NOT fixed**
and are the next cycle, blocked on the ruling below.

**RULED AND SHIPPED, same day (2026-09-17).** Gil chose **ask instead of
guessing**, so the range is read and then OFFERED through the existing
`confirm_create` gate (DEVQA Q9) with the chosen day named — from the fast
parse, with no model call. An update or delete with a range date does not
execute at all (`range-date-target`, REFUSAL), because acting on a day the
speaker never said is the destructive guess the project already rules out.
`"in two weeks"` turned out not to be a range problem at all but a duration,
and the recogniser reads those badly (`"in a week"` → TOMORROW), so they are
arithmetic. Measured in `fastrule/experiments/RESULTS.md` cycle 21: handle-rate
70.4% → **72.9%** on the FastRule train half's 3,200 atomic rows, DESTRUCTIVE
errors **33 → 28**, harm flat at 170. The paragraph below is the question as it
stood before the ruling, kept because it records what was decided and why.

**The question that was asked (now answered):**

**RULING NEEDED — what date does a RANGE phrase mean as an item's own date?**
`_extract_temporal` handles the timex types `datetime`, `date`, `time` and
`timerange` and has no **`daterange`** branch, so the recogniser's answer for
`"next week"` (start 2026-09-21, end 2026-09-28), `"this weekend"`, `"in two
weeks"`, `"next month"` and `"by friday"` is thrown away and the date is
silently dropped. 605 rows of the FastRule train half (12.6%) are affected;
263 are one-off atomic writes, a **+6.3 pt** handle-rate ceiling.

The blocker is not the code, it is that `"book yoga class next week"` has no
single right answer and the FastRule board *deliberately* excludes these rows
from its date metric for exactly that reason (`_phrase_to_date` returns None,
commented "no single right answer"). Committing one means picking a
convention. **Recommended: the soonest day in the named range** (the
recogniser's `start` bound) — consistent with the two rulings the project
already has, that a weekly series starts on the soonest weekday the sentence
names and that "until the end of September" is inclusive. `"by friday"` is the
exception and wants the `end` bound, since it names a deadline rather than a
span. Not started either way.

Two further shapes, each needing its own handling and NOT covered by that
ruling: the 50 boundary rows where the range is a recurrence bound
(`"every monday until the end of the month"` → `date_phrase_2` +
`end_inclusive`, 28 inclusive / 22 exclusive in the train half, governed by the
existing until/through ruling) and the 70 query rows, where a range is the
ANSWER and not a field (`"what do I have this week"`).

## A coordinated-verb task extracts NO title at all — NOT FIXED, filed (2026-09-17)

Found while writing the bare-ordinal tests, when a test row turned out to carry
a second, independent defect. Confirmed to be unrelated to dates — it fails
identically with a date, without one, and with the date removed entirely:

    "wash and fold the laundry the 30th"   -> missing_slots=['titles'], NO intent
    "wash and fold the laundry tomorrow"   -> missing_slots=['titles'], NO intent
    "wash and fold the laundry"            -> missing_slots=['titles'], NO intent
    "wash the laundry the 30th"            -> create_todo 'wash laundry'  CORRECT

A bare imperative with **two coordinated verbs over one object** extracts no
title, so the row carries `create_todo` with no `titles` and produces no intent
at all — it defers to the deep track rather than being wrong, so it costs
latency and accuracy rather than data. Same family as the bare-imperative
multi-object defect filed above (`_extract_title` walking `noun_chunks` and
taking the first `dobj`), and it should probably be picked up with it, not
separately.

## The date text leaks into the title in the lead-in + and-split branch — NOT FIXED, filed (2026-09-17)

Same session. With a lead-in phrase AND a coordinating "and", the todo-title
path splits on the "and" and carries the date words into the second title,
although the date itself resolves correctly:

    "remind me to wash and fold the laundry the 30th"
       -> titles ['wash', 'fold the laundry the 30th']   due_date 2026-09-30 (right)

`_todo_titles_from_text` receives `temporal_spans` and the blocked span IS
supplied by the new fallback (the non-split path proves it: `"wash the laundry
the 30th"` → `'wash laundry'`, clean), so the spans are being ignored or
recomputed somewhere inside the split branch. **Pre-existing** — the title text
was equally wrong before this cycle, which only added the date beside it. Not
touched, per the standing rule against bundling an unrelated fix into a
measured change.

## Order of play (2026-09-18) — `DOCUMENTATION/REAL_SPEECH_PLAN.md`

The plan for the next stretch of engine work, written for whichever session
picks it up. Phase 1 (real-usage board) → Phase 2 (unknown-word gate) →
Phase 3 (latency: instrument, then cut) → Phase 4 gated on Gil. Rows for each
phase go in this table as they start; the plan is the spec, this file is the
tracker. Do not start a parallel list.

## "by 30 minutes" — the RELATIVE duration — NOT FIXED, filed (2026-09-18)

Found while fixing the absolute form Gil reported. `"shorten the meeting to be
15 minutes"` now works: the new end is `start + 15 min`, and the rule parser
knows the start because the speaker said it.

`"shorten the meeting BY 30 minutes"` cannot be answered here. It needs the
event's CURRENT end, which `rule_parser` never loads — it builds an intent, it
does not read the calendar. So the arithmetic belongs either in
`UpdateEventAction.execute` (which has the row) or in a new optional intent
field carrying the delta.

The same shape is already on record from the other direction: STATUS.md's
malformed-value list has the model returning `{'new_end_time': 'by an hour'}`
and `{'new_end_time': '20 minutes'}`, which `parser._normalize_time_fields`
now drops rather than crashing on. So BOTH tracks currently discard a relative
duration; the deep track merely fails more quietly.

Whoever picks this up: decide where it lives before writing it, since an
optional intent field is a contract question and the action layer is not.

## NO WAY TO SAY "THAT ONE IS NOT RECURRING" — NOT FIXED, filed 2026-09-18

Gil, from his phone, immediately after a misheard "every" booked a weekly
series (fixed in 668660a — the CAUSE is gone, this is the CURE that is still
missing):

    "For the event tomorrow, it is not reoccurring, it's only tomorrow,
     please fix, execute."

    Rule parser        skip: no action matched  -> deep track
    Split into commands  2 items: "For the event tomorrow" ·
                         "it is not reoccurring, it's only , pleas"
    Built the objects    0 of 2 converted; 2 to the model
                         ...still working at 15.3s

**It is not a parse bug, it is a missing capability.** `UpdateEventIntent`
carries `match_title`, `match_date`, `match_start_time`, `new_title`,
`new_date`, `new_start_time`, `new_end_time`, `new_location`,
`new_description` — and NOTHING for recurrence. The intent cannot express
"stop repeating", so no amount of parsing would help.

**This is an intent-contract change and therefore Gil's call**, the same
category as the relative-duration row above ("an optional intent field is a
contract question and the action layer is not").

The shape, if approved:

- `new_recurrence: str | None` on `UpdateEventIntent`, where `""` CLEARS and a
  cadence sets. Empty-string-clears rather than None-clears because None
  already means "not mentioned" for every other `new_*` field on this intent,
  and overloading it would make "don't touch the recurrence" unsayable.
- Route the phrasings: "it is not recurring", "it's only tomorrow", "just
  once", "make it a one-off", "stop repeating", "not every week". Note the
  speaker says "reoccurring" as often as "recurring" — both, plus the
  vocabulary path for the mishearings.
- `UpdateEventAction.execute` then has to decide what CLEARING means for a
  series that has already expanded into rows: delete the future instances and
  keep the named one, or keep all and stop generating. That is the real
  question in this row, not the parsing.

Until it exists, the only way out of a wrongly-created series is the Mac GUI
or the phone's event editor.

## CONTRACT CHANGE — decompose_validate may MULTIPLY an item, never RE-CUT one

**Approved by Gil, 2026-09-18.** A DESIGN change to a frozen contract, filed
here rather than slipped into a fix, per CLAUDE.md.

`decompose_validate/ARCHITECTURE.md` says today:

> **decompose RESOLVES. validate CHECKS. Neither one SPLITS.**
> Splitting is segmentation's job and asking twice is how items get double-cut.

Gil: *"the segmentation is just splitting it, but sometimes we also need to do
more splits... in parallel to the recurrence... split first, then the
recurrence, then the validate."* The reason it holds up: **some splits cannot
be decided on words alone — they need resolved values.** Whether "at 9 and
2:30" is two times or one range is a question about VALUES, and deciding it
before resolution is deciding it blind. Same shape as Q16's "never": a rule
stated absolutely because it was written against one failure mode.

**THE RULE THAT KEEPS THE OLD BUG DEAD.** The stage may MULTIPLY an item; it
may never RE-CUT one:

    MULTIPLY   same ask, several occurrences — a recurrence fanning into
               instances, one ask with two clock times. Every product has
               the SAME TITLE.
    RE-CUT     different asks — "buy milk and call mom". Segmentation's,
               permanently.

Double-cutting is always a re-cut and never a multiply, so this preserves
exactly what the original prohibition protected. It is CHECKABLE rather than a
matter of judgement, and it ships with its guard on day one: **a fan-out whose
products have different titles FAILS THE BUILD.** Without that test this
becomes the double-cut bug again in six months.

So the order inside the stage becomes one new step, not two — split and
recurrence are the same operation under this framing:

    resolve  ->  fan out  ->  validate

validate still runs last and still checks the fanned-out items against X1.

**WHAT IT COSTS, and none of it is optional** (the panel procedure in
CLAUDE.md): bump `BRAIN_VERSION`, update `CHAINS` in `assistant/trace.py`, the
HUD render (`thinking_panel.py` + any new stage icon), the iOS `ThinkingView`,
and the explorer diagram. `test_panel_agreement.py` goes red naming what is
missing, and `test_engine_contracts.py` pins the I/O contract being changed.

**NOT STARTED.** Sequenced after the routing fix and the command-frame repair,
which are small and measurable on a board that already exists; this one needs
its own run.

## A TRAILING day is not distributed; a LEADING one is — NOT FIXED, filed 2026-09-18

`fastseg.assign_times` fills each ask's `time` from a day slot and a clock
slot. A day at the FRONT fills the day slot for every ask; a day at the END
fills it only for the ask it sits in, and the earlier asks are floored to
today. Measured through the real pipeline:

    "book the dentist at 3pm and the gym at 5pm friday"
        dentist  time='today at 3pm'    date=2026-09-09   <- WRONG
        gym      time='friday at 5pm'   date=2026-09-11
    "friday book the dentist at 3pm and the gym at 5pm"
        dentist  time='friday at 3pm'   date=2026-09-11   correct
        gym      time='friday at 5pm'   date=2026-09-11

**Gil ruled on the answer (2026-09-18, DEVQA Q16 amendment): both are on
Friday.** So this is now an implementation fix against a settled ruling, which
is allowed under the 2026-09-12 narrowing — but it is in the most-measured
component in the project, so it needs FastSeg's own board (exact-row 74.6%
train / 73.6% sealed) before and after, not just a spot check.

The shape of the fix: a trailing DAY should fill the day slot of an earlier
ask that has a CLOCK but no day of its own. `_SLOT_ORDER = {"day": 0,
"clock": 1}` already exists, so the slot concept is there — what is missing is
distributing the day slot backwards. Do NOT distribute the clock: two asks
with their own clocks keep them, which is what makes this different from the
whole-reference sharing `_scope_trailing_date` governs.

Beside it, and separate: a FRONTED marked deadline is not extracted into
`time` at all — `"by friday file the taxes and call Jordan"` leaves a task
titled `'call Jordan by friday'` and both dates floored to today.

## POSITION INVARIANCE — MEASURED AND FOUR FIXES LANDED, 2026-09-18

Gil, 2026-09-18: *"a very important part of the project is to make sure that
we're invariant to where the time / title are located in the prompt."*

New cross-stage instrument: `scripts/invariance_board.py`, metric defined in
`dataset/METRICS.md` Level 4b, first run in
`DOCUMENTATION/experiments/invariance/RESULTS.md`. It exists because **every
row of the FastRule 7,200 set puts the time at the END**, so every number that
board has printed is an end-position measurement and none of them could see
this.

First run, FastRule 7,200 train half, 1,548 comparable groups — **percentage
of groups whose variants DISAGREE**:

    segmentation         16.0%     <- the owner; loses the word partition 1 row in 6
    decompose_validate    9.1%     <- inherits only, adds none
    fastrule (stage)      7.9%     <- inherits only, adds none
    front door           68.7%     <- a separate problem

Invariance degrades UP the chain (16.0 -> 9.1 -> 7.9), which is evidence the
per-item design in `decompose_validate` is holding: it cannot be adding
position-dependence if there is less of it downstream. **Segmentation is the
owner and is where a fix belongs**; the front door is a second, larger problem
because it redoes both jobs on raw text.

**FOUR FIXES LANDED** (58d6794, 964e093, 15b9229, 9f7d44a) — front door
68.7% → 50.3%, segmentation 16.0% → 13.8%, dv 9.1% → 6.3%, fastrule 7.9% →
4.8%, and the end→front correctness gap 6.0 pt → 1.7 pt. Run 2 and what
produced each number are in `DOCUMENTATION/experiments/invariance/RESULTS.md`.
The remaining front-door 50.3% is mostly `_ROUTE_OVERRIDES`, all 16 of which
are `^`-anchored on RAW text — measured as 55.4% of divergent groups but
mostly BENIGN (91.5% keep the same action and move only the title, which the
title fixes now handle). **The original framing below is kept for the history.**

**WAS: NOT STARTED — Gil is deciding the direction** (2026-09-18: *"don't change
the system. We're just testing the system for this invariant quality... then
we can decide how we want to move forward"*). Three candidates, none begun:

- fix segmentation's partition (implementation, allowed under the 2026-09-12
  narrowing) — targets the 16.0%, and should not move the front door at all
- normalise the time to the end inside the front door, the way `Item.spoken()`
  already does for the deep track (implementation, one stage) — targets 68.7%
- have the front door consume segmentation's items instead of raw text — a
  CHAIN-SHAPE change, Gil's call, not to be slipped in under a defect fix

Two defects found beside it and also unfixed: a leading time phrase FOLLOWED
BY A COMMA loses the date entirely (`"the 30th, wash and fold the laundry"` ->
`due_date=None`, while the same words without the comma resolve), and 36-38%
of rows are *consistently* wrong across every position — an accuracy problem
this board deliberately counts in its own column rather than confusing with a
position one.

**TITLE AXIS — PROBED AND THE FRONT-DOOR LEAK FIXED, 2026-09-19.** The
position board above could not see a title's CONTENT changing a value. Probed
on decompose_validate (1,477 train time phrases × 115 titles = 169,855 pairs):
the time fields moved in **0 undesigned pairs** — the stage is title-invariant
bar its three written conventions (`decompose_validate/ARCHITECTURE.md`,
"Invariance"). The leak was the FRONT DOOR: a title word beat the stated clock
or day in 4 of 9 live probe commands. Three precedence rules landed in
`rule_parser._extract_temporal`, each boarded alone (`46506f3`, `ec7849c`,
`0c16b83`; `fastrule/experiments/RESULTS.md` cycle 24): a daypart window
yields to a stated clock (and directly after a clock is its meridiem), a
series bound needs its date adjacent to the keyword, and the date carrying the
clock outranks a bare date. Product-shape board flat on every headline
(3,200 atomic train rows), 9 rows gained a right clock, 0 worse; live probe
4/9 wrong → 0/9.

Two candidates filed, not fixed, both needing a word from Gil:

- **The two tracks disagree on the bare hour** — "at 7" is 19:00 on the front
  door and 07:00 in `decompose_validate` (its conventions table: 1–6 PM, 7–8
  PM only with evening words). Same sentence, different answer by path.
  **DEVQA Q28 — ANSWERED 2026-09-20 and BUILT**: a genuine bare 7 or 8 is
  asked about when the client can render a prompt, and otherwise resolves PM
  on BOTH tracks with the reply saying so. `resolve._bare_hour` is aligned to
  the front door; `object_rules._rule_bare_hour_asks_first` and
  `fast_track`'s `ask_first` do the asking.
- **`resolve_quantity` counts any digit in a title** ("chapter 5 review" → a
  task of 5). Board-blind (the title banks carry no digit; board B grounds any
  digit in the words). Real pool: 0 identifier numbers, 1 address in 2,699
  rows — low frequency, so it waits.

## THE CHECKPOINT'S QUEUE — items 1–3 landed, 4–8 open, 2026-09-20

The plan written from the dev-100 checkpoint (run 22; `dataset/RESULTS.md`)
had eight items. Gil: *"ok work on these and try improve system."* Each
stage-internal item was boarded alone on its own stage, then the same 100
rows were read again (run 25: count-correct 74 → **83%**, deep path 62 →
72%, item F1 75.0 → 86.0, failures 26 → 17; run 26 adds the two tagger
rows below).

| # | item | status | measured |
|---|---|---|---|
| 1 | kind tagger: a new list / a list of things, a wake word, a yes/no question, "i want <thing>"; then "is …" without its time | **done** (`fastseg/kind.py`) | segmentation board byte-identical on 1,051; dev-100 rows |
| 2 | FastSeg hard seams: ". Also,", "; then", dash-and, ", (and) then" | **done** (`fastseg.py::_hard_seams`) | exact-row 90.1 → 90.3, under-split 16 → 14 |
| 3 | fast path: a noun is not a command; "remind me about/of/when" is an event; a title holding the joiner covers nothing; note/date name nothing | **done** (`rule_parser`, `fastrule`, `gatekeeper`) | product-shape board: 0 changed atomic objects; non-atomic half-executed 56 → 52, carve-out commits 337 → 307 |
| 3b | the converter's kind table: a review the verb routed to a create is a query | **done** (`build._ACTION_FOR`) | stage board (gold, 1,200) byte-identical |
| 4 | the judge's exhaustion path commits a subject-less object ("add this", the rescue's 'Grocery List Review'); block and ask instead; a REFUSAL is never re-committed | open — next | dev-100, 4 rows |
| 5 | the garbage-title metric is blind (0% while 'note', 'date', 'take out the trash. also' land); add the program-word, command-frame and dangling-joiner tests; rescore the archive | open | instrument |
| 6 | decompose_validate multiplies an under-split into junk ('send Bill Malinda'); multiply only over a bare noun list under one verb | open | dv boards, stage board's split line |
| 7 | ingest month/day misspellings ("Febuary"); "invite/schedule/book" as polite imperatives; always answer when the rescue builds nothing | open | vocab bench (thousands), stage board |
| 8 | RULINGS for Gil | **ANSWERED 2026-09-20** (DEVQA Q28, Q31–Q34): a MEAL names its own hour (09/13/19) and the board's premise moved with it; a NEW LIST is a General to-do named for its contents; a genuine bare 7 or 8 is ASKED about and otherwise reads PM on both tracks; the loop resumes; cycles run on the branch and never merge. **Still unruled:** the general untimed event (non-meal), and whether an offset or a recurrence on "remind me to <verb>" makes it an event | 5 of the remaining rows |

## LLMJUDGE — the next dataset and the stage's shape, PROPOSED 2026-09-22

`assistant/engine/llmjudge/PLAN.md` §7: the stage is at ceiling on its own
six planted defects (100.0% / 98.8% catch, both halves) and blind by
construction to the classes real speech fails on; Board D holds 400 rows.
Proposed: a delegated GENERATOR (gold by grammar, six voices, observed damage
operations, split by family, diversity counted) to ~5,000 commands / ~10,000
object cases; Board D to thousands; then four shape decisions boarded alone
(keep the judge deterministic; rescue self-consistency; a pairwise selector
at loop exhaustion; rescue drawn as its own trace step) and, §7.5, six
registered tests of where Llama 3.1 8B might be worth its latency — each a
coarse two-way question under a condition, with the fire rate and a latency
budget beside the pair, and the four refuted uses re-run as negative
controls. **RUNNING since 2026-09-22, evening** (Gil: *"automate this
process"*): the v2 set landed (`llmjudge/datasets/v2/`, 5,292 commands /
11,187 cases), `judge_board_v2` scores it, cycle 41 fixed the judge's
`not_an_ask` misroute (typed catch 92.2 → 97.5% train / 92.9 → 97.4% test)
and cycle 42 fixed the list-merge plant (99.5 / 98.6% on the same judge).
The seeded board mode landed the same evening (`68f39ab`; a same-code
double run differs on 0 rows) and the seeded 1,200-row baseline showed the
loop's real footprint: 3 rows in 1,200, with 108 of the 127 OFF-wrong rows
carrying no finding. Cycle 43 made the scorer follow Q38 (a refused generic
target is right) and cycle 44 closed the hole it exposed — the loop's model
round had handed back `delete_event "that one"` — on all three gates. Seeded
Board D: 91.2% either arm, 0 fixed / 0 broke, 2 disagreements. Next (PLAN.md
§7.2b): the H3 probe's answer on the 83 kind-disagreement rows, then §7.3's
decisions and §7.5's H1–H6, one change per board run, where the loss is —
the blind classes (kind 31%, operation 20% of the wrong rows). Registered, not started: a
list-of-three-events family so `coordinated_subject` has test-half rows.

## THE SOFTWARE LIST — 2026-09-22, evening

Gil asked what was left on the software side and ruled on it the same
evening. Done in `c2b23a6` and `9733efa`: the config writer's dict case
(the settings-dialog TODO), `labels.model_first` (built; the live config
runs the models in STACKED mode, measured best on his real titles — 71.6%
vs 67.9% rules-only on 81 real event titles, 88.4% vs 84.2% for the model
alone on 95 real to-dos; model-first reads 58.0% on the event titles and is
off pending his call), the impossible clock refused in decompose_validate,
Running/Gym folded into Fitness on open, the held-back chip on both panels
with one outcome registry (`trace.NON_OBJECT_OUTCOMES`), the phone
reinstalled. Left:

- **The explorer page, fully interactive and visual** (Gil: "it can't be
  fully textual"). In progress: recorded demos per stage generated by
  `scripts/gen_explorer_demos.py` the way the ingest walkthrough is, a
  run-it-through widget on the engine diagram, charts on the eval view.
- The stale explorer items from 2026-09-10 (the LLMJudge box's routes, the
  arrow tooltip, the commit box's labels) fold into that rework.
- `model_first` for events: Gil's call, with the 58.0% vs 71.6% reading.

## CYCLES 38–40 — Q42 and Q43 built, 2026-09-22

Q43 (a comma run needs a conjunction) and Q42 (a bare kind commits; a passed
clock means tomorrow; "9 10 am") are in, boarded one at a time —
`real_usage/RESULTS.md` runs 7–9, `dataset/RESULTS.md` cycles 38–40. Real
usage: generic-title 81.0 → 90.5% (19 of 21), corrected item count 64.3 →
73.3%. Left open by the same work:

- **Three corpora predate the passed-clock ruling.** A clock with no day,
  said after that clock, is gold "today" in the FastRule 7,200 (2 train
  rows seen), the verification pool's when-correct gold (1 dev-100 row) and
  whatever the segmentation generator emits. Relabel BY RULE — resolve
  each such row's clock against its own anchor, never by reading the sealed
  halves — and the three boards lose a known −1 each.
- **"tomorrow morning on tuesday" lands on Tuesday; "tomorrow on tuesday"
  on tomorrow.** The stated-day rule (cycle 36) does not see "tomorrow
  morning", which the recogniser reads as a datetime. Gil's own reading of
  the first is Tuesday (Q42), so both stand until a row says otherwise.
- **Field quality carries Q42's cost** (dev-100 91.9 → 88.4%, all in the
  simple tier): a committed bare 'event' scores against a gold that named
  something. The metric is honest; the ruling accepted the trade.

## CYCLE 35 — spoken clock forms, landed 2026-09-22; and the board that never replayed

Three readers (segmentation's phrase table, `resolve.py`, `rule_parser.py`)
learned "for 1 p.m.", "for 830", "at 1040", "at 910am", the sentence-final
dotted meridiem, and "this coming thursday" = the soonest Thursday. Real
usage, both replays fresh: generic-title right/acceptable 52.4 → 66.7% (11 →
14 of 21), corrected `start_time` 56.2 → 62.5% (n=16), `date` 76.5 → 82.4%.
Every stage board identical (the forms exist only in real speech). Found on
the way: the real-usage board had resumed a 2026-09-18 checkpoint on every
run since (CLAUDE.md has the rule); `real_usage/RESULTS.md` run 4 has the
corrected before/after. Open, for Gil:

- ~~Q38 vs Q41 on 'appointment', 'event' — and 'date'~~ — **RULED (Q42)
  and DONE, cycle 39:** a bare kind commits with its details and the hint;
  all three rows are events now; generic-title 90.5%, corrected count
  73.3%; dev-100 recall +5.3, field quality −3.1 (the trade, recorded). Q41 says bare 'meeting' with the right details is fine. Does that
  reach 'appointment'? And 'event', which is the program's own word but which
  Gil's own correction on id=118 accepted as the title? One ruling settles
  both rows; until then they are refusals, which is the conservative side.
- ~~A stated day loses to a weekday~~ — **DONE, cycle 36 (same day):** the
  stated day wins; real-usage generic-title 66.7 → 81.0% (17 of 21), dev-100
  75 → 76%. `real_usage/RESULTS.md` run 5.
- **Disfluent speech over-splits** (same interval): id=56 "…, in one second,
  one moment, one moment, bear with me, …" makes 3 items for 1; id=136 3 for
  2; id=219 "Movie at Lincoln Square tomorrow, AMC, 11.15 AM tomorrow" 1 for
  2. Corrected item count 80 → 60%. **Cycle 37 landed** (ingest's noise
  passes: interjections, hold-on chatter, a one-word swap; count 60 → 64.3%).
  Left behind: id=136's stray "can," and id=223's *"No, I said that."*
  retraction.
- ~~A comma list with no conjunction~~ — **RULED (Q43) and DONE, cycle 38:**
  a list needs an "and" or "or"; id=54 is one event again, generic-title
  back to 81.0%.

## THE CORRECTION FLOW RECORDS WHAT CHANGED — landed, 2026-09-22

`memory.set_feedback` and `feedback_for_record` annotate every stored
correction with `changed` and `reachable` per action
(`assistant/intent/correction.py`), and the real-usage board scores the
corrected tier per reachable field instead of per hand-marked row (15 of 16
rows scored, was 9). Open from the same work:

- **The review view could ask which fields were WRONG, not only what they
  should be.** Today reachability is inferred by rule (title words said,
  clock on the five-minute grid, a moved date is a change of plan). One tap
  per changed field — "misheard" vs "changed my mind" — would make the
  inference unnecessary and is the only way to score a typed title honestly.
  iOS `AssistantReviewView`, the same `/memory/<id>/feedback` body.

## BUILT 2026-09-28 (DEVQA Q66), was DEFERRED — an offline engine on the phone (Gil, 2026-09-24)

> **Built differently from the brief below**: Apple's on-device model reads
> offline, not a copy of the fast path (no iOS builds of spaCy's native
> stack exist); the protocol is `assistant/offline/PROTOCOL.md`. Kept for the
> reasoning. Open: the parity board is replaced by the agreement log
> (`GET /offline/agreement`), which needs real offline use to read.

Gil: *"mark when we finish working on the engine, to make an offline copy of
the engine that the phone can use, and a protocol so it works together
properly with the servers engine."* **Do not start this while the engine is
still changing** — the phone only gets new code on a reinstall, so a copy made
now goes stale within days and every divergence shows up as a visible
correction. Start it when the engine is declared finished.

What was established when he asked (2026-09-24), so the work starts informed:
- The engine is NOT model-free: on the 75 real commands 47 took the fast path
  (no model, 0.1 s) and 26 the deep path (Llama 3.1 8B on the Mac, p50 4.7 s,
  p95 46.9 s). A phone copy can only be the FAST path; the deep path stays the
  Mac's.
- The fast path is `rule_parser` (3,000+ lines on spaCy's parse), the date
  recogniser, ingest's cleanup and the gates. spaCy has no supported iOS build,
  so the first step is a spike: embed CPython (official on iOS since 3.13)
  and find out whether spaCy and its compiled deps build — or decide on a
  Swift port, knowing it is a second brain.
- **A parity board before anything ships:** the FastRule 7,200 set run on the
  phone copy and on the Mac, output required identical, rerun on every engine
  change that reaches the phone.
- **The protocol** (to design then): the phone commits a fast-path reading
  locally with a temporary id (the offline-edit machinery in `LocalStore`
  already remaps temporary ids), sends the command to the Mac when reachable,
  and the Mac's reading wins — identical → keep, different → replace and say
  so, deep-path-only → the phone shows it pending. Open questions: what a
  local reading may do before the Mac confirms (a reminder firing, a delete —
  deletes should probably never run locally), and versioning (the phone
  stamps its engine version; the Mac refuses to "confirm" across versions).
- Until then the phone already keeps every voice command made offline and
  replays it on reconnect (`PendingVoiceCommand`); the cheaper interim steps
  are measuring how often that queue is used and showing the queued command
  at once as "pending".

## TIPS ON THE PHONE — landed, 2026-09-22 (DEVQA Q41)

The Mac's five "How to Talk to Me" tips now reach iOS (`GET /tips`,
`TipsView.swift`), and the reply carries a `hint` key the phone draws once
per code above the mic (`bare_title`, `title_refused`) — `FEATURES.md` has
the entry. Two rows left open by the same work:

- **The Mac GUI does not draw the hint.** The engine sends it to every
  client; only `VoiceButton.swift` renders it. The Mac's reply rendering
  lives in `pipeline.py`'s answer path — a small card by the mic the same
  way, when the Mac is worth it.
- **A clock suffix gets a bare title past the gate.** Found by the
  five-sentence probe that answered cycle 35 (a probe, not a board): *"set an
  appointment for tomorrow morning on tuesday at 910am"* committed the title
  **'appointment at 910am'** on the deep path — `names_something` passes it
  because "at 910am" is a word it has never seen, while *"set an appointment
  for tomorrow at 4pm"* is refused and *"set a meeting … at 4pm"* commits
  'meeting' (Q41). The leak is the unparsed clock ("910am" with no colon)
  staying in the title, the same class dev-100's cycles 30–33 closed for
  parsed clocks. Real-usage row id=18. Not fixed here — a title-gate change
  is boarded on FastRule's own board first.

## "HOW IT WORKS" ABOVE THE TIPS — landed, 2026-09-24

Four one-line steps (split → event or to-do → series → check and ask) above a
revised five tips, both surfaces, from `assistant/tips.py` (`STEPS`, served as
`steps` by `GET /tips`). Every example was run through the engine with the
model shut out and with it on; `tests/unit/test_tips_examples.py` re-runs them
on every build. Four defects the verification turned up, none fixed here —
each is a stage's own work, boarded on that stage first:

- **FIXED ON THE FAST PATH 2026-09-24** ("Book yoga every Tuesday and Thursday at 6pm" → one weekly series on both days; tip 5 rewritten; the bare-noun deep form still needs the model). **A multi-weekday series is wrong every way it was tried.** "Book yoga every
  Tuesday and Thursday at 6pm" (fast path) makes ONE Thursday-only weekly
  series — "“two days a week” became weekly" — and loses the Tuesdays, although
  `recur_days` exists for exactly this (CLAUDE.md, "Recurring events"). "Yoga
  every Tuesday and Thursday at 6pm" (deep) makes two one-offs, the first on a
  MONDAY, with the model shut out, and a weekly series that ends a week later
  (2 instances) with it. "on tuesdays and thursdays" also makes one-offs. Tip 5
  tells the speaker to say one weekday per series until this is fixed, and
  `test_tip5_the_caveat_is_still_true` goes red the day it is.
- **FIXED 2026-09-24 (`3873dd5`, both parser doors refuse under the flag).** **`MACALENDAR_LLM_DISABLED` does not shut the rescue's door.** It stops
  `engine.llm.call_json`, but `llmjudge/rescue.py` parses through
  `IntentParser._call_ollama` directly, so a unit test or "model-free" board
  on a Mac with ollama up reaches the LIVE model (unseeded) on every FastRule
  deferral — measured: "Dentist on the 15th at 4" spent 14s in two ollama
  calls under the flag. `tests/conftest.py` says unit tests "must never reach
  a live model"; this one door makes that untrue whenever ollama is running,
  and a board that relied on the flag measured model-assisted rows.
- **NARROWED 2026-09-24** (`_bare_noun_event`: a bare noun with a day or clock commits on the fast path; FastRule RESULTS has both halves). **A bare leading noun defers to the model where a verb does not.** "Dentist
  on the 15th at 4", "Dentist in two weeks at 4", "Dentist tomorrow" and
  "Yoga every Tuesday at 6pm" all DEFER (and with the model shut out, "Sorry,
  I couldn't read this part: “Dentist”"), while the same sentences opening
  with "Book the …" commit on the fast path. The model gets them right, so
  the live answer is the same, several seconds later. FastRule's board.
- **FIXED 2026-09-24** (the rule read segmentation's date floor "today at 8am" as a spoken day; it reads the item's spoken source now). **Q42's passed-clock rule missed a case.** "dentist at 8am", said at 08:49,
  was booked for 08:00 TODAY — already past — on the deep path. Q42 rule 2
  says a clock with no day that has passed means tomorrow.

- **FIXED 2026-09-24 as a side effect of the bare-noun rule:** "yoga next week", "dentist next week" and "yoga next week at 6pm" are now read on the fast path and ASKED on the phone (Q22), where the model used to commit Monday 09:00.

Also noticed, smaller: with an empty scratch label model, "call mom" and "pay
rent" were tagged Groceries (the real fitted models were not in play, so this
may not reproduce live).

## THE LOOP-BACK'S MODEL ROUND — landed, 2026-09-20 (DEVQA Q30)

Gil: *"the whole point of the loop is that the llm sends a fix if relevant
as X1' to iterate on, otherwise commit … on the second iteration it will do
the same thing and there we would need a llm."* `rewrite_for_retry` is two
tiers: code (`failed_asks` / `expand_list`), then `rewrite_with_model` when
code has nothing new or the finding is `unsplit_subject` (one object whose
words still hold an ask seam; siblings from the same multiply go back with
it). The brief carries the transcript, the failed items' words, the finished
asks and every earlier attempt with the judge's complaint (the state's fix
ledger, rules `rewrite` / `rewrite_model`); the answer is a list of asks
joined by code as the ingest envelope; the shape rules in the prompt are the
parser's (verb first, one thing per line, to-do vs calendar framing, time
and the speaker's recurrence phrase at the end of their line). Guard on both
tiers, one-edit tolerance for transcript typos on words ≥ 6 letters, a
repeat guard against re-building a finished ask. dev-100 runs 23 and 24 vs
run 22: count-correct 74 → 76, deep 62 → 65, F1 75.0 → 75.7, failures 26 →
24 (`dataset/RESULTS.md`, the run-23/24 entry, nine model-round rows read).
Filed there: `_LIST_DEST` misses "groceries list" (plan item 1); the rescue
invents titles and list contents the loop cannot fix; a subject-less rewrite
still commits on exhaustion, and twice (plan item 4).

## A CALENDAR CREATE OVER A LIST OF THINGS — rewritten one clause per thing, 2026-09-20

Gil (DEVQA Q29): *"if the decompose_validate fails to split into three items
with same date, the deep engine should rewrite … 'on friday create an event
for dentist and on friday create an event for haircut and on friday create
an event for gym'."* Q14 stands at segmentation (one item); the count is
corrected by the judge. Landed: `coordination.noun_list` (three or more
things under one head; pairs, attendees, timed enumerations, verb lists and
headless lists excluded), `Atomicity` → `list-title` (STRUCTURE) so the
one-event reading never commits fast, LLMJudge `coordinated_subject` → X1'
one clause per thing (`rewrite.expand_list`), `test_engine_contracts`
records the second REWRITE finding. Boards: FastRule product-shape TRAIN
byte-identical; atomicity LAYER 0 rows change on B train 4,800 + A train
2,027; stage board 76 split rows unchanged — the shape is in neither corpus,
so the positive claim rests on eight probes and the tests (`fastrule/
experiments/RESULTS.md` cycle 26). Filed there: the deep path's "event for
dentist" title, a generator family for the shape, the start_time note noise.

## SEGMENTATION — second pass, the approved queue, 2026-09-20 (later)

Gil: *"ok do those."* The five items from the day's plan, each boarded
alone (`segmentation/experiments/RESULTS.md`, second 2026-09-20 entry):
the tagger's chore vocabulary and a grammar gate on the veto's second word
(exact-row 89.2% → 89.8%, tag 98.0% → 98.7%); one definition of content in
the scorer (NO-LOSS 34 → 19 items); **`old_seg` retired** — `retired/
segmentation-old-seg/`, tag `segmentation-old-seg`, the confirm-create
reader moved to `object_rules.py`, the stage switch gone; FastRule's own
splitter keeping a courtesy tail (15 rows now defer for the true reason);
and the under-split residue — a trailing subordinated command clause is an
ask (19 → 18), ten evidenced errand verbs join the routing table (18 → 16,
exact-row **90.1%**, the cut **98.4%**), which exposed and fixed the
router's object-verb hijack (FastRule harm **159 → 106**, cycle 25; the
rename gate then had to fire on the phrasing, handled 77.5% with renames
abstaining again). Sealed segmentation half, read once at the end: exact-row
79.7% → 80.5%, tag 93.6% → 94.2%, the cut unchanged. Still
filed: the shared-verb gold conflict, "schedule" as a calendar signal
inside a to-do title, "forget X, i'd rather Y", the "put X and Y on my
list" destination, an extend's missing duration field and the floor date
copied to `new_date`, lead-time tails as junk todos on the fast path, and
the fast path lowercasing every title (a name loses its capital).

## SEGMENTATION — implementation fixes landed, 2026-09-20

Gil: *"work on implementation fixes, can reiterate as long as improving…
careful that code doesn't get overall convoluted."* Nine commits, each
boarded alone; structure untouched. Train half, 1,051 rows: exact-row
84.1% → **89.2%** (+3.7 from the Q26 gold relabel, +1.4 from code), the cut
97.6% → **98.1%**, over-split 3 → **1**, under-split 22 → **19**, tag
94.5% → **98.0%**; FastRule's product-shape board byte-identical throughout;
its stage board (segmentation's items at FastRule's door) 80 → 76 atomic
rows split in two. Full ledger: `segmentation/experiments/RESULTS.md`
(2026-09-20). Filed there, needing a ruling or a separate owner: the
shared-verb gold conflict (4 hand-written families vs the generated gold and
Q14), "schedule" inside a to-do title reading as a calendar signal, "forget
X, i'd rather Y", the chore verbs the tagger lacks, `c_threeask_ttt_2`'s
regeneration drift, and `is_interrogative_create` still borrowed from
`old_seg` (with `old_seg`'s move to `retired/` still to do).

## SEGMENTATION AUDIT — two findings verified against the code, 2026-09-19

Read with the stage's own board (`segmentation/experiments/run_board.py`,
train, 1,051 rows), not from the docs:

- **The stage's gold was never relabelled for Q26, and its board now reads
  4.8 pt below its own map.** `ARCHITECTURE.md` §0 records exact-row 88.9% /
  tag 96.0% (2026-09-17); today the same board prints **84.1% / 94.5%**, with
  112 gold-`task` items tagged `event`. 58 of those carry a stated clock by a
  strict regex and more carry a spoken one ("quarter to nine", "half past
  six") — exactly the rows Q26 (2026-09-18, *a stated clock makes it an event*)
  turned into events, which `fastseg.tag` now does and the gold still denies.
  64 train gold items are `task` with a clock, 35 of them "remind me to"
  frames. Relabelling by RULE (never by reading the sealed half) puts tag back
  above 96% with no code change. Until then every tag number this stage
  prints is measuring the ruling, not the tagger.
- **A comma after a leading time changes the cut.** `fastseg("the 30th, wash
  and fold the laundry")` → two asks, "wash" and "fold the laundry"; the same
  words without the comma → one. The comma makes spaCy parse "wash and fold"
  as coordinated verbs and `clause_boundaries` cuts there. It is the
  `front,`-vs-`front` gap the invariance board already separates on purpose,
  and it is a cutter implementation defect, not a position rule.

## Working agreements
- Everything on the phone is local: no third-party services; the only network peer is the Mac over Tailscale.
- Prefer doing work directly over spawning sub-agents; keep context small (`/compact` between big tasks).

## ENGINE CYCLES — 2026-09-25 (each boarded alone; numbers in the commits and stage RESULTS)

Done, by stage:
- **segmentation · FastSeg time finder** — a clock said with a number word ("at seven pm", "at eleven.", "ten past nine in the morning"); a meridiem ending the command left in the title. A written message ABOUT an event stays a to-do (Q47; 7 pre-Q47 gold items relabelled, marked `ruled: Q47`).
- **FastRule front door (rule_parser)** — the calendar-entry shell and non-name tails off titles (exact title TRAIN 61.6% → 74.7%, TEST 30.4% → 32.5%); a spoken reminder reaches the event (reminder carried 0% → 85.6% TRAIN, 71.1% TEST — it was read and dropped); a to-do said "tonight / this evening" is due today; a change's target loses its own verb; "take/clear X off my calendar" is a removal; "change the due date of X to Y" edits the to-do (cross-store TRAIN 483 → 494/732).
- **model_protocol** — no script gives itself a private model lock (boards and recordings now yield to live commands; a real command waited 65 s behind the explorer's recorder).
- **instruments** — FastRule shape board gained a LEAD TIME line; the kind-router board isolates the rule layer (rules alone / words only / model alone / both).

Found, not fixed (next, in order):
1. **FastRule board blind spots** — it scores an update's OPERATION and a delete's ACTION, not the target or the list it went to; the cross-store board sees those but is date-dependent (the same code read 485 on 09-24 and 482 on 09-25). Pin its clock.
2. **"book club" loses "book"** in change targets ("cancel book club" → 'club') — "book" read as the verb.
3. **generic completions** — "check off that one, it's done" completes "that one, it's" instead of refusing.
4. **the judge's loop** — fixed 0 / broke 1 on the seeded board: "move this to a week from today, i don't remember the name" became an edit of a junk title.
5. **segmentation** — lowercase names after "with" ("lunch with morgan and casey at one" cuts after morgan); a leading day not reaching a second timed ask (3 gold rows).

Needs Gil (the rulings do not decide these):
- ~~**A trailing clock spreading to an earlier ask**~~ — ANSWERED 2026-09-25 (DEVQA Q49): keep the spread. No change.
- ~~**Calling a role, not a person**~~ — ANSWERED 2026-09-25 (DEVQA Q50): an event like calling a person, AND a linked to-do beside it. Done the same day; see "Q49/Q50" below.

### Q49/Q50 applied (2026-09-25)

**Q50 — a call to a role is an event AND a linked to-do.** One shared rule,
`intent/encounter.py` (`is_role_call`), read by segmentation's tagger, the front
door's router and the kind router alike. On top of it, `CreateEventAction` files a
to-do linked through `todos.source_event_id` (source `linked_event`). Renaming
either one renames both, and moving the event moves the to-do's due date.
Deleting the event removes the to-do; ticking or deleting the to-do leaves the
event. A series gets no companion. Both apps mark the linked row with a link icon.
The rule declines an operation on the list ("check off / delete call the
plumber", "… from my to do list").

Gold relabelled by the ruling, never by the model:

| dataset | train | test |
|---|---|---|
| FastRule 7,200 | 37 rows | 19 rows |
| v2 | 42 commands | 21 commands |
| v2 judge cases | 158 cases (all on those commands) | |
| segmentation corpus | 20 items (generated set 9, split traps 10, no-split traps 1), across both splits | |

**Boards: old code against new code, both scored on the new gold.**

Segmentation, FastSeg tag accuracy, n = matched items:

| split | old code | new code |
|---|---|---|
| train | 98.1% (1459/1487) | 98.8% (1469/1487) |
| test | 95.1% (956/1005) | 95.7% (962/1005) |

The cut is unchanged on both splits.

FastRule shape board:

| metric | train, old | train, new | test, old | test, new |
|---|---|---|---|---|
| correct-on-handled | 96.5% (atomic rows, n=3,200) | 96.8% | 80.5% | 81.0% |
| harm | 105 | 98 | 204 | 199 |
| half-executed compounds | 55 | 54 | 26 | 22 |

Kind router board, rules-alone tagger (record `kind_router_20260925T0910`):

| source | train, old → new | test, old → new |
|---|---|---|
| FastRule | 99.0% → 99.4% (n=2,151) | 88.7% → 89.0% (n=905) |
| v2 | 98.0% → 98.2% (n=3,496) | 97.6% → 97.9% (n=4,704) |
| segmentation | 97.9% → 98.7% (n=955) | 96.6% → 97.1% (n=1,397) |
| real usage | 96.3% → 96.3% (n=54) | |

The rulings battery went from 55/57 to 57/57.

Board D was not re-run, because the change is one rule and the kind board
carries v2.

One known miss: "call the bank about the overdraft done that already" (a
no-split trap, gold task) still reads as a call.


### Filed 2026-09-25 (afternoon), from the Q51 and time-correctness work

1. **decompose_validate's generator takes FastRule's TEST families as train.**
   `decompose_validate/datasets/generate.py` `build()` loads FastRule's
   `complex_patterns.json` whole and emits every family as `train`. That
   includes the `force_split: "test"` families and the stratified-test ones.
   The FastRule board is unaffected, because it never runs decompose_validate.
   Any whole-chain board scored on FastRule's test families is affected.
   *Fix:* exclude the families FastRule assigns to test, regenerate, and
   re-baseline the decompose_validate board. This is a design-level data
   change, so it is filed, not slipped in.
2. **A bare-noun sequence part still takes a model call.** In "walk the dog at 5
   followed by lunch followed by gym", "lunch" and "gym" have no verb, so
   FastRule defers them ("skip") and the rescue reads each one: 7–11 s end to
   end. The chained times survive the model (`run_objects` applies them last),
   so the answer is right, only slow.
   *Candidate:* a bare noun in a sequence or a list takes the create verb of
   the item it follows. That is FastRule-internal. Board it alone, on the
   sequence corpus plus FastRule's shape board.
3. ~~**The front door loses the minutes in "tomorrow morning at 6.30am"**~~
   Fixed the same day (`rule_parser._dot_clocks_to_colons`). A dot clock in a
   time context is rewritten to a colon, one character for one, so no span
   offset moves; "2.5 hours" and "$5.99" are untouched. The FastRule board is
   identical on both splits (that set holds no dot clocks). The evidence is
   Gil's real command id 213 and the pinned shapes in
   `test_front_door_time_half.py`.
4. **"from 5:30 to 7:45" ends at 07:45** on the front door (colon or dot
   alike), a range whose end is not moved into the afternoon with its start.
   It predates today.
5. **A leading day set off by a comma becomes an empty item**
   ("tomorrow, team meeting at ten thirty, then lunch" gives `''` holding
   "tomorrow"). This is the verbless-conjunct tier cutting at a comma because
   both sides carry a time. Found on the sequence corpus.
   - **Tried on 2026-09-25 and REVERTED:** merge any time-only piece into the
     next one. On train it fixed 74 rows and broke 4, and those 4 had been
     right only by coincidence: the empty item padded the count past a real
     under-split. On test the right item count fell from 97.4% to 93.3% (n=642),
     most likely the same coincidence exposed. The dual gate says no, and the
     test rows were not read.
   - **The under-split it exposes:** a bare "and" before a verb after a verbless
     part ("…then a run and change the air filter"). A seam for it failed twice
     in the same session: the verb test counted "run" in "a run" as a verb, and
     the final pass sees only the piece, not the sequence around it.
   - **Next:** carry "inside a sequence" into the final pass, and read the
     left part's HEAD word rather than any word. Then merge the time-only
     piece, boarded on both splits.
6. **One DATE reader (the rest of Q53).** The half of the day now has one
   reader; dates still have two (the front door's `_extract_temporal` and
   decompose_validate's `resolve`). The wholesale swap, measured on
   2026-09-25 on the FastRule 8,400 set:
   - dates right: train 92.5 -> 95.0%, test 90.2 -> 93.9%;
   - invented times: gone;
   - but it broke 7 unit tests, because the resolver, given only the joined
     time words, does not handle a range's clocks ("lunch from 12 to 1"), an
     ordinal POSITION ("the 2nd row"), an ordinal recurrence ("the 15th of
     every month") or a series bound ("until …");
   - and dateless part-of-day parses crossed the commit threshold.
   **Next:** give the resolver the item-shaped input the deep path gives it
   (segmentation's `time` string, not joined refs). Then move those four
   behaviours into `resolve` one at a time, each boarded, and swap last.

### Filed 2026-09-25 (evening), from the title-similarity and range cycles

Numbers are in `fastrule/experiments/RESULTS.md` § "titles as a similarity,
then ranges and the end of the month".

7. **FastSeg spans only "next month" inside "end of next month"**
   (`find_time_refs`). The front door no longer depends on it (dc884b55
   matches the words). The deep track does: its item carries "next month",
   and the resolver resolves that. Segmentation-internal. Board it alone on
   `run_board` and the relation board.
8. **The resolver's evening words lack "night".** "from 9 to 11 at night"
   and "9 at night" read 09:00 on the deep track. It is ambiguous for small
   hours ("2 at night" means 02:00), so the rule wants the hour: PM for 6-11,
   AM for 12-4. decompose_validate's `_bare_hour`; the gold's `_ruled_hhmm`
   already calls night evening.
9. **Title leaks left on the FastRule train half**, each a general
   calendar-entry frame:
   - "circle … on the calendar for X";
   - "put in X" after a fronted time;
   - "add X in calendar" (the destination has no "my/the");
   - "block off the whole day … for X";
   - "to-do: X";
   - "gotta remember to X";
   - "…starting" and "…including" left when a stranded "at" follows them.

   The test half's "other" leak class is 32% against 6% on train. More varied
   TRAIN phrasings are the way at it, never the test rows.

   **Mostly done, 2026-09-25 (`d4fe03e5`, commit message names this row
   explicitly: "TASKS item 9").** "circle … for", "put in" after a fronted
   time, "add X in calendar" (no "my/the"), "block off the whole day … for",
   "to-do:"/"todo:" and "remember to" after an obligation are all in
   `rule_parser`'s title readers now (FastRule shape board: train exact
   75.9% → 77.8%, n=2,170; test 33.6% → 35.2%, n=645). Not verified against
   the code as closed: whether "gotta remember to X" specifically collapses
   through this plus the pre-existing `gotta`→`need to` ingest rewrite, and
   the "…starting"/"…including" stranded-`at` sub-case — `_grow_stranded`'s
   trailing-preposition regex (`rule_parser.py:2507`) still lists `starting`
   and `beginning` but not `including`. Re-probe those two shapes before
   closing the row outright.
10. **Two cases for Gil to decide on title conventions.** The gold disagrees
    with itself, so these are not fixed:
    - **Attendee:** "meeting with Jamie about X" keeps "with Jamie";
      "sales call daily with Skyler" drops it.
    - **Errand verb:** "buy groceries" keeps "buy"; "grab a few light bulbs"
      drops "grab" and the quantity.

    4-6% of titled rows on both halves.

    **ANSWERED 2026-09-26, not yet built (DEVQA Q55, Q56).** Q56: the title
    keeps the person — "meeting with Jamie", "sales call with Skyler" — so
    gold that drops "with <person>" is relabelled. Q55: an errand verb
    ("buy"/"grab") stays in the title; Gil noted the engine's titles already
    do this, so only the gold that drops the verb needs relabelling. Neither
    ruling has a corresponding code or dataset change yet as of this check.
11. **Item 4 above ("from 5:30 to 7:45" ends 07:45)**: may be fixed by
    180fe909 (a range now goes to the resolver). Re-probe and close or keep.
12. **Board D: a fronted lead time loses its ask to segmentation.** "5
    minutes before wedding rehearsal this sunday at 9 …, ping me" is cut at
    the comma, so the item never carries "ping me" and the reminder is not
    set. Segmentation's `relate` could attach a bare trailing ask to the
    item before it, the way it strips postposed markers. Board it on
    `run_board` and the relation board.
13. ~~**For Gil: should a STATED end beat the 4-hour cap?**~~ **Answered (DEVQA Q54, 2026-09-26): yes — the cap is for ends the engine made.**
    `object_rules._rule_max_duration_cap` clips "from 9 to 2:30" to 13:00,
    because `engine.max_event_hours` applies to every engine-built event,
    spoken ends included (FEATURES.md). These are the 2 remaining range
    misses on Board D.

Item 4 is closed: "from 5:30 to 7:45" is 17:30-19:45 on the front door since
180fe909 (probed 2026-09-25).

## Queued from DEVQA Q54–Q57 (2026-09-26) — Q54 done (c2142331), Q55/Q56 done (ae0d3467), Q57 engine + config + API done (5b00da6b), its Mac and iPhone settings screens done

**All four built** (commits in the heading). The original notes, kept for
the reasoning:

- **Q54** — `object_rules._rule_max_duration_cap` should clip an end the
  ENGINE made and never one the speaker stated (a range, an end clock, a
  length); it currently clips both alike (item 13 above is the live miss).
- **Q55** — the gold rows that drop an errand verb ("grab a few light
  bulbs" → 'light bulbs') should be relabelled to keep it, matching what the
  engine's titles already do.
- **Q56** — the gold rows that drop "with <person>" ("sales call daily with
  Skyler" → drops "with Skyler") should be relabelled to keep it.
- **Q57** — a series with no stated end should default to daily 2 weeks /
  weekly 8 weeks / monthly 12 months / yearly 10 years (each a setting); no
  such default exists in `assistant/config.py` or the recurrence resolvers
  today.

### Filed 2026-09-26, from the doc sweep (docs now describe the code; these are the code/design gaps it found)

14. **decompose still splits.** — **TIME half done 2026-09-26** (segmentation reads spoken clocks in a time list; decompose's two time splitters deleted, its only model call with them). The to-do LIST half **done 2026-09-26 too** (7b5de7b9: only "<errand verb> <a short thing>" parts split; real pool 30 -> 1 split, train 253 -> 23). Original note: `decompose_validate/PLAN.md` §4d (settled with Gil, 2026-09-08): *"decompose RESOLVES. validate CHECKS. Neither splits"* — `_split_times` / `_llm_split_times` "are deleted". The code still runs them and `_split_tasks` from `stage.run`, including a model call for wordier double-time phrasings. Either finish the ruling (segmentation owns splitting) or record why it stands. Measure on the dv + chain boards and Board D `--product` either way.
15. ~~**The front door's verdict has no reader.**~~ **Not needed (Gil, 2026-09-26: the rescue already carries FastRule's partial parse; the two fields are notes nobody reads). Closed.** `state.fastrule_verdict` (written by `fast_track.fast_propose`) was read only by `old_seg`, retired 2026-09-20; `state.asked_fastrule` is never written or read. The per-item hand-off (FastRule `Defer.partial` -> `rescue.parse_with_context`) does honour Gil's "a deferral never wastes the work". Wire the front-door verdict into the rescue prompt, or drop the two fields (a frozen-contract change — take it to Gil).
16. **LLMSeg's promised config switch never landed** — only `MACALENDAR_LLMSEG` exists; the docs promised `engine.segmentation.llmseg` once FastSeg was promoted. LLMSeg is inert; drop the promise unless it is revived.
17. ~~**FastSeg v2 rebuild**~~ **Closed (Gil, 2026-09-26: "we have the updated version, that's what's relevant" — FastSeg is it).** — `segmentation/ARCHITECTURE.md` (2026-09-16) calls it "an OPEN question again". Unowned; decide or close.
18. `scripts/engine_stage_check.py --stage segment` imported the retired `old_seg` and failed on import — **fixed 2026-09-26** (it exercises the live stage; 6/6 cases pass).
19. **"and again at" / "and later on at" leave a junk second item** in segmentation ("walk the dog at 9am and again at 2:30pm" -> 'walk the dog' + 'again'). Pre-existing. A joiner-word fix (again / later on / then / also) was tried 2026-09-26: train boards identical, TEST exact-set 88.9 -> 88.0% (-6 of 660), so it was reverted rather than narrowed against the test set. Needs train rows of the shape (sequence corpus or FastRule growth) before retrying.
20. ~~**Gold labelling question**~~ **Answered by DEVQA Q62 (2026-09-27): two to-dos; gold relabelled (56ad47ea) and the front door splits it (d3facf4c).** Original: **"buy A and B" vs "buy A, B, and C".** The FastRule 7,200 noun-phrase decoy families (`c_npdecoy_buy_two_items`, `c_npdecoy_buy_two_party`) label "buy apples and water bottles" as ONE to-do, while `c_threeask_ttt_2` labels "buy 2 eggs, stamps, and protein bars" as THREE. Decompose splits both (one errand, several things). Settle one convention (Gil) before either side is "fixed".

### Filed 2026-09-27, from building Q61 (a repeating to-do is a series + one rolling to-do)

21. **"put a reminder to X" keeps "reminder to" in the title** — the to-do reader's lead list has no "put a reminder to" (nor "set a reminder to"?), so the to-do, and now the Q61 series, is titled 'reminder to water the plants'. This was already true before Q61. Probe train rows of the shape before adding the frame.
22. **"buy A and B every week" is one series** titled 'buy A and B'. Q62 says two to-dos, and Q61 says each repeating to-do is a series, so by the rulings it is two series with a to-do each. The front door keeps one title when the to-do reader returns several. It is rare; decide whether two series is really wanted before building it.
23. **The rescue model title-cases event titles** ("take my vitamins every morning" -> 'Take Vitamins'). The deep track's model wrote it; the same would happen on any event it titles. A lower-casing pass belongs in the rescue's own output handling, not in Q61.
24. **dv's corpus still hands it 141 repeating `task` items** (`decompose_validate/datasets/generated.jsonl`, all TRAIN). Since Q61 the chain hands dv those as EVENTS carrying `linked_todo`. dv's board is unchanged because the kind is its input, but it no longer tests the shape dv really receives. Relabel the input kind (and read the event-side values it then owes) as its own dv cycle.
25. **Segmentation's `generated.jsonl` is not what its generator writes.** Regenerating on 2026-09-27 gave 1,771 rows against the committed 1,549, and 100 compared rows differed: the Q47/Q50 relabels live only in the file, so a regen undoes them ("call Dana" -> task). Q61 was applied in place (`q61_tag`, 41 items) for that reason. Either fold the in-file relabels into the generator, or mark the file as the source of truth and the generator as history.
26. **"X … is now at <time>" (TRAIN family `s_tr_ue_is_now_at`) is a move the front door cannot read.** Routing it to update_event (tried 2026-09-27) commits the move with the WRONG values — new_date today, new_start_time 00:00 — because the update slot filler reads the new value only after "to"; "the party is now at my place" would move a record called 'place' to midnight. Needs the update filler to read "is now at/on <when>" before any routing change. The FastRule family check scores such a commit as right; the values line does not exist yet for updates.
27. ~~**"<day> is the big game, put it on the calendar" makes an event with a JUNK title**~~ — **fixed 2026-10-02**: fastseg titles the rejoined ask from the statement's subject (`_statement_subject`), the kind still read from the whole ask; segmentation board identical on both splits; `test_polite_calendar_put.py`. Was: ('is the big game, put it on the calendar') since the back-reference rejoin (4f97f662). Board D's headline accepts it (the title contains the gold words), so the 2 rows read as FIXED while title word F1 fell 92.6 -> 92.4%. The rejoined item needs its title read from the statement's subject ("the big game"), not the whole joined span. Until then those 2 "fixes" are not wins.

## ORDER OF PLAY — 2026-09-28

**Engine improvement is PAUSED** (Gil, 2026-09-28: gather real-usage data
before the next cycle). Rows 14–27 above stay filed for when it resumes;
start then from `weekly_review` / the real-usage board, not the generated
boards. Shipped today: users, login and sharing (DEVQA Q65, Q67), the phone's
offline reader (Q66), the Account tab on both platforms, the phone's Settings
regrouped, and the Mac window clean-up (FEATURES.md has each).

Open, app side:

28. ~~**"Require sign-in everywhere" is still OFF**~~ — closed (DEVQA Q83: a user setting) — Gil's switch, on the
    Account tab. Off, a device nobody signed in on acts as the admin.
29. ~~**The `demo` user**~~ — closed (Q83: the person's own data) (made 2026-09-28 to try the Account tab and overlaps,
    sharing view with gil) — remove it from the Account tab when done.
30. ~~**The Mac clean-up was checked in dark mode only.**~~ — done 2026-09-30 (light mode is in the crash sweep) Look at light mode, and
    at the Mac's Settings dialog, which still has its folding sections (the
    phone's became a grouped list).
31. **The offline reader has no real-use data yet.** Read `GET /offline/agreement`
    after a week of offline commands before touching `assistant/offline/spec.py`.
    The iPad (10th gen) can't run Apple's model and still just queues.
32. **Adding to someone else's calendar by voice** stays deferred (Q65): a
    mishearing would write into another person's store; the event editor's
    owner picker covers it.
33. ~~**Junk event 2103 "including"**~~ — closed (Q83) in Gil's calendar (2026-09-28) — his to
    delete.

## ORDER OF PLAY — 2026-09-30

Shipped 2026-09-29 (DEVQA Q68–Q74, FEATURES.md has each): the server as a
menu-bar app with pairing, model helpers, the one-file installer; Show hours
(amended: only the chosen hours are drawn, widened for an event outside);
occasions and extra calendars; days said by name; and a click-everything
crash sweep of the Mac app, the card and the menu-bar app, with the two
crashes it and the crash logs found fixed. Row 30 above is done — Settings is
a sidebar of pages like the phone's (Q72), and light mode is in the sweep.

Gil's to decide (nothing to build until he does):

34. ~~**Require sign-in everywhere**~~ — closed (DEVQA Q83): a user setting;
    the repo ships the generic default and the person flips it.
35. ~~**The `demo` user** and **event 2103**~~ — closed (Q83): the person's own data.
36. ~~**"Compact layout density"**~~ — **built 2026-10-01** (Q83, my call): it
    reaches Month's pills, task rows and agenda rows, and a Month cell now shows
    as many pills as FIT at either density (a fixed three overlapped "+N more"
    in a short cell). Rendered both ways offscreen before shipping;
    `test_layout_density.py`.
37. ~~**Show hours is per device**~~ — closed (Q83): per device on purpose.

Measured next steps (engine still paused):

38. **`add_occasion` offered to the model** (`model_visible`): a new action
    name changes the prompt every command sees — Board D `--product`, a few
    hours in the background, before it ships. **Measured 2026-10-01, NOT
    shipped** (llmjudge RESULTS.md): TRAIN headline 95.6 → 95.7%, harm 89 → 85;
    TEST headline 82.4% both, harm 211 → 212, destructive update_todo 3 → 5;
    no row became an occasion. Stays rules-only. Its OFF arm found a Q81
    regression (row 52), fixed.
39. **Days said by name on real speech:** 0 of 2,699 pool TRAIN rows carry
    one, so the 100% is on a generated bench only — read the weekly review's
    rows that name a Hebrew date or holiday once there are some.
40. **The offline reader's agreement** after a week of real offline use (row
    31).


Built 2026-09-30: **the learned labellers on the phone** (FEATURES.md
"Learned labellers", SYNC_PROTOCOL.md). A task typed, an event made or the
offline reader's rows are labelled with the Mac away by the Mac's own rules
and each model's n-gram half, served as data (`GET /labels/model/<kind>`,
`GET /categories/rules`); and `POST /todos` and the store's `_infer_tags` now
ask the tag model as voice always did (`tagging.auto_tags`).

41. ~~**The Mac's quick-add still tags with the rules alone**~~ — **built
    2026-10-01**: created at once with the rules' answer, then `auto_tags` on a
    daemon thread replaces it if it disagrees (never through `set_todo_tags`,
    which files a CORRECTION). The phone already does both halves locally
    (`Labeller.swift` away from the Mac). Was: **The Mac's quick-add still tags with the rules alone**
    (`todo_view._new_task_tags`): it writes to the DB on the GUI thread, where
    the model's embedding call can take up to 3 s. Route it through
    `auto_tags` off the main thread, or through `POST /todos`.
42. ~~**The event model's n-gram fallback bar was never measured**~~ —
    **measured 2026-10-01, kept at 0.35** (`label/experiments/event_fallback_bar.py`,
    RESULTS.md): on 1,733 rule-blank generated TEST titles the lowest bar gets
    the most right (575 vs 219 with no fallback) — an event always has a
    category, so abstaining is just as wrong. Real gold has 11 such titles:
    not enough to bank. Was: **The event model's n-gram fallback bar was never measured** (0.35; the
    task one was, and went to 0.90 on 2026-09-24). The phone always runs that
    fallback, as the Mac does with ollama down. PROBE only (2026-09-30, not
    banked): of 8 real titles it filled, 3 were right and 5 wrong (4 of those
    at 0.35–0.39) — 58 distinct titles in the live DB plus 11 in
    `real_event_gold`. Sweep `FALLBACK_MIN_CONFIDENCE["event"]` on a board of
    1,000+ rows before changing it; the phone follows automatically (its bar
    is served).

Built 2026-09-30: **Magic words, the iPhone Easter egg** (DEVQA Q75,
FEATURES.md). Open:

43. ~~The Mac's half~~ — built 2026-09-30 as the Swift helper
    `mac/MagicWords` (the phone's own drawing code, compiled for the Mac).
44. ~~**Try the photo path on a real photo**~~ — **run 2026-10-01** on real
    photographs through the shared pipeline on the Mac (`Tools/egg_photo.swift`,
    `test_real_photos_through_the_photo_pipeline`): cut-out, loop, rig and
    puppet held up; **the anime look turned real photos nearly black** — fixed
    (ink from the flattened picture, sRGB posterise, contrast 1.05; 80-95% of
    brightness kept). Still worth one look on a real phone's camera roll.
45. ~~Magic words, next ideas~~ — all built 2026-09-30 (FEATURES.md), plus the
    Jewish festivals set (Q76), the Mac's half, a phone-only mode and set-up
    guide (Q77), and the licence (Q78). Still open:
46. ~~**The Mac's photos and drawn paths**~~ — **built 2026-10-01**: add a
    photo (file, auto cut-out or a mouse-drawn loop, anime look, rig, live
    puppet) and draw paths with the mouse; one pipeline, `EggImageCore`, which
    the phone's `EggImageTools` now wraps.
47. ~~**Try the photo path**~~ — see row 44.

Asked 2026-09-30, to build next (not started — Gil: *"just update the
todo's … don't go implementing yet"*):

48. ~~Animated loading screen, built by the user~~ — **built on the phone 2026-09-30, the Mac 2026-10-01** (FEATURES.md "The loading screen": a long command shows it mid-screen, the thinking card plays it as frames). Wherever the app waits
    (a slow command, a sync, the app stuck loading) show an animation instead
    of the plain spinner — a "special wheel of death". Settings ▸ Easter egg
    gets a section to build it: which graphic(s), motion, trail, colours,
    speed, drawn on the same Egg renderer; a preview; a default that needs no
    set-up. Phone first; the Mac's waits (the HUD, the calendar) after.
49. ~~"Suggest words" doesn't work — and should ask, not add~~ — **fixed and redesigned 2026-09-30** (FEATURES.md "Suggest words"; the Mac too, plus the word bank, one-word-one-thing and emoji/flag/symbol graphics). Was: Reported
    broken on the phone (the button shows, nothing arrives: find why before
    anything else). Redesign: tapping it opens a sheet of suggestions where
    the user can Accept all, or tick yes / no on each; a dropdown beside the
    button sets how many to ask for. Generated on the device the user is on
    (Apple's on-device model on the phone); if that can't, ask the server's
    model when connected; if neither, say plainly that no model is available
    to suggest words.
50. ~~Settings sections that fold~~ — **built 2026-09-30, phone and Mac**
    (FEATURES.md "Foldable settings sections"; default all closed). Was: The Settings groups (Calendar,
    Notifications & tabs, Assistant, Connection, Just for fun…) can be
    collapsed and expanded, on the phone and the Mac, with a setting for how
    they start: all open, all closed, or as they were last left. The look of
    the pages stays exactly as it is — only the fold is added.

Asked 2026-09-30, next (Gil: *"I could do this next. Don't have to do it right
now"*):

51. ~~**Emoji in titles.**~~ — **built 2026-10-01** (FEATURES.md "Icons
    beside titles"; first stored at commit, Q83 — then reversed the same day
    by Q84: no emoji anywhere, the title stays words and the views draw
    GraphicsLibrary icons; FEATURES.md "Drawn icons, no emoji"). Was: An on/off switch, in Settings ▸ Easter egg AND in the
    Assistant section, with how many: none, one or two. After an event or
    to-do is COMMITTED, look at its title and, when a word clearly names
    something with an emoji, put it right after that word: "walk my dog" →
    "walk my dog 🐕"; "date with Noa" → "date 💕 with Noa". Ambiguous words must
    not fire: "eat a date", "due date", "save the date", "update" — a sense
    guard per word, not a substring match. Proposed shape, to agree before
    building:
    - **Where:** a Component inside the Label stage folder (it already runs
      after commit) — no new Stage, so the chain and the panel are unchanged;
      or a display-time decoration that leaves the stored title alone (search,
      matching and Google sync see the plain words). Storing vs displaying is
      the one design decision to make first.
    - **How:** deterministic first — a word → emoji lexicon with sense rules
      (neighbouring words that confirm or veto), seeded from the magic-words
      catalogue and the word bank; the model only for a word the lexicon
      marks ambiguous, schema-constrained, and silence when unsure. Never two
      of the same emoji, never on a title that already has one.
    - **Measure:** false positives on the real titles corpus (thousands, the
      negative surface first — a wrong emoji is visible on every screen).
52. ~~"now" means the clock — but only when it IS a time~~ — **built
    2026-09-30** (Gil: *"replace now with the time that it is currently …
    as long as that now is not something more vague"*, then *"i ran an example
    of now and it didnt work"*). Three real commands that evening were all
    wrong: "Walk, Val, now" (a to-do, no time), "Walk my dog Val now, thanks
    to …" (right clock, TOMORROW), "The event now for walking my dog …" (a
    to-do). Causes: the date recogniser reads "now" as 00:00 so FastRule's
    fallback never fired; the tagger had no "now" in its times, so Q26 never
    made it an event; both passed-clock floors rolled the present minute a day.
    **One definition**, `assistant/intent/now_word.py` (vetoes: for now, from
    now on, N weeks from now, now that, by/until/up to now, just now, not now,
    is now at …, every now and then, "do it now", and a clause-opening "now"
    with words after it) read by segmentation's tagger (`fastseg`: a clock,
    and a stated clock in `_STATED_CLOCK`), FastRule's reader
    (`rule_parser._extract_temporal`), its date floor, and D/V's net and floor
    (`object_rules`). Not at ingest: writing "21:02" into the words would put
    it in titles and every later stage's grounding.
    **Measured** — negative surface first: every row of the FastRule 8,700
    (train+test) and the 3,000 pool, before vs after, clock frozen: 11 of
    11,700 changed, none of them a vague "now" (the first cut changed ten
    "X is done, now add Y to my list" rows into events — that veto came from
    this diff). The 11 are "two weeks from now" rows the OLD fallback stamped
    with the clock. Boards, both splits: FastRule "explicit time right" train
    99.9% → 100% (n=672), test 99.5% → 100% (n=209); "bare, by convention"
    test 98.4% → 100% (n=61); handle rate, correct-on-handled, dates, titles,
    harm unchanged. Segmentation (fastseg) board: no accuracy line moved on
    either split. Positives are few in the corpora (24 rows say "now" as a
    time-like word, all updates/queries, all unchanged) — the real-usage rows
    are the positives, pinned in `tests/unit/test_now_word.py`. Board D
    `--product` (needs the model) NOT run. Still open: "The event now …" — a
    misheard "Add event" is not read as a create-event frame (ingest aim a).
    **Closed 2026-10-01:** "The event now for …" is put back as "add an event
    now for …" (ingest frame, fires on 0 of 12,900 corpus rows). And Board D
    `--product` (TRAIN 1,200, `08abb563`) found what the corpus diff could
    not: "X is due <date> now, update it" became an EVENT update — the deep
    chain's tagger read "now" as a clock (2 Board D rows, destructive
    update_event 12 → 14). Fixed with a due-clause veto every NOW_RE reader
    asks (`now_word.vetoed`): changes 10 of 12,900 rows, all that one TRAIN
    family; FastRule and segmentation boards identical on both splits.
    **Generalised 2026-10-01** (Gil: *"make it a function … key in a word and
    time, so midnight would be 00:00, sunrise … now is now"*; editable in
    Settings only as fixed times or words bound to a key time):
    `intent/time_words.py` + the "Words that name a time" lexicon (FEATURES.md).
    Measured alone, all 11,700 rows: 2 changed, both fixes ("at noon" inside a
    compound read 00:00; "this friday at 12noon" read 09:00 with "at" in the
    title). Found on the way and fixed as its own change: the encounter rule
    ("call mom at 8pm", no day) chose the day by comparing the hour with its
    9 AM default whatever was said, so after 9 AM every stated time rolled to
    tomorrow — 2 rows changed, both to the right day. FastRule and
    segmentation boards, both splits: no line moved. The corpora have no
    sunrise/sunset/candle-lighting rows; the positives are pinned in
    `test_time_words.py`.

53. **CI flake: a segfault in `test_event_share_ics.py::test_share_button_writes_the_ics_file`** — **ROOT-CAUSED AND FIXED 2026-11-01**: `verticalScrollBar()` on a plain scroll area returns a wrapper for a scrollbar Qt made, which PyQt keeps alive on the area's wrapper and is never told about when Qt frees it, so a later widget at that address came back from `findChildren` as a dead "QScrollBar". Found by deleting each test's HUD on time (`destroy_huds` in `tests/conftest.py`), which made it crash locally about one run in two, and listing the live wrappers Python had not created: only `QScrollBar`, up to 23. Every scroll area whose scrollbar the code reads now gets Python-made ones (`calendar_ui/scrollbars.own_scrollbars`), held by `test_owned_scrollbars.py`; 0 crashes in 25 runs of the setup that crashed about half the time. History below. **Was: mitigated 2026-10-02**, not reproducible on macOS even with an aggressive GC: both crashes were inside a `findChildren(QPushButton)` walk whose `.text()` met a stale wrapper. The dialogs now hold their buttons (`save_button`, `share_button`, `duplicate_button`) and every test clicks those instead of walking the tree; the modal drivers wait for the right, live, visible dialog. Watch the next CI runs; reopen with the new stack if it recurs. **Recurred 2026-10-01 and 2026-10-06** (runs 139, 158: `test_observance_settings_ui`, inside `findChildren` then `findChild` on the Settings dialog); reproduced locally on Python 3.11 with the code unchanged, in `thinking_hud._make_read_only`'s `findChildren` — the crash lands in whichever Qt test is walking a tree, never in a file run alone. Changing widget lifetimes in-process made it worse both ways (delete every leftover window: 4/4 runs crashed; keep them all: 34 failures). **Fixed by isolation**: `scripts/run_tests.sh` (what CI runs) gives each Qt test file its own process. Making the files pass alone found two real bugs: the Tasks tab's tag-mode and sync-mode writers wrote the REAL `config.yaml` (cwd-relative, ignoring `MACALENDAR_CONFIG` — now `config_store.CONFIG_PATH`, pinned by `test_config_comments`), and the crash sweep's `Popen` stub broke the first `find_library` lookup. **Recurred 2026-10-30** (main run 285, merge of #60, after the PR's run on the same tree was green): `test_hud_history_view.py` alone in its own process, exit 139 **after every test in the file had PASSED** — the faulthandler stack is pytest's `runtestprotocol` releasing the last test's fixtures, so it is a Qt object being freed at teardown, not a test body. The re-run was green; 0 crashes in 75 local runs of the file. Isolation per file therefore narrows it but does not close it. Not changed yet, since no reproduction exists and lifetime changes made it worse before; the next recurrence's stack is the lead.
    (2026-10-01, run 36913653815 attempt 1; attempt 2 on the same commit green;
    passes locally alone and offscreen). It died inside Qt's `findChildren` on
    the event dialog in the full `tests/` run on Linux. If it comes back, run
    the unit folder in CI order with `-p no:randomly -x` to find the test that
    leaves a Qt object behind.
    **Again 2026-10-01** (run 36929279073; its twin run on the same commit
    green), this time in `test_observance_settings_ui.py` `_save` — the same
    shape: a settings-dialog test iterating `dlg.findChildren(...)` on Linux
    offscreen Qt. Both crashes are inside `findChildren`, so suspect a widget
    the dialog deleted (deleteLater) still being walked.

54. ~~**No emoji — drawn icons everywhere**~~ — **built 2026-10-01** (Gil:
    *"change emojis to custom designed graphics … all emojis … find that
    library can make more of our own"*; DEVQA Q84). 121 drawings added to
    `../GraphicsLibrary`, 160 synced into the Mac and the phone by
    `scripts/sync_icons.py`; titles get icons at display time; the egg's
    picks are drawings. FEATURES.md "Drawn icons, no emoji".

55. ~~**The phone works alone; App Store readiness**~~ — **built 2026-10-02**
    (DEVQA Q85; FEATURES.md "The phone on its own"; DOCUMENTATION/APP_STORE.md
    for what is left — the developer account and listing are Gil's).

### Filed 2026-10-29, from a full-stack design review (Gil: "make sure code design is clean and compartmentalized and logged where relevant")

Fixed in the same pass: the HUD fade's ten review findings and the result card's `KeyError` on doubted words (PR #53); lost-data writes now logged (label corrections, vocabulary aliases, command-memory feedback, the History record, the HUD reader); the phone's offline queue written atomically, retried after a failed write, and logged (`LocalStore.writePending`). The layer rules hold: no parsing in `pipeline.py` or `server.py` (their only regexes clean a device id and spot the stop word), and no integration route reaches the engine. Left open, because each is a structural change (no design changes without Gil):

56. **Stages import each other's helpers.** `decompose_validate` uses `segmentation.fastseg`'s `find_time_refs` and kind lexicon (5 files); `fastrule` uses `decompose_validate.resolve` and `llmjudge.gatekeeper`; `llmjudge.rescue` uses `fastrule.build`. These are helper imports, not one stage running another, but "never reach into another stage" is the rule. Fix: move the shared helpers into one module that every stage imports (e.g. `assistant/engine/common/`).
57. **`engine.label.title_icons` is used by feature routes and the Mac Settings** (`features/calendar`, `features/tasks`, `settings_dialog`, `view_prefs`). It is a lexicon, not the label stage. Fix: same as 56; a lexicon module outside the stage folder.
58. **About 70 broad `except: pass` blocks remain** (the data-losing ones are logged now). They guard best-effort extras such as icons, Cocoa calls and caches, which is fine, but none of them leaves a trace. Fix: a `logger.debug(..., exc_info=True)` sweep, one module at a time. **2026-11-29:** two data-losing sites the earlier pass missed, in `calendar_ui/thinking_panel.py` (the quick word fix's `add_alias` and the feedback save's `set_feedback`), now log a WARNING with the traceback (`test_panel_saves_are_never_silent.py`); the sweep continued on the local-model lane: **done 2026-11-29 for six modules** (`host/supervisor.py`, `intent/rule_parser.py`, `calendar_ui/window.py`, `db/base.py`, `llm_bus.py`, `checkpoint.py`; 34 sites, each now `logger.debug(..., exc_info=True)`), pinned by `test_no_silent_except.py`, which lists those modules and counts one handler per former site. `except queue.Empty: pass` stays silent (loop control, not a failure). Remaining modules: open.
59. **`LiveActivityManager.swift` logs with `print`** (5 calls) beside its own `Logger`. Fix: route them through the `Logger`.

## ORDER OF PLAY — 2026-11-28 (dev run)

Gil's development run, reviewed against the checkout and approved 2026-11-28. Run in this order: 60, 61, 62, 63, 64, then 65 to 74, then 75 last (Gil, 2026-11-29: 65 and 68 moved to the front). Hard dependencies: 63 after 62; 64 after 63; 68 after 63 and 64; 67 and 70 after 65; 71 after 70; 72 after 64; 74 after 73 and 63; 75 after all. Each item is one or more PRs, branched off `main` in its own `git worktree`. Never check out a branch in the PC's live checkout: `macalendar-brain.service` serves from it. Each item names its platform-neutral part (the PC session) and its Swift part (the Mac session); an item is done when both are merged. Rules every item follows: SQL with `?` placeholders only, and identifiers from a whitelist; untrusted input validated and never obeyed (API bodies, imports, synced calendars, device names, model output); no personal data in tracked files; drawn icons, no emoji (Q84); new config mirrored into `config.example.yaml`; `FEATURES.md`, `CODE_MAP.md` and the generated docs updated in the same change; the installer check (item 61) passes before each PR.

60. **Navigation: `CODE_MAP.md` does not map the areas this run touches.** Audit `DOCUMENTATION/CODE_MAP.md` against the tree. Remove dead rows; add rows (file and symbol, never a line number) for `assistant/db/*`, `assistant/features/*`, `assistant/actions/todo/tagging.py`, `assistant/calendar_ui/event_dialog.py`, the iOS views and `LocalStore`; add a short "which document answers what" index at the top. Touch `STATUS.md` only where a fact is verifiable. Acceptance: from `CODE_MAP.md` alone a new reader finds events, todos, series, links, tags, API routes, features/tabs and the iOS views, and no row names a missing file or symbol. Status: **done 2026-11-28** — every backticked path in CODE_MAP resolves (three are runtime files the code writes), every named symbol was grepped; removed the gone `_detect_user_change` row and a stale threshold note, fixed `AudioConfig` and the moved event routes, added the doc index and sections for features, devices/pairing/replication, outside calendars and the iPhone app. `STATUS.md` had nothing verifiably stale to change.

61. **Installer baseline, and a fast check that keeps it working.** Install paths: `INSTALL.md`, `install/` (`install.py`, `install-macalendar.sh`, `install-macalendar-mac.command`, `install-macalendar-windows.ps1`, `FOR_AI_AGENTS.md`), `Launch Calendar.command`, `scripts/build_apps.sh`, `scripts/build_hud_app.sh`, `assistant/jude/build_app.sh`, the menu-bar server, the iPhone install. Run each as a fresh user would (Linux on the PC, macOS on the Mac), against scratch stores; fix what is broken at the root, with a test. Make the guarantee durable by building on `scripts/xcode_add.py --check` (already in CI through `test_ios_project.py`), `test_new_tab_checklist.py` and `test_installer.py`, not a parallel mechanism. Extend `test_app_install_is_no_touch.py`, which covers only the three `.app` scripts, to `install/`. Acceptance: a clean install following `INSTALL.md` works on the PC, the Mac and the phone; a no-model check under a minute exists, passes and is cited in `INSTALL.md`; nothing in an install path deletes or moves an installed app. Status: **PC part done 2026-11-28** — a fresh Linux install (`install.py --yes`, scratch HOME and root, cloned from the checkout, system `python3` 3.12) installed and passed every `--verify` check (Qt, spaCy, the brain starts, role, model); stage one (`install-macalendar.sh`, which needs sudo for packages) is covered only by the dry-run plans in `test_installer.py`. `test_app_install_is_no_touch.py` now covers `install/` (the one-file installers remove and move nothing; `install.py` deletes only in `reinstall_code` and `tidy_up`); the fast check is `scripts/check_installer.sh` (53 tests, ~4 s), cited in `INSTALL.md`. **Mac part, 2026-11-28 (over SSH from the PC):** `scripts/check_installer.sh` 56 passed; a fresh install into a scratch HOME and root with Homebrew `python3.11` (what stage one picks; the system `python3` is 3.9 and `install.py` refuses it with a clear message) passed every `--verify` check. The iPhone build compiles but cannot SIGN over SSH (`errSecInternalComponent`: an SSH login cannot use the login keychain); it needs a runner in the logged-in session (a launchd agent, the same kind item 66 needs), which waits on Gil's approval. Not run: `scripts/build_apps.sh` into `/Applications/MACalendar APPs/` (no-touch: only on purpose). `devicectl list devices --json-output` fields verified: `result.devices[].identifier`, `deviceProperties.name`, `hardwareProperties.udid`/`platform`, `connectionProperties.tunnelState`/`transportType`.

62. **The app names the wrong device: a Linux PC shows as "Mac".** `source` (`mac|ios|test`) is a routing category, and display code turns "not ios" into Mac. Sites: `calendar_ui/vocab_dialog.py` and `review_dialog.py` (icon), `thinking_panel._SOURCE_LABELS`, `thinking_hud` (`or "Mac"`), `pipeline.py` (label and `publish_begin("Mac")`), `users_dialogs` (`label="Mac"`), "Your Mac …" strings in `offline/reconcile.py`, `magic/routes.py`, `jude/followup.py` and `calendar_sync/guide.py`, `DOCUMENTATION/LOGGING.md` (device emoji, against Q84); on iOS `VocabularyView`, `AssistantReviewView`, `ConnectedCalendarsView` and the `"iPhone · " + UIDevice.current.name` label in `APIClient`. Fix: keep `source` unchanged and add a display name. The name lives in the device registry (`model_protocol`, `MACALENDAR_DEVICES`; records already carry `label`; `pairing/addresses.server_name()` exists). Add a rename route beside `/devices/<id>/revoke`. It is set automatically from hostname plus platform on first run; optionally by the installer (Enter accepts; a non-interactive flag); editable in Settings with "reset to automatic"; enrolled devices renameable from the Account tab on both apps. The phone treats a generic OS name as unset and offers a skippable "Name this phone" step at pairing. The name is never stored in a tracked file. Platform icons include Linux. Acceptance: on the PC every surface shows the PC's own name and a Linux icon without code edits; old records without a name still render; tests cover auto-name, manual override surviving a restart, reset, and the non-interactive install. Status: **PC part done 2026-11-28** — `assistant/device_identity.py` (this machine's name: `device:` in config.yaml or automatic; `label`, `icon`, `clean_name`); `pairing.addresses.server_name()` reads it, so the QR, discovery and model hosts show the chosen name; `POST /devices/<id>/rename` (cleaned, 400 on empty, 404 on unknown); `GET /devices` adds `this`; Settings ▸ Server has the name, platform and "Reset to automatic"; the installer asks (Enter keeps automatic) or takes `--device-name` / `MACALENDAR_DEVICE_NAME`; drawn `linux` and `windows` icons; the Python label sites listed above use it. **Mac Account tab done 2026-11-30:** an Enrolled devices section (`calendar_ui/device_list.py`: every device from `GET /devices` by name, kind, last seen, revoked; Rename… → `POST /devices/<id>/rename`; plain-text names; `test_device_list.py` with real clicks). **iOS done 2026-11-30 (#93):** `API/Hub.swift` (the hub's own name everywhere instead of "your Mac"), this phone's name in Settings and a skippable "Name this phone" after pairing, queued rename; `test_ios_hub_name.py`. **Was open:** the Account tab's rename control for enrolled devices (its Devices section lists sign-in sessions, not the registry); the iOS part (the views listed above, the "Name this phone" step, and the many "Your Mac …" strings in `Occasions.swift`, `LabelGameView.swift`, `FlashcardStore.swift`, `EggWordSuggester.swift`, `AppSettings.swift`). Found on the way: `host/supervisor.py` reads `GET /devices` as a list, but it is a dict, so the server menu's device count is always blank (the error is swallowed). **Fixed 2026-11-29** (`supervisor.Stack.status` counts the dict's values; a list from an old server still works; `test_supervisor_devices.py`).

63. **A History section in Account: everything done, by whom, and what the hub fixed.** Account's tab is declared in `assistant/features/account/`; its routes are `assistant/users/routes.py`, its Mac panel `calendar_ui/account_panel.py`. Entries: when, device (item 62's name), user, type (Created, API request, Text prompt, Audio prompt), what changed. "Fixed by <device>" (the hub since Q94, or the Mac under Q96) is shown when a reading was replaced (Q87) or corrected, with before and after in plain words. Grouped by day, filterable, expandable. `trace_bus.jsonl` is capped (`MAX_ENTRIES` 2000) and transient, so History is a small durable per-user store (DEVQA question, default this one): written at commit and on manual and API writes, outside `pipeline.py` and `server.py`, resolved through `users.paths.resolve`, with its own `MACALENDAR_*` override in `conftest.py` and `CLAUDE.md`, bounded retention in config. It links to the HUD's trace instead of duplicating it. No new stage, so `BRAIN_VERSION`/`CHAINS` do not change. Acceptance: both apps list every type with its device; a hub correction of a phone reading shows before and after; test traffic excluded; the store honours its override; Qt clicks use `QTest.mouseClick`. Status: open — **design found 2026-11-28 (DEVQA Q97):** History is a read view over the command memory (`intent/memory.py` `examples` + `example_records`, which already holds each command, its result and every row it changed with the before-state) and the offline log (each phone reading the hub replaced, with the diff), plus one small per-user store only for manual creates and item 68's uploads. Missing today: the device and spoken-vs-typed on `examples` (Q97's default adds two columns). **63a done 2026-11-29 (data + API):** `examples.device` (the stream the server concluded, so a spoofed id never gets a name) and `examples.input` (`voice`|`text`, stamped by the route from the client's `input`, or `heard_on`; unknown stays blank and shows as "prompt"); offline-log rows carry `memory_id`; `features/account/history.py` + `GET /history?days=&limit=&type=` (clamped, per user). The Mac app sends `input`. **63b done 2026-11-29:** the Mac's Account ▸ History (`calendar_ui/history_view.py`: by day, filter, expandable, plain text); also escaped the Signed-in devices list, whose rich-text label took a device's self-chosen name raw. **63c built 2026-11-29:** the iPhone's Account ▸ History (`Views/HistoryView.swift`: by day, the same filter, expandable, plain text, last copy per user when the hub is away) and `input` on every command the person gives (typed → text; spoken, corrected or phone-heard → voice); `test_ios_history.py`. **63d built 2026-11-30:** what was done by hand or by upload: an `activity` table in the person's calendar file (`db/activity.py`), not a separate store, because the sync triggers then copy it, so an edit in the Mac's window while the Mac is a replica reaches the hub's History (and its ids follow a sync remap, `changelog.FKS`); no new override is needed, since `MACALENDAR_DB` already scratches it. Recorded at the two doors such writes use (`features/account/activity.py`): request hooks on the API's create/change/delete routes and POST /upload, keyed on each route's rule, with the device the request's `X-Device-Id`/`X-Device-Token` prove (the phone now sends both on every request; a device another server enrolled, the hub's phone on the backup, shows as "iPhone", never by its claimed name), and the Mac window's facade (`merged_db._BY_HAND`). The item is kept as it was (a deleted event keeps its name), a resent create is listed once, test devices are left out, recording never fails the write, and rows older than `history.keep_days` (365) are pruned. Both apps: two new kinds, By hand and Uploaded; the phone's filter is now a menu. `test_history_activity.py`.

64. **Data-layer and input security audit (before item 68).** Part A, audit and harden: list how every SQL statement in `assistant/` is built. About 89 put a table or column NAME into an f-string from a constant or schema lookup (`sync/hub.py`, `sync/changelog.upsert`); values stay bound. Add a tree-scanning test that rejects any interpolated value and accepts identifiers only from a named whitelist or the schema. Audit every inbound and read surface: API bodies and query strings, `.ics` import and export (`ics_export.py`: a CRLF in a title must not add a property), `calendar_sync/`, vocabulary and flashcard imports, replication (`assistant/sync/`: `apply_push` writes whole rows; who may call it, for which user), pairing (`/pair/start`, `/devices/pair`, QR and Wi-Fi payloads), `model_hosts` tokens, the Jude proxy, `assistant/magic/`, `GET /offline/agreement`, the trace bus the HUD renders, Qt rich-text auto-detection, anything sent to the model. Fix what is exploitable. Already found: no global `MAX_CONTENT_LENGTH` (`/flashcards/import` reads the whole upload); `GET /events` returns `str(e)`, which echoes the input; `test_no_personal_paths.py` misses personal names, and a real name sits in the `vocab_import` docstring. Build one reusable malicious-payload corpus under `tests/` (SQL metacharacters, `LIKE` floods, huge counts and depth, null bytes, HTML/script, CRLF, bidi and zero-width characters, path traversal, prompt injection, other users' ids, hostile responses fed to the clients) and run every surface against it. Read endpoints get a server-side page cap and per-user authorization (no cross-user read without a Q65 share). Part B, proposal only: which file-backed stores would be better as rows, which stay files and why, and at what cost; filed as a DEVQA question, with nothing migrated. Acceptance: every statement parameterized or whitelisted and enforced by test; the cross-user read test passes; the corpus passes on every surface; the proposal exists. Status: **parts 1-3 done 2026-11-29** — (1) #73: `.ics` and LIKE escaping, the 87-payload corpus; (2) #75: 64 MB request cap, flashcard import cap, no echo on `/events`, `test_sql_is_parameterised`; (3) read paths: of 90 GET routes, four calendar routes echoed `str(e)` from date parsing (now fixed messages) and `/memory`, `/memory/unreviewed`, `/workout/sessions` took an uncapped `limit` (a non-number crashed the first two) — now clamped to `server.MAX_PAGE` 500, `test_read_paths.py`. Also found on the way (#79): deep JSON crashed every route. (4) cross-user reads and writes (2026-11-30): `test_cross_user_reads.py` seeds one person's stores through the API and has a second person with no share call EVERY route in the URL map (92 GET routes with the first person's ids, raw and share-encoded, under six query shapes; every by-id write): nothing of the first person's comes back or changes, and breaking `sharing.can_view`/`visible_owners` turns it red on each leaking route. The same sweep on the owner's own ids found two 500s, both fixed: pressing a counter that does not exist wrote an orphan press (now 404), and deleting a series occurrence whose next one had its own to-do raised IntegrityError (`_move_link` now leaves a taken occurrence alone). Part B's proposal is DEVQA Q99 (2026-11-30): categories, occasions and observance switches into `calendar.db` so they reach the backup; vocabulary after, as its own step; Ranker, logs and per-machine files stay files. **Open:** the clients' handling of hostile responses, and Gil's answer to Q99.

65. **Sunday does not show events.** Reproduce first and name the surface. Reading the code found no obvious bug. Candidates: the per-day "keep engine events off" switches (Q60); `view_prefs.week_start` vs `CalendarPrefs.weekStart` vs the Monday-based week in `actions/calendar/action.py`; `recur_days` indexing; `db/events.py` `get_events_for_week`/`_between`; `LocalStore.cacheEvents`/`eventsForWeek`/`occurrences(of:)` (its own Sunday-first table and a one-year default end that ignores Q57); the iOS `yyyy-MM-dd` formatters (`APIClient.yyyyMMdd`, `LocalStore.isoDay`) with no `en_US_POSIX` locale or Gregorian calendar. Acceptance: a regression test (one-off and recurring, at week and month boundaries) fails before and passes after; Sunday events appear in every view. Status: **two causes fixed 2026-11-29** (found by `test_sunday_events.py`, written by the Antigravity lane): (1) "what's on this week" (`QueryScheduleAction`) was always Monday-first, so with the default Sunday-first week, asking on a Sunday read the week before and left out that day's own events — it now follows `ui.week_starts`; (2) a multi-day weekly series made in the "+" form (`create_event_from_dict`) stored no `recur_days`, so it read back as a one-day series — the voice path's fix is now one shared helper. The DB reads (`get_events_for_day/week/month/between`) return Sunday events at week and month boundaries under both week starts. **Third cause, the iPhone's (fixed 2026-11-29, #87):** the phone's Week view drew from `monthEvents`, which held only the viewed month, so a week crossing into the next month (Sun 29 Nov - Sat 5 Dec) showed Sunday and lost its December days, while the PC, which reads the week itself, showed them. It now loads the month either side too; the rule is written in `CalendarTabView` and held in CI by `test_ios_week_month_edge.py` (3 of its 4 checks fail on the old code). Checked on the iPhone by Gil after a CLEAN build; an earlier install from a reused build folder had shipped a stale app, so every phone build now starts clean (`update_all`).

66. **iPhone auto-reinstall (Mac only): the free profile expires about weekly.** `scripts/macalendar-autoreload.sh`: a launchd agent with `RunAtLoad` plus `StartInterval` and a "due?" check (default 6 days since the last success), because a job missed while the Mac was off is never run. It builds with `xcodebuild -allowProvisioningUpdates` (Apple ID signed in to Xcode; after the 2026-09-13 expiry one Run from Xcode.app was needed) and installs with `xcrun devicectl device install app`. Scheme `MACalendar-iOS`. Commands: `install status now pause resume logs config reschedule uninstall`; `now` uses a force flag (no deleted history) and says so when paused. State lives in one home folder; no device name or path in tracked files; held to `test_app_install_is_no_touch.py`. Verify on the real Mac: devicectl JSON fields, keychain prompts, a locked phone, retry. Document in `INSTALL.md` and `SYSTEM_IPHONE.md` that TestFlight is not planned. Acceptance: the reinstall happens unattended; `status`, `pause` and `uninstall` work. Status: open.

67. **The calendar is slow to show events.** Measure first, Mac and phone separately, each number with dataset size, metric and meaning. Read the "painting the cache" passage in `FEATURES.md`. `idx_events_date` and `idx_events_series` already exist. Candidates: series expansion, per-occurrence observance computation (`astral`, `pyluach`), N+1 queries, rendering. Acceptance: before and after numbers in the PR; behaviour unchanged, with tests for any new query or cache. Status: **measured 2026-11-29, server side is not the cause.** (1) DB reads, synthetic scratch DB (`scripts/bench_calendar_reads.py`, 20 repeats, median): at 2,000 events (the real calendar holds about 2,300) a week takes 0.3 ms and a month 0.9 ms; at 20,000 events a week 1.8 ms, a month 7.4 ms; only `get_events_between` over a whole year grows (8 ms at 2,000, 85 ms at 20,000); observance on or off makes no difference. (2) Live API, from the new per-request log line (`api.log`, this morning, n per route 2-16): `GET /events` averages 25 ms (max 46), `/sync/bootstrap` 77 ms, nothing above 180 ms. So the delay a person sees is in the CLIENTS: the Mac's view rebuild (`month_view._rebuild_grid`, `week_view`) or the phone's network hop and SwiftUI layout. (3) The Mac's views, offscreen, scratch DB of 2,300 events, 15 redraws each: `MonthView.refresh` median 52 ms (p95 88), `WeekView.refresh` 46 ms (p95 67), `DayView.refresh` 21 ms (p95 27) — none near a visible delay on its own. **So no single step is slow.** Left to find: whether something redraws many times in a row (the window's DB-change poll reloading every panel after one write), or whether the delay is the phone's (its network hop to the hub and SwiftUI layout). **Next needs Gil:** which device, and when exactly it feels slow (opening the app, changing week or month, or right after adding something).

68. **JSON upload for events and to-dos, plus a "+" button.** A route in the owning feature, logic outside the route, SQL in `assistant/db/`. It bypasses the engine on purpose, because the input is already structured. Strict schema with size, count and depth limits; unknown fields rejected; authenticated per-user writes in a transaction; errors that name the item without echoing input; idempotent through `features/idempotency.py` (a `client_token` per item); per-item results (created, skipped, error). Passes item 64's corpus. UI: a "+" beside the voice "+" (`VoiceButton.swift`, and the Mac equivalent) that takes a file or pasted JSON. Document the schema with an example; regenerate `API_REFERENCE.md`; History type "API request" (item 63). Acceptance: valid items are created; a second upload creates none; invalid items are reported without blocking valid ones. Status: **API done 2026-11-29** (moved to the front by Gil): `POST /upload` (`assistant/upload/`, FORMAT.md) — strict schema, per-item results, idempotent (token or content key), the forms' own create path, the item-64 corpus passes; also fixed deep-JSON crashing every route (`server._Request`). **Mac "+" done 2026-11-29:** an upload button beside the type-a-command button (`calendar_ui/upload_dialog.py`: choose a file or paste JSON, per-item results shown as plain text). **Open:** the iPhone "+" beside `VoiceButton.swift`, and History's "API request" type (with 63d).

69. **Event date entry on the iPhone is a text field.** `Features/Calendar/EventDetailView.swift` takes `TextField("Date (YYYY-MM-DD)")` and `TextField("Start (HH:MM)")`. The Mac dialogs already use `QDateEdit` with a calendar pop-up and `QTimeEdit`, so change the Mac only if Gil names a problem. Make a native date pop-up the main way to set or change a date, with typing secondary, and native time controls; default to today, next hour; keep end-after-start validation. No DEVQA ruling covers the dialog. Acceptance: add and edit on the phone use the pop-up; existing events edit correctly; the parsing and validation layer is tested. Status: open.

70. **Events and to-dos are not linked well.** `assistant/db/links.py` (`LinksMixin`) exists, and a repeating to-do is a series with one rolling linked to-do (Q61). Write up the real gaps first. Default scope: a timed to-do shows on the calendar; a to-do can be attached to an event and shown there; completing, deleting or rescheduling one side is reflected on the other; one tap moves between them. Through `links.py`, not copies. Acceptance: each behaviour works and is tested on both apps; scope documented in `FEATURES.md`. Status: **gaps written up 2026-11-30** (`FEATURES.md` "Linked to-dos and events" ▸ "What is still missing"): rename, move, re-date and delete already carry across; open are (1) the Mac draws a linked pair twice, (2) a ticked to-do is not shown on its event, (3) no one-tap jump between them on either app, (4) the phone's calendar shows no to-dos. Closed in that order, one PR each.

71. **Recurring series: delete backwards and the full scenario matrix.** `db/series.py` only expands a series; deletion is `events.py` (`delete_series`, `delete_series_from`) and `DELETE /events/<id>/series[?scope=future]`. "This and previous" is left out on purpose (`FEATURES.md`: past instances are a record), so a DEVQA question comes first, default: offer it behind a confirmation that counts what goes. Matrix, one test per row, mirrored in `FEATURES.md`: delete and edit (this / following / previous / all); first, last and only occurrence; edited exceptions; a rule change mid-series (split); several weekdays, yearly, default end (Q57), Shabbat skips, month-end, DST; the linked rolling to-do; phone offline (`APIClient.mutate`, `test_ios_offline.py`); undo and confirmation. An ambiguous target is refused, not guessed. Acceptance: no scenario silently broken; docs and tests agree. Status: **scopes done 2026-11-29 (API)** — Gil ruled (DEVQA Q98): an edit or delete takes the whole series, this one, back to X, or forward to Y; `db.update_series_range` / `delete_series_range` (root re-linked when deleted), `PATCH|DELETE /events/<id>/series` `scope`/`from`/`to`, `test_series_scopes.py` (13). **Open:** the scope picker in both apps' editors; the rest of the scenario matrix (edited exceptions, default ends, Shabbat skips, the rolling to-do, offline phone deletes — the local lane's `deleg/g8-series-matrix` draft is 12 of 13 there). **Editors done 2026-11-30:** the Mac's picker (`calendar_ui/series_scope.py`, used by edit and delete; `merged_db` now routes the range writes by id) and the phone's (`SeriesScopeSheet.swift`); `test_series_scope_mac.py`, `test_ios_series_scope.py`.

72. **To-do tags: primary and secondary, configurable, retrained, explained.** Read `FEATURES.md` "Task tags", `actions/todo/tagging.py`, `tag_discovery.py` and `features/teach/`. Always redirect `MACALENDAR_LABEL_FEEDBACK` and `MACALENDAR_MODELS`. Five PRs: (a) a taxonomy proposal from the user's history, read through `users.paths.personal_store` and never copied, with findings in `DOCUMENTATION/` and a DEVQA question; (b) tags from config, one primary tag plus an optional secondary above a threshold, without changing frozen engine contracts; (c) a held-out evaluation set of about 1,000+, stating its distinct shapes; (d) retrain and combine with the rules, before and after on the same split, train and test side by side; (e) an "i" explainer on the to-do tab of both apps. Acceptance: every to-do gets a primary tag, a secondary only above the threshold; tags editable in config; metrics recorded with their split; the explainer works on both apps. Status: **(a) done 2026-11-30**: `DOCUMENTATION/TODO_TAGS_TAXONOMY.md` (a probe: 127 to-dos, Groceries 80; two tags on one to-do once; rules right 87 of 88 when they guess, silent on 32), `scripts/todo_tag_census.py` (aggregates only, read-only), DEVQA Q100 (keep the built-ins; secondary tag off by default). (b) waits on Q100.

73. **Tab playground: config-driven tabs with a desktop editor.** Built-in tabs stay declared in code (only the on/off switch travels); custom tabs are an addition, with their spec cached on the device so it renders offline (DEVQA question, default this one). PRs: (a) a research and decision record; (b) a `Tab`/`Feature` config object, building on `scripts/new_feature.py` and `test_new_tab_checklist.py`; (c) a versioned schema with a fixed component whitelist bound to existing endpoints, renderers for PyQt and SwiftUI, and no generated code executed; (d) an invalid spec skipped and logged, the app keeps working; (e) a desktop-only editor (tree, properties, live preview, JSON); (f) local-model generation through `model_protocol`, schema-constrained, user text as quoted data, read-only whitelisted endpoints; (g) proof: Flashcards and one other tab rebuilt from specs, with neutral sample data. Acceptance: two existing tabs run from specs; an invalid spec is skipped without a crash; the editor works on Mac and Linux. Status: open.

74. **Photo Finder tab, built with item 73's method (after 73g).** Sub-PRs: decisions (sources, where the face model runs, thresholds, K = 20); consent and privacy controls before any indexing (per-source opt-in, delete the index, forget a person, pause; biometric data local only, 0600, under the user's folder; face-model licences checked); a per-user metadata index with no invented metadata, an offline gazetteer, checkpointed incremental indexing through the model gate at background priority, defensive image parsing; a query compiled by code (never the model) from a validated filter object to parameterized SQL, with "why it matched" shown; people from a closed set via embeddings and a light classifier, never auto-tagged below the threshold, with a short "Who is this?" card flow; the tab on both apps. Tests use synthetic images and invented names only. Acceptance: nothing is read before consent; delete and forget remove the data; the privacy and malicious-input tests pass; no photo, face data or name in a tracked file. Status: open.

75. **Last: remove dead and redundant code.** Provably unused only, in small commits with the suite green after each. Evidence per removal: a repo-wide search including string forms, a tool pass as a pointer (no vulture is configured), and a coverage or import trace. Watch for `registry.register`, config-named entries, tree-reading tests, `scripts/`-only callers and Swift. Never touch `retired/`, LLMSeg, frozen contract fields (`asked_fastrule`, `fastrule_verdict`), generated docs or `DOCUMENTATION/experiments/`. Items 56 to 59 stay separate unless one is a pure deletion. Acceptance: each removal justified; `scripts/run_tests.sh` green; the installer check passes; the Mac app starts and the iOS project builds; what was left, and why, recorded here. Status: open.

76. **Logs: English only, and each line says what happened, as in `rolling_exercise`** (Gil, 2026-11-28: *"in the logs i saw some german... should be english and description like as in rolling_exercise"*). Gil saw German lines; a search on 2026-11-28 found none on the PC: not in `~/.assistant_tools/*.log`, the user journal or any log call in the source, and the locale is `en_US`. So first find the source: the Mac's logs, an OS or Qt message, a third-party library or Jude, a model's output logged verbatim, or a transcript. Then make every log line English and descriptive, in the `rolling_exercise` style (`app/support/logs.py`): one named logger per module, a fixed format, the event in plain words with its key values as fields, no raw request values interpolated (log injection; item 64), and the level matched to severity. Fold `DOCUMENTATION/LOGGING.md`'s device-emoji rule into this (Q84: no emoji). Acceptance: the source of the German is named and fixed; a test fails on a non-English or format-breaking log line from our code; `LOGGING.md` describes the format. Status: **done 2026-11-28** — the "German" was werkzeug's Apache-style access line (`127.0.0.1 - - [28/Nov/2026 22:00:28] "GET /devices HTTP/1.1" 200 -`), with the menu bar's 5-second device poll logged at INFO. `assistant/api/access_log.py` replaces it with `GET /devices answered 200 in 3 ms (from 127.0.0.1)` at a level that matches (5xx ERROR, 4xx WARNING, polls DEBUG), path only and control characters escaped; werkzeug is at WARNING. The log viewer (Settings ▸ Server, menu bar) filters by level and by request method; `GET /servers/logs?level=&requests=` refuses values outside fixed lists. `LOGGING.md` rewritten (format, levels, filters; the emoji line removed). Not done: sweeping other modules' messages into this style — the source of the complaint was the request line.

77. **Update everything: every MACalendar app on every device, from one place** (Gil, 2026-11-29: "make installation easy from my side … install/update all macalendar related applications easily when main branch has updated code … a shortcut that does it with in it what user needs to click and verify"). **Built 2026-11-29:** `assistant/host/update_all.py` (`python -m assistant.host.update_all`, the "Update MACalendar" app-menu shortcut via `--install-shortcut`): the PC (fast-forward to main, packages if changed, restart services, `install.py --verify`), the Mac over SSH through its logged-in runner (`install.py --existing update`: apps rebuilt in place), the iPhone built clean by the Mac and installed (also renews the free profile — absorbs most of item 66). Each step ends OK / SKIPPED / NEEDS YOU (with the action) / FAILED, then a checklist. Devices are set in the gitignored `config.yaml` (`update:`). INSTALL.md "Updating every device". A public `.dmg` installer for other people is out of scope until Gil wants to share the app. **First real run 2026-11-29:** PC, Mac and iPhone all OK (main at #88). Fixed from it: the shortcut opened nothing on Ubuntu's Ptyxis (no `-e`; it now uses each terminal's own flag and runs `~/.local/share/macalendar/update.sh`), the PC checklist now says to reopen the calendar and thinking card (only services restart), and the installer's closing note points to Update everything for the iPhone. **2026-11-30:** the shortcut's first background run hung on the iPhone step: xcodebuild sat 20 minutes in Xcode's plug-in scan with an empty log (killed by hand, it built next time). The build now has a watchdog: 5 minutes with no output is a stall, killed and retried once, then NEEDS YOU naming Xcode; `test_update_all.py` runs the job against fake builds (and it was run under zsh on the Mac). **Also 2026-11-30, the Mac's server did not come back after an update:** every update rebuilt the four Mac apps and RESET their Desktop approvals (`tccutil reset`), so the relaunched MACalendar Server waited on macOS's "access files in your Desktop folder" question with nobody at the Mac, every other process from that session that touched the checkout queued behind it, and the step still said "server restarted". The build is deterministic (built twice on the Mac: byte-identical, the same signature hash as the installed apps), and macOS files the approval under that hash, so the three build scripts now reset only an app whose hash changed (or a reinstall, `MACALENDAR_RESET_APPROVALS=1`), and the Mac step waits for the server to answer `/health`: NEEDS YOU with the click when it does not. Run on the Mac against copies of the installed apps under bash and zsh (unchanged: no reset; changed, new or forced: that app only). The first real update after it (main at #98): PC OK, Mac OK ("apps unchanged, so they keep their Desktop access, server answering"), and the iPhone said FAILED for a phone the Mac listed as unavailable ("Unable to find a destination"). Nothing was broken, so that is now PHONE_AWAY: checked with `devicectl` before any build starts, and again from Xcode's own message, ending NEEDS YOU with what to do. **And the hub had been running without its models:** the full test suite, run on the PC for the first time (2026-11-30), failed 18 tests that pass in CI, because the PC's venv had no scikit-learn. It sat in the `dev` extra under a comment saying the engine never imports it, while the label classifier and the kind router had become joblib files the engine loads at run time. Both loaded as None and the engine fell back to its rules without a word, on the machine that parses every command since Q94. scikit-learn is now a core dependency, and `install.py --verify` (run by every update) has a check, "the engine's models", that names any shipped model that does not load.

78. **Each kind of Jewish day in its own colour, the whole day, and nothing new blocked** (Gil, 2026-11-30: *"a different color per different type, where one is like normal day, like Hanukkah … Pesach, the first day and the last day are like Chag … Rosh Hashanah is Chag, which is like Shabbat … have it for the whole day, not just on saying Hanukkah at the top … similar to Shabbat. But allow events to be made for those days and stuff without it being blocked."*). A DISPLAY kind per day, separate from what gates the engine (`observance.day_kind`, the Q60 switches): shabbat, chag (yom tov, Yom Kippur included), chol hamoed, major fast (Tisha B'Av), minor fast, festive (Chanukah, Purim, Tu BiShvat, Lag BaOmer, …), Israeli national day, ordinary. A colour per kind, editable (`hebrew_calendar.day_colors`, `tint_days`). PRs: (a) the classifier, colours and `GET /observance/days` rows (`display_kind`, `color`) plus a `legend`; (b) the Mac tints the whole day in month, week and day views, with a legend in Settings; (c) the phone the same. Nothing new is blocked: Chanukah, Purim, fasts and chol hamoed stay bookable; Shabbat and chag keep Q60 (a one-off is added with a note, a series skips the day, any day can be flipped). Status: (a) in progress 2026-11-30.

79. **A daily-reading tab: one chapter a day of a chosen book, two languages side by side** (Gil, 2026-11-30). After item 73 (it is a tab the playground should be able to describe). The book is the USER's choice, set in the gitignored `config.yaml` and never named in this repository (the repo is public; what the user studies never enters it). The text is the corpus Jude already has on disk (its checkout's per-language markdown, each paragraph tagged with its chapter and verse), so nothing is downloaded again and no text is ever committed. A reading PLAN is {book, first chapter, start date, chapters per day, the hour the day turns over (default 06:00)}; several plans can run in parallel. The day's chapter is computed from the plan, and a "read" mark records progress. A missed day (DEVQA Q101, answered): by default the schedule MOVES ON (the chapter is fixed by the date), and "wait for me" is a per-plan setting. A day marked read shows on the calendar as done, an unmarked past day as not done: a done/not-done mark per day, like a training log's activity calendar, so the streak and its gaps are visible. The day's reading can appear as an all-day calendar item and as a to-do ("read today's chapter"), each a switch. Both apps; the phone keeps the next few days' text so it reads offline. Acceptance: the day's chapter turns over at the set hour; the pointer, start date, chapters per day and book are editable; two plans run side by side; nothing book-specific is in the tree. **Privacy rules (binding, the reason this item is worded as it is):** (1) the book, the plans and the progress live only in `~/.assistant_tools` (a per-user store with a `MACALENDAR_*` override, scratched by `conftest.py`) and the gitignored `config.yaml`; `config.example.yaml` ships an EMPTY list of plans; (2) no book title, chapter text or Jude-corpus file name in any tracked file, test, fixture, commit message, PR text or published page: tests use an invented two-chapter book built in `tmp_path`; (3) the corpus location is read at run time from `jude.path`, never written into the tree; (4) no text is copied out of the corpus into another store: the tab reads the chapter when it is shown (and the phone caches only the next few days, in its own sandbox); (5) `test_no_personal_paths` and the artifact leak check run as for every change; (6) the reading never goes to the model, Jude or any other server: it is read from disk and shown. Licences: some translations in the corpus allow personal use only, another reason nothing of it is committed or published. A missed day: DEVQA Q101 (answered: move on by default).

80. **A code-atlas tab: the project's size by platform, layer, feature and language, grouped as you choose** (Gil, 2026-11-30). After item 73. Every tracked file is a row (path, lines, language, platform: Mac / PC / iPhone / shared, layer: interface / server / engine / tests / tooling, feature), built from `scripts/code_stats.py`'s categories, refreshed with `CODE_SIZE.md` (main only, daily) and kept in a small SQLite table. The tab groups and filters it, "the Mac's interface code, by feature", as picks in the interface over a fixed set of SELECT queries (no typed SQL), and charts the result. Both apps. Acceptance: every tracked file lands in exactly one cell of each dimension (as code_stats requires today); a grouping answers on both apps; the numbers match `CODE_SIZE.md` for the same commit. **Rules:** it reads TRACKED files only (`git ls-files`, as code_stats does), never `~/.assistant_tools` or anything gitignored, so it can show nothing personal; file paths are shown relative to the repository root (no `/home/…` or user name, `test_no_personal_paths`); the queries are a fixed list, chosen by picks, never text typed into SQL.

**Note for item 73 from 79 and 80:** the playground's component whitelist needs a two-column text view with a moving pointer (79) and a group-by table with a chart (80). These are the first two real tabs to design it against.

### The phone's share of this run (planned 2026-11-29, Gil: "see what parts are relevant for phone … where to implement logic or just UI and route it")

The rule this repo already follows: **logic on the hub, the phone is UI plus routing.** `APIClient` routes every request to the PC; with the PC away, the Mac backup takes only what replication carries (`backupReadWrite` / `backupReadOnly`, Q96); with no server, writes queue (`mutate` → `LocalStore.enqueue`) and the calendar is drawn from the phone's own copy (Q85/Q87). Per item:

- **68 JSON upload:** UI only — the "+" badge on the mic and `Views/UploadSheet.swift`; `/upload` added to `backupReadWrite` (it only creates events and to-dos, which replicate); offline it queues and replays safely (the hub's per-item keys). Built 2026-11-29.
- **63c History:** UI only — Account ▸ History reading `GET /history`; main server only (it reads the PC's command memory), the last copy shown offline. The phone must also send `input` (`voice`/`text`) on `/voice/text`, as the Mac does.
- **71 series ranges:** the editor's scope picker (whole, this one, back to X, forward to Y) calling `PATCH`/`DELETE /events/<id>/series` with `scope`/`from`/`to`; the backup may serve it (`/events`). The ONE piece of phone logic: under Q87 the phone applies the change to its own cached rows at once (filter by series and date range), then queues the request.
- **62 device names:** UI — "Name this phone" at pairing, rename in Settings (`POST /devices/<id>/rename`, main server only), and the hub's name (`GET /devices` → `this`) in place of the many "Your Mac …" strings.
- **65 week view at a month edge:** phone-side fix, #87, installed on the iPhone 2026-11-29.
- **69 date entry:** phone-only UI (native date and time pickers).
