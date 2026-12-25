"""The `chat` block's server half: what it shows, and what its buttons do.

The playground draws the tab (`assistant/playground/builtin/ask.json`); this
answers for its one `chat` block — `view` when the tab is read, `act` for the
block's query (`POST /tabs/ask/blocks/<id>/query {do, ...}`):

    open      {chat?}              a conversation (the newest when none named)
    look      {pick}               what a pick of data finds, before asking
    send      {chat?, text, pick?} a question, with the data picked for it; the answer is written in the
                                   background, so the screen polls `open`
    new       {}                   an empty conversation
    delete    {chat} | {chats}     into Recently deleted (T35), gone for good after
                                   `store.KEEP_DELETED_DAYS`; `restore` brings them back
    edit      {chat, id, text}     a question asked again in other words, in a NEW
                                   conversation that has everything before it;
                                   the old one stays as it was
    fork      {chat, id}           go on from this answer in a new conversation
    back      {chat}               a branch nobody has written in, taken back
    retry     {chat}               the last answer, written again
    rename    {chat, title}
    lookup    {chat?, name, args}  one of the model's look-ups run by hand (`/mcp`), no model
    count     {chat, id, on}       whether the model is given what that look-up found
    flag      {chat, id, on}       "This answer is wrong", kept for the review, or not after all
    ran       {chat, id, text}     what the engine said to a command (`run` in the
                                   answer to `send`: the screen gives it to the
                                   engine; `runs: true` says it can)
    settings  {length?, persona?, tongue?, traits?, model?, tabs?, looks?}
    guide     {}                   what Ask can do, part by part

  The chats panel (T35), answered with {"panel": ...} (and the view, after a change):

    list      {folder?, offset?, deleted?}   one page of a folder's chats ('' = in no
                                   folder), with every folder, the pinned chats and the counts
    search    {q}                  chats whose title or any message holds every word,
                                   each with the lines it was found in ({"found": ...})
    pin       {chat, on}
    move      {chats, folder}      into a folder ('' = out of every folder)
    restore   {chats}              out of Recently deleted
    purge     {chats?}             these deleted ones now, or all of Recently deleted
    folder_new     {name, parent?}
    folder_rename  {folder, name}
    folder_move    {folder, parent, position?}   never into itself
    folder_delete  {folder}        its chats and folders move up one; none is deleted
    remove    {kind, id}           one request nobody wants any more: a question
                                   ("ask"), waiting or being answered, or a
                                   command ("command") waiting for a card

Nothing here parses a command or changes the calendar: a proposal is shown
with a button, and the button sends it to the engine like typed text.
"""
from __future__ import annotations

import datetime as _dt
import re
import time as _time

from assistant.features.ask import cards as _cards
from assistant.features.ask import chat as _chat
from assistant.features.ask import commands as _commands
from assistant.features.ask import facts as _facts
from assistant.features.ask import files as _files
from assistant.features.ask import guide as _guide
from assistant.features.ask import looks as _looks
from assistant.features.ask import lookups as _lookups
from assistant.features.ask import model as _model
from assistant.features.ask import progress as _progress
from assistant.features.ask import settings as _settings
from assistant.features.ask import tools as _tools
from assistant.features.ask.personas import PERSONAS
from assistant.features.ask.store import FOLDER_CHARS, KEEP_DELETED_DAYS, SEARCH_CHARS, Store

_ID = re.compile(r"^[0-9a-f]{12}$")


#: how much of what a pick found the screen is sent
LOOK_CHARS = 4000
#: chats in one page of the panel
PAGE = 50
#: chats one press may move, delete or bring back
MANY = 500
#: around a word found in a message: characters before it and after it, and lines kept per chat
LINE_BEFORE, LINE_AFTER, LINES_PER_CHAT = 40, 80, 3
#: what changes the chats or their folders, so their files are written again
_CHANGES = {"send", "new", "delete", "edit", "fork", "retry", "rename", "back", "lookup", "ran", "remove",
            "pin", "move", "restore", "purge", "folder_new", "folder_rename", "folder_move", "folder_delete",
            "settings"}


