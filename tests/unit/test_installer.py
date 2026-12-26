"""The installer (DEVQA Q70): one small file per OS, one stage two for all.

Planned, not run: every test drives ``install/install.py`` in dry-run (or
calls its pure pieces), so nothing is cloned, installed or written outside
tmp_path. The REAL install is ``scripts/install_test.sh``, in clean containers
every week (.github/workflows/install.yml).
"""
from __future__ import annotations

import ast
import importlib.util
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
INSTALL = ROOT / "install"


@pytest.fixture(scope="module")
def inst():
    spec = importlib.util.spec_from_file_location("mc_install", INSTALL / "install.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _plan(inst, tmp_path, system, *extra, uv="/opt/uv/uv"):
    args = inst.parse(["--dry-run", "--root", str(tmp_path / "root"), "--no-launch", *extra])
    i = inst.Installer(args, system=system)
    i.find_uv = lambda: uv          # this machine's own uv must not decide the plan
    i.main()
    return i.plan


@pytest.mark.parametrize("system", ["Darwin", "Linux", "Windows"])
def test_every_os_gets_the_code_its_packages_and_a_role(inst, tmp_path, system):
    plan = "\n".join(_plan(inst, tmp_path, system, "--no-apps"))
    assert "git clone --depth 1 https://github.com/GilCaplan/MACalendar.git" in plan
    assert "spacy download en_core_web_sm" in plan
    assert "-m assistant.host --role primary" in plan
    # uv.lock's exact versions (what CI tested), on a Python uv brings: the
    # system's was too new on Fedora and Arch and too old on Ubuntu 22.04.
    # The venv is seeded with pip, because spaCy's model and the scan reader
    # install with it, and --inexact keeps what they added.
    assert "/opt/uv/uv venv --seed --python-preference only-managed --python 3.12" in plan
    assert "/opt/uv/uv sync --frozen --inexact --extra nlp" in plan
    assert ("--extra mlx" in plan) == (system == "Darwin" and inst.platform.machine() == "arm64")
    py = "Scripts/python.exe" if system == "Windows" else "bin/python"
    assert f".venv/{py} -m spacy" in plan


def test_uv_is_fetched_when_it_is_missing(inst, tmp_path):
    plan = _plan(inst, tmp_path, "Linux", "--no-apps", "--no-model", uv=None)
    assert "https://astral.sh/uv/install.sh" in " ".join(plan)
    assert "winget install -e --id astral-sh.uv" in " ".join(_plan(inst, tmp_path, "Windows", "--no-apps", uv=None))


def test_the_installer_runs_on_the_oldest_python_a_supported_system_has():
    """A Mac's command-line tools bring 3.9, Ubuntu 22.04 has 3.10; the app's
    own Python comes later."""
    ast.parse((INSTALL / "install.py").read_text(), feature_version=(3, 9))


def test_the_lock_is_committed_and_names_every_dependency():
    """uv.lock is what installs; a dependency added to pyproject.toml without
    re-locking would be missing from every uv install (CI's `uv lock --check`
    catches it on a PR; this says so on a laptop)."""
    import tomllib
    lock = (ROOT / "uv.lock").read_text(encoding="utf-8")
    deps = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    for dep in deps:
        name = re.split(r"[<>=!~\[; ]", dep, maxsplit=1)[0].lower().replace("_", "-")
        assert f'name = "{name}"' in lock, f"{name} is not in uv.lock: run `uv lock`"


def test_everything_goes_in_one_folder(inst, tmp_path):
    plan = _plan(inst, tmp_path, "Linux", "--no-apps", "--no-model")
    root = str((tmp_path / "root").resolve())
    for step in plan:
        paths = re.findall(r"(/\S+)", step)
        for p in paths:
            if p.startswith(("/opt/", "/usr/", "/bin/")) or "://" in step or p == "/c":
                continue
            assert p.startswith(root) or p.startswith(sys.executable), (step, p)


def test_a_helper_gets_only_the_server(inst, tmp_path):
    entries = inst.desktop_entries(Path("/r"), Path("/r/.venv/bin/python"), "helper", False)
    assert list(entries) == ["macalendar-server.desktop"]
    shortcuts = inst.windows_shortcuts(Path("C:/r"), Path("C:/r/.venv/Scripts/python.exe"), "helper")
    assert list(shortcuts) == ["MACalendar Server"]


def test_linux_menu_entries_start_the_server_quietly_with_the_calendar(inst, tmp_path):
    repo = tmp_path / "MACalendar"
    e = inst.desktop_entries(repo, repo / ".venv" / "bin" / "python", "primary", False)
    assert set(e) == {"macalendar-server.desktop", "macalendar.desktop", "macalendar-hud.desktop"}
    assert "-m assistant.host --background" in e["macalendar.desktop"]
    assert "-m assistant.main" in e["macalendar.desktop"]
    assert all(t.startswith("[Desktop Entry]\nType=Application\n") for t in e.values())


def test_windows_shortcuts_use_pythonw_so_no_console_opens(inst):
    s = inst.windows_shortcuts(Path("C:/r"), Path("C:/r/.venv/Scripts/python.exe"), "primary")
    assert s["MACalendar Server"][0].endswith("pythonw.exe")
    ps = inst.shortcut_ps("MACalendar", *s["MACalendar"], Path("C:/r"))
    assert "WScript.Shell" in ps and "MACalendar.lnk" in ps


def test_the_mac_apps_are_not_repointed_without_asking(inst, tmp_path, monkeypatch):
    """No-touch (CLAUDE.md): apps installed from another folder stay put."""
    apps = tmp_path / "MACalendar APPs"
    (apps / "MACalendar Server.app").mkdir(parents=True)
    monkeypatch.setattr(inst, "APPS_DIR", apps)
    plan = "\n".join(_plan(inst, tmp_path, "Darwin", "--no-model"))
    assert "build_apps.sh" not in plan
    (tmp_path / "root").mkdir(exist_ok=True)
    (tmp_path / "root" / "install.json").write_text(
        '{"root": "%s"}' % (tmp_path / "root").resolve())
    plan = "\n".join(_plan(inst, tmp_path, "Darwin", "--no-model"))
    assert "build_apps.sh --install MACalendar Server" in plan, "our own install: updated"


def test_jude_is_asked_about_and_left_out_by_default(inst, tmp_path):
    assert "JudeTheJudaicChatBot" not in "\n".join(_plan(inst, tmp_path, "Linux", "--no-apps", "--no-model"))
    plan = "\n".join(_plan(inst, tmp_path, "Linux", "--no-apps", "--no-model", "--jude", "yes"))
    assert "JudeTheJudaicChatBot.git" in plan and "requirements.txt" in plan


def test_stage_two_needs_nothing_but_the_standard_library():
    """It runs before any package is installed."""
    tree = ast.parse((INSTALL / "install.py").read_text())
    mods = {n.names[0].name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import)}
    mods |= {n.module.split(".")[0] for n in ast.walk(tree)
             if isinstance(n, ast.ImportFrom) and n.module and n.level == 0}
    assert mods <= set(sys.stdlib_module_names) | {"__future__"}, mods - set(sys.stdlib_module_names)


