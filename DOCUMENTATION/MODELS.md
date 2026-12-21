# Models in the stack

**Six models** since 2026-09-24 — three that read, two that label, and one
embedding model the labellers read titles through. All of them
run on this machine; none of them is reached over the internet. This file is the canonical answer to "how many models, which ones,
what does each one do" — `DOCUMENTATION/ARTIFACT_BUILDER.md` and the artifacts
cite it rather than restating it.

| # | Model | Size | Where it runs | What it decides |
|---|-------|------|---------------|-----------------|
| 1 | **Whisper `base`** | 74 M params | Apple GPU via `mlx-whisper`, or CPU via `faster-whisper` int8 | sound → words |
| 2 | **spaCy `en_core_web_sm`** | 13 MB | CPU, in-process | part of speech, named entities, sentence roots |
| 3 | **Llama 3.1 8B** (`llama3.1:8b`) | 8 B params, Q4 | Ollama on `localhost:11434` | meaning, and the judgement of meaning |

Set in `config.example.yaml` under `mlx_whisper.model`, hardcoded as
`spacy.load("en_core_web_sm")` in the rule parser, and `ollama.model`.

| 4 | **Event-category classifier** | logistic regression over word 1-2 grams ∪ char 3-5 grams ∪ the title's embedding (fallback: the same without the embedding) | CPU, in-process | a title → 1 of the trained categories |
| 5 | **Task-tag classifier** | one-vs-rest logistic regression on the title's embedding (fallback: word 1-2 ∪ char 3-5 grams) | CPU, in-process | a title → a SET of tags |
| 6 | **`nomic-embed-text`** | ~137 M params, ~275 MB | Ollama on `localhost:11434`, `/api/embed` | a title → a 768-number vector, for 4 and 5 only |

| 7 | **Apple's on-device model** (Foundation Models, iOS 26) | ~3 B params, Apple's | on the **phone**, only while the Mac can't be reached | a spoken command → provisional events / to-dos (the offline reader, DEVQA Q66) |

The **Translate tab** brings two of its own, used by nothing else and only on
the main computer: **Gemma 4 12B** (`gemma4:12b`, Ollama, background priority)
translates one sentence per call and, looking at a picture, says whether a
drawing is a signature; **Tesseract** (CPU, in-process, `features/translate/ocr.py`)
reads pages that are scans. Neither is loaded until a document needs it.

The **Ask tab** uses **Qwen 3.6 27B** or **Qwen 3 14B** (`qwen3.6:27b`,
`qwen3:14b`, Ollama) when installed, else model 3. It answers questions and
offers commands; it never parses one (`features/ask/chat.py`, `choose_model`).
Which card any model runs on: `DOCUMENTATION/GPU.md`.

Model 7 is the one model not on the Mac. It never decides anything final: the
phone books what it reads provisionally and the Mac re-reads every command
with models 1–3 when it is back, its reading winning (`assistant/offline/`).
What it is told is served by the Mac, so improving it is an edit to
`assistant/offline/spec.py`, not a reinstall.

Models 4 and 5 are new (2026-09-10) and are the reason this file no longer says
"three". They live in `assistant/engine/label/`, ship **off by default**
(`labels.model_event` / `labels.model_task`), and **stack behind the keyword
rules rather than replacing them** — the rules answer first and keep their
measured precision, and a model only fills a row they had no opinion about.

**They label on the phone too** (2026-09-30), with the Mac away: the phone
cannot run model 6, so it runs each artefact's n-gram half — served as data by
`GET /labels/model/<kind>` (`assistant/engine/label/export.py`), computed by
`LabelModel.swift` — exactly as the Mac does when ollama is down, and only as a
preview the Mac replaces on replay. `DOCUMENTATION/SYNC_PROTOCOL.md` has it.

**Two tiers.** A BASE model, identical for every user, fitted from committed
datasets that contain nobody's data and built automatically on first use. A
PERSONAL model on top of it, fitted from the labels *that* user has corrected,
never leaving their machine. `experiments/RESULTS.md` carries the numbers;
`ARCHITECTURE.md` in the same folder carries the design.