def store() -> Store:
    from assistant.features.ask.routes import store_path
    return Store(store_path())


def _config():
    from assistant.api.server import load_config
    return load_config()


def pick_words(p: dict | None) -> str:
    """A pick in one line, as the screen shows it."""
    if not p:
        return ""
    return " · ".join(x for x in (", ".join(p["tabs"]), f"{p['from']} to {p['to']}", ", ".join("#" + t for t in p["tags"]),
                                  f"\"{p['words']}\"" if p["words"] else "") if x)


def _steps(t: dict, past: list) -> list[dict]:
    """How an answer was reached; one from before steps were timed has their names only."""
    if t["trace"] or t["status"] in ("waiting", "thinking"):
        return _progress.told(t["trace"], past, card=_card_busy)
    return [{"say": say, "state": "done", "secs": 0, "more": [], "note": "", "stuck": False} for say in t["progress"]]


def _turn(t: dict, past: list, flagged: set | frozenset = frozenset()) -> dict:
    return {"id": t["id"], "role": t["role"], "text": t["text"], "status": t["status"], "flagged": t["id"] in flagged,
            "steps": [{k: v for k, v in x.items() if k != "result"} for x in t["steps"]], "progress": t["progress"], "proposals": t["proposals"], "folded": bool(t["folded"]),
            "aside": t["aside"], "picked": pick_words(t["picked"]), "cards": t["cards"], "trace": _steps(t, past),
            "english": t.get("english") or "",
            "secs": round(sum((s["end"] or s["at"]) - s["at"] for s in t["trace"])),
            **_looked(t)}


def _looked(t: dict) -> dict:
    """A look-up run by hand: whether the model is given it, and its size."""
    steps = [s for s in t["steps"] if isinstance(s, dict) and "result" in s and "error" not in s["result"]]
    if t["role"] != "assistant" or not steps:
        return {}
    return {"lookup": {"counted": t["aside"] == _commands.LOOKED,
                       "tokens": sum(_model.tokens(_lookups.for_model(s)) for s in steps)}}


def _options(s: dict, have: list[str], db=None) -> dict:
    return {"lengths": list(_settings.LENGTHS), "personas": list(PERSONAS), "tongues": _settings.TONGUES, "tongue_order": list(_settings.TONGUES),
            "keeps": {k: words for k, (words, _days) in _settings.KEEPS.items()}, "keep_order": list(_settings.KEEPS),
            "said": {"auto": "The best one with room", **{n: about for n, (about, _how) in PERSONAS.items()}},
            "commands": _commands.options(), "looks": _looks.options(), "lookups": _lookups.forms(s["tabs"]),
            "models": ["auto", *[m for m in have if m]],
            "tabs": [{"name": k, "about": v, "on": bool(s["tabs"].get(k))} for k, v in _tools.TABS.items()],
            "tags": [t["name"] for t in db.get_tags()] if db is not None else []}


def queue(st: Store) -> list[dict]:
    """Everything of yours waiting for the model: questions asked here, and
    commands the engine saved (`/pending`), oldest first in each."""
    rows = [{"kind": "ask", "id": w["id"], "text": w["question"] or "", "why": (w["progress"] or [""])[-1]}
            for w in st.waiting()]
    try:
        from assistant.intent.memory import get_memory
        rows += [{"kind": "command", "id": p["id"], "text": p["transcript"], "why": p["reason"] or ""}
                 for p in map(dict, get_memory().pending())]
    except Exception:  # noqa: BLE001 - the chat opens without them
        pass
    return rows


def _card_busy() -> int | None:
    """How busy the busiest graphics card is, in percent; None when nothing says."""
    from assistant.gpu import cards
    try:
        said = [int(c["util"]) for c in cards.read() if c.get("util") is not None]
    except Exception:  # noqa: BLE001 - only words
        return None
    return max(said, default=None)


