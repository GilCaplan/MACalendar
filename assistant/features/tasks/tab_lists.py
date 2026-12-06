"""The Tasks switch drawn from the LISTS there are (Gil, 2026-12-06).

`builtin/tasks.json` declares the switch once with `each: "todo_lists"` and
a TEMPLATE cards block; when the tab is read, this builds one option per list
(`assistant/db/todo_lists.py`), each showing:

    its sentence   (a text block, when the list has a `blurb`)
    Surprise me    (a button, when the list offers it) and the last pick
    its cards      (a copy of the template matching that list)

A list that keeps no dates drops the due-date chip and sort, and every list
but Today offers "Do it today" on its cards. The phone and the PC draw the
result like any description — neither knows lists exist — so a list made on
one device appears on the other after its next read. The options written in
tasks.json are what a device draws before it has read the tab once.
"""
from __future__ import annotations

from assistant.playground.spec import TabSpec

#: the card action that moves a to-do onto Today (offered on every other list)
TO_TODAY = "todo.today"


def _cards_for(template: dict, lst, reuse: dict | None) -> dict:
    card = dict(reuse or template)
    card["id"] = (reuse or {}).get("id") or f"list_{lst.name}"
    card["match"] = {"list": lst.name}
    actions = [a for a in card.get("actions") or [] if a != TO_TODAY]
    if lst.name != "today":
        actions.insert(1 if actions[:1] == ["todo.toggle"] else 0, TO_TODAY)
    card["actions"] = actions
    if not lst.dated:
        card["show"] = [k for k in card.get("show") or [] if k != "due_date"]
        card["sorts"] = [k for k in card.get("sorts") or [] if k != "due_date"]
    return card


def expand(db, spec: TabSpec) -> TabSpec:
    """`spec` with each `each: todo_lists` switch built from the lists there
    are now. A switch without `each`, or a tab without one, comes back as is."""
    raw = spec.model_dump()
    blocks = raw["blocks"]
    seg = next((b for b in blocks if b.get("type") == "segments" and b.get("each") == "todo_lists"), None)
    if seg is not None:
        at = blocks.index(seg)
        by_id = {b.get("id"): b for b in blocks}
        template = by_id.get(seg.get("template"))
        if not template or template.get("type") != "cards":
            return spec
        # the cards the shipped options show, by the list they match (kept: their ids
        # are what tests, the phone's saved switch position and its cache know)
        shipped = {b["id"] for o in seg["options"] for b in map(by_id.get, o["show"]) if b}
        per_list = {b["match"].get("list"): b for b in blocks
                    if b.get("id") in shipped and b.get("type") == "cards" and b.get("match")}
        options, made = [], []
        for lst in db.todo_lists():
            show = []
            if lst.blurb:
                made.append({"type": "text", "id": f"about_{lst.name}", "text": lst.blurb})
                show.append(made[-1]["id"])
            if lst.surprise:
                made.append({"type": "button", "id": f"surprise_{lst.name}", "label": "Surprise me",
                             "action": "todo.surprise", "values": {"list": lst.name}})
                show.append(made[-1]["id"])
                picked = db.get_todo(lst.picked) if lst.picked else None
                if picked and not picked.get("completed") and picked.get("list") == lst.name:
                    made.append({"type": "text", "id": f"picked_{lst.name}",
                                 "text": f"How about: {picked['title']}?"})
                    show.append(made[-1]["id"])
            made.append(_cards_for(template, lst, per_list.get(lst.name)))
            show.append(made[-1]["id"])
            options.append({"label": lst.label, "show": show})
        seg = {**seg, "options": options}
        keep = [b for b in blocks if b.get("id") not in shipped and b.get("id") != template.get("id")]
        i = next(j for j, b in enumerate(keep) if b is blocks[at])
        raw["blocks"] = [*keep[:i], seg, *made, *keep[i + 1:]]
    return TabSpec.model_validate(raw, context={"builtin": True})
