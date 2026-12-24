# Replication — one main copy, a synced copy on each computer

Gil, 2026-10-22: the main server moved to the PC; *"all devices should be
synchronized... local back up in each, then sync when possible at reasonable
pace or after something is updated a request is sent."* DEVQA Q94.

    phone ──REST──▶ HUB (the PC: an ordinary MACalendar server)
                     ▲ │  /sync/push   /sync/pull
                     │ ▼
                   REPLICA (the Mac: its own calendar.db, its own window)

- **The phone** is unchanged: it already keeps its own copy and queues what it
  could not send (`MACalendar-iOS/LocalStore.swift`, the offline queue), and
  talks to the hub's REST routes.
- **A replica** keeps its own file, so the Mac window, the voice engine and
  everything else read and write it exactly as before — and keep working with
  the hub away. `sync.hub` in config.yaml makes a server a replica.

## How a change travels

**Triggers, not wrappers** (`changelog.py`). Every replicated table has
insert/update/delete triggers writing `(table, id, op, origin)` into
`_sync_log`. They see every write from every process — the 49 write methods
the window uses, the engine, cascades — and a method written next month.
The log is STATE-based: whoever reads an entry reads the row as it is now.

- **Replica → hub.** The log is the outbox. The SEND loop (`replica.py`, a
  thread in the Mac's `assistant.api`) looks at it every second, a local read,
  and pushes only when something is there. The hub applies it in one
  transaction under the replica's name (`origin`).
- **Hub → replica.** The hub's log is the feed. The RECEIVE loop keeps one
  `GET /sync/pull?wait=50` open: the hub holds it until its log has an entry
  after the replica's cursor that the replica did not make (it looks every
  half second, locally), then answers with those rows; with nothing new it
  answers empty after the wait. So an idle Mac asks about once a minute and
  hears of a change at once (Gil, 2026-12-01: "only after some action").
  A hub too old to wait answers at once, and the loop falls back to
  `pull_seconds`. Rows are applied with `mute` set so they are not queued to
  go back up.
- **The phone** keeps one `GET /changes?token=<last>&wait=50` open the same
  way while the app is in front, and reloads when the token moves.
- **Push before pull, always.** A row edited here and not yet sent is skipped
  by a pull: the local edit goes up next and wins.

- **An edited row travels as the fields that changed, and what they were**
  (2026-12-24). A replica's log keeps the row as the hub last had it (`was`), so the
  hub sets only those fields and leaves the rest as it stands; the replica then
  hears the joined row. A field the hub also changed meanwhile is a clash: the
  later one is stored, the version before it is kept, and the person is told
  (`db/versions.py`). A replica on older code sends no `was`, and its whole row
  is taken as before.

## Commands made at the Mac go to the hub (one brain, 2026-12-01)

The calendar window on a replica sends what is typed or said to the HUB's
`/voice/text` whenever the hub can be connected to, exactly as the phone does,
so every command is read, remembered and learned from in one place
(`assistant/client_route.py`). The answer's trace is copied into the Mac's
own trace bus for the HUD, naming the hub as its `server` so a thumbs up or
down goes back there. Only when the hub cannot be CONNECTED to does the window
use the Mac's own engine on the Mac's copy; a hub that took the command but
whose answer was lost is reported, never resent (it may already have run). A
different person signed in at the Mac stays on the Mac's engine: only the
default user's calendar replicates.

## What is not replicated is the hub's, and the Mac asks for it there

Flashcards, the command memory (review, the assistant log, History, parked
commands) and Jude's chats are not replicated; on a replica whose default
user is signed in, the calendar window reads and writes the HUB's copy
through its own routes, as the phone does (Gil, 2026-12-01: one copy):
`features/flashcards/remote.py` (`RemoteFlashcardStore`; this Mac's inbox
folder is uploaded, pictures are cached here), `intent/remote_memory.py`
(`RemoteMemory`), the History fetch, and Jude's `ui/client.api_base`. Away
from the hub these screens say they need it; the calendar itself keeps
working from the replica.

## When the hub is away: the Mac stands in (DEVQA Q96)

The phone keeps a second address. While the hub does not answer, it switches
to a replica and talks to it exactly as it talks to the hub; the replica's
triggers queue what it is sent, and its loop carries it up when the hub is
back. The phone decides everything (`APIClient.swift`, "The backup server"):

- **Where:** typed in Settings ▸ Your Mac, or learned from the hub —
  every pull carries the replica's addresses (`&url=`, from
  `pairing.addresses.candidate_urls`, port `sync.port`), and
  `GET /sync/replicas` lists them (`_sync_replicas`, never replicated).
- **Whether:** `GET /sync/status` on the replica must say `replica` with a
  `cursor` — a file that never reconciled is not the hub's calendar.
- **What:** only routes whose data replication carries (`backupServes`).
  Anything else — flashcards, Jude, vocabulary, the user registry — waits in
  the phone's queue for the hub, stepped over rather than blocking the
  calendar writes behind it.
- **Back:** when the hub answers again AND the replica reports `ok` with
  `pending` 0. Before that the hub lacks rows the phone already shows.
- **Who:** the default user only (the one calendar replicated), with no
  sign-in sent — the replica does not know the hub's sessions.

## Ids

Both sides number rows the same way, so a row the Mac makes offline and one
the phone makes on the hub can take the same id. A pushed row the Mac CREATED
keeps its id when the hub has no such row; when it has one (and it did not
come from this replica — a resent push is not a collision) the hub gives a
fresh id and returns `remap`, and the Mac moves its copy and every row pointing
at it (`changelog.FKS`). Same in the other direction: a pulled row landing on
an id the Mac gave to an unsent row of its own moves the Mac's row first.

## What does not travel

`calendar_sources`, `calendar_sync_deletes` (each server's calendar sign-ins —
a replica does not run calendar_sync at all, or every external event would be
imported twice) and `reminder_log` (what this machine has already shown).
Only `calendar.db`, and only the default user (the admin a request with no
login is bound to): the flashcards, command memory, Jude chats and other
users' calendars are each still one machine's — TASKS. Event categories
(2026-11-30), occasions, the per-day Shabbat / yom tov switches and the
personal vocabulary (2026-12-01) travel since DEVQA Q99:
they are rows now; only `category_imports` and `file_imports`, which local
file this machine took in, stay behind.

## First sync

A replica's file usually has a life of its own already. `python -m
assistant.sync reconcile` compares it with the hub's snapshot and prints, per
table: rows only here (sent), only on the hub (taken), the same id holding two
different rows (judged by `created_at`; sent as new), and one row changed on
both (the hub's kept). `--apply` backs the file up and does it. Until a
replica has reconciled once, its loop moves nothing.

## Tests

`tests/unit/test_sync_replica.py` — a real hub (the API app) against a second
file: first sync, both directions, deletes, an id collision with a child row,
an unsent edit against the hub's older copy, and no echo.
