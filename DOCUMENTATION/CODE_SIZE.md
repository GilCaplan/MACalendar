# Code size, by category

<!-- code-stats: {"total_files": 1011, "total_lines": 259752} -->
**Generated — do not edit by hand.** The pre-commit hook (`python -m scripts.code_stats --install-hook`) rewrites this whenever the numbers move, so it describes the commit it ships in. By hand: `python -m scripts.code_stats --write`; `--check` says whether it is current, and `tests/unit/test_code_size.py` fails once it is more than 2% out.

**259,752 lines of source across 1011 files.** Of that, **153,337 lines are the live product** — the rest is tests, the retired brain, the measurement boards and the dataset tooling.

| category | files | lines |
|---|---:|---:|
| Test code | 319 | 58,075 |
| iOS application | 162 | 50,101 |
| Actions, storage & domain (DB, config, observance, .ics) | 210 | 34,482 |
| Mac application (calendar GUI) | 51 | 30,072 |
| Engine experiments & boards (not in the answer path) | 73 | 24,648 |
| Engine (the brain, shipped path) | 62 | 22,131 |
| Dataset & measurement tooling | 65 | 16,074 |
| Retired (old brain, kept on purpose) | 17 | 7,618 |
| Microphone / speech (record, STT, TTS) | 20 | 5,019 |
| Review panel (Mac card + iOS timeline) | 6 | 4,490 |
| Model / Ollama code | 12 | 3,265 |
| API server (the front door) | 7 | 2,445 |
| Launch scripts | 7 | 1,332 |
| **TOTAL** | **1011** | **259,752** |

### By language

| | files | lines |
|---|---:|---:|
| Python | 827 | 204,795 |
| Swift | 170 | 53,764 |
| shell | 12 | 994 |
| launch script | 2 | 199 |

Not counted above, and deliberately so:

- **Data** — the utterance corpus, fitted weights and fixtures: 346,072 lines across 402 files. Bigger than the code, and not written by hand.
- **Prose** — markdown and the published HTML explainers: 54,695 lines across 131 files.

### How the categories are drawn

Every tracked source file lands in exactly one category, so the rows sum to the total and nothing is double counted. The rules live in `scripts/code_stats.py`'s `category()`; the arguable ones:

- `llmjudge/` and `llmseg/` count as **Model**, not Engine — they are stages that exist to call the model.
- `intent/` (rule parser, classifiers, command memory) counts as **Engine**.
- iOS `Voice/` and `VoiceButton.swift` count as **Microphone**, not iOS.
- `trace.py` / `trace_bus.py` count as **Review panel** — they exist to feed it.
- A stage folder's `experiments/`, `datasets/` and `eval_metrics/` are **boards**, not the shipped engine.