def test_one_script_for_mac_and_linux_detects_which():
    path = INSTALL / "install-macalendar.sh"
    assert subprocess.run(["bash", "-n", str(path)]).returncode == 0
    text = path.read_text()
    assert 'uname -s' in text and "Darwin)" in text and "Linux)" in text
    assert "MINGW*" in text and "install-macalendar-windows.ps1" in text, "Windows is pointed at its own"
    assert "https://github.com/GilCaplan/MACalendar.git" in text
    assert "install/install.py" in text and '${@+"$@"}' in text, "bash 3.2-safe hand-over"
    assert "--installer-file" in text, "the downloaded file is offered for deletion"
    assert "pull" not in text, "an existing copy is install.py's question, not stage one's"
    assert "FETCH_HEAD:install/install.py" in text, "the NEWEST installer asks"
    assert path.stat().st_mode & 0o111, "executable"


def test_the_windows_stage_one_hands_over(tmp_path):
    text = (INSTALL / "install-macalendar-windows.ps1").read_text()
    assert "winget install" in text and "install\\install.py" in text
    assert "--installer-file" in text and "pull" not in text
    assert "FETCH_HEAD:install/install.py" in text, "the NEWEST installer asks"
    if shutil.which("pwsh"):
        r = subprocess.run(["pwsh", "-NoProfile", "-Command",
                            f"$null = [ScriptBlock]::Create((Get-Content -Raw '{INSTALL / 'install-macalendar-windows.ps1'}'))"])
        assert r.returncode == 0


def test_the_readme_points_at_files_that_exist():
    readme = (ROOT / "README.md").read_text()
    for url in re.findall(r"https://raw\.githubusercontent\.com/GilCaplan/MACalendar/main/(\S+?)[)`\s|]", readme):
        assert (ROOT / url).exists(), url
    for f in ("install-macalendar.sh", "install-macalendar-windows.ps1", "INSTALL.md"):
        assert f in readme


# -- the guides agree with the installer ---------------------------------------

def test_every_option_the_agent_guide_names_exists(inst):
    """An agent runs exactly what FOR_AI_AGENTS.md says; an option that was
    renamed would fail its install with a usage error."""
    guide = (INSTALL / "FOR_AI_AGENTS.md").read_text()
    named = set(re.findall(r"`(--[a-z-]+)", guide)) | set(re.findall(r" (--[a-z-]+)", guide))
    named -= {"--apply"}                                     # assistant.sync's, not ours
    real = {a for act in inst.parse([])._get_kwargs() for a in [f"--{act[0].replace('_', '-')}"]}
    assert named and named <= real, named - real


def _anchors(doc: Path) -> set[str]:
    """The anchors GitHub gives a page's headings."""
    heads = re.findall(r"^#+ +(.+)$", re.sub(r"```.*?```", "", doc.read_text(), flags=re.S), re.M)
    return {re.sub(r"[^\w\- ]", "", h.lower()).strip().replace(" ", "-") for h in heads}


GUIDES = [ROOT / "INSTALL.md", INSTALL / "FOR_AI_AGENTS.md", ROOT / "README.md", ROOT / "STATUS.md",
          ROOT / "DOCUMENTATION" / "SYSTEM_IPHONE.md"]


@pytest.mark.parametrize("doc", GUIDES, ids=lambda d: d.name)
def test_every_link_and_anchor_in_the_guides_leads_somewhere(doc):
    text = re.sub(r"```.*?```", "", doc.read_text(), flags=re.S)
    for target, anchor in re.findall(r"\]\(((?!https?:|mailto:)[^)#\s]*)(?:#([^)\s]+))?\)", text):
        page = (doc.parent / target).resolve() if target else doc
        assert page.exists(), (doc.name, target)
        if anchor and page.suffix == ".md":
            assert anchor in _anchors(page), (doc.name, f"{target}#{anchor}")


def test_every_command_the_guides_quote_exists(inst):
    """A script, module or installer option named in a guide's code: renamed in
    the code alone, it would fail for the person who pastes it."""
    options = {a for act in inst.parse([])._get_kwargs() for a in [f"--{act[0].replace('_', '-')}"]}
    for doc in GUIDES[:3]:
        code = "\n".join(re.findall(r"```.*?```|`[^`\n]+`", doc.read_text(), flags=re.S))
        for path in re.findall(r"\b((?:install|scripts)/[\w.-]+\.(?:py|sh|ps1))\b", code):
            assert (ROOT / path).exists(), (doc.name, path)
        for mod in re.findall(r"-m (assistant[\w.]*|scripts[\w.]*)", code):
            base = ROOT / mod.replace(".", "/")
            assert base.with_suffix(".py").exists() or (base / "__main__.py").exists(), (doc.name, mod)
        for tail in re.findall(r"install\.py\"?((?: +(?:--[a-z-]+|[\w|~/.:]+))+)", code):
            assert set(re.findall(r"--[a-z-]+", tail)) <= options, (doc.name, tail)


