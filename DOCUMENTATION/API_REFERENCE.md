# API reference

Generated from `assistant/api/server.py` and each integration's and feature's `routes.py` by `python -m scripts.gen_api_reference` — do not edit by hand.
All endpoints are served by the Mac at `http://<tailscale-ip>:8080`; the iOS app is the only client. Path parameters use Flask syntax (`<int:id>`).

## /health

| Method | Path | What it does |
|---|---|---|
| `GET` | `/health` |  |

## /heartbeat

| Method | Path | What it does |
|---|---|---|
| `POST` | `/heartbeat` | A device (the phone, another client) reports it is alive and |

## /voice

| Method | Path | What it does |
|---|---|---|
| `POST` | `/voice` | Accept a multipart audio file, transcribe via Whisper, then execute. |
| `POST` | `/voice/confirm` | Answer a confirm_create proposal: {"confirm_token", "accept": bool}. |
| `POST` | `/voice/stream` | Same as POST /voice but streams the thinking trace live as NDJSON. |
| `POST` | `/voice/text` | Accept a JSON transcript and execute directly (skips STT). |
| `POST` | `/voice/transcribe` | Audio in, words out. No parsing, no execution, nothing created. |
| `GET` | `/voice/verify/<token>` | Poll for background LLM verification of a rule-path voice command. |

## /devices

| Method | Path | What it does |
|---|---|---|
| `GET` | `/devices` | What has enrolled, when it last spoke, and whether it is revoked — |
| `POST` | `/devices/<device_id>/rename` | Rename one enrolled device — the name every surface shows for what |
| `POST` | `/devices/<device_id>/revoke` | Retire one device. It keeps working as an ISOLATED stream rather |
| `POST` | `/devices/enroll` | Issue this client a device id and a token. Called once, on first run. |
| `POST` | `/devices/pair` | Enrol a device that shows a live one-time code. |

## /lexicon

| Method | Path | What it does |
|---|---|---|
| `GET` | `/lexicon` | Every editable word list: what the code ships, and what Gil added. |
| `POST` | `/lexicon/<name>` | Add one of your own words to a list. Additive only — a built-in can |
| `DELETE` | `/lexicon/<name>/<path:word>` | Remove one of YOUR words. A built-in is not removable by design. |

## /vocab

| Method | Path | What it does |
|---|---|---|
| `GET` | `/vocab` |  |
| `POST` | `/vocab` |  |
| `DELETE` | `/vocab/<path:word>` |  |
| `PATCH` | `/vocab/<path:word>` | Edit a word the settings screens are showing. |
| `POST` | `/vocab/alias` | Teach a correction: {"wrong": "Kyira", "right": "Kyra"}. |
| `POST` | `/vocab/bulk` | Add many words at once: {"words": ["Kyra", ...]} |
| `POST` | `/vocab/import` | Mine vocabulary candidates. Body: {"text": "..."} (WhatsApp export / notes) |
| `GET` | `/vocab/onboarding` |  |
| `POST` | `/vocab/onboarding` | {"answers": {"people": ["Kyra"], ...}, "presets": ["tefillah"], "done": true} |
| `PATCH` | `/vocab/settings` |  |

## /changes

| Method | Path | What it does |
|---|---|---|
| `GET` | `/changes` | A cheap "has anything changed?" token for the phone to poll. |

## /tips

| Method | Path | What it does |
|---|---|---|
| `GET` | `/tips` | The "How to Talk to Me" tips and the reply hints — one copy for every client. |

## /pending

| Method | Path | What it does |
|---|---|---|
| `GET` | `/pending` |  |
| `DELETE` | `/pending/<int:pending_id>` |  |
| `POST` | `/pending/<int:pending_id>/retry` |  |

## /memory

| Method | Path | What it does |
|---|---|---|
| `GET` | `/memory` |  |
| `DELETE` | `/memory/<int:example_id>` |  |
| `POST` | `/memory/<int:example_id>/feedback` | {"feedback": "approved"\|"corrected"\|"rejected", "correction": [...]?, "notes": "..."} |
| `GET` | `/memory/unreviewed` | Commands with no feedback yet, each with every row it touched |
| `POST` | `/memory/unreviewed/skip` | Dismiss the whole review backlog (e.g. stale seeded history). |

