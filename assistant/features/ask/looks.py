"""How the parts of a conversation look: your question, the answer, and the steps
between them, each with its own shape and colour so one is never taken for
another (Gil, 2026-12-21: "so its obvious its not text"). Picked in the tab's
settings, drawn by the desktop (`chat_block.py`) and the phone (`PlaygroundChat.swift`).
"""
from __future__ import annotations

#: part -> (what it is called, {shape: its name}); the first shape is the one it starts with
PARTS = {
    "question": ("Your questions", {"bubble": "Bubble", "square": "Square", "plain": "No box"}),
    "answer": ("Answers", {"box": "Rounded box", "line": "Line at the side", "plain": "No box"}),
    "steps": ("Steps", {"box": "Small boxes", "line": "Line at the side", "plain": "No box"}),
}
#: name -> (label, on a light screen, on a dark one). "accent" is the app's own colour, and the screen knows it.
COLOURS = {
    "accent": ("The app's colour", "", ""), "grey": ("Grey", "#5f6672", "#a9afbb"), "blue": ("Blue", "#2458c9", "#86b1ff"),
    "teal": ("Teal", "#0f6f68", "#5fcabf"), "green": ("Green", "#2e7434", "#84d08d"), "amber": ("Amber", "#8f5600", "#eeb55f"),
    "rose": ("Rose", "#ad2457", "#f492b2"), "violet": ("Violet", "#6540c4", "#b7a2fb"),
}
DEFAULTS = {"question": {"shape": "bubble", "colour": "accent"}, "answer": {"shape": "plain", "colour": "grey"},  # no box: pick A, 2026-12-22
            "steps": {"shape": "box", "colour": "blue"}}


#: the answer's look before pick A; a saved copy of it is let go of once (settings._looks_moved)
OLD_ANSWER = {"shape": "box", "colour": "grey"}
VERSION = 2


def filled(saved) -> dict:
    """What is kept, over the defaults; anything unknown is the default."""
    saved = saved if isinstance(saved, dict) else {}
    out = {}
    for part, base in DEFAULTS.items():
        mine = saved.get(part) if isinstance(saved.get(part), dict) else {}
        out[part] = {"shape": mine.get("shape") if mine.get("shape") in PARTS[part][1] else base["shape"],
                     "colour": mine.get("colour") if mine.get("colour") in COLOURS else base["colour"]}
    return out


def checked(raw) -> dict:
    """A change from a screen, {part: {shape?, colour?}}, or ValueError."""
    if not isinstance(raw, dict) or set(raw) - set(PARTS) or not all(isinstance(v, dict) for v in raw.values()):
        raise ValueError("looks are for: " + ", ".join(PARTS))
    for part, v in raw.items():
        if set(v) - {"shape", "colour"} or v.get("shape", next(iter(PARTS[part][1]))) not in PARTS[part][1] \
                or v.get("colour", "accent") not in COLOURS:
            raise ValueError("there is no such look")
    return raw


def options() -> dict:
    return {"parts": [{"name": p, "label": label, "shapes": [{"name": s, "label": n} for s, n in shapes.items()]}
                      for p, (label, shapes) in PARTS.items()],
            "colours": [{"name": c, "label": label, "light": light, "dark": dark} for c, (label, light, dark) in COLOURS.items()]}