def view(db, spec, b, *, st: Store | None = None, chat_id: str = "", have=None) -> dict:
    st = st or store()
    chats = st.chats()
    cid = chat_id if chat_id and st.chat(chat_id) else (chats[0]["id"] if chats else "")
    if cid:
        st.settle_stale(cid)
    if db is not None:
        _chat.resume(st, db, _config())
    turns = st.turns(cid) if cid else []
    flagged = st.flagged(cid) if cid else set()
    busy = any(t["status"] in ("thinking", "waiting") for t in turns)
    past = st.traces() if busy else []
    s = _settings.settings(st)
    have = _model.installed(_config()) if have is None else have
    asked = next((t["text"] for t in reversed(turns) if t["role"] == "user"), "")
    using = _model.choose_model(_config(), s["model"], have) if have else ""
    return {"chats": chats, "chat": cid, "summary": _facts.kept_notes(st, cid) if cid else "",
            "turns": [_turn(t, past, flagged) for t in turns], "thinking": busy,
            "before": (came["title"] or "New conversation") if cid and (came := _before(st, cid)) else "",
            "next": _cards.follow_ups(turns[-1]["cards"], asked) if turns and turns[-1]["status"] == "done" else [],
            "waiting": any(t["status"] == "waiting" for t in turns), "queue": queue(st),
            "settings": {k: s[k] for k in ("model", "length", "persona", "tongue", "keep", "traits", "looks", "files_on", "files_at")},
            "files": {"at": _files.place(s) or "", "default": _files.DEFAULT_PLACE},
            "using": using, "full": _facts.fullness(st, cid, _model.context(_config(), using)) if cid and using else 0,
            "options": _options(s, have, db)}


def _command(st: Store, db, cid: str, text: str, runs: bool, call=None, background: bool = True) -> dict:
    """A slash command. Returns {"chat": the conversation to show} and, for one
    that is the engine's, {"run": {"command", "id"}}: the screen that sent it
    gives it to the engine and tells `ran` what it said."""
    name, rest = _commands.read(text)
    text = f"/{name} {rest}".strip()
    if name in ("new", "rename") and not _commands.refused(name, rest):
        if name == "rename":
            st.rename(cid, rest)
        return {"chat": cid if name == "rename" else st.new_chat()}
    if name == "mcp":
        tool, _sp, more = rest.partition(" ")
        if tool:
            return _lookup(st, db, cid, tool, _lookups.typed(tool, more), text)
        st.add_turn(cid, "user", text, aside=_commands.SHOWN)
        st.add_turn(cid, "assistant", _lookups.list_text(_settings.settings(st)["tabs"]), aside=_commands.SHOWN)
        return {"chat": cid}
    if name == "compact":
        _chat.shorten(st, db, cid, _config(), call=call, background=background)
        return {"chat": cid}
    if name == "clear":
        # the chat clears: a new, empty one, and this one stays in the list. It used to answer
        # "Done. I no longer read anything above this line..." over a screen that still showed it all
        # (Gil, 2026-12-22: "/clear should clear chat not say what it does")
        return {"chat": st.new_chat() if st.turns(cid) else cid}
    no = "" if name == "help" else _commands.refused(name, rest)
    if name == "help" or no:
        st.add_turn(cid, "user", text, aside=_commands.SHOWN)
        st.add_turn(cid, "assistant", no or _commands.help_text(), aside=_commands.SHOWN)
        return {"chat": cid}
    command = _commands.for_engine(name, rest)
    if command and not runs:                         # an app from before commands would never pass it on
        st.add_turn(cid, "user", text, aside=_commands.SHOWN)
        st.add_turn(cid, "assistant", "Update MACalendar on this device to use this command. Nothing was changed.", aside=_commands.SHOWN)
        return {"chat": cid}
    if command:
        st.add_turn(cid, "user", text, aside=_commands.ACTED)
        tid = st.add_turn(cid, "assistant", "", status="thinking", aside=_commands.ACTED)
        _progress.Progress(st, tid).step("Passing it to the calendar", "act", f"\u201c{command}\u201d")
        return {"chat": cid, "run": {"command": command, "id": tid}}
    said, card = _commands.look(db, _settings.settings(st)["tabs"], name, rest, _dt.date.today())
    st.add_turn(cid, "user", text)
    # titles held and each line set its way, as a written answer is: "/today" began with
    # a Hebrew title and the phone laid the English line out right to left (2026-12-22)
    st.update_turn(st.add_turn(cid, "assistant", _cards.tidy(said, card)), cards=card)
    return {"chat": cid}