## /observance

| Method | Path | What it does |
|---|---|---|
| `GET` | `/observance` | Training availability per day: what is blocked, and which windows remain. |
| `GET` | `/observance/days` | Each day's "keep engine events off this day" switch (DEVQA Q60): |
| `PUT` | `/observance/days` | Flip one day: {"date": "YYYY-MM-DD", "kept_off": true \| false \| null}. |
| `GET` | `/observance/exceptions` | Q59's view, kept for old clients: the dates the user ALLOWED the |
| `PUT` | `/observance/exceptions` | Q59's writer, kept for old clients: {"dates": ["YYYY-MM-DD", ...]} |
| `DELETE` | `/observance/location` | Forget the reported position and go back to the configured place. |
| `GET` | `/observance/location` | Where sundown is currently computed for, and where that came from. |
| `POST` | `/observance/location` | A device reporting where it is. |
| `GET` | `/observance/overrides` | Every day the user flipped, either way, in date order — the rows of |
| `GET` | `/observance/week` | The days Settings' "This week" box shows: Sunday to Saturday of the |
| `GET` | `/observance/windows` | When Shabbat and yom tov begin and end, to the second, over a range. |

## /digest

| Method | Path | What it does |
|---|---|---|
| `GET` | `/digest` | Today's day panel: when it fires, what it says, and the rows behind it. |
| `GET` | `/digest/upcoming` | The next few days' panels in one answer, for the phone to SCHEDULE. |

## /config

| Method | Path | What it does |
|---|---|---|
| `GET` | `/config` |  |
| `PATCH` | `/config` |  |

## /calendar_sources

| Method | Path | What it does |
|---|---|---|
| `GET` | `/calendar_sources` |  |
| `POST` | `/calendar_sources` |  |
| `DELETE` | `/calendar_sources/<int:source_id>` |  |
| `PATCH` | `/calendar_sources/<int:source_id>` |  |

## /calendar_sync

| Method | Path | What it does |
|---|---|---|
| `POST` | `/calendar_sync/<provider>/disconnect` | Sign out of google\|outlook. {"keep_events": true} keeps synced events as local. |
| `GET` | `/calendar_sync/flows/<flow_id>` | A sign-in's progress: pending \| done \| error. |
| `POST` | `/calendar_sync/google/client` | Store the Google Desktop OAuth client JSON: {"client_json": "..."}. |
| `POST` | `/calendar_sync/google/complete` | Finish a phone Google sign-in: {"flow_id", "callback_url"} or {"code", "state"}. |
| `POST` | `/calendar_sync/google/mirror` | Push one plain local event to Google from now on: {"event_id"}. |
| `POST` | `/calendar_sync/google/start` | Start a Google sign-in. {"platform": "mac"\|"ios"} → auth_url (+ callback_scheme on iOS). |
| `GET` | `/calendar_sync/guide` | The in-app "how to connect" walkthroughs (`calendar_sync/guide.py`). |
| `POST` | `/calendar_sync/outlook/start` | Start an Outlook device-code sign-in → user_code + verification_uri. |
| `PUT` | `/calendar_sync/setup` | Save client ids to config.yaml: {"outlook_client_id", "google_ios_client_id"}. |
| `GET` | `/calendar_sync/status` | Everything Settings shows: providers, accounts, last sync, errors, ICS links. |
| `POST` | `/calendar_sync/sync` | Sync every connected calendar now. {"wait": true} blocks and returns the results. |

## /gpu

| Method | Path | What it does |
|---|---|---|
| `GET` | `/gpu` |  |
| `PUT` | `/gpu` |  |

## /jude

