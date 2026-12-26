# Installing MACalendar — instructions for an AI agent

You are an AI coding agent (Claude Code, Codex, Cursor, …) asked to install
MACalendar on the computer you are running on. Follow these steps in order.
The installer does the work; your job is to choose its options with the
person, run it without prompts, handle what only they can do, and prove the
result with its check. What each device needs, and everything a person reads, is
in [`../INSTALL.md`](../INSTALL.md); this page is only what an agent does
differently. The iPhone and iPad app:
[its section there](../INSTALL.md#iphone-and-ipad), with the person at the Mac.

## 0. Rules

- **Ask before you start** (step 1). Do not guess the role: it decides whether
  this computer holds someone's calendar.
- **Never touch `~/.assistant_tools/`.** It is the person's own data
  (calendar, vocabulary, corrections). The installer only records this
  machine's role there, and its final check starts the brain once — which on a
  new computer creates the empty stores, as any first start would. It never
  changes what is already there, and you must not either: no deleting, no
  "cleaning up", no test data.
- **Never replace existing MACalendar apps on a Mac without asking.** If
  `/Applications/MACalendar APPs/` already exists, the installer leaves it
  alone unless told otherwise; tell the person and let them decide.
- **Passwords and permission prompts are the person's.** You cannot type a
  sudo password or click a macOS dialog; when a step needs one, stop and ask
  them to do that step (step 3 lists them).
- **Do not push, commit, or edit the code** to make the install pass. If
  something fails, report it with the output.

## 1. Ask these questions first

1. **Main device**: "Is this your main device? Your calendar lives there, and
   your phone and other computers join it." Yes: `--role primary`. No, it joins
   the one they have: ask for its address (MACalendar Server shows it there) and
   pass `--hub ADDRESS`. No, it only lends its model: `--role helper`. There is
   ONE main device: never choose `--role primary` for a second computer unless
   the person says they want a separate calendar.
2. **Jude** (not for a helper): "Install Jude, the Judaic study assistant? 2.5 GB
   with its library." Default: no.
3. **Folder**: "Install into `~/MACalendar`?" Default: yes. (Anything else:
   pass `--root`.)
4. **Open at login** — "Start MACalendar Server when you log in?" Default: yes.
5. **Icons** — Mac: "Where should the app icons go: Applications ▸ MACalendar
   APPs, your Desktop, or another folder?" (default Applications; pass
   `--apps-dir`). Linux / Windows: "Also put icons on your Desktop?" (default
   no; `--desktop-icons yes|no`).
6. **Only if it is already installed** (`~/MACalendar/install.json` exists):
   "Update it (keep settings), delete and reinstall it (fresh program; settings
   and your data kept), or leave it as it is?" Default: update
   (`--existing update|reinstall|keep`).

The installer offers to delete the installer file it was started from; with
`--yes` it deletes it (only a file named `install-macalendar*`, never one
inside the install folder).

## 2. Run the installer non-interactively

Run ONE of these, filling in the answers. `--yes` takes every remaining
default and asks nothing.

**macOS or Linux** (the script detects which):

```bash
curl -fsSL https://raw.githubusercontent.com/GilCaplan/MACalendar/main/install/install-macalendar.sh -o /tmp/install-macalendar.sh
bash /tmp/install-macalendar.sh --yes --role primary --jude no
```

**Windows (PowerShell)**

```powershell
irm https://raw.githubusercontent.com/GilCaplan/MACalendar/main/install/install-macalendar-windows.ps1 -OutFile $env:TEMP\mc-install.ps1
powershell -ExecutionPolicy Bypass -File $env:TEMP\mc-install.ps1 --yes --role primary --jude no
```

Options (all passed through to `install/install.py`):

| option | meaning |
|---|---|
| `--role primary\|helper` | the main device, or one that only lends its model (question 1) |
| `--hub ADDRESS` | join this main device (question 1) |
| `--device-name NAME` | this computer's name as the phone shows it |
| `--jude yes\|no` | install Jude (primary only) |
| `--root DIR` | the one folder everything goes in (default `~/MACalendar`) |
| `--yes` | never prompt; take defaults for anything not given |
| `--no-autostart` | do not start the server at login |
| `--no-model` | leave out Ollama, the language model, photo and scan files |
| `--no-apps` | skip the apps / menu entries / shortcuts |
| `--no-launch` | do not start MACalendar Server at the end |
| `--dry-run` | print every step, change nothing — use it first if unsure |
| `--verify` | only run the check on an existing install (exit 1 if broken) |
| `--remove` | stop it and show the line that deletes it (step 5) |
| `--existing update\|reinstall\|keep` | when already installed (question 6) |
| `--apps-dir DIR` | macOS: the folder the app icons go in (question 5) |
| `--desktop-icons yes\|no` | Linux / Windows: also icons on the Desktop |
| `--installer-file PATH` | the downloaded installer, deleted at the end (stage one passes it; you need not) |

Without `--role` or `--hub`, `--yes` stops when a main device already answers on
the network. The run says how much it downloads and how long that takes; use a long timeout and let it finish; progress lines start with `▸`.
If the stage-one file is already downloaded, or the code is already cloned,
you can run stage two directly:
`python3 ~/MACalendar/MACalendar/install/install.py --yes --role primary --jude no`.

## 3. Steps only the person can do

| When | What to tell them |
|---|---|
| macOS, no command-line tools | "A window asks to install Apple's command-line tools: click Install." The installer waits for it. |
| Linux | the package step runs `sudo`; if it cannot prompt, ask the person to run the installer's line themselves in a terminal. |
| Windows, no winget | "Install *App Installer* from the Microsoft Store." |
| macOS, first launch of each app | "If macOS asks whether MACalendar may access your Desktop or microphone, click Allow." |
| iPhone, iPad | [`../INSTALL.md`](../INSTALL.md#iphone-and-ipad) |

## 4. Check the result

The installer ends with a check and exits non-zero if it fails. Re-run it any
time:

```bash
python3 ~/MACalendar/MACalendar/install/install.py --verify
```

Every line must be ✓, or – (left out and not needed). It ends with *All good*, or
with *Not finished* and the one thing to do; do that, then check again. A new line
in the check needs no change here.

| ✗ line | Fix |
|---|---|
| windows (Qt) | Linux: run the one-line installer again, it installs Qt's system libraries |
| the language model, Ollama isn't running | start MACalendar Server (it starts Ollama), or `ollama serve` |
| the main device, nothing was copied | show the person what `python -m assistant.sync reconcile` prints; only they decide on `--apply` |
| anything else | run the installer again: it puts back what is missing; if it stays, show the person the text |

Then report to the person: the folder, the role, what was installed, the
check's output, and the next step (pair the phone from the server's menu, or,
for a helper, add it on the primary: Servers & logs ▸ Add a helper).

## 5. Updating and removing

- **Update:** `python3 ~/MACalendar/MACalendar/install/install.py --yes --existing update`
  (or the same command as the install).
- **Reinstall:** `--existing reinstall` — deletes and re-fetches the program
  only; config.yaml and `~/.assistant_tools` are kept.
- **Remove:** only when asked: `install.py --remove --yes` stops it and prints the
  line that deletes the program. Show the person that line and run it only when
  they say so. Never run the second line it prints (their data) unless they
  explicitly ask for their data to be deleted: it cannot be recovered.