def _lookup(st: Store, db, cid: str, name: str, raw, typed: str = "") -> dict:
    """One look-up run by hand: no model. What it found is a turn with its list,
    and the model is given it until it is switched off (`count`)."""
    args = _lookups.checked(name, raw)
    if st.thinking(cid):
        raise ValueError("the last answer is still being written")
    tabs, today = _settings.settings(st)["tabs"], _dt.date.today()
    got = _tools.run(db, name, args, tabs, today)
    if "error" in got and got["error"].startswith("there is no tool"):
        got = {"error": "it is switched off in MAChatbot's settings"}
    shown = " ".join(f"{k}={'yes' if v is True else v}" for k, v in args.items())
    st.add_turn(cid, "user", typed or f"/mcp {name} {shown}".strip(), aside=_commands.SHOWN)
    tid = st.add_turn(cid, "assistant", _lookups.said(name, args, got),
                      aside=_commands.SHOWN if "error" in got else _commands.LOOKED)
    st.update_turn(tid, cards=None if "error" in got else _cards.build(db, tabs, None, [(name, args, got)], today),
                   steps=[{"tool": name, "args": args, "result": got}])
    return {"chat": cid}


def _count(st: Store, cid: str, body: dict) -> None:
    """A look-up's switch: is the model given what it found?"""
    turn = next((t for t in st.turns(cid) if str(t["id"]) == str(body.get("id"))), None)
    if turn is None or not any("result" in s and "error" not in s["result"] for s in turn["steps"]):
        raise ValueError("no such look-up")
    st.set_aside(turn["id"], _commands.LOOKED if body.get("on") is True else _commands.SHOWN)


def _ran(st: Store, cid: str, body: dict) -> None:
    """What the engine said to a command, from the screen that gave it one."""
    turn = next((t for t in st.turns(cid) if str(t["id"]) == str(body.get("id"))), None)
    if turn is None or turn["aside"] != _commands.ACTED or turn["status"] != "thinking":
        raise ValueError("no such command")
    now = _time.time()
    st.update_turn(turn["id"], text=" ".join(str(body.get("text") or "").split())[:1000] or "Nothing was changed. Try saying it another way.",
                   status="done", trace=[{**s, "end": s["end"] or now} for s in turn["trace"]])


def _before(st: Store, cid: str) -> dict | None:
    """The conversation an unused branch came from, while that is still there."""
    return st.chat(str((st.chat(cid) or {}).get("came_from") or "-"))


def _put(st: Store, db, cid: str, text, picked, call, background: bool, runs: bool = False) -> dict:
    """Words from the box: a slash command, or a question for the model."""
    text = _chat.checked_question(text)
    if _commands.read(text):
        if st.thinking(cid):
            raise ValueError("the last answer is still being written")
        return _command(st, db, cid, text, runs, call, background)
    _chat.start(st, db, cid, text, _config(), picked=picked, call=call, background=background)
    return {"chat": cid}