def test_one_place_for_installing():
    """INSTALL.md holds the commands and the requirements; the other pages
    point to it. The one line stands in the README too, and nowhere else."""
    one_line = "install/install-macalendar.sh | bash"
    for doc in (ROOT / "STATUS.md", ROOT / "DOCUMENTATION" / "SYSTEM_IPHONE.md",
                ROOT / "DOCUMENTATION" / "FEATURES.md"):
        assert one_line not in doc.read_text(), doc.name
    for doc in (ROOT / "README.md", INSTALL / "FOR_AI_AGENTS.md", ROOT / "DOCUMENTATION" / "SYSTEM_IPHONE.md"):
        assert "INSTALL.md" in doc.read_text(), doc.name
    phone = (ROOT / "MACalendar-iOS/MACalendar-iOS/Views/SetupGuideView.swift").read_text()
    assert one_line in phone and "blob/main/INSTALL.md" in phone


def test_the_check_is_valid_python_and_a_dry_run_passes_it(inst, tmp_path):
    compile(inst._VERIFY, "<verify>", "exec")
    args = inst.parse(["--dry-run", "--root", str(tmp_path), "--verify"])
    with pytest.raises(SystemExit) as done:
        inst.Installer(args, system="Linux").main()
    assert done.value.code == 0


def test_verify_on_nothing_installed_says_so(inst, tmp_path):
    args = inst.parse(["--root", str(tmp_path), "--verify"])
    with pytest.raises(SystemExit) as done:
        inst.Installer(args).main()
    assert done.value.code == 1


# -- an existing install, the icons, tidying up (DEVQA Q71) ---------------------

def _installer(inst, tmp_path, system, *extra):
    args = inst.parse(["--root", str(tmp_path / "root"), "--no-launch", *extra])
    return inst.Installer(args, system=system)


def _mark(tmp_path, **kw):
    root = tmp_path / "root"
    root.mkdir(parents=True, exist_ok=True)
    (root / "install.json").write_text(__import__("json").dumps(dict({"root": str(root.resolve())}, **kw)))


def test_a_fresh_folder_is_a_fresh_install_even_with_the_code_fetched(inst, tmp_path):
    (tmp_path / "root" / "MACalendar" / ".git").mkdir(parents=True)     # stage one cloned it
    assert _installer(inst, tmp_path, "Linux", "--yes").existing() == "fresh"


def test_an_existing_install_is_updated_by_default(inst, tmp_path):
    _mark(tmp_path)
    assert _installer(inst, tmp_path, "Linux", "--yes").existing() == "update"


def test_leave_it_as_it_is_changes_nothing(inst, tmp_path, capsys):
    _mark(tmp_path)
    i = _installer(inst, tmp_path, "Linux", "--existing", "keep", "--dry-run")
    i.main()
    assert i.plan == [] and "nothing was changed" in capsys.readouterr().out


def test_reinstall_deletes_only_a_real_checkout(inst, tmp_path):
    _mark(tmp_path)
    (tmp_path / "root" / "MACalendar").mkdir()
    i = _installer(inst, tmp_path, "Linux", "--existing", "reinstall")
    i.state = "reinstall"
    with pytest.raises(SystemExit, match="does not look like a MACalendar checkout"):
        i.reinstall_code()
    assert (tmp_path / "root" / "MACalendar").exists()


def test_reinstall_keeps_the_settings(inst, tmp_path, monkeypatch):
    # reinstall_code steps out of the folder it deletes (os.chdir); undo that
    # for the tests after this one, which open files by relative path
    monkeypatch.chdir(tmp_path)
    _mark(tmp_path)
    repo = tmp_path / "root" / "MACalendar"
    (repo / "install").mkdir(parents=True)
    (repo / "install" / "install.py").write_text("")
    (repo / "assistant").mkdir()
    (repo / "config.yaml").write_text("mine: true\n")
    i = _installer(inst, tmp_path, "Linux", "--existing", "reinstall")

    def fake_clone(cmd, **kw):
        repo.mkdir(parents=True, exist_ok=True)
        (repo / "fresh").write_text("")
        return 0
    monkeypatch.setattr(i, "run", fake_clone)
    i.reinstall_code()
    assert (repo / "fresh").exists() and (repo / "config.yaml").read_text() == "mine: true\n"
    assert not (repo / "assistant").exists(), "the old program is gone"


def test_an_update_finishes_with_the_newest_installer(inst, tmp_path, monkeypatch):
    repo = tmp_path / "root" / "MACalendar" / "install"
    repo.mkdir(parents=True)
    (repo / "install.py").write_text("# a newer installer\n")
    monkeypatch.delenv("MACALENDAR_INSTALL_REEXEC", raising=False)
    seen = []
    monkeypatch.setattr(inst.os, "execv", lambda exe, argv: seen.append(argv))
    monkeypatch.setattr(inst.sys, "argv", ["install.py", "--existing", "reinstall", "--yes"])
    _installer(inst, tmp_path, "Linux").hand_over_if_newer()
    assert seen and seen[0][1].endswith("install.py")
    assert seen[0][-2:] == ["--existing", "update"] and "reinstall" not in seen[0]
    monkeypatch.setenv("MACALENDAR_INSTALL_REEXEC", "1")
    seen.clear()
    _installer(inst, tmp_path, "Linux").hand_over_if_newer()
    assert not seen, "never twice"