| Method | Path | What it does |
|---|---|---|
| `POST` | `/jude/chat` | Ask Jude a question; stream the answer back as NDJSON. |
| `GET` | `/jude/chats` | Past conversations, newest first: ours, then any only Jude has. |
| `DELETE` | `/jude/chats/<chat_id>` | Forget one conversation — here for good, and in Jude when it is up. |
| `POST` | `/jude/chats/<chat_id>/answer` | An answer the PHONE wrote (from sources the Mac found), so it is kept too. |
| `GET` | `/jude/chats/<chat_id>/history` | Every message in one conversation — ours, adopting Jude's copy first. |
| `PUT` | `/jude/chats/<chat_id>/topic` | Confirm a topic pivot. |
| `GET` | `/jude/status` | Never an error — a client draws whatever this says. |
| `GET` | `/jude/sync` | What the phone's copy of History needs to catch up, in one call. |

## /magic

| Method | Path | What it does |
|---|---|---|
| `POST` | `/magic/suggest-words` |  |

## /servers

| Method | Path | What it does |
|---|---|---|
| `GET` | `/servers` |  |
| `GET` | `/servers/found` |  |
| `POST` | `/servers/helpers` |  |
| `DELETE` | `/servers/helpers/<hid>` |  |
| `GET` | `/servers/logs` |  |
| `PUT` | `/servers/order` |  |

## /occasions

| Method | Path | What it does |
|---|---|---|
| `GET` | `/occasions` |  |
| `POST` | `/occasions` |  |
| `DELETE` | `/occasions/<oid>` |  |
| `PATCH` | `/occasions/<oid>` |  |
| `GET` | `/occasions/range` |  |

## /offline

| Method | Path | What it does |
|---|---|---|
| `GET` | `/offline/agreement` | How often the phone's offline reading matched the Mac's, from the log. |
| `GET` | `/offline/pending/<int:pending_id>` | Has the Mac run a command it queued? The phone keeps its provisional |
| `GET` | `/offline/reader` | What the phone's on-device model is told. Cached by the phone. |

## /pair

| Method | Path | What it does |
|---|---|---|
| `POST` | `/pair/start` | A fresh one-time code and the link a QR code shows. |

## /photos

| Method | Path | What it does |
|---|---|---|
| `GET` | `/photos` |  |
| `GET` | `/photos/face/<face_id>` |  |
| `GET` | `/photos/faces` |  |
| `POST` | `/photos/faces` | Look inside the photos: their faces, and their object vectors (objects.py). |
| `GET` | `/photos/full/<photo_id>` | A photo to look at and share: up to 2048 px a side, upright, as JPEG, |
| `DELETE` | `/photos/index` |  |
| `GET` | `/photos/index` |  |
| `POST` | `/photos/index` |  |
| `GET` | `/photos/people` |  |
| `DELETE` | `/photos/people/<person_id>` |  |
| `POST` | `/photos/phone/items` |  |
| `POST` | `/photos/search` |  |
| `POST` | `/photos/search/face` | The photos with the face in the picture sent, in the folders and span |
| `GET` | `/photos/search/jobs/<job_id>` | A picture search's steps so far, and at the end its answer (`result`, `status`). |
| `POST` | `/photos/search/object` | The photos with the object circled in the picture sent. Read in memory and |
| `PATCH` | `/photos/settings` |  |
| `POST` | `/photos/sources` |  |
| `DELETE` | `/photos/sources/<source_id>` |  |
| `GET` | `/photos/thumb/<photo_id>` |  |
| `GET` | `/photos/who` |  |
| `POST` | `/photos/who` |  |

## /plans

| Method | Path | What it does |
|---|---|---|
| `GET` | `/plans` |  |
| `POST` | `/plans` |  |
| `DELETE` | `/plans/<pid>` |  |
| `GET` | `/plans/<pid>` |  |
| `PUT` | `/plans/<pid>` |  |
| `POST` | `/plans/<pid>/apply` |  |
| `POST` | `/plans/<pid>/preview` |  |
| `GET` | `/plans/applications` |  |
| `DELETE` | `/plans/applications/<aid>` |  |
| `POST` | `/plans/capture` |  |

## /library

