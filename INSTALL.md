# Installing MACalendar

Three ways, same result. Pick one:

| | Who does the work | Good when |
|---|---|---|
| **[A. One file](#a-one-file-automatic)** | the installer | you want it done — download, run, answer two questions |
| **[B. Ask an AI agent](#b-ask-an-ai-agent)** | Claude Code, Codex, Cursor… | you already use a coding agent and want it to install, check and fix for you |
| **[C. By hand](#c-by-hand)** | you | you want to see and choose every step, or you are developing on it |

Whichever you pick:

- **Everything goes in one folder**, `~/MACalendar` (Windows:
  `%USERPROFILE%\MACalendar`), holding `MACalendar/` (the code) and, if chosen,
  `JudeTheJudaicChatBot/`. Your own data is never there — it lives in
  `~/.assistant_tools`.
- **A few questions, each with a sensible default:**
  - **Already installed?** It checks first, and offers to **update** it (keeps
    your settings), **delete and reinstall** it (a fresh copy of the program;
    your settings and your own data are kept), or **leave it as it is**.
  - **Primary or model helper?** The primary is the brain — your calendar lives
    there and your phone connects to it. A helper only lends its model to a
    primary elsewhere.
  - **Jude**, the Judaic study assistant (about 2.5 GB with its library)?
  - **Where the app icons go** — Mac: Applications ▸ MACalendar APPs, your
    Desktop, or any folder you name. Linux / Windows: the applications menu /
    Start menu, and optionally also your Desktop.
  - **Delete the installer file** you downloaded, once everything works? You
    won't need it again — updating runs the copy inside the install.
- **The iPhone app is separate** — Apple only lets Xcode install it; see the
  README's *iPhone & iPad App*. Once the server runs, the phone joins by
  scanning a QR code: nothing to type.
- **Status:** macOS is tested end to end. Linux and Windows run the same code
  and installer, dry-run-tested; they have not yet been tried on real hardware,
  and spoken replies there still need a voice (TASKS row 78).

---

## A. One file (automatic)

**macOS or Linux — one command, it works out which:**

```bash
curl -fsSL https://raw.githubusercontent.com/GilCaplan/MACalendar/main/install/install-macalendar.sh | bash
```

**Windows (PowerShell):** see below. Prefer a file to double-click?

| Your computer | File | Run it |
|---|---|---|
| **macOS** | [`install/install-macalendar-mac.command`](install/install-macalendar-mac.command) | double-click (first time: right-click ▸ Open ▸ Open) |
| **macOS or Linux** | [`install/install-macalendar.sh`](install/install-macalendar.sh) | `bash install-macalendar.sh` |
| **Windows** | [`install/install-macalendar-windows.ps1`](install/install-macalendar-windows.ps1) | right-click ▸ Run with PowerShell |


```powershell
# Windows (PowerShell)
irm https://raw.githubusercontent.com/GilCaplan/MACalendar/main/install/install-macalendar-windows.ps1 | iex
```

(Running `install-macalendar.sh` on Windows tells you to use the PowerShell
line instead — Windows cannot run it.)

It installs git, Python 3.11+ and Ollama (with Homebrew, apt/dnf/pacman or
winget — it may ask for your password), fetches the code, then
[`install/install.py`](install/install.py) does the rest the same way
everywhere: packages, settings, your role, Jude if wanted, the model, the apps,
open-at-login, and finally a **check that it works**. It ends by starting
**MACalendar Server** in the menu bar / system tray, which offers the QR code
for your phone, and by offering to delete the file you downloaded.

**To update:** `python3 ~/MACalendar/MACalendar/install/install.py` (or run the
installer again) and choose *Update*. `install.py --verify` re-runs only the
check.

## B. Ask an AI agent

Open your coding agent (Claude Code, Codex, Cursor, …) in any folder and paste:

> Install MACalendar on this computer. Follow the instructions in
> https://github.com/GilCaplan/MACalendar/blob/main/install/FOR_AI_AGENTS.md
> exactly — ask me the questions it lists before starting, run the installer
> non-interactively, and finish with its verify step.

[`install/FOR_AI_AGENTS.md`](install/FOR_AI_AGENTS.md) tells the agent what to
ask you, the exact non-interactive commands per OS, the steps only you can do
(passwords, macOS permission prompts), how to check the result, how to fix
what the check reports, and what it must never touch.

## C. By hand

Everything the installer does, as commands you run yourself. (Windows: use
`.venv\Scripts\python` where these say `.venv/bin/python`.)

**1. Prerequisites** — git, Python 3.11+, [Ollama](https://ollama.com/download) and
[uv](https://docs.astral.sh/uv/) (it installs the exact package versions CI
tested, from `uv.lock`; pip works too, below):

```bash
# macOS
xcode-select --install                      # git
brew install python@3.12 ollama uv
# Linux (Debian/Ubuntu)
sudo apt install git python3 python3-venv libportaudio2 libxcb-cursor0 espeak-ng
curl -fsSL https://ollama.com/install.sh | sh
curl -LsSf https://astral.sh/uv/install.sh | sh
# Windows
winget install Git.Git Python.Python.3.12 Ollama.Ollama astral-sh.uv
```

**2. The code and its packages:**

```bash
mkdir -p ~/MACalendar && cd ~/MACalendar
git clone https://github.com/GilCaplan/MACalendar.git && cd MACalendar
uv venv --seed --python 3.12 .venv
uv sync --frozen --inexact --extra nlp           # on Apple Silicon add: --extra mlx
.venv/bin/python -m spacy download en_core_web_sm
cp config.example.yaml config.yaml               # then edit to taste
```

Without uv, the same with pip (it resolves the newest versions allowed rather
than the locked ones):
`python3.12 -m venv .venv && .venv/bin/python -m pip install -e ".[nlp]"`.

**3. The role** — `primary` for your main computer, `helper` for one that only
lends its model:

```bash
.venv/bin/python -m assistant.host --role primary
```

**4. The model** (the name is `ollama.model` in `config.yaml`):

```bash
ollama pull llama3.1:8b
```

**5. The apps:**

- macOS: `bash scripts/build_apps.sh --install` (all four) or
  `--install "MACalendar Server"` for one; they land in
  `/Applications/MACalendar APPs`, or in the folder you set with
  `MACALENDAR_APPS_DIR=/some/folder` (then tell the server where:
  `.venv/bin/python -c "from assistant.host import role; role.remember('apps_dir', '/some/folder')"`). Launch each once and allow the Desktop
  prompt if it appears.
- Linux / Windows: run `.venv/bin/python -m assistant.host` (the server, in the
  system tray) and `.venv/bin/python -m assistant.main` (the calendar); or run
  the installer with `--no-model` to get menu entries / Start-menu shortcuts.

**6. Optional:** Jude — clone
`https://github.com/GilCaplan/JudeTheJudaicChatBot.git` next to `MACalendar/`,
make its own `.venv`, `pip install -r requirements.txt`, and set
`jude.enabled: true` in `config.yaml`. Open at login — the server's menu ▸
Open at login.

**7. Check it:**

```bash
python3 install/install.py --root ~/MACalendar --verify
```

For development (tests, boards): `uv sync --frozen --inexact --extra nlp --extra dev`
(or `pip install -e ".[nlp,dev]"`) and read
`CLAUDE.md`.

## Keeping the installer working (developers)

The apps must install cleanly at every step of development, not just at a
release. Before any PR that adds a file, dependency, Swift file, config key or
tab, run the fast check — a few seconds, no model, nothing installed:

```bash
scripts/check_installer.sh
```

It gathers the tests that already guard the install: every OS's plan in dry
run (`test_installer.py`), no install path deleting or moving an app
(`test_app_install_is_no_touch.py`, which covers `install/` as well as the
`.app` build scripts), and every tab and `.swift` file registered
(`test_new_tab_checklist.py`). A real install is checked with `--verify`
above. To try a whole install without touching this machine's, give it a
scratch home and root:

```bash
HOME=/tmp/mc-home python3 install/install.py --yes --root /tmp/mc-root \
  --no-model --no-apps --no-autostart --no-launch --repo-url "$PWD"
```

## Updating every device ("Update everything")

When the update branch has new code, one command on the hub (the PC) updates MACalendar
on this computer, the Mac and the iPhone, and says what to check on each:

```bash
./.venv/bin/python -m assistant.host.update_all            # all three, in that order
./.venv/bin/python -m assistant.host.update_all --only iphone   # one device: pc, mac, iphone
./.venv/bin/python -m assistant.host.update_all --dry-run       # show what would run
./.venv/bin/python -m assistant.host.update_all --install-shortcut   # "Update MACalendar" in the app menu and on the Desktop
```

**Each device follows the branch `update.branch` names** (`main` unless set;
the developer's devices run `dev`) **and waits for its own checks on it.** The iPhone needs
`checks`, `core` and `phone` green; the Mac adds `desktop UI` and `mac`; the
PC needs `checks`, `core` and `desktop UI`. If one is red or still running,
that device is skipped with the check named, and the others go ahead.
`python -m assistant.host.ci_gate --device iphone` asks the same question
alone; `--skip-ci` installs anyway.

**Or let each device update itself, from the PC** (the PC controls them all):

```bash
./.venv/bin/python -m assistant.host.auto_update install    # a timer: every 15 minutes
./.venv/bin/python -m assistant.host.auto_update status     # what each device runs, and why
./.venv/bin/python -m assistant.host.auto_update pause mac  # pc | mac | iphone | all; resume the same way
./.venv/bin/python -m assistant.host.auto_update adopt all  # they are already on the branch: record it
```

Each round reads the branch's newest commit and, for each device, that device's
checks. Green and newer: that device alone is updated (the PC here, the Mac
over SSH, the iPhone built by the Mac). Checks red, running or unreadable
mean wait. A device that can't be reached is tried again next round; a
commit that fails three times waits for a newer commit. The PC waits while
it is in use (a command in the last 10 minutes), because updating restarts
the brain. Each outcome arrives as one notification.
The same controls are in the PC's **Settings ▸ Server ▸ Automatic updates**.

**The shortcuts run in the background** (no terminal): a notification when
the update starts and one with the result. The full output is in a log
(`~/.local/share/macalendar/update.log`; on the Mac
`~/Library/Logs/MACalendar/update.log`), which opens by itself only when a
device needs you or failed.

Each device ends **OK**, **SKIPPED** (not set up), **NEEDS YOU** (with the
exact thing to do, e.g. "unlock the iPhone near the Mac") or **FAILED**, then a
checklist of what to look at. Set the devices once in your `config.yaml`
(`update:` — see `config.example.yaml`); a device left empty is skipped.

**On the Mac** the same command updates that Mac and the iPhone it builds
(directly, no SSH or runner: it is already your logged-in session, which
signing needs). `--install-shortcut` there puts **Update MACalendar.app** on
the Desktop. The Mac's
`config.yaml` needs only `update.iphone_build_id` and `update.iphone_device_id`.

- **PC:** fast-forwards to the branch (never moves a checkout that is on
  another one), refreshes packages if `pyproject.toml` changed, restarts the
  running user services, then runs `install.py --verify`.
- **Mac** (over SSH, key login): runs the installer's own update
  (`install.py --existing update`), which rebuilds the apps in place in
  `/Applications/MACalendar APPs` and restarts the server, then waits for the
  server to answer. An app that comes out identical keeps its Desktop access,
  so a routine update asks nothing on the Mac; when an app's launcher really
  changed, the Mac asks once ("… would like to access files in your Desktop
  folder"), and the step says NEEDS YOU until you click Allow.
- **iPhone:** the Mac builds it from scratch (a clean build every time) and
  installs it with `devicectl`, which also renews the free profile that
  expires about weekly. Between updates, the Mac's auto-reinstall agent
  (`scripts/macalendar-autoreload.sh install`, once) renews it by itself
  every 6 days; see `DOCUMENTATION/SYSTEM_IPHONE.md` ▸ "Keeping it installed".
  TestFlight is not planned.

**One-time setup on the Mac.** The Mac's builds must run in your logged-in
session (signing needs the login keychain, which an SSH login cannot use), so
install the runner once by pasting this into the Mac's Terminal:

```bash
D=$HOME/.mc-devrun; mkdir -p $D ~/Library/LaunchAgents
cat > $D/run.sh <<'EOS'
#!/bin/zsh
D=$HOME/.mc-devrun
rm -f $D/done
/bin/zsh $D/job.sh > $D/job.log 2>&1
echo $? > $D/done
EOS
chmod +x $D/run.sh
cat > ~/Library/LaunchAgents/com.macalendar.devrun.plist <<EOS
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.macalendar.devrun</string>
<key>ProgramArguments</key><array><string>/bin/zsh</string><string>$D/run.sh</string></array>
<key>RunAtLoad</key><false/>
<key>EnvironmentVariables</key><dict><key>PATH</key><string>/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin</string></dict>
</dict></plist>
EOS
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.macalendar.devrun.plist && echo "runner installed"
```

It does nothing on its own (no login item, no schedule); it runs one job when
the PC triggers it, and its output is in `~/.mc-devrun/job.log`. Remove it with
`launchctl bootout gui/$(id -u)/com.macalendar.devrun; rm ~/Library/LaunchAgents/com.macalendar.devrun.plist; rm -r ~/.mc-devrun`.
The first build may show "codesign wants to use the key": click **Always Allow** once.