def test_the_mac_icons_go_where_the_person_says(inst, tmp_path):
    i = _installer(inst, tmp_path, "Darwin", "--apps-dir", str(tmp_path / "Mine"), "--yes")
    i.choose_icons()
    assert i.apps_dir == tmp_path / "Mine"


def test_an_update_keeps_the_last_icon_choice(inst, tmp_path):
    _mark(tmp_path, apps_dir=str(tmp_path / "Desk"), desktop_icons=True)
    i = _installer(inst, tmp_path, "Darwin", "--yes")
    i.state = "update"
    i.choose_icons()
    assert i.apps_dir == tmp_path / "Desk"
    j = _installer(inst, tmp_path, "Linux", "--yes")
    j.state = "update"
    j.choose_icons()
    assert j.desktop_icons is True


def test_linux_desktop_icons_are_a_second_copy_of_the_menu_entries(inst, tmp_path, monkeypatch):
    monkeypatch.setattr(inst, "linux_desktop", lambda: tmp_path / "Desktop")
    plan = "\n".join(_plan(inst, tmp_path, "Linux", "--no-model", "--desktop-icons", "yes"))
    assert f"write {tmp_path / 'Desktop' / 'macalendar.desktop'}" in plan
    assert "/.local/share/applications/macalendar.desktop" in plan


def _spec_argv(value: str) -> list[str]:
    """Read an Exec= value back the way the desktop-entry spec says to:
    string escapes first, then double-quoted arguments with \\" \\` \\$ \\\\."""
    value = value.replace("\\\\", "\\")
    args, cur, quoted, i = [], "", False, 0
    while i < len(value):
        ch = value[i]
        if quoted and ch == "\\" and i + 1 < len(value):
            cur += value[i + 1]
            i += 2
            continue
        if ch == '"':
            quoted = not quoted
        elif ch == " " and not quoted:
            args.append(cur)
            cur = ""
        else:
            cur += ch
        i += 1
    return args + [cur]


def test_linux_entries_follow_the_desktop_entry_spec(inst, tmp_path):
    """Single quotes and && are reserved in Exec=; GNOME may refuse such an
    entry. Every argument is double-quoted, reads back to what was meant,
    and each entry has an icon."""
    import shutil
    import subprocess
    repo, py = tmp_path / "My Repo", tmp_path / "My Repo" / ".venv" / "bin" / "python"
    entries = inst.desktop_entries(repo, py, "primary", False)
    assert set(entries) == {"macalendar.desktop", "macalendar-server.desktop", "macalendar-hud.desktop"}
    for name, text in entries.items():
        fields = dict(line.split("=", 1) for line in text.splitlines()[1:])
        assert "'" not in fields["Exec"], name
        assert fields["Icon"] and fields["Path"] == str(repo), name
        if shutil.which("desktop-file-validate"):
            f = tmp_path / name
            f.write_text(text)
            r = subprocess.run(["desktop-file-validate", str(f)], capture_output=True, text=True)
            assert "error" not in r.stdout + r.stderr, r.stdout + r.stderr
    server = dict(l.split("=", 1) for l in entries["macalendar-server.desktop"].splitlines()[1:])
    assert _spec_argv(server["Exec"]) == [str(py), "-m", "assistant.host"]
    cal = dict(l.split("=", 1) for l in entries["macalendar.desktop"].splitlines()[1:])
    argv = _spec_argv(cal["Exec"])
    assert argv[:2] == ["sh", "-c"] and f'exec "{py}" -m assistant.main' in argv[2]


def test_windows_desktop_shortcuts_when_asked(inst, tmp_path):
    plan = _plan(inst, tmp_path, "Windows", "--no-model", "--desktop-icons", "yes")
    assert sum("GetFolderPath('Desktop')" in step for step in plan) == 3
    assert sum("Start Menu" in step for step in plan) == 3


def _tidy(i):
    i.delete_file = i.may_delete_file()         # asked with the other questions
    i.tidy_up()


def test_the_downloaded_installer_is_offered_for_deletion(inst, tmp_path):
    f = tmp_path / "Downloads" / "install-macalendar.sh"
    f.parent.mkdir()
    f.write_text("#!/bin/bash\n")
    _tidy(_installer(inst, tmp_path, "Darwin", "--yes", "--installer-file", str(f)))
    assert not f.exists(), "--yes takes the default: delete it"


def test_only_the_downloaded_installer_is_ever_deleted(inst, tmp_path):
    other = tmp_path / "notes.txt"
    other.write_text("x")
    _tidy(_installer(inst, tmp_path, "Darwin", "--yes", "--installer-file", str(other)))
    inside = tmp_path / "root" / "MACalendar" / "install" / "install-macalendar.sh"
    inside.parent.mkdir(parents=True)
    inside.write_text("x")
    _tidy(_installer(inst, tmp_path, "Darwin", "--yes", "--installer-file", str(inside)))
    assert other.exists() and inside.exists()


def test_a_running_server_is_asked_to_quit(inst, qapp_or_skip):
    """Through Qt's own local socket, as the tray listens (the name is unique
    here so the real MACalendar Server is never told to quit by a test)."""
    from PyQt6.QtNetwork import QLocalServer
    name = f"macalendar-test-{__import__('os').getpid()}"
    server = QLocalServer()
    QLocalServer.removeServer(name)
    assert server.listen(name)
    got = []
    import threading
    t = threading.Thread(target=lambda: got.append(inst.stop_running_server("/some/root", name)))
    t.start()
    assert server.waitForNewConnection(3000)
    conn = server.nextPendingConnection()
    conn.waitForReadyRead(3000)
    assert bytes(conn.readAll()) == b"quit /some/root"
    t.join(5)
    assert got == [True]
    assert inst.stop_running_server("/some/root", name + "-nobody") is False


