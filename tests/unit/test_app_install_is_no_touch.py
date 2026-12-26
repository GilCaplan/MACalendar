"""The installed apps are NO TOUCH (Gil, 2026-09-26): an install script may
rebuild its own bundle in place, and must never delete or move an app
anywhere else. `scripts/build_apps.sh --install` once removed every "stray"
copy on the Desktop and in /Applications, which is how the Desktop icons
disappeared on 2026-09-18."""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPTS = [ROOT / "scripts/build_apps.sh", ROOT / "scripts/build_hud_app.sh",
           ROOT / "assistant/jude/build_app.sh"]


def _code(path):
    return "\n".join(l for l in path.read_text().splitlines()
                     if not l.lstrip().startswith("#"))


def test_an_install_removes_nothing_but_the_bundle_it_rebuilds():
    # `rm -rf "$out"` (the bundle being rebuilt) or a file INSIDE it — the
    # stock Assets.car, see the icon test below. Nothing else, anywhere.
    for path in SCRIPTS:
        for line in _code(path).splitlines():
            if re.search(r"\brm\b|\bmv\b", line):
                assert re.search(r'\brm -r?f "\$out(/[^"$]*)?"', line) \
                    and not re.search(r"\bmv\b", line), f"{path.name}: {line.strip()}"


INSTALLERS = sorted((ROOT / "install").glob("install-macalendar*"))
# What install.py may delete, by the method that does it: the checkout it is
# about to re-clone (guarded: it must look like a MACalendar checkout) and the
# config.yaml it parked beside it, and the downloaded installer it asked about.
INSTALL_PY_DELETES = {"reinstall_code": 2, "tidy_up": 1}


def test_the_one_file_installers_remove_and_move_nothing():
    # They fetch the code and hand over to install.py. SCRIPTS above was
    # narrower than the rule, so the files in install/ went unchecked.
    assert INSTALLERS, "install/ lost its one-file installers"
    for path in INSTALLERS:
        for line in _code(path).splitlines():
            assert not re.search(r"\b(rm|mv|rmdir|Remove-Item|Move-Item|del|rd)\s", line), \
                f"{path.name}: {line.strip()}"


def test_install_py_deletes_only_its_own_checkout_and_the_downloaded_installer():
    import ast
    tree = ast.parse((ROOT / "install/install.py").read_text())
    found = {}
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.FunctionDef) or fn.name == "_force_remove":
            continue                 # rmtree's Windows read-only helper
        for call in ast.walk(fn):
            if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) \
                    and call.func.attr in {"rmtree", "unlink", "remove", "rmdir", "move", "rename"}:
                found[fn.name] = found.get(fn.name, 0) + 1
    assert found == INSTALL_PY_DELETES, \
        f"install.py deletes or moves in {found}; only {INSTALL_PY_DELETES} are allowed"


def test_an_install_goes_only_into_the_one_apps_folder():
    """ONE folder: /Applications/MACalendar APPs, or the folder the person
    chose in the installer ($MACALENDAR_APPS_DIR, DEVQA Q71) — never a place
    a script picks on its own, like the Desktop."""
    for path in SCRIPTS:
        code = _code(path)
        assert "$HOME/Desktop/" not in code, path.name
        for target in re.findall(r'build(?:_all_into)?\s+"(/Applications/[^"]*|\$APPS_DIR[^"]*)"', code):
            assert target.startswith(("/Applications/MACalendar APPs", "/Applications/$FOLDER",
                                      "$APPS_DIR")), (path.name, target)
        for line in code.splitlines():
            if "APPS_DIR=" in line and "MACALENDAR_APPS_DIR" not in line:
                raise AssertionError(f"{path.name}: the folder must be the person's choice: {line}")


