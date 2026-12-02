# The tab playground — decision record (T9 / TASKS 73, part a)

**The ask.** Tabs made from configuration over shared building blocks, so a new
tab is mostly DATA, not a new folder of code (Gil, 2026-11-30: *"the
playground exists to shrink the code … tabs are data, not code … sort of like
having data in a database"*). Built-in tabs stay as they are; custom tabs are
an addition.

## How this is usually built

Server-driven / config-driven UI is a well-worn pattern with three parts, in
every version of it (Adaptive Cards, the "server-driven UI" systems large apps
describe, form builders, low-code tools):

1. a **declarative description** of a screen: JSON in a versioned schema;
2. a **component registry**: the closed set of building blocks a description
   may name, each implemented natively by every client;
3. a **renderer** per platform that walks the description and draws those
   native blocks, binding them to data the host provides.

What separates the safe versions from the dangerous ones is that the
description can only NAME things the app already has (components, data
sources, actions). It never carries code, a URL or a query.

## What we chose, and why

| Question | Choice | Why |
|---|---|---|
| Format | JSON, validated by a pydantic model (`spec.py`), `version` field | pydantic is the project's typing tool already (Q99); JSON is what both clients read natively |
| Where a tab lives | a ROW in the user's `calendar.db` (`custom_tabs`) | it replicates to the backup and reaches the phone like every other row; nothing about a user's tab reaches the repo (Gil, 2026-11-30) |
| A tab's own records | one generic table, `tab_rows` (`tab`, a text id, JSON `data`, `position`) | a reading log, a packing list, a habit tracker need no new table and no migration; text ids never collide between machines |
| Components | a fixed whitelist: `heading`, `text`, `list`, `form`, `button`, `stat` | start minimal (T9c); each one needs a PyQt and a SwiftUI implementation |
| Data a block reads | a source NAMED from a whitelist: `rows` (this tab's own), `todos`, `events_today`, `counters` | no arbitrary endpoints; a source is code we review once |
| What a block can do | an action NAMED from a whitelist: `rows.add`, `rows.update`, `rows.delete`, `todo.create`, `todo.toggle` | no destructive verbs beyond a tab's own rows; no URLs |
| A field | `{key, label, type: text·number·date·bool·choice, choices?}` | a `rows` record is checked against its tab's fields on the way in |
| An invalid description | skipped and logged, listed with its reason; the app keeps working | replaces "whatever does not compile is wrong" (T9d) |
| Built-in tabs | first: stay as they are; END STATE: rebuilt as descriptions shipped with the app (see below) | the phone must draw its tab bar on a train (features/base.py), so theirs are bundled |
| Custom tabs offline | each device caches the description and its rows | the same offline rule, for data instead of code |
| Editing | desktop editor (T9e); the phone only renders | the plan |
| AI generation | later (T9f), through `model_protocol`, schema-constrained, validated like any description | the plan |

## Public machinery, private tabs (Gil, 2026-12-01)

Every tab built with the playground is the user's own: its description is a
row in their calendar file and never enters this repository, and neither do
its records. The repository ships only the MACHINERY: the schema, the blocks,
the sources and actions, the renderers and the editor. Tests and examples use
invented tabs.

So the block list grows by what the planned tabs need, each block generic and
reviewed once, none of them naming a tab:

| Block or source | For a tab that … |
|---|---|
| `text_pair`: two columns of text with a moving pointer | reads a text alongside a translation, one section a day |
| `day_marks`: a done / not-done mark per day, like a training log | keeps a daily habit and shows its streak and gaps |
| `table` grouped by a field, with `chart` | sums and compares numbers by category |
| `date_picker`, an ordered `list` editor, a `preview` | builds something, previews it, then applies it |
| `prompt_input`, `image_grid`, `card_stack`, `permission_gate` | searches the user's own photos (a native, permission-gated capability) |

A source that reads something outside the calendar file (a folder the user
picked, the photo library) is a declared capability with its own consent, as
T9h describes, never a path in a description.

## The end state: every tab is a description (Gil, 2026-12-01)

*"In the end you need to rebuild all tabs, plus the additional ones."* The
built-in tabs (Calendar, Tasks, Coursework, Workout, Timer, Teach, Account,
Jude, Flashcards, Ranker) are rebuilt as descriptions too, and their
hand-built screens on both platforms retire as each one is matched. Two kinds
of description, one renderer:

- **Built-in tabs: shipped with the app.** Their descriptions are files in
  this repository (they ARE the app) and are bundled with each client, so the
  phone still draws its whole tab bar on a train; only their on/off switch
  travels, as today.
- **The user's own tabs: rows in their calendar file**, never committed.

That moves the block list well past the first six: a calendar (day / week /
month / agenda), a running timer, a counter, a study card, a ranked table and
the like become generic, reviewed blocks, and each built-in's actions become
named actions over the routes it already has. A built-in tab is retired only
when its description matches the old screen on both platforms, measured
(features, tests passing against the new one) and with the code it removes
counted in CODE_SIZE.md: shrinking the code is the point.

## Built in this order

- **a. this record**, with the schema, the storage and the routes underneath it
  (`spec.py`, `db/playground.py`, `routes.py`), so the next parts have
  something real to render.
- **b/c.** the PyQt renderer, then the SwiftUI one, for the six blocks.
- **d.** already true at the API (invalid → skipped with a reason); the
  renderers add "a block they do not know is skipped, not a crash".
- **e.** the desktop editor: a tree, a properties panel, a live preview, the JSON.
- **f.** AI-assisted generation.
- **g.** proof: rebuild Flashcards-lite and one other tab from descriptions,
  with neutral sample data, and measure the code it saves (CODE_SIZE.md).

## Deletes in descriptions (Gil, 2026-12-02: "Yes fix gaps")

Gil approved deletes in descriptions so the built-in tabs can match their old
screens. Each is a NAMED action per app source (`spec.DELETE_ACTIONS`:
`todo.delete`, `event.delete`, `timer.delete`, ...) over a route the tab
already had, one item at a time, and always behind a question on both
platforms: "Delete <the item's title>?", what goes with it said after, No by
default. A bulk delete (clear the completed ones) is its own action and its
question states the count; a description cannot delete anything else.

## Not done here, on purpose

No code in a description, ever: no expressions, no templates that run, no
URLs. A block that needs logic the whitelist lacks gets a new reviewed
component or source, never a way to say it inline.