def test_a_tray_quits_only_for_its_own_install():
    """Updating ~/MACalendar must not stop a server run from another checkout."""
    from pathlib import Path

    from assistant.host import tray
    calls = []

    class H:
        def quit(self):
            calls.append("quit")

        def show_restart(self):              # a second click on the app
            calls.append("restart")
    mine = Path(tray.__file__).resolve().parents[3]
    tray._on_message(H(), f"quit {mine}".encode())
    tray._on_message(H(), b"quit /somewhere/else")
    tray._on_message(H(), b"pair")
    assert calls == ["quit", "restart"]


@pytest.fixture
def qapp_or_skip():
    pytest.importorskip("PyQt6")
    from PyQt6.QtCore import QCoreApplication
    return QCoreApplication.instance() or QCoreApplication([])



def test_an_update_moves_a_shallow_clone_to_the_newest_commit(tmp_path):
    """`git pull` cannot fast-forward a depth-1 clone across a gap — the
    first real update run failed exactly so. Fetch + reset does, and keeps
    config.yaml."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("mc_install2", INSTALL / "install.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    git = lambda *a, cwd=None: subprocess.run(["git", *a], cwd=cwd, check=True,
                                              capture_output=True, text=True).stdout
    origin = tmp_path / "origin"
    origin.mkdir()
    git("init", "-q", "-b", "main", cwd=origin)
    git("config", "user.email", "t@t", cwd=origin)
    git("config", "user.name", "t", cwd=origin)
    for i in range(3):
        (origin / "f.txt").write_text(f"v{i}\n")
        git("add", "f.txt", cwd=origin)
        git("commit", "-q", "-m", f"v{i}", cwd=origin)
        if i == 0:
            root = tmp_path / "root"
            git("clone", "-q", "--depth", "1", f"file://{origin}", str(root / "MACalendar"))
            (root / "MACalendar" / "config.yaml").write_text("mine\n")
    args = mod.parse(["--root", str(root), "--yes"])
    i = mod.Installer(args, system="Linux")
    i.update_code()
    assert (root / "MACalendar" / "f.txt").read_text() == "v2\n"
    assert (root / "MACalendar" / "config.yaml").read_text() == "mine\n"


def test_an_update_of_a_full_copy_left_on_a_branch_lands_on_main_and_stays_full(tmp_path):
    """2026-12-13, the Mac: its working copy sat on a merged feature branch.
    `fetch --depth 1 origin` + `reset --hard FETCH_HEAD` "updated" it to that
    branch (main had moved on) and made the copy shallow, so the phone build
    after it could not fast-forward to main. Update must land on main, keep
    the history, and leave the feature branch's commits where they were."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("mc_install3", INSTALL / "install.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    git = lambda *a, cwd=None: subprocess.run(["git", *a], cwd=cwd, check=True,
                                              capture_output=True, text=True).stdout.strip()
    origin = tmp_path / "origin"
    origin.mkdir()
    git("init", "-q", "-b", "main", cwd=origin)
    git("config", "user.email", "t@t", cwd=origin)
    git("config", "user.name", "t", cwd=origin)

    def commit(text):
        (origin / "f.txt").write_text(text)
        git("add", "f.txt", cwd=origin)
        git("commit", "-q", "-m", text.strip(), cwd=origin)

    commit("v0\n")
    git("checkout", "-q", "-b", "feature", cwd=origin)
    commit("feature\n")
    git("checkout", "-q", "main", cwd=origin)
    git("merge", "-q", "--no-ff", "-m", "merge feature", "feature", cwd=origin)
    root = tmp_path / "root"
    repo = root / "MACalendar"
    git("clone", "-q", f"file://{origin}", str(repo))
    git("checkout", "-q", "feature", cwd=repo)                 # left on the merged branch
    feature_tip = git("rev-parse", "HEAD", cwd=repo)
    commit("v2\n")                                             # main moves on
    args = mod.parse(["--root", str(root), "--yes"])
    mod.Installer(args, system="Linux").update_code()
    assert (repo / "f.txt").read_text() == "v2\n"
    assert git("rev-parse", "--abbrev-ref", "HEAD", cwd=repo) == "main"
    assert git("rev-parse", "--is-shallow-repository", cwd=repo) == "false"
    assert git("rev-parse", "feature", cwd=repo) == feature_tip
    git("merge-base", "--is-ancestor", feature_tip, "HEAD", cwd=repo)  # history is all there


def test_an_update_that_did_not_happen_does_not_hand_over(inst, tmp_path, monkeypatch):
    """The old copy's installer must never take over."""
    repo = tmp_path / "root" / "MACalendar"
    (repo / "install").mkdir(parents=True)
    (repo / "install" / "install.py").write_text("# an OLD installer\n")
    (repo / ".git").mkdir()
    i = _installer(inst, tmp_path, "Linux", "--yes")
    i.state = "update"
    monkeypatch.setattr(i, "update_code", lambda: None)      # the fetch failed
    handed = []
    monkeypatch.setattr(i, "hand_over_if_newer", lambda: handed.append(1))
    i.code()
    assert handed == []



def test_a_file_inside_any_git_checkout_is_never_deleted(inst, tmp_path):
    """Running the repository's own install-macalendar.sh passes ITS path as
    the installer file; --yes must not delete source (found in a real run)."""
    src = tmp_path / "somerepo" / "install" / "install-macalendar.sh"
    src.parent.mkdir(parents=True)
    (tmp_path / "somerepo" / ".git").mkdir()
    src.write_text("x")
    _tidy(_installer(inst, tmp_path, "Darwin", "--yes", "--installer-file", str(src)))
    assert src.exists()