def test_a_bundle_wears_its_own_icon_not_the_stock_applet_catalog():
    """osacompile ships the stock applet asset catalog (Assets.car) and sets
    CFBundleIconName=applet. On current macOS a named catalog icon wins over
    CFBundleIconFile, so copying our icns over applet.icns changed nothing:
    every app showed the grey script scroll (found on Tahoe, 2026-09-27).
    Each script must drop both after copying the icon and before re-sealing,
    and must check afterwards that they are gone."""
    for path in SCRIPTS:
        code = _code(path)
        cp = code.index("/Contents/Resources/applet.icns")
        seal = code.index("codesign --force")
        delete_key = code.find("Delete :CFBundleIconName")
        drop_car = code.find('rm -f "$out/Contents/Resources/Assets.car"')
        assert delete_key != -1, f"{path.name} leaves CFBundleIconName on the stock catalog"
        assert drop_car != -1, f"{path.name} leaves the stock Assets.car in the bundle"
        assert cp < delete_key < seal and cp < drop_car < seal, \
            f"{path.name}: strip the stock icon after copying the icns and before re-sealing"
        guard = code[seal:]
        assert "Print :CFBundleIconName" in guard and "Assets.car" in guard, \
            f"{path.name}: verify after sealing that the stock icon is gone"


def test_a_one_app_rebuild_resets_only_that_apps_desktop_approval():
    """`--install "MACalendar Server"` reset all four apps' Desktop approvals
    (2026-09-29): only the name "MACalendar" had its own case. Every app the
    script builds must map to exactly its own bundle."""
    import re
    from pathlib import Path
    src = (Path(__file__).resolve().parents[2] / "scripts" / "build_apps.sh").read_text()
    built = dict(re.findall(r'build "\$dir/[^"]+\.app" "([^"]+)" "([^"]+)"', src))
    assert len(built) == 4
    case = src[src.index('case "$ONLY" in'):src.index("esac")]
    for name, bundle in built.items():
        line = re.search(rf'^\s*"{re.escape(name)}"\)\s*bundles=\(([^)]*)\)', case, re.M)
        assert line, f"no reset case for {name}"
        assert line.group(1).split() == [bundle], (name, line.group(1))


def test_a_rebuild_that_changes_nothing_keeps_its_desktop_approval():
    """2026-11-30: every update reset every app's Desktop approval, so the
    relaunched Server sat on macOS's question with nobody at the Mac and never
    came back. The approval is filed under the code signature's hash and the
    build is deterministic (built twice on the Mac: byte-identical, and the
    same hash as the installed apps), so each script takes the hash BEFORE it
    removes the old bundle and resets only when the new one differs, unless
    MACALENDAR_RESET_APPROVALS=1 (a reinstall)."""
    for path in SCRIPTS:
        code = _code(path)
        assert code.index('before="$(cdhash "$out")"') < code.index('rm -rf "$out"'), path.name
        assert code.index("codesign --force") < code.index('"$(cdhash "$out")" == "$before"'), path.name
        reset = code.index("tccutil reset")
        gate = code.rfind("CHANGED", 0, reset)
        assert gate != -1 and "MACALENDAR_RESET_APPROVALS" in code[gate - 400:reset], path.name
    loop = _code(SCRIPTS[0])
    loop = loop[loop.index('for bundle in "${bundles[@]}"'):]
    assert loop.index('case "$CHANGED" in') < loop.index("tccutil reset"), \
        "build_apps.sh: each app's reset must be gated on that app having changed"


def test_only_a_reinstall_clears_the_approvals_on_purpose():
    src = (ROOT / "install/install.py").read_text()
    at = src.index('env["MACALENDAR_RESET_APPROVALS"] = "1"')
    assert 'if self.state == "reinstall":' in src[at - 120:at]
    assert src.count("MACALENDAR_RESET_APPROVALS") == 1


def test_a_launcher_lets_go_of_what_it_started():
    """MACalendar Server's launcher stayed open for as long as the server ran."""
    line = next(ln for ln in (ROOT / "scripts" / "build_apps.sh").read_text().splitlines() if "do shell script" in ln)
    assert "; ( $cmd ) >>" in line and "</dev/null &" in line
