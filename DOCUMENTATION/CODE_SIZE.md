# Code size, by category

<!-- code-stats: {"total_files": 1328, "total_lines": 328911} -->
**Generated — do not edit by hand.** It describes `main` only: `.github/workflows/code-size.yml` refreshes it once a day when `main` has changed, adding a History row whenever the numbers moved; branches leave it alone so pull requests never conflict on it. By hand: `python -m scripts.code_stats --write`; `--check` says whether it is current.

**328,911 lines of source across 1328 files.** Of that, **202,846 lines are the live product** — the rest is tests, the retired brain, the measurement boards and the dataset tooling.

| category | files | lines |
|---|---:|---:|
| Test code | 499 | 87,362 |
| Actions, storage & domain (DB, config, observance, .ics) | 341 | 67,287 |
| iOS application | 178 | 58,495 |
| Mac application (calendar GUI) | 69 | 37,481 |
| Engine (the brain, shipped path) | 63 | 22,345 |
| Engine experiments & boards (not in the answer path) | 61 | 22,212 |
| Dataset & measurement tooling | 65 | 16,491 |
| Microphone / speech (record, STT, TTS) | 21 | 5,274 |
| Review panel (Mac card + iOS timeline) | 6 | 4,715 |
| Model / Ollama code | 12 | 3,271 |
| API server (the front door) | 7 | 2,537 |
| Launch scripts | 6 | 1,441 |
| **TOTAL** | **1328** | **328,911** |

### By language

| | files | lines |
|---|---:|---:|
| Python | 1127 | 265,191 |
| Swift | 186 | 62,093 |
| shell | 13 | 1,428 |
| launch script | 2 | 199 |

Not counted above, and deliberately so:

- **Data** — the utterance corpus, fitted weights and fixtures: 135,652 lines across 323 files. Bigger than the code, and not written by hand.
- **Prose** — markdown and the published HTML explainers: 50,199 lines across 98 files.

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
| 2026-12-12 | `bf444be` | 1273 | 312,851 | +14,099 lines, +59 files since 2026-12-09 |
| 2026-12-13 | `c8f79f8` | 1277 | 314,510 | +1,659 lines, +4 files since 2026-12-12 |
| 2026-12-14 | `747f6fd` | 1285 | 316,343 | +1,833 lines, +8 files since 2026-12-13 |
| 2026-12-15 | `082c82a` | 1293 | 317,535 | +1,192 lines, +8 files since 2026-12-14 |
| 2026-12-16 | `c205b21` | 1295 | 318,592 | +1,057 lines, +2 files since 2026-12-15 |
| 2026-12-18 | `c179aa6` | 1297 | 320,016 | +1,424 lines, +2 files since 2026-12-16 |
| 2026-12-20 | `dd04f24` | 1306 | 323,393 | +3,377 lines, +9 files since 2026-12-18 |
| 2026-12-22 | `ffdba73` | 1328 | 328,911 | +5,518 lines, +22 files since 2026-12-20 |
