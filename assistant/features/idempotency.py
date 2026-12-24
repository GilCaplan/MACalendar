"""Creating the same thing twice, when the phone had to ask twice.

A write made while the Mac was away is queued and replayed on reconnect
(`APIClient.mutate` → `LocalStore.enqueue` → `syncPending`). Replay is
AT-LEAST-ONCE by construction: if the create reaches the Mac and commits but
the reply is lost, the entry stays at the head of the phone's queue and goes
out again. Without a key to recognise it by, the second attempt inserts a
second row.

That is not hypothetical. It is how **32 duplicate "buy groceries" rows**
accumulated in the Today list over 2026-09-04..06, which is why `todos` grew a
`client_token`. Courses, assignments, timers, counters, timer sessions and
counter presses had the same exposure and no key, right up until the phone
started queueing their writes — at which point the exposure became real.

The client mints one token per thing the USER asked to create and sends the
same token on the live attempt and every replay. The server returns the row it
already has.
"""

from __future__ import annotations


class _Taken(Exception):
    """Another pass made this row first."""


def idempotent_create(table: str, data: dict, create, *, db=None):
    """Run `create()` unless this token already made a row. Returns (body, status).

    `201` for a row created now, `200` for one that already existed — the
    distinction matters to the phone, which uses the id either way but should
    not treat a duplicate as new.

    The row and its token are ONE write (`one_write`): a crash between the two left
    a row nobody could recognise, and the replay made another (data review #10). Two
    passes can still both miss and both insert; the unique index on `client_token`
    refuses the second, whose row is undone, and it returns the winner's.
    """
    if db is None:
        from assistant.api import server
        db = server.get_db()

    token = str(data.get("client_token") or "").strip()
    if token:
        existing = db.row_by_client_token(table, token)
        if existing is not None:
            return {"id": existing["id"], "duplicate": True}, 200

    try:
        with db.one_write():
            new_id = create()
            if token and not db.set_client_token(table, new_id, token):
                raise _Taken
    except _Taken:
        existing = db.row_by_client_token(table, token)
        if existing is None:                    # gone again already: nothing to point at
            return {"error": "that was made and removed meanwhile", "code": 409}, 409
        return {"id": existing["id"], "duplicate": True}, 200
    return {"id": new_id}, 201