def test_a_hand_over_passes_only_options_the_other_version_knows(inst):
    old = 'p.add_argument("--root")\np.add_argument("--yes")\np.add_argument("--no-apps")'
    argv = ["--root", "/r", "--installer-file", "/d/x.sh", "--existing", "reinstall",
            "--yes", "--no-apps", "--desktop-icons", "yes"]
    assert inst._args_it_knows(argv, old) == ["--root", "/r", "--yes", "--no-apps"]


def test_the_end_of_input_is_the_default_not_a_crash(inst, monkeypatch):
    """A closed terminal, or answers piped in that run out (found driving the
    installer through `script`): every question falls back to its default."""
    def eof(_prompt=""):
        raise EOFError
    monkeypatch.setattr("builtins.input", eof)
    assert inst._input("? ") == ""
    src = (INSTALL / "install.py").read_text()
    # a prompt is a call with a string: none may use input() directly
    assert not re.findall(r"(?<![\w.])input\(\s*f?[\"']", src), "every prompt goes through _input"


# -- this computer's name (TASKS item 62) -----------------------------------------

def test_an_unattended_install_keeps_the_automatic_name(inst, tmp_path, monkeypatch):
    monkeypatch.delenv("MACALENDAR_DEVICE_NAME", raising=False)
    plan = "\n".join(_plan(inst, tmp_path, "Linux", "--yes", "--no-apps"))
    assert "MC_DEVICE_NAME" not in plan and "device_identity" not in plan


@pytest.mark.parametrize("how", ["flag", "env"])
def test_a_device_name_is_set_without_a_prompt(inst, tmp_path, monkeypatch, how):
    monkeypatch.delenv("MACALENDAR_DEVICE_NAME", raising=False)
    extra = ["--no-apps"]
    if how == "flag":
        extra += ["--device-name", "Study PC"]
    else:
        monkeypatch.setenv("MACALENDAR_DEVICE_NAME", "Study PC")
    monkeypatch.setattr(inst, "_input", lambda prompt: pytest.fail("asked: " + prompt))
    plan = "\n".join(_plan(inst, tmp_path, "Linux", *extra))
    assert "device_identity.clean_name" in plan
    assert "Study PC" not in plan          # the name rides in the env, not the command line


# -- the engine's shipped models must load (2026-11-30) ---------------------------
# scikit-learn sat in the dev extra under a comment saying the engine never
# imports it, while the label classifier and the kind router had become joblib
# files the engine LOADS. The PC hub was installed without dev extras, both
# models loaded as None, and the engine fell back to its rules without a word.

def test_a_model_loaded_at_run_time_has_its_library_in_the_core_dependencies():
    import tomllib
    deps = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["dependencies"]
    core = {re.split(r"[<>=!~\[ ;]", d, maxsplit=1)[0].strip().lower() for d in deps}
    loaders = [p.relative_to(ROOT).as_posix() for p in (ROOT / "assistant").rglob("*.py")
               if "experiments" not in p.parts and p.name != "train.py"
               and "joblib.load(" in p.read_text()]
    assert loaders, "no run-time model loader found: update this test"
    assert "scikit-learn" in core, f"{loaders} load scikit-learn models at run time"


def test_the_install_check_names_a_model_that_does_not_load(inst, monkeypatch):
    src = inst._VERIFY
    ns: dict = {}
    exec(src[src.index("def engine_models():"):src.index("def model():")], ns)
    from assistant.engine.decompose_validate import kind_router
    from assistant.engine.label.model import LabelModel
    monkeypatch.setattr(LabelModel, "_read", classmethod(lambda cls, kind, path: None))
    monkeypatch.setattr(kind_router, "load", lambda path=None: None)
    good, detail = ns["engine_models"]()
    assert not good
    assert "event labels" in detail and "task labels" in detail and "kind router" in detail
    assert "uv sync --frozen" in detail
    assert 'check("the engine\'s models", engine_models)' in src


# -- one main device; every question first; "Installed" only when it is -----------

def _answers(inst, monkeypatch, i, *lines):
    """Drive the questions as a person at a keyboard; the prompts come back."""
    asked, lines = [], iter(lines)
    monkeypatch.setattr(inst.Installer, "quiet", False)
    monkeypatch.setattr(inst, "_input", lambda p: asked.append(p.strip()) or next(lines, ""))
    i.questions()
    return asked


