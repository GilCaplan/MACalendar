# MACalendar — a private, voice-driven calendar and assistant

You speak to your computer, iPhone or iPad — *"dentist tomorrow at 4, and
remind me to buy milk"* — and one **brain** on your own computer understands
the command and updates the calendar and the to-do list. Speech recognition,
language understanding and storage all run locally: no cloud account, no
cloud service, no telemetry. Several people can share one install, each with
their own calendar, to-dos and learning.

> [!IMPORTANT]
> **To install: [INSTALL.md](INSTALL.md)** — one file that does everything, an
> AI agent following [install/FOR_AI_AGENTS.md](install/FOR_AI_AGENTS.md), or
> every step by hand. [Requirements](#requirements) are below.

## What it is

- **A calendar and to-do list you talk to.** Events, to-dos, repeating series,
  moves, renames and deletes, several in one sentence. A clear single ask is
  answered by rules in about 50 ms; anything harder goes to a local language
  model.
- **One brain, many devices.** The brain (`assistant.api` + `assistant/engine/`)
  runs on one computer, the **hub**: a Mac or a Linux PC. The desktop calendar
  and the iPhone / iPad apps are clients of it. Phones join by scanning a QR
  code and reach the hub over Wi-Fi at home and over Tailscale when away.
- **It keeps working without the hub.** The phone keeps a full copy and a
  queue. On iOS 26 it reads a command itself with Apple's on-device model, and
  the hub's reading replaces it when it is back. A phone can also run alone,
  with no computer at all.
- **Tabs beyond the calendar.** Every tab is called MAC and its name, with MAC
  in one colour you can change: MACalendar, MACTasks, MACTimer and MACAccount
  by default; MACoursework, MACWorkout, MACFlashcards, MACTranslate (documents,
  translated locally), MACRanker, MACTeach, MACJude (a Judaic study assistant)
  and MAChatbot (questions about your own days) can be switched on in
  Settings ▸ Tabs. Each one is described in
  **[DOCUMENTATION/FEATURES.md](DOCUMENTATION/FEATURES.md)**, the full catalog.
- **Made for a Jewish calendar.** Hebrew dates and holidays, Shabbat and yom
  tov times drawn on the Day and Week views from sundown at your location, and
  repeating series that skip Shabbat and yom tov (except meals, and a series
  you put on Shabbat on purpose).
- **Other calendars, if you want them.** Google Calendar and Outlook both
  ways, or any read-only calendar link
  ([CALENDAR_SYNC.md](DOCUMENTATION/CALENDAR_SYNC.md)). Nothing is contacted
  until you connect one.
- **Spare computers can help.** A second machine can lend the hub its model
  (a *model helper*), and Settings ▸ GPU chooses which graphics card each model
  runs on.

## How it fits together

![MACalendar assistant architecture](DOCUMENTATION/img/assistant-architecture.svg)

The hub runs four processes:

| Process | What it is |
|---|---|
| `ollama serve` | the local models, on `localhost:11434` |
| `python -m assistant.api` | **the brain**: every command from every device comes here |
| `python -m assistant.thinking_hud` | a small always-on-top card showing what the brain did, step by step |
| `python -m assistant.main` | the desktop calendar window |

**MACalendar Server** (`python -m assistant.host`) is the menu-bar / tray app
that starts the model and the brain and pairs phones. A command spoken to the
desktop app and one spoken to the phone take the same path and get the same
answer, because there is only one parser. The system in depth:
[DOCUMENTATION/SYSTEM.md](DOCUMENTATION/SYSTEM.md); the desktop side, the HUD and
its History view: [SYSTEM_MAC.md](DOCUMENTATION/SYSTEM_MAC.md).

### How a command is understood

The speech becomes text on the device that heard it (Whisper on the hub's GPU,
Apple's on-device recogniser on the phone) and goes to the brain's **engine**:

1. **Ingest** repairs the words: the stop word, fillers and stutters, misheard
   command words, and your own vocabulary of names and places.
2. A **front door** (FastRule, rules only) answers a single clear ask at once:
   "book the dentist tomorrow at 4pm" never waits for a model.
3. Anything else takes the **deep track**. **Segmentation** cuts the command
   into separate asks; **decompose_validate** settles event or to-do and
   resolves dates, times and repeats; **FastRule** turns each item into one
   object.
4. **LLMJudge** checks every field against the words you said, in code. The
   local model (Llama 3.1 8B on Ollama) is asked only to read what the rules
   could not build.
5. **Commit** is the only write. It also labels the row (category, to-do tags).

Every command is remembered with what it did, and **Review commands** asks
whether it was right. Your answers are what the engine is measured against,
and nothing leaves your computer. The engine map:
[assistant/engine/ARCHITECTURE.md](assistant/engine/ARCHITECTURE.md). How it is
improved against 3,000 real utterances:
[DOCUMENTATION/SELF_IMPROVEMENT.md](DOCUMENTATION/SELF_IMPROVEMENT.md).

### Where the language models are

Four parts of MACalendar use a language model, all on your own computer. The
purple steps are the model; every other step is ordinary code. The rule is the
same in all four: **code gathers the facts, the model does the one thing code
cannot, and code checks the result.**

<table>
<tr><td colspan="2"><img src="DOCUMENTATION/img/llm-engine.svg" alt="The engine's six steps, one of them a language model" width="100%"></td></tr>
<tr><td width="50%" valign="top"><b>The model</b><br>Reads an ask only when the rules could not.</td><td width="50%" valign="top"><b>The code</b><br>Splits, dates, checks and saves. A clear command never waits for a model.<br>Every device has its own copy: the iPhone answers first, the main computer checks it.<br><a href="assistant/engine/ARCHITECTURE.md">The engine's map</a></td></tr>
<tr><td colspan="2"><img src="DOCUMENTATION/img/llm-translate.svg" alt="MACTranslate's six steps, one of them a language model" width="100%"></td></tr>
<tr><td width="50%" valign="top"><b>The model</b><br>Translates one passage at a time. It also says whether a small drawing is a signature.</td><td width="50%" valign="top"><b>The code</b><br>Takes the text out, checks it, and puts it back where it was.<br><a href="assistant/features/translate/">The code</a></td></tr>
<tr><td colspan="2"><img src="DOCUMENTATION/img/llm-chat.svg" alt="MAChat's six steps, two of them a language model" width="100%"></td></tr>
<tr><td width="50%" valign="top"><b>The model</b><br>Chooses which look-ups to run, then writes the answer.</td><td width="50%" valign="top"><b>The code</b><br>Runs the look-ups, does the sums and checks the times. An answer in another language is written in English, then translated around its names and times.<br><a href="assistant/features/ask/">The code</a></td></tr>
<tr><td colspan="2"><img src="DOCUMENTATION/img/llm-photos.svg" alt="Photo Finder's six steps, one of them a language model" width="100%"></td></tr>
<tr><td width="50%" valign="top"><b>The model</b><br>Turns your request into a filter.</td><td width="50%" valign="top"><b>The code</b><br>Validates it, searches and ranks. Without the model, rules fill the filter.<br><a href="assistant/photos/DECISION.md">The design and its limits</a></td></tr>
</table>

**See them move**: how each one works and what it is made of, as simple or as close to the code as you want:
[the calendar engine](https://gilcaplan.github.io/macalendar/engine.html), with your
devices and the graphics card ·
[MACTranslate](https://gilcaplan.github.io/macalendar/mactranslate.html) ·
[MAChat](https://gilcaplan.github.io/macalendar/machat.html) ·
[MACPhotos](https://gilcaplan.github.io/macalendar/macphotos.html) ·
[flashcards, Ranker and MACTeach](https://gilcaplan.github.io/macalendar/tabs.html).
Each page names the commit it was checked against. The map of the whole
system, part by part: [the explorer](https://gilcaplan.github.io/macalendar/).

Which model runs where, and on which graphics card:
[MODELS.md](DOCUMENTATION/MODELS.md), [GPU.md](DOCUMENTATION/GPU.md).

### Nothing leaves the machine

Whisper runs from a cached model, the language and embedding models are Ollama
on `localhost`, spaCy and the date recogniser are local, the Hebrew calendar is
pure Python, and the database is a file in `~/.assistant_tools/`.
`tests/unit/test_offline.py` blocks every non-loopback socket and fails the
build if that stops being true. The links you can choose to open: phone to hub
over Tailscale, a connected Google or Outlook calendar, and a cloud model
(`llm_engine: openai | gemini | claude` in `config.yaml`, which sends your
transcripts to that provider; off by default).

### Explainer pages

The interactive explorer is live at
**[gilcaplan.github.io/macalendar](https://gilcaplan.github.io/macalendar/)**.
Four illustrated pages live in
[DOCUMENTATION/artifacts/](DOCUMENTATION/artifacts/); open them in a browser:
`architecture.html` (the big picture), `explorer.html` (click into each stage,
with worked examples), `internals.html` (how it decides) and `engine_flow.html`
(the chain as one drawing). A test keeps every number they quote in step with
the code.

## Requirements

| Machine | Needs | Notes |
|---|---|---|
| **Hub on a Mac** | macOS on Apple Silicon, 16 GB memory recommended, about 10 GB free disk | tested end to end; Whisper runs on the Apple GPU (`.[mlx]`) |
| **Hub on a Linux PC** | x86-64 Ubuntu / Debian, 16 GB memory, about 10 GB free disk; an NVIDIA GPU with 8 GB or more recommended | runs a hub daily; without a GPU the model runs on the CPU, slowly |
| **Hub on Windows** | Windows 10 / 11, as above | the same code and installer, not yet tried on real hardware |
| **Model helper** | any of the above, with Ollama | only lends its model to a hub elsewhere |
| **iPhone / iPad** | iOS 16 or later; iOS 26 to read commands with no hub | installed from Xcode on a Mac (Apple's rule), with a free or paid Apple ID |

What the installer brings: git, **Python 3.11+**, **[Ollama](https://ollama.com)**
and the models `config.yaml` names (`llama3.1:8b`, about 5 GB, and the small
`nomic-embed-text`), and the Python packages (about 2 GB in `.venv`).
Optional: Jude and its library (about 2.5 GB), and the MACTranslate tab's own
model (`gemma4:12b`), only if you use that tab.

## Installation

**[INSTALL.md](INSTALL.md) has all three ways**, each giving the same result:
everything in one folder, `~/MACalendar`, with your own data kept separately in
`~/.assistant_tools`.

- **A. One command (automatic).** On **macOS or Linux** (it detects which):

  ```bash
  curl -fsSL https://raw.githubusercontent.com/GilCaplan/MACalendar/main/install/install-macalendar.sh | bash
  ```
  On **Windows** (PowerShell):
  ```powershell
  irm https://raw.githubusercontent.com/GilCaplan/MACalendar/main/install/install-macalendar-windows.ps1 | iex
  ```
  Or download a file and double-click it: [Mac](install/install-macalendar-mac.command) ·
  [Mac/Linux](install/install-macalendar.sh) · [Windows](install/install-macalendar-windows.ps1).

  It checks whether MACalendar is already installed (update, reinstall, or
  leave it), asks primary or model helper, Jude or not, and where the app
  icons go. Then it installs everything above, checks that it works, and
  starts **MACalendar Server**.
- **B. Ask an AI agent.** Tell Claude Code, Codex or Cursor: *"Install
  MACalendar by following install/FOR_AI_AGENTS.md from
  github.com/GilCaplan/MACalendar."* It asks you the questions, runs the
  installer without prompts, hands you the steps that need your password, and
  finishes with the installer's check.
- **C. By hand.** Every step as a command you run yourself:
  [INSTALL.md § C](INSTALL.md#c-by-hand).

`python3 install/install.py --verify` checks an existing install at any time.
**The iPhone app** is installed from Xcode ([below](#iphone--ipad-app)).
Afterwards, one command updates every device:
[INSTALL.md § Updating every device](INSTALL.md#updating-every-device-update-everything).

## Running it

- **The easy way:** open **MACalendar Server** (Mac: `/Applications/MACalendar
  APPs/`; Linux / Windows: the applications menu / Start menu). It starts the
  model and the brain; its menu's **Open calendar** opens the window. On a Mac,
  `Launch Calendar.command` starts everything at once.
- **From a terminal**, the brain first, because everything else is its client:
  ```bash
  .venv/bin/python -m assistant.api --tailscale --reload   # the brain
  .venv/bin/python -m assistant.main                       # the calendar window
  .venv/bin/python -m assistant.thinking_hud               # the trace card
  .venv/bin/python -m assistant.cli doctor                 # is every layer up?
  ```
  `--reload` restarts the API when anything under `assistant/` changes. The
  calendar window and the card do not reload; restart them by hand.

**Talking to it:** press the hotkey (`Cmd+Shift+Space` by default) or the mic
button, speak, and say **"execute"** or **"done"** (or press the hotkey again).
Say a day and a time for an event; with no time it becomes a to-do due that
day. "Delete **it**" and "move **that event**" refer to the last thing you
changed. The in-app **How to talk to me** tips show the rest.

## Configuration

`config.yaml` (gitignored; the installer makes it from `config.example.yaml`)
holds every setting, each commented in the example file, and most are also in
the app's Settings. The ones people change first:

- **`ollama.model`**: the local model (`llama3.1:8b`). `llm_engine` switches
  to a cloud provider instead (see *Nothing leaves the machine*).
- **`hotkey`**, **`tts`** (voice, rate, mute), **`ui.start_view`**
  (month / week / day / agenda).
- **`hebrew_calendar`** / **`observance`**: the Hebrew-date display, holidays,
  Shabbat lines, and the place sundown is computed for.
- **`features`**: which tabs are shown (also Settings ▸ Tabs).
- **`calendar_sync`**, **`google_calendar`**, **`microsoft`**: connected calendars.
- **`api.port`**: where the brain listens (`8080`).

## iPhone & iPad App

A native SwiftUI app that talks to the hub's brain, which stays the source of
truth. Beyond the calendar and tasks: voice with a live "thinking" timeline,
the **Up Next** lock-screen card, Review commands, Connected Calendars, the
Shabbat lines, and **magic words** (say "dog" and a German Shepherd runs across
the screen). With the hub away it adds what it can, and the hub's reading wins
when it is back ([assistant/offline/PROTOCOL.md](assistant/offline/PROTOCOL.md)).
Settings ▸ How it runs ▸ *This phone only* runs it with no computer at all.

**Install** (on a Mac with Xcode):
1. Open `MACalendar-iOS/MACalendar-iOS.xcodeproj` in **Xcode**.
2. Set your **Signing Team** in *Signing & Capabilities*.
3. Connect the iPhone or iPad and click **Run**.
4. The first time: on the phone, **Settings ▸ General ▸ VPN & Device
   Management** and **Trust** your developer profile.

With a free Apple ID the app must be reinstalled every 7 days (a Mac set up as
in INSTALL.md does it on its own); a paid developer account lasts a year.

**Connect, with no address to type:** MACalendar Server's menu ▸ **Pair a phone
or tablet…** shows a QR code; point the iPhone's Camera at it and tap *Open in
MACalendar*. On the same Wi-Fi the app's **Settings ▸ Your Mac** also lists the
hub. For away from home, install [Tailscale](https://apps.apple.com/app/tailscale/id1470499037)
on both with the same account; the QR already carries the Tailscale address.
Full details: [SYSTEM_IPHONE.md](DOCUMENTATION/SYSTEM_IPHONE.md); every
endpoint: [API_REFERENCE.md](DOCUMENTATION/API_REFERENCE.md) (generated from
the server code).

## Testing

Use the project's virtual environment; a bare `python` may lack the models'
dependencies and report phantom failures:

```bash
./.venv/bin/python -m pytest tests/unit          # fast, no model needed
./.venv/bin/python -m pytest tests/integration   # the real model; skips without Ollama
PYTHON=./.venv/bin/python scripts/run_tests.sh   # everything, the way CI runs it
```

Don't judge a change to the assistant by trying a couple of phrasings. Each
stage of the engine has its own board and the whole chain has one, and every
change is measured alone, on a split it was not tuned on:

```bash
python -m assistant.engine.fastrule.experiments.fastrule_shape --split train   # the front door, seconds
python -m assistant.engine.segmentation.experiments.run_board                 # segmentation
python -m assistant.engine.llmjudge.experiments.board_d -n 1200 --product     # the whole chain (~50 min, uses the model)
python -m scripts.real_usage_board                                            # your own commands, the final check
```

The rules the loop keeps: [CLAUDE.md](CLAUDE.md),
[dataset/DATASET.md](dataset/DATASET.md), [dataset/METRICS.md](dataset/METRICS.md).

## For Developers & AI Assistants

Start with **[STATUS.md](STATUS.md)** (where things stand) and
**[CLAUDE.md](CLAUDE.md)** for the workflow: how to keep tests out of your real
data, how to measure a change to the assistant, and the things that have
bitten before. Then the engine map,
**[assistant/engine/ARCHITECTURE.md](assistant/engine/ARCHITECTURE.md)**, and the
system, **[SYSTEM.md](DOCUMENTATION/SYSTEM.md)**. Every feature:
**[FEATURES.md](DOCUMENTATION/FEATURES.md)**; which model does what:
**[MODELS.md](DOCUMENTATION/MODELS.md)**; the plan:
**[TASKS.md](DOCUMENTATION/TASKS.md)**; decisions already made:
**[DEVQA.md](DEVQA.md)**. A new tab starts from `scripts/new_feature.py`
([assistant/features/CONVENTION.md](assistant/features/CONVENTION.md)).

### How big is it?

**[DOCUMENTATION/CODE_SIZE.md](DOCUMENTATION/CODE_SIZE.md)** — lines and files
per part of the system: engine, desktop app, iOS app, review panel, model code,
microphone, tests, and the boards that measure it all. It is generated, and no
count is repeated here, because a number typed into a README is wrong by the
following week:

```bash
python -m scripts.code_stats                  # print it
python -m scripts.code_stats --check          # is it current?
```

It describes `main` only, refreshed once a day by
`.github/workflows/code-size.yml`.

## License

**Free for personal and other noncommercial use; commercial use needs permission.**
MACalendar is released under the [PolyForm Noncommercial License 1.0.0](LICENSE).
You may use, copy, modify and share it for any noncommercial purpose — for
yourself, as a hobby, for study, or in a charity, school or public institution —
at no charge. Selling it, offering it as a paid service, or building a
commercial product on it or on a fork of it requires the author's explicit
written permission; open an issue on GitHub to ask.