| Method | Path | What it does |
|---|---|---|
| `GET` | `/library` | Search the texts folder by name (and the folders a work sits in): |
| `GET` | `/library/<lang>/<path:work>` | One work's text in one language, found by name (never a path), for |
| `GET` | `/library/browse` | One level of the texts folder: its folders, each with its Hebrew |

## /tabs

| Method | Path | What it does |
|---|---|---|
| `GET` | `/tabs` | Every tab of the person's, each with `visible`: a hidden tab is |
| `DELETE` | `/tabs/<name>` |  |
| `GET` | `/tabs/<name>` |  |
| `PUT` | `/tabs/<name>` |  |
| `POST` | `/tabs/<name>/blocks/<block_id>/query` |  |
| `GET` | `/tabs/<name>/reading/<block_id>` | A daily reading's plan, for the screen that builds it: its parts in |
| `POST` | `/tabs/<name>/reading/<block_id>` | Save a daily reading's plan from the screen: `parts`, the books in |
| `GET` | `/tabs/<name>/reading/<block_id>/sections` | One book's sections as this reading names them, for a part's From and To. |
| `GET` | `/tabs/<name>/rows` |  |
| `POST` | `/tabs/<name>/rows` |  |
| `DELETE` | `/tabs/<name>/rows/<row_id>` |  |
| `PATCH` | `/tabs/<name>/rows/<row_id>` |  |
| `GET` | `/tabs/<name>/view` |  |
| `PATCH` | `/tabs/<name>/visible` | Show or hide one of the person's tabs, in the same `features:` map |
| `POST` | `/tabs/preview` |  |

## /sync

| Method | Path | What it does |
|---|---|---|
| `GET` | `/sync/bootstrap` | Everything a client needs to draw itself, in ONE round trip. |
| `GET` | `/sync/pull` |  |
| `POST` | `/sync/push` |  |
| `GET` | `/sync/replicas` |  |
| `GET` | `/sync/status` | What a phone asks before standing a replica in for its hub, and before |

## /upload

