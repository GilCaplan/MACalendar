# scripts/: what each one is for

Every file here, grouped by job. Run a Python one as `python -m scripts.<name>`
from the repo root with the project venv (`./.venv/bin/python`). The files stay
flat in one folder on purpose: CI, the installer, the tests and the docs call
them by these paths. `tests/unit/test_scripts_index.py` fails when a script is
added or removed without updating this page.

Scripts that are no longer used are kept at the tag `engine-lab-2026-12`
(see `retired/README.md`).

## Tests and checks

| Script | What it does |
|---|---|
| `run_tests.sh` | the whole suite the way CI runs it; `PART=core\|ui\|phone\|mac`, `SHARD=i/N` |
| `check_installer.sh` | the installer's fast check, under a minute |
| `install_test.sh` | a real install in a clean container (or here, in a scratch home), without the big model |
| `ios_launch_check.sh` | builds the phone app for the simulator and opens it twice (Mac) |
| `offline_sync_check.sh` | the phone's offline, then reconnect, cycle against a real Mac |
| `engine_stage_check.py` | one engine stage in isolation, against the local model |
| `engine_pipeline_check.py` | the shape each stage hands to the next, end to end |
| `test_stt.py` | speech to text, by hand |
| `test_graph.py` | creates one test event through Microsoft Graph, by hand |

## Engine boards (measure one stage, or the whole chain)

| Script | What it measures |
|---|---|
| `atomicity_board.py` | the atomicity decision, on both datasets |
| `atomizer_board.py` | segment and decompose together |
| `kind_board.py` | the event or to-do decision |
| `cross_store_board.py` | whether a change finds its target on the other list |
| `dv_invariance.py` | decompose and validate, on its own |
| `invariance_board.py` | the same answer wherever the time phrase sits |
| `field_quality.py` | whether created items carry the right contents |
| `named_days_bench.py` | holidays and named days landing on the right date |
| `vocab_repair_bench.py` | multi-word vocabulary repair |
| `persona_board.py` | the fast track per persona, and the spread |
| `realspeech_board.py` | FastRule on the real-speech set |
| `real_usage_board.py` | replays real commands against their verdicts |
| `phone_engine_board.py` | the phone's own reader, with no Mac |
| `reading_parity.py` | the phone's daily reading against the hub's |
| `calibration.py` | whether the routing threshold is in the right place |
| `audit_assistant.py` | the hand-written regression floor |
| `benchmark_models.py` | Ollama models on accuracy and speed |
| `bench_calendar_reads.py` | calendar read speed at 200 / 2,000 / 20,000 events |

## The verification loop (dataset runs)

| Script | What it does |
|---|---|
| `engine_dataset_compare.py` | replays the verification dataset through the engine |
| `score_dataset_run.py` | scores a run's database against the ground truth |
| `audit_dataset_conventions.py` | checks the dataset against the product's conventions |
| `rescore_runs.py` | rescores archived runs with today's scorer |
| `archive_run.py` | keeps a run's files so it can be scored again |
| `checkpoint_sweep.py` | one dataset through several tagged checkpoints |
| `sweep_monitor.py` | watches a sweep and archives it as it goes |
| `run_board.py` | the full metric board for a loop run |
| `plot_loop.py` | plots the loop's history |
| `ask_review.py` | the Ask tab's weekly review: answers marked wrong, the flag rate, each with its question |
| `weekly_review.py` | the weekly real-usage review, from the command memory |
| `weekly_review.sh` | runs it every Wednesday (launchd, Mac) |

## Datasets and generators

| Script | What it makes |
|---|---|
| `dataset_tiers.py` | the size tiers, and restores data kept out of the tree |
| `gen_personas.py` | the persona test sets |
| `gen_realspeech.py` | the real-speech set |
| `build_memory_scaling_pool.py` | the command-memory retrieval pool |
| `fetch_hwu64_sample.py` | the public phrasing sample that pool is built from (once) |
| `fetch_zmanim_reference.py` | reference sundown times for the observance check (once) |
| `fit_route_models.py` | the routing models' weights file |
| `todo_tag_census.py` | how to-dos are tagged, as counts only |

## Generated files and pictures (never edit their output by hand)

| Script | What it writes |
|---|---|
| `gen_api_reference.py` | `DOCUMENTATION/API_REFERENCE.md` (CI checks it) |
| `code_stats.py` | `DOCUMENTATION/CODE_SIZE.md` (daily, on main only) |
| `gen_explorer_demos.py` | the explorer page's live examples |
| `gen_ingest_demo.py` | the explorer page's ingest walkthrough |
| `system_pages.py` | what changed since each published system page was checked; `--site` copies them to the website; `--code` copies the lines of code they show |
| `gen_magic_words.py` | `assistant/magic/words.json`, from the phone's list |
| `gen_phone_rules.py` | the phone's default rules (`DefaultRules.swift`) |
| `gen_title_icons_swift.py` | the phone's copy of the title icons |
| `sync_icons.py` | copies the icons from the shared graphics library |
| `shoot_explorer.py` | screenshots of the explorer page |
| `shoot_panel.py` | screenshots of the thinking panel on a real trace |
| `hud_demo.py` | streams a made-up command to the thinking card, to watch it |

## Phone and apps

| Script | What it does |
|---|---|
| `new_feature.py` | scaffolds a new tab: every file and registration line |
| `xcode_add.py` | adds Swift files to the iPhone project; `--check` lists missing ones |
| `build_apps.sh` | builds every launcher app into one folder |
| `build_hud_app.sh` | rebuilds the HUD app |
| `macalendar-autoreload.sh` | reinstalls the iPhone app on a timer (Mac) |

## Accounts and one-time setup

| Script | What it does |
|---|---|
| `set_password.py` | sets a user's password from the terminal (the admin's override) |
| `setup_auth.py` | one-time Microsoft sign-in |
| `migrate_users.py` | moves data into the per-user folders, or back |
| `seed_running_plan.py` | puts a training block into the calendar |
| `flashcards_english.py` | adds English translations to flashcards that lack one |

## Other

| Path | What it is |
|---|---|
| `hooks/` | the git pre-commit hook |
