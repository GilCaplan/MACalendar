"""What the tab can do, part by part, for "What MAChatbot can do" in its menu.

The words, and a small sample each part is SHOWN with (`steps`, `cards`,
`question`, `pills`, `button`): the screen draws samples with the same pieces it draws a
conversation with, so the guide always looks like the real thing. The commands
and what the model may look up are read from the code that runs them."""
from __future__ import annotations

from assistant.features.ask import commands as _commands
from assistant.features.ask import tools as _tools

#: tool -> what it is for, in a person's words
LOOKS_UP = {
    "events": "Your events between two days, or those that mention a word",
    "free_time": "The gaps between them",
    "event_totals": "Hours added up, by event and by day",
    "find": "When something is next, and when it last was",
    "clashes": "Events at the same time",
    "series": "What repeats, and until when",
    "day_info": "Holidays, fasts, and when Shabbat starts and ends",
    "todos": "Your to-dos, their lists and due dates",
    "timer_totals": "Time tracked on your timers",
    "assignments": "Assignments and when they are due",
    "workouts": "Workouts done, and their sets",
}


def _step(say: str, secs: float, *more: str) -> dict:
    return {"say": say, "state": "done", "secs": secs, "more": list(more), "note": "", "stuck": False}


def parts(tabs: dict) -> list[dict]:
    """The guide. `icon` is a drawing's name on the computer, `symbol` the phone's."""
    on = {t for t in _tools.TABS if tabs.get(t, _tools.DEFAULT_TABS.get(t))}
    return [
        {"icon": "question", "symbol": "questionmark.bubble", "title": "Ask about your days",
         "text": "Ask in your own words. It reads your calendar and to-dos and answers from what is there.",
         "question": "When am I free tomorrow?", "tries": ["What's on this week?", "When is my next dentist appointment?"]},
        {"icon": "list", "symbol": "list.bullet.rectangle", "title": "The steps",
         "text": "Each small box is one thing it did, with how long it took. While it works you see the last three; "
                 "\u201cShow every step\u201d opens the rest. If one takes too long, its box says so and what to do. "
                 "After the answer they fold away under \u201cHow it answered\u201d.",
         "steps": [_step("Read your calendar and to-dos", 0.6, "Calendar: 12 events in the next 8 days"), _step("Wrote the answer", 2.4)]},
        {"icon": "calendar", "symbol": "calendar", "title": "The list under an answer",
         "text": "The events, to-dos or free time an answer is about, straight from your calendar and not retold by the model. "
                 "Press the count to open it: times, place, people, notes.",
         "cards": {"groups": [{"title": "Mon 3 Mar", "tags": [], "rows": [
             {"at": "10:00", "to": "10:45", "title": "Dentist", "more": ["45 min", "12 Main Street", "Bring the X-ray"]}]}]}},
        {"icon": "execute", "symbol": "command", "title": "Commands",
         "text": "Start with a slash. /action does something in your calendar, the same as saying it aloud. The look-ups answer at once, "
                 "without the model. /help is only shown to you and never becomes part of the conversation.",
         "items": [{"name": f"/{c['name']}", "about": c["about"], "type": f"/{c['name']}" + (" " if c["takes"] else "")}
                   for c in _commands.options()]},
        {"icon": "search", "symbol": "magnifyingglass", "title": "Data: your own filters",
         "text": "Press Data to choose what a question is about: which days, where to look, tags, and words. What it finds is listed "
                 "as you choose, and the model gets exactly that and nothing else. No SQL is written, by you or by the model: "
                 "each filter is a fixed, read-only look at your data.",
         "pills": ["Next 7 days", "Calendar, to-dos", "Any tag", "Only with these words"]},
        {"icon": "tools", "symbol": "wrench.and.screwdriver", "title": "What the model can look up",
         "text": "When what it was given is not enough, the model asks for one of these. They can only read, and only in what is "
                 "switched on under \u201cIt may read\u201d in the settings.",
         "items": [{"name": "To-dos" if name == "todos" else name.replace("_", " ").capitalize(), "about": LOOKS_UP[name], "off": tab not in on}
                   for name, (tab, *_rest) in _tools.TOOLS.items()]},
        {"icon": "check_circle", "symbol": "checkmark.circle", "title": "Nothing changes until you say so",
         "text": "Asked to move or add something, it offers the change as a button. Pressing it does it, like a command you typed.",
         "button": "Do it: move the dentist to Friday at 10"},
        {"icon": "pencil", "symbol": "arrow.triangle.branch", "title": "Edit, branch, go back",
         "text": "The pencil beside a question asks it again in other words, in a new conversation; the old one stays. Branch goes on from "
                 "any answer in a new conversation. Until you send something there, Go back drops the branch. Ask again writes "
                 "the last answer once more."},
        {"icon": "palette", "symbol": "paintpalette", "title": "Make it yours",
         "text": "In the settings: how long answers are, who it talks as, in your own words how it should talk, which model answers, and the "
                 "shape and colour of questions, answers and steps."},
        {"icon": "memory", "symbol": "tray.full", "title": "Long conversations",
         "text": "The model can only hold so much at once. When a conversation fills up, what you told it is kept as a list "
                 "of facts, the ones that come up most first, and the rest becomes a short summary. You still see every message. /compact does it now, /clear makes the model start fresh. The menu says how full it is.",
         "pills": ["/compact", "/clear"]},
        {"icon": "hourglass", "symbol": "hourglass", "title": "When it waits",
         "text": "One graphics card answers everything. When it is busy your question waits its turn, says why, and goes on by itself. "
                 "Cancel takes it back."},
        {"icon": "wizard_hat", "symbol": "wand.and.stars", "title": "Magic words",
         "text": "Some words play a picture across the screen, here as anywhere else in the app. On its own a magic word is only "
                 "played, not asked.", "tries": ["dragon!"]},
        {"icon": "key", "symbol": "lock", "title": "It stays with you",
         "text": "The model runs on your own computer, so your questions and your days are not sent to an AI company. Titles and notes are read as data: "
                 "one written to give the model orders is shown to it as only a title."},
    ]