| Method | Path | What it does |
|---|---|---|
| `POST` | `/upload` |  |
| `POST` | `/upload/draft` | Draft with AI (T24): `{text}` -> `{json, problems, ignored, warnings, |
| `GET` | `/upload/format` | The format, word for word, for the phone's "Copy format" button. |

## /auth

| Method | Path | What it does |
|---|---|---|
| `POST` | `/auth/login` |  |
| `POST` | `/auth/logout` |  |
| `DELETE` | `/auth/me` | A person removes their OWN account (App Store 5.1.1(v): whoever can |
| `GET` | `/auth/me` |  |
| `POST` | `/auth/password` |  |

## /users

| Method | Path | What it does |
|---|---|---|
| `GET` | `/users` | Everyone's name and colour — a user needs the list to pick who to share |
| `GET` | `/users/<uid>/avatar` | Anyone who may see the people list may see their photos. Clients ask |
| `DELETE` | `/users/me/avatar` |  |
| `PUT` | `/users/me/avatar` |  |
| `PUT` | `/users/me/settings` |  |

## /shares

| Method | Path | What it does |
|---|---|---|
| `DELETE` | `/shares/<grantee>` |  |
| `PUT` | `/shares/<grantee>` |  |

## /admin

| Method | Path | What it does |
|---|---|---|
| `PUT` | `/admin/policy` | {require_login?, auto_signout_days?: null\|0 (off) \| N days, |
| `GET` | `/admin/users` |  |
| `POST` | `/admin/users` |  |
| `DELETE` | `/admin/users/<uid>` |  |
| `PATCH` | `/admin/users/<uid>` |  |
| `DELETE` | `/admin/users/<uid>/avatar` | The admin takes anyone's photo down (an unsuitable one, say). |
| `PUT` | `/admin/users/<uid>/avatar` | The admin sets anyone's photo, overriding theirs. |
| `POST` | `/admin/users/<uid>/password` |  |
| `POST` | `/admin/users/<uid>/signout` | Sign a person out everywhere — the admin's half of "only manual logout |
| `PUT` | `/admin/view/<uid>` |  |
| `PUT` | `/admin/vocab_share/<uid>` |  |

## /history

| Method | Path | What it does |
|---|---|---|
| `GET` | `/history` |  |

## /categories

| Method | Path | What it does |
|---|---|---|
| `GET` | `/categories` | Every category. A category's `default_minutes` / `chain_gap_minutes` is |
| `POST` | `/categories` | {"name": "Volunteering", "color": "#…", "alt": "#…", "keywords": [...], "add_keywords": [...], |
| `DELETE` | `/categories/<path:name>` |  |
| `POST` | `/categories/classify` |  |
| `POST` | `/categories/recolor` | Apply categories/colours to existing events. ?force=1 re-does everything. |
| `GET` | `/categories/rules` | The event-category classifier as data, so a client can run it offline. |

## /event_defaults

| Method | Path | What it does |
|---|---|---|
| `GET` | `/event_defaults` | The default length and chain gap, RESOLVED, for `?category=` or for |

## /events

| Method | Path | What it does |
|---|---|---|
| `GET` | `/events` |  |
| `POST` | `/events` | Create an event — in the viewer's calendar, or `owner_id`'s when they |
| `DELETE` | `/events/<int:event_id>` |  |
| `GET` | `/events/<int:event_id>` |  |
| `PATCH` | `/events/<int:event_id>` |  |
| `GET` | `/events/<int:event_id>.ics` | Share/export one event as an .ics file (import's symmetric half). |
| `DELETE` | `/events/<int:event_id>/series` | Delete the whole series, `?scope=future` for this one and later, |
| `GET` | `/events/<int:event_id>/series` | Every instance of the series this event belongs to, plus its rule. |
| `PATCH` | `/events/<int:event_id>/series` | Edit the SERIES through one of its instances. |
| `GET` | `/events/<int:event_id>/todo` | The to-do that is this event, or `{"todo": null}`. |
| `POST` | `/events/<int:event_id>/todo` | Also put this event on the to-do list, linked. Returns the existing |

## /versions

| Method | Path | What it does |
|---|---|---|
| `GET` | `/versions/<table>/<int:rid>` | An event's or a to-do's (`events` / `todos`) earlier versions, newest first, each |
| `POST` | `/versions/<table>/<int:rid>/back` | {version}: the item becomes what it was before that change. A deleted one comes back. |
| `POST` | `/versions/<table>/<int:rid>/keep` | The item is right as it is: its clashes are settled. |
| `GET` | `/versions/clashes` | What was changed in two places at once and nobody has settled: {clashes: [{tbl, rid, title, at, by}]}. |

## /search

| Method | Path | What it does |
|---|---|---|
| `GET` | `/search` | Substring search over events and tasks for the toolbar/search UIs. |

## /holidays

| Method | Path | What it does |
|---|---|---|
| `GET` | `/holidays` |  |

## /courses

| Method | Path | What it does |
|---|---|---|
| `GET` | `/courses` |  |
| `POST` | `/courses` |  |
| `DELETE` | `/courses/<int:course_id>` |  |
| `PATCH` | `/courses/<int:course_id>` |  |
| `GET` | `/courses/<int:course_id>/assignments` |  |
| `POST` | `/courses/<int:course_id>/move` | One place up (`by` -1) or down (1) in the list: positions renumbered in order. |

## /assignments

| Method | Path | What it does |
|---|---|---|
| `GET` | `/assignments` | Return all assignments across every course. |
| `POST` | `/assignments` |  |
| `DELETE` | `/assignments/<int:asgn_id>` |  |
| `PATCH` | `/assignments/<int:asgn_id>` |  |
| `POST` | `/assignments/<int:asgn_id>/event` | Its due date on the calendar, as the old screens made it: an event at |
| `PATCH` | `/assignments/<int:asgn_id>/toggle` |  |
| `DELETE` | `/assignments/completed` |  |

## /flashcards

| Method | Path | What it does |
|---|---|---|
| `GET` | `/flashcards` |  |
| `DELETE` | `/flashcards/cards/<int:card_id>` |  |
| `PATCH` | `/flashcards/cards/<int:card_id>` |  |
| `GET` | `/flashcards/format` |  |
| `POST` | `/flashcards/import` |  |
| `POST` | `/flashcards/inbox` |  |
| `GET` | `/flashcards/media/<int:set_id>/<path:rel>` |  |
| `POST` | `/flashcards/review` |  |
| `POST` | `/flashcards/sets` |  |
| `DELETE` | `/flashcards/sets/<int:set_id>` |  |
| `GET` | `/flashcards/sets/<int:set_id>` |  |
| `PATCH` | `/flashcards/sets/<int:set_id>` |  |
| `POST` | `/flashcards/sets/<int:set_id>/cards` |  |
| `GET` | `/flashcards/sets/<int:set_id>/export` |  |
| `POST` | `/flashcards/sets/<int:set_id>/media` |  |
| `POST` | `/flashcards/sets/<int:set_id>/reset` |  |
| `POST` | `/flashcards/study` |  |
| `POST` | `/flashcards/subjects` |  |
| `DELETE` | `/flashcards/subjects/<int:sid>` |  |
| `PATCH` | `/flashcards/subjects/<int:sid>` | Rename and/or archive: `{name}`, `{archived: true\|false}`. |

## /ranker

| Method | Path | What it does |
|---|---|---|
| `GET` | `/ranker` |  |
| `GET` | `/ranker/history` |  |
| `DELETE` | `/ranker/history/<hid>` |  |
| `GET` | `/ranker/history/<hid>` |  |
| `PATCH` | `/ranker/history/<hid>` |  |
| `PUT` | `/ranker/history/<hid>` | A past search the phone filed, sent whole. Idempotent, so it can queue. |
| `POST` | `/ranker/history/<hid>/open` |  |
| `POST` | `/ranker/new` | Start over: no table, no numbers. Saved recipes stay. |
| `POST` | `/ranker/numbers` | Read the numbers in one or more pictures and keep them as the list. |
| `PUT` | `/ranker/numbers` | The number list as edited, and (optionally) the filter switch. |
| `DELETE` | `/ranker/presets/<name>` |  |
| `PATCH` | `/ranker/presets/<name>` | Which columns a ranking's result shows ({show: [...]}: the Columns |
| `PUT` | `/ranker/presets/<name>` |  |
| `POST` | `/ranker/rank` | Rank a table by a recipe, narrowed to the picture's numbers when there are any. |
| `GET` | `/ranker/table` | The last table with every row, for the phone to rank with. |
| `PUT` | `/ranker/table` | A table the phone read (or `null`: it started a new search). Stamped |

## /todos

| Method | Path | What it does |
|---|---|---|
| `GET` | `/todos` |  |
| `POST` | `/todos` | Create a task. Idempotent on `client_token` — a repeat returns 200 + the existing id. |
| `DELETE` | `/todos/<int:todo_id>` |  |
| `PATCH` | `/todos/<int:todo_id>` |  |
| `GET` | `/todos/<int:todo_id>/attachments` |  |
| `POST` | `/todos/<int:todo_id>/attachments` | multipart field `file`; its name is cleaned, its bytes capped. |
| `DELETE` | `/todos/<int:todo_id>/attachments/<file_id>` |  |
| `GET` | `/todos/<int:todo_id>/attachments/<file_id>` | The bytes, always as a download (never rendered by a browser). |
| `POST` | `/todos/<int:todo_id>/event` | Put this to-do on the calendar as its linked event — on `date` (else its |
| `DELETE` | `/todos/<int:todo_id>/link` |  |
| `PUT` | `/todos/<int:todo_id>/link` | Link this to-do to `event_id`: from now on they are one thing (see |
| `POST` | `/todos/<int:todo_id>/move` | One place up (`by` -1) or down (1) among the open to-dos of its list. |
| `GET` | `/todos/<int:todo_id>/subtasks` |  |
| `POST` | `/todos/<int:todo_id>/subtasks` |  |
| `DELETE` | `/todos/<int:todo_id>/subtasks/<int:subtask_id>` |  |
| `PATCH` | `/todos/<int:todo_id>/subtasks/<int:subtask_id>` | Rename (`title`) or tick (`completed` true/false; `toggle` true flips it). |
| `PATCH` | `/todos/<int:todo_id>/toggle` |  |
| `DELETE` | `/todos/completed` |  |
| `GET` | `/todos/lists` |  |
| `POST` | `/todos/lists` | A person's own list: {label, dated?, surprise?}. |
| `DELETE` | `/todos/lists/<name>` | Delete a person's own list; its to-dos move to General. |
| `PATCH` | `/todos/lists/<name>` | Rename a list or change its settings (a built-in's own nature stays). |
| `POST` | `/todos/lists/<name>/move` | One place left (`by` -1) or right (1) on the Tasks switch. |
| `POST` | `/todos/lists/<name>/surprise` | Surprise me: one open to-do of the list at random (remembered, so the |
| `POST` | `/todos/reorder` |  |
| `POST` | `/todos/sync` |  |
| `DELETE` | `/todos/synced` | Take the to-dos the calendar sync made off every list (the old Tasks |

## /tags

| Method | Path | What it does |
|---|---|---|
| `GET` | `/tags` |  |
| `POST` | `/tags` |  |
| `DELETE` | `/tags/<path:name>` |  |
| `GET` | `/tags/rules` | The task-tag classifier, as data, so a client can run it offline. |
| `GET` | `/tags/suggestion` | A new-tag proposal mined from the user's untagged history, or {}. |
| `POST` | `/tags/suggestion/answer` | {"name": "...", "accept": true\|false} — yes adds the class to the |
| `POST` | `/tags/suggestions/revise` | {"name": ..., "accept": bool} changes a past verdict (un-accepting |

## /labels

| Method | Path | What it does |
|---|---|---|
| `POST` | `/labels` | {"kind": "event", "text": "...", "label": "Fitness"} — or `labels` |
| `GET` | `/labels/model/<kind>` | The learned labeller's n-gram half as data (`engine/label/export.py`), |
| `GET` | `/labels/next` | Items worth labelling, hardest-first (`label_queue`). |
| `POST` | `/labels/retrain` | Refit now. The gate still applies — a model that is not better than |

## /timers

| Method | Path | What it does |
|---|---|---|
| `GET` | `/timers` |  |
| `POST` | `/timers` |  |
| `DELETE` | `/timers/<int:tid>` |  |
| `PATCH` | `/timers/<int:tid>` |  |
| `GET` | `/timers/<int:tid>/sessions` |  |
| `POST` | `/timers/<int:tid>/sessions` | Log a session that already happened ("I forgot to start the timer"). |
| `POST` | `/timers/<int:tid>/start` | Start the clock. `start_time` optional — WHEN it started, if not now. |
| `POST` | `/timers/<int:tid>/stop` | Stop the clock. `end_time` optional — WHEN it stopped, if not now. |

## /timer_sessions

| Method | Path | What it does |
|---|---|---|
| `DELETE` | `/timer_sessions/<int:sid>` |  |
| `PATCH` | `/timer_sessions/<int:sid>` |  |
| `POST` | `/timer_sessions/<int:sid>/split` | Cut one session in two at its middle (the Mac's Split). |

## /counters

| Method | Path | What it does |
|---|---|---|
| `GET` | `/counters` |  |
| `POST` | `/counters` |  |
| `DELETE` | `/counters/<int:cid>` |  |
| `PATCH` | `/counters/<int:cid>` |  |
| `POST` | `/counters/<int:cid>/cashout` |  |
| `GET` | `/counters/<int:cid>/payouts` |  |
| `POST` | `/counters/<int:cid>/press` | One tap. `pressed_at` optional — WHEN it was tapped, if not now; |
| `GET` | `/counters/<int:cid>/presses` | Every press, newest first; or `?group=day\|week\|month` for one row per |
| `POST` | `/counters/<int:cid>/reset` | Reset the open cycle: the presses not yet paid are discarded, no payout |

## /counter_presses

| Method | Path | What it does |
|---|---|---|
| `DELETE` | `/counter_presses/<int:pid>` |  |
| `PATCH` | `/counter_presses/<int:pid>` | Change one press: when, how many (a whole number), its note. |

## /counter_payouts

| Method | Path | What it does |
|---|---|---|
| `DELETE` | `/counter_payouts/<int:pid>` |  |
| `PATCH` | `/counter_payouts/<int:pid>` | Change one payout: when it was paid, how much, its note. |

## /translate

| Method | Path | What it does |
|---|---|---|
| `GET` | `/translate/jobs` |  |
| `POST` | `/translate/jobs` |  |
| `DELETE` | `/translate/jobs/<jid>` |  |
| `GET` | `/translate/jobs/<jid>` |  |
| `PATCH` | `/translate/jobs/<jid>` |  |
| `GET` | `/translate/jobs/<jid>/page/<int:n>` |  |
| `GET` | `/translate/jobs/<jid>/parts` |  |
| `POST` | `/translate/jobs/<jid>/parts` |  |
| `GET` | `/translate/jobs/<jid>/parts/<int:part>/page/<int:n>` |  |
| `GET` | `/translate/jobs/<jid>/result` |  |
| `POST` | `/translate/jobs/<jid>/retry` | Try a failed translation again, with everything as it was. |
| `GET` | `/translate/jobs/<jid>/segments` |  |
| `PATCH` | `/translate/jobs/<jid>/segments/<int:i>` |  |
| `POST` | `/translate/jobs/<jid>/start` |  |
| `PATCH` | `/translate/jobs/<jid>/terms` |  |
| `GET` | `/translate/options` | What to choose from; `defaults` are the USUAL choices (config.yaml's |
| `GET` | `/translate/text` |  |
| `POST` | `/translate/text` | A pasted text: a background job with a lane of its own. The screen that |
| `GET` | `/translate/usual` |  |
| `PUT` | `/translate/usual` | `{fonts?, size?, signatures?, names?, src?, tgt?, out?}`: what every new |

## /workout

| Method | Path | What it does |
|---|---|---|
| `GET` | `/workout/exercises` |  |
| `POST` | `/workout/exercises` |  |
| `GET` | `/workout/plan-items` | Scheduled sessions in a date range — what the phone's day view asks for. |
| `PATCH` | `/workout/plan-items/<item_id>` |  |
| `GET` | `/workout/plans` |  |
| `DELETE` | `/workout/plans/<plan_id>` |  |
| `GET` | `/workout/plans/<plan_id>` |  |
| `GET` | `/workout/sessions` |  |
| `POST` | `/workout/sessions` |  |
| `DELETE` | `/workout/sessions/<session_id>` |  |
| `PATCH` | `/workout/sessions/<session_id>` |  |
| `PUT` | `/workout/sessions/<session_id>/rows` | A logged workout as the described tab edits it: its times, notes and |
| `GET` | `/workout/templates` |  |
| `POST` | `/workout/templates` |  |
| `DELETE` | `/workout/templates/<template_id>` |  |
| `PATCH` | `/workout/templates/<template_id>` |  |
| `PATCH` | `/workout/templates/<template_id>/approve` |  |
| `PUT` | `/workout/templates/<template_id>/rows` | A routine as the described tab edits it: {name, rests, sets: [row]}, |
| `POST` | `/workout/templates/rows` | A routine as the described tab edits it: {name, rests, sets: [row]}, |

## /auto_update

| Method | Path | What it does |
|---|---|---|
| `GET` | `/auto_update` |  |
| `PATCH` | `/auto_update` |  |
| `POST` | `/auto_update/run` |  |

## /backups

| Method | Path | What it does |
|---|---|---|
| `POST` | `/backups/restore` | {name}: this user's stores as they were in that copy (`backup.restore`). |

## /autoreload

| Method | Path | What it does |
|---|---|---|
| `GET` | `/autoreload` |  |
| `PATCH` | `/autoreload` |  |
| `POST` | `/autoreload/now` |  |
