# Installing MACalendar

This page is the one place for installing, updating, checking and removing
MACalendar. Other pages point here.

| What you have | Go to |
|---|---|
| a Mac | [Mac](#mac) |
| a Linux PC | [Linux](#linux) |
| a Windows PC | [Windows](#windows) |
| an iPhone or iPad | [iPhone and iPad](#iphone-and-ipad) |
| a computer that should only lend its model | [Model helper](#model-helper) |
| a coding agent that should do it for you | [Ask an AI agent](#ask-an-ai-agent) |

Then: [update](#update) · [check](#check) · [remove](#remove) ·
[developers](#developers).

## One main device

- **One computer is the main device (the hub).** Your calendar lives there, and
  every phone and every other computer joins it. Start with that one.
- **Every other computer joins it** and shows the same calendar, or only lends
  its model. It shows which one the main device is; only the main device itself
  may pass that role on.
- The installer asks *"Is this your main device?"*, looks on your network for
  one that is there already, and never makes a second one without asking twice.

## What you need

| Device | Needs | State |
|---|---|---|
| **Mac** | Apple Silicon, 16 GB memory, 12 GB free disk | used daily |
| **Linux PC** | x86-64, 16 GB memory, 12 GB free disk; an NVIDIA card with 8 GB or more makes it fast, without one it is slow | used daily on Ubuntu; installed every week on clean Ubuntu 22.04 and 24.04, Fedora and Arch |
| **Windows PC** | Windows 10 or 11, as Linux | **untested**: written, never run on a real PC |
| **Model helper** | as above, by its system | |
| **iPhone, iPad** | iOS 16 or later; iOS 26 to read commands with no computer; a Mac with Xcode to install it, and an Apple ID (a free one is enough) | used daily |

The installer brings everything else: Python 3.12 (its own), Ollama and the
language model, the speech model, and the files for photos and scans. It
downloads 7 to 9 GB. All of it goes into `~/MACalendar`, except your own data
and those files, which are in `~/.assistant_tools`. (MACTranslate has a model of
its own, only if you use that tab: `ollama pull gemma4:12b`.)

It asks everything first (a name for the computer, is it the main device, Jude
the study assistant or not, where the icons go, start at login), says how much
it downloads and how long that takes, and then runs to the end alone. It says
**Installed** only when its own check passed.

## Mac

Open **Terminal** and paste:

```bash
curl -fsSL https://raw.githubusercontent.com/GilCaplan/MACalendar/main/install/install-macalendar.sh | bash
```

If a window asks to install Apple's command-line tools, click **Install**; the
installer goes on by itself. When an app opens for the first time and asks for
the microphone or your Desktop, click **Allow**.

At the end **MACalendar Server** is in the menu bar. Its menu has **Open
calendar** and **Pair a phone or tablet…**.

## Linux

The same line, in a terminal (Ubuntu, Debian, Fedora, Arch; it asks for your
password once, for the system packages):

```bash
curl -fsSL https://raw.githubusercontent.com/GilCaplan/MACalendar/main/install/install-macalendar.sh | bash
```

At the end **MACalendar Server** is in the system tray and in the applications
menu. If a phone on the same Wi-Fi cannot reach it, allow port 8080 in the
firewall (`sudo ufw allow 8080/tcp`, or `sudo firewall-cmd --add-port=8080/tcp --permanent && sudo firewall-cmd --reload`).

## Windows

**Untested.** In PowerShell:

```powershell
irm https://raw.githubusercontent.com/GilCaplan/MACalendar/main/install/install-macalendar-windows.ps1 | iex
```

At the end **MACalendar Server** is in the system tray and the Start menu.

## iPhone and iPad

Apple lets only Xcode, on a Mac, put this app on a phone.

1. On the Mac: install **Xcode** from the App Store and open it once. In
   *Xcode ▸ Settings ▸ Accounts* sign in with your Apple ID.
2. Connect the phone with a cable, unlock it and tap **Trust**.
3. On the phone: *Settings ▸ Privacy & Security ▸ Developer Mode*, on, restart.
   (It is listed only once the phone has been connected to Xcode.)
4. In Terminal:

   ```bash
   bash ~/MACalendar/MACalendar/install/install-iphone.sh
   ```

   No MACalendar on this Mac, only on the phone? First
   `git clone https://github.com/GilCaplan/MACalendar.git ~/MACalendar/MACalendar`.
5. The first time, on the phone: *Settings ▸ General ▸ VPN & Device Management*,
   your Apple ID, **Trust**. Open the app.

The script finds your team in Xcode, gives the app an identifier of your own
(Apple gives one to one team only) in a copy, builds and installs. With a free
Apple ID the app opens for 7 days; the Mac renews it by itself every 6 when the
phone is near. After an update, run the script again.

**Join it to your main device:** *MACalendar Server ▸ Pair a phone or tablet…*
there, point the phone's Camera at the code, tap *Open in MACalendar*. For away
from home, install [Tailscale](https://tailscale.com/download) on both, with
the same account. Or choose *Use it on this iPhone* and it needs no computer.

## Model helper

A computer that only lends its model to the main device. Install as above and
answer **3** to *"Is this your main device?"*. Then, there, *MACalendar Server ▸
Helper code & log…*, and on the main device *Servers & logs ▸ Add a helper*, and
type the code.

## Ask an AI agent

Paste this into Claude Code, Codex, Cursor or another coding agent:

> Install MACalendar on this computer. Follow
> https://github.com/GilCaplan/MACalendar/blob/main/install/FOR_AI_AGENTS.md
> exactly: ask me its questions before starting, run the installer without
> prompts, and finish with its check.

## By hand

1. Install the system packages in
   [`install-macalendar.sh`](install/install-macalendar.sh) for your system
   (macOS: `xcode-select --install`).
2. `git clone https://github.com/GilCaplan/MACalendar.git ~/MACalendar/MACalendar`
3. `python3 ~/MACalendar/MACalendar/install/install.py --dry-run` prints every
   remaining step as a command, and changes nothing. Without `--dry-run` it does
   them. `--help` lists what can be left out.

## Update

Run the installer's line again and choose **Update**, or:

```bash
python3 ~/MACalendar/MACalendar/install/install.py
```

It keeps every answer, your settings and your data. Several devices at once:
[Updating every device](#updating-every-device).

## Check

```bash
python3 ~/MACalendar/MACalendar/install/install.py --verify
```

One line for each part: ✓ works, – left out and not needed, ✗ broken, and then
the one thing to do.

## Remove

```bash
python3 ~/MACalendar/MACalendar/install/install.py --remove
```

It lists what belongs to MACalendar, stops it, turns off start at login, and
shows one line to paste that deletes it. Your data in `~/.assistant_tools`
stays; the line for deleting that too is shown apart, and there is no way back.
The phone app: delete it on the phone, and on the Mac run
`scripts/macalendar-autoreload.sh uninstall --purge`.

## Developers

MACalendar has to install cleanly after every change, not only at a release.
**The rule: when a change adds something in the left column, the same PR does
what stands beside it.**

| The change adds | Do this in the same PR | Held by |
|---|---|---|
| a Python package | `pyproject.toml`, then `uv lock`; commit both. No ready-made copy for Linux, Mac and Python 3.12? It needs a compiler everywhere: choose another | CI (`uv lock --check`), the weekly install |
| a system package | all three lists in `install/install-macalendar.sh` | `test_each_linux_gets_the_same_system_packages` |
| a model or data file to download | a step in `install.py`, a line in its `_VERIFY`, its size in `DOWNLOAD_GB`. Never fetched while the app runs | `test_every_download_is_installed_and_checked`, `test_offline.py` |
| a setting | `config.example.yaml`, with a default that works on a new computer | `test_config.py` |
| a permission (microphone, photos, files) | the reason text in the phone's `Info.plist` or `scripts/build_apps.sh`, and a line under the device above | by eye |
| a Swift file | `scripts/xcode_add.py` | `test_ios_project.py` |
| an identifier in the phone app | start it with the app's own (`com.macalendar.app…`), so `install-iphone.sh` renames it | `test_the_phone_app_is_renamed_everywhere_in_a_copy_only` |
| a tab | `scripts/new_feature.py` | `test_new_tab_checklist.py` |
| a new kind of device | its row and section on this page, its part of the installer, its line in the weekly install | `test_installer.py` |

**Main device, the rule for any code that asks "whose calendar is this":** one
device is the main device. It is chosen once; after that only the main device
itself can hand the role over, and every other device only shows which one it
is. (Handing it over from Settings is not built yet; today the role is
`sync.hub` in `config.yaml`, empty on the main device.)

**Before the PR:** `scripts/check_installer.sh` (seconds, installs nothing).
**When the installer itself changed:** `scripts/install_test.sh ubuntu:22.04`,
and the same with `fedora:latest` or `archlinux:latest`: a real install in a
clean container, without the big model. Every week
[`install.yml`](.github/workflows/install.yml) runs all of them and a Mac; it
never holds up a PR. People install from `main`, so a fix reaches them with the
next promotion.

For tests and boards: `uv sync --frozen --inexact --extra nlp --extra dev`, and
[CLAUDE.md](CLAUDE.md).

## Updating every device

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
  every 6 days; see [SYSTEM_IPHONE.md](DOCUMENTATION/SYSTEM_IPHONE.md#keeping-it-installed-the-weekly-renewal).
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
