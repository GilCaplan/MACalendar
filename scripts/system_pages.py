"""Which system pages may be out of date, and where to look.

Each page in DOCUMENTATION/artifacts names the commit it was last checked
against and the files it describes. This lists what has changed in those
files since, step by step.

    python scripts/system_pages.py            # every page
    python scripts/system_pages.py machat     # one
    python scripts/system_pages.py --code     # copy the lines of code the pages show again
    python scripts/system_pages.py --site <checkout>/public/macalendar    # copy them to the website

When a page has been compared and corrected, set its `commit` and `date`,
then copy it to the website (ARTIFACT_BUILDER.md).
"""
from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
PAGES = ROOT / "DOCUMENTATION" / "artifacts"
#: The explorer is written by hand, so what it describes is named here.
ENGINE = ["assistant/engine/", "assistant/intent/", "assistant/actions/"]


def page(path: pathlib.Path) -> dict | None:
    """{commit, steps: {step: [files]}} of a page, or None when it names no commit."""
    text = path.read_text(encoding="utf-8")
    m = re.search(r"window\.SYSTEM = (\{.*?\n\});", text, re.S)
    if m:
        s = json.loads(m.group(1))
        every = s["steps"] + [x for e in s["examples"] for x in e.get("steps", [])]
        steps = {x["name"]: [f for f, _ in x["files"]] for x in every}
        return {"commit": s["commit"], "steps": {**steps, "Around the steps": [f for f, _ in s["around"]]}}
    m = re.search(r'<meta name="checked-at" content="([0-9a-f]+)', text)
    return {"commit": m.group(1), "steps": {"The engine": ENGINE}} if m else None


def copy_code(s: dict) -> None:
    """Fill in the lines of every code walk from the source: a step names the
    file, its first line and how many. Raises when that line is gone."""
    for walk in [w for x in [s, *s["examples"]] for w in x.get("walks", [])]:
        for step in walk["steps"]:
            lines = (ROOT / step["f"]).read_text(encoding="utf-8").splitlines()
            first = next((i for i, x in enumerate(lines) if x.strip().startswith(step["at"])), None)
            if first is None:
                raise SystemExit(f"{step['f']}: no line starts with {step['at']!r}. Point the walk at the new one.")
            block = lines[first:first + step["n"]]
            pad = min(len(x) - len(x.lstrip()) for x in block if x.strip())
            step.update(line=first + 1, code=[x[pad:].rstrip() for x in block])


def refresh(path: pathlib.Path) -> str:
    """The page with its code copied again."""
    text = path.read_text(encoding="utf-8")
    m = re.search(r"window\.SYSTEM = (\{.*?\n\});", text, re.S)
    s = json.loads(m.group(1))
    copy_code(s)
    return text[:m.start(1)] + json.dumps(s, ensure_ascii=False, indent=1).replace("</", "<\\/") + text[m.end(1):]


def changed(commit: str, files: list[str]) -> list[str]:
    out = subprocess.run(["git", "log", "--format=%h %s", f"{commit}..HEAD", "--", *files],
                         cwd=ROOT, capture_output=True, text=True, check=True)
    return out.stdout.splitlines()


SITE_LOOK = """  /* Locked to the website's own dark palette. */
  :root {
    color-scheme: dark;
    --bg:#0B1220; --panel:#1E293B; --screen:#0F172A; --ink:#E2E8F0; --muted:#94A3B8;
    --line:#243044; --faint:#1A2434; --amber:#14B8A6; --amber-soft:rgba(20,184,166,.12);
    --model:#60A5FA; --good:#0E8C81; --codebg:#16202E; --shadow:rgba(0,0,0,.45);
  }

"""


def to_site(folder: pathlib.Path) -> None:
    """The explorer in the site's wrapper and palette as index.html, the rest as they are."""
    s = (PAGES / "explorer.html").read_text(encoding="utf-8")
    look = s.index("  :root {"), s.index("  * {")
    s = s[:look[0]] + SITE_LOOK + s[look[1]:]
    head = s.index("</style>") + len("</style>")
    s = re.sub(r"^.*?(?=<title>)", '<!DOCTYPE html>\n<html lang="en" data-theme="dark">\n<head>\n<meta charset="utf-8">\n'
               '<meta name="viewport" content="width=device-width, initial-scale=1">\n', s[:head], flags=re.S) \
        + "\n</head>\n<body>" + re.sub(r"^\s*<body>", "", s[head:])
    s = s.replace("<title>The Engine — Explorer</title>", "<title>MACalendar Software System — Explorer</title>")
    (folder / "index.html").write_text(s, encoding="utf-8")
    for name in ("system.css", "system.js", "levels.js", *(p.name for p in sorted(PAGES.glob("*.html")) if "window.SYSTEM" in p.read_text(encoding="utf-8"))):
        (folder / name).write_bytes((PAGES / name).read_bytes())
    print(f"copied to {folder}")


def main() -> None:
    if sys.argv[1:2] == ["--code"]:
        for path in sorted(PAGES.glob("*.html")):
            if "window.SYSTEM" in path.read_text(encoding="utf-8"):
                path.write_text(refresh(path), encoding="utf-8")
        return
    if sys.argv[1:2] == ["--site"]:
        return to_site(pathlib.Path(sys.argv[2]).expanduser())
    for path in sorted(PAGES.glob("*.html")):
        p = page(path)
        if not p or (sys.argv[1:] and path.stem not in sys.argv[1:]):
            continue
        found = {step: log for step, files in p["steps"].items() if (log := changed(p["commit"], files))}
        print(f"{path.name}: checked at {p['commit']}, " + ("nothing it describes has changed" if not found else "look at"))
        for step, log in found.items():
            print(f"  {step}")
            for line in log:
                print(f"    {line}")


if __name__ == "__main__":
    main()