**Model 6 exists for labelling only** (DEVQA Q46, 2026-09-24). TF-IDF has no
semantic knowledge — character n-grams cannot know "kefir" is food — and label
Board 6 measured what that cost: the title's embedding was the one feature
that moved both classifiers on vocabulary the training never saw (+12 to +16
pt accuracy on held-out subjects; xgboost, char-only, word-only and frame
stripping all moved it 3 pt or less). It is called ONLY when the keyword rules
had no answer, through `assistant/engine/label/embed.py` and the same
`model_protocol.hold()` gate as model 3, and **any failure falls back to the
n-gram classifier** that shipped before it — ollama down, slow (3 s cap, then a
30 s cooldown), or `MACALENDAR_LLM_DISABLED`. It is kept resident for 30
minutes after use (`keep_alive`). The 2026-09-10 note that pulling it "needs
the network" was true once; it is now pulled, and nothing reaches the network
at run time.

Retrieval of past commands is still lexical — 0.6 × Jaccard over word sets +
0.4 × `SequenceMatcher` ratio — and does not use model 6. That remains a
deliberate choice for a corpus of a few hundred short strings.

Labelling **is** done by models now (4 and 5 above), with the keyword scoring in
`assistant/actions/calendar/categories.py` and `assistant/actions/todo/tagging.py`
kept in front of them as the high-precision first answer. Handing labelling to
model 3 — the LLM — was the open idea this replaced, and it is not the shape
that shipped: a classifier that runs in microseconds on CPU beats an 8B call for
a decision this small.

## The jobs model 3 does, in the engine

One model, one loaded copy (`keep_alive: -1`, warmed at startup), several
different prompts, all issued from `assistant/engine/`, never from the old
`assistant/intent/parser.py` call sites that pre-date it:

| Job | Entry point | When | Blocking? |
|-----|-------------|------|-----------|
| **Item rescue — cold parse / hybrid fill** | `IntentParser.parse` / `parse_with_context`, called from `llmjudge/rescue.py::_ask_the_model` | once per item FastRule DEFERRED (job 0 of the judge — parsing what the rules could not build), given FastRule's partial parse when there is one | yes — foreground deep track |
| **Judge's model-tier rewrite** | `rewrite.rewrite_with_model`, called from `rewrite_for_retry` | the deterministic tier of the loop-back has nothing NEW to say (string already tried, or an `unsplit_subject` finding) | yes — foreground deep track |
| **Title naming** | `fix_title_async` | behind a fast-track commit, only when the created event's title is a bare placeholder ("meeting") | no — background thread (`_start_background_verify`) |
| **Escalation re-parse** | `IntentParser.parse`, again | an action matched nothing (`TargetNotFound`) — e.g. "complete X" where X isn't a task (`engine/__init__.py::_recheck_not_found`) | yes |

Two jobs this table used to list, `verify_fast_path_async` and
`verify_actions_async`, are **dead** — `grep -rn` for either name outside
`assistant/intent/parser.py` (where they are still defined) returns nothing.
The engine's judge (`llmjudge/`) replaced both with a deterministic,
no-model-call check; see CLAUDE.md, "And LLMJudge makes no model call at all".

Only the item-rescue and judge-rewrite jobs are on the path between speaking
and seeing the result on the deep track; title naming runs after the record
exists, which is why its latency is not a user-facing cost.

Structured output is enforced with Ollama's `format` JSON schema on the parse
calls (`_call_ollama(sys, user, schema)`); the verify calls use a looser
free-JSON call (`_call_ollama_verify`) and are parsed defensively.

`ollama.verify_model` exists so the self-check can be pointed at a *stronger*
model than the parser — it is `null` today, meaning both jobs use 8B. If the
harness ever shows the self-check is the weak link, that is the knob.

## The three routing classifiers (`assistant/intent/classifier.py`)

All three share one `LogisticModel` object — features, fit, predict-with-
margin, per-class P/R/F1 — because the same regression previously existed in
four copies. **Fitted** with scikit-learn (a DEV dependency only: L-BFGS, L2,
class-balanced); **inference** is a hand-written dot product over JSON
weights, so the shipped engine imports no ML stack and stays inside
FastRule's ~50ms budget. Weights are fitted on TRAIN halves only and
committed like any other constant.

| model | decides | test-half macro-F1 | where it runs |
|---|---|---|---|
| **atomicity** | one item, or several? | 87.6 (compound recall 87.9%) | layer 0 — it LEADS, the rule gates override for their own catches |
| operation | new / edit / remove / complete / query | 72.4 | the routing fallthrough, behind margin floors |
| kind | event or task | 85.7 | the routing fallthrough, behind margin floors |

