"""How a translation was made, drawn for the Translate tab: the document's
steps as a strip (live, with the time left), and one sentence's own trail.
Pure functions of the job and segment dicts the API serves (see
assistant/features/translate/trail.py), so they are tested without a window.
"""
from __future__ import annotations

import html
import re
import time

from assistant.features.translate import languages

# checks.problems() codes, in words
PROBLEMS = {
    "empty": "came back empty",
    "marks": "bold, links or pictures out of place",
    "script": "not in the target language",
    "repeats": "repeated itself",
    "spelling": "broken spelling",
    "foreign": "left a word untranslated",
    "untranslated": "left ordinary words in the original language",
    "numbers": "a number changed or went missing",
    "length": "far shorter or longer than the original",
}

FIXES = {
    "kept": "kept, and marked for you to read",
    "formatting dropped": "kept without its bold and links",
    "source kept": "the original was kept: the translation was worse than none",
}


def problems(codes: list[str]) -> str:
    return ", ".join(PROBLEMS.get(c, c) for c in codes)


def _mins(secs: float) -> str:
    if secs < 50:
        return "less than a minute left"
    m = round(secs / 60)
    if m < 60:
        return f"about {m} min left"
    h, m = divmod(m, 60)
    return f"about {h} h {m:02d} min left"


def time_left(job: dict, now: float | None = None) -> str:
    """The time left, from how fast this job has gone so far: passages for the
    translation, pages for a scan being read. "" when there is nothing yet to
    go on (the first page, the first batch)."""
    now = time.time() if now is None else now
    step = {s["id"]: s for s in job.get("steps") or []}
    tr, rd = step.get("translate") or {}, step.get("read") or {}
    if tr.get("state") == "running" and tr.get("started") and job.get("total"):
        done, total = job.get("done") or 0, job["total"]
        if done <= 0:
            return ""
        return _mins((now - tr["started"]) / done * (total - done))
    if rd.get("state") == "running" and rd.get("started"):
        m = next((m for n in job.get("notes") or [] if (m := re.search(r"page (\d+) of (\d+)", n))), None)
        if m:
            page, of = int(m.group(1)), int(m.group(2))
            if page > 1:
                return _mins((now - rd["started"]) / (page - 1) * (of - page + 1))
    return ""


def bar_text(job: dict, now: float | None = None) -> str:
    """What the progress bar says: where it is, and the time left."""
    if job.get("status") == "queued":
        return "Waiting its turn"
    if any(n.startswith("Paused") for n in job.get("notes") or []):
        return "Paused: the graphics cards are under strain"
    running = next((s for s in job.get("steps") or [] if s["state"] == "running"), None)
    if running and running["id"] == "translate" and job.get("total"):
        what = f"Translating {job.get('done') or 0:,} of {job['total']:,}"
    elif running and running["id"] == "read":
        what = next((n for n in job.get("notes") or [] if n.startswith("Reading")), "Reading the document")
    elif running:
        what = {"language": "Finding the language", "keep": "Looking for what is done",
                "terms": "Settling the abbreviations", "check": "Checking",
                "retry": "Trying again: " + running["detail"], "rebuild": "Rebuilding the file",
                "verify": "Checking the file"}.get(running["id"], running["label"])
    elif job.get("total"):
        what = f"Translating {job.get('done') or 0:,} of {job['total']:,}"
    else:
        what = "Starting"
    left = time_left(job, now)
    return f"{what} · {left}" if left else what


_MARK = {"done": "✓", "running": "●", "waiting": "○", "skipped": "–"}


def strip_html(steps: list[dict], colors: dict) -> str:
    """The steps in a row: done in green, the one running in the accent colour,
    the rest muted. Each with what it found and how long it took."""
    if not steps:
        return ""
    tint = {"done": colors["ok"], "running": colors["accent"], "waiting": colors["muted"],
            "skipped": colors["muted"]}
    out = []
    for s in steps:
        took = f" · {s['secs']:.0f}s" if s.get("secs") and s["secs"] >= 1 else ""
        detail = html.escape(s.get("detail") or "")
        out.append(
            f"<span style='color:{tint[s['state']]}'>{_MARK[s['state']]} <b>{html.escape(s['label'])}</b></span>"
            + (f"<span style='color:{colors['muted']}'> {detail}{took}</span>" if detail or took else ""))
    return f"<span style='color:{colors['muted']}'>  →  </span>".join(out)


def _p(text: str, lang: str | None) -> str:
    rtl = bool(lang) and languages.get(lang).rtl
    return (f"<p dir='{'rtl' if rtl else 'ltr'}' align='{'right' if rtl else 'left'}' "
            f"style='margin:2px 0 8px 0'>{html.escape(text)}</p>")


def trail_html(seg: dict, src: str | None, tgt: str | None, colors: dict) -> str:
    """One sentence, from the original to what went into the file, step by step."""
    t = seg.get("trail") or {}
    muted, warn, ok = colors["muted"], colors.get("warn", "#f5a524"), colors["ok"]

    def head(text: str, color: str = "") -> str:
        return f"<p style='margin:6px 0 0 0;{f'color:{color};' if color else ''}'><b>{html.escape(text)}</b></p>"

    def note(text: str, color: str = "") -> str:
        return f"<p style='margin:0 0 6px 0;color:{color or muted}'>{html.escape(text)}</p>"
    out = [head(f"Original · {languages.name(src)}" if src else "Original"), _p(seg.get("source", ""), src)]
    how = t.get("how")
    if seg.get("edited"):
        out += [head("Your correction", ok), _p(seg.get("target", ""), tgt)]
        return "".join(out)
    if how == "yours":
        out += [head("Your own translation", ok), note("Used as you wrote it; not sent to the translator."),
                _p(seg.get("target", ""), tgt)]
        return "".join(out)
    if how == "already":
        out += [head(f"Already in {languages.name(tgt)}" if tgt else "Already translated", ok),
                note("Left as it is; not sent to the translator.")]
        return "".join(out)
    if not t:
        out += [note("This was translated before the tab kept a history. Translate it again to see one."),
                head("In the file"), _p(seg.get("target", ""), tgt)]
        return "".join(out)
    if t.get("prepared"):
        out += [head("Prepared by code"), note("Set into a form the translator reads reliably "
                                               "(a year in letters written in digits, for one)."),
                _p(t["prepared"], src)]
    if t.get("letter"):
        out += [note(f"The list mark “{t['letter']}” was set by table, not translated.")]
    if t.get("told"):
        out += [head("Told to the translator"), note(t["told"], colors["text"])]
    out.append(head("First translation" + (" · remembered from an earlier run" if t.get("remembered") else "")))
    if t.get("model_wrote"):
        out += [_p(t["model_wrote"], tgt), note("A date or sum was set right by code:")]
    out.append(_p(t.get("first", ""), tgt))
    if t.get("problems"):
        out.append(note("Check: " + problems(t["problems"]), warn))
        if "retry" in t:
            better = t.get("used") == "retry"
            out += [head("Second try, told what was wrong"), _p(t["retry"], tgt),
                    note(("Check: " + problems(t["retry_problems"])) if t.get("retry_problems") else "Check: passed",
                         warn if t.get("retry_problems") else ok),
                    note("The second try was better and was used." if better
                         else "The second try was not better; the first was kept.")]
    else:
        out.append(note("Check: passed", ok))
    if t.get("fix"):
        out.append(note("Still not right: " + problems(t.get("left") or []) + ". " + FIXES.get(t["fix"], t["fix"]) + ".",
                        warn))
    out += [head("In the file"), _p(seg.get("target", ""), tgt)]
    return "".join(out)
