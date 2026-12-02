# Code size, by category

<!-- code-stats: {"total_files": 1169, "total_lines": 284716} -->
**Generated — do not edit by hand.** It describes `main` only: `.github/workflows/code-size.yml` refreshes it once a day when `main` has changed, adding a History row whenever the numbers moved; branches leave it alone so pull requests never conflict on it. By hand: `python -m scripts.code_stats --write`; `--check` says whether it is current.

**284,716 lines of source across 1169 files.** Of that, **165,490 lines are the live product** — the rest is tests, the retired brain, the measurement boards and the dataset tooling.

| category | files | lines |
|---|---:|---:|
| Test code | 416 | 70,049 |
| iOS application | 170 | 52,121 |
| Actions, storage & domain (DB, config, observance, .ics) | 251 | 45,485 |
| Mac application (calendar GUI) | 58 | 28,762 |
| Engine experiments & boards (not in the answer path) | 74 | 24,774 |
| Engine (the brain, shipped path) | 63 | 22,262 |
| Dataset & measurement tooling | 68 | 16,785 |
| Retired (old brain, kept on purpose) | 17 | 7,618 |
| Microphone / speech (record, STT, TTS) | 20 | 5,141 |
| Review panel (Mac card + iOS timeline) | 6 | 4,537 |
| Model / Ollama code | 12 | 3,265 |
| API server (the front door) | 7 | 2,495 |
| Launch scripts | 7 | 1,422 |
| **TOTAL** | **1169** | **284,716** |

### By language

| | files | lines |
|---|---:|---:|
| Python | 976 | 227,346 |
| Swift | 178 | 55,800 |
| shell | 13 | 1,371 |
| launch script | 2 | 199 |

Not counted above, and deliberately so:

- **Data** — the utterance corpus, fitted weights and fixtures: 346,541 lines across 412 files. Bigger than the code, and not written by hand.
- **Prose** — markdown and the published HTML explainers: 55,581 lines across 134 files.

### How the categories are drawn

Every tracked source file lands in exactly one category, so the rows sum to the total and nothing is double counted. The rules live in `scripts/code_stats.py`'s `category()`; the arguable ones:

- `llmjudge/` and `llmseg/` count as **Model**, not Engine — they are stages that exist to call the model.
- `intent/` (rule parser, classifiers, command memory) counts as **Engine**.
- iOS `Voice/` and `VoiceButton.swift` count as **Microphone**, not iOS.
- `trace.py` / `trace_bus.py` count as **Review panel** — they exist to feed it.
- A stage folder's `experiments/`, `datasets/` and `eval_metrics/` are **boards**, not the shipped engine.

### History

One row per daily refresh that moved the numbers, newest last (`git log -- DOCUMENTATION/CODE_SIZE.md` has the same steps).

| date | commit | files | lines | change |
|---|---|---:|---:|---|
| 2026-12-01 | `9e47aa5` | 1109 | 275,728 | first row |
| 2026-12-02 | `8faf01e` | 1169 | 284,716 | +8,988 lines, +60 files since 2026-12-01 |
