#!/usr/bin/env python3
"""MACalendar installer, stage two: the same on macOS, Linux and Windows.

Stage one (``install-macalendar.sh`` for macOS and Linux,
``install-macalendar-windows.ps1`` for Windows) installs git and what is needed
to build with, fetches the code if it is not there, and runs this. Everything
else happens here, with the standard library only (nothing is installed yet
when it starts), on any Python from 3.9:

    1. an existing install?  update it, delete and reinstall it, or leave it
    2. the code         ROOT/MACalendar (a git checkout)
    3. the questions    all of them, with the size, the time and the free space;
                        nothing is asked after this
    4. the tools        uv and Ollama
    5. the packages     ROOT/MACalendar/.venv, from uv.lock, on a Python 3.12
                        that uv brings
    6. the settings     config.yaml from config.example.yaml, once
    7. the role         the main device, one that joins it, or a model helper (Q70)
    8. Jude (optional)  ROOT/JudeTheJudaicChatBot, its packages, its index
    9. the models       speech, language, photos, scans (a helper: language only)
   10. the apps         where YOU choose: macOS /Applications/MACalendar APPs,
                        the Desktop or any folder; Linux the applications menu
                        and Windows the Start menu, each optionally also on the
                        Desktop
   11. open at login    optional
   12. check it         ✓ or ✗ per line (``--verify`` runs only this); it says
                        "Installed" only when nothing failed
   13. start it         MACalendar Server, which offers the pairing QR
   14. tidy up          delete the installer file you downloaded, if you said so

Everything lives in ONE folder, ROOT (``~/MACalendar`` unless you say
otherwise). Run it again to update: every step is safe to repeat.

    python3 install.py --help      (every option; FOR_AI_AGENTS.md explains them)

DEVQA Q70/Q71. Personal data is never here: it lives in ~/.assistant_tools,
and nothing here, not even "delete and reinstall" or ``--remove``, touches it.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

REPO_URL = "https://github.com/GilCaplan/MACalendar.git"
JUDE_URL = "https://github.com/GilCaplan/JudeTheJudaicChatBot.git"
JUDE_INDEX = "RockyCo/jude-judaic-data"          # 2.2 GB, on Hugging Face
MIN_PY = (3, 9)                                   # for THIS file; the app gets its own
PYTHON = "3.12"                                   # the app's, brought by uv
APPS_DIR = Path("/Applications/MACalendar APPs")
INSTANCE = "macalendar-server-host"               # assistant/host/tray.py
#: What a first install downloads, in GB (measured 2026-12-26), and how much
#: more than that it takes on the disk once unpacked.
DOWNLOAD_GB = {"packages": 0.8, "Ollama": 1.8, "language model": 5.2, "speech": 0.15,
               "photos and scans": 0.75, "Jude": 2.5}
UNPACKED = 1.6
#: This file as it was when it started — a pull that changes it hands over to
#: the new one, so an update always finishes with the newest installer.
_MY_SOURCE = Path(__file__).read_bytes()


# -- small helpers -------------------------------------------------------------

class Installer:
    def __init__(self, args, system: str | None = None):
        self.a = args
        self.system = system or platform.system()
        self.root = Path(args.root).expanduser().resolve()
        self.repo = self.root / "MACalendar"
        self.jude = self.root / "JudeTheJudaicChatBot"
        self.plan: list[str] = []            # what ran (or would run), in order
        self.state = "fresh"                 # fresh | update | reinstall | keep
        self.apps_dir = APPS_DIR             # macOS: where the apps go
        self.desktop_icons = False           # Linux / Windows: also on the Desktop
        self.build = True                    # macOS: may the apps there be rebuilt?
        self.failed: list = []               # the checks that failed: (name, what to do)

    @property
    def quiet(self) -> bool:
        """Nobody to ask: every question takes its default."""
        return self.a.yes or self.a.dry_run or not sys.stdin.isatty()

    # paths inside the venv differ on Windows
    def venv_python(self, checkout: Path | None = None) -> Path:
        base = (checkout or self.repo) / ".venv"
        return base / ("Scripts/python.exe" if self.system == "Windows" else "bin/python")

    def find_uv(self) -> str | None:
        """uv. Its own installer puts it in ~/.local/bin, which a fresh shell
        may not have on PATH yet."""
        found = shutil.which("uv")
        if found:
            return found
        exe = "uv.exe" if self.system == "Windows" else "uv"
        for d in (Path.home() / ".local" / "bin", Path.home() / ".cargo" / "bin"):
            if (d / exe).is_file():
                return str(d / exe)
        return None

    def find_ollama(self) -> str | None:
        return shutil.which("ollama") or next(
            (p for p in ("/opt/homebrew/bin/ollama", "/usr/local/bin/ollama",
                         "/Applications/Ollama.app/Contents/Resources/ollama",
                         os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe"))
             if os.path.isfile(p)), None)

    def say(self, text: str) -> None:
        print(f"\n▸ {text}", flush=True)

    def run(self, cmd: list, cwd: Path | None = None, check: bool = True,
            env: dict | None = None) -> int:
        shown = " ".join(str(c) for c in cmd)
        self.plan.append(shown)
        if self.a.dry_run:
            print(f"   (dry run) {shown}")
            return 0
        print(f"   $ {shown}", flush=True)
        r = subprocess.run([str(c) for c in cmd], cwd=str(cwd) if cwd else None,
                           env=dict(os.environ, **(env or {})))
        if check and r.returncode != 0:
            raise SystemExit(f"\n✗ That step failed (exit {r.returncode}): {shown}\n"
                             "  Fix what it says above and run the installer again — "
                             "every step is safe to repeat.")
        return r.returncode

    def ask(self, question: str, default: bool) -> bool:
        if self.quiet:
            return default
        hint = "[Y/n]" if default else "[y/N]"
        got = _input(f"\n? {question} {hint} ").strip().lower()
        return default if not got else got.startswith("y")

    def choose_role(self) -> str:
        if self.a.role:
            return self.a.role
        if self.state != "fresh":            # what this computer already is
            try:
                state = Path(os.environ.get("MACALENDAR_HOST_STATE")
                             or Path.home() / ".assistant_tools" / "host.json")
                return "helper" if json.loads(state.read_text()).get("role") == "helper" else "primary"
            except (OSError, ValueError, AttributeError):
                return "primary"
        if self.a.hub:
            return "primary"
        near = "" if self.a.dry_run else main_device_nearby()
        if self.quiet:
            if near:
                raise SystemExit(f"✗ A main device already answers on this network: {near}\n  Say what this "
                                 f"computer is: --hub {near} (it joins that one), --role helper,\n"
                                 "  or --role primary (a separate second calendar).")
            return "primary"
        print("\n? Is this your main device?"
              + (f" (There is one on this network already: {near})" if near else "") + "\n"
              "   1. Yes. Your calendar lives here, and your phone and other computers join it.\n"
              "   2. No, it joins the main device I have, and shows the same calendar.\n"
              "   3. No, it only lends its model to the main device (a model helper).")
        default = "2" if near else "1"
        got = _input(f"  1, 2 or 3 [{default}]: ").strip() or default
        if got == "1" and near and not self.ask("Two main devices are two separate calendars. "
                                                "Make this one a second main device anyway?", False):
            got = "2"
        while got == "2" and not self.a.hub:
            self.a.hub = _input("  The main device's address, as MACalendar Server shows it there"
                                + (f" [{near}]" if near else "") + ": ").strip() or near
        return "helper" if got == "3" else "primary"

    def questions(self) -> None:
        """Everything that is asked, before anything big is downloaded. An
        update keeps every answer given at the first install and asks nothing."""
        fresh = self.state == "fresh"
        self.name = self.a.device_name if self.a.device_name is not None \
            else os.environ.get("MACALENDAR_DEVICE_NAME", "")
        if fresh and not self.name and self.a.device_name is None and not self.quiet:
            # TASKS item 62: optional, Enter keeps the computer's own name
            self.name = _input("\n? A name for this computer, as your phone will show it "
                               "(Enter = its own name): ").strip()
        self.this_role = self.choose_role()
        if self.a.hub and "://" not in self.a.hub:
            self.a.hub = "http://" + self.a.hub
        # a calendar from before is never merged by itself (join_main_device)
        self.own_calendar = any((Path.home() / ".assistant_tools").glob("**/calendar.db"))
        self.with_jude = self.this_role == "primary" and (
            self.a.jude == "yes" if self.a.jude else fresh and self.ask(
                "Install Jude, the Judaic study assistant? (optional; 2.5 GB with its library)", False))
        if not self.a.no_apps:
            self.choose_icons()
        self.login = fresh and not self.a.no_autostart and self.ask(
            "Start MACalendar Server when you log in?", True)
        if self.a.installer_file:
            self.delete_file = self.may_delete_file()
        if fresh:
            self.size_and_space()

    def size_and_space(self) -> None:
        parts = {"packages"} | ({"language model"} if not self.a.no_model else set())
        if self.this_role == "primary":
            parts |= {"speech"} | ({"photos and scans"} if not self.a.no_model else set())
        if self.with_jude:
            parts.add("Jude")
        if not self.a.no_model and not self.find_ollama():
            parts.add("Ollama")
        size = round(sum(DOWNLOAD_GB[p] for p in parts) + 0.5)
        need = round(size * UNPACKED)
        there = next(p for p in (self.root, *self.root.parents) if p.exists())
        free = shutil.disk_usage(there).free / 1e9
        print(f"\n  It downloads about {size} GB, takes about {need} GB on the disk "
              f"({free:.0f} GB are free)\n  and needs about {5 + size * 80 / 60:.0f} minutes "
              "on a 100 Mbit connection.")
        if free < need and not self.a.dry_run and not self.ask(
                "That is not enough free space. Go on anyway?", False):
            raise SystemExit("\n✗ Not installed: make room first, then run the installer again.")
        print("  Nothing more is asked: you can leave it alone now.")

    # -- the steps ---------------------------------------------------------------

    def check_python(self) -> None:
        if sys.version_info < MIN_PY:
            raise SystemExit(f"✗ Python {MIN_PY[0]}.{MIN_PY[1]}+ is needed to run this; this is "
                             f"{platform.python_version()}.")

    # -- 0. an existing install ---------------------------------------------------

    def marker(self) -> dict:
        try:
            data = json.loads((self.root / "install.json").read_text())
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def existing(self) -> str:
        """Is MACalendar already installed here? Ask what to do with it.

        Installed = a finished install's marker. A bare checkout is what stage
        one just fetched, and one with packages is a try that stopped half way:
        both are asked everything, as a fresh install."""
        found = self.marker()
        if not found:
            return "fresh"
        if self.a.existing:
            return self.a.existing
        when = found.get("installed_at", "")
        where = found.get("apps_dir", "")
        running = _port_open(8080)
        print(f"\n  MACalendar is already installed in {self.root}"
              + (f" (installed {when})" if when else "")
              + (f";\n  its apps are in {where}" if where else "")
              + (".\n  A MACalendar server is running on this computer; if it is this\n"
                 "  install's, it will be stopped and started again." if running else "."))
        if self.quiet:
            return "update"
        print("\n? What would you like to do?\n"
              "   1. Update it — keep your settings, get the newest version (recommended)\n"
              "   2. Delete and reinstall it — a fresh copy of the program; your settings\n"
              "      and your own data (~/.assistant_tools) are kept\n"
              "   3. Leave it as it is — change nothing")
        got = _input("  1, 2 or 3 [1]: ").strip()
        return {"2": "reinstall", "3": "keep"}.get(got, "update")

    # -- 1. the code ---------------------------------------------------------------

    def code(self) -> None:
        self.say(f"The code → {self.repo}")
        self.root.mkdir(parents=True, exist_ok=True) if not self.a.dry_run else None
        if not self.a.dry_run and stop_running_server(self.root):
            print("   Stopped the running MACalendar Server (it starts again at the end).")
        mine = self.repo / "install" / "install.py"
        before = mine.read_bytes() if mine.is_file() else b""
        if self.state == "reinstall":
            self.reinstall_code()
        elif (self.repo / ".git").is_dir():
            self.update_code()
        else:
            self.run(["git", "clone", "--depth", "1", self.a.repo_url or REPO_URL, self.repo])
        # Only an installer this step actually CHANGED is newer. (An update
        # that did not happen leaves the old copy's installer, which must not
        # take over — found in the first real update run.)
        if mine.is_file() and mine.read_bytes() != before:
            self.hand_over_if_newer()

    def update_code(self) -> None:
        """Bring the copy to the newest version. The clone is SHALLOW (one
        commit), and `git pull` cannot fast-forward a shallow clone across a
        gap — so: fetch the newest commit and move to it. Untracked files
        (config.yaml, the .venv) are not touched; hand-edited program files
        are replaced only when the person says so."""
        dirty = "" if self.a.dry_run else subprocess.run(
            ["git", "-C", str(self.repo), "status", "--porcelain", "--untracked-files=no"],
            capture_output=True, text=True).stdout.strip()
        if dirty and not self.ask("Some program files in the install were changed by hand. "
                                  "Replace them with the new version?", False):
            print("   Kept your changed files — the program was NOT updated.")
            return
        # Fetch the repository's DEFAULT branch by name, never `fetch origin`
        # alone: that leaves FETCH_HEAD on whatever branch the copy happens to
        # be on, so a copy left on a merged feature branch "updated" to that
        # branch and stayed behind main (2026-12-13, the Mac). And only a copy
        # that is already shallow is fetched at depth 1 — that turned the
        # Mac's full working copy shallow, and the phone build after it could
        # no longer fast-forward to main.
        branch = self.a.branch or self.default_branch()
        shallow = self.a.dry_run or subprocess.run(
            ["git", "-C", str(self.repo), "rev-parse", "--is-shallow-repository"],
            capture_output=True, text=True).stdout.strip() != "false"
        depth = ["--depth", "1"] if shallow else []
        self.run(["git", "-C", self.repo, "fetch", *depth, "origin", branch])
        # -B moves the default branch to what was fetched and puts the copy on
        # it; a feature branch it was left on keeps its commits.
        self.run(["git", "-C", self.repo, "checkout", "-q", "-f", "-B", branch, "FETCH_HEAD"])

    def default_branch(self) -> str:
        """The branch `origin` names as its HEAD (main), asked of the remote."""
        if self.a.dry_run:
            return "main"
        out = subprocess.run(["git", "-C", str(self.repo), "ls-remote", "--symref", "origin", "HEAD"],
                             capture_output=True, text=True).stdout
        for line in out.splitlines():
            if line.startswith("ref: refs/heads/"):
                return line.split("\t")[0].removeprefix("ref: refs/heads/")
        return "main"

    def reinstall_code(self) -> None:
        """Delete the program and fetch it fresh. Only this install's own
        checkout goes — never ~/.assistant_tools, never Jude's library — and
        config.yaml is carried across."""
        if not ((self.repo / "install" / "install.py").is_file() and (self.repo / "assistant").is_dir()):
            raise SystemExit(f"✗ {self.repo} does not look like a MACalendar checkout; "
                             "not deleting it. Remove it yourself or pick another --root.")
        keep = self.root / "config.yaml.keep"
        cfg = self.repo / "config.yaml"
        self.plan.append(f"keep {cfg} → {keep}; delete {self.repo}; clone fresh")
        if self.a.dry_run:
            print(f"   (dry run) keep config.yaml, delete {self.repo}, clone it fresh")
            return
        # Fetch it again from where it CAME from (a fork, a branch), not
        # necessarily the public repository.
        source = self.a.repo_url or subprocess.run(
            ["git", "-C", str(self.repo), "remote", "get-url", "origin"],
            capture_output=True, text=True).stdout.strip() or REPO_URL
        if cfg.exists():
            shutil.copyfile(cfg, keep)
        os.chdir(self.root)
        shutil.rmtree(self.repo, onerror=_force_remove)
        print(f"   Deleted {self.repo}")
        self.run(["git", "clone", "--depth", "1", source, self.repo])
        if keep.exists():
            shutil.copyfile(keep, cfg)
            keep.unlink()
            print("   Your settings (config.yaml) are back in place.")

    def hand_over_if_newer(self) -> None:
        """The pull may have brought a newer installer: finish with IT."""
        new = self.repo / "install" / "install.py"
        if self.a.dry_run or os.environ.get("MACALENDAR_INSTALL_REEXEC") or not new.is_file():
            return
        if new.read_bytes() == _MY_SOURCE:
            return
        print("   The installer itself was updated — continuing with the new one.")
        argv = _args_it_knows(sys.argv[1:], new.read_text(errors="replace"))
        os.environ["MACALENDAR_INSTALL_REEXEC"] = "1"
        os.execv(sys.executable, [sys.executable, str(new), *argv, "--existing", "update"])

    def tools(self) -> None:
        """uv, which brings Python and the packages, and Ollama, which runs the
        model. Straight after the questions: on Linux Ollama's installer needs
        the password that was just typed, while it still counts."""
        def fetch(name: str, url: str, winget: str, check: bool = True) -> None:
            self.say(f"Installing {name}")
            self.run(["winget", "install", "-e", "--id", winget, "--source", "winget",
                      "--accept-source-agreements", "--accept-package-agreements"]
                     if self.system == "Windows" else ["sh", "-c", f"curl -fsSL {url} | sh"],
                     check=check, env={"UV_NO_MODIFY_PATH": "1", "OLLAMA_NO_START": "1"})
        if not self.find_uv():
            fetch("uv", "https://astral.sh/uv/install.sh", "astral-sh.uv")
        self.uv = self.find_uv() or "uv"
        if self.uv == "uv" and not self.a.dry_run:
            raise SystemExit("\n✗ uv could not be downloaded, and it brings everything else. "
                             "Check the internet connection, then run the installer again.")
        if not self.a.no_model and not self.find_ollama():
            fetch("Ollama", "https://ollama.com/install.sh", "Ollama.Ollama", check=False)

    def new_venv(self, folder: Path, *extra: str) -> None:
        """A venv on uv's OWN Python: the system's may be too new for a package
        that has no ready-made copy for it (Fedora, Arch) or too old (Ubuntu 22.04).
        --seed keeps pip in it (spaCy's model and the scan reader install with it)."""
        self.run([self.uv, "venv", "--seed", "--python-preference", "only-managed",
                  "--python", PYTHON, *extra, folder / ".venv"])

    def packages(self) -> None:
        self.say("The packages")
        py = self.venv_python()
        extras = ["--extra", "nlp"]
        if self.apple_chip():
            extras += ["--extra", "mlx"]      # Whisper on the Apple GPU
        if not py.exists():
            self.new_venv(self.repo)
        elif not self.marker() and self.system != "Windows" \
                and not any((self.repo / ".venv").glob("lib/python3.1[12]")):
            self.new_venv(self.repo, "--clear")     # left by a try that failed on another Python
        # The exact versions in uv.lock, the ones CI tested; --inexact leaves
        # what was added beside the lock (tesserocr) where it is.
        self.run([self.uv, "sync", "--frozen", "--inexact", *extras], cwd=self.repo)
        self.run([py, "-m", "spacy", "download", "en_core_web_sm"], cwd=self.repo)

    def apple_chip(self) -> bool:
        return self.system == "Darwin" and platform.machine() == "arm64"

    def settings(self) -> None:
        cfg, example = self.repo / "config.yaml", self.repo / "config.example.yaml"
        self.say("Settings")
        if cfg.exists():
            print("   config.yaml already exists — kept as it is.")
            return
        self.plan.append(f"copy {example.name} → {cfg.name}")
        if not self.a.dry_run:
            text = example.read_text(encoding="utf-8")
            if self.apple_chip():             # speech on the graphics chip there
                text = text.replace('stt_engine: "whisper"', 'stt_engine: "mlx"')
            cfg.write_text(text, encoding="utf-8")

    def device_name(self) -> None:
        """This computer's name, as the phone and History show it (TASKS item 62)."""
        if not self.name.strip():
            return
        self.say("This computer's name")
        # The name rides in the environment, never in the command line, and is
        # cleaned by the same function Settings uses.
        self.run([self.venv_python(), "-c",
                  "import os; from assistant import config_store, device_identity; "
                  "n = device_identity.clean_name(os.environ['MC_DEVICE_NAME']); "
                  "config_store.set_values({'device': {'name': n}}, path='config.yaml'); "
                  "print('   ' + (n or '(automatic)'))"],
                 cwd=self.repo, env={"MC_DEVICE_NAME": self.name})

    def join_main_device(self) -> None:
        """This computer keeps a copy of the main device's calendar (assistant/sync).
        A NEW one only TAKES it: `sync reconcile` also sends what is here, and a
        new calendar's ready-made tags would overwrite the main device's."""
        self.say(f"Joining the main device, {self.a.hub}")
        self.run([self.venv_python(), "-c",
                  "import sys; from assistant import config_store; "
                  "config_store.set_values({'sync': {'hub': sys.argv[1]}}, path='config.yaml')", self.a.hub],
                 cwd=self.repo)
        if self.own_calendar:
            print("   This computer has a calendar of its own from before, so nothing was copied yet.")
            return
        self.run([self.venv_python(), "-c",
                  "import socket; from assistant.config import load_config; from assistant.db import get_db; "
                  "from assistant.sync.replica import Replica, http_transport; c = load_config().sync; "
                  "print('  ', Replica(get_db().path, c.replica_name or socket.gethostname(), "
                  "http_transport(c.hub, c.api_key, timeout=60)).pull(), 'rows copied')"],
                 cwd=self.repo, check=False)

    def role(self, role: str) -> None:
        self.say("This computer is: " + (
            "a model helper" if role == "helper" else "one that joins the main device" if self.a.hub
            else "the main device"))
        self.run([self.venv_python(), "-m", "assistant.host", "--role", role], cwd=self.repo)

    def jude_step(self) -> None:
        self.say("Jude — the Judaic study assistant")
        if (self.jude / ".git").is_dir():
            self.run(["git", "-C", self.jude, "pull", "--ff-only"], check=False)
        else:
            self.run(["git", "clone", "--depth", "1", JUDE_URL, self.jude])
        jpy = self.venv_python(self.jude)
        if not jpy.exists():
            self.new_venv(self.jude)
        # Jude is someone else's repo (a requirements.txt, no lock).
        self.run([self.uv, "pip", "install", "--python", jpy, "-r", "requirements.txt"], cwd=self.jude)
        if not (self.jude / "chroma_db").is_dir():       # its library, 2.2 GB
            self.run([jpy, "-m", "pip", "install", "huggingface_hub"], cwd=self.jude)
            self.run([jpy, "-c", "from huggingface_hub import snapshot_download; "
                      f"snapshot_download(repo_id='{JUDE_INDEX}', repo_type='dataset', "
                      "local_dir='.')"], cwd=self.jude)
        # Switch it on, pointed at the checkout beside this one.
        self.run([self.venv_python(), "-c",
                  "import yaml,pathlib; p=pathlib.Path('config.yaml'); "
                  "d=yaml.safe_load(p.read_text()) or {}; "
                  "j=d.setdefault('jude',{}); j['enabled']=True; "
                  "j['path']='../JudeTheJudaicChatBot'; "
                  "p.write_text(yaml.safe_dump(d, sort_keys=False))"], cwd=self.repo)

    def speech(self) -> None:
        """The model that turns speech into text, so the first spoken command
        does not wait for it. The check says so if this did not work."""
        self.say("The speech model")
        self.run([self.venv_python(), "-c",
                  "from assistant.config import load_config; from assistant.stt import speech_model; "
                  "print('  ', speech_model(load_config(), download=True))"], cwd=self.repo, check=False)

    def models(self) -> None:
        self.say("The assistant's model (several GB the first time)")
        ollama = self.find_ollama()
        if not ollama and not self.a.dry_run:
            print("   Ollama could not be installed, so the model is not downloaded.")
            return
        ollama = ollama or "ollama"
        # A server must be up for `pull`; start one if nothing answers.
        if not self.a.dry_run and not _port_open(11434):
            subprocess.Popen([ollama, "serve"], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            _wait_port(11434, 20)
        for name in self.model_names():
            self.run([ollama, "pull", name])

    #: Photo Finder's offline data, fetched ONCE here and never at run time
    #: (assistant/photos/DECISION.md has each licence). (folder, url, files
    #: kept from it — a .zip is unpacked, anything else saved as is).
    PHOTO_DATA = [
        ("geonames", "https://download.geonames.org/export/dump/cities1000.zip", ["cities1000.txt"]),
        ("geonames", "https://download.geonames.org/export/dump/admin1CodesASCII.txt",
         ["admin1CodesASCII.txt"]),
        ("geonames", "https://download.geonames.org/export/dump/countryInfo.txt", ["countryInfo.txt"]),
        # Face detector (YuNet, MIT) and embedder (SFace, Apache 2.0), pinned by hash.
        ("faces", "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
                  "face_detection_yunet/face_detection_yunet_2023mar.onnx",
         ["face_detection_yunet_2023mar.onnx"]),
        ("faces", "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
                  "face_recognition_sface/face_recognition_sface_2021dec.onnx",
         ["face_recognition_sface_2021dec.onnx"]),
        # Any object (DINOv2 ViT-S/14, Apache 2.0, the ONNX export), pinned by hash.
        ("objects", "https://huggingface.co/onnx-community/dinov2-small/resolve/main/onnx/model.onnx",
         ["dinov2_small.onnx"]),
        # Words for what is in a photo (OpenAI CLIP ViT-B/16, MIT; the ONNX export), pinned by hash.
        ("clip", "https://huggingface.co/Xenova/clip-vit-base-patch16/resolve/main/onnx/vision_model.onnx",
         ["vision_model.onnx"]),
        ("clip", "https://huggingface.co/Xenova/clip-vit-base-patch16/resolve/main/onnx/text_model.onnx",
         ["text_model.onnx"]),
        ("clip", "https://huggingface.co/Xenova/clip-vit-base-patch16/resolve/main/tokenizer.json",
         ["tokenizer.json"]),
    ]
    PHOTO_SHA256 = {
        "face_detection_yunet_2023mar.onnx":
            "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
        "face_recognition_sface_2021dec.onnx":
            "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
        "dinov2_small.onnx":
            "f22797eabf810a75e41de68d378541ebea372122b25c4ce3ef25ff618250c20a",
        "vision_model.onnx":
            "b5170b47c0ecc667c9af5b42ed460c341377706d1466d177798c65fe49ea1e6b",
        "text_model.onnx":
            "19f40c7988af119fc50dabfe8015da8595c0372000e2c1f1a6289e35930577aa",
        "tokenizer.json":
            "72ed5c96db5729294468543e4bc75fce14ca63f58e37300290189ba1c1e52b85",
    }

    def photo_data(self) -> None:
        """Place names (GeoNames, CC BY 4.0) and the models for Photo Finder. Machine-wide and
        not personal; a file already there is kept, so an update does not
        re-download. Nothing is fatal: the check names what is missing."""
        import hashlib
        import io
        import urllib.request
        import zipfile
        self.say("Photo Finder's offline place names and models")
        base = _photo_folder()
        for folder, url, files in self.PHOTO_DATA:
            dest = base / folder
            if all((dest / f).exists() for f in files):
                continue
            self.plan.append(f"download {url}")
            if self.a.dry_run:
                continue
            try:
                dest.mkdir(parents=True, exist_ok=True)
                with urllib.request.urlopen(url, timeout=120) as r:
                    data = r.read()
                if url.endswith(".zip"):
                    with zipfile.ZipFile(io.BytesIO(data)) as z:
                        for f in files:
                            (dest / f).write_bytes(z.read(f))
                else:
                    want = self.PHOTO_SHA256.get(files[0])
                    if want and hashlib.sha256(data).hexdigest() != want:
                        print(f"   {files[0]} did not match its pinned hash; not installed.")
                        continue
                    (dest / files[0]).write_bytes(data)
            except Exception as e:  # noqa: BLE001 — optional data, never fatal
                print(f"   Could not download {url.rsplit('/', 1)[-1]} ({type(e).__name__}); "
                      "photo places stay unknown until the installer runs again.")

    def scan_data(self) -> None:
        """What the Translate tab reads scanned pages with. Never fatal."""
        self.say("The files for reading scanned documents")
        self.run([self.venv_python(), "-m", "assistant.features.translate.ocr"], cwd=self.repo, check=False)

    def model_names(self) -> list[str]:
        """What config.yaml names (the engine's model, its verifier, and the
        label embedder) — read through the venv, which has the YAML parser."""
        if not self.venv_python().exists():
            return ["<ollama.model from config.yaml>"] if self.a.dry_run else ["llama3.1:8b"]
        out = subprocess.run(
            [str(self.venv_python()), "-c",
             "from assistant.config import load_config; c=load_config().ollama; "
             "from assistant.engine.label import embed; "
             "print('\\n'.join(dict.fromkeys(m for m in (c.model, getattr(c,'verify_model',''), "
             "embed.MODEL) if m)))"],
            cwd=str(self.repo), capture_output=True, text=True)
        return [l for l in out.stdout.split() if l] or ["llama3.1:8b"]

    def choose_icons(self) -> None:
        """Where the app icons go — the person's choice (DEVQA Q71). An update
        keeps the last answer unless told otherwise."""
        before = self.marker()
        if self.system == "Darwin":
            self.choose_mac_folder(before)
            self.build = self.ours_or_ok()
            return
        if self.a.desktop_icons:
            self.desktop_icons = self.a.desktop_icons == "yes"
        elif "desktop_icons" in before and self.state != "fresh":
            self.desktop_icons = bool(before["desktop_icons"])
        else:
            where = "the Start menu" if self.system == "Windows" else "the applications menu"
            self.desktop_icons = self.ask(f"The apps go in {where}. Also put icons on your Desktop?", False)

    def choose_mac_folder(self, before: dict) -> None:
        if self.a.apps_dir:
            self.apps_dir = Path(self.a.apps_dir).expanduser()
        elif before.get("apps_dir") and self.state != "fresh":
            self.apps_dir = Path(before["apps_dir"])
        elif not self.quiet:
            print("\n? Where should the app icons go?\n"
                  "   1. Applications ▸ MACalendar APPs (recommended)\n"
                  "   2. Your Desktop\n"
                  "   3. Another folder")
            got = _input("  1, 2 or 3 [1]: ").strip()
            if got == "2":
                self.apps_dir = Path.home() / "Desktop"
            elif got == "3":
                typed = _input("  Folder (it is created if missing): ").strip()
                if typed:
                    self.apps_dir = Path(typed).expanduser()

    def apps(self, role: str, with_jude: bool) -> None:
        self.say("The apps")
        names = ["MACalendar Server"] if role == "helper" else \
            ["MACalendar Server", "MACalendar", "MACalendar HUD"] + (["Jude"] if with_jude else [])
        if self.system == "Darwin":
            if not self.build:
                print("   Left the existing apps alone.")
                return
            print(f"   into {self.apps_dir}")
            # An app that comes out identical keeps its Desktop approval, so a
            # routine update asks nothing. A reinstall is a fresh start and
            # clears the decisions too, in case one is stuck on Don't Allow.
            env = {"MACALENDAR_APPS_DIR": str(self.apps_dir)}
            if self.state == "reinstall":
                env["MACALENDAR_RESET_APPROVALS"] = "1"
            for name in names:
                self.run(["bash", self.repo / "scripts" / "build_apps.sh", "--install", name],
                         env=env)
            # so the Server's "Open calendar" and "Open at login" find them
            self.run([self.venv_python(), "-c",
                      f"from assistant.host import role; role.remember('apps_dir', {str(self.apps_dir)!r})"],
                     cwd=self.repo)
            return
        py = self.venv_python()
        entries = desktop_entries(self.repo, py, role, with_jude)
        if self.system == "Windows":
            folders = [START_MENU] + ([DESKTOP] if self.desktop_icons else [])
            for folder in folders:
                for name, (target, args) in windows_shortcuts(self.repo, py, role).items():
                    self.run(["powershell", "-NoProfile", "-Command",
                              shortcut_ps(name, target, args, self.repo, folder)])
            return
        folders = [Path.home() / ".local" / "share" / "applications"]
        if self.desktop_icons:
            folders.append(linux_desktop())
        for folder in folders:
            for fname, text in entries.items():
                self.plan.append(f"write {folder / fname}")
                if self.a.dry_run:
                    print(f"   (dry run) write {folder / fname}")
                    continue
                folder.mkdir(parents=True, exist_ok=True)
                (folder / fname).write_text(text)
                if folder != folders[0]:
                    # a Desktop launcher must be executable, and GNOME asks
                    # it to be marked trusted before it will run it
                    os.chmod(folder / fname, 0o755)
                    subprocess.run(["gio", "set", str(folder / fname),
                                    "metadata::trusted", "true"], capture_output=True)

    def ours_or_ok(self) -> bool:
        """The Mac apps are NO TOUCH (CLAUDE.md): if they are already installed
        from a DIFFERENT folder, replacing them repoints them — ask first."""
        if not (self.apps_dir / "MACalendar Server.app").exists():
            return True
        if self.marker().get("root") == str(self.root):
            return True
        return self.ask(f"MACalendar's apps are already in {self.apps_dir}, installed from "
                        "another folder. Replace them so they run from this one?", False)

    def autostart(self) -> None:
        if not self.login:
            return
        self.run([self.venv_python(), "-c",
                  "from assistant.host import autostart; print(autostart.enable())"],
                 cwd=self.repo)

    def launch(self) -> None:
        if self.a.no_launch:
            return
        self.say("Starting MACalendar Server (it sits in the menu bar / system tray)")
        app = self.apps_dir / "MACalendar Server.app"
        if self.system == "Darwin" and app.exists() and not self.a.no_apps:
            self.run(["open", "-a", app], check=False)
        elif not self.a.dry_run:
            flags = {"creationflags": 0x00000008} if self.system == "Windows" else \
                {"start_new_session": True}
            subprocess.Popen([str(self.venv_python()), "-m", "assistant.host"],
                             cwd=str(self.repo), stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, **flags)

    def verify(self) -> bool:
        """Does it work? One line per check: ✓, ✗ with what to do, or – for a
        part that is left out and not needed. The installer ends with this, and
        ``--verify`` runs only this, so a person, or an AI agent driving the
        install, can tell done from broken."""
        self.say("Checking that it works")
        if self.a.dry_run:
            print("   (dry run) the checks below would run against the installed copy")
            return True
        again = "run the installer again: it puts back what is missing"
        py = self.venv_python()
        if not py.exists():
            self.failed = [("the program", "it is not installed: run the installer")]
            print(f"   ✗ no installed copy at {self.repo}")
            return False
        r = subprocess.run([str(py), "-c", _VERIFY], cwd=str(self.repo),
                           capture_output=True, text=True,
                           env=dict(os.environ, MACALENDAR_NO_WARMUP="1",
                                    MACALENDAR_NO_DISCOVERY="1"))
        try:
            checks = json.loads(r.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            print("   ✗ the checks could not run:\n" + (r.stderr or r.stdout)[-2000:])
            self.failed = [("the checks", again)]
            return False
        if len([c for c in checks if c[0] == "scanned pages"]):          # the hub, not a helper
            gone = [f for d, _, files in self.PHOTO_DATA for f in files
                    if not (_photo_folder() / d / f).exists()]
            checks.append(["Photo Finder's files", None if gone else True,
                           f"{len(gone)} missing, so photos are found by less. To get them, run the installer again" if gone else "", ""])
        for name, good, detail, fix in checks:
            if name == "the language model" and self.a.no_model and not good:
                good, detail = None, "left out, as you asked (--no-model)"
            print(f"   {'✓' if good else '–' if good is None else '✗'} {name}" + (f": {detail}" if detail else ""))
            if good is not None and not good:
                self.failed.append((name, fix or again))
        print("   Something above needs fixing." if self.failed else "   All good.")
        return not self.failed

    def remember(self) -> None:
        if self.a.dry_run:
            return
        import datetime
        (self.root / "install.json").write_text(json.dumps({
            "root": str(self.root), "system": self.system,
            "installed_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "apps_dir": str(self.apps_dir) if self.system == "Darwin" else "",
            "desktop_icons": self.desktop_icons}, indent=2))

    def may_delete_file(self) -> bool:
        """Delete the installer the person downloaded, at the end? Asked only
        of a file that is one: never a checkout's own copy."""
        p = Path(self.a.installer_file)
        if not p.is_file() or not p.name.startswith("install-macalendar"):
            return False
        if any((d / ".git").exists() or d == self.root for d in p.resolve().parents):
            return False                  # a file in ANY git checkout is source, not a download
        return self.ask(f"Delete the installer you downloaded ({p}) once everything works? "
                        "You won't need it again.", True)

    def tidy_up(self) -> None:
        if self.a.installer_file and self.delete_file:
            self.plan.append(f"delete {self.a.installer_file}")
            if not self.a.dry_run:
                Path(self.a.installer_file).unlink()
            print(f"\n   Deleted {self.a.installer_file}.")

    def take_off(self) -> None:
        """Take MACalendar off this computer. It lists everything, stops the
        server and turns off open at login; the DELETING is one line the person
        pastes. An installer script never deletes an app (CLAUDE.md, no touch;
        test_app_install_is_no_touch.py)."""
        found = self.marker()
        if not found:
            raise SystemExit(f"✗ No MACalendar install in {self.root} (another folder? add --root FOLDER).")
        parts = [p for p in (self.repo, self.jude, self.root / "install.json") if p.exists()]
        if self.system == "Darwin":
            apps = Path(found.get("apps_dir") or APPS_DIR)
            parts += [p for n in ("MACalendar Server", "MACalendar", "MACalendar HUD", "Jude")
                      if (p := apps / f"{n}.app").exists()]
        elif self.system == "Linux":
            parts += [p for d in (Path.home() / ".local/share/applications", linux_desktop())
                      for n in desktop_entries(self.repo, self.venv_python(), "primary", False)
                      if (p := d / n).exists() and f"Path={self.repo}\n" in p.read_text()]
        print("This takes MACalendar off this computer:\n" + "\n".join(f"   {p}" for p in parts))
        if self.system == "Windows":
            print("   and the MACalendar shortcuts in the Start menu and on the Desktop")
        print("Your own data (~/.assistant_tools: calendar, to-dos, vocabulary) stays. So do Ollama and uv.")
        if not self.ask("Stop it now and turn off open at login?", bool(self.a.yes)):
            print("Nothing was changed.")
            return
        stop_running_server(self.root)
        if self.venv_python().exists():
            self.run([self.venv_python(), "-c", "from assistant.host import autostart; autostart.disable()"],
                     cwd=self.repo, check=False)
        quote = (lambda p: f"'{p}'") if self.system == "Windows" else (lambda p: shlex.quote(str(p)))
        rm = "Remove-Item -Recurse -Force " if self.system == "Windows" else "rm -rf "
        print("\nStopped. Now paste this line to delete it:\n\n   " + rm
              + (", " if self.system == "Windows" else " ").join(map(quote, parts)))
        print("\nIts models are kept too. To delete them:  ollama rm " + " ".join(self.model_names())
              + f"\nYour data as well, FOR GOOD, there is no copy:  {rm}{quote(Path.home() / '.assistant_tools')}")

    # -- the whole thing --------------------------------------------------------

    def main(self) -> None:
        self.check_python()
        if self.a.verify:
            raise SystemExit(0 if self.verify() else 1)
        if self.a.remove:
            return self.take_off()
        print(f"MACalendar installer: {self.system}, into {self.root}")
        self.state = self.existing()
        if self.state == "keep":
            print("\n  Left as it is: nothing was changed.")
            return
        self.code()
        self.questions()
        self.tools()
        self.packages()
        self.settings()
        self.device_name()
        hub = self.this_role == "primary"
        self.role(self.this_role)
        if self.a.hub and hub:
            self.join_main_device()
        if self.with_jude:
            self.jude_step()
        if hub:                       # a helper only lends its language model
            self.speech()
        if not self.a.no_model:
            self.models()
            if hub:
                self.photo_data()
                self.scan_data()
        if not self.a.no_apps:
            self.apps(self.this_role, self.with_jude)
        self.autostart()
        self.remember()
        ok = self.verify()
        self.launch()
        if not ok:
            raise SystemExit(unfinished(self.failed, self.repo))
        self.tidy_up()
        print(summary(self.root, self.this_role, self.system, launched=not self.a.no_launch,
                      hub=self.a.hub or ""))


def unfinished(failed: list, repo: Path) -> str:
    name, fix = failed[0]
    return (f"\n✗ Not finished: {name}" + (f" (and {len(failed) - 1} more, above)" if failed[1:] else "")
            + f".\n  Do this: {fix}.\n  Then check again: python3 \"{repo / 'install' / 'install.py'}\" --verify")


def _photo_folder() -> Path:
    return Path(os.environ.get("MACALENDAR_PHOTO_MODELS")
                or Path.home() / ".assistant_tools" / "photo_models")


# -- per-platform pieces (pure, so they are tested) ------------------------------

def desktop_exec(*argv: str) -> str:
    """An Exec= value the desktop-entry spec accepts. Single quotes and a bare
    `&&` are reserved characters there, so GNOME may refuse to launch the
    entry (it did, 2026-10-22). Each argument goes in double quotes with ` $ " \\
    escaped, then every backslash is doubled: the spec applies its string
    escapes before its quoting rule."""
    def arg(a: str) -> str:
        quoted = "".join("\\" + ch if ch in '"`$\\' else ch for ch in a)
        return '"' + quoted.replace("\\", "\\\\") + '"'
    return " ".join(arg(a) for a in argv)


def desktop_entries(repo: Path, py: Path, role: str, with_jude: bool) -> dict[str, str]:
    """Linux applications-menu entries. Path= sets the folder, so no `cd`."""
    icon = repo / "MACalendar-iOS" / "MACalendar-iOS" / "Assets.xcassets" / "AppIcon.appiconset" / "AppIcon-1024.png"
    hud_icon = repo / "assistant" / "calendar_ui" / "assets" / "hud_icon.png"

    def entry(name, comment, exec_, icon_path=icon):
        return ("[Desktop Entry]\nType=Application\n"
                f"Name={name}\nComment={comment}\n"
                f"Exec={exec_}\nPath={repo}\nIcon={icon_path}\n"
                "Terminal=false\nCategories=Office;Calendar;\n")
    out = {"macalendar-server.desktop": entry(
        "MACalendar Server", "The assistant's brain, in the system tray",
        desktop_exec(str(py), "-m", "assistant.host"))}
    if role == "primary":
        out["macalendar.desktop"] = entry(
            "MACalendar", "Your calendar",
            desktop_exec("sh", "-c", f'("{py}" -m assistant.host --background &) ; '
                                     f'exec "{py}" -m assistant.main'))
        out["macalendar-hud.desktop"] = entry(
            "MACalendar HUD", "The floating thinking card",
            desktop_exec(str(py), "-m", "assistant.thinking_hud"), hud_icon)
    return out


def windows_shortcuts(repo: Path, py: Path, role: str) -> dict[str, tuple[str, str]]:
    """Start-menu shortcuts: name -> (target, arguments). pythonw: no console."""
    pyw = str(py).replace("python.exe", "pythonw.exe")
    out = {"MACalendar Server": (pyw, "-m assistant.host")}
    if role == "primary":
        out["MACalendar"] = ("cmd.exe", f'/c start "" "{pyw}" -m assistant.host --background '
                                        f'& start "" "{pyw}" -m assistant.main')
        out["MACalendar HUD"] = (pyw, "-m assistant.thinking_hud")
    return out


START_MENU = r"$env:APPDATA\Microsoft\Windows\Start Menu\Programs\MACalendar"
DESKTOP = "$([Environment]::GetFolderPath('Desktop'))"


def linux_desktop() -> Path:
    """The Desktop folder, in the person's own language (xdg-user-dir)."""
    try:
        got = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True)
        if got.returncode == 0 and got.stdout.strip():
            return Path(got.stdout.strip())
    except OSError:
        pass
    return Path.home() / "Desktop"


def shortcut_ps(name: str, target: str, args: str, repo: Path, folder: str = START_MENU) -> str:
    esc = lambda s: str(s).replace("'", "''")
    return (f"New-Item -ItemType Directory -Force -Path \"{folder}\" | Out-Null; "
            f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut(\"{folder}\\{esc(name)}.lnk\"); "
            f"$s.TargetPath='{esc(target)}'; $s.Arguments='{esc(args)}'; "
            f"$s.WorkingDirectory='{esc(repo)}'; $s.Save()")


def summary(root: Path, role: str, system: str, launched: bool = True, hub: str = "") -> str:
    where = {"Darwin": "the menu bar", "Windows": "the system tray (by the clock)"}.get(
        system, "the system tray")
    lines = ["", "✓ Installed.", f"  Everything is in {root}.",
             f"  MACalendar Server now runs in {where}." if launched else
             f"  Start MACalendar Server; it will sit in {where}."]
    if hub:
        lines += [f"  It shows the calendar of your main device, {hub}. Phones are paired there."]
    elif role == "primary":
        lines += ["  Next: in its menu choose “Pair a phone or tablet…” and point your",
                  "  iPhone's Camera at the code. (The iPhone app itself: INSTALL.md, iPhone and iPad.)",
                  "  If the phone can't reach it on your Wi-Fi, allow port 8080 in this computer's",
                  "  firewall. Away from home, install Tailscale on both with the same account."]
    else:
        lines += ["  Next: in its menu choose “Helper code & log…”, then on your main device:",
                  "  MACalendar Server ▸ Servers & logs ▸ Add a helper, and type the code."]
    updater = root / "MACalendar" / "install" / "install.py"
    lines.append(f"  To update later: python3 \"{updater}\"   (to remove it, add --remove)")
    return "\n".join(lines)


#: Run by the INSTALLED copy's Python (it has the packages). Prints one JSON
#: line: [[check, ok, detail, what to do], …], ok None for a part that is left
#: out and not needed. EVERY model or data file the installer downloads has a
#: check here (test_every_download_is_installed_and_checked). Never writes: the brain is built with its
#: warm-up and network announcement off, and only /health is asked.
_VERIFY = r"""
import json, os, socket
res = []
def check(name, fn):
    fix = ""
    try:
        good, detail, *more = fn()
        fix = more[0] if more else ""
    except Exception as e:
        good, detail = False, f"{type(e).__name__}: {e}"
    res.append([name, good, detail, fix])

def qt():
    import PyQt6.QtWidgets
    return True, ""
def nlp():
    import spacy
    spacy.load("en_core_web_sm")
    return True, ""
def brain():
    from assistant.api.server import create_app
    code = create_app().test_client().get("/health").status_code
    return code == 200, "" if code == 200 else f"/health answered {code}"
def role():
    from assistant.host import role as r
    return True, {"primary": "a computer with a calendar", "helper": "a model helper"}[r.get()]
def engine_models():
    # A shipped model that does not load is not an error to the engine: it
    # falls back to its rules without a word. So it is checked here, where an
    # update looks (the PC hub had no scikit-learn for weeks, 2026-11-30).
    from assistant.engine.decompose_validate import kind_router
    from assistant.engine.label.model import LabelModel
    broken = [f"{k} labels" for k in ("event", "task")
              if LabelModel.path_for(k, "base").exists()
              and LabelModel._read(k, LabelModel.path_for(k, "base")) is None]
    if kind_router.MODEL_PATH.exists() and kind_router.load() is None:
        broken.append("kind router")
    if broken:
        return False, ("these do not load: " + ", ".join(broken)
                       + ". Run: uv sync --frozen --inexact --extra nlp")
    return True, ""
def model():
    import urllib.request
    from assistant.config import load_config
    want = load_config().ollama.model
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=3) as f:
            have = {m["name"] for m in json.loads(f.read()).get("models", [])}
    except OSError:
        return False, "Ollama isn't running", "open MACalendar Server, which starts it"
    ok = want in have or f"{want}:latest" in have
    return ok, want if ok else f"{want} is not downloaded", f"run: ollama pull {want}"
def speech():
    from assistant.config import load_config
    from assistant.stt import speech_model
    try:
        return True, speech_model(load_config())
    except Exception:
        return False, "the speech model is not downloaded"
def joined():
    import socket
    from assistant.config import load_config
    from assistant.db import get_db
    from assistant.sync.replica import Replica, http_transport
    c = load_config().sync
    if not c.hub:
        return True, "this is it"
    if Replica(get_db().path, socket.gethostname(), http_transport(c.hub, c.api_key)).cursor() is None:
        return (False, f"nothing was copied from {c.hub} yet",
                "in the MACalendar folder run: .venv/bin/python -m assistant.sync reconcile   "
                "(it shows both calendars; add --apply to join them)")
    return True, c.hub
def scans():
    from assistant.features.translate import ocr
    lost = ocr.missing(tuple(ocr.FILES))
    return (None if lost else True), lost

check("windows (Qt)", qt)
check("sentences (spaCy)", nlp)
check("the brain starts", brain)
check("the engine's models", engine_models)
def photos():
    import PIL
    return True, f"Pillow {PIL.__version__}"
check("photo reading", photos)
check("this computer's role", role)
check("the language model", model)
if role()[1] != "a model helper":                # a helper hears and reads nothing itself
    check("the main device", joined)
    check("speech", speech)
    check("scanned pages", scans)
print(json.dumps(res))
"""


def main_device_nearby() -> str:
    """The address of a main device that announces itself on this network, ""
    for none: one question to Bonjour (assistant/pairing/discovery.py answers).
    A computer that only keeps a copy answers too, and says whose."""
    import re
    import socket
    import urllib.request
    ask = (b"\0\1\0\0\0\1\0\0\0\0\0\0" + b"\x0b_macalendar\x04_tcp\x05local\0" + b"\0\x0c\0\1")
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(2)
            s.sendto(ask, ("224.0.0.251", 5353))
            while True:
                for url in re.findall(rb"http://[0-9.]+:[0-9]+", s.recvfrom(9000)[0]):
                    try:
                        with urllib.request.urlopen(url.decode() + "/sync/status", timeout=2) as f:
                            return json.loads(f.read()).get("hub") or url.decode()
                    except (OSError, ValueError):
                        continue            # an address that does not reach it from here
    except OSError:                         # nobody answered, or no network
        return ""


def stop_running_server(root: Path | str = "", name: str = INSTANCE) -> bool:
    """Ask a running MACalendar Server to quit (its tray listens on a local
    socket, assistant/host/tray.py). True when one answered. Best effort.

    The message names THIS install's folder, and a tray quits only if it runs
    from there: updating ~/MACalendar must not stop a server someone runs from
    another checkout on the same machine."""
    msg = f"quit {root}".strip().encode()
    try:
        if os.name == "nt":
            with open("\\\\.\\pipe\\" + name, "wb") as f:     # \\.\pipe\<name>
                f.write(msg)
        else:
            import socket
            import tempfile
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(2)
                s.connect(os.path.join(tempfile.gettempdir(), name))
                s.sendall(msg)
        import time
        time.sleep(1.5)                  # let it stop what it started
        return True
    except OSError:
        return False


def _input(prompt: str) -> str:
    """input(), but the end of input is an empty answer — the default — not
    a crash (a closed terminal, or answers piped in that run out)."""
    try:
        return input(prompt)
    except EOFError:
        print()
        return ""


def _args_it_knows(argv: list, source: str) -> list:
    """The arguments to hand another installer version: without --existing
    (the question is answered: "update"), and without any option that version
    does not define — an unknown option would stop it with a usage error."""
    out, i = [], 0
    while i < len(argv):
        a = argv[i]
        takes = i + 1 < len(argv) and not argv[i + 1].startswith("--")
        if a.startswith("--") and (a == "--existing" or f'"{a}"' not in source):
            i += 2 if takes else 1
            continue
        out.append(a)
        i += 1
    return out


def _force_remove(func, path, _exc) -> None:
    """rmtree on Windows: git leaves read-only files."""
    import stat
    os.chmod(path, stat.S_IWRITE)
    func(path)


def _port_open(port: int) -> bool:
    import socket
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _wait_port(port: int, seconds: float) -> None:
    import time
    end = time.time() + seconds
    while time.time() < end and not _port_open(port):
        time.sleep(0.5)


def parse(argv=None):
    p = argparse.ArgumentParser(description="Install MACalendar.")
    p.add_argument("--root", default=os.environ.get("MACALENDAR_HOME")
                   or str(Path.home() / "MACalendar"),
                   help="the one folder everything goes in (default ~/MACalendar)")
    p.add_argument("--role", choices=("primary", "helper"),
                   help="primary: your main device, or with --hub one that joins it; "
                        "helper: it only lends its model")
    p.add_argument("--hub", metavar="ADDRESS", help="join this main device instead of being one")
    p.add_argument("--jude", choices=("yes", "no"))
    p.add_argument("--yes", action="store_true", help="take every default, ask nothing")
    p.add_argument("--dry-run", action="store_true", help="print the steps, change nothing")
    p.add_argument("--device-name", help="this computer's name as the phone shows it "
                   "(default: its own name; also MACALENDAR_DEVICE_NAME)")
    p.add_argument("--no-model", action="store_true",
                   help="leave out Ollama, the language model, photo and scan files")
    p.add_argument("--no-apps", action="store_true")
    p.add_argument("--no-autostart", action="store_true")
    p.add_argument("--no-launch", action="store_true")
    p.add_argument("--verify", action="store_true",
                   help="only check that an existing install works (exit 1 if not)")
    p.add_argument("--remove", action="store_true",
                   help="stop MACalendar, turn off open at login and show the line that deletes it")
    p.add_argument("--branch", help="update to this branch (default: the repository's own, main)")
    p.add_argument("--existing", choices=("update", "reinstall", "keep"),
                   help="when MACalendar is already installed: update it (default), delete "
                        "and reinstall it, or leave it as it is")
    p.add_argument("--apps-dir", help="macOS: the folder the app icons go in "
                                      "(default /Applications/MACalendar APPs)")
    p.add_argument("--desktop-icons", choices=("yes", "no"),
                   help="Linux / Windows: also put icons on the Desktop")
    p.add_argument("--installer-file", help="the downloaded installer, offered for deletion "
                                            "at the end (stage one passes it)")
    p.add_argument("--system", help=argparse.SUPPRESS)       # tests: plan another OS
    p.add_argument("--repo-url", help=argparse.SUPPRESS)     # tests: clone a local copy
    return p.parse_args(argv)


if __name__ == "__main__":
    a = parse()
    Installer(a, system=a.system).main()