def _revise(st: Store, db, do: str, cid: str, body: dict, call, background: bool) -> dict:
    """edit, fork, retry and rename. Returns what `_command` does."""
    chat = st.chat(cid) if cid else None
    if not chat:
        raise ValueError("no such conversation")
    if do == "rename":
        title = " ".join(str(body.get("title") or "").split())
        if not title:
            raise ValueError("a name cannot be empty")
        st.rename(cid, title)
        return {"chat": cid}
    turns = st.turns(cid)
    if do == "retry":
        if st.thinking(cid):
            raise ValueError("the last answer is still being written")
        asked = next((t for t in reversed(turns) if t["role"] == "user"), None)
        if asked is None:
            raise ValueError("there is nothing to ask again")
        if asked["aside"] == _commands.ACTED:
            raise ValueError("that was a command, and it may have been done. Type it again to do it twice")
        for t in turns:
            if t["id"] >= asked["id"]:
                st.drop_turn(t["id"])
        return _put(st, db, cid, asked["text"], asked["picked"], call, background)
    turn = next((t for t in turns if str(t["id"]) == str(body.get("id"))), None)
    if turn is None or turn["role"] != ("user" if do == "edit" else "assistant"):
        raise ValueError("no such message")
    names = {c["title"] for c in st.chats()}
    base = re.sub(r" \(\d+\)$", "", chat["title"]) or "Conversation"
    title = next(f"{base[:70]} ({n})" for n in range(2, 1000) if f"{base[:70]} ({n})" not in names)
    if do == "fork":
        return {"chat": st.fork(cid, turn["id"] + 1, title)}
    text = _chat.checked_question(body.get("text"))
    new = st.fork(cid, turn["id"], title)
    return _put(st, db, new, text, turn["picked"], call, background, body.get("runs") is True)


def panel(st: Store, folder: str = "", offset: int = 0, deleted: bool = False) -> dict:
    """What the chats panel shows: every folder with how many chats it holds,
    the pinned chats, and one page of a folder's chats (or of Recently deleted).
    Chats older than Keep chats go to Recently deleted first."""
    st.expire(_settings.KEEPS[_settings.settings(st)["keep"]][1])
    st.purge()
    rows, more = st.listing(folder=folder, offset=offset, limit=PAGE, deleted=deleted)
    n = st.counts()
    return {"folders": [{**f, "count": n["folders"].get(f["id"], 0)} for f in st.folders()],
            "pinned": st.pinned() if folder == "" and not deleted and offset == 0 else [],
            "folder": folder, "deleted": deleted, "offset": offset, "chats": rows, "more": more,
            "loose": n["folders"].get("", 0), "binned": n["deleted"], "keep_days": KEEP_DELETED_DAYS}


def _parts(text: str, words: list[str]) -> list[dict] | None:
    """The stretch of `text` around the first word found, cut into pieces,
    each found word its own piece with "hit": true. None when no word is in it."""
    low = text.lower()
    if len(low) != len(text):                         # a letter whose small form is longer: no lighting up
        low = text
    keys = [w.lower() for w in words]
    first = min((i for i in (low.find(k) for k in keys) if i >= 0), default=-1)
    if first < 0:
        return None
    a, z = max(0, first - LINE_BEFORE), min(len(text), first + LINE_AFTER)
    while a > 0 and not text[a - 1].isspace() and first - a < LINE_BEFORE + 15:
        a -= 1
    marks = [False] * (z - a)
    for k in keys:
        i = low.find(k, a)
        while 0 <= i < z:
            for j in range(i, min(i + len(k), z)):
                marks[j - a] = True
            i = low.find(k, i + 1)
    out: list[dict] = []
    for j, ch in enumerate(text[a:z]):
        hit = marks[j]
        if out and out[-1]["hit"] == hit:
            out[-1]["t"] += ch
        else:
            out.append({"t": ch, "hit": hit})
    for p in out:
        p["t"] = p["t"].replace("\n", " ")
    if a > 0:
        out.insert(0, {"t": "…", "hit": False})
    if z < len(text):
        out.append({"t": "…", "hit": False})
    return out


def search(st: Store, q) -> dict:
    """Chats whose title or messages hold every word, newest first, with the
    lines they were found in. No model: the file's own index (store.find)."""
    q = " ".join(str(q or "").replace("\x00", " ").split())[:SEARCH_CHARS]
    words = q.split()
    if not words:
        return {"q": q, "found": []}
    found: dict[str, dict] = {}
    for ch in st.titled(words):
        found[ch["id"]] = {"chat": ch["id"], "title": ch["title"], "folder": ch["folder"],
                           "updated_at": ch["updated_at"], "title_hit": True, "lines": []}
    for h in st.find(words):
        got = found.get(h["chat_id"])
        if got is None:
            ch = st.chat(h["chat_id"]) or {}
            got = found[h["chat_id"]] = {"chat": h["chat_id"], "title": ch.get("title") or "",
                                         "folder": ch.get("folder") or "", "updated_at": ch.get("updated_at") or "",
                                         "title_hit": False, "lines": []}
        if len(got["lines"]) < LINES_PER_CHAT and (parts := _parts(h["text"], words)):
            got["lines"].append({"turn": h["id"], "parts": parts})
    rows = sorted(found.values(), key=lambda r: r["updated_at"], reverse=True)[:PAGE]
    return {"q": q, "found": rows}


