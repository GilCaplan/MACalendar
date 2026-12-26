- **2026-12-26 — Q105 (JEWISH FEATURES: ONE SWITCH FOR ALL OF IT)**, Gil: *"well not
  mostly anything including animations, shabbat times, macjude etc"* and *"fix it to
  Jewish features instead of jewish calendar"*. Extends Q86. Off means nothing Jewish
  anywhere in the app, whatever a part's own line says; on, each part keeps its own
  control. The switch is the whole system's, shared by the hub and the phone; how the
  calendar is drawn on the phone stays the phone's own while it is on. Hebrew as a
  language (Translate, a Hebrew title) is not part of it.

- **2026-12-24 — Q104 (RANKER, WORKOUT AND FLASHCARDS AS PLAYGROUND TABS)**, Gil:
  *"For 3 you decide"*. Decided: the phone keeps its own Ranker and Workout screens
  (they work with no Mac); Ranker ranks when you press Save, not at every edit; the
  Mac reads the hub's Ranker store like every other tab; task rows are neutral, with
  colour only for overdue and today (this replaces the 12-05 accent rows); Timer keeps
  Start / Stop and its icons, the rest under ⋯. Flashcards is rebuilt with the design's
  defaults: forgiving typed answers that you can overrule, all three study modes, sets
  ticked to study, occlusion boxes edited on the computer, the phone holding the next
  three days' cards. Any of these is his to change.
