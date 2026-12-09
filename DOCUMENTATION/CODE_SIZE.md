# Code size, by category

<!-- code-stats: {"total_files": 1214, "total_lines": 298752} -->
**Generated — do not edit by hand.** It describes `main` only: `.github/workflows/code-size.yml` refreshes it once a day when `main` has changed, adding a History row whenever the numbers moved; branches leave it alone so pull requests never conflict on it. By hand: `python -m scripts.code_stats --write`; `--check` says whether it is current.

**298,752 lines of source across 1214 files.** Of that, **174,801 lines are the live product** — the rest is tests, the retired brain, the measurement boards and the dataset tooling.

| category | files | lines |
|---|---:|---:|
| Test code | 448 | 74,675 |
| iOS application | 171 | 54,759 |
| Actions, storage & domain (DB, config, observance, .ics) | 261 | 49,245 |
| Mac application (calendar GUI) | 59 | 31,475 |
| Engine experiments & boards (not in the answer path) | 74 | 24,780 |
| Engine (the brain, shipped path) | 63 | 22,439 |
| Dataset & measurement tooling | 69 | 16,878 |
| Retired (old brain, kept on purpose) | 17 | 7,618 |
| Microphone / speech (record, STT, TTS) | 20 | 5,141 |
| Review panel (Mac card + iOS timeline) | 6 | 4,537 |
| Model / Ollama code | 12 | 3,265 |
| API server (the front door) | 7 | 2,500 |
| Launch scripts | 7 | 1,440 |
| **TOTAL** | **1214** | **298,752** |

### By language

| | files | lines |
|---|---:|---:|
| Python | 1019 | 238,662 |
| Swift | 179 | 58,438 |
| shell | 14 | 1,453 |
| launch script | 2 | 199 |

Not counted above, and deliberately so:

- **Data** — the utterance corpus, fitted weights and fixtures: 346,657 lines across 412 files. Bigger than the code, and not written by hand.
- **Prose** — markdown and the published HTML explainers: 55,770 lines across 134 files.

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
| 2026-12-04 | `72ef33a` | 1183 | 289,432 | +4,716 lines, +14 files since 2026-12-02 |
| 2026-12-05 | `b4130b7` | 1183 | 289,540 | +108 lines, +0 files since 2026-12-04 |
| 2026-12-06 | `f11906c` | 1194 | 292,082 | +2,542 lines, +11 files since 2026-12-05 |
| 2026-12-07 | `ab1f5c4` | 1205 | 295,107 | +3,025 lines, +11 files since 2026-12-06 |
| 2026-12-08 | `a562d85` | 1212 | 298,007 | +2,900 lines, +7 files since 2026-12-07 |
| 2026-12-09 | `6f6184a` | 1214 | 298,752 | +745 lines, +2 files since 2026-12-08 |
