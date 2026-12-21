"""The `chat` block's server half: what it shows, and what its buttons do.

The playground draws the tab (`assistant/playground/builtin/ask.json`); this
answers for its one `chat` block — `view` when the tab is read, `act` for the
block's query (`POST /tabs/ask/blocks/<id>/query {do, ...}`):

    open      {chat?}              a conversation (the newest when none named)
    look      {pick}               what a pick of data finds, before asking
    send      {chat?, text, pick?} a question, with the data picked for it; the answer is written in the
                                   background, so the screen polls `open`
    new       {}                   an empty conversation
    delete    {chat}               a conversation, gone
    edit      {chat, id, text}     a question asked again in other words, in a NEW
                                   conversation that has everything before it;
                                   the old one stays as it was
    fork      {chat, id}           go on from this answer in a new conversation
    retry     {chat}               the last answer, written again
    rename    {chat, title}
    settings  {length?, persona?, traits?, model?, tabs?}
    remove    {kind, id}           one request nobody wants any more: a question
                                   ("ask"), waiting or being answered, or a
                                   command ("command") waiting for a card

Nothing here parses a command or changes the calendar: a proposal is shown
with a button, and the button sends it to the engine like typed text.
"""
from __future__ import annotations

import re

from assistant.features.ask import cards as _cards
from assistant.features.ask import chat as _chat
from assistant.features.ask import progress as _progress
from assistant.features.ask import tools as _tools
from assistant.features.ask.store import Store

_ID = re.compile(r"^[0-9a-f]{12}$")


#: how much of what a pick found the screen is sent
LOOK_CHARS = 4000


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


def _turn(t: dict, past: list) -> dict:
    return {"id": t["id"], "role": t["role"], "text": t["text"], "status": t["status"],
            "steps": t["steps"], "progress": t["progress"], "proposals": t["proposals"], "folded": bool(t["folded"]),
            "picked": pick_words(t["picked"]), "cards": t["cards"], "trace": _steps(t, past),
            "secs": round(sum((s["end"] or s["at"]) - s["at"] for s in t["trace"]))}


def _options(s: dict, have: list[str], db=None) -> dict:
    return {"lengths": list(_chat.LENGTHS), "personas": list(_chat.PERSONAS),
            "said": {"auto": "The best one with room", **{n: about for n, (about, _how) in _chat.PERSONAS.items()}},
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
    busy = any(t["status"] in ("thinking", "waiting") for t in turns)
    past = st.traces() if busy else []
    s = _chat.settings(st)
    have = _chat.installed(_config()) if have is None else have
    asked = next((t["text"] for t in reversed(turns) if t["role"] == "user"), "")
    return {"chats": chats, "chat": cid, "summary": (st.chat(cid) or {}).get("summary", "") if cid else "",
            "turns": [_turn(t, past) for t in turns], "thinking": busy,
            "next": _cards.follow_ups(turns[-1]["cards"], asked) if turns and turns[-1]["status"] == "done" else [],
            "waiting": any(t["status"] == "waiting" for t in turns), "queue": queue(st),
            "settings": {k: s[k] for k in ("model", "length", "persona", "traits")},
            "using": _chat.choose_model(_config(), s["model"], have) if have else "",
            "options": _options(s, have, db)}


def _revise(st: Store, db, do: str, cid: str, body: dict, call, background: bool) -> str:
    """edit, fork, retry and rename. Returns the conversation to show."""
    chat = st.chat(cid) if cid else None
    if not chat:
        raise ValueError("no such conversation")
    if do == "rename":
        title = " ".join(str(body.get("title") or "").split())
        if not title:
            raise ValueError("a name cannot be empty")
        st.rename(cid, title)
        return cid
    turns = st.turns(cid)
    if do == "retry":
        if st.thinking(cid):
            raise ValueError("the last answer is still being written")
        asked = next((t for t in reversed(turns) if t["role"] == "user"), None)
        if asked is None:
            raise ValueError("there is nothing to ask again")
        for t in turns:
            if t["id"] >= asked["id"]:
                st.drop_turn(t["id"])
        _chat.start(st, db, cid, asked["text"], _config(), picked=asked["picked"], call=call, background=background)
        return cid
    turn = next((t for t in turns if str(t["id"]) == str(body.get("id"))), None)
    if turn is None or turn["role"] != ("user" if do == "edit" else "assistant"):
        raise ValueError("no such message")
    names = {c["title"] for c in st.chats()}
    base = re.sub(r" \(\d+\)$", "", chat["title"]) or "Conversation"
    title = next(f"{base[:70]} ({n})" for n in range(2, 1000) if f"{base[:70]} ({n})" not in names)
    if do == "fork":
        return st.fork(cid, turn["id"] + 1, title)
    text = _chat.checked_question(body.get("text"))
    new = st.fork(cid, turn["id"], title)
    _chat.start(st, db, new, text, _config(), picked=turn["picked"], call=call, background=background)
    return new


def act(db, spec, b, body: dict, *, st: Store | None = None, call=None, background: bool = True,
        have=None) -> dict:
    """One button. ValueError (fixed words) for anything it refuses."""
    st = st or store()
    do = str(body.get("do") or "open")
    cid = str(body.get("chat") or "")
    if cid and not _ID.match(cid):
        raise ValueError("no such conversation")
    if do == "open":
        return view(db, spec, b, st=st, chat_id=cid, have=have)
    if do == "new":
        return view(db, spec, b, st=st, chat_id=st.new_chat(), have=have)
    if do == "delete":
        if not cid:
            raise ValueError("say which conversation")
        st.delete_chat(cid)
        return view(db, spec, b, st=st, have=have)
    if do == "look":
        pick = _tools.checked_pick(body.get("pick") or {"tabs": []}, db)
        got = _tools.picked(db, pick)
        return {**view(db, spec, b, st=st, chat_id=cid, have=have),
                "look": {"found": got["found"], "text": got["text"][:LOOK_CHARS], "words": pick_words(pick)}}
    if do == "send":
        _tools.checked_pick(body.get("pick"), db)           # refused before a conversation is made for it
        if not cid or not st.chat(cid):
            cid = st.new_chat()
        _chat.start(st, db, cid, str(body.get("text") or ""), _config(), picked=body.get("pick"),
                    call=call, background=background)
        return view(db, spec, b, st=st, chat_id=cid, have=have)
    if do in ("edit", "fork", "retry", "rename"):
        return view(db, spec, b, st=st, chat_id=_revise(st, db, do, cid, body, call, background), have=have)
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
    if do == "settings":
        values = {k: body[k] for k in ("length", "persona", "traits", "model", "tabs") if k in body}
        changed = _chat.checked_settings(values)
        if "tabs" in changed:
            changed["tabs"] = {**_chat.settings(st)["tabs"], **changed["tabs"]}
        st.set_settings(changed)
        return view(db, spec, b, st=st, chat_id=cid, have=have)
    raise ValueError("do is one of: open, look, send, new, delete, edit, fork, retry, rename, settings, remove")
