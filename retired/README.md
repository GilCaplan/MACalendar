# Removed from main, kept at a tag

Old versions of the engine, finished experiments and old board results were
removed from `main` on 2026-12-21 to keep it small. Nothing was lost: all of it
is at the tag **`engine-lab-2026-12`**, which is protected on GitHub.

If a comment or doc names a path that is not on `main`, look for it there.

## Getting something back

    git fetch origin tag engine-lab-2026-12

    # look, without changing anything
    git ls-tree -r --name-only engine-lab-2026-12 retired/
    git show engine-lab-2026-12:retired/old-brain-v1/README.md

    # bring one file or folder back into this checkout
    git checkout engine-lab-2026-12 -- retired/fastrule-v1

    # open the whole project as it was, in its own folder
    git worktree add ../engine-lab engine-lab-2026-12

An experiment measures the engine beside it. Run from the worktree, it measures
the engine of December 2026; bring the file back to `main` to measure today's.

## What was removed

### Old versions (`retired/`)

| Folder at the tag | What it was |
|---|---|
| `retired/old-brain-v1/` | the assistant before the engine |
| `retired/deepsystem/` | the design of the first deep track |
| `retired/fastrule-v1/` | the first FastRule |
| `retired/segmentation-old-seg/` | the segmenter before FastSeg |
| `retired/decompose-validate-v1/` | the first decompose and validate stage |
| `retired/llmjudge-grounding-call/` | the judge's own model call, which changed no outcome |
| `retired/jude-bridge-v1/` | the first Jude integration |
| `retired/rumps-menu-bar/` | the first menu bar app |
| `assistant/confirmation/` | the dialog that asked before a command ran; not called since the API parses and runs every command (removed 2026-12-24) |
| `NMT` and `Hybrid` in `assistant/features/translate/translators.py`, and its many-at-once call (`_ask`) | a separate translation model for unmarked passages, and twelve passages in one question; never switched on, and the second put answers on the wrong passage (removed 2026-12-25; the bake-off keeps its own engines) |

### One-off experiments

| File at the tag | What it looked at |
|---|---|
| `assistant/engine/fastrule/experiments/b1_ceiling.py` | the most FastRule could handle |
| `assistant/engine/fastrule/experiments/b3_live_chain.py` | FastRule in the live chain |
| `assistant/engine/label/experiments/embed_latency.py` | embedding speed |
| `assistant/engine/label/experiments/event_fallback_bar.py` | the event label fallback bar (kept at 0.35) |
| `assistant/engine/label/experiments/label_board.py` | an early label board |
| `assistant/engine/llmjudge/experiments/handcrafted_board.py` | the judge on handwritten cases |
| `assistant/engine/llmjudge/experiments/x1_variants.py` | ways to write the retry text |
| `assistant/engine/segmentation/experiments/batch_sizing.py` | how many asks to give the model at once |
| `assistant/engine/segmentation/experiments/gate_sizing.py` | sizing the segmentation gate |
| `assistant/engine/segmentation/experiments/pos_sizing.py` | sizing part-of-speech rules |
| `assistant/engine/segmentation/experiments/tag_head.py` | a trained tag classifier |
| `assistant/engine/segmentation/experiments/tag_structural.py` | structural tag rules |
| `assistant/engine/segmentation/experiments/verb_vectors.py` | verb embeddings |
| `scripts/deep_rescue.py` | comparing two dataset runs |
| `scripts/dedup_todos.py` | one-time cleanup of the duplicate tasks a test leak made (2026-09; the leak is closed) |
| `scripts/ios_add_files.py` | adding Swift files to the iPhone project; replaced by `scripts/xcode_add.py` |
| `scripts/seed_memory_from_history.py` | one-time command memory seeding |
| `scripts/vocab_threshold_sweep.py` | vocabulary match thresholds |

### Old plans (2026-12-22, 2026-12-24)

| File at the tag | What it was | Where what still holds went |
|---|---|---|
| `DOCUMENTATION/ENGINE_AUDIT.md` | the engine audit of 2026-09-07 | open findings and what to protect: `assistant/engine/ARCHITECTURE.md` |
| `DOCUMENTATION/experiments/FASTRULE_RESEARCH.md` | the parsing and segmentation research sweep, with sources | its ideas became the R-entries in `dataset/HYPOTHESES.md` |
| `DOCUMENTATION/NOTIFICATIONS_PLAN.md` | the notifications plan (phases 1 to 5) | what shipped: `DOCUMENTATION/FEATURES.md`; its rulings: DEVQA Q4 to Q6; snooze is still open: DEVQA Q17 |
| `DOCUMENTATION/ENGINE_RESTRUCTURE.md` | the checklist that gave each engine stage its folder (done 2026-09-08) | the layout as it is: `assistant/engine/ARCHITECTURE.md` |
| `DOCUMENTATION/FASTRULE2_DESIGN.md` | the FastRule v2 proposal (superseded 2026-09-09, DEVQA Q11) | `assistant/engine/fastrule/PLAN.md` |

Findings that were written up are still on `main`, in that stage's
`experiments/RESULTS.md` or `ARCHITECTURE.md`, or in `dataset/RESULTS.md`.

### Old results

- `assistant/engine/*/experiments/runs/`: every judge, Board D and kind-router
  run except the latest full one of each, which stays as the comparison point.
- `DOCUMENTATION/experiments/memory_scaling/`: raw runs, and its copies of the
  data now read from `dataset/inputs/`.
- `DOCUMENTATION/experiments/engine_compare/`: scored runs from the early cycles.
- `DOCUMENTATION/experiments/checkpoints/logs/`.

### Data that comes back on its own (2026-12-22)

Two big LLMJudge v2 files left `main` but are still read by boards and tests.
They come back by themselves when something asks for them, each checked
against its md5 (`scripts/dataset_tiers.py`, `RESTORE`):

| File | How it comes back |
|---|---|
| `assistant/engine/llmjudge/datasets/v2/commands_v2.jsonl` (8.9 MB) | rebuilt by `generate_v2.py`, byte for byte, in about a second |
| `assistant/engine/llmjudge/datasets/v2/judge_cases_v2.jsonl` (8.3 MB) | copied from the tag `engine-lab-2026-12` |

By hand: `python -m scripts.dataset_tiers --restore commands_v2 judge_v2`.
Both are gitignored, so a restored copy never goes back into a commit.

## Still on main

The current board for each stage, the data sets those boards and the tests
read, the label data the Teach tab retrains from, and every `RESULTS.md`.