def _ids(body: dict) -> list[str]:
    raw = body.get("chats")
    if raw is None and body.get("chat"):
        raw = [body.get("chat")]
    if not isinstance(raw, list) or not raw or len(raw) > MANY:
        raise ValueError(f"say which conversations, at most {MANY}")
    ids = [str(i) for i in raw]
    if not all(_ID.match(i) for i in ids):
        raise ValueError("no such conversation")
    return ids


def _folder_id(raw, empty_ok: bool = True) -> str:
    fid = str(raw or "")
    if (fid or not empty_ok) and not _ID.match(fid):
        raise ValueError("no such folder")
    return fid


def _folder_name(raw) -> str:
    name = " ".join(str(raw or "").replace("\x00", " ").split())
    if not name or len(name) > FOLDER_CHARS or any(ord(c) < 32 for c in name):
        raise ValueError(f"a folder's name is 1 to {FOLDER_CHARS} characters")
    return name


def _panel_act(st: Store, do: str, body: dict) -> dict | None:
    """The panel's buttons. None when `do` is not one of them."""
    if do == "list":
        try:
            offset = max(0, int(body.get("offset") or 0))
        except (TypeError, ValueError):
            raise ValueError("offset is a number") from None
        return {"panel": panel(st, _folder_id(body.get("folder")), offset, body.get("deleted") is True)}
    if do == "search":
        return {"found": search(st, body.get("q"))}
    if do == "pin":
        st.pin(_ids(body)[0], body.get("on") is not False)
    elif do == "move":
        st.move(_ids(body), _folder_id(body.get("folder")))
    elif do == "restore":
        st.restore(_ids(body))
    elif do == "purge":
        st.purge(ids=_ids(body) if body.get("chats") is not None else [c["id"] for c in
                                                                       st.listing(deleted=True, limit=1_000_000)[0]])
    elif do == "folder_new":
        st.new_folder(_folder_name(body.get("name")), _folder_id(body.get("parent")))
    elif do == "folder_rename":
        st.rename_folder(_folder_id(body.get("folder"), False), _folder_name(body.get("name")))
    elif do == "folder_move":
        pos = body.get("position")
        if pos is not None and not (isinstance(pos, int) and not isinstance(pos, bool) and 0 <= pos <= 10_000):
            raise ValueError("position is a number")
        st.move_folder(_folder_id(body.get("folder"), False), _folder_id(body.get("parent")), pos)
    elif do == "folder_delete":
        st.delete_folder(_folder_id(body.get("folder"), False))
    else:
        return None
    return {}


def act(db, spec, b, body: dict, *, st: Store | None = None, call=None, background: bool = True,
        have=None) -> dict:
    """One button. ValueError (fixed words) for anything it refuses."""
    st = st or store()
    do = str(body.get("do") or "open")
    got = _act(db, spec, b, body, st=st, do=do, call=call, background=background, have=have)
    if do in _CHANGES:
        _files.soon(st.path)
    return got