- **2026-12-24 — Q103 (ALL-DAY EVENTS, AND A SWITCH REMOVED)**, Gil: *"first all
  day should display all day as is. If there is more than one full day chip in a
  day the second one put as a chip towards the top but still in the normal
  calendar (not where shared calendars are)"*. So in Day and Week, on the
  desktop and the phone, a day's first all-day event of your own (the one made
  first) is a full block; each further one is a chip on the grid under that
  block's name. The strip above the hours stays for shared and linked calendars.
  Also removed: `notifications.shared_with_mine` ("Show shared events with
  mine"), a misreading of an earlier request that moved shared events only in
  notifications. `events.on_hours`, per event, is what he had asked for.

- **2026-12-24 — Q102 (THE DESKTOP UI CRITIQUE)**, Gil ruled on 22 findings of
  a review of the desktop app: 20 "do it", and NO to two — the Settings dialog
  keeps its look (#14), and the tabs keep MAC in front of their names (#18).
  What it changed in standing designs:
  1. **Overlaps** (amends Q67.1's follow-up, the small even indent): events go
     side by side by themselves when three or more overlap at once, or when a
     covered one would have nowhere to show its name (a Hebrew name, at the
     right of its line, was all under the next card). A long event with others
     on it keeps its width. The four choices in Settings stand.
  2. **Show hours** starts at 7 AM to midnight on a new computer, as on the
     phone; a computer that has chosen its own keeps them.
  3. **A Hebrew title turns its whole row** (Agenda, the Day side, chips), not
     its words alone.
  4. Below 1100 px the sidebar folds to icons; the calendar's own controls show
     on the calendar only.

- **2026-12-06 — Q101 (A LIST NAMED BY VOICE IS WHERE THE TO-DO GOES;
  NOTHING ELSE CHANGES Q95)**, Gil, after Ideas and lists of one's own
  shipped: *"have the voice engine extend to tabs and new tabs, see if there
  is an automatic way to handle it, or perhaps better it's just on the two
  general and today default ones"*. Both: when the words NAME a list ("add
  pottery to my ideas", "put Dune on my reading list", "move X to my ideas
  list", "what's on my reading list"), that list — any list the person has,
  read from their calendar, so a new one works at once with no code; when
  no list is named, Q95 stands (Today when said or due today, else General).
  A list is named only with list words: "<label> list" after to / on / in /
  into / onto / under, or "my <label>" ending the ask — never the bare word,
  so "go to the movies" with a Movies list is still going to the movies.
  Today and General keep their own rule unless renamed. `rule_parser.
  named_list` / `todo_list_for`, applied on both tracks by
  `decompose_validate`'s `_rule_todo_list_by_day`, which also takes the list
  words off the title. The phone's offline reader does not follow yet (it
  files to Today or General; the Mac's reading replaces it, Q87).

- **2026-11-29 — Q98 (A SERIES EDIT OR DELETE PICKS ITS OWN RANGE)**, Gil,
  asked whether renaming a series "from this one" should also rename past
  occurrences (it did): *"series should be able to decide regarding all of
  it, just current event, current going back until date x, or current going
  forward until date Y and make edits according to that configuration"*. So
  an edit or a delete made through one occurrence takes a SCOPE: the whole
  series, just this occurrence, this one back to a date X, or this one
  forward to a date Y — one rule, the occurrences whose dates fall in
  [from, to]. What changes the series' SHAPE (its cadence, its end date) is
  whole-series only, because it regenerates the occurrences. Settles TASKS 71's
  "this and previous" (FEATURES.md "Recurring series" had kept past instances
  as a record; that is now one of the scopes, chosen, not the only answer).
- **2026-10-25 — Q96 (THE MAC STANDS IN WHILE THE PC IS AWAY)**, Gil, asked
  whether the Mac is the backup when the PC is off (it was not: the phone
  had one address, and with the PC away it worked from its own copy until the
  PC returned): *"yes when pc is off mac is fine to do"*. Revises Q94's "the
  phone talks to the hub": the phone keeps a BACKUP address — typed in
  Settings ▸ Your Mac, or learned from the PC (`GET /sync/replicas`; the Mac
  sends its addresses with every pull) — and when the PC does not answer it
  switches to the Mac, which reads commands (Q87's check behind the phone)
  and takes the calendar's writes, then passes them on through its sync.
  Three rules, all on the phone (`APIClient`, "The backup server"): only a
  real copy stands in (`/sync/status`: a replica that has synced at least
  once); only what replication carries is sent there (`backupServes`, an
  allow-list: events, to-dos, timers, counters, coursework, workouts, the
  voice routes — flashcards, Ranker, vocabulary, Jude and the user registry
  wait on the phone, because a write to them on the Mac would never reach the
  PC); and it hands back only when the PC answers AND the Mac reports nothing
  left to send, so the PC already holds every row the phone made through the
  Mac. The Mac serves the default user only — the one calendar replication
  carries — so a phone signed in as anyone else does not switch, and no
  sign-in is sent there (the Mac would answer a PC session "login required",
  which signs the phone out). Not covered: a split where the PC is up but
  this phone cannot reach it while another device writes to it — two rows
  can then take one id, the Mac renumbers its own on reconnect, and the
  phone's copy of the old id is stale until its next refresh.

- **2026-10-25 — Q95 (A TO-DO THE ASSISTANT MAKES IS GENERAL UNLESS IT IS
  FOR TODAY)**, Gil: *"when todo tasks are made with assistant, they should
  always be "general" unless explicilty said for today or tied to a task which
  is today."* Today was the default on every reader — the rule parser, the
  model's schema ("Default: 'today'") — and the resolver's date floor stamped
  an undated to-do due TODAY on both tracks, so "renew the passport" landed on
  Today with a due date nobody said. Now `rule_parser.todo_list_for` decides
  and `decompose_validate`'s `_rule_todo_list_by_day` applies it on both
  tracks: Today when the words say today / tonight / this morning, afternoon
  or evening, or the due day is today or past; a later due day is General and
  keeps its day; "general", "someday", "backlog" are General; no day said is
  General with NO due date (the floor is dropped). A new list stays Q33's.
  To-dos made by hand go to Today (`todo.default_list` was read by nothing,
  removed 2026-12-24); a to-do filed for an event
  keeps the event's day. The phone's offline reader follows (`LocalEngine`:
  Today only for a day said that is today or past) — its "tonight" with no
  day still reads General there, unmeasured.

- **2026-10-22 — Q94 (THE PC IS THE HUB; THE MAC KEEPS A SYNCED COPY)**,
  Gil, after the phone and the Mac disagreed on a counter: *"the main server
  is on the pc now"*, *"all devices should be synchronized... local back up in
  each, then sync when possible at reasonable pace or after something is
  updated a request is sent"*. Chosen from three (Mac stays the hub; the Mac
  window talks to the PC with no copy of its own; **the PC is the hub and the
  Mac syncs**): the third. The phone already kept a copy and queued; the Mac
  window wrote its own file and nothing carried it anywhere. Built as
  `assistant/sync/` — triggers log every write, the Mac pushes within a
  second and pulls every few seconds, a renumbered id follows its children —
  with `sync.hub` in the Mac's config. Asked what to do with the two copies
  already apart: **send the Mac's extras to the PC** (`python -m
  assistant.sync reconcile`), rows changed on both keep the PC's. First
  version syncs `calendar.db` for the default user only.

- **2026-10-19 — Q93 (JUDE IS A TAB ON THE PHONE, ITS OWN APP ON THE MAC)**,
  Gil: *"Why doesnt ios app show jude as option on the ios its a tab (code
  exists) and on macos its two seperate apps"*. Two causes: the phone's tab
  shipped off, and tab visibility is ONE map the phone adopts from the Mac —
  where `features.jude` is the Mac's own sidebar row, off because Jude runs
  as a separate app there. Now the phone's Jude switch is per-device
  (`Feature.perDevice`: never adopted from `GET /features`, never pushed) and
  on by default with a Mac paired; a value adopted before is dropped once.
  Every other tab stays one shared switch. Same change: Ranker no longer
  hides on a phone with no Mac — it ranks on the phone (Q90).
  Then, with a screenshot of a Tabs page listing four tabs: *"it doesnt
  even give jude as an option in the first place"* — the phone was on "This
  phone only", where tabs that need a Mac were dropped from Settings without
  a word. They now show there greyed, with "Needs your Mac — Settings ▸ How
  it runs ▸ Mac + phone."

- **2026-10-12 — Q92 (RANKER KEEPS PAST SEARCHES; REAL DATA STAYS OFF GITHUB)**,
  Gil: *"My real data … shouldn't be uploaded to GitHub, but you can upload it
  to the phone app. That should be there. And should make it easy to archive,
  delete history."* Asked which history, he chose both: **Ranker keeps past
  searches** (open / archive / delete on the phone and the Mac, synced, a
  delete final on both) and **scrub GitHub's history** of the real export.
  The test fixture became invented numbers in the same shape
  (`kingdoms_synthetic.html`); the rewrite of history needs a force-push from
  the Mac and GitHub Support for PR refs — STATUS "Waiting on Gil's Mac" has
  the commands.

- **2026-10-12 — Q91 (FLASHCARDS: ENGLISH BESIDE THE HEBREW)**, Gil, on a
  Hebrew card mid-review: *"an additional english explanation to the hebrew,
  for the input side of the prompt card … it can be minimized and optional
  to see the English, but in the answer, just have them below the Hebrew
  answer … you're gonna have to translate for the card"*. A card's English
  is `en`, mirroring its fields (FORMAT.md), outside its identity so progress
  is kept. Question side: folded "English" toggle, remembered per device.
  Answer side: the English right under the answer and the explanation.
  Translation is done once per set and stored, never at study time (the
  assistant stays offline): `scripts/flashcards_english.py` exports the cards
  lacking it and re-imports the translated file through the inbox.
  Same day: *"add a copy option to the both text … at the bottom right"* —
  a copy button under the question and the answer, phone and Mac. And
  *"make sure … private info such as flashcard content or images from
  ranker tab are not uploaded to github"*: `.gitignore` now also refuses
  Ranker inputs (screenshots, `IMG_*`, `.heic`, tables at the repo root,
  `ranker.json`), pinned by `test_no_personal_data_leaked.py`.
- **2026-10-12 — Q90 (RANKER RANKS ON THE PHONE; THE MAC ONLY SYNCS)**, Gil,
  on a Ranker tab that said "Ranking runs on your Mac — it isn't reachable
  right now": *"Ranking shouldnt be dependent on the os server… just sync
  otherwise should work on phone according to original specs i gave"* — the
  same rule as Q87, for a tab. The phone reads the table (`.html` / CSV /
  TSV / JSON), reads the screenshot's numbers with Apple Vision and ranks,
  all by itself (`Features/Ranker/RankerEngine.swift`, a port of `table.py`,
  `rank.py` and `ocr.py`), and keeps its state in `RankerStore`. The Mac is
  where the recipes, the number list, the filter switch and the last table
  are kept in step with the Mac panel: every write is a queued overwrite, and
  a table carries `table_at` so the newer table wins and a late replay
  changes nothing. No Ranker call is `NOT_QUEUEABLE` any more.
  `tests/unit/test_ranker_phone.py` pins the rules the two copies share.

- **2026-10-10 — Q89 (EACH SCREEN'S LOOK IS ITS OWN; THE ASSISTANT IS SHARED)**,
  Gil: *"it's separate and independent between the Mac and the iOS, right?
  Like the only configurations relevant for that device is on that device …
  In general, also for other things … If not, fix."* It was not: Q-era
  2026-09-18 (*"everything should be synchronized"*) had made the phone push
  and adopt the THEME, the ACCENT colour and how the HEBREW CALENDAR is drawn.
  Asked which to separate, he chose **theme & accent** and **Hebrew calendar
  display** (Hebrew dates, holiday markers, Shabbat lines) — per device now.
  **Still shared, by his answer:** spoken replies (`tts.mute`) and completed
  tasks (`todo.show_completed`); and everything that changes what the
  ASSISTANT does — event length / chain gap, series ends, the kept-off days
  (`observance.enabled`) and which yom tov days they are (`israel_holidays`),
  title emoji, occasions. Already per device, unchanged: the mic's listening
  style (phone `micVisual`, Mac `ui.mic_visual`), font sizes, layout, fold
  state, the server address. `tests/unit/test_ios_device_settings.py` pins
  both halves.

- **2026-10-09 — Q88 (A COMMAND IS READ AS OF WHEN IT WAS SAID)**, Gil, after
  two commands typed on Thursday sat in the phone's queue and were read on
  Friday ("date tomorrow at 10:30" landed on Saturday): *"well it should be
  timestamped"*, *"the now should be a variable and used by the timestamp of
  the command not hardcoded"*. Everything that READS a command asks
  `assistant/clock.py` (`now()`, `today()`), never the wall clock; a route
  given `said_at` (epoch seconds — the phone sends its queued command's
  `recordedAt`) reads it as of then, and the Mac's own retry queue reads a
  parked command as of its row's moment. Bookkeeping stamps stay real. A
  moment in the future or over 60 days old is not believed.

- **2026-10-09 — Q87 (PHONE FIRST, MAC BEHIND)**, Gil: *"when i use prompts
  on the ios app it defers to the computer but the iphone i have has a small
  foundational model so it should run that version of the engine and work,
  then also on the mac when ready just to double check and correct if
  needed. not completely defer and not commit objects."*, and then *"i
  don't want it to wait on mac that defeats the purpose"*. Revises Q66/Q85's
  "a paired phone never reads": **with the Mac reachable, the phone reads
  and DOES every command first** — its rules (`LocalEngine`), else Apple's
  model — and answers at once, as with no Mac. Its writes touch ONLY its own
  copy (`PhonePreview`: never sent, never queued), so nothing is done twice.
  The command goes to the Mac in the background, carrying the phone's
  reading as `offline_reading` (`live: true`); the Mac's answer and the
  refresh after it replace what the phone did, and the phone says so when
  the Mac read it differently ("Your Mac read it differently"). When the
  phone reads nothing, it waits for the Mac as before. On by default;
  Settings ▸ How it runs ▸ "Read on this phone first" turns it off.
  `assistant/offline/PROTOCOL.md` §"Phone first".

- **2026-10-02 — Q86 (FINISHING: A PLACE STAYS IN THE TITLE; THE JEWISH
  CALENDAR IS OFF FOR A NEW INSTALL)**, Gil, closing the project's loose
  ends: *"Spoken place, yes, I think it should be in the title"* — so
  "picnic at the cafe on the corner" keeps the place in the title (as the
  FastRule size tiers' gold already does), beside any location slot; gold that
  drops it is relabelled. *"you can have the whole Jewish thing off by default
  and then user can put it on if they want"* — a NEW install (the Mac's
  `config.example.yaml`, the phone's first-launch screen) starts with Hebrew
  dates, holidays, Shabbat lines, the Shabbat / yom tov rule, the weekly
  extras and the Jewish title icons all off; one "Jewish calendar" switch in
  Settings (Mac and phone) turns them on together. Existing installs keep what
  they have. Also decided: the two engine bugs are not worth a cycle while
  engine work is paused — TASKS 27 (a junk title) was a contained fix and is
  done; TASKS 26 ("X is now at <time>" as a move) needs the update filler to
  learn a new grammar, with a destructive failure mode, and waits.

- **2026-10-02 — Q85 (THE PHONE WORKS WITH NO MAC)**, Gil: *"if i wanted to
  publish the app on the appstore is it ready? can also be used completely
  offline without a server?"*, then *"improve so the app can work alone if no
  server connected, with the audio engine features etc... and so it could
  potentially be published to the appstore (ignore the program that is a
  decision for me...)"*. Decided here: **two modes.** Paired, Q66 stands
  unchanged (the phone reads offline commands provisionally; the Mac re-reads
  and wins). **"This phone only"**, the phone IS the reader: a deterministic
  Swift engine (`MACalendar-iOS/Engine/LocalEngine.swift`) carrying the Mac's
  rulings, with Apple's on-device model only for what the rules cannot read;
  its writes are real, queued for a Mac that may come later (the queue is the
  upload, compacted). It is a second reader by design, so it is held to the
  same gold as the Mac's fast path (`scripts/phone_engine_board.py`) and to
  the Mac's lexicon and calendar by parity tests. The Jewish calendar and
  Shabbat times are ported (pyluach, astral), not approximated. Account
  deletion added for App Store 5.1.1(v). Left for Gil: the developer program,
  the listing, the policy URL (`DOCUMENTATION/APP_STORE.md`).

- **2026-10-01 — Q84 (NO EMOJI: DRAWN ICONS, AND Q83's 51 REVERSED)**, Gil:
  *"change emojis to custom designed graphics"*, then *"all emojis, i dont
  want emojis, rather custom made graphics, i think we have on this computer,
  so find that library can maek more of our own"*. So: every picture on every
  surface is a GraphicsLibrary drawing (`../GraphicsLibrary`, 121 new ones
  drawn into it for this), copied in by `scripts/sync_icons.py`; typographic
  marks (✓ ✕ ⌘ ▾ ★ ⚑ ☑) stay text, and log lines and notification text — which
  cannot draw — lose their emoji. **Q83's 51 call is reversed:** a picture can
  no longer live in the stored title, so the title stays words and the views
  DRAW the icons (`label/title_icons`; the API serves `icons` per row). The
  cost Q83 avoided — every view on two platforms — was paid once in
  `view_prefs.title_icons` / `IconTitle`; the widgets show titles only. Gains:
  Google never receives a picture, switching a kind off reaches every row at
  once, typed and synced events get icons too. The Easter egg's emoji picks
  became drawings ("icon:name|#hex"); an emoji someone saved still plays.

- **2026-10-01 — Q83 (THE 2026-09-30 ORDER OF PLAY, ANSWERED)**, Gil: *"For 34
  to 37, I don't necessarily care about specific customizable things that I
  can edit as the user. Because that's just to my device or set of devices
  here … at the end of the day, the GitHub is more generic. … the density
  layout, you can decide … just make sure you visually check that it looks
  good and the overlapping isn't too awkward. … you can test 38 … the MAC
  tags, just make sure it's also done locally on the iOS devices … measure
  for 42 if needed … do all the forty-four to fifty-two."* So: **34, 35, 37
  closed as user settings** (require sign-in, the demo user and event 2103,
  Show hours per device stay as they are — the person changes them; the repo
  ships the generic default). **36, decided:** compact density reaches the
  views (Month pills, task rows, agenda rows), and a Month cell shows as many
  pills as fit at either density (rendered both ways before it shipped).
  **51, decided here and open to Gil's veto:** the emoji is STORED in the
  title at commit rather than drawn at display time — one place instead of
  every view on two platforms and the widgets; the duplicate check, the
  category and title matching read the words, so it changes nothing else;
  off by default.

- **2026-10-01 — Q82 (WORDS THAT NAME A TIME — ONE TABLE)**, Gil: *"the now
  thing could be applied to other words so perhaps make it a function that
  applies those changes wherever then we can key in a word and time, so
  midnight would be 00:00, sunrise when that is which can be calculated or
  given for each day, now is now"*; and *"have that list editable on settings,
  although only for words where the time can be hardcoded so not now or
  midnight, for those can add words to bind to the key time which would be
  one way"*. **Built in and NOT editable:** now (the present minute), midnight
  00:00, noon 12:00, and at sunrise / sunset / candle lighting / nightfall,
  computed for that day at the configured place. **Your own**, in the personal
  lexicon ("Words that name a time"): a fixed time (`lunch break = 13:30`) or
  a word bound ONE WAY to a key (`straight away = now`, `mincha = sunset-20`);
  redefining a key is refused. A computed or personal word needs "at" /
  "around" / "about" / "by" before it, so "watch the sunrise" keeps its title;
  a word bound to now / noon / midnight is said bare, like its key. A time
  word is a CLOCK, so Q26 makes it an event. `intent/time_words.py`.

- **2026-09-30 — Q81 ("NOW" IS THE PRESENT MINUTE)**, Gil: *"when I say like
  now, then you can automatically change that or replace now with the time
  that it is currently … in a very deterministic manner … as long as that now
  is not something more vague. So I'd also double check on that."* "now" said
  as a time is the minute it was said, today — never rolled to tomorrow by
  Q42's passed-clock floor — and, being a clock, makes an event (Q26). NOT a
  time: for now, from now on, N weeks from now, now that, by / until / up to
  now, just now, not now, is now at …, every now and then, do it now, and a
  clause-opening "now" with words after it ("…is done, now add X"). Resolved
  where the time is READ, not rewritten at ingest (ingest's aims are
  transcription damage and personal vocabulary; "21:02" in the words would
  reach the title). `intent/now_word.py`.

- **2026-09-30 — Q80 (SETTINGS GROUPS FOLD, WITH A START CHOICE)**, Gil:
  *"in settings i still want minimize options on calendar/notifications
  etc... and default keep it closed/open, or as last status … keep UI the
  same."* Each group folds by its title (phone) or heading (Mac sidebar); a
  setting picks All closed / All open / As I left them, per device. Default
  **All closed** — his standing 2026-09-18 call, *"Default is minimized
  please"*. Nothing else on either screen changed.

- **2026-09-30 — Q79 (MAGIC WORDS: ONE WORD ONE THING, A WORD BANK, YOUR OWN
  SYMBOL)**, Gil, refining Q75: a word may summon only ONE thing — adding a
  taken word asks *"keep or change"* and then does it; suggestions never offer
  a taken word at all (*"just remove words that would be a conflict … something
  deterministic"*); when no model answers or it answers short, a built-in word
  bank tops the list up, with some randomness and adjective phrases (*"prefixes
  of adjectives is important here"*); every model call goes through the model
  protocol; any emoji, flag or SF Symbol can be a graphic (*"a person
  logo/symbol/flag option where user can enter their own"*); and all of it on
  the Mac too.

- **2026-09-30 — Q78 (A NONCOMMERCIAL LICENCE)**, Gil: *"a license so it can't
  be commercialized without my explicit permission, or forked for commercial
  purposes, although can be used personally for no charge"*. The PolyForm
  Noncommercial License 1.0.0, verbatim (`LICENSE`), under a notice naming
  him and saying commercial use needs his written permission; a README
  section says the same in plain words.

- **2026-09-30 — Q77 (A REAL APP: SET-UP GUIDE AND PHONE-ONLY MODE)**, Gil:
  the phone's Settings explain how to install the server, Tailscale, Ollama or
  an API key — and a phone-only mode for those who want no server, where the
  orange "offline" line never shows; a switch hides that line anyway.
  Settings ▸ How it runs (FEATURES.md).

- **2026-09-30 — Q76 (THE JEWISH FESTIVALS SET)**, Gil: *"more jewish stuff
  especially for certain times of year like succot … lulav and etrog and
  succah in certain places in app, icon … and also for purim a mask,
  costume"*, with an on/off toggle. Fourteen figures across Rosh Hashanah,
  Sukkot / Simchat Torah, Chanukah, Purim, Pesach, Shavuot and Shabbat; a
  festival greeting once a day; a festive figure by the calendar's title; a
  festival app icon (off by default — iOS announces every icon change with
  an alert). Seasons start a few days early.

- **2026-09-30 — Q75 (MAGIC WORDS — THE EASTER EGG)**, Gil: *"say the word dog
  … this graphic of a dog appears"* — a German Shepherd, dragon, fairy, wolf,
  car, plane and more, under Settings ▸ Easter egg. Decided with him:
  **iPhone first**, each device animating its own commands (the Mac later);
  **a magic word said on its own animates only and sends nothing**, while a
  command with one in it always runs; show it on its own / in a command /
  both; several at once together or one after another; motion per word or
  one for all; a tap vanishes it or hurries it then closes. **An object is
  its keywords plus a LIST of graphics with a pointer to the one that
  plays** — the drawn original is always kept; his photos (auto cut-out or a
  loop drawn round the character, anime-styled or as is) are added beside it,
  or start a new object with its own words; Apple's on-device model can
  suggest words. **Art:** anime cel style drawn in code (he asked for
  generated anime art; nothing here can generate images, and art pulled off
  the internet is mostly copyrighted and would not match); the anime photo
  look is Core Image, not a neural model (AnimeGAN's licence is
  non-commercial). Map: `MACalendar-iOS/MACalendar-iOS/EasterEgg/`.
  **Added the same day, at his asking — "everything should be controllable
  in settings":** a subgraphic trail; direction; sixteen motions and a path he
  draws himself; three-step timing with a hold; see-through, glowing and
  outline looks; touches that pass through to the app; photos that walk or
  roll (rigged automatically); plurals that bring a pack and group words; a
  live preview in Settings. His call on what next: build and check these
  first, then add more (TASKS 45).

- **2026-09-29 — Q74 (DAYS SAID BY NAME)**, Gil: *"The engine can deal with
  given hebrew dates and other built in events? Those words get auto added to
  vocab?"* — it could not: probed on eight commands, five were booked on the
  WRONG DAY without a word ("12 Adar" read as the 12th of this month; an
  unknown holiday fell to today/tomorrow with its name in the title). Then
  "Ok" to all three fixes: never put a named day on a default day, read Hebrew
  dates / holidays / own occasions (`assistant/named_days.py`, used by
  FastRule's date reading, its series bound, segmentation's time finder and
  decompose_validate's `resolve_date`), and a **Hebrew months** word pack
  offered beside the switches. Gil, mid-build: *"have a flag on it whether
  it's taken into account in case there are users who Israeli/jewish days
  aren't relevant or customized events"* → `occasions.by_name` — Jewish,
  Christian, Islamic, my occasions — each a switch in Settings ▸ Occasions
  (Mac and phone); off reads exactly as before. And *"Can have vocab words
  tagged ahead of time to switch out what spacy model does"* →
  `intent/pretag.py`: Jewish calendar words become NOUN and the user's own
  vocabulary PROPN after spaCy's tagger ("shiur" was an adverb, so the
  command was not read). Conventions written down: in free text a holiday is
  a date only after on/over/during/this/next/until/through and when no noun
  follows it ("cook food FOR Shabbat", "the Purim party", "the Christmas list"
  stay names); a multi-day holiday is a RANGE, offered for confirmation like
  "next week"; plain "Adar" in a leap year is Adar II; "X night" / "first
  night of X" keeps the evening word for the clock reader. Measured: the
  generated bench (2,540 rows = 127 phrases × 20 frames, dates computed
  independently) 0% → 100% on both roads; the reader fires on 0 of 6,300
  FastRule TRAIN and 0 of 2,699 pool TRAIN rows; vocabulary pre-tagging
  changes 0 of those and 0 of 180 real commands (52 with a vocabulary word).
- **2026-09-29 — Q73 (OCCASIONS AND EXTRA CALENDARS)**, Gil: *"like we have
  for jewish calendar perhaps we should add a customizable option for user
  to place like anniversaries, friends birthdays, other religious events,
  also think of other relevant customizable options"*. Chosen from options:
  all four kinds — **birthdays & anniversaries** (regular or Hebrew date,
  counting the years, a heads-up before, import from iPhone Contacts),
  **yahrzeits**, **Jewish weekly extras** (parasha, Omer, Rosh Chodesh, Daf
  Yomi — each a switch), **other calendars** (national by country,
  Christian, Islamic — offline packages); shown as **all-day banners that
  the person can still edit** (*"all day but also customizable by user if
  they want to edit it"*); and all four extras — **pick which holiday types
  show**, **countdowns**, **colours per kind**, **adding them by voice**.
  Calendar choices written down in `assistant/occasions/dates.py`: Feb 29 →
  Feb 28 in a common year; Adar in a leap year per occasion (defaults:
  yahrzeit Adar I, birthday/anniversary Adar II, or both); a missing 30th →
  the month's last day. Hiding a holiday type is display only — the Shabbat
  / yom tov rules always see every holiday.
  **By voice** (Gil: "go for it", after being told it touches the paused
  engine): a narrow reader before the rule parser's phases files an occasion
  stated with a calendar date and NO time, relative day or event word
  ("Dana's birthday is March 3rd", "12 Adar" for a yahrzeit) as
  `add_occasion`; everything else is untouched. Measured: 0 of 6,300 FastRule
  TRAIN commands change (116 mention birthdays/anniversaries — nearly all
  events); on TEST, 3 commands of the "mark March 5th as our anniversary"
  shape become occasions (aggregate only, not read for tuning). The action is
  NOT offered to the model yet (`model_visible = False`): a new name changes
  the prompt every command sees, and that waits for Board D --product.

- **2026-09-29 — Q72 (ONE MENU-BAR ICON; SHOWN HOURS; AN ASSISTANT OFF
  SWITCH; SETTINGS LIKE THE PHONE'S)**, Gil, from screenshots:
  1. *"there are two icons should be consolidated"* — MACalendar Server's
     calendar icon is the one menu (Open calendar, Show thinking card, Open
     Jude, pairing, Servers & logs, role, Open at login); the HUD's ✦ hides
     while that menu's heartbeat is fresh and comes back if it quits. The
     calendar's launcher starts MACalendar Server, so the icon is there
     whenever the calendar is.
  2. *"allow user … to control from what hour to what hour shows"* — Settings
     ▸ Appearance ▸ Show hours: Week and Day FIT those hours to the window and
     open at the first; the rest are a scroll away, never removed (an event at
     5 AM must not vanish because of a display preference).
     **AMENDED the same day** — Gil: *"The show 7am to midnight doesn't work
     well enough"*. Looked at on both apps: the night was still there to
     scroll into, a sliver of 6 AM showed above 7 AM (whole-pixel rows), a
     5:30 AM event sat invisible above the top, and on the iPhone the rows hit
     their 30 pt floor so 11 PM was below the fold. Now Week and Day DRAW only
     the chosen hours — the first at the top edge, the last at the bottom,
     filling the window — and the reason for the first design is kept a
     different way: an event outside the hours WIDENS them for that week or
     day (`visible_hours.widen` / `CalendarPrefs.shownSpan`, held equal by a
     test). The phone's row floor is 24 pt, so 17 hours fit an iPhone screen.
  3. *"an option to turn assistant i.e engine off so it can't be used"* —
     `engine.enabled`, on the Mac and the phone: off, every command route
     answers 503 and the mics are shut; the calendar works as usual.
  4. *"fix UI of settings on macos app to be like ios app UI of settings"* —
     a sidebar of tiled rows in the phone's groups (Calendar · Notifications &
     tabs · Assistant · Connection), one page each. This REPLACES the folding
     sections (2026-09-17/18, "Default is minimized"): the sidebar keeps every
     name on screen, which is what folding was for.

- **2026-09-29 — Q71 (THE INSTALLER ASKS, DETECTS AND TIDIES UP)**, Gil:
  *"does the installation also offer user to pick where to store application
  icons … perhaps have it auto detect what os … tells user or auto deletes the
  installer after everything is installed … first checks if macalendar
  software is already installed, and offer to delete and reinstall or to leave
  as is"*. Built:
  1. **Icons where the person says.** Mac: Applications ▸ MACalendar APPs
     (default), the Desktop, or any folder — `build_apps.sh` takes it as
     `MACALENDAR_APPS_DIR` and still builds only into that ONE folder, removing
     nothing elsewhere (the no-touch rule stands: the place is the person's
     choice, never a script's). Linux / Windows: the menu / Start menu, plus the
     Desktop if asked. An update keeps the last answer.
  2. **One command for macOS and Linux** (`install-macalendar.sh`, `uname`
     decides); the Mac's double-click file runs it; Windows keeps its
     PowerShell file (it cannot run a shell script, and the script says so).
  3. **The downloaded installer is offered for deletion** once the check
     passes (deleted with `--yes`); only a file named `install-macalendar*`
     outside the install folder, never anything else.
  4. **An existing install is asked about first**: update (default), delete
     and reinstall (the program only — config.yaml and ~/.assistant_tools are
     kept, and a folder that is not a MACalendar checkout is refused), or
     leave it as it is. A running MACalendar Server is asked to quit first,
     and an update that brings a newer installer finishes with the new one.

- **2026-09-29 — Q70 (MODEL HELPERS, SERVER CONTROLS, AN INSTALLER)**, Gil:
  *"a way to decide and control server — primary … and if other OS devices
  are capable of running models, control what primary and secondary and make
  sure protocol is matched for model calls no matter what type OS it is, and
  option to open from there a terminal or show server commands/logs"*, and
  *"some kind of installer … downloads based on the os type … installs all
  software … the different applications"*. Answered by picking options:
  1. **A secondary is a MODEL HELPER** — the primary keeps the brain and the
     calendar; a helper (Mac, Linux or Windows) lends its model through the
     same gate (`model_protocol.hold()`, now portable to Windows), open to the
     network only with a token it issued for the code on its screen. A call
     goes to the first machine in the person's order that is up, speaks the
     same gate version and holds the SAME build of the model (digest); this
     machine is skipped while busy only if a helper follows, and is always the
     last resort. A seeded board never leaves the primary.
     (`assistant/model_hosts/`, `assistant/host/helper.py`.)
  2. **Controls in three places**: the menu-bar app (role switch, Servers &
     logs, Open in Terminal), the calendar's Settings ▸ Server (the same
     panel), and the phone (read-only; the log is the admin's).
  3. **The installer is one small file per OS** (Mac .command, Linux .sh,
     Windows .ps1) that installs the prerequisites, the code in its own folder,
     the model and the apps. **Jude is asked about during install.**
  Standby-brain failover was not chosen.

- **2026-09-29 — Q69 (THE SERVER IS AN APP YOU CLICK; DEVICES JOIN WITHOUT
  TYPING)**, Gil: *"for the app on the macOS (also option for Linux and
  windows as well…) such that on server clickable and easy to set up server
  without needing to type in any links … as automatic as possible"*. Agreed
  ("ok") on the proposal:
  1. **MACalendar Server is a menu-bar app** (`python -m assistant.host`,
     Qt's system tray — the same code runs on Linux and Windows): one click
     starts ollama and the API, the menu says whether it runs and where it can
     be reached, and offers Pair a phone or tablet, Open calendar, Open at
     login, Quit. It checks its own setup (no ollama → a link to get it; the
     model missing → one click downloads it — the only time it goes online,
     and only when asked).
  2. **At home the phone FINDS it**: the API announces itself on the Wi-Fi
     (Bonjour, `_macalendar._tcp`, TXT = every address, Tailscale first).
  3. **Anywhere, a QR**: a `macalendar://pair` link with every address and a
     ONE-TIME code (loopback-issued, 10 minutes, gone once used); the iPhone's
     Camera opens it in the app, which keeps the first address that answers
     and redeems the code at `POST /devices/pair`.
  `pairing.require_code` (off by default, so nothing already paired breaks)
  makes the QR the only way a device elsewhere can join. **Mac first**:
  Linux and Windows run the same tray, but their packaging and the
  `say`-based spoken replies (TASKS row 78) are still to do.

- **2026-09-29 — Q68 (THE PHONE RUNS A SMALL COPY OF THE ENGINE'S SHAPE)**,
  Gil, after a 40-row probe of Apple's model as the offline reader (it booked
  a new item on 8 of 9 edit/delete/question rows and got 3 of 8 dates right):
  *"the system should be same, and prompts finetuned to apple model"* — then
  *"three versions of the engine: the main one on the server, a duplicate
  which works with the apple LLM … and third one for devices that don't have
  a llm … mixed in with a protocol to sync"*. Agreed ("ok") as TWO engines:
  1. **The server engine** (Mac, Python) — unchanged, the final say.
  2. **One phone engine** (Swift) — a deterministic core ported from the
     Mac's code-only parts (edit/delete/question guard, dates and times by the
     same rules, splitting, the front door), with a MODEL SLOT: Apple's model
     where Apple Intelligence exists, empty where it doesn't (those commands
     wait for the Mac, as the Mac's own engine does with its model off).
  3. **The protocol** (`assistant/offline/PROTOCOL.md`) plus: rules and
     prompts SERVED from the Mac as data, so a fix needs no rebuild; and a
     PARITY BOARD — the same TRAIN commands through both cores, compared on
     every change, so two engines cannot drift unnoticed.
  Staged: (1) dates in code + an edit/question guard in the current reader,
  each measured alone on `assistant/offline/experiments/apple_board.py`;
  (2) the deterministic core, grown piece by piece against the parity board;
  (3) prompts tuned to Apple's model on TRAIN, checked on TEST.

- **2026-09-28 — Q67 (OVERLAPS, SHARED COLOURS, NOTIFICATIONS, GROUPING)**,
  Gil, looking at a demo account whose four events overlapped his at 9:00:
  1. **Overlaps stay a binder**, but *"overlay shift to right so can see
     details of each event with current users/admin on top"*: a buried card
     steps right far enough to READ its title and time (the strip; capped at
     half the column for all buried strips), and **the viewer's own events
     sit on top**, other people's underneath. Shown side by side with a
     capped binder, columns and a tabbed binder before choosing.
  2. **A shared event keeps its own category colour**; the owner shows as
     the card's left edge in their colour, plus "Name ·". (Replaces Q65's
     "shared items wear the owner's colour": a stack of one person's events
     in one colour read as a single block.)
  3. *"Notifications should only be the main user, not include shared
     events"* — **never**, on any surface (day panel, reminders, lock screen,
     widget). Replaces Q65's opt-in "include what others share with me".
     **AMENDED 2026-12-20** (Gil: *"there should be a separation between
     normal notifications of events and to-dos, then the ones from the
     shared calendar should be separate"*; chose "show shared, separately"
     and "configurable in settings, lock screen widget as default"): shared
     items are SHOWN, always in their OWN section apart from yours, and each
     surface is its own switch (`notifications.shared_lock_screen` on,
     `shared_day_panel` off, `shared_reminders` off). Only calendars shared
     WITH you count; the admin's view toggles still add nothing.
     **AMENDED 2026-12-24** (Gil: *"Just add that it shows as a normal event
     in my calendar, and not only seperately"*): one more switch,
     `notifications.shared_with_mine`, OFF by default — on, shared and linked
     events sit among your own on every surface, marked whose, no Shared section.
     That read the request wrong: he meant a choice PER EVENT, a linked
     calendar's event leaving the strip for the hours. It is a switch on the
     event's edit page, "Show as a normal event" (`events.on_hours`), OFF by default.
     `shared_with_mine` was removed the same evening at his word (Q103).
  4. **The admin's "show in my calendar" switch is the one control over
     whose calendars fill his views** — it covers people sharing with him
     too (untouched: on if they share, off otherwise; touched: his choice
     wins both ways). It ignored shares, so for Demo, who shared with him,
     it "wasn't working".
  5. **"Group shared to-dos by person" must DO something** — it was saved and
     read by nothing. On: a section per person; always: a Whose filter
     (Everyone · Mine · each person), which Q65 promised and never shipped.

- **2026-09-28 — Q66 (AN OFFLINE READER ON THE PHONE)**, Gil: *"implement the
  thing we talked about regarding the offline model put on the phone or any
  iOS device… not where the server is. And also to include in the protocol
  how we manage that. So that if you want to do fixes and stuff, it works
  with the protocol to do the correct LLM post."* Asked how the phone should
  read, with the cost of each (PyPI has no iOS builds of spaCy's native
  stack, so a port of the Mac engine was a multi-day build with no
  guarantee): **Apple's on-device model** (iOS 26 Foundation Models). The
  phone books CREATES only, provisionally; the Mac re-reads every command
  on reconnect and its reading wins; the model's instructions are served by
  the Mac, so a fix ships without a reinstall.
  `assistant/offline/PROTOCOL.md` is the contract. Also: **engine
  improvement paused** to gather real-usage data first.

- **2026-09-28 — Q65 (USERS: AN ADMIN AND OTHER USERS, EACH WITH THEIR OWN
  CALENDAR)**, Gil: *"user admin, then other users, such that each one has
  their own instance of a calendar i.e. a .db file plus for tasks as well…
  admin has ultimate controls… users can only directly control their own"*.
  Answered in two rounds of questions the same day:
  1. **Login everywhere** — Mac and iPhone ask for a username + password; a
     device can switch user.
  2. **The admin sees and edits everything**, sees every username, and SETS or
     RESETS any password — passwords are **hashed, never readable** (chosen over
     "admin can reveal them"); a new one is shown to the admin once.
  3. **Sharing is the WHOLE calendar + to-dos, per person, VIEW or EDIT**, the
     owner choosing; shared items wear the owner's colour and name.
  4. **Learning is per user** (vocabulary, command memory, labels, History);
     the **admin decides whether his vocabulary is shared, and with whom**.
  5. **The admin's view of others is OFF until he toggles it on.**
  6. **Shared to-dos sit mixed in, with a filter, and a per-user setting to
     group them by person instead.**
  7. **Sessions last until logout, 90 days idle**; a password change signs
     that user out everywhere. *Superseded the same day by Gil:* a sign-in
     lasts until the person signs out or the admin signs them out, and
     **the admin chooses auto sign-out** — Off (default), or after N days
     unused — in the Account tab (`policy.auto_signout_days`). The Account
     tab is the admin's dashboard; everyone else's is a minimal page of what
     they may change.
  Plan: `DOCUMENTATION/USERS_PLAN.md` (six phases). Deferred on purpose:
  "add X to Dana's calendar" by VOICE — a mishearing would write into
  someone else's store, and it fights Q56/Q47/Q50's reading of a person in
  the words; the event editor's owner picker covers it.

- **2026-09-27 — Q64 (WHEN THE ENGINE IS DONE)**, Gil agreed ("ok") to the
  finish line proposed after the day's generalisation check showed generated-
  set gains leaving real speech flat. The engine is DONE when all three hold:
  1. **Real usage** (his own reviewed commands, ≥100 reviewed): ≈90% of
     commands fully right, and **no destructive error** (a wrong delete or
     move) in the last 100.
  2. **Real speech, whole chain, held-out rows** (the verification pool's
     ranks 601–3000, the answer key brought in line with the rulings BY RULE):
     single-ask ≥95%, multi-ask ≥80%.
  3. **The sealed 300**, read once as the sign-off: ≥85% adjusted.
  The deferred offline-engine-on-phone work starts then. Standing at the
  time (2026-09-27): single-ask real speech ~90% (dev range, n=418),
  multi-ask ~50% (n=182), sealed 75% adjusted (09-22), real usage too thin to
  read (75 reviewed, 09-22).

- **2026-09-27 — Q63 (NO DAY AND NO CLOCK -> A TO-DO)**, Gil, asked how to
  label "book a flight" / "schedule a haircut" said with no time (the gold
  had them as events in some families and to-dos in others): *"if the date
  isn't given, then we can just make it a to-do, to be honest. Right? That's
  the other default option. Because if we don't have a time to put in at
  all, and nothing to infer where we would go, then it would just become a
  to-do."* So a create with NO DAY and NO CLOCK is a to-do — unless a ruling
  already supplies where it goes: a person or a role call (Q47 B / Q50, an
  event at 09:00), the calendar named as the destination, a repeat (Q61).
  Not extended to a day without a clock ("book a meeting friday"), which he
  did not rule on here. Built the same day: one reader,
  `assistant/intent/placed.py` `nothing_to_infer` — "where to infer from"
  read as a day, a clock, "now", a person, a SEQUENCE (Q51 chains its parts)
  or the calendar / "an event" named, anywhere in the WHOLE command. A change
  to something that exists (cancel, move, delete …) is never touched. The
  FastRule gold already labelled these to-dos; segmentation's 15 items were
  relabelled by rule.

- **2026-09-27 — Q61 (A REPEATING TO-DO IS AN EVENT SERIES WITH ONE ROLLING
  LINKED TO-DO)**, Gil: *"repeating task always becomes an event, we have on
  the calendar that it shows up on due date no? that is essentially part of the
  linked event-task thoughts how to handle that."* Asked and answered: the ask
  ("pay rent monthly on the 1st") becomes a repeating EVENT, plus ONE linked
  to-do for the next occurrence; ticking it marks that one done and the to-do
  moves to the next date of the series — the list shows only what is next,
  never one copy per date. Q47's "no clock -> a to-do" yields to this for a
  repeating ask. Built the same day: the tagger's `repeating_task` path,
  `linked_todo` on the series, `db.roll_series_todo`; 91 FastRule gold rows
  relabelled (64 train, 27 test, `ruled: Q61`). Interpreted in the build: an
  overdue to-do rolls to the next date FROM TODAY, not the next missed one;
  deleting its date moves it on; an event series or a clocked reminder gets
  no to-do.

- **2026-09-27 — Q62 ("BUY A AND B" IS TWO TO-DOS)**, Gil: *"buy a,b thats two
  actions of a buy apples, b buy bottles."* Same as a comma list. The engine
  already splits it (decompose's one-errand-several-things split); the FastRule
  set's noun-phrase decoy families that labelled it one to-do are relabelled.

- **2026-09-26 — Q60 (EVERY DAY HAS A "KEEP ENGINE EVENTS OFF" SWITCH)**, Gil:
  *"exception should include yom tov, also option for expanding to an
  additional box showing for this week what to personally edit because there
  are specific weeks like now with succot or say pesach where chol hamoed is
  long. yom tov or shabbat by default on, for chol hamoed off …"* — then,
  asked about the switch's direction, *"other way around by default"*,
  confirmed as a change of WORDING only, the behaviour unchanged. Confirmed:
  - Every DAY has a switch, **"Keep engine events off this day"**. DEFAULT:
    **ON for Shabbat and yom tov, OFF for chol hamoed and ordinary days.**
  - Any single date can be flipped EITHER way (allow one yom tov; keep one
    chol hamoed or ordinary day off). Q59's exception days are the "allow"
    half of this; yom tov is covered too.
  - ON: an engine-made ONE-OFF on the day is still ADDED WITH A NOTE (the
    2026-09-08 flag stands) and a repeating series SKIPS it. OFF: the engine
    books as on any day.
  - Settings gets a folded **"This week"** box, one switch per day of the
    current week — widened to the whole festival (first yom tov through the
    last) when the week touches Sukkot or Pesach, because chol hamoed is long.
  - The global `observance.enabled` stays: off = no gating anywhere, whatever
    the days say.
  Interpreted in the build: a Shabbat / yom tov kept off keeps the halachic
  rule (candle lighting to tzeit, meals / leyning / davening exempt); any other
  day kept off is its whole CALENDAR day with no meal exemption — the user
  chose the date. Fasts default off; a meal before a fast ends is still flagged
  by its own check.

- **2026-09-26 — Q59 (SHABBAT / YOM TOV: A SWITCH, AND EXCEPTION DAYS)**, Gil:
  *"in hebrew calendar add option to block/unblock addition or showing of
  events generated by engine on those days? or a way to give specific days as
  an exception, also chol hamoed is fine for events because its not like
  shabbat."* Asked and answered: with the rule ON, an engine-made one-off on
  Shabbat/yom tov is still ADDED WITH A NOTE (the 2026-09-08 flag stands) and a
  series still skips those days; an EXCEPTION date turns the rule OFF for that
  date (its whole holy window). The on/off switch already existed
  (`observance.enabled`, a Mac checkbox) and goes on the phone too. Chol
  hamoed was already an ordinary day (never yom tov in `observance.py`).

- **2026-09-26 — Q58 (THE FAST-PATH FENCE IS RETIRED, WITH CONDITIONS)**, Gil,
  asked whether the fence in STATUS.md ("add fast-rule-parser rules mined from
  the user's real data + the dataset — only on Gil's explicit say-so, and only
  after the deep track is improved") still stands, after the session's
  fast-path work and Board D run as production reading 92.7% against the deep
  chain's 92.2% (1,200 train rows): *"you can decide whats best to do with
  that."* **Decided (delegated): retired.** FastRule work is ordinary cycle
  work, under four conditions that replace the fence: mined from TRAIN rows
  only; each change boarded alone on the FastRule shape board, both splits;
  no change ships that raises harm or the DESTRUCTIVE line; and Board D
  `--product` confirms on the whole chain.

- **2026-09-26 — Q55 (AN ERRAND VERB STAYS IN THE TITLE)**, Gil, asked whether
  "buy" / "grab" belong in a to-do's title, after the FastRule set's gold was
  found to disagree with itself ("buy groceries" kept its verb; "grab a few
  light bulbs" was labelled 'light bulbs'): *"buy/grab should stay in
  title."* The gold that drops the verb is relabelled to keep it; the
  engine's titles already do.

- **2026-09-26 — Q56 (THE PERSON STAYS IN THE TITLE)**, Gil, on "book a
  meeting with Jamie" and "schedule sales call daily with Skyler": the title
  keeps the person — 'meeting with Jamie', 'sales call with Skyler' (and the
  second repeats daily). Gold that drops "with <person>" is relabelled.

- **2026-09-26 — Q57 (A SERIES WITH NO END GETS A DEFAULT ONE)**, Gil: *"there
  should be an end limit, a default."* When the speaker names no end, a
  series stops after: **daily 2 weeks, weekly 8 weeks, monthly 12 months,
  yearly 10 years** — each changeable in Settings. A stated end ("until …",
  "through …") always wins.

- **2026-09-26 — Q54 (THE 4-HOUR CAP IS FOR ENDS THE ENGINE MADE, NOT ONES
  THE SPEAKER SAID)**, Gil, asked whether a stated end should beat
  `engine.max_event_hours` after Board D showed "put physical therapy on my
  calendar tomorrow from 9 to 2:30" clipped to 13:00: *"I already stated
  that the engine does up to four hours unless the user purposefully states
  more than that."* It was: the cap's own request (7fea6a78, 2026-09-16) reads
  *"if the ai makes it longer it just gets clipped down … this is only on what
  the ai engine produces."* So the cap clips an end the ENGINE supplied (a
  default, a model's guess) and never one the speaker's words state — a
  range ("from 9 to 2:30"), an end clock ("until 5pm") or a length ("for six
  hours"). An implementation fix to `_rule_max_duration_cap`, not a new rule.

- **2026-09-25 — Q53 (ONE TIME READER)**, Gil, asked whether the front
  door's time reader (`rule_parser._extract_temporal`) and decompose_validate's
  (`resolve`) should become one, after the same day's two time fixes had to be
  made in the front door although the deep reader already got them right:
  *"ok."* Built as far as the measurements allowed (2026-09-25):
  - **the HALF OF THE DAY has one reader.** Where both read the same clock
    and differ by twelve hours, the resolver's convention stands, and the
    front door's own copy (`_said_half_wins`) is deleted. The resolver was
    first fixed where it was the worse reader: a day word beside any bare
    hour, a 9-11 colon clock, a day word outranking a meal word, and a
    truncated "before march 5th".
  - **DATES stay the front door's, for now.** Handing the resolver all the
    values lost what only the front door handles when given just the joined
    time words: a range's clocks, an ordinal POSITION ("the 2nd row"), an
    ordinal recurrence, a series bound. That broke 7 unit tests. It also
    committed wrong-kind parses whose dateless reading had kept them under
    the threshold. Filed in TASKS with that evidence.

- **2026-09-25 — Q52 (LIST MANAGEMENT IS JUNK, AND SAYS WHY)**, Gil, asked
  what a request to manage LISTS themselves should do ("open grocery list",
  "delete this list", "save the new list", "what lists do I have") instead of
  going to the model: *"just ignore and throw out as junk... just mark so we
  can see why we threw it out."* One rule (`assistant/intent/junk.py`) read by
  the front door (it defers at once, no model) and by segmentation's tagger
  (the item is `other`, carrying `slots["junk"]` = the reason, which the reply,
  the trace and the review show). NOT junk, by earlier rulings: something put
  ON a list (a to-do), a list named for its contents (Q33 — a to-do), reading a
  list's contents (a to-do query). Measured on the 2,699 non-sealed real
  commands: 61 are junk whole (2.3%), 163 more carry a junk part (6.0%).

- **2026-09-25 — Q51 (A SEQUENCE IS SPLIT, KEEPS ITS RELATIONSHIPS, AND CHAINS
  ITS TIMES)**, Gil, asked whether "X followed by Y followed by Z" is tracked
  as a sequence when Y and Z have no time of their own:
  1. **Segmentation splits on sequence words** ("followed by", "then", "after
     that", "afterwards", "right after") and passes the RELATIONSHIP between
     the parts to decompose_validate as a feature of each item: *"so if we
     decide to segment, at least we know the reason why. Then if we need to
     fix it … we know what the relationship is,"* and decompose_validate does
     the rest of the fixing from there.
  2. **An untimed part that follows another starts when the one before it
     ends**, and the chain beats a default hour: "gym at 9, then lunch" puts
     lunch after the gym, not at 13:00. *"We want to be consistent."*
  3. **A to-do in a chain is chained too**, as an event AND a linked to-do
     ("walk the dog at 5, then do the laundry" → laundry at 18:00 plus its
     to-do), *"also in general for similar things"* — general rules, never
     fitted to one case.
  4. **The gap and the length are SETTINGS**, not rules: a default gap between
     chained events (0 to start), a default event length (60 min to start),
     and both per CATEGORY, edited where the categories already are.

- **2026-09-25 — Q50 (CALLING A ROLE IS AN EVENT, like calling a person)**, Gil,
  asked whether "call the plumber / call the bank" should be an event the way
  Q47 made "call mum" one: *"Two also same thing."* So a LIVE call (call,
  phone, ring, facetime) to a role or an organisation — the plumber, the bank,
  the dentist, the insurance company — is an event, 09:00 when no clock was
  said, on the soonest day. A WRITTEN message to them still stays a to-do (Q47),
  and a named to-do list still wins. Then, the same morning: *"But for two, can
  you also make it a to-do in addition, in parallel, and it should be linked."*
  So a call to a ROLE (not to a person — that stays one event) files BOTH: the
  event and a to-do linked to it (built as `todos.linked_event_id` — the
  general to-do/event link Gil asked for the same day — not the
  `source_event_id` this entry first named, which stays calendar-sync's). Renaming either renames both, and moving the event moves the
  to-do's due date. Deleting the event takes the to-do with it; ticking or
  deleting the to-do leaves the event. A series gets no companion.
  An operation on the list ("check off / delete call the plumber") is not a call.

- **2026-09-25 — Q49 (A TRAILING TIME REACHES THE EARLIER ASK — kept)**, Gil,
  asked whether in "remind me to take out the trash and book the flight … at
  14:00" the 14:00 should also apply to the trash (which then, by Q25, makes it
  an event): *"You know what? Yes … do you remind that too. Yes."* The existing
  distribution stands: a trailing time with no time of its own on the earlier
  ask covers it too. No code change; the segmentation gold (57 of 60 such rows)
  already says so.

- **2026-09-24 — Q48 (SAVE WHAT IS READY; boards stand aside for live use)**,
  Gil, from his phone: a six-ask command showed nothing for 48.9 s. Its trace:
  4 of 6 objects built by the rules in 1.9 s, then 39.0 s + 7.6 s of model
  calls for the other 2 — the first stuck behind a board a delegated agent was
  running. Two changes. (1) Background work no longer starts a model call
  while live traffic is recent (`model_protocol.LIVE_QUIET_S`, 20 s). (2) Put
  to him: save what is ready now, or keep §6.5's freeze-and-commit-at-the-end?
  He answered *"1 בבקשה"* — save what's ready right away, accepting that an
  object written early is not re-litigated by a later round. Rule-built
  objects the judge passes are written before the model is called
  (`engine._commit_ready`, live path only); the model-read ones follow.

- **2026-09-24 — Q47 (NO CLOCK -> A TO-DO; A PERSON ON A DAY -> AN EVENT)**, Gil,
  asked about the two sentences the engine and the Board D key disagreed on:
  *"If there's no time involved, then it can just be a to-do due today. But if
  there's a time on it, like 6 p.m., then make an event for it... if there's a
  given time and we know what day it is, then it should definitely be an
  event. Because that way, also, the person can see it on the notifications."*
  And: *"for question B, I think given a person, it should be an event no
  matter what. So if the time isn't given, you just say like default time 9
  a.m. Then the person can edit it or fix it however they want."*
  So: (A) a part of the day ("this evening", "tonight", "in the morning") is
  NOT a time — "remind me to water the garden this evening" is a to-do due
  today; a clock ("at 6pm") is, and makes an event (Q25 stands). (B) seeing a
  PERSON on a stated day is an event, 09:00 when no clock was said. Read as
  needing a day: "call Mom" with no day stays a to-do (the tutorial's own
  example); whether "call Mom tomorrow" is an event under B was put back to
  him. He also raised showing to-dos on the phone's notifications — noted as
  an idea to design, not built.
  **Answered the same evening:** *"Call mum is an event at a default time
  like 9, same for similar events"*. So an ENCOUNTER with a person — met,
  seen, talked to, or CALLED — is an event, day or no day; with no clock it is
  09:00, the soonest one (today, or tomorrow once 9 has passed). A WRITTEN
  message ("email Dana the report", "text Sam") is not an encounter and stays
  a to-do; so does a mention ("buy a gift for mom") and anything said onto a
  named to-do list. One rule for both readers: `assistant/intent/encounter.py`.
  And on the to-dos: *"To-do sure but build a structure so it looks nice and
  not ai generated too much"*; on the event-or-to-do router: *"basic rules,
  otherwise model"*.
# DEVQA — async questions for Gil

Instead of interrupting with prompts, questions live here; answer inline
whenever (a one-liner under the question is enough). I may edit or withdraw a
question if the data resolves it first, and I keep the list SHORT on purpose —
if it ever grows past a handful, the newest ones can wait. Answered items move
to the log below so decisions stay findable.

**One Open section, one Answered log.** There used to be two un-nested
"Answered" headings, so Q4 sat in one and Q6 in both and anyone scanning for a
ruling read half the file. Merged 2026-09-14 into a single reverse-chronological
log; nothing was dropped. If you add a second heading, you re-break it.

## Open

**Q97 — History (TASKS 63): what may the engine's commit record, so History can say which DEVICE and whether a command was SPOKEN or TYPED?** (filed 2026-11-28, dev run.) History needs, per command, the device's name and how it arrived. The command memory (`intent/memory.py`, `examples`) already keeps every command durably per user — time, `source`, transcript, result, success, corrections, and every row it created or changed with the before-state — and the offline log already keeps each phone reading the hub replaced, with the difference. It records neither the device nor spoken-vs-typed. **Recommended default:** add two columns to `examples`, `device TEXT ''` and `input TEXT ''` (`voice`|`text`), migrated like `pending.device`; the engine's commit passes `state.device` (already on `EngineState`, so no contract change), and the route that received the command says which door it was (`/voice` vs `/voice/text`) through the same call, not by parsing. History is then a READ VIEW over the memory and the offline log, plus one small new per-user store only for writes that never pass the engine (manual "+" creates, item 68's JSON upload). Proceeding on this default unless Gil says otherwise; if the commit path turns out to need an `EngineState` change, it stops here instead.

**Q99 — Which file-backed stores should become rows? (TASKS 64 Part B, a proposal: nothing is migrated without a yes.)** (filed 2026-11-30, dev run.) What a person keeps lives in four SQLite files (`calendar.db`, `nlu_memory.db`, `flashcards.db`, `jude_chats.db`) and about a dozen JSON or JSONL files. Two facts decide where each belongs. **Only `calendar.db` reaches the backup** (`sync/ARCHITECTURE.md` "What does not travel"): a phone writing to the Mac while the PC is down has the calendar but not the categories, occasions, vocabulary or observance switches. **The JSON stores lock only inside one process** (a `threading` lock, then write-temp-and-replace): safe for the API, but `vocab.json` has a second writer, the calendar window (vocabulary dialog, the thinking panel's "teach", onboarding), so two writes landing together can still lose one (each process reloads on a changed mtime first, which narrows it but does not close it). Sizes on the PC today: vocabulary 49 KB, Ranker 219 KB, categories 0.5 KB; the two logs are capped (`llm_bus` 400 entries, the trace bus trimmed).

**Recommended:**

1. **Rows in `calendar.db`: categories, occasions, and the per-day observance switches and exceptions.** They are small, per person, edited from the phone, and part of what the calendar means (an event's category colour; a birthday; whether the engine books on a given yom tov). As tables they replicate with no sync code (the change log triggers cover every table not on its excluded list), and they fall under the SQL whitelist test. Cost: one table and a one-time import of the JSON per store (the JSON kept as `.bak`), the routes unchanged; about one PR each.
2. **Vocabulary: rows too, in `calendar.db`, as its own step after (1).** It is the one store with two writer processes, and the backup needs it to correct speech while the PC is down. Cost: medium, because it is the store most likely to be hurt by a mistake (hand-curated, CLAUDE.md "None of it is test data"). Only the `Vocab` class's load and save would change (matching logic untouched), with a byte-for-byte round-trip test on a copy of the real file before the switch.
3. **Stay files:** the Ranker (one writer; a whole-document store with no reason to replicate), the logs (`trace_bus.jsonl` is the HUD's protocol; `llm_calls`, `offline_readings` and `label_feedback` are append-only and capped), and every per-machine file (`users.json`, `sessions.json`, `devices.json`, the device secret, `host.json`, `location.json`): sessions and secrets must NOT travel between machines.
4. **Out of scope here:** the other three SQLite files are already rows; whether the backup should carry them too is a sync question, not a storage one (TASKS).

**The ask:** yes or no to (1), and separately to (2). A yes to (1) starts with categories, the smallest.

**ANSWERED 2026-11-30 (Gil): yes to both** — *"Fine by me, can have orm or pydantic classes around them accordingly."* (1) then (2), in that order, vocabulary as its own step with the round-trip test first. Each moved store gets a pydantic row model (the project's existing typing tool; an ORM would be a second way to reach one SQLite file), validating what goes in and comes out. Starts with categories.


Five, added 2026-09-14 after an audit reconciled every planning doc against the
code. The previous text here read *"nothing open"*, which had been false for a
while: three of these were sitting in other documents marked "for Gil" and had
simply never been moved in front of anyone.

**Q24 — unknown-word confirmations: default ON?** `REAL_SPEECH_PLAN.md`
Phase 2. A fast-path title containing a word that is not English, not in the
vocabulary and not a known name ("Poe Konaight") would be OFFERED through the
confirm gate with the vocab's phonetic guess, instead of committed in 400 ms.
Built on `engine.confirm_unknown_words` either way; the default follows Q22
(ask, don't guess). A no here flips the default, nothing else.

**Q25 — is the real-usage board the primary direction-setter?** Phase 1
replays the 95 real commands with Gil's corrections as gold. CLAUDE.md already
ranks real usage above every board; ITERATION_PROTOCOL says direction comes
from "the training pool". This asks whether that pool is now the history —
with the corpus boards as regression floors. It is NOT the synthetic
realspeech dataset that was dropped; it is the data that already exists.

**Q26 — Phase 4: the TITLE EXTRACTOR is ANSWERED (2026-09-20, see the log):
rewrite it properly.** The TEMPORAL RESOLVER half stays open — not started
without a yes. Both inside `rule_parser.py`, contracts untouched.

**Q28 — ANSWERED 2026-09-20, see the log below.** Found 2026-09-19 while
closing the front door's title leak. *"book team meeting tomorrow at 7"* is
**19:00 on the fast path** (`rule_parser._pick_business_hour_time` prefers PM
for 1–7, and `_extract_temporal`'s post-process bumps 1–7 to PM unless a
morning word is present) and **07:00 in `decompose_validate`** (its conventions
table, your ruling of 2026-09-08: *bare hour 1–6 is PM; 7–8 is PM only with
evening words — "gym at 5" is not 5am*). The same sentence gets a different
answer depending on which path routes it, and the deep path's validate never
sees the fast path's value to correct it (on the fast path it receives the
intent's title alone). One ruling — is 7 an evening hour by default, or only
with evening words? — and the losing reader is aligned as an implementation
fix and measured on the FastRule product-shape board's `explicit time right`
line (79.5%, n=527, train). **Answered and built 2026-09-20** — the ask, and
the deep reader aligned to the fast one.

**Q17 — Snooze: keep or kill?** It is the ONE notifications phase-5 item with no
ruling. The phase is the phase-5 row of `DOCUMENTATION/NOTIFICATIONS_PLAN.md` (kept at the tag `engine-lab-2026-12`, see `retired/README.md`)
(*"snooze action"*), and everything else there has an answer — the Live
Activity card shipped, LaunchAgent detachment is Q4, lead times Q5, Shabbat
suppression Q6. Snooze has none, and nothing has been
built against it: `grep -ri snooze` over `assistant/` and `MACalendar-iOS/`
returns zero hits (checked 2026-09-14; the only repo hits are two doc lines and
the intent names in an external-dataset survey). The phase cannot be closed
while it is undecided, so it is a yes/no, not a design question.

**Q18 — where does an enumeration header's COUNT live, and does `other` carry
it?** Raised inside segmentation's own docs, marked "for Gil", never moved here —
so these have not actually been in front of you. **They are one decision, not
two.**

You already ruled the count MATTERS (`segmentation/PLAN.md:482`, 2026-09-09:
*"well the two tasks part is important"*), which reverses the dataset's reading:
for *"two tasks due tomorrow buy groceries and return the book"* the gold drops
`two tasks`, and it should not — a header that says "two" is free supervision for
the item count, which is exactly what the cut is trying to get right. What is
undecided is WHERE it goes, because it belongs to neither item's action:

| option | cost |
|---|---|
| keep it in the first item's action | makes `two tasks due tomorrow buy groceries` a title |
| a new field on `Item` (`count_hint`) | a contract change, and the next stage is built on the current shape |
| its own item with a fourth `tag` value (`other`) | your own idea from the tag-question ruling — and it makes the two questions ONE question |

All three are contract-level, which is why nothing was patched. **5 rows** are
affected, so nothing is urgent — but the `enumeration-header` trap sits at 0.0%
and stays there until this is answered (`PLAN.md:455-505`, `ARCHITECTURE.md:69`).
Note this is a STRUCTURE question, so the 2026-09-14 partial lift of the
segmentation freeze (logged below) does **not** cover it; it needs this ruling
either way.

**Q19 — which layer owns the event-vs-task call?** (Engine audit P10,
`ENGINE_AUDIT.md:518-543`, kept at the tag `engine-lab-2026-12`, see `retired/README.md`.) Four independent deciders today, re-verified
2026-09-11 and still true on 2026-09-14: `_kind_of` in `old_seg/segment.py`,
`_lexicon_kind` and `tag` in `fastseg.py`, `_kind_for` in `fastrule/objects.py`,
and the learned `KindFeatures` in `intent/classifier.py`.

**The obvious unification is already refuted by measurement**, which is why this
is a decision and not a cleanup: rebuilding `KindFeatures` on segmentation's
"proven" regexes regressed **kind macro-F1 82.6 → 80.5 on the classifier B-set
test half** — the union of both feature sets scored 81.4, also worse — and was
reverted (F13's ACTUAL entry, `dataset/RESULTS.md`). Meaning: the four readers
are not interchangeable, and collapsing them to one costs accuracy. What is
missing is not a merge, it is a statement of which reader is AUTHORITATIVE for
which decision. The live asymmetry: segment's conventions (the reminder rules, the
"calendar invite" rule, the encounter-verb rule) exist only on the deep path, so
FastRule cannot consult them at all.

**Q20 — `engine-component-folders`: merge, rebase, or abandon?** 34 commits of
finished, tested engine work — FastRule phases B and C, LLMJudge's `rewrite.py`
(286 lines, against `return None` on HEAD), Label's two learned classifiers, and
the accessor move into `engine/llm.py`. It diverged at `46f7967` (2026-09-09) and
HEAD has gone its own way since: `git rev-list --left-right --count
HEAD...engine-component-folders` returns `50 34` (checked at `c7f1b11`,
2026-09-14). Both sides touched the same files for different reasons, so this is
a judgement call, not a mechanical merge.

**The disk-failure risk is closed** — it was unpushed when the audit found it,
and has now been pushed: `origin/engine-component-folders` is at `8fac94d`.
What remains open is only what to do with it. Until that is answered the cost is
concrete: anyone told to "start FastRule phase B" writes it a second time and
loses the two real defects the branch's 32 tests already caught.

**Q21 — the fast-path fence vs. the checkpoint retrospective.** STATUS.md's
user-gated backlog bullet fences fast-rule mining: *"add fast-rule-parser rules
mined from the user's real data + the dataset. Only on Gil's explicit say-so,
and only after the deep track is improved."* The retrospective now points
straight at the fenced thing. On the **sealed 300, count-correctness, split by
which path `main` took**: the 130 rows it routes FAST score **93.1%**, the 170
it routes DEEP score **65.3%** (the checkpoint sweep's matched-rows table in
`dataset/RESULTS.md`). The cheap deterministic path is 28 points ahead of the
expensive one, which inverts the premise the fence was written under, and
`RECOMMENDATIONS.md:34-39` calls raising fast-path coverage the highest-leverage
lever available.

Two things constrain the answer rather than settle it, and both should be read
before you rule:

- **Those numbers may not choose the work.** Every row in that table is
  `split:"test"`. The leakage rule binds (`RESULTS.md`, "THE LEAKAGE RULE
  STILL BINDS"): it is a REPORT, not a direction. The legal re-derivation is
  `fastrule-v1` vs `main` on dev-fast-250, which is freely mineable — and that
  re-derivation is the first real cost of saying yes.
- **Half of it may already be permitted.** A yes is mostly threshold and gate
  CALIBRATION, which the 2026-09-14 partial lift below allows as implementation
  work inside FastRule. What the fence names explicitly is MINING new rules from
  your real data. Those are different jobs; say which side calibration falls on.

**Q100 — To-do tags (TASKS 72): keep the five built-ins, and is a SECONDARY tag wanted?** (filed 2026-11-30, dev run.) `DOCUMENTATION/TODO_TAGS_TAXONOMY.md` read the to-do history (aggregates only, `scripts/todo_tag_census.py`): 127 to-dos in the September backup, 6 in the live calendar. Groceries is 80 of 127; Errands, Work, Coursework and Personal 15 together; three custom tags 12. **Two tags on a to-do happened once.** The keyword rules agree with the kept tag 87 times in 88 when they guess, and make no guess on 32. **Recommended default:** keep the five built-ins plus the user's own as the primary set (nothing in the data asks for a new class); put the effort into the 32 with no guess (the learned tagger's job, 72c-d); and build the secondary tag of 72b as an option that is OFF by default, since the history used it once. A yes takes 72b on that default; a "yes, secondary on" or a list of new classes changes it.

**ANSWERED 2026-11-30 (Gil):** the built-in tags stay as they are; the second tag is **ON by default** — *"Allow secondary tag if the probability without looking at the primary tag is high enough (can finetune this threshold) and default on; make sure intuitive where the switch is to configure."* Built: the first tag is decided as before; a second is the best OTHER tag whose own one-vs-rest score reaches `todo.second_tag_threshold` (default 0.6, 0.3-0.99), never conditioned on the first. On the history (127 to-dos, a probe) 0.5-0.8 gives one second tag in 127, as the user chose once. The switch and the threshold sit together in Settings ▸ Tasks on both apps.
**2026-12-01 (Gil): default OFF for now.** The 72c board (generated rows, unseen-subject TEST split) found half the second tags wrong and no real two-tag row caught; on again once the retrained tagger (72d) shows better on that split.

## Answered (log)

- **2026-09-17 — Q23: the lock-screen card is the day's AGENDA, not a
  countdown** (Gil). Both designs were built, rendered side by side and put in
  front of him rather than argued about; he rejected the countdown outright
  (*"Option A is against what i want"*) and chose the agenda (*"option B where
  it shows day agenda and dynamically has a light over the current event is much
  better"*). `app-features` merged into `main` on that ruling; the countdown's
  `Text(timerInterval:)` / `ProgressView(timerInterval:)` are gone.

  Worth keeping for the next time two branches solve the same complaint: the
  countdown had been PATCHED the same day, on his feedback to remove an
  "elapsed" label — because the agenda rewrite was sitting on an unmerged branch
  and the card on his phone was still the old one. The feedback that looked like
  "fix this design" was probably "this is the wrong design", and only showing him
  both settled it.

  Three behaviours came with the choice, all his words:
  - **A cleared card stays cleared** — *"if i clear it, it shouldn't reappear"*.
    Until 06:00 the next morning.
  - **06:00 respawn** — *"It should respawn everyday at 6am"*. Best-effort:
    `BGAppRefreshTask` is a request, not a timer, and exactness would need an
    APNs push this project will never have. Recorded as a limit, not hidden.
  - **Its own switch** — *"can also make it respawn or shut off with a toggle
    button in the settings"*, and shared with the Mac so the two screens cannot
    disagree.
  - **Look** — *"make sure its doesnt look to ai generated, a liquid glass look
    would be nice"*. Real `.glassEffect` on iOS 26, hand-built material below it.

  **LOCKED, 2026-09-18** (Gil, on seeing the agenda card land on his phone:
  *"Its good make sure in md file it doesnt get changed unless i request"*).
  The card's SHAPE is settled: today's remaining agenda, current event picked
  out by a glow, no countdown. Do not redesign it, do not reintroduce a
  ticking number, and do not "restore" the countdown because a complaint
  about the card sounds like it wants one — this ruling is what a complaint
  should be read against. Only Gil asking reopens it. Fixing a bug in the
  agenda card is not a redesign and needs no permission.

  **2026-09-23, inside the locked shape (Gil asked).** His screenshot: the
  card "when filled longer than whats in it, looks wonky and akward — should
  be scrollable within". It was clipped: iOS cuts a lock-screen Live Activity
  at 160 pt and the card drew up to five ~56 pt rows. A Live Activity cannot
  scroll (no gestures, buttons only), so the agenda now shows TWO rows and a
  "1–2 of 5 ⌄" button that steps down the day — still the agenda, still the
  glow on current and next, no ticking number. He also asked how the card
  updates: it rolls itself one step at its stale date, and the background
  refresh is asked for at each boundary; exact updates with the phone locked
  would need an APNs push, which is put to him rather than assumed.

  **2026-12-21, inside the locked shape (Gil asked).** *"we should still have my
  normal calendar objects showing in the notifications."* His last event had
  ended, so only the Shared page was left and his own calendar looked removed.
  His own page is now always first: when the day is over it says "Nothing more
  today" and names the next event within a week. Shared stays separate, after it.

- **2026-09-17 — Q22: a RANGE date is asked about, never guessed** (Gil). What
  should `"book yoga class next week"` mean, when the recogniser hands back a
  span (21–28 Sep) and not a day? Options put to him were: take the soonest day,
  take it uniformly, keep deferring, or ask. He chose **ask** — the day is
  resolved and then OFFERED through the existing confirm-create gate (Q9), from
  the fast parse with no model call.

  Consequences, because this one changed a metric as well as a behaviour: a
  create with a range date no longer commits silently, and an update or delete
  with one does not execute at all (`range-date-target`, a REFUSAL) — acting on
  a day the speaker never said is the destructive guess the project already
  rules out. The FastRule board deliberately EXCLUDES range phrases from its
  date metric ("no single right answer"), which is why this needed a ruling
  before it could be scored at all.

- **2026-09-17 — Q4/Q5/Q6 RE-RULED for notifications** (Gil). All three had
  been answered on 2026-09-06 and two docs still called them blocked; these
  supersede those answers. **Q6 is a reversal**, and of a ruling confirmed
  twice.

  - **Q4 — Mac reminders with the calendar closed: ALWAYS SHOW.** *"Always show
    unless user has it turned off in settings or cleared it on lock screen."*
    The 2026-09-06 answer made this an option defaulting to **off**; the
    default now flips to **on**. Dismissing on the lock screen counts as the
    user clearing it, and is not a reason to re-show. Still unbuilt: it changes
    the launch model (a LaunchAgent, `--reload`, HUD lifetime, shutdown
    ownership), which is why it was opt-in before — now it is on, that work is
    on the critical path rather than behind a switch.

  - **Q5 — default lead time: 0.** The 2026-09-06 answer said "per category",
    which is the MECHANISM (`resolve_lead`: event override → category
    lead/mute → fallback) and is unchanged. What changes is the FALLBACK at the
    end of that chain: 0, i.e. fire at the event's start time. A category with
    its own lead still wins.

  - **Q6 — Shabbat/yom tov suppression: A SETTING, not a rule.** *"This
    filter/block is controlled in settings by toggling on/off."* This
    **reverses** 2026-09-06 and its 2026-09-11 re-confirmation, both of which
    said suppress entirely and called the alternative "closed, not deferred".
    It is now the user's choice, defaulting to suppress (the shipped
    behaviour, so nobody's phone changes under them).

    **Scope: notifications only.** It does NOT touch the engine's observance
    rules — a series still skips Shabbat and yom tov, a one-off inside them
    must still be leyning, a meal or davening, and nothing is skipped when
    observance cannot be computed (CLAUDE.md, "Recurring events"). Those govern
    what is CREATED; this governs whether a reminder for something already
    there is allowed to ring.


- **2026-09-16 — Q14 REVERSED ("buy apples and eggs" is now ONE task).**
  Found while investigating a FastSeg v2 rebuild: `c_npdecoy_buy_two_items`/
  `c_npdecoy_buy_two_party` still gold "buy shampoo and apples" as ONE item,
  directly contradicting Q14 (2026-09-07, below) — which ruled the opposite
  and explicitly said those same families needed relabelling to split. That
  relabelling was never done; the dataset has been sitting in a half-migrated
  state for 9 days, and what looked like "two independently-authored template
  families disagreeing by accident" was actually one incomplete migration.
  Asked directly, twice — the answer changed once Q14's existence and its own
  unfinished relabelling instruction were surfaced, so record BOTH turns
  rather than only the final one: first, unprompted, *"I think its one action
  so should be one action and then the validate_decompose step should handle
  the recurrence (test there and note if need to fix it later)"*; then, shown
  the Q14 conflict directly and asked to choose between finishing Q14 (relabel
  the decoys to split) or reversing it, chose **"Reverse Q14 — one action
  really is one item now."**
  **The ruling, stated plainly: a shared verb applied to a bare, coordinated
  NOUN-PHRASE object list is ONE atomic segmentation item** — "buy shampoo
  and apples", "pick up envelopes and sellotape from the stationers", "buy
  eight sticky notes, apples, and printer paper" — regardless of item count
  (2 or 3+) or whether the objects are generic (groceries) or named
  (calendar entries: "put in the site inspection and the safety briefing").
  If a downstream stage genuinely needs N separate records for N objects,
  that is `decompose_validate`'s job, the same way `_expand_enumerations`
  already treats "walk the dog at 9 and 2:30" as one conceptual ask with
  multiple times, expanded downstream of CUT — not segmentation's.
  **This does NOT touch `wrapper-phrase`** (SPEC.md's own separate,
  already-correct MUST-NOT-SPLIT rule for "add buy milk and buy bread to my
  list" — one verb, one shared destination, already never split) — the two
  traps were independently correct and incorrect respectively; only
  `list-of-things` reverses. **14 rows corrected** across
  `list-of-things-collect`, `list-of-things-source`, `quantity-not-time-
  order`, `quantity-not-time-grab`, `c_threeask_ttt_2`, one `leading-edge-two`
  row, one `as-well-as-plain` row, and two rows already misfiled inside
  `nosplit_traps.jsonl` despite having 2-item gold (`wrapper-phrase-to-my-
  list`/`wrapper-phrase-onto-the-calendar` — a separate, independent
  confirmation this was a real bug, not a judgment call: those rows were
  already living in the "must not split" file with gold that split anyway).
  `SPEC.md`'s trap table and this file both updated in the same change;
  `assistant/engine/segmentation/datasets/*.jsonl` corrected directly, not
  regenerated, since these are hand-authored/hand-curated trap rows.
  FastSeg v1's code is UNCHANGED by this — only the gold moved — so this
  is a pure "how much of the residual gap was actually a gold problem"
  measurement, not a new fix.

- **2026-09-14 — Real-speech dataset: DROPPED.** Gil, verbatim: *"dont do the
  real speech dataset then."* The BUILT ARTEFACTS STAY on disk —
  `dataset/realspeech/realspeech_1200.jsonl` (1,200 rows, 794 KB), `banks/`,
  `REALSPEECH.md` — and what is dropped is FURTHER WORK on it.
  **Recorded here because it was nowhere in the repo**: the 2026-09-14 audit
  went looking for this ruling and found no trace of it anywhere — while the
  **Baseline** line of the open Cycle B prediction in `dataset/RESULTS.md` still
  quotes *"realspeech faithful/test — handled 70.3%, correct-on-handled 85.9%,
  explicit time right 96.2% (n=26), 0 destructive"* as a live baseline. Anyone
  reading RESULTS.md on its own would have picked the work straight back up —
  which is the failure this log exists to prevent.

- **2026-09-14 — Segmentation freeze: PARTIALLY LIFTED.** Gil, verbatim: *"well
  segmentation as long as the structure remains the same, and just fixing
  implementations then its fine. same for fastrules."*

  So: **IMPLEMENTATION fixes inside `assistant/engine/segmentation/` are
  ALLOWED**, and inside FastRule too. **STRUCTURE and DESIGN changes are not** —
  the stage's shape, its I/O contracts, the `Item` tag set, what a cut means.

  **This supersedes the blanket gloss the docs carry.** `TASKS.md` reads *"no
  edits to `assistant/engine/segmentation/` at all while FastRule and LLMJudge
  are the work"* — that is now too strong. The 2026-09-09 quote it rests
  on (*"for now segmentation we leave, I don't want to edit or make changes
  there"*) stands as the DESIGN freeze it always was.

  **It also settles the two "freeze breaches" the audit flagged — they were never
  breaches.** `8fa8e72` (2026-09-11) changed 9 lines of
  `segmentation/fastseg/fastseg.py` as part of three known-wrong-answer fixes, and
  its own commit message banks the check: *"MEASURED, both sides of the
  segmentation change: exact-set 76.6%, right item count 85.3%, item F1 94.6%,
  over-split 46 / under-split 108 rows — IDENTICAL."* `b7687ea` (2026-09-13)
  added 25 lines to `segmentation/llmseg/llmseg.py` wiring it into the new LLM
  call log. Both are implementation; neither moves a contract. **No re-measure is
  owed on the freeze's account** — though `segmentation/experiments/RESULTS.md`
  was last written 2026-09-08, so 8fa8e72's identical board lives only in its
  commit message.

  **What the lift does NOT change:** the ORDER OF WORK. FastRule → LLMJudge → Gil
  decides (`TASKS.md`'s FROZEN note) is a separate ruling and is untouched, so
  `PLAN.md` §0's queue — 3b's under-split compounds, the LLMSeg re-test, §8.3's
  injected date floor, `old_seg`'s retirement, the `other` board — is still
  queued rather than open season. And Q18 above is a STRUCTURE question, outside
  the lift.

- **2026-09-14 — Standing preference (not a question, but it is the tiebreaker):**
  Gil, verbatim: *"i don't really want to make structural changes if i don't have
  to."* When a fix can be made inside a stage's implementation OR as a structural
  change, the implementation is the default and the structural change has to make
  its own case. It is why the segmentation lift above is scoped to
  implementations, and why Q18 and Q19 are parked as decisions rather than picked
  up as work.

- **2026-09-13 — The checkpoint retrospective's fourth recommendation: DROPPED
  as not relevant** (Gil). That was the A/B of the segmentation swap via
  `MACALENDAR_SEGMENTATION`; it is not to be run. **Three recommendations
  survive**, and they are the live queue out of the retrospective
  (`DOCUMENTATION/experiments/checkpoints/RECOMMENDATIONS.md`): the
  not-found-recheck gate, fast-path coverage, and the `llm_ms` recording gap.
  Logged here because that folder is reachable from almost nothing, and the
  ruling would otherwise survive only as a parenthesis inside the file it edits.

- **2026-09-11 — Q13 (fast commit on a compound)**: the carve-out is FINE —
  Gil: *"Q13 seems like that is fine."* `_parse_covers_the_compound` STAYS:
  when the rule parser has itself read every ask (intent count >= ask-joiners
  + 1) FastRule commits, even though layer 0 called the row non-atomic. Layer
  0 keeps reporting "compound" honestly — that is its board, and it is the one
  that improved — while ROUTING is allowed to act on a complete answer. The
  cost of the alternative is what decided it: deferring all 129 such commits
  would throw away 103 correct answers into a ~35 s deep pass, and lose them
  ENTIRELY when Ollama is down ("book gym on tuesday at 7am and remind me to
  buy milk" produces nothing on the deep track with the model unreachable,
  where fast produced both records). So `fastrule_shape`'s non-atomic defer
  rate stays ~78.2% rather than 95.6%, and that gap is a known, chosen
  reading of the board rather than a defect to chase. **Do not "fix" the
  defer rate by deleting the carve-out.**
  *Re-confirmed by Gil 2026-09-14 and still wired:* `_parse_covers_the_compound`
  is at `assistant/engine/fastrule/fastrule.py:188`, consulted at `:268`.

- **2026-09-19 — Q28 (A PHRASE IS LEARNED FROM A CORRECTION, NOT DERIVED FROM
  HISTORY)**, Gil. He asked first for a hidden two-word vocabulary built
  automatically from the one-word entries — *"looking at the one word finetuned
  vocab add the logical combinations of words"* — then asked the better
  question himself: *"is it worth building it, or allow user to fix two word
  phrases that we aren't sure about and can save those two words as one word?"*

  **BUILT THE DERIVATION FIRST AND MEASURED IT, WHICH IS WHY THE ANSWER IS
  CERTAIN.** Phrases were derived from his own event titles, to-do titles and
  command transcripts (296 strings), keeping only bigrams anchored on a
  vocabulary word — observed, never invented. It produced 33 phrases and
  CANNOT REACH THE MOTIVATING CASE:

      "poker night" appears correctly in the 296 sources:  False

  That is not a gap in the implementation, it is the shape of the idea. The
  derivation learns from transcripts that were ALREADY RIGHT, so a term the
  speech model always mangles never appears correctly in the history to be
  derived from — it is structurally blind to exactly the terms that need it.
  The derivation was reverted rather than shipped alongside; 33 phrases of
  unproven value plus a module is not worth carrying to solve a case it
  provably cannot solve.

  **THE CORRECTION IS THE RIGHT SOURCE** because it is the only one that knows.
  `learn_from_edit` now learns a MULTI-WORD span as ONE term with ONE alias.
  Before, it discarded a correction whose word counts differed — which is the
  commonest shape of boundary damage, "pokernight" (1 word) for "poker night"
  (2) — and learned an equal-count one as SEPARATE aliases, hanging "konaight"
  on the common English word "night" where it could fire on anything. Capped
  at four words a side: a name or a piece of shorthand, not a clause.

  Measured, with the multi-word matching shipped the same day: all four of
  "pokernight", "poe konaight", "bar rista course" and "sue dough coup club"
  are learned from one correction and repaired on the next occurrence —
  including "poe konaight", which nothing else reaches.

- **2026-09-18 — Q27 (A DAYPART DOES NOT DECIDE THE KIND — THE VERB DOES)**,
  Gil, after being shown the corpus evidence against reversing Q15 wholesale.
  Q26 had implied dayparts become events; measuring first showed that would be
  wrong, and Gil agreed.

  **What the corpus actually says.** Bare-daypart atomic rows split 355 EVENT /
  72 TASK — and the split is not about the daypart, which appears identically
  on both sides. It is about the VERB:

      gold EVENT   "schedule birthday dinner this evening"
                   "pencil in doctor's appointment at late afternoon"
                   "book standup this afternoon"   · "mark this evening as the moving day"
      gold TASK    "buy onions and index cards this afternoon"
                   "clean and organize the garage this morning"
                   "add book a flight to my todo list tonight"

  Scheduling verbs (`schedule`, `book`, `pencil in`, `mark…as`) make an event;
  chores and purchases make a task. `fastseg.tag`'s `_CALENDAR_VERBS` /
  `_TASK_VERBS` lexicon already encodes exactly this and already gets **60 of
  72** of the task rows right, so nothing needed building.

  **Three reasons the reversal was refused.** A daypart is a RANGE, not a
  specific time — `PART_OF_DAY` maps `afternoon` to 12:00–17:00, so it fails
  Q26's own "specific time" test. It would have put "buy onions and index
  cards this afternoon" on the calendar as a five-hour block. And it would have
  relabelled 60 rows against their own evidence.

  **So Q15's OUTCOME stands and its REASONING is replaced.** Not "a daypart is
  a task" — that phrasing is what made it look like the largest mis-kind driver
  — but "a daypart does not decide; the verb does". Q26 is untouched: a stated
  CLOCK still makes it an event whatever the phrasing.

- **2026-09-18 — Q26 (WHAT PUTS SOMETHING ON THE CALENDAR)**, Gil, answering a
  restated set after Q25's first narrowing was wrong. **This SUPERSEDES the
  same-day narrowing below and REVERSES Q15's headline ruling.**

  Gil's principle: *"An event is something that you put on the calendar. So
  reminding me to do something at a specific time counts as an event."*

  | the sentence names… | kind | also a task? |
  |---|---|---|
  | a CLOCK ("at 14:00"), any phrasing incl. "remind me to" | **event** | yes, on the day |
  | a RANGE ("from 9 to 2:30") | **event** | — |
  | a DAYPART ("tonight") | **event** at the daypart's time | yes |
  | a bare DAY ("tomorrow"), no clock | **task** | — |
  | no time at all | **task** | — |

  **"Also a task" needs NO parser change and NO second object.** Gil: *"you
  have the auto sync, which would add the feed the cat... the task, which only
  is for today on that day."* `db.sync_calendar_to_todos(list_name="today")`
  already pulls the day's events into the todo list, upserting by
  `source_event_id` so a completion survives a re-sync. It is OFF in Gil's
  config (`todo.sync.auto_sync_on_open: false`) and it fires on GUI OPEN, not
  daily and not on the phone — so what is missing is a schedule, not a feature.
  The parser creates ONE object, the event, exactly as today.

  **Q15 IS REVERSED on dayparts.** It ruled "remind me to take the trash out
  tonight" a TASK and called the opposite reading "the single largest mis-kind
  driver: **499 of 609** on the FastRule test half". Gil now: *"there's a
  daypart, so we can put an event at the designated time that we said that
  tonight counts as."* `resolve.PART_OF_DAY` already carries the mapping
  (`tonight -> 19:00-22:00`), so the value exists; what changes is the KIND.
  **This is a large reversal and must not be implemented blind** — it is the
  biggest single kind rule in the corpus and needs its own measured cycle plus
  a dataset relabel, not a rider on the clock fix.

  **Q15's parenthetical is also wrong** — *"remind me TO <verb>" = task* — and
  with it 32 corpus rows that are gold=task while naming a clock or a range:
  `s_ct_task_with_time` (9, train), `c_recur_12` (12, train), `c_range_ct_1`
  (11, **sealed test half** — to be relabelled BY RULE, never by reading, the
  way `c_recur_7` was).

- **2026-09-18 — Q25 (A STATED CLOCK MAKES IT AN EVENT; a bare day decides
  nothing)**, Gil. *"Anything that has an AM or PM time, like 1 o'clock, 2.30,
  that is for sure an event. You can also make an additional task on top of
  that in parallel, but it's definitely an event. If we're just given a day,
  like on Friday, maybe it's an event, maybe it's a task — it depends on the
  context."*

  Two halves, and the second is as binding as the first: a CLOCK decides, a
  DAY does not. So a kind rule may key on a stated clock time and must not key
  on a bare date alone.

  The project already had this convention for one phrasing — `_ROUTE_OVERRIDES`
  routes "remind me about the dentist at 9am" to the calendar because "the
  clock time is the tell" — and the ruling generalises it. Extended to the
  need-to family the same day (f213ffb), measured 30/30 on the FastRule atomic
  gold with no counterexamples.

  **Measured size of the rest, so nobody over-reads it.** On 2,991 single-item
  atomic train rows the live tagger is 94.9%, and of its 152 kind errors only
  **17 turn on a clock** — 11 events read as tasks despite naming one, and 6
  gold-task rows naming one, which are now GOLD-WRONG under this ruling and
  need relabelling (all six are recurring-with-a-time, e.g. "review the
  contract daily at 8:30pm"). The other 135 have no clock at all and this
  ruling does not reach them.

  **NARROWED THE SAME DAY, because as stated it contradicted Q15** — which is
  also Gil's, and which rules that *"remind me TO <verb>"* is a task. Taken
  literally, Q25 would have overturned it and retired 42 corpus rows across two
  DELIBERATE families (`s_ct_task_with_time` — named for the proposition — and
  `c_recur_7`). Gil, shown the conflict: *"u decide just fix so there arent
  conflicts."*

  **The decision: a stated clock makes it an event, UNLESS the speaker used an
  explicit reminder frame.** "remind me to feed the cat at 14:00" stays a task
  — that phrasing is the speaker ASKING for one, and an explicit request
  outranks an inference. Everything else with a clock is an event, including a
  recurring one, so `c_recur_7`'s 10 clock rows were RELABELLED to
  `create_event` rather than left contradicting a standing ruling. That family
  is train-only, so no sealed row was read or touched.

  **Both tracks got the identical rule, and that was not optional.** The
  segmenter had a clock rule already but only inside its `event` branch, so a
  `task` verdict was never revisited; the front door had none. Giving it to
  only one made them disagree about the same sentence — `fastseg` calling
  "file the taxes every weekday at 3:45pm" an event while `_route_intent`
  returned create_todo — and the product-shape board charged the difference as
  8 wrong commits. With both aligned:

      kind accuracy, fastrule train (3,200)      94.2% -> 94.7%
      kind accuracy, realspeech train (450)      91.3% -> 94.2%
      correct-on-handled, FastRule product-shape 93.9% -> 94.4%
      harm                                       185 -> 173 (153 -> 141 wrong commits)
      handle-rate 78.1% -> 78.0%, DESTRUCTIVE flat at 28

  **The parallel task is NOT built.** Gil allows an event to also produce a
  task; nothing does that today, and it is a product change, not a kind fix.
  Filed, not started.

- **2026-09-18 — Q16 AMENDED: a bare shared DAY scopes over events; only a
  DEADLINE never does**, Gil. Q16 below said *"events never share at all"*, and
  `never` was too strong — it was written against deadlines and it caught plain
  shared days too. Measured with `scripts/dv_invariance.py`:

      "book the dentist at 3pm and the gym at 5pm friday"
          -> the dentist landed on TODAY

  Asked directly: *"should they both be on Friday? The answer is obviously
  yes."* So the rule turns on WHAT IS SHARED, not only on the item's kind — a
  marked deadline ("by friday") scopes over tasks and never onto an event,
  whose date is when it HAPPENS; a bare day ("friday") scopes over events,
  which happen on it, and is still withdrawn from a task.

  **WHERE THE REPORTED BUG ACTUALLY LIVES, which is not where it looks.**
  `_scope_trailing_date` never fires on that sentence: the two asks carry
  DIFFERENT time strings (`'today at 3pm'` vs `'friday at 5pm'`), so the
  "is this a copy of the owner's reference" guard skips it. The dentist gets
  today because **segmentation's `assign_times` distributes a LEADING day to
  every ask but a TRAILING day only to the ask it sits in** — the asymmetry
  Q16's own entry says *"stays exactly as it is"*. Today's ruling supersedes
  that. The `decompose_validate` amendment above is correct and implements the
  ruling, but it has **no measured effect on any board**, because the natural
  sentence never reaches the rule. The fix that changes the answer is in
  `fastseg.assign_times` and is filed in TASKS.md, not done.

- **2026-09-11 — Q16 (a trailing deadline is shared ONLY when it is EXPLICIT)**,
  Gil. "submit the grades and prepare the slides **by friday**" — the marker
  ("by", "before", "due") scopes friday over every TASK in the utterance. A bare
  trailing date shares nothing, and events never share at all: an event's date
  belongs to that event. Gil: *"if explicit add, otherwise don't, for tasks"* —
  and *"this should be what decompose_validate does, fixing the dates if
  possible from item type."* So it is a DATE rule keyed on `item.kind`, in the
  stage that already resolves dates, not a segmentation change. The asymmetry
  that prompted the question (segment shares only an OPENING date, never a
  trailing one) stays exactly as it is; this adds the explicit-marker case on
  top of it, downstream.

- **2026-09-11 — Q11: WITHDRAWN — the question was out of date.**
  `FASTRULE2_DESIGN.md` asked permission to build five components. They were
  built the same day it was written (4657fe9, 2026-09-07: "Rebuild: one object
  per component… v2 wired into the engine"), and the design was then superseded
  two days later by `assistant/engine/fastrule/PLAN.md` (2026-09-09), which
  reframes FastRule as a CONVERTER rather than a parser and supersedes the v2
  component split. Nothing was waiting on an answer. `FASTRULE2_DESIGN.md` now
  says so at the top; `fastrule/PLAN.md` is the live plan.

- **2026-09-11 — Q6 (re-confirmation): NO reminders for events inside Shabbat /
  yom tov**, Gil. Confirms the shipped default — suppress entirely; no
  pre-candle digest. The alternative is closed, not deferred. *(The original
  ruling is the 2026-09-06 Q6 entry below; this is the same answer asked again,
  not a split log.)*

- **2026-09-07 — Q15 (a DAYPART IS NOT A CLOCK TIME)**, Gil. "remind me to take
  the trash out tonight" is **a task to do in the evening**, not a calendar
  event. The pinned reminder convention turns on a real clock time ("remind me
  about the dentist tomorrow AT 9AM" = event; "remind me TO <verb>" = task),
  but `segment._CLOCKISH_RE` lists `tonight|morning|evening|afternoon`
  alongside actual times, so any remind-phrased errand with a vague daypart
  became a calendar entry. A daypart is a rough WHEN — it belongs in the
  task's due time, not in the decision of what kind of thing this is. This is
  the single largest mis-kind driver: **499 of 609** on the FastRule test half,
  383 of 418 on the personas.
  ~~Fixed in sprint cycle B.~~ **That claim is UNSETTLED as of 2026-09-14 and
  should not be trusted either way.** The 2026-09-14 audit called it unbuilt,
  citing `_CLOCKISH_RE` still listing the dayparts — but that regex lives only in
  `old_seg/segment.py:143-145`, and `old_seg` is NOT the live segmenter
  (`segmentation/__init__.py:49` defaults to `fastseg`, old_seg is one env var
  away). In `fastseg` the daypart words are tagged `date`, not time
  (`fastseg.py:96,192`). So the audit's evidence is against a module that does
  not run. Whether the LIVE kind decision still promotes a bare daypart to a
  clock time needs a measured check, which needs a run — **do not schedule a fix
  against this row until someone has measured it.**

- **2026-09-07 — Q14 ("buy apples and eggs" is TWO tasks)**, Gil —
  **REVERSED 2026-09-16, see the top of this log.** Kept verbatim for the
  history: same action, separate items ("buy eggs", "buy apples"). This
  settled a contradiction the atomizer board found between our own
  documents: `decompose.py` and `list_split.py` split shopping lists;
  `assistant/engine/fastrule/datasets/DATASET.md` labelled them one task
  titled "apples and eggs". The CODE was right. Every over-split in the
  FastRule test half was this disagreement and nothing else — so those
  were never defects. **The dataset's np_decoy families need relabelling**
  (a list of things for one verb = one item PER THING); the genuine
  never-split case is a list of PEOPLE or a shared object ("meeting with Tal
  and Sam", "wash and fold the laundry"). **The relabelling was never done,
  and by 2026-09-16 the ruling itself had changed — see the top of this
  log.**

- **2026-09-07 — Q13 (non-atomic behaviour is DIAGNOSTIC, not a target)**, Gil.
  *"I just want to see that it succeeds on recognising and executing well on
  atomic items, and we can decide what to do with non-atomic which is run
  through anyway and pass that to the next stage and let the engine decide."*
  So: the PRIMARY metrics are atomic handle-rate and correct-on-handled;
  FastRule's atomicity call is information handed upward (the REFUSAL /
  STRUCTURE / INCAPACITY contract), not a verdict it must get right alone.
  The non-atomic bucket is reported as three outcomes — covered (acceptable,
  and the only path that survives the LLM being down), half-executed (the real
  defect), deferred — with no single "violation" number. `_parse_covers_the_
  compound` stays. *(Refined on 2026-09-11 — see the top of this log.)*

- **2026-09-07 — Q12 (the retry loop must CHANGE the input, and the LLM is the
  last resort)**, Gil design ruling. Two parts. (a) **Determinism rule:** when
  the crosscheck loop-back re-enters an atomic item, FastRule must not be
  asked the same question twice — identical text gives an identical verdict by
  construction, so a re-run on unchanged text is wasted work. On re-entry,
  either the item's text differs from the attempt that failed (the LLM stages
  rewrote it) or FastRule is SKIPPED for that item. (b) **Escalation rule:**
  after the retry budget (3) is spent on an atomic item, the final attempt
  belongs to the LLM — it creates the event/task directly rather than
  deferring to a deterministic parser that has already failed on that exact
  text. Implementation: per-item attempt fingerprints on EngineState;
  generate consults them before calling FastRule. ~~Deferred until the
  in-flight sealed run finishes (engine files are read-only during a
  measurement).~~
  *State on 2026-09-14:* **(a) is wired** — `state.asked_fastrule`
  (`engine/state.py:189`), consulted at `fastrule/objects.py:282`. **(b) I could
  not confirm.** The field it would need, `state.retries` (`state.py:176`), is
  reported by the 2026-09-14 audit as written and never read.

- **2026-09-07 — Q10 (Stage-2 routing becomes TWO tiered subsystems)**, Gil
  design ruling. (1) KIND — event vs task; (2) OPERATION — new/edit/remove/
  complete/query. Each is rules-first (regex/tables/pinned conventions answer
  when confident — trivial cases stay trivial and Gil's rulings stay
  sovereign) with a small logistic-regression model as the fallthrough when
  rules aren't confident. Action = kind × operation, composed. K1 is the KIND
  subsystem's model (proven 99.0/98.5); K3 is the OPERATION subsystem's model
  (labels free in dataset B). A rules-vs-model disagreement is an abstain
  signal. Implemented in the lane (F-batches), integrated at F15.
  *Related open question:* the KIND half now has four readers — see **Q19**.

- **2026-09-07 — Q9 (interrogative creates → CONFIRM PROMPT).** "should i add
  yoga to my calendar tomorrow?" must neither auto-create nor be silently
  dropped: the client pops a box with the parsed proposal — yes creates it, no
  discards it and the memory record marks it declined. Same response-contract
  pattern as the transcript-edit gate (`needs_edit` + `supports_edit`): the
  server sends a proposal payload only to clients that declare
  `supports_confirm`; older clients keep today's behavior (deep decides). The
  dataset's interrogative families relabel to expect a PROPOSAL, not a create —
  labels follow product. → *Implemented:* the confirm-create gate
  (`parse: "confirm_create"` + `proposal`, `POST /voice/confirm`, Mac Add/No
  box, iOS alert) — FEATURES.md and ENGINE.md carry the detail.

- **2026-09-07 — Q8: APPROVED — "can try the q8 idea."** A small logistic
  regression over hand features for the event-vs-task kind decision, fit
  offline on dev labels, deterministic at inference. Ships only if it beats
  the regex family in a measured cycle; negative result gets banked too.
  *(The negative result was duly banked: F13, kind macro-F1 82.6 → 80.5 on the
  classifier B-set test half — see Q19.)*

- **2026-09-06 — Q7: object-based restructure APPROVED — with the acceptance
  criterion in Gil's words: "the logic doesn't change at all nor should the
  results, should just be cleaner." All three recommendations confirmed:
  (1) pure refactor first, cycle 10 separate; (2) `run_transcript` stays as a
  shim; (3) shared Component interface. Verification bar: full test suite
  green + a behavior-identical confirmation run against the era-2 baseline
  before merge.**

- **2026-09-06 — Q1: dated "I need to <meet/talk>…" = EVENT.** Implemented same
  day: `_NEED_ENCOUNTER_RE` in segment's pinned-kind rules (encounter verbs +
  date/clock ⇒ event; errands and undated encounters unchanged) + unit tests.

- **2026-09-06 — Q4: Mac reminders with the calendar closed = a notification-
  settings OPTION.** Queued in TASKS (app stream): settings toggle first, the
  LaunchAgent detach ships behind it, default off.
  *Still UNBUILT on 2026-09-14, and unblocked since the day it was answered* —
  two docs kept calling it blocked on this very question.
  `calendar_ui/settings_dialog.py:220-266` has exactly four notification
  controls (pre-event enable, default lead, spoken heads-up, observance hold) and
  none is this one; there is no launchd plist for `assistant.api` anywhere in the
  tree. It is LARGE because it changes the launch model (`--reload`, HUD
  lifetime, shutdown ownership), which is exactly why you made it opt-in.

- **2026-09-06 — Q5: default lead time = PER CATEGORY.** Matches the built
  mechanism (`resolve_lead`: event override → category lead/mute → fallback);
  the per-category leads in notification settings are the primary surface.

- **2026-09-06 — Q6: events inside Shabbat/yom tov get NO reminders.** The
  shipped suppress-entirely default is confirmed; no digest. *(Asked and
  answered again on 2026-09-11 — see above.)*

- **2026-09-06 — Q2 shipped without needing an answer**: the observance
  checkbox is in the Mac settings dialog (243d99f), persisted via
  config_store — and building it exposed that `observance.enabled` was
  silently DROPPED by pydantic (`ObservanceConfig` never declared the
  field), so the yaml flag never reached `is_enabled()`; only the env
  override worked. Field declared + pinned by test.

- **2026-09-06 — Q3 withdrawn** (API key): the model sims ran through Claude
  Code subagent workers, no key needed; the experiment is closed on partial
  data (llama beat both drop-ins — `dataset/MODEL_COMPARISON.md`).

- **2026-09-05 — Old-brain comparison**: Gil doesn't care about it; the
  questions that matter are "is the new system better, and can it get
  better?" → answered in chat (yes / yes); vs-old numbers stay incidental.

- **2026-09-05 — Invention vs missing**: balance both, F1-style. →
  *Implemented:* item-level micro precision/recall/F1 in the harness
  (`_prf`), reported per run + by complexity + untuned sub-slice.

- **2026-09-05 — Overfitting the subset**: authorized to resample a fresh
  same-size slice and mark it in the log. → Standing policy in the protocol.

- **2026-09-05 — Shabbat gating in tests**: turn off via a user-controllable
  flag; replays must simulate each row's recorded timestamp. → *Implemented:*
  `observance.enabled` + `MACALENDAR_OBSERVANCE` env override standing down
  both gates; the harness freezes each replay at the row's `ts` (freezegun).

- **2026-09-05 — Separate task lists**: no — lists stay Today/General plus
  tags. → Queue #6 closed; "create a new list" dataset rows are accepted
  convention losses.

- **2026-09-05 — Merging**: fold the loop branch into `main` every few
  graduated cycles. → Standing policy in ITERATION_PROTOCOL.md; first merge
  done (@ a425ca2).

- **2026-09-04 — Date-only occasion reminders**: calendar events. → Cycle 2.

- **2026-09-20 — Q29 (A CALENDAR CREATE OVER A LIST OF THINGS IS SEVERAL
  EVENTS, AND THE DEEP ENGINE REWRITES IT ONE CLAUSE PER THING)**, Gil.
  Asked how the engine handles *"on friday create an event for X, Y and Z"*,
  he was shown the Q14 answer — one event titled with the list — and ruled:
  *"if the decompose_validate fails to split into three items with same date,
  the deep engine should rewrite for example given original — 'on friday
  create an event for dentist, haircut and gym' — it should rewrite something
  like 'on friday create an event for dentist and on friday create an event
  for haircut and on friday create an event for gym', or similar situations
  for other problematic."*

  **What it settles.** Q14 stands for SEGMENTATION — a shared verb over a bare
  noun list is still cut as ONE item, and the segmentation gold is not
  relabelled. The count is corrected downstream: LLMJudge raises
  `coordinated_subject` on one `create_event` whose words list three or more
  things (`coordination.noun_list`), routed REWRITE like `ungrounded_subject`,
  and `rewrite.expand_list` builds X1' by copying the shared time, head and
  tail around each member — every word the speaker's, so the grounding guard
  passes by construction — and the loop re-enters segmentation, which cuts on
  the " and " seams it just wrote. FastRule's `Atomicity` declines the same
  shape as `list-title` (STRUCTURE) so the one-event reading is never
  committed fast. A pair is one thing ("wine and cheese"); attendees
  ("with sam, alex and jordan"), a timed enumeration and a list of verbs are
  not lists of things. To-do lists are untouched: `decompose_validate`
  already multiplies those.

  **Reached, no model call.** From a Wednesday clock, the exemplar yields three
  `create_event` rows dated 2026-09-11 in one round; beside a second ask
  ("… and remind me to call mom") the to-do is frozen and kept.

- **2026-09-20 — Q30 (THE LOOP-BACK HAS TWO TIERS: CODE FIRST, THEN THE MODEL
  WRITES X1')**, Gil. Told that X1' had been built without a model since
  2026-09-10 and that the loop therefore stops after one round on the same
  failure: *"the whole point of the loop is that the llm sends a fix if
  relevant as X1' to iterate on, otherwise commit"* and *"for the first
  iteration fix that's fine, but on the second iteration it will do the same
  thing and there we would need a llm no?"* — with the brief: *"make sure the
  prompt is well thought out and built, the task is well defined, and what we
  already tried is given dynamically as context so the model knows what it's
  trying to fix, also take into what prompt structures the system can deal
  with well (like individual events/tasks separated by 'and' in a clear
  manner, take recurrence also how that is taken into account)."*

  **What it settles.** The 2026-09-10 removal stands for the JUDGE (no model
  call in `verdict`) and for the FIRST rewrite (deterministic). It is reversed
  for the rounds after: when `failed_asks` has nothing new — the string was
  already tried — or cannot help — an `unsplit_subject`, where a trim of the
  object's words drops the other ask — `rewrite.rewrite_with_model` asks the
  model for X1' as a LIST of asks, with the
  transcript, the leftover, the finished asks and every earlier attempt with
  the judge's complaint (kept in the state's own fix ledger, rules `rewrite`
  and `rewrite_model`). The prompt fixes the shape the parser reads: verb
  first, one thing per line, to-do vs calendar framing, time at the end of
  its line as digits, the speaker's recurrence phrase kept exactly and
  attached to one line. Code joins the list as the ingest envelope
  `("a")and("b")`, so segmentation opens the cut before it reads language.
  Both tiers pass the same grounding guard and fail closed; `MAX_REENTRIES`
  stays 3. A new deterministic finding, `unsplit_subject` (one object whose
  own words hold an ask seam), is what carries an under-split to that round.

- **2026-09-20 — Q31 (THE IMPROVEMENT LOOP RESUMES; STAGE ISOLATION IS
  DONE)**, Gil: *"make sure we are working on the auto self improvement loop
  to improve the system now and that md files are up to date."* This lifts
  the 2026-09-07 pause (STAGE_ISOLATION_PLAN.md: *"Engine cycles stay
  PAUSED"*). What the day showed: with every stage board green or moving, the
  whole chain still lost a quarter of its commands (run 22, 74%), and every
  fix that moved it — the kind tagger, the hard seams, the fast path's holes,
  the model round — moved a stage board by nothing or by two rows while
  dev-100 moved eleven points (runs 22 → 26: 74 → 85%). The misses were seam
  and coverage defects the stage corpora do not contain.

  **How the loop runs from here.** dev-100 is the working slice (direction;
  ±3 pt), dev-fast-250 confirms, the sealed 300 is milestone-only. Each cycle
  registers its component, metric and slice in `dataset/RESULTS.md` before
  the change, reads the failing rows after, and starts the next. Stage boards
  remain the GATE for any stage-internal change — a change is boarded alone
  on its own stage before it is read on dev-100 — because a whole-chain read
  cannot say which stage moved. Real usage (`weekly_review`) still outranks
  every board. The three open rulings (Q29's untimed event, the new list, the
  offset/recurrence on "remind me to") are not blocked by this: they gate
  specific rows, not the loop.

- **2026-09-20 — Q32 (A MEAL NAMES ITS OWN HOUR)**, Gil, asked which reading
  an untimed dated event should get: *"have default for breakfast/lunch/dinner
  as 0900/1300/1900 if not given for an event."*

  Breakfast 09:00, lunch and brunch 13:00, dinner and supper 19:00, matched on
  the TITLE at a word boundary so "lunchbox" and "brunching" are not meals. A
  stated clock always wins, and a speaker who asks for the whole day
  ("all day dinner party" — 5 of the 7,200 corpus rows) keeps their block.
  Decided in `rule_parser`'s all-day branch and in `CalendarIntent.
  fill_defaults`, one per track, because once the block is stamped an all-day
  the speaker ASKED for and a bare date we defaulted are the same two values.

  **The board's premise moved with it.** `fastrule_shape`'s "INVENTED a time"
  line read *"nothing was said about a time: 00:00 is the honest answer"* and
  went 3.5% → 5.1% on the 370 untimed events the moment the rule landed. That
  is the instrument measuring the old convention, so it learned the new one in
  the same commit and the board is byte-identical again. **Still open: the
  general untimed event** (a dated "book the dentist on the 26th" is an
  all-day block on the fast path and the clock-of-now on the deep one). The
  ruling covers meals; nothing was said about the rest.

- **2026-09-20 — Q33 (A NEW LIST IS A TO-DO IN GENERAL, NAMED FOR ITS
  CONTENTS)**, Gil. "start a new list of dog breeds" committed `query_todos` —
  a query for a create — until the router stopped reading the bare noun
  "list" as a command; this is what it does instead: a `create_todo` titled
  "dog breeds" on the **general** list, not today, because a list of dog
  breeds is not something to do today. The name ends where the next ask
  begins and courtesy is not a name — "create a new list, please" has nothing
  to call it and gets the generic-title veto rather than a list called
  'please'. An item FOR a list ("add milk to the new list") is not the making
  of one and stays on Today.

- **2026-09-20 — Q28 ANSWERED (A GENUINE 7 OR 8 IS ASKED ABOUT)**, Gil:
  *"Ask the speaker when it is genuinely 7 or 8."* Filed 2026-09-19 when the
  same sentence — "book team meeting tomorrow at 7" — resolved 19:00 on the
  fast path and 07:00 on the deep one.

  **Genuinely ambiguous** means a bare "at 7" or "at 8" with no meridiem and
  nothing around it to settle the half of the day: 86 of the 7,200 corpus
  rows, 4 of the 3,000 real utterances. 1 to 6 is not — "gym at 5" is not 5am
  and that convention has held all year — and "8 o'clock" reads AM on both
  tracks with the gold agreeing, so neither is touched.

  A client that says it can render a prompt is ASKED, on the same terms as a
  range date (`confirm_create`, one item only, because a confirmation holds
  everything): *"Want me to add “team meeting” on Thursday, Sep 10, 2026
  7 PM–8 PM?"* A client that cannot is TOLD: the hour resolves PM — the fast
  path's long-standing reading, so `resolve._bare_hour` was aligned to it and
  the two tracks now agree on every shape — and the reply says *"I read "7" as
  7 PM — say "change it to 7 AM" if you meant the morning."* The losing reader
  being aligned is the half of Q28 that was always going to be an
  implementation fix; the asking is the half that needed the ruling.

- **2026-09-20 — Q34 (THE AUTONOMOUS RUN'S SCOPE)**, Gil: *"I want there to be
  an autonomous run as much as you can until you feel like you can't make more
  significant progress or relevant progress without needing my clarification."*
  Cycles run on `fastrule-title-time-precedence`, one change per board run,
  each committed with its numbers. **Main is never touched** — the merge stays
  Gil's call. The run stops when three cycles move nothing past the noise
  floor, or when a ruling is needed.

- **2026-09-20 — Q26 ANSWERED (THE TITLE EXTRACTOR MAY BE REWRITTEN)**, Gil,
  asked while the remaining junk titles were traced to one place: *"Yes,
  rewrite it properly."* Filed since 2026-09-18 as *"Phase 4: may the title
  extractor and/or the temporal resolver be rewritten? Not started without a
  yes."*

  **The evidence that prompted it.** After cycles 28–30 the junk titles left
  on dev-100 were 14, and every one came from the rule parser's own
  extraction chain rather than the model: 'remind about of all event in
  calenders', 'remind at this time', 'set reminder', 'things', "grocery
  shopping 's to-do list", 'calendar event', 'open calendar' — committed at
  0.95 confidence and better. Two cycles of narrowing frames around the edges
  moved the rate by nothing, because the titles come from a FALLBACK further
  down the chain than either named extractor: instrumenting
  `_todo_titles_from_text` and `_dobj_conjunct_title` on those rows shows
  both returning nothing and a title appearing anyway.

  **Scope.** The extraction chain, not the contracts: what the fast path and
  the deep converter both call to turn an item's words into a name. The
  temporal resolver is NOT included — that half of Q26 stays filed. Rule as
  ever: the 7,200's 6,880 gold titles are the negative surface and a change
  that moves any of them is reverted, the product-shape board runs before
  dev-100, and the sealed half is never read.

- **2026-09-20 — Q35 (FIELD QUALITY AND PRECISION LEAD; COUNT-CORRECTNESS
  FOLLOWS)**, Gil, shown that two cycles running had moved count-correctness
  down while every quality metric moved up, and why: count-correctness asks
  *did you produce at least N things*, so a fabricated object counts as a
  success and an honest *"I couldn't make out what to create"* counts as a
  failure. **It pays for inventing and charges for admitting.**

  From here a grounding or title cycle is judged on **field quality** and
  **item precision**, with count-correctness read as a companion rather than
  the verdict. Cycles 28 and 29 stand as improvements on that reading
  (field quality 87.0 → 87.4, precision 87.9 → 91.4, garbage titles 19% →
  16%) rather than the regressions the old primary made them.
  `dataset/METRICS.md` carries the order.

- **2026-09-20 — Q36 (AN UNTIMED DATED EVENT IS 09:00 ON BOTH TRACKS)**,
  Gil. The non-meal half of Q32: "book the dentist on the 26th" was an
  all-day block on the fast path and the clock-of-now on the deep one, which
  is where most of the judge's `unsupported_field` notices came from. It is
  **09:00** on both tracks now. A stated clock still wins, an explicit "all
  day" still keeps its block, and a meal still takes its own hour (Q32).

- **2026-09-20 — Q37 (A LIST WITH NO NAME IS REFUSED, AND THE GOLD IS
  WRONG)**, Gil: *"Refusing is right, fix the gold."* "Can you please create
  a list for me" and "Create a new list, please" name nothing to call the
  list, and the engine answers *"I couldn't tell what to call it."* The
  dev-100 gold counts those as requiring a creation, which is what made them
  three count-correctness failures; the gold rows are wrong and are marked so
  rather than the behaviour being changed. Creating a to-do called 'list for
  me' is a row the speaker has to find and delete.

- **2026-09-21 — Q38 (A TITLE THAT NAMES NOTHING IS REFUSED, EVERYWHERE)**,
  Gil, shown the trade cycles 32–33 made on dev-100: junk titles 15% → 4%,
  and 8 fewer objects created (80 → 72), each one a command like "create a
  list for me" or "remind me at this time" where the engine now says *"I
  couldn't tell what to call it"*. **Keep refusing.** This generalises Q37
  from nameless lists to every title that names nothing: a row the speaker
  has to find and delete is worse than a sentence saying it could not be
  read. Title work stops here; the loop moves to other failures.

- **2026-09-21 — Q39 (THE REAL-USAGE BOARD COMES BEFORE MORE dev-100 WORK)**,
  Gil. Every one of 2026-09-20's eleven cycles was judged on dev-100 — 100
  HWU-64 utterances — while CLAUDE.md has said all along that real usage
  outranks every board and is the only instrument measuring Gil's own
  speech, and it has never driven a cycle. **Build the real-usage board
  first** (phase 1 of `REAL_SPEECH_PLAN.md`). The risk it addresses is
  concrete: a day of hard optimisation against a public corpus that may not
  sound like the person using it.

- **2026-09-21 — Q28 RE-CONFIRMED WITH THE PHONE DETAIL.** Told that the
  bare-hour prompt fires ONLY on iOS — the one client that sets
  `supports_confirm` — so "remind me about the meeting tomorrow at 7" now
  costs a tap on the phone while the Mac creates it silently: **keep
  asking.** The ambiguity is real and a wrong hour is worse than a tap.

- **2026-09-21 — Q40 (MERGE THE BRANCH)**, Gil: merge
  `fastrule-title-time-precedence` into `main` now. 44 commits — eleven
  engine cycles, four rulings built, and the iOS project repair — with the
  full suite green and every change boarded.

- **2026-09-22 — Q41 (TIPS ON THE PHONE; A BARE TITLE COMMITS)**, Gil:
  *"Add for iOS as well, just make a meeting according to other details
  with bare title is fine."* Asked whether a phrasing tutorial with an
  unobtrusive tooltip was the right answer to the real-usage board's
  `generic-title` class (42% of his own failures), told the tutorial
  already existed as the Mac's five "How to Talk to Me" tips (2026-09-16,
  still true today, verified live) and that the phone had none. Two
  rulings. (1) The same five tips come to iOS, served by `GET /tips` from
  the one copy in `assistant/tips.py`, plus a one-line HINT above the
  phone's mic keyed on the reply's new `hint` key — shown once per code,
  dismissable, never modal. (2) *"set a meeting for me tomorrow at 4pm"*
  COMMITS 'meeting' with the day and time: not refused (Q38 covers program
  words like 'event' that name nothing; 'meeting' names a kind of thing),
  not asked about. The hint is what improves the next title. Built the same
  day on `tips-on-ios`; the Mac GUI does not draw the hint yet.

- **2026-09-22 — Q42 (RULED, same day): COMMIT BARE.** Gil, verbatim:
  *"commit bare first case create title- appointment on tuesday at 910 am
  (also if says in message morning and 910 should be understood and 0910 am
  and other variations when segmentation or decompose_validate extract
  timing words for item), second command should be title event (at 5pm today
  if no date or day given, default is today/tomorrow whichever is closer to
  5pm like if 5pm passed then we are referring to tomorrow), the third item
  title is "date" and tomorrow at 11 (default am cause 11pm is late...)"*.
  Three rules fall out of that, each built as its own cycle: (1) a bare KIND
  word — appointment, event, date, and by the same reasoning reminder, task,
  alert — commits with the details and the hint, on both tracks; the
  program's furniture (list, note, calendar, schedule, agenda, entry, item,
  thing) still refuses — and a bare kind over words that DID name the
  thing ("create an event now to go for a run") is still the judge's
  dropped-subject finding, rewritten by the loop, not a commit of 'event'.
  (2) A clock with NO day word means today unless that
  clock has already passed at the moment of speaking, then tomorrow. (3) A
  compact clock beside a morning word is a morning clock ("morning … 910" →
  09:10), in every spacing the recogniser produces. The bare 11 stays AM (the
  bare-hour convention already reads 9–12 as morning). The question as it was
  asked:** Three of Gil's real commands now commit NOTHING because, once
  cycles 35 and 37 stripped the clock and the chatter around them, the title
  left is a bare kind Q38 refuses: *"set an appointment for tomorrow morning
  on tuesday at 910am"* (id=18, 'appointment'), *"Add an event for 5 p.m."*
  (id=118, 'event' — which Gil's own correction on that row ACCEPTED as the
  title), *"set a date for tomorrow at 11 o'clock, …"* (id=56, 'date').
  Q41 says a bare 'meeting' with the right day and time is fine. The
  question is whether 'appointment', 'date' and the program word 'event'
  are 'meeting' (commit bare, hint once) or 'new list' / 'note of it'
  (refuse). Until ruled, they refuse — the conservative side — and the
  real-usage board carries them as three wrong rows.

- **2026-09-22 — Q43 (RULED, same day: "ok"): a comma run with no
  conjunction is NOT a list.** `coordination.noun_list` now needs an "and"
  or "or" among its separators; "dentist, haircut and gym" still splits,
  "TA, Office Hour, meeting" stays one event. Cycle 38. The question as it
  was asked:**
  *"Set a meeting on this coming Sunday for 1 p.m. TA, Office Hour,
  meeting, excuse me."* (id=54) is one disfluent title said three ways. With
  the trailing interjection gone (cycle 37) the coordinated-subject rule
  (2026-09-20: one event whose words list three or more things → one per
  thing) reads "TA, Office Hour, meeting" as three things and makes three
  events; before, the interjection hid the list. A spoken list of events
  nearly always closes with "and X"; a comma run with no conjunction is more
  often dictation. Narrowing the rule to lists that carry a conjunction (or
  an "also"/"then") would leave "dentist and haircut and gym" split and this
  row whole. One row so far; a ruling, since it narrows a rule Gil set.


- **2026-09-24 — Q44 (THE CATEGORY PALETTE: add three, merge none)**, Gil:
  *"any tags we would want to perhaps add, although perhaps we don't want too
  many"*, then *"ok so fix so we have the ideal amount of categories"*. Read
  off his real items: 21 of 69 to-do titles untagged and the dog walks spread
  over three event categories. Done: **to-do tags Admin** (paperwork, bills,
  forms — "pay rent", "renew passport", the army paperwork) and **Shabbat**
  (the weekly preparation), and **event category Dog walking** (his most
  frequent recurring event; generic phrases in the repo, the dogs' and
  owners' names in his own categories.json). **Nothing merged:** Meal must
  stay because the Shabbat and fast-day rules decide what a meal is by that
  category (`db.py`), and the six unused categories cost the rules nothing.
  His existing items were moved (12 walk events, 7 to-dos) with the
  correction hook OFF — they are a palette change, not his corrections, and
  the personal model trains only on those. **Answered the same day:** *"dog
  walking depends sometimes its my own dog, othertimes paid for someone
  elses's dog"* — so ONE Dog walking category for both; paid time belongs
  in the Timer tab, not in a second category.

- **2026-09-24 — Q45 (NO PUSH: the card updates locally)**, Gil, asked whether
  the lock-screen card could be pushed exact updates: *"i dont have a key to
  give you unless i can do that for free?"* It cannot. The app is signed with
  a FREE personal team (the provisioning profile runs seven days, 21→28 Sep,
  no `aps-environment`), and APNs needs the paid Apple Developer Program. So
  the card stays local: two rows and a step button, one self-roll at its
  stale date, a background wake requested at each boundary, current whenever
  the app opens. Q23's "no APNs" stands, now for a concrete reason. Side
  effect worth knowing: a free profile expires every seven days, so the app
  must be reinstalled from the Mac at least weekly or it stops launching.

- **2026-09-24 — Q46 (EMBEDDINGS: Gil delegated — "decide what you want")**.
  Decided: switch them on BEHIND the rules for both events and to-dos, with
  today's n-gram model as the fallback whenever the local embedding call
  fails. Evidence (label Board 6): +10 pt on unseen vocabulary for both, and
  on the real titles 3 event titles gained / 0 lost and 1–2 to-dos gained —
  inside the noise, so it is shipped as a measured bet, and the corrections he
  makes are what confirm or reverse it (~300 event and ~200 to-do real
  titles decide it). Not xgboost: it lost to logistic regression.