Measured lesson: the atomicity model was wired as a last resort and the
layer containing it scored WORSE than the model alone (compound recall 68.8%
vs 83.4%) — good pieces wired timidly perform like bad pieces.

## The kind router — event or to-do, "basic rules, otherwise model" (shipped 2026-09-24)

`assistant/engine/decompose_validate/kind_router.py`, run first inside
decompose_validate. The segmentation tagger's own readers and the rulings'
regexes (a stated clock, an encounter with a person, a named to-do list,
"remind me to <verb>"…) decide whenever one fires; only on the tagger's
catch-all path does a scikit-learn logistic regression over the words' shape
(`models/kind_router.joblib`, loaded with joblib, no model server) decide. It
can never overturn a rule. Measured with the rule layer ISOLATED on and off
(`experiments/kind_router_board.py`, 2026-09-24 23:19, per source and split):

| arm | FastRule test (905) | v2 test (4,704) | segmentation test (1,397) | real usage (54) | rulings (53) |
|---|---|---|---|---|---|
| rules alone (the tagger) | 88.5% | 98.0% | 96.9% | 96.3% | 53/53 |
| words only (no rule, not even as an input) | 94.7% | 99.5% | 94.6% | 96.3% | 52/53 |
| model alone (rules off; reads the tagger's verdict as a feature) | 97.0% | 99.9% | 95.8% | 96.3% | 53/53 |
| **rules, otherwise model (shipped)** | **96.8%** | **99.1%** | **97.2%** | 96.3% | 53/53 |

The shipped router is the only arm that is best or within 0.8 pt of best on
every set and breaks no ruling; the model alone edges it on the two generated
sets and loses 1.4 pt on the segmentation corpus, the one built by hand.

## The kind scorer — the stack's first TRAINED component (K1, status: experiment)

A 16-weight logistic regression for the event-vs-task kind decision
(Q8, Gil-approved 2026-09-07). Not a neural model: the features are the
segment stage's own regexes (clock, dated, remindish, occasion, encounter,
list-words, …) plus a few lexical cues, the output is P(kind = event), and
the fit is `scripts/kind_classifier_experiment.py`'s pure-python gradient
descent — no sklearn, no runtime dependency, weights printed and versioned
like any other constant. Measured: **99.0% dev / 98.5% held-out**
kind-accuracy vs the deterministic chain's 71.5/67.8 on 1,495 labeled
create rows.

**Status: experiment passed, NOT yet wired.** K2 (a registered deep cycle)
wires it into segment as the arbiter ONLY where the pinned convention rules
are silent — Gil's rulings stay authoritative; the scorer replaces the blind
fallthrough. K1b first retrains on the full 2,699-row train pool. Until K2
lands, ENGINE.md and FEATURES.md intentionally do not list it (they document
the shipped engine).

## Approach — why it is shaped this way

**Rules first, model second, a deterministic reviewer behind a confident
answer.** The rule parser is not a fallback for when the LLM is down; it is
the fast path (FastRule), and it handles the majority of commands with no
model call at all. The 8B model exists for the sentences the rules cannot
build (item rescue) or split (the judge's loop-back) — and, separately, a
confident fast-track answer is checked behind the reply by `llmjudge`, which
makes **no model call** of its own (retired 2026-09-10, CLAUDE.md); the one
model step folded into that review is narrow — renaming a placeholder title
(`fix_title_async`). `self_check_apply` (`config.example.yaml`) still carries
the measurement that keeps a destructive finding from that review advisory
rather than auto-applied: 0 fixed, 1 broken. (`verify_fast_path` is a dead
config key from the old, model-based self-check this replaced — see
SYSTEM_MAC.md.)

**Small models, chosen for the machine.** Whisper `base` and an 8B parser are
both several steps down from what is available. The constraint is that the whole
thing has to sit resident on a laptop that is also being used for other work —
`keep_alive: -1` means the 8B model never unloads, and that is only tolerable
because it is 8B.

**One brain.** Both the Mac GUI and the iPhone POST to `assistant.api`; neither
runs a parser of its own. Everything above happens exactly once, in one process,
regardless of which device was spoken to.