def _act(db, spec, b, body: dict, *, st: Store, do: str, call, background: bool, have) -> dict:
    cid = str(body.get("chat") or "")
    if cid and not _ID.match(cid):
        raise ValueError("no such conversation")
    if do == "open":
        return view(db, spec, b, st=st, chat_id=cid, have=have)
    if do == "new":
        return view(db, spec, b, st=st, chat_id=st.new_chat(), have=have)
    if do == "delete":                                # into Recently deleted, never gone at once (T35)
        ids = _ids(body)
        st.throw_away(ids)
        keep = cid if cid and cid not in ids else ""
        return {**view(db, spec, b, st=st, chat_id=keep, have=have), "panel": panel(st)}
    got = _panel_act(st, do, body)
    if got is not None:
        if got:
            return got
        return {**view(db, spec, b, st=st, chat_id=cid, have=have), "panel": panel(st)}
    if do == "look":
        pick = _tools.checked_pick(body.get("pick") or {"tabs": []}, db)
        got = _tools.picked(db, pick)
        return {**view(db, spec, b, st=st, chat_id=cid, have=have),
                "look": {"found": got["found"], "text": got["text"][:LOOK_CHARS], "words": pick_words(pick),
                         "cards": _cards.of_pick(got, pick, _dt.date.today(), db)}}
    if do == "guide":
        return {**view(db, spec, b, st=st, chat_id=cid, have=have), "guide": _guide.parts(_settings.settings(st)["tabs"])}
    if do == "send":
        _tools.checked_pick(body.get("pick"), db)           # refused before a conversation is made for it
        if not cid or not st.chat(cid):
            cid = st.new_chat()
        got = _put(st, db, cid, body.get("text"), body.get("pick"), call, background, body.get("runs") is True)
        return {**view(db, spec, b, st=st, chat_id=got.pop("chat"), have=have), **got}
    if do in ("edit", "fork", "retry", "rename"):
        got = _revise(st, db, do, cid, body, call, background)
        return {**view(db, spec, b, st=st, chat_id=got.pop("chat"), have=have), **got}
    if do == "back":                                  # a branch nothing was said in, taken back
        before = _before(st, cid)
        if not before:
            raise ValueError("this branch has been used, so it stays")
        st.delete_chat(cid)
        return view(db, spec, b, st=st, chat_id=before["id"], have=have)
    if do == "lookup":
        if not cid or not st.chat(cid):
            cid = st.new_chat()
        got = _lookup(st, db, cid, str(body.get("name") or ""), body.get("args") or {})
        return view(db, spec, b, st=st, chat_id=got["chat"], have=have)
    if do == "count":
        _count(st, cid, body)
        return view(db, spec, b, st=st, chat_id=cid, have=have)
    if do == "ran":
        _ran(st, cid, body)
        return view(db, spec, b, st=st, chat_id=cid, have=have)
    if do == "remove":
        try:
            rid = int(body.get("id"))
        except (TypeError, ValueError):
            raise ValueError("say which request") from None
        if body.get("kind") == "command":
            from assistant.intent.memory import get_memory
            get_memory().resolve_pending(rid, "dismissed")
        else:
            st.cancel(rid)
        return view(db, spec, b, st=st, chat_id=cid, have=have)
    if do == "flag":                                  # "This answer is wrong", or not after all
        try:
            tid = int(body.get("id"))
        except (TypeError, ValueError):
            raise ValueError("say which answer") from None
        if not st.flag(tid, body.get("on", True) is not False):
            raise ValueError("only a written answer can be marked wrong")
        return view(db, spec, b, st=st, chat_id=cid, have=have)
    if do == "settings":
        values = {k: body[k] for k in ("length", "persona", "tongue", "keep", "traits", "model", "tabs", "looks", "files_on", "files_at")
                  if k in body}
        changed = _settings.checked_settings(values)
        if "tabs" in changed:
            changed["tabs"] = {**_settings.settings(st)["tabs"], **changed["tabs"]}
        if "looks" in changed:
            # only the parts chosen are kept, so the rest follow the defaults when those change
            now = _settings.settings(st)["looks"]
            kept = st.settings().get("looks") if isinstance(st.settings().get("looks"), dict) else {}
            changed["looks"] = {**kept, **{part: {**now[part], **v} for part, v in changed["looks"].items()}}
        st.set_settings(changed)
        return view(db, spec, b, st=st, chat_id=cid, have=have)
    raise ValueError("do is one of: open, look, guide, send, new, delete, edit, fork, retry, rename, back, lookup, count, "
                     "ran, flag, settings, remove, list, search, pin, move, restore, purge, folder_new, folder_rename, "
                     "folder_move, folder_delete")