def test_a_first_computer_is_the_main_device_and_everything_is_asked_at_once(inst, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(inst, "main_device_nearby", lambda: "")
    i = _installer(inst, tmp_path, "Linux")
    asked = _answers(inst, monkeypatch, i)
    assert i.this_role == "primary" and not i.a.hub and i.login
    assert len(asked) == 5, asked            # name, main device, Jude, icons, login
    said = capsys.readouterr().out
    assert "Is this your main device?" in said and "GB" in said and "minutes" in said
    src = (INSTALL / "install.py").read_text()
    main = src[src.index("    def main(self)"):src.index("def unfinished(")]
    assert main.index("self.questions()") < main.index("self.tools()") < main.index("self.packages()")


def test_a_second_main_device_never_happens_by_accident(inst, tmp_path, monkeypatch):
    near = "http://192.0.2.7:8080"
    monkeypatch.setattr(inst, "main_device_nearby", lambda: near)
    i = _installer(inst, tmp_path, "Linux")
    _answers(inst, monkeypatch, i, "")                      # Enter all the way
    assert i.this_role == "primary" and i.a.hub == near, "it joins the one that is there"
    i = _installer(inst, tmp_path, "Linux")
    _answers(inst, monkeypatch, i, "", "1", "")             # "yes, main": asked again, default no
    assert i.a.hub == near
    monkeypatch.setattr(inst.Installer, "quiet", True)
    with pytest.raises(SystemExit, match="main device already answers"):
        _installer(inst, tmp_path, "Linux", "--yes").questions()


def test_an_update_asks_nothing_and_keeps_the_role(inst, tmp_path, monkeypatch):
    state = tmp_path / "host.json"
    state.write_text('{"role": "helper"}')
    monkeypatch.setenv("MACALENDAR_HOST_STATE", str(state))
    i = _installer(inst, tmp_path, "Linux")
    i.state = "update"
    assert _answers(inst, monkeypatch, i) == [] or i.desktop_icons is False
    assert i.this_role == "helper" and not i.login


def test_a_new_computer_that_joins_only_takes(inst, tmp_path, monkeypatch):
    """`sync reconcile` sends what is here as well, and a new calendar's
    ready-made tags then overwrote the main device's colours."""
    from assistant.db import CalendarDB
    from assistant.sync.replica import Replica
    monkeypatch.setenv("HOME", str(tmp_path))               # a computer with no calendar yet
    plan = "\n".join(_plan(inst, tmp_path, "Linux", "--no-apps", "--no-model", "--hub", "192.0.2.7:8080"))
    assert ".pull()" in plan and "reconcile" not in plan and "http://192.0.2.7:8080" in plan
    sent = []

    def hub(method, path, body):
        sent.append(method)
        return {"snapshot": True, "tables": {"todo_tags": []}, "cursor": 4, "layout": ""}
    r = Replica(CalendarDB(str(tmp_path / "new.db")).path, "new", hub)
    r.pull()
    assert sent == ["GET"] and r.cursor() == 4 and r.pending() == 0


def test_a_helper_downloads_only_the_language_model(inst, tmp_path):
    plan = "\n".join(_plan(inst, tmp_path, "Linux", "--no-apps", "--role", "helper"))
    assert "pull" in plan
    assert not re.search(r"speech_model|translate\.ocr|download https", plan)


def test_installed_is_said_only_when_the_check_passed(inst, tmp_path, monkeypatch, capsys):
    i = _installer(inst, tmp_path, "Linux", "--yes", "--role", "primary", "--no-apps", "--no-autostart")
    for step in ("code", "tools", "packages", "settings", "role", "speech", "models", "photo_data",
                 "scan_data", "remember"):
        monkeypatch.setattr(i, step, lambda *a: None)
    i.failed = [("the language model", "run: ollama pull x"), ("speech", "again")]
    monkeypatch.setattr(i, "verify", lambda: False)
    with pytest.raises(SystemExit) as stop:
        i.main()
    assert "Not finished: the language model (and 1 more" in str(stop.value)
    assert "Do this: run: ollama pull x." in str(stop.value)
    assert "Installed" not in capsys.readouterr().out


def test_the_mac_server_is_opened_from_the_folder_the_person_chose(inst, tmp_path, monkeypatch):
    i = _installer(inst, tmp_path, "Darwin", "--apps-dir", str(tmp_path / "Mine"), "--yes")
    i.a.no_launch = False
    i.choose_icons()
    (tmp_path / "Mine" / "MACalendar Server.app").mkdir(parents=True)
    monkeypatch.setattr(i, "run", lambda cmd, **k: i.plan.append(" ".join(map(str, cmd))))
    i.launch()
    assert i.plan == [f"open -a {tmp_path / 'Mine' / 'MACalendar Server.app'}"]


def test_a_new_mac_hears_on_its_graphics_chip(inst, tmp_path, monkeypatch):
    i = _installer(inst, tmp_path, "Darwin")
    i.repo.mkdir(parents=True)
    shutil.copy(ROOT / "config.example.yaml", i.repo)
    monkeypatch.setattr(i, "apple_chip", lambda: True)
    i.settings()
    from assistant.config import load_config
    assert load_config(str(i.repo / "config.yaml")).stt_engine == "mlx"


def test_without_its_package_the_mac_speech_engine_falls_back(monkeypatch):
    import importlib.util

    from assistant import stt
    from assistant.config import load_config
    cfg = load_config(str(ROOT / "config.example.yaml"))
    cfg.stt_engine = "mlx"
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    assert not stt._on_apple_chip(cfg)


def test_remove_names_everything_and_deletes_nothing_itself(inst, tmp_path, monkeypatch, capsys):
    """The no-touch rule: the deleting is one line the person pastes."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(inst, "stop_running_server", lambda root: True)
    _mark(tmp_path)
    i = _installer(inst, tmp_path, "Linux", "--remove", "--yes")
    i.repo.mkdir()
    menu = tmp_path / "home/.local/share/applications"
    menu.mkdir(parents=True)
    for name, text in inst.desktop_entries(i.repo, i.venv_python(), "primary", False).items():
        (menu / name).write_text(text)
    (menu / "macalendar-hud.desktop").write_text("Path=/somewhere/else\n")
    i.main()
    said = capsys.readouterr().out
    line = next(ln for ln in said.splitlines() if ln.startswith("   rm -rf "))
    assert str(i.repo) in line and str(menu / "macalendar.desktop") in line
    assert "macalendar-hud" not in line, "another install's entry"
    assert ".assistant_tools" not in line and "FOR GOOD" in said
    assert i.repo.exists() and (menu / "macalendar.desktop").exists()


def test_every_download_is_installed_and_checked(inst):
    """A model or data file fetched by code the installer does not know is
    missing on a new computer until its first use, or for ever offline. A new
    file here: give it a step in install.py AND a line in _VERIFY, then add it."""
    known = {"assistant/stt/__init__.py", "assistant/stt/whisper_stt.py", "assistant/stt/mlx_whisper_stt.py",
             "assistant/features/translate/ocr.py", "assistant/photos/faces.py", "assistant/photos/objects.py",
             "assistant/photos/clip.py",
             "assistant/jude/integration.py",                  # Jude's library: jude_step
             "assistant/features/translate/terms/build.py"}    # a developer's tool; its lists are committed
    fetches = re.compile(r"snapshot_download|hf_hub_download|from_pretrained|WhisperModel\(|download_model"
                         r"|huggingface\.co/|\.onnx\"|/tessdata_")
    found = {p.relative_to(ROOT).as_posix() for p in (ROOT / "assistant").rglob("*.py")
             if "experiments" not in p.parts and fetches.search(p.read_text(encoding="utf-8"))}
    assert found <= known, f"a new download: {sorted(found - known)}"
    listed = " ".join(f for _, _, files in inst.Installer.PHOTO_DATA for f in files)
    for p in ("faces", "objects", "clip"):
        for name in re.findall(r'"([\w.-]+\.onnx)"', (ROOT / f"assistant/photos/{p}.py").read_text()):
            assert name in listed, name
    for check in ("speech_model(", "ocr.missing(", "ollama.model", "spacy.load("):
        assert check in inst._VERIFY, check


def test_each_linux_gets_the_same_system_packages():
    """One list per package manager: a package added to one and not to the
    others is a system where it stops (Fedora and Arch had no compiler)."""
    text = (INSTALL / "install-macalendar.sh").read_text()
    lists = [re.search(rf"\$SUDO .*{pm} .*?</dev/null(.*?)\n  (?:elif|else)", text, re.S).group(1)
             for pm in ("apt-get install", "dnf install", "pacman -Sy")]
    for what in ("git", "curl", "python", "gcc", "zstd", "portaudio", "espeak-ng", "xkbcommon", "cursor"):
        assert all(what in each for each in lists), what
    assert text.rstrip().endswith("}") and "\n{ " in text, "read whole before it runs"


# -- the iPhone and iPad (install-iphone.sh) ----------------------------------------

def _iphone(tmp_path, team, *extra, env=None):
    return subprocess.run(["bash", str(INSTALL / "install-iphone.sh"), "--team", team, *extra],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL,
                          env=dict(__import__("os").environ, MACALENDAR_IPHONE_COPY=str(tmp_path / "copy"),
                                   MACALENDAR_AUTORELOAD_HOME=str(tmp_path / "renew"),
                                   MACALENDAR_AUTORELOAD_AGENTS=str(tmp_path / "agents"),
                                   HOME=str(tmp_path), **(env or {})))


@pytest.mark.skipif(not shutil.which("rsync"), reason="needs rsync")
def test_the_phone_app_is_renamed_everywhere_in_a_copy_only(tmp_path):
    before = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "MACalendar-iOS"],
                            capture_output=True, text=True).stdout
    r = _iphone(tmp_path, "AB12CD34EF", "--prepare")
    assert r.returncode == 0, r.stderr
    ios = tmp_path / "copy" / "MACalendar-iOS"
    text = {p: p.read_text(errors="replace") for p in ios.rglob("*")
            if p.suffix in (".pbxproj", ".plist", ".entitlements", ".swift")}
    assert not [p.name for p, t in text.items() if "com.macalendar.app" in t]
    new = "com.macalendar.tab12cd34ef"
    project = next(t for p, t in text.items() if p.suffix == ".pbxproj")
    assert set(re.findall(r"DEVELOPMENT_TEAM = (\w+)", project)) == {"AB12CD34EF"}
    assert set(re.findall(r"PRODUCT_BUNDLE_IDENTIFIER = ([\w.]+)", project)) == {new, f"{new}.widgets", f"{new}.uitests"}
    groups = {m for t in text.values() for m in re.findall(r"group\.[\w.]+macalendar[\w.]*", t)}
    assert groups == {f"group.{new}"}, "the app, its widgets and the Swift constant share one storage"
    assert before == subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "MACalendar-iOS"],
                                    capture_output=True, text=True).stdout


@pytest.mark.skipif(not shutil.which("rsync"), reason="needs rsync")
def test_the_authors_own_team_keeps_the_app_it_has(tmp_path):
    project = (ROOT / "MACalendar-iOS/MACalendar-iOS.xcodeproj/project.pbxproj").read_text()
    team = re.search(r"DEVELOPMENT_TEAM = (\w+)", project).group(1)
    assert _iphone(tmp_path, team, "--prepare").returncode == 0
    assert (tmp_path / "copy/MACalendar-iOS/MACalendar-iOS.xcodeproj/project.pbxproj").read_text() == project


@pytest.mark.skipif(not shutil.which("rsync"), reason="needs rsync")
def test_the_phone_app_is_built_installed_and_renewed_from_the_copy(tmp_path):
    """Apple's tools are stand-ins that write down how they were called."""
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools / "xcrun").write_text(
        '#!/bin/bash\necho "xcrun $*" >> "$LOG"\n'
        'if [ "$3" = devices ] && [ "$4" = --json-output ]; then echo \'{"result": {"devices": [{"identifier": "DEV-1", '
        '"hardwareProperties": {"deviceType": "iPad", "udid": "UD-1"}, "deviceProperties": {"name": "A tablet"}, '
        '"connectionProperties": {"pairingState": "paired"}}]}}\' > "$5"; fi\n')
    (tools / "xcodebuild").write_text('#!/bin/bash\necho "xcodebuild $*" >> "$LOG"\n')
    (tools / "launchctl").write_text("#!/bin/bash\nexit 0\n")
    for t in tools.iterdir():
        t.chmod(0o755)
    log = tmp_path / "log"
    r = _iphone(tmp_path, "AB12CD34EF", env={
        "LOG": str(log), "PATH": f"{tools}:{__import__('os').environ['PATH']}"})
    assert r.returncode == 0, r.stdout + r.stderr
    ran = log.read_text()
    assert f"-project {tmp_path}/copy/MACalendar-iOS" in ran and "id=UD-1" in ran
    assert "-allowProvisioningUpdates" in ran and "install app --device DEV-1" in ran
    assert "Installed on A tablet" in r.stdout
    renew = (tmp_path / "renew" / "config").read_text()
    assert f'CHECKOUT="{tmp_path}/copy"' in renew and 'DEVICE_ID="DEV-1"' in renew
