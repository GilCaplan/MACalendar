# Feature catalog

Every feature of the software, one entry each: what it is, where it lives
across the codebase, and how it's implemented. **When a feature ships, its
entry lands here in the same change** — this file is the inventory the rest of
the workflow (STATUS.md, TASKS.md) assumes exists. Deeper docs are linked
rather than duplicated.

Format per entry: **What** (brief) · **Where** (all surfaces) · **How**
(technical notes).

Entries are grouped by **layer**: pure UI (client-side only — the backend
needs no knowledge of them), hybrid (coordinated frontend + backend), and
purely backend (no client code beyond displaying the effects).


## Show hours

**What.** Settings ▸ Appearance ▸ Show hours (Mac and phone, each its own
setting): Week and Day draw only those hours — "7 AM to midnight" puts 7 AM at
the top edge and midnight at the bottom, filling the window, with nothing
above or below to scroll into. An event outside the hours still shows: that
week or day grows to include it (DEVQA Q72, amended).

**Where.** `calendar_ui/visible_hours.py` (`span`, `fit`, `widen`,
`HourWindow`), `week_view.py`, `day_view.py`; iOS `CalendarPrefs.shownSpan`
/ `hourHeight` in `AppSettings.swift`, `WeekView.swift`, `DayView.swift`.

**How.** The views still draw a 24-hour canvas measured from midnight; a
window as tall as the shown hours holds it, shifted up by the first hour
(`HourWindow` on the Mac, an offset + clipped frame in SwiftUI), so drawing,
dragging and the now-line keep their coordinates. Rows fill the window down
to a floor (Mac 22/24 px, phone 24 pt), below which the window scrolls — within
the shown hours only. `tests/unit/test_view_prefs.py` holds the phone's
`shownSpan` equal to the Mac's `widen`; `ShownHoursUITests` looks at the
phone's screen.

## Days said by name

**What.** "Dentist on 12 Adar at 3pm", "dinner on erev Pesach", "the day
after Yom Kippur", "the first night of Chanukah", "shiur on Rosh Chodesh
Kislev", "brunch on Easter", "lunch on Eid al-Fitr", "dinner on Dana's
birthday", "gym every monday until Pesach" — booked on that day (DEVQA Q74).
A series' end is heard however it is said: until / up until / up to / till / before
end the day before the day named; through / including / ending on keep it
(`intent/series_end.py`, one reading for both tracks).
A holiday that lasts ("on Pesach", "over Sukkot") is a range and is offered
for confirmation. Each family — Jewish, Christian, Islamic, my occasions — is
a switch in Settings ▸ Occasions; off, its names are just words. Beside the
switches, one button adds the Holidays and Hebrew months word packs to the
vocabulary, so a misheard month is repaired before it is read.

**Where.** `assistant/named_days.py` (the reader), used by
`intent/rule_parser.py` (FastRule's date reading and series bound),
`segmentation/fastseg/fastseg.py` (`find_time_refs`),
`decompose_validate/resolve.py` (`resolve_date`) and
`llmjudge/llm_fallback.py` (a model title's day name is trimmed, not the
event dropped); `intent/pretag.py` (spaCy pre-tagging); `occasions.by_name`
in config; `settings_dialog.py` and `Occasions.swift` (switches, word-pack
button); `stt/vocab_onboarding.py` (the `hebrew_months` pack).

**How.** When anything falls comes from the tables the calendar already draws
(`hebrew_calendar.enumerate_holidays`, `occasions.calendars`, the person's
occasions store) — the reader keeps only the spellings. In free text a
holiday dates something only after on/over/during/this/next/until/through
and when no noun follows ("cook food for Shabbat", "the Purim party" stay
names); "erev X", "motzei X", "the day before/after X", "the Nth night of X"
need no lead. A named day in date position that nothing could place makes
FastRule defer rather than commit a default day. `pretag` re-tags Jewish
calendar words as NOUN and the user's own vocabulary as PROPN after spaCy's
tagger. Measured with `python -m scripts.named_days_bench`.

## Amounts of time in a command

**What:** "in 20 minutes" and "an hour from now" are counted from the moment it was said;
"for half an hour", ", 75 minutes" and "block two hours for" set how long it lasts; "an hour
later", "back by 15 minutes", "30 minutes longer" and "make it two hours long" change an event
from its own times; "extend the class to 5pm" moves its end. A change that would leave no length,
run past midnight or touch an all-day event leaves it as it is and says why. "Move it forward an
hour" is not read: it means later to some and earlier to others.
**Where:** `assistant/intent/amounts.py` (the one reader), used by the rule parser, segmentation's
time finder and `resolve.resolve_duration`; `UpdateEventAction` does the arithmetic.
Tests: `tests/unit/test_amounts_of_time.py`.

## Days as people say them

**One thing asked, one thing answered** (`intent/one_thing.py`, `actions/calendar/questions.py`): "when does piano end", "where is
piano", "how long is piano", "when was my last haircut", "do I have piano this week", "how many times do I have yoga this month".
"Am I free tomorrow at 3" is a yes or a no, with what comes next; "when am I free tomorrow" gives the free stretches;
"what's left today" leaves out what is over. "When am I free this week", "do I have time for a run
tomorrow" and "find me two hours on monday" give the free time, 8 AM to 10 PM, long enough for what was asked.
"What's due this week" and "what do I need to buy" are answered from the to-dos.
"Anything after 5 today" and "when do I finish on monday" are answered for those hours.

**What:** "am I free on tuesday afternoon" is answered about those hours of that day; "january 6 in
the evening" is the 6th, not six o'clock; "friday night at 10" is 22:00; a day misspelled by one
letter ("tommorow", "teusday") is that day, unless the word is one of its own; "the first of every
month" is the 1st. "Friday at 3pm", said on a Friday evening, is next Friday; "this friday" stays today.
When two coming events share a name and nothing tells them apart, the nearest is
taken and the reply names the other. A yearly birthday, anniversary or yahrzeit stays on its date
even on Shabbat. A command with no English in it is answered "I only understand commands in English
for now."; an English command with a Hebrew name in it works as before.
**Where:** `ingest/repair.py` (`repair_day_words`, `another_language`), the rule parser's
`_values_from_the_resolver`, `resolve._bare_hour`, `fastseg.find_time_refs`, `QueryScheduleAction`,
`_another_one` in `actions/calendar/action.py`, `db/events.py`, `resolve.week_on_if_gone`.
Tests: `tests/unit/test_days_said.py`, `test_passed_clock_means_tomorrow.py`.

## Something over several days, and questions about several days

**What:** "camping from january 21 to january 25" is an all-day event on each of those days, Shabbat
too; "until" leaves its day out. With an hour said, it is that hour each day. "between monday and
wednesday" is a choice of one day when booking, and all of them in a question. "What do I have from
monday to wednesday", "next week" and "next month" are answered for all those days, each event with
its day; "next tuesday" is that Tuesday; "what's next" looks two months ahead, not only at today.
"Sunday to Tuesday" said bare, "for 5 days starting January 11" and "Lena is visiting from January 18 to
21" are read too, whoever built the event (`_rule_days_joined`). "Next weekend" is the one of the next
calendar week. A series said to run "for a month" or "for the next 6 weeks" stops then (`intent/series_end.py`).
**Where:** `assistant/intent/day_range.py` (the one reader, used by the rule parser, FastRule's build,
segmentation's time finder and the chat's `question.py`); `CalendarIntent.several_days`,
`QueryScheduleIntent.last`; `QueryScheduleAction`. The phone with no computer reads the same shapes itself
(`DateParse.several` and `asked` in `LocalEngine.swift`). Tests: `tests/unit/test_day_range.py`, `test_phone_engine.py`.
A range past midnight ("night shift tomorrow 8pm to 6am", "movie 11pm to midnight") is one event ending the next
morning, when both halves of the day are said; the calendar draws it to the end of its day (`resolve.overnight`).
"From 8 to 4" is 08:00 to 16:00 (20:00 to 04:00 of a night shift), "monday 9-5" is read as "monday from 9 to 5", and
"move X to 4" is 16:00, like any bare hour. "From 2 to 4" in a move is where it was and where it goes.
"Drop off the car", "clean out the garage" are to-dos, "call off yoga" cancels it, "reply to Noa by tomorrow", "ask Tal about the keys" and "hand in the essay by monday" are to-dos, "can you tell me when piano is" and "is physio on monday" are answered, "add dinner on sunday at 7 and invite Noa" is dinner with Noa, "cancel tennis if it rains" is refused, "what do I have after 5pm on monday" is about monday, "make the kickoff start at 4 and end at 6" sets both, "gym tomorrow and the day after" is two days, "stop the yoga series" ends it, "cancel the monday one", "actually tuesday", "at 5", "at her office", "for two hours" and "same on tuesday" are about what was just added, "I'm seeing Dana on sunday" adds it, "how busy am I on sunday" and "how long until piano" are answered. "Meetings at 9, 11 and 2 on monday" is three, "another one at 12" is another of the same, "what else do I have that day" is about the day just said, "rent is due on the 1st" is a to-do and "the plumber is coming on monday" an event. "Piano is at 5 instead of 4 on sunday" and "the physio is now an hour long" change that event; "move the standup to 10 and make it an hour" changes the standup twice; "what did I do on thursday" is the thursday behind. A follow-up within ten minutes is about the last thing touched: "make it 5", "sorry, I meant wednesday", "make it an hour longer", "it's at the clinic", "make it urgent", "mark it as done", "delete it", "when is it", "same time on thursday", "mark them as done"; "also eggs" goes on with the list and "and tuesday?" with the question (`ingest/follow_up.py`). "Delete eye test and yoga" takes off both when both are there, and of two changes in one sentence each keeps its own words. "Move physio to wednesday and yoga to thursday" is two moves, "tomorrow's gym" is the gym on that day, "the standup" is never the one other thing that day, "my 3 o'clock" is an event by its hour, and "how does my week look", "my busiest day" and "free tomorrow afternoon" are answered. A change needs most of the name: "delete ear test" does not take off the eye test (`common/naming.py`). "Around 7", "before dinner" and "by 5pm on tuesday" are times and not names, "2 hours on tuesday evening" is two hours of it, "change the haircut to beard trim" is another name, and "I won't make it to lunch, move it to monday" moves lunch. "Every sunday and tuesday at 4 starting in january" begins on the first of those days in January, and "every morning for the next month" runs a month from today. "Don't let me forget to pay the rent", "make sure I pay the rent" and "urgent: pay the rent" are the to-do "pay the rent", the last at high priority; "add a to-do to call the plumber" is a to-do. "What do I have in January", "in the last week of January" and "the week of January 10" cover those days; "what's my first thing on monday", "when does my day end tomorrow", "what's after physio" and "did I already add the dentist" are answered by that one event. "Wednesday, no wait, Thursday at 4" is Thursday, "at 6:40am landing 11:05" ends at 11:05, and "I'm away January 24 until the 28th" is those days. "What can you do" and a question about the weather get a plain answer. "Do I have anything urgent" and "what did I finish this week" read the to-dos; "what time is it", "what's the next holiday", "when does Shabbat start" and "when is Purim" are answered. "Put the dentist at 10 on Monday not 9", "extend the kickoff until 5" and "bump groceries to tomorrow" change what is there. "Is the gym at 6 or 7" is a question, and inviting someone to an event, splitting one, "make physio earlier" and "running late" are answered with what to say instead. "Every first of the month", "put me down for yoga", "I need two hours for the report on Sunday" and "to the same time on Tuesday" are read as meant; an alarm is said to be out of reach. A day asked about in other words ("what's my day like on Sunday", "tell me about Tuesday") is that day; what was said last counts ("on Sunday, actually make it Monday"); a delay moves the event; and an event in the morning moved "to 8" stays in the morning. A change or a delete finds its item by whole words, never by letters inside one; "trash out every sunday" is a chore, "homework due thursday" a to-do, "every shabbat" every Saturday, "before the end of january" the 31st, and "a two day conference starting january 18" both days. Nothing is deleted unless the words take something away ("take the car off the road" does not), and "sunday or monday" or "two days before the wedding" is asked about, not guessed. "3 to 4 on monday" is read as hours, "longer by 15 minutes" adds them, and when the model reads a command a second time it makes up no place and no length. "Lunch with Dana" never finds "Lunch with Priya", a move to another day keeps its hour, and "last week" is the week before. Whom or where it is for decides too: "the flight to Paris" is not the one to Lisbon. "Add bread milk eggs and cheese" needs no commas. "… and remind me the day before" and "… with a reminder a day before" set the new event's own reminder. "We're not doing the review" and "forget about the haircut" cancel it. "Cancel whatever I have on Tuesday at 2" finds it by the hour, and "make the kickoff from 4 to 6" changes the one there is. Names keep the capitals they were said or typed with ("Dinner with Ada", not "dinner with ada"; `common/naming.keep_capitals`), and
"cancel the standup, physio and the kickoff on Monday" takes all three. "Lunch at 1 and dinner at 8 on Sunday" are both on Sunday.
"Pills at 8 every morning", said in the evening, begins the next day; "dinner with Tomas is off" cancels it, "physio is at 4 now" moves it.
"An event called team sync on Monday at 4" is called "team sync"; "how many tasks do I have" counts every list.
Adding someone or a note to an event ("add Dan to the kickoff") changes nothing and says so. A timer, and a reminder counted back from an event, are said to be out of reach.
A part of the day with no hour is its hours: "call mom tonight" is 19:00 to 22:00, or starts at 19:00 for the length said.
"Movie night" and "game night" are names. "The first monday of the month" is the next one still to come; a monthly
repeat keeps its date in the month, not its weekday.
"Every day except friday" repeats on the other days. "Cancel all yoga classes", "delete the yoga series", "move all yoga to 8pm" and "from now on yoga is at 8pm" change every one from today on, and "cancel yoga" says the rest of the series stays. "Move water the plants to general", "make it due on sunday", "add a note to buy groceries saying get oat milk" (added to the notes, never over them) and "add eggs to groceries" (a tag of theirs) change or file the to-do. "Cancel yoga this week" names no day, so it changes nothing, says which days have it and asks for one (DEVQA Q22). A phone by itself reads lists of days, "every day except" and "finish X by friday" the same way, and leaves a whole-series change, a swap and an undo unread. "Every day this week" ends on Saturday. "Wake me up at 6:30" is the morning. "5 january 15:20" is the 5th. "Block off friday afternoon" holds 12 to 6, "block off friday" the whole day. "Move my last event tomorrow to 9pm" and "delete my first event on monday" find it by where it comes in that day; "cancel my next meeting" only names it when nothing says it is a meeting. A day said right after the name ("move yoga tomorrow to 9pm") is the day it is on. "Push the call by an hour", "when am I seeing priya" and "what day is january 5" are read. "The 1st and 15th" and "the 3rd and 10th of february" book both, "lunch with mom and dad" invites both, and "when is the report due" answers from the to-do list. "Five past nine", "at ten to six" and "half nine" are 9:05, 5:50 and 9:30; "ten to six" with no "at" is left as a range. "A week from monday", "monday week", "a week on tuesday" and "a fortnight today" are that date, and "pop the dentist in the diary" adds it.
"Gym on monday and wednesday at 7" books both, and so does "gym mon wed fri"; "gym on monday and yoga on wednesday" is two
things, a day each. "Meeting 9 to 10:30 on tuesday" is those hours without the word "from", and hours said for one thing stay
with it. When no time was said, the reply says which it used.

**Nothing is changed or deleted unless told.** "Don't cancel yoga", "I might cancel yoga" and "why was yoga deleted" leave it
alone and say so; "did I cancel yoga" says when it is; "remind me to cancel yoga" is a to-do. News counts as telling: "yoga is
cancelled", "yoga moved to 7", "the meeting is at 11, not 10". What one change cannot do is said, not tried on the nearest
event: swapping two events, "undo that", "clear my schedule for tomorrow". "Start piano half an hour earlier" and "finish piano
15 minutes early" move that edge; "finish the slides before monday" is a new to-do.

**To-dos, told or changed.** "Water the plants is done", "I watered the plants", "I already bought groceries" tick the to-do of that
name; "uncheck X" and "mark X as not done" untick it. "Make X high priority" and "rename X to Y" keep the whole name. "What are my
overdue tasks" reads those; "what's on my shopping list" reads what is tagged Groceries when no list has that name.

## Changing and asking about what is booked, as people say it

**What:** "move the car service to sunday" puts it there, and "move tuesday's yoga to thursday" takes
that one; "postpone the eye test by a week", "a day earlier", "change it to 90 minutes", "make it end
at 1pm" and "set the location of the eye test to …" change that and keep the rest. "Skip yoga on
tuesday" removes that one; "delete the haircut and the eye test" removes both. A delete or a change
that finds nothing says so and never books an event of that name. "When is my eye test" and "what time
is choir" answer with its day and hour. "Every second tuesday" and "every three days" are kept as the
nearest repeat there is, and the reply says so.
**Where:** `intent/amounts.py`, `targeting._rule_anaphor_guard`, `object_rules.books_instead` (used by
`_recheck_not_found` and `llmjudge/rescue.py`), the rule parser's `_SETS_AN_EDGE`, `_SETS_THE_PLACE`
and `_WHEN_IS`, `QueryScheduleIntent.title`, `intent/recurrence.py`. Tests: `tests/unit/test_changes_by_voice.py`.

## The installer

**What.** One line in a terminal installs MACalendar on a Mac or a Linux PC, one
in PowerShell on Windows (untested there), and one script puts the app on your
own iPhone or iPad. How to use it: [INSTALL.md](../INSTALL.md), the one page for
installing. It asks everything first (is this your main device, or does it join
the one you have, or only lend its model; Jude; where the icons go), says how
much it downloads and how long that takes, then runs to the end alone and says
"Installed" only when its check passed. DEVQA Q70, Q71.

**Where.** `install/install-macalendar.sh` and `-windows.ps1` (stage one),
`install.py` (stage two, standard library only, every OS), `install-iphone.sh`;
`FOR_AI_AGENTS.md`. The weekly real install: `scripts/install_test.sh`,
`.github/workflows/install.yml`.

**How.** Stage one installs system packages (apt, dnf, pacman; Apple's
command-line tools; winget), clones, and hands over. Stage two fetches uv and
Ollama; uv brings a Python 3.12 of its own, so the system's version does not
matter; packages come from `uv.lock`; the speech model, and on the main device the
photo and scan files, are fetched and checked. On Apple chips the settings pick
the graphics chip for speech (`stt_engine: mlx`), and without its package the
ordinary engine answers (`assistant/stt/__init__.py`). A main device already on the
network is found by one Bonjour question, so a second one is never made by
accident; a new computer that joins only takes the calendar (`Replica.pull`). An
update asks nothing and keeps the role. `--remove` stops it and prints the line
that deletes it: a script never deletes an app here. The phone script works on a
renamed copy ([SYSTEM_IPHONE.md](SYSTEM_IPHONE.md#deployment-via-xcode)). Tests:
`test_installer.py`, `test_app_install_is_no_touch.py`.

**Spoken replies** use the computer's own voice: `say` on a Mac, `espeak-ng` on
Linux, the built-in one on Windows (untested). `assistant/tts/speaker.py`.


## Model helpers and server controls

**What.** Another computer — Mac, Linux or Windows — can lend the brain its
model. On it, MACalendar Server ▸ This computer is ▸ A model helper shows a
code; on the primary, Servers & logs ▸ Add a helper picks it off the network
and takes the code once. Model calls then go to the first machine in the
order you set that is up and has the same build of the model, falling back to
this one. The Servers panel (menu-bar app and the calendar's Settings ▸
Server) shows each machine's state, the live server log and Open in
Terminal; the phone's Settings ▸ Servers & logs shows the same, read-only.
Both filter the log the same way, by the server's own lists
(`host/logs.py` LEVELS and REQUEST_FILTERS): a level (info and above by
default), one HTTP method or no request lines, and a time window (the last
15 minutes, hour, 6 hours, 24 hours, 7 days, or everything kept; SINCE), read
across the day files; the phone remembers its choices. DEVQA Q70.
**A week of logs at most** (Gil, 2026-12-01): `api.log` rolls over at
midnight into `api.log.YYYY-MM-DD` and keeps 7; once a day the API's
`logs.prune` deletes older rolled files and trims the logs that never roll
(the menu-bar app's `server-*.log`, the launcher's) to their last 7 days.

**Where.** `assistant/model_hosts/` (store, router — `model_protocol.
route_post` is the door every generating call uses — and the `/servers`
routes); `assistant/host/helper.py` (the helper's gate: `/gate/info`,
`/gate/claim`, `/gate/release`, token-checked `/api/*`), `role.py`, `logs.py`,
`servers_panel.py`, `helper_window.py`; `integrations/ollama_gate.py` gained
the token, priority-header and extra-endpoint hooks; iOS
`Views/ServersView.swift`.

**How.** Helpers announce `_macalendar-llm._tcp` with their addresses; the
primary stores each helper's token 0600 and the helper stores only its hash.
Health is read every 20 s off the command's clock; a helper that fails is set
aside for a minute and the call moves on. The priority rides along in
`X-MACalendar-Priority` so a live command stays live on the helper's gate.
The API writes `~/.assistant_tools/logs/api.log` itself (2 MB × 3). Tests:
`test_model_hosts.py` (including real HTTP through the helper's gate).


## One copy of each app per computer

**What.** Opening an app that is already open brings the open one forward
instead of starting another: the calendar window, Jude, the thinking card
(it shows), and MACalendar Server (its restart window, as before). A passage
sent to Jude from a reading is asked in the open Jude window; if Jude is
mid-answer it waits in the box to be sent. On the iPhone and iPad the app has
one window (`UIApplicationSupportsMultipleScenes` is false).

**Where.** `assistant/single_instance.py`; claimed in `assistant/main.py`,
`thinking_hud.py`, `jude/app.py` and `host/tray.py`. The API keeps its own
check, the port (`api._already_running`).

**How.** A file lock under `~/.assistant_tools/run/` decides who is the one
(the kernel drops it when the process ends, so a crash never blocks the next
start) and a local socket carries the request to it. It counts per computer
login, not per checkout. On Wayland the click's activation token is passed
along, without which the desktop may only announce the window rather than
raise it. Tests: `tests/unit/test_single_instance.py`.

## GPU: which device each model runs on

**What.** Settings ▸ GPU (the calendar window) is a small dashboard of THIS
computer's devices — every GPU, discrete or integrated, NVIDIA, AMD, Intel or
an Apple chip, and the processor — one tile each with a memory bar, free/total,
temperature, power and load, and a "Use" switch per GPU. Below it, every ollama
model with where it runs now and why. Two modes: **Automatic**, or **I choose
per model** (a card, or a split over all of them). A device without room for a
model is greyed out in that model's list, says how much it needs and has, and the
server refuses it too (409). **What happens, what is shown and what you control
is settled in one page, `DOCUMENTATION/GPU.md`**: language models never run on
the processor, a model's context memory is counted, a split only when no card
holds it, and a request no card has room for waits in a queue you can see and
remove from. Each computer chooses for its own hardware; none of it changes which
device reads a command. (Gil, 2026-12-15: "not every person who uses this app has
the same specs as me"; 2026-12-21: "shouldnt use any llm model on cpu".)

**Where.** `assistant/gpu/` (`cards` — nvidia-smi, the kernel's
`/sys/class/drm` files for AMD and Intel, Apple, the processor; `server` —
the one model server, `ollama` its first kind; `protocol` — the rules;
`placement` — the store, carrying a decision out; `keeper` — the rules between
calls, which holds no command model ready on a device whose commands go to a hub; `routes` — `GET/PUT /gpu`), `model_hosts/router.py`
(`_here`: the door every call on this machine goes through asks
`placement.route`), `intent/parser.py` (warm-up loads where calls will go),
`calendar_ui/gpu_panel.py`, `settings_dialog.py`, `config.py` `GpuConfig`.

**How.** One ollama per computer holds every model (`gpu/server.py`; Gil,
2026-12-21: "only one ollama service per device"). Each call names its card
(`main_gpu`, every layer), or none for a split. Whether the program is Ollama is
known only to `gpu/ollama.py`: another one is a class beside it and
config.yaml ▸ `gpu.server`. What each model really takes on each card is read
from the driver. On a computer with a graphics card its integrated GPU runs no
models; without one, Vulkan is used. **One queue per device** (`model_protocol.hold(lanes=…)`, `placement.lanes`):
a call on one card does not wait for a call on another; a model split across
cards takes all their lanes. The gate
in front of ollama (`integrations/ollama_gate.py`) places Jude's calls and a
borrowing computer's the same way; Jude's `macalendar` branch reads
`OLLAMA_HOST` (assistant/jude/ARCHITECTURE.md). Tests:
`test_gpu_placement.py`, `test_gpu_panel_qt.py`, `test_gpu_lanes.py`. The guard's rules
(reserves, games) are `gpu/guard.py`.

**The whole app, not only ollama** (Gil, 2026-12-19: "the gpu in settings
should apply everywhere"). Speech to text (Whisper) and the photo models (faces,
search, objects) run on CUDA libraries of their
own; each has a row on the page (`placement.APP_JOBS`, `device_for`).
Automatic keeps one set to the processor there, and one
set to a card goes to the card the screen is plugged into (when it can run it and
has room), else the processor, else another allowed card, only when the RAM is
too full (Gil, 2026-12-20: "only use what the dp is connected to ... otherwise
cpu is preferred, otherwise gpu"); the screen's card is read from the kernel's
connector files (`cards.displays`). Never a card switched off; manual puts each
where it is chosen. Only NVIDIA cards can be picked for
them, and each reloads on the new device at its next use. LLMSeg's call goes
through the same door as every other generating call (`route_post`).
**Robust to a stopped ollama** (2026-12-19 review, #329): sizes are read from
any running server, a call the stopped ordinary ollama refuses runs on a device
server that is up.


## Pairing: the server as an app, devices join without typing

**What.** MACalendar Server is a menu-bar app (system tray on Windows and
Linux). One click starts the model and the brain and says whether they run,
where the server can be reached and how many devices have joined. A phone
joins without an address: on the same Wi-Fi it is listed on the phone's
Settings ▸ Your Mac (one tap), and anywhere it scans a QR code with the
Camera. The first time the server is up with nothing joined, the QR opens by
itself. DEVQA Q69. Clicking the app while it runs (or its menu ▸ Restart the
brain…) restarts the brain so it loads the newest code, with the port to
listen on (config.yaml `api.port`, default 8080, which every client reads);
the QR is a button in that window. A brain run by a systemd user service is
restarted through `systemctl`, since `Restart=always` would bring a killed
one straight back on the old code.

**Where.** `assistant/pairing/` (addresses, one-time codes, the
`macalendar://pair` link and QR, the Bonjour announcement, the routes
`POST /pair/start` — loopback only — and `POST /devices/pair`);
`assistant/host/` (the tray, the stack supervisor, the QR window, Open at
login for macOS / Linux / Windows); the calendar's More ▸ Pair a phone or
tablet; iOS `API/Pairing.swift` (the link, the Bonjour browser, the overlay,
the Your Mac list) and `NSBonjourServices` in Info.plist. Settings:
`pairing:` in config.yaml.

**How.** Addresses are read off the machine's own interfaces (`ifaddr`, no
packet sent); Tailscale's 100.64/10 comes first because it reaches the Mac
from anywhere. The API's watcher process announces (the reloader's child
never does, and `create_app` never does, so no test multicasts), refreshing
once a minute for a laptop that changes networks. A code is eight characters
with no look-alikes, lives in the API's memory for `code_minutes`, and is
consumed on use. The phone tries the addresses in order with a 3 s probe,
keeps the first that answers, and stores the issued device id and token as
enrolment does. `pairing.require_code` closes plain `/devices/enroll` to
other machines. Tests: `test_pairing.py`, `test_host_app.py`.


## Recurring series, edited as one thing

**What.** A repeating event is a linked group, not a pile of rows. Change its
cadence or its end date from any instance — on the Mac or the phone — and the
later instances are rebuilt: extending the end date ADDS them, shortening it
TRIMS them. **An edit or a delete picks its own range** (DEVQA Q98, Gil
2026-11-29): the whole series, just this occurrence, this one back to a date
X, or this one forward to a date Y — one rule, the occurrences dated in
[from, to]. Part of a series may change its content (title, times, place,
description, colour, category, reminder); its shape (cadence, end date) is
whole-series only. Deleting a range that holds the series' first occurrence
leaves the rest linked as one series.
Both editors ask with the same four choices (the Mac's
`calendar_ui/series_scope.py`, the phone's `SeriesScopeSheet.swift`), the dates
kept inside the series; an edit of one event's content asks first, a change of
the repeat goes to the whole series as before.

**Where.** `events.series_id` links them (NULL = a one-off). The Mac's event
dialog has had its interval picker for a long time; the phone got one on
2026-09-18, together with the routes that both clients needed:

    GET    /events/<id>/series              every instance + the rule
    PATCH  /events/<id>/series              edit the SERIES through an instance
                                            body "scope": all | this | range, "from", "to"
    DELETE /events/<id>/series[?scope=all|future|this|range&from=&to=]

**How.** `db.update_series` propagates the series-wide fields to every
instance and regenerates the future ones whenever the schedule changes;
`db.delete_series_from` re-roots the series so it stays editable after its
first instance goes. Only `daily|weekly|monthly|yearly` are accepted — the
product's four cadences — and anything else is a 400 rather than a silent
rounding.

**End repeat, on both editors, create AND edit** (Gil, 2026-09-25: *"On
repeat there should be an option to set a end date for reoccurring events and
have it all linked as a series"*). Pick a cadence and an **End repeat** row
appears: **Never** or **On date** (default: a month after the event; the date
picker is floored at the event's own date). A caption says what Save will
book — *"Repeats every Monday through Fri 30 Oct, then stops — the end date is
included. Skips Shabbat and yom tov."* — and a series event carries a badge
under its title: *"Part of a weekly series · ends Fri 30 Oct"*.
- **The end date is INCLUSIVE**, which is how `_create_series_instances` has
  always counted it; the caption says "through", the word the project reads as
  keeping its day. Never books the next 12 months.
- **Save applies a changed rule to the whole series** on both apps. The Mac
  still asks "only this instance / entire series" for other edits, but a
  change to Repeat or End repeat skips the question and goes to
  `db.update_series` (`event_dialog.repeat_rule_changed`); the phone's Save
  sends `PATCH /events/<id>/series` after the instance PATCH. Setting Repeat to
  None on a series stops it after this event, and the caption says so.
- **Creating** a repeating event is one `POST /events` (or the Mac's
  `create_event_from_dict`) — the phone could only add a repeat by saving
  and reopening before this.
- **What was wrong, found reading the paths side by side:** the Mac had a bare
  "Until" date with no Never, so opening an open-ended series showed today + 1
  year and saving ANY edit wrote it back as a real end; the phone's end toggle
  defaulted to three months from *today* (before the start of anything booked
  further out), and its Save silently dropped an end-date change unless the
  separate "Apply to the whole series" button was pressed (that button is
  gone — Save does it). In `db`, the three manual paths into a series each
  built their own seed and each dropped something: instances made from the
  dialog had no guests and no category, and regenerating after an end-date
  change lost a multi-weekday series' second day. One `_SeriesSeed` now feeds
  all three. `update_series` refuses (and `PATCH …/series` 400s) an end before
  the instance the edit is made through, since trimming from there could not
  reach the rows in between.
- Tests: `tests/unit/test_series_end_date.py` (db + routes, scratch DB),
  `tests/unit/test_event_dialog_repeat.py` (the Mac dialog, typed/clicked).
- **Series starts** (Gil, 2026-12-05: *"work hours start in January, I want
  them from tomorrow on ... in app"*): both editors show where a series
  starts. Earlier books the days its rhythm lands on between the new date and
  its first event (same weekdays, same time, Shabbat and yom tov skipped);
  later removes the events before it, asked first. Nothing else in the series
  is rebuilt, so a day edited on its own keeps its edit. `db.move_series_start`,
  `PATCH /events/<id>/series` with `series_start`;
  `tests/unit/test_series_move_start.py`.
  On the phone it is the Starts row of the Repeats section, beside how often
  and Ends (2026-12-08; it was a section of its own lower down). Changing the
  DATE of a series' first event is the same move, on both apps, its other
  changes going to the whole series; any other event's new date moves just
  that event, and the phone's scope sheet offers only "Just this one" then.
  Before, with "The whole series" chosen, the new date was dropped in silence
  (`tests/unit/test_series_date_moves.py`).

**One deliberate limitation.** Series edits are NOT queued offline, unlike
every other write on the phone. Growing or trimming a series deletes and
regenerates rows, and replaying that against a database that moved on in the
meantime would resurrect instances nobody asked for. Editing a SINGLE instance
still queues exactly as before — so an offline Save of a series event keeps
its own edits (queued) and says the repeat change needs the Mac. A NEW
repeating event created offline queues like any create, and the series is
built when it reaches the Mac.

## JSON upload of events and to-dos

**What** (TASKS 68, 2026-11-29): `POST /upload` takes a JSON file of events and
to-dos and creates them, answering per item — `created`, `skipped` (already
there) or `error` (which field and why). Uploading the same file again creates
nothing. The format, with an example, is `assistant/upload/FORMAT.md`.

**Where:** `assistant/upload/` — `schema.py` (what a file may say), `apply.py`
(creates item by item), `routes.py` (HTTP), registered by one line in
`server.py`. On the Mac, the upload button beside the type-a-command
button opens `calendar_ui/upload_dialog.py` (choose a file or paste JSON);
on the iPhone, the mic badge's Add or upload.

**How:** every field is from a fixed list, every value checked for type,
format and range, text cleaned and capped, at most 1 MB and 500 items; errors
name the field and never echo it. Each item then goes through the same
`create_event_from_body` / `create_todo_from_body` as `POST /events` and
`/todos`, so an upload cannot create anything the forms could not. Idempotent
on the item's `client_token`, or on a key derived from its content when it
has none. It bypasses the engine on purpose: the input is already structured,
so a title that reads like a command is stored as a title. Tested against the
item-64 hostile-input corpus. Found on the way: a deeply nested JSON body
crashed EVERY route (the per-request user binding read it with
`silent=True`, which does not catch `RecursionError`); `server._Request`
makes it a malformed body like any other.

**Draft with AI** (T24, 2026-12-21): say what to add — "dentist Tuesday 3pm,
call the bank" — and the upload box fills with the JSON for it, to read, edit
and then Upload. `POST /upload/draft {text}` makes ONE schema-constrained call
to the local model (`upload/draft.py`; the shape is built from `schema.py`'s
own field lists, given today's date and the person's categories) and answers
`{json, problems, ignored, warnings, count}`. It writes NOTHING: `problems` is
the upload's own validators run dry. The model is given a two-week table of
dates (it miscounted weekdays without one), must decide `repeats` right after
copying the item's own words (`said`), and both are taken off after. **A series
is one item** (Gil, 2026-12-21): code reads the item's words plus the clause of
the text it came from, and the repeat they say wins — "every weekday" is
weekly Mon-Fri, "mondays", "every month", "every morning"; a series the model
wrote out day by day is folded back into one, on the weekdays its copies fell
on, but two exams with one title stay two. Also from the words: an hour the
text never says makes a to-do, a non-date or an end not after the start is
dropped, a lone weekday a week late ("by friday") moves to the soonest, a
priority nobody gave goes, "every other week" is weekly, 2 apart
(`recur_every`), and an item not in the text is a warning. Probe (12 phrasings, local
model): ~15-35 s a draft, ~100 s when it writes a series out before it is
folded; a list cap to stop that was tried and dropped, because the copies
filled it and pushed the next item out. Not the engine and not a second parser: the result is a file the
person checks, and `POST /upload` judges it like any other. On the Mac, the
line and button at the top of the upload dialog; on the iPhone, the first
section of Add or upload (it needs the hub's model, so offline it says so).

**Nothing already there is added twice** (Gil, 2026-12-01; the BULK paths
only: this upload, applying a saved plan, and the Mac's calendar importer;
forms and voice make exactly what was asked). An event is a duplicate of one
with the same title (capitals and spacing ignored), on the same day, at the
same start time; the end does not count. It is judged per single event, so a
repeating event is made and then loses each occurrence already on the
calendar: re-uploading a work week with one more weekday adds only that
weekday. An open to-do is a duplicate of one with the same title, list and
due date. A skip says why, and a plan's preview lists what it will skip.
`db/duplicates.py` (`duplicate_event`, `drop_duplicate_occurrences`,
`duplicate_todo`), `test_bulk_duplicates.py`. After an upload the phone
reloads its calendar at once, and a series says how many events it made.

## History: what was done, where, and how

**What** (TASKS 63, 2026-11-29): Account ▸ History lists every command the
assistant handled for you, grouped by day: when, on which device (by its own
name), whether it was spoken or typed, what it did, and, when the hub re-read
a phone's command and changed it, both readings. Since 63d (2026-11-30) it
also lists what was done BY HAND (an editor, the "+" sheet, the Mac window, a
to-do ticked) and BY UPLOAD (a JSON file), each with the device and the item
as it was, so a deleted event keeps its name. Filter by spoken, typed, other
prompts, by hand, uploaded or fixed by the hub.

**Where:** `GET /history` (`features/account/history.py`, `routes.py`); the
Mac's `calendar_ui/history_view.py` in the Account panel; the iPhone's
`Views/HistoryView.swift` (Account ▸ History), which shows its last copy,
labelled, when the hub is away (the backup holds no command memory).

**How:** a read view, not a new log: the command memory (`intent/memory.py`,
per user, durable) joined with the offline log (each phone reading the hub
replaced). Each command records the device the SERVER verified, so a spoofed
id shows as "Unverified device", and how it arrived (`input`: voice or text,
from the client; unknown is shown as "Prompt", never guessed). Every string is
plain text in the view.
Writes that never pass the engine are recorded at the two doors they use,
by `features/account/activity.py`: request hooks on the API's own
create/change/delete routes and POST /upload (keyed on each route's rule; the
device is the one the request's `X-Device-Id`/`X-Device-Token` prove, which
the phone now sends on every request), and the Mac window's database facade
(`calendar_ui/merged_db.py` `_BY_HAND`). They go into an `activity` table of
the person's calendar file (`db/activity.py`), so the sync copies a change
made on the Mac to the hub's History. Kept `history.keep_days` (365).

## Update everything

**What** (TASKS 77): one command on the hub, or the "Update MACalendar"
shortcut, brings every device to the newest `main` (the PC, then the Mac,
then the iPhone) and ends with what to check on each. **Where:**
`assistant/host/update_all.py`; INSTALL.md "Updating every device". **How:**
the installer's own update and `--verify`, the Mac's logged-in runner for
signing, and a clean phone build every time (a reused build folder once
installed a stale app). Devices come from the gitignored `config.yaml`.
**Each device waits for its own CI checks on `main`** (2026-12-19,
`assistant/host/ci_gate.py`): red or still running skips that device only,
naming the check; `--skip-ci` overrides.
**Automatic, per device, from the PC** (2026-12-19,
`assistant/host/auto_update.py`): a systemd timer on the PC updates each
device on its own as soon as its checks on `main` are green; pause, resume
and status per device from the PC. Fails closed; three failures per commit;
the PC waits while in use. **Settings ▸ Server ▸ Automatic updates** on the PC
shows each device's version and last outcome, a pause switch per device, the
timer on/off and Check now (`/auto_update`, `assistant/host/auto_update_panel.py`).


**Auto-reinstall (TASKS 66, 2026-12-01):** between updates the Mac keeps the
phone app installed on its own: `scripts/macalendar-autoreload.sh`, a launchd
agent that rebuilds and reinstalls it when the last good install is 6 days
old and the phone is reachable, which renews the free profile before it
expires (TestFlight is not planned). `status`, `pause`, `now`, `logs`,
`uninstall`; its state is `~/.macalendar-autoreload/`. Details:
[SYSTEM_IPHONE.md](SYSTEM_IPHONE.md#keeping-it-installed-the-weekly-renewal).

## Device names

**What** (TASKS 62): every surface names a machine by its own name, never by
the category it routes as. The hub is called by the name set on it (Settings
▸ Server, or the installer); a phone by the name given to it. **Where:**
`assistant/device_identity.py` (this machine), `POST /devices/<id>/rename`,
`GET /devices` (`this`); the Mac's Account tab ▸ Enrolled devices
(`calendar_ui/device_list.py`, Rename…); the iPhone's `API/Hub.swift` (the hub's
name on every screen), Settings ▸ the server page ▸ Names, and a skippable
"Name this phone" after pairing. **How:** a name is display only; the id,
token and stream never change. Names come from outside, so they are cleaned
(no control or bidi characters, 64 max) and shown as plain text.

## Tab names

**What.** Every tab is called MAC and its name, one C when the name starts with C: MACalendar, MACTasks, MACTimer,
MACoursework; the Ask tab is MAChatbot. The names below in this file are the inside ones, which never change: they are
the settings key, the address and the store. **Where.** `label` in `features/<name>/feature.py`, the shipped
description and the phone's `FeatureRegistry`; `tests/unit/test_tab_names.py` holds the three together.
MAC is drawn in ONE colour in every tab's name, amber unless another is picked in Settings ▸ Tabs on the computer or
the phone; kept in config.yaml `tabs: mac_colour:` and sent in every `GET /features` manifest so both draw the same;
changed with `PATCH /features` `{"colour": "#rrggbb"}`, `""` for the default (`features/settings.py`, the sidebar's
`NavButton`, the phone's `MACName`).

## Tab playground: tabs made from a description

**What.** A tab built from DATA instead of code (T9, `assistant/playground/DECISION.md`):
a description names blocks (heading, text, list, form, button, stat; text_pair —
two texts side by side, one section a day, from the tab's own records or from
a WORK in a texts folder the config names (`playground.reading_corpus`, under
`jude.path` when relative; `playground/reading.py`: found by name at any depth, never a
path, nothing copied out, the day turning over at a set hour, a missed day
moving on or waiting; `then` lists the works read after it, one pointer across all; `begin` starts at a chapter (or a daf), `numbering: daf` names a tractate's amudim, a work numbered by passage alone reads a passage a day, and a reading that moves by the date must name its `start`; the phone's copy, `ReadingDay.swift`, is held to it by `scripts/reading_parity.py` on a Mac); day_marks — a done mark per day and
the streak; daily_line — one line a day from the tab's own records, per genre (a choice field), with Shuffle (kept for the day) and Suggest: the model writes as many new lines as asked (over-asked, near-copies of what is there dropped by `similarity`, the most different kept, asked again when short), steered by a request typed for that time and the tab's own brief (`about`, up to 1,500 characters), under Any each genre given its number of lines up front, in a new order each time, so a line's genre is decided before it is written (guessing it after was measured at 22-68% on the hand-sorted bank); written by `playground.suggest_model` (default a larger local model, falling back to `ollama.model` when this machine lacks it), off the window's thread on the computer; Suggest and its drafts fold under More lines, open while drafts wait; What to ask next writes three follow-up questions, kept for the day; under the card, Or try offers three more lines of the same genre (the same on every device), Use making one today's; `hint` words Suggest's request box per tab; a form with `follow` starts on (and keeps to) the genre picked on its daily line; they wait in a drafts set until accepted one at a time or all; the day's line can be reworded or removed (after a Yes) from its card, and a draft reworded before it is accepted (`playground/daily_line.py`, 2026-12-07); table — records grouped with a count, a sum and a bar; cards —
the items of an app source with the keys that source declares, each drawn as
its kind, a running clock ticking, and the item's buttons; apply — pick an
item, a date on a date picker and how many times, Preview what it would make
and what it overlaps, then Apply; a list may carry `search` (every word must appear, whole-word hits first), `filter` (a choice field) and `top` (Show k, adjustable, "Showing k of N"), the same rules on both clients (`playground/listquery.py`, `PlayListQuery`), and its delete asks first; list_editor — an ordered list editor over an
item's list, saved whole and validated by the server again (an item may hold several
lists, one table each, and item-level `fields`; cells are text, number, bool, a
`choice:a|b`, an `option` or several `options` picked from what the server sends with
the item; Save as under a new name; "Unsaved changes" until saved); grid — a table
whose COLUMNS come with the data (`spec.GRID_SOURCES`): a header to sort by on
screen, a Columns menu kept by the source's own action, Copy, Export CSV (Share on
the phone), a row's `why` as its tooltip (a tap on the phone), the summary, notes and
missing lines above; drop — files dropped, chosen, pasted or picked from Photos,
sent as one multipart request through ONE upload action (`spec.UPLOADS`: the route
and, per part, the file kinds it takes; anything else refused on the device), off
the window's thread with "Reading…", folding to one line saying what is loaded; query_table — a
source summed in groups by FIXED queries, a group-by and a filter per dimension
picked on screen, a bar per group: the code atlas source `code_files`, every
tracked file placed once by platform, layer, feature, language and category,
`playground/atlas.py`), data sources (the
tab's own records, to-dos, today's events, counters, timers, saved plans and their applications: `spec.SOURCE_KEYS`)
and actions (add / change / delete a record, add / tick a to-do, make a timer
or a counter, start / stop a timer, press a counter up or down, preview /
apply / save a saved plan, take an application back after a Yes, and delete
one item of an app source: a to-do, an event, a timer, a counter, a course, an
assignment, a saved plan, a routine, a logged workout, a past ranker search, a
flashcard set or a Jude conversation, each a named action over the route the
tab already had, its card's Delete asking "Delete <title>?" with what goes
with it, No by default: `spec.DELETE_ACTIONS`), from fixed lists. With these, the saved-plans screen can be a tab of the user's own. A tab may keep more than one RECORD SET (`sets` beside `fields`, a block's
`set` naming which it reads and writes; rows of a set live under
"<tab>:<set>", `/tabs/<name>/rows?set=`). A stat or grouped table may count only this month's or this
year's records, or this year up to this month (`period`: this_month /
this_year / year_to_date; `date_field` a date or a YYYY-MM month key). A period_grid lays the rows of one record set
(categories, say) against a month picked on screen, its number columns kept
in another set, one record per month and row, pre-filled from the row's
default or last month, with computed columns (minus / plus / percent, named,
never an expression), a totals row, a column coloured green at or above
zero and red below, an editable note per row, and (`bars`: budget, actual)
a pair of bars per row, the actual green within the budget and red over it. A flags
block reads a period grid's stored months (`grid`, `budget`, `actual`) and
lists, by fixed computations (`spec.FLAG_CHECKS`), the rows over budget two
months or more running, the biggest overspends, and the last three months
against the three before. A tab may carry `settings` (fixed keys; `currency`, a
three-letter code) and the stat, the period grid and the flags show amounts in
it. A time_chart draws sums of number fields of a set by month
over the last N months, bars or lines (painted on the Mac, Swift Charts on
the phone). The user's tabs are rows in their calendar file and never enter the repository;
built-in tabs will ship as description files (`playground/builtin/`) and
retire their hand-built screens one by one. The first is Tasks
(retired 2026-12-02: Mac `todo_view.py`, phone `TasksView` / `TaskRowView` /
`TagHistoryView` gone; the tags "i" is the `tags` cards' `info`, shared
to-dos are grouped by person only when Account says so (`grouped`), and an
event's Show in Tasks scrolls to the card; `playground/builtin/tasks.json`: add a task, a count, Today and General as two
card lists (`cards.match`: items whose key equals a value), with due date
coloured by how soon, priority, how many, tags and whether it is on the
calendar; Done, Up / Down in its list (`POST /todos/<id>/move`), To calendar,
Unlink, Delete, and Edit for title, priority, due date, list, notes, quantity
and tags; the done ones in their own cards (`cards.completed`) to untick, and
Clear all after a question that states the count (`cards.clear`,
`spec.COMPLETABLE`); the open ones ordered on screen as listed, by due date or
by priority (`cards.sorts`, `spec.SORTS`); buttons that sync today's events
into Today and the coming week into General and clear the synced ones after a
Yes (`spec.BUTTON_ACTIONS`: `POST /todos/sync`, `DELETE /todos/synced`); the
open ones filtered on screen by one tag or none (`cards.filter`); the tags as
cards (`tags` source: how many open tasks carry each, New tag, Delete after a
Yes, Tag mode on or off: `PATCH /config` `todo.auto_tag`, so every new task
gets it) and the past tag suggestions with their answer, answered again or
hidden (`tag_suggestions` source, `POST /tags/suggestions/revise`); a task
linked to an event picked from a week back to two months on (the card's `link`
detail, `todo.link`: `PUT /todos/<id>/link`) and the card naming that event;
shared to-dos mixed in and headed by person (`whose`, `cards.sections`); a
task's steps on its card ("1/3 done") and in its `subtasks` detail: add,
rename, tick, delete after a Yes (`GET/POST /todos/<id>/subtasks`,
`PATCH/DELETE /todos/<id>/subtasks/<sid>`: a step is only reached through its
own task, and deleting a task takes its steps); a task's files, kept on the
hub under a name the hub made (`features/tasks/attachments.py`: 25 MB a file,
20 a task, names cleaned, always served as a download; `GET/POST
/todos/<id>/attachments`, `GET/DELETE /todos/<id>/attachments/<fid>`), in the
card's `files` detail (Add a file picked on the device, Open, Delete after a
Yes) and two buttons for `todo.attachment_copies`: every device keeps a copy
(fetched after each view, opens offline) or each file is fetched when opened),
then Timer (`timer.json`: timers and counters as cards, start / stop,
press up / down, make one; Edit a timer's or a counter's settings (name,
type, rate, currency, colour, longest session, price, who pays, archived:
`spec.ITEM_FIELDS`); open a timer's sessions, a counter's presses one by one
or by day / week / month, and its payouts (`spec.DETAILS`); a session added by
hand, edited, split or deleted and a press edited or deleted from its detail
list (`spec.DETAIL_ROWS`: `POST /timer_sessions/<id>/split`,
`PATCH /counter_presses/<id>`; times typed as YYYY-MM-DD HH:MM, a delete asked
first), a press added by hand at any amount, a payout edited or deleted; a
counter hard-reset after a question that says how many presses it discards
(`POST /counters/<id>/reset`, `PATCH`/`DELETE /counter_payouts/<id>`); the
archived timers and counters in their own cards (`cards.archived`), to
unarchive; each card drawn in its item's colour; cash a counter out
after a Yes; the old Stats view as a `session_totals` block: a period (the
last 7 days, 30 days, all time), tiles for time tracked, earnings per
currency, timers and sessions, the active timers ticked to count a subset,
and Export CSV of the sessions behind them (`features/timer/totals.py`; a
title that starts like a formula is written as text), with the old top bar's
line for today above the tiles (time, counted, earned and owed per currency,
running); money on a timer or counter card reads "owed to you" or "you owe" by
who pays; a card with more than
four buttons keeps its first two and puts the rest under More;
`test_tab_builtin_timer.py` keeps the list of what the old screen
does and what is still missing), then Coursework
(`coursework.json`: the open assignments as cards with their course and due
date and a Done button, courses with their open count, add a course, add an
assignment with its course picked by name; a form for an app's own item draws
the inputs its action declares, `spec.ADD_INPUTS`; a course's Edit for its
name, number, colour and partners, Up / Down to reorder (`POST /courses/<id>/move`),
its assignments, done ones too, as a detail list whose rows tick, go to the
calendar, change or delete, and Clear done after a question that states the
count; an assignment's title and due date edited, its due date coloured by how
soon it is, and put on the calendar once, `POST /assignments/<id>/event`), then
Workout (`workout.json`: this week's planned sessions, the latest logged
workouts with their length, sets done and notes (notes edited:
`PATCH /workout/sessions/<id>`; its sets in order as a detail list, skipped
ones said), a count, the routines the assistant drafted (Approve:
`PATCH /workout/templates/<id>/approve`, or discarded after a Yes), the saved
routines, and Stats: the last 7 days, the last 30 and all time (workouts,
sets, volume, training time) and each exercise's best and most recent set,
computed once in `features/workout/stats.py`; logging a workout live, the
routine builder, editing logged sets, the exercise catalogue and the phone's
Mac-free Workout stay on the hand-built screens), then
Teach (`teach.json`: the labelling game as a `pick_queue`, one title at a time
from the queue `/labels/next` builds, the categories as buttons, the guess
after the title, Skip, a bar through the batch, how many were taught in all and
how many more wait, Keep going, Learn again when due and what it did; it gives
the Mac the game too), then an Account (`account.json`: the person's History and
the enrolled devices, each renamed (Edit: `POST /devices/<id>/rename`) or
revoked after a Yes (`device.revoke`: it keeps only an isolated stream of its
own); the Account screen itself is never retired; signing in, passwords, people and sharing stay in the
hand-built screen on purpose), then Ranker (`ranker.json`: the table on screen ranked by
the ranking in use, best first, each row's rank, score and columns
(`ranker_result`, the same `rank.py`); the number list with how many, the
filter switch and the picture numbers the table lacks, edited as text
(`ranker.numbers`: `PUT /ranker/numbers`); the saved rankings, one used
(`POST /ranker/rank` with its name) or deleted after a Yes; New search after a
Yes; the past searches as cards, opened back onto the screen, renamed or
archived; since 2026-12-24 the whole Mac screen: a `drop` block loads tables
and pictures, a `grid` block draws the ranked table and the `list_editor`
edits a ranking's three lists — the Mac panel retired (`catalog.MAC_RETIRED`)
while the phone keeps its own screen for Mac-free ranking, DEVQA Q90), then Flashcards
(`flashcards.json`: a study session over what is due in every set, text cards
only, the answer revealed before the four grades, through the same
`pick_queue`; the sets with their counts, Edit; a basic card added to a set),
then a read-only Jude (`jude.json`: whether it can answer and why not, the
conversations kept here, each opened as a read-only detail list; it never
starts Jude), then Calendar (`calendar.json`: today, the week ahead, an
event added by hand with a day and HH:MM times), each shown as a second row
"<label> (described)" beside the real screen only
with `playground.builtin_descriptions: true` (on the phone: Settings ▸ Tabs ▸
"Try the described tabs"; the descriptions ship inside the app, the repo's
`playground/builtin/` folder bundled as a folder reference by
`scripts/xcode_add.py --resources`, so the phone draws one on a train before it
has ever read it from the Mac). On the Mac each custom tab is a
sidebar row after the built-in ones. A tab is made and changed in the desktop
editor (More ▸ New tab…, or Edit tab on a tab): a list to open any tab of
your own, a tree of its fields and blocks (each moved with Up / Down or
removed), a properties panel with an editor for every property of every block
(fields picked from the tab's own, actions ticked), a live preview drawn by the
real renderer over the records it would read (POST /tabs/preview, read only),
the JSON, the schema's problems in plain words with the block they belong to
drawn red, and Delete tab behind a confirmation. A built-in's shipped
description opens READ ONLY and is duplicated into a tab of your own. It saves
through PUT /tabs/<name>.

**Where.** Schema `playground/spec.py`; store `db/playground.py`; routes
`playground/routes.py` (`/tabs…`, one-call `/tabs/<name>/view`, the editor's `/tabs/preview`); the list of
both kinds `playground/catalog.py`; the HTTP client every desktop renderer
shares `playground/client.py` (hub first on a replica); Mac renderer
`calendar_ui/playground/` (`blocks.py` the block registry, `panel.py` one tab,
`host.py` the sidebar rows, `editor.py` the editor); phone renderer `MACalendar-iOS/Features/Playground/`
(`PlaygroundBlocks.swift` the block registry, `PlaygroundStore.swift` the
phone's cached copy and the actions, `PlaygroundTabView.swift` one tab), its
tabs after the built-in ones in the tab bar (`ContentView.contentTabs`).

**How.** A description is validated on the way in and on the way out; one
that does not validate is skipped with its reason, and a block a client does
not know is a one-line note, never a crash. Adding a block is one class and
one registration line in each renderer (`@block("name")` on the Mac, a
`PlayBlocks.registry` entry on the phone). The phone keeps the list and each
tab's last view in its `playground/` folder, so a tab draws offline; a write
goes through the offline queue and shows at once. Every text from a description or a
record is drawn as plain text. Tests: `test_tab_playground.py`,
`test_tab_catalog_client.py`, `test_tab_renderer_qt.py` (real clicks),
`test_ios_playground.py`, `test_tab_editor_qt.py` (the editor, real clicks).
The editor reads the block types and each one's properties off `spec.py`
(`editor.BLOCK_MODELS`), so a block added to the schema is editable at once.

**Books on this phone.** The texts folder stays on the hub; `GET /library?q=` searches it by name (the work before its commentaries) and `GET /library/<lang>/<work>` sends one work. The phone's Settings ▸ Books on this phone gets and removes works (`LibraryStore`), offers the works its tabs read first, and a daily reading whose works are all kept is drawn from them on the phone, moving on without the hub. Every work carries its Hebrew name (`titles.json` beside the language folders, from Sefaria's public table of contents), a search matches Hebrew too, and `GET /library/browse?path=` lists the library a level at a time (Settings ▸ Books on this phone ▸ Browse all books). Holding a passage of a reading offers Ask Jude: highlight the words, write the question, and the Jude tab opens and asks it (`JudeInbox`).

**The foot of a reading, and a past day's zoom.** A reading's page ends with Back to top and, beside it, Mark as read (Unmark once marked): the same mark as the day's square, for the reading's own day (`day` in the text_pair's data, turning over at its hour). The pop-up a past day's square opens has the reading's zoom too, the same setting as the page (Mac: a slider; phone: the magnifier in its title bar). Task ticks are drawn larger on both, to hit at a glance.

**A list editor's cell may also be `option_new`** (2026-12-24, Workout): one of the item's options or a new name typed (an editable box on the PC, a field with a menu on the phone). A ticked cell draws its box in both states, the spare width goes to the first column, and a table is as tall as its rows up to twelve.

**One card design (2026-12-24, critique #7, #6, #16).** Every cards block draws the same card, on the PC and the phone: the title and a ⋯, one big FIGURE (the first shown key of kind duration, count, money or due) with its label under it, at most three facts written "label value" with an empty one left off (the rest under ⋯ as Details), and ONE primary option (the first action that is not a move, a delete or asked first; else the card's first list; a counter's + and - are a pair); everything else under ⋯, a delete last on its own. What is which is decided once on the hub (`spec.card_shape`, sent as `shape`), so both apps agree. On the PC the cards sit in a grid of at most 420-point cards (`card_grid.py`), as many columns as fit; a timer keeps its Start / Stop with icons (option B, 2026-12-06). A running item is tinted, its figure ticks in the accent, and the timers' totals tick with it (`ticking` and `as_of` in the totals; `blocks.ticked`). A compact list (Tasks, layout A) is neutral rows, marked only when overdue (red) or due today (orange), a Hebrew title turns the whole row right to left, and a click on a row opens the task. A tab may cap its content's width (`width`, 480-1600 points, centred; Tasks 960); a folding heading is smaller than what it folds, and an add form grows no wider than 560 points.

**Day marks and long tabs.** A day_marks block is one line (the run) that opens to the days under their weekday, each with its date, with an i that explains it (`info`); a long tab ends with Back to top. Account is always the last tab. Photo Finder is a person's own tab from two blocks: `photo_sources` (the folders it reads, Add folder on the computer that has it, Remove asked first, Read new photos, Find faces) and `face_search` (a picture chosen on the device, folders and a period, the best photos as thumbnails, POST /photos/search/face). Two more blocks: `photo_search` (typed words become a checked filter, the best photos come back each saying who, when and where it matched; a name nobody has named yet is asked about, never guessed; POST /photos/search through the named action `photo.search`) and `who_is_this` (one face at a time: a suggested name, a typed name, Not a person, Skip, Never ask; `photo.who`), which is how faces get names for a search by words. A search by picture looks for a person or ANY object (9h.7): the object is circled with a finger or the mouse; DINOv2 vectors per photo and per window find candidates, then SIFT keypoints inside the circle and a RANSAC homography mark the same object first (`assistant/photos/objects.py`, POST /photos/search/object). A phone adds its own photos from the Photos tab (iOS permission, all or chosen), sending reduced copies the PC indexes (a 1280 px working copy beside the thumbnail). It runs behind the scenes: the phone sends new photos on its own (Settings > Photo Finder: on by default, Wi-Fi only, battery at least 70% or charging, how often, batch size), and the PC reads new photos in its folders and looks inside them every `photos.refresh_minutes` and as soon as photos arrive (`assistant/photos/autorun.py`). Object vectors live in a FAISS index beside photos.db (`vector_index.py`), added to as photos are looked inside and rebuilt from the table when a source goes. Words about what is IN a photo ('beach', 'handwritten notes', 'a dog') are ranked by CLIP (ViT-B/16, `clip.py`), within what the time, place and people in the words allow; each result says what it looks like. The search box takes any number of results, 1-200, and **More options** (2026-12-06, folded, nothing set by default): a From and a To date, people picked from the names given (all of them in the photo, or any), a place, which folders, and the order (best match, newest, oldest); each one set takes the place of what the words say about it, a search may be options alone, and a picture search honours them too (`query.apply_options`, `options` on POST /photos/search and on the picture searches' form). Photos of someone without a shirt are hidden from every search by default (Settings > Photo Finder on the phone, a checkbox on the PC; only photos with a face are checked, threshold set by looking at the library), and a search that hid some says so with Show them. A burst's near-identical shots (within 15 seconds and CLIP-alike by 0.96, `clip.bursts`) fold into its first, and the search says how many, with the same Show them. Words typed with a picture only narrow when, where and with whom: "me", "this person" or "my face" mean whoever is in the picture, a model's reading keeps only the names, places and dates the words actually say (`query.grounded`), and words that would leave no photo are set aside and said so; the answer lists what the search did step by step (`steps`), shown under the results on both apps. Both apps run a picture search as a job (`job=1`, `GET /photos/search/jobs/<id>`, `assistant/photos/jobs.py`) and show its steps while it runs: reading the words, finding the face, comparing with every face, putting the best first. Tasks is layout A: Add task (a create block whose form taps its list, due day, priority and tags), a Today / General switch (`segments`), compact rows (`compact`: a tick, the title, chips, and ⋯), and Done, Tags and Settings folded. On the PC (2026-12-05 tidy) Add task is the theme-coloured button, the switch is one control with the picked side filled, a row's title and ⋯ have no boxes, a due chip says Today / Tomorrow / a weekday / "Mon 14 Dec" on both apps, and Back to top shows only when there is something to scroll. A task's steps open as a checklist on both apps: how many are done with an "i" explaining steps, a tick per step (crossed out when done), rename and remove, and a line to type the next step (the answer carries `checklist` and `info`). Every card option is filed under a group with a sentence (spec.ACTION_HELP), shown in More. A reading zooms on a continuous scale, on one language or both. A passage held down (phone) or right-clicked or held with the mouse (PC) asks Jude about it: highlight the words meant, type a question, and Jude opens asking it with the passage and where it is from (`AskJudeDialog`, `python -m assistant.jude.app --ask`). The library is browsed in Sefaria's order on both apps (sections, the books of Tanakh, the six orders and their tractates, commentary shelves after the text; `library_order.py`), a search result says where it sits, and a reading's plan is built the reader's way (2026-12-05): books in any order, each opening to the sections it is read from and to, a book more than once if wanted, moved up and down, removed, added by search or from the library's sections (`parts` on the reading; the phone's ReadingDay.swift reads them too, held to the hub by scripts/reading_parity.py). A `create` block is one New button for several kinds (Timer, Counter): pick the kind, then its settings (name, colour, amount per hour or per press, currency, type, who pays). A heading with `fold` folds the blocks under it (Archived starts folded). A heading with `sub` is a smaller label inside a section that does not end its fold (Timer's Archived: Timers, then Counters). A counter shows Payout (owed since the last cash-out) and Paid out (every cash-out, all time). A day's count never goes below zero: − with nothing pressed today says so, and a press from an earlier day is taken off in Every press (the hub refuses it too, 409). A period_grid with `editable` gets an Edit switch at its top: rows renamed in place, their other fields behind …, removed after a confirm, added at the bottom, switched-off rows shown (greyed) only while editing.

**Show / hide.** Each of the person's tabs has a "Show <label> tab" switch in Settings ▸ Tabs on the phone and the Mac, listed by itself from `GET /tabs` (every tab carries `visible`); `PATCH /tabs/<name>/visible` writes the hub's `features:` map under `tab:<name>`, so every device follows.

## The table

| layer | feature | in one line | mainly lives in |
|---|---|---|---|
| UI | [Other people's calendars sit behind yours](#other-peoples-calendars-sit-behind-yours) | link-feed and shared events draw muted under your own; their all-day items are chips in the strip | `feed_events.py`, `allday_pill.py`, `stack_layout.py` |
| hybrid | [Go to what a command made](#go-to-what-a-command-made) | buttons at the bottom of the result card open the event or to-do the command wrote | `engine/__init__.py` (`go_to`), `thinking_panel.py`, `thinking_hud.py`, `window.show_item`, iOS `ThinkingView.swift` |
| backend | [An event that is also a to-do says why](#an-event-that-is-also-a-to-do-says-why) | the trace names both readings and the reason; the reply carries `linked` | `engine/__init__.py` (`_note_linked_todo`) |
| backend | [Paste any share link](#paste-any-share-link) | "Add link" takes an embed link, iframe code, calendar id or iCal address | `calendar_sync/ics_subscription.py` |
| hybrid | [Tab playground](#tab-playground-tabs-made-from-a-description) | tabs made from a description over shared blocks; the user's are data, not code | `assistant/playground/`, `calendar_ui/playground/`, `Features/Playground/` |
| UI | [Navigation chrome](#navigation-chrome) | sidebar, mini calendar, tabs, Today | `sidebar.py`, `window.py` |
| hybrid | [Device names](#device-names) | each machine by its own name; rename from Account or Settings | `device_identity.py`, `device_list.py`, `Hub.swift` |
| backend | [Update everything](#update-everything) | one command or shortcut updates the PC, the Mac and the iPhone | `assistant/host/update_all.py` |
| backend | [Update everything](#update-everything) ▸ auto-reinstall | the Mac renews the phone app's weekly free profile by itself, every 6 days | `scripts/macalendar-autoreload.sh` |
| hybrid | [History](#history-what-was-done-where-and-how) | every command, by device, spoken or typed, and what the hub fixed; what was done by hand or by upload | `features/account/history.py`, `calendar_ui/history_view.py`, `HistoryView.swift` |
| backend | [JSON upload](#json-upload-of-events-and-to-dos) | many events and to-dos from one JSON file, checked, idempotent; Draft with AI writes the file from words | `assistant/upload/` |
| UI | [Design system & theming](#design-system--theming) | light/dark, live accent, fonts, toasts | `styles.py`, `Theme.swift` |
| UI | [Direct editing & undo](#direct-manipulation-editing--undo) | drag-reschedule/resize, dbl-click create, ⌘Z | views, `window.py` |
| UI | [Morning briefing](#morning-briefing) | Brief Me: today summarised + spoken | `day_view.py` |
| UI | [Tasks power features](#tasks-power-features) | sorts, reorder, cal→tasks sync, Today/General | `playground/builtin/tasks.json` |
| UI | [Search & jump-to-date](#search--jump-to-date) | toolbar search over events/tasks; type a date to jump | `window.py`, `SearchView.swift` |
| UI | [Small conveniences](#small-conveniences) | duplicate event, week numbers, Timer CSV export | `event_dialog.py`, `month_view.py`, `features/timer/totals.py` |
| UI | ["How to Talk to Me" tips](#how-to-talk-to-me-tips) | a 4-step "how it works" + 5 short voice-phrasing tips, every example verified on the engine (Settings → Assistant, Mac and iOS) + a one-line hint above the phone's mic keyed on the reply | `tips.py`, `tips_dialog.py`, `TipsView.swift`, `GET /tips` |
| assistant | [Personal lexicon](#personal-lexicon) | the engine's word lists, extendable from Settings so it learns how you say things | `intent/lexicon.py`, `/lexicon` |
| assistant | [Words that name a time](#words-that-name-a-time) | "now", "midnight", "at sunset", "at candle lighting" and your own ("lunch break = 13:30", "mincha = sunset-20") read as clock times — one table | `intent/time_words.py`, Settings ▸ How I say things |
| UI | [Foldable settings sections](#foldable-settings-sections) | every Settings group folds, on both apps; they start all closed, all open, or as you left them (your choice) | `settings_dialog.py`, `SettingsView.swift` |
| hybrid | [Calendar views](#calendar-views-month--week--day) | month/week/day/agenda browsing + event CRUD, drag, undo | `calendar_ui/`, iOS views, `db.py` |
| hybrid | [Tasks](#tasks--to-dos) | Today/General/Ideas and your own lists, priorities, quantities | `db.py`, `tasks.json` |
| UI | [To-do lists](#to-do-lists--today-general-ideas-and-your-own) | Ideas (no dates, Surprise me), lists you add, the switch built from them | `db/todo_lists.py`, `tab_lists.py` |
| hybrid | [Linked to-dos and events](#linked-to-dos-and-events) | a to-do and an event as ONE thing — link any pair from either side, or add the other half; "call the plumber" does it by voice | `db.py`, `link_picker.py`, `LinkedTodo.swift`, `/todos/<id>/link` |
| hybrid | [Tag discovery](#tag-discovery--the-class-set-grows-with-consent) | consent-based new classes + history | `actions/todo/tag_discovery.py` |
| hybrid | [Share event as .ics](#share-event-as-ics) | one event → RFC 5545 file, both platforms | `ics_export.py`, `event_dialog.py` |
| hybrid | [The day panel](#the-day-panel) | one on/off summary of today's events + tasks; server owns the wording; the phone lodges a week ahead so it arrives with the Mac asleep | `notify.py`, `notifier.py`, `GET /digest[/upcoming]`, `ReminderScheduler.swift` |
| hybrid | [Pre-event notifications (dormant)](#pre-event-notifications-dormant) | server computes policy; per-category mute — superseded by the day panel above, kept behind a flag on the MAC only (the phone's half is retired). The live "Up Next" lock-screen card is not dormant and still runs | `notify.py`, `LiveActivityManager.swift` |
| hybrid | [Home-screen widget (iOS)](#the-home-screen-widget-ios) | "Up Next" + what's left of today, advancing with nothing of ours running | `MACalendarWidgets/UpNextHomeWidget.swift` |
| hybrid | [Voice I/O & capture controls](#voice-in--voice-out--capture-controls) | hotkey/stop-phrases/review-bar; engine-selectable STT; spoken replies | `stt/`, `Voice/`, `tts/` |
| hybrid | [Edit-transcription gate](#the-edit-transcription-round-trip-needs_edit) | doubted words → editor → learned | `engine/ingest/repair.py` |
| hybrid | [Confirm-create gate](#the-confirm-create-gate-confirm_create) | "should I add yoga tomorrow?" → Add / No, never a silent guess | `decompose_validate/object_rules.py`, `/voice/confirm` |
| hybrid | [Self-check & revert](#background-self-check--one-tap-revert) | background re-reasoning, one-tap undo | `engine/__init__.py`, panels |
| hybrid | [Review panel / HUD](#the-review-panel-thinking-hud--ios-timeline) | live chain-of-thought card + history | `thinking_hud.py`, `ThinkingView` |
| hybrid | [Users, sign-in & sharing](#users-sign-in--sharing) | an admin + users, each with their own calendar, to-dos and learning; share whole calendar view/edit; Account tab = admin dashboard | `assistant/users/`, `users_dialogs.py`, `UsersViews.swift` |
| hybrid | [Profile photos](#profile-photos) | each person sets their own photo (Mac Account tab / tap your picture on the phone), the admin can set or remove anyone's; shown wherever their initial was | `users/registry.py`, `account_panel.py`, `UsersViews.swift` |
| iOS + API | [Offline reader on the phone](#offline-reader-on-the-phone) | the phone reads and does a command first (rules, else Apple's on-device model), online or away, without waiting; the Mac re-reads and wins | `assistant/offline/`, `OfflineReader.swift` |
| mac | [Command graph](#the-review-panel-thinking-hud--ios-timeline) | the HUD's Graph view: each ask → rules or model → what it became; hover follows a lane, click explains a node | `command_graph.py` |
| hybrid | [LLM console](#the-llm-console) | the panel's third view: every model call, with its caller | `llm_bus.py`, `thinking_panel.py` |
| UI | [Show hours](#show-hours) | Week and Day draw only the chosen hours (e.g. 7 AM–midnight), filling the window; an event outside widens them | `visible_hours.py`, `AppSettings.swift` |
| assistant | [Days said by name](#days-said-by-name) | Hebrew dates, holidays, erev/motzei, Rosh Chodesh, Easter, Eid, "Dana's birthday" → the right day; a switch per family | `named_days.py`, `intent/pretag.py` |
| hybrid | [Personal vocabulary](#personal-vocabulary) | user's words fix transcripts first | `stt/vocab.py` |
| hybrid | [Command memory](#command-memory--feedback) | every command + verdicts, mined | `intent/memory.py` |
| hybrid | [Tag suggestion history](#tag-suggestion-history) | the reviewable record behind the ask | `tasks.json` (`tag_suggestions` cards) |
| hybrid | [Import & connected calendars](#calendar-import--connected-calendars) | .ics/macOS import; ICS subscribe; Outlook 2-way | `window.py`, `calendar_sync/` |
| hybrid | [Workout & training](#workout--training-scheduling) | templates, live sessions, observance-aware planning | `actions/workout*`, `Features/Workout/` |
| hybrid | [Timer](#timer-work-tracking) | per-project work + earnings | db `timers*`, `playground/builtin/timer.json` |
| hybrid | [Counters](#counters) | tap counters + payouts | db `counters*` |
| hybrid | [Saved plans](#saved-plans-a-named-set-of-events-put-on-a-week-or-a-month) | a named set of events put on a week or a month; made in an editor, from JSON, or from this week's calendar | `assistant/plans/`, `plans_dialog.py`, `PlansView.swift` |
| UI | [Each kind of day in its own colour](#each-kind-of-day-in-its-own-colour-tasks-78) | Shabbat, chag, chol hamoed, fasts and minor festivals tint the whole day, colours in Settings; nothing new blocked | `observance.day_kind`, `settings_dialog.py` |
| hybrid | [Teach](#teach--the-labelling-game) | the labelling game — label models' only non-circular data (iOS only) | `features/teach/`, `playground/builtin/teach.json` |
| UI | [Magic words (Easter egg)](#magic-words--the-easter-egg) | say "dog" and a German Shepherd runs across the phone; 51 built-in graphics (the activities you actually do among them), your own photos, emoji, flags and symbols | `MACalendar-iOS/…/EasterEgg/` |
| UI | [The loading screen](#the-loading-screen--your-own-wheel-of-death) | your own animated spinner and \"taking a while\" screen, built in Settings ▸ Easter egg (iOS and Mac) | `EasterEgg/EggLoader*.swift`, `mac/MagicWords/MacLoader.swift` |
| engine | [Icons beside titles](#icons-beside-titles) | a dog drawn beside "walk my dog" — none, one or two, only in the word's sense; the title stays words; off by default | `engine/label/title_icons.py` |
| ios | [The phone on its own](#the-phone-on-its-own) | no Mac needed: a first-launch choice, commands read and done on the phone, the Jewish calendar and Shabbat times worked out there; App Store ready but for Gil's account | `MACalendar-iOS/Engine/`, `DOCUMENTATION/APP_STORE.md` |
| app | [Drawn icons, no emoji](#drawn-icons-no-emoji) | every picture on the Mac, the phone and the Easter egg is a GraphicsLibrary drawing | `scripts/sync_icons.py`, `calendar_ui/icons`, `Assets.xcassets/Icons` |
| UI | [How it runs: Mac + phone, or phone only](#how-it-runs--mac--phone-or-phone-only) | a setup guide in the phone's Settings; a phone-only mode with no Mac and no offline banner | `SetupGuideView.swift`, `DefaultRules.swift` |
| hybrid | [Coursework](#coursework) | courses + assignments tab | db `courses*`, `playground/builtin/coursework.json` |
| hybrid | [Flashcards](#flashcards) | subjects → sets → cards, seven card types, study one set / some / all mixed, FSRS review; cards made by hand, imported, or dropped in by an agent | `assistant/features/flashcards/`, `flashcards_view.py`, `Features/Flashcards/` |
| hybrid | [Translate](#translate) | a PDF, Word, PowerPoint, Excel or text file, or a picture, into Hebrew or English, the same layout out; every model call local | `assistant/features/translate/`, `translate_view.py`, `Features/Translate/` |
| hybrid | [Ranker](#ranker) | rank any table (HTML / CSV / TSV / JSON) by a saved recipe, narrowed to the numbers read from a screenshot; first recipe: picking a kingdom to migrate to | `assistant/features/ranker/`, `ranker.json` (Mac), `Features/Ranker/` |
| hybrid | [Ask](#ask--a-conversation-about-your-own-days) | a chat about your calendar and to-dos: questions, what-ifs, and changes offered for you to confirm; local model, read-only | `assistant/features/ask/`, `playground/builtin/ask.json` |
| hybrid | [Jude](#jude--the-judaic-study-assistant) | Torah/Talmud/halacha study assistant — a separate repo, hosted as an integration | `assistant/jude/`, `assistant/integrations/`, `MACalendar-iOS/.../Jude/` |
| hybrid | [iOS app & offline](#ios-app--offline-queues) | full client, 3 offline queues, Tailscale | `MACalendar-iOS/` |
| hybrid | [Health CLI & heartbeats](#heartbeats--the-health-cli) | `assistant doctor`, 6 layers | `cli.py`, `heartbeat.py` |
| backend | [The engine](#the-engine-engine-v3--the-brain) | the AI brain: a fast track and a six-box deep chain | `assistant/engine/` |
| backend | [One-shot LLM engine](#the-one-shot-llm-engine--a-measuring-instrument) | a parallel brain of one model call, off by default | `engine/LLM_one_shot/` |
| backend | [The action set](#the-action-set) | the 15 things a command can do | `assistant/actions/` |
| backend | [Task tags](#task-tags--a-finite-classification) | closed-set classification w/ healing | `actions/todo/tagging.py` |
| backend | [Categories & stacking](#events-categories-colours--binder-stacking) | auto-colour/categorise; overlaps stack | `actions/calendar/categories.py` |
| hybrid | [Event defaults](#event-defaults-default-length-and-chain-gap) | default event length and chained-event gap, global and per category, on both apps | `event_defaults.py`, `GET/PATCH /config`, `/categories`, `GET /event_defaults` |
| backend | [Sequences — chained asks](#sequences--chained-asks) | "X, then Y" splits with the relationship kept; untimed parts chain off the one before | `intent/sequence.py`, `decompose_validate/chain.py` |
| backend | [List management is junk](#list-management-is-thrown-out-as-junk-and-says-why) | "open grocery list" etc. thrown out before any parse, with the reason kept | `intent/junk.py` |
| hybrid | [Shabbat & yom tov lines](#shabbat--yom-tov-lines) | yellow lines on Day/Week at the exact minute of candle lighting and nightfall, following the phone's location; minute in yellow on Month (iOS) | `observance.holy_windows`, `GET /observance/windows`, `holy_times.py`, `WeekView.swift` |
| backend | [Hebrew calendar & observance](#hebrew-calendar--observance) | sundown-bounded halachic windows; series skip, one-offs flagged; a per-day "keep engine events off" switch (Q60) | `observance.py`, `hebrew_calendar.py` |
| backend | [Recurring events](#recurring-events) | daily/weekly/monthly/yearly, several weekdays, announced rounding | `db.py`, `decompose_validate/resolve.py` |
| backend | [API server](#the-api-server) | the single front door, 154 endpoints as of 2026-09-25 (the generated `API_REFERENCE.md` is the live list) | `api/server.py` |
| backend | [Hosted calendar sync](#hosted-calendar-sync) | optional Google & Outlook two-way / ICS read, synced by the brain | `calendar_sync/` |
| backend | [Self-improvement loop](#the-self-improvement-loop) | the AI measures & improves itself | `dataset/`, `scripts/` |
| backend | [Diagnostics & logs](#diagnostics--self-observation-logs) | NLU tracking, LLM-judge bug log, audit, calibration | `scripts/` |
| backend | [Explainer pages](#published-explainer-pages) | public pages, build-enforced claims | `artifacts/*.html` |
| backend | [Request protocol](#request-protocol) | one ollama, many callers: enrolled devices, merge-vs-queue, live beats background | `model_protocol.py`, `api/server.py` |
| backend | [Weekly review](#weekly-review) | real-usage flag-rate report | `scripts/weekly_review.py` |

---

## UI features — client-side only

### Navigation chrome
**What:** Sidebar with one-click New Event and a mini month calendar
(wheel-scroll months, fade transitions). Tabs (T26, 2026-12-21): Calendar, Tasks
and the pinned ones (Timer and Ask to start) stay in sight, the rest are under
**More tabs** in the sidebar and **More** on the phone's bar, which shows the open
tab while one of them is on screen. Pinned in Settings ▸ Tabs, on each device by
itself (`ui.front_tabs`; the phone's `FrontTabs`). Toolbar prev/next/Today, an eliding
title with Hebrew-date suffix, and segmented view tabs (Month / Week / Day /
Tasks / Timer / Coursework / Workout — the last three hideable in settings).
**Where:** `calendar_ui/sidebar.py`, `calendar_ui/window.py`.
**How:** Pure view-layer; tab visibility persists to config.

### Design system & theming
**What:** Light/dark theme (startup setting + one-click toolbar toggle with
toast), accent colour presets + custom picker applied live app-wide,
per-view font sizes, compact density, and centered auto-fading toasts;
theme-aware SVG icon tinting. The accent is read when a surface is drawn,
never copied at import (`set_accent` rebinds the names, so a by-value import
kept the old colour in the mini calendar, Month's today and Agenda's Today
until a restart; `test_accent_applies_everywhere_qt.py` changes it and finds
no surface left in the old one).
The toolbar (2026-12-06, less crowded): the account (a submenu named for the
user, opened on hover: Account & Sharing, Switch user, Sign out) and the
light / dark switch are in More; the four views each show their whole word;
type, upload and the mic sit in one pill the height of the views, the mic a
circle (`test_toolbar_tidy_qt.py`).
Overlapping events in Day and Week are drawn the user's way (2026-12-06,
Settings ▸ Appearance ▸ Overlapping events, tiles drawn by the real layout;
`ui.overlap_layout`, `calendar_ui/stack_layout.py`): a small even indent with a
covered event's name written in the part of it still in sight (the default;
side by side when a name would have no such part or three or more overlap at
once, a day-long event keeping its width under them, 2026-12-24), the
binder stack, side-by-side lanes, or a long event (4 h+) with shorter ones on it
as a narrow band named up its side. A timer card is one big Start / Stop (red
while running) and same-size icons for Edit, Sessions and Delete, Delete
furthest from Stop. Month keeps the day number at the Month size and caps a
chip's text (10 pt) so it stays inside the chip.
The task circles' size is a slider in Tasks ▸ Settings (the `tick_size` block, 2026-12-06), kept per device like a reading's zoom (QSettings on the computer, AppStorage on the phone), redrawn live on every row; the test suite points Qt's settings at its scratch folder.
**Where:** `calendar_ui/styles.py` (`set_accent`, palettes),
`calendar_ui/icons.py` (rasterised per name/colour/size), settings popup in
`window.py`; iOS `Theme.swift` + `AppSettings.swift`.
**How:** One accent hex derives hover/pressed states; the whole QSS sheet
regenerates on toggle (cached per palette — the PyQt6 QSS-caching gotcha).
**Compact density** (2026-10-01, TASKS 36) reaches the views, not only the
Settings dialog: Month's pills take their text's line height (never taller
than the normal 20px) with tighter cell margins, Tasks and agenda rows lose
their vertical padding (`view_prefs.dense`). At either density a Month cell
now shows **as many pills as fit** its height, re-fitted on resize, then a
short "+N more" line (its tooltip lists the rest) — a fixed three used to draw
the third pill and "+N more" over each other in a short cell. Week and Day are
sized by Hour rows. `tests/unit/test_layout_density.py`.

### Direct-manipulation editing & undo
**What:** Drag an event to another day/slot (30-min snap), drag its edges to
resize (15-min snap), double-click a cell/slot to create pre-filled; editing
or deleting a repeating event asks "this instance or the series?"; ⌘Z /
⇧⌘Z undo/redo with a toast naming what was reverted.
**Where:** month/week/day views + `calendar_ui/window.py`
(`_on_event_rescheduled`, `_on_undo/_on_redo`), `event_dialog.py`.
**How:** An undo stack of inverse operations over db writes; drag PATCHes
feed the same implicit-feedback hooks as any edit.

### Day view's side
**What:** Beside the hours, when the view is at least 820 px wide: the day's
holidays, when Shabbat or yom tov begins and ends, the to-dos due, and on today
the overdue ones (2026-12-24). Clicking a to-do opens it in Tasks, as does a
to-do chip in Week or Day. On a narrower view they are chips above the hours.
**Where:** `calendar_ui/day_side.py`, `calendar_ui/day_things.py` (what a day
holds beside its events; Agenda reads it too).

### Morning briefing
**What:** A "Brief Me" button on the Day view — the day's schedule
summarised as a toast and spoken aloud.
**Where:** `calendar_ui/day_view.py` + `window.py`
(`_on_briefing_requested`); TTS.
**How:** Reads the day's rows directly; honours the mute/voice settings.

### Tasks power features
**What:** Rich task notes (bold/italic, insert-link) auto-saved while
typing; Manual/Priority/Due-date sort modes; drag-to-reorder; Clear
Completed per section; priority dots and due-date picker; a Manage-tags
sheet on iOS (built-ins protected); calendar→tasks sync (pull today's or the
week's events into Today/General, with an auto mode).
On iOS a task's title is a live text field — one tap puts the cursor in it,
Return or tapping away saves — and a task moves Today ⇄ General by a swipe
right, "Move to …" in its long-press menu, or the Today / General buttons in
its detail panel (2026-10-06; drag between sections was the only way before,
and did not work).
**Where:** `playground/builtin/tasks.json` on both apps (the hand-built
`todo_view.py`, `TasksView` / `TaskRowView` and the manage-tags sheet retired
2026-12-02); `db.sync_calendar_to_todos`.
**How:** Synced rows carry `source='calendar_sync'` so they update rather
than duplicate; manual order is a `position` column, disabled under sorted
modes.


## Hybrid — coordinated frontend + backend

### Calendar views (month / week / day)
**Opens on Week by default**, and Settings → Appearance → "Open calendar on"
changes it, per device (2026-09-24, Gil). iOS `AppSettings.defaultCalendarView`;
Mac `ui.start_view` (month | week | day | agenda).
**What:** The Outlook-style calendar — browse, create, edit, drag-reschedule
events; undo/redo. A fourth Agenda mode (Mac only) lists the next 30 days'
events chronologically, grouped by day, with day headers skipping empty days;
under each day its holidays and the to-dos due (smaller, a click opens one in
Tasks), a mark on what repeats, and a Hebrew title's whole row from the right
(2026-12-24). The event dialog has an **All day** box (Mac). A day's second all-day event and any
after it are chips under the first one's name (2026-12-24).
**Where:** Mac `assistant/calendar_ui/` (`window.py`, `month_view` / week / day
/ `agenda_view.py` views, `styles.py`); iOS `Features/Calendar/MonthGridView.swift`,
`WeekView.swift`, `DayView.swift`, `EventDetailView.swift`; data
`assistant/db/events.py` (`events`).
**How:** PyQt6 on Mac, SwiftUI on iOS; both are thin clients over the same
SQLite file via the API. Optimistic concurrency via `updated_at` stamps;
drag-reschedule PATCHes and records implicit feedback on voice-created rows.
Agenda anchors on a `set_start_date` date (Today resets it, nav arrows step a
week), clicking a row opens the same edit dialog as the other views, and day
headers append the Hebrew date when `hebrew_calendar.display_mode` isn't
`english` — same rule as the Week header cells. Month builds each day's chips
once per step and Agenda reads its 30 days in one query (2026-12-25).

### Linked to-dos and events
**What:** A to-do and an event can be linked, and then they are the same
thing (Gil, 2026-09-25: *"add a linking feature between todo and events, they
can be linked and the same thing"*). Link any existing pair from either side,
or create the missing half: an event's "Also add as a to-do", a task's "Add
to calendar". By voice, a call to a role ("call the plumber tomorrow",
DEVQA Q50) books the event and files its linked to-do. A call to a person is
still one event (Q47), and a written message is still one to-do.

**A to-do that repeats is a series with ONE rolling to-do** (DEVQA Q61, Gil
2026-09-27: *"repeating task always becomes an event"*). "Pay rent monthly on
the 1st" books the monthly series and files one to-do, linked to the first
date. Ticking it marks that date done and moves the to-do on to the next date
from today, so the list only ever shows what is next. Deleting that one date
moves it on too, and it completes only when the series has run out. Before
this, the ask filed a single to-do and dropped the repeat without a word. An
event series ("gym every monday at 7am") and a clocked reminder (an event by
Q26) get no to-do.
**Where:** the link is `todos.linked_event_id`, one to-do per event (a partial
UNIQUE index). The DB rules are in `db.py`, under "A to-do and an event linked
as ONE THING": `link_todo`, `unlink_todo`, `create_linked_todo`,
`create_linked_event`, `linked_todo`. The routes are `PUT/DELETE
/todos/<id>/link`, `POST /todos/<id>/event` and `GET/POST /events/<id>/todo`.

On the Mac:
- the event dialog's **To-do** row (`event_dialog.py`);
- the Tasks card's `link` detail and Unlink, and the card naming its event (`tasks.json`);
- the shared picker, `calendar_ui/link_picker.py`.

On iOS:
- `LinkedTodoSection` in the event sheet, where you can also tick the to-do off;
- the same Tasks card (`tasks.json`), drawn by the playground renderer;
- `TodoPickerSheet` (`Features/Calendar/LinkedTodo.swift`).

The voice rule is `intent/encounter.py` `is_role_call`, filed by
`CreateEventAction`. For Q61 the rule is the tagger's `repeating_task` path
(`segmentation/fastseg/fastseg.py` `tag_path`). The front door reads it too,
and so does dv's kind router when its model reads a to-do. The rolling is
`db.roll_series_todo`, called from `update_todo` on completion.

**How:** Renaming either one renames both. Moving the event re-dates the
to-do, and re-dating the to-do moves the event (same clock); clearing its due
date moves nothing. Deleting the event, one or a series, removes the to-do,
except one date of a repeating to-do's series, which moves it to the next
date. Renaming or re-timing the series renames and re-links it.
Ticking or deleting the to-do leaves the event: the thing happened, or the
reminder is no longer wanted, and neither un-books it.

An event that disappears any OTHER way only UNLINKS, through a SQLite trigger:
a sync, a series regeneration or a reset deletes rows nobody asked to delete.
Linking a to-do gives it the event's day. Offline, every link write queues on
the phone, and both creates are replay-safe, because the Mac answers a second
"make its twin" with the twin it already made.

The link began that morning stored as `source='linked_event'`, and
`_migrate_links` moved those rows onto the column. Tests:
`tests/unit/test_linked_todo.py`, and `test_link_ui_mac.py`, which drives the
controls with real clicks; the repeating case is `test_repeating_todo.py`.

**What is still missing (TASKS 70, audited 2026-11-30 against the code).**
Rename, move, re-date and delete already carry across. Four gaps remain, in
the order they are being closed:

1. **The Mac draws a linked pair twice.** The month, week and day views draw
   every dated to-do as its own pill (`get_todos` by `due_date`), linked ones
   included, so the day shows the event and a second "⊙" pill for the same
   thing. A linked to-do should be shown ON its event, not beside it.
2. **Ticking the to-do does not show on the event.** By design it leaves the
   event booked; but neither app marks the event done, so the calendar cannot
   tell a finished thing from a pending one.
3. **No one tap between the two.** The Mac's task menu shows the linked event
   as a disabled line; the phone's task menu has no "Open event", and the event
   sheet's to-do opens the Tasks tab rather than that to-do.
4. **The phone's calendar shows no to-dos.** The Mac draws each dated to-do on
   its day; the phone's Month, Week and Day views draw events only.

### To-do lists — Today, General, Ideas and your own
**What** (Gil, 2026-12-06): a third built-in list, **Ideas**, for things to do
some time with no date ("if I'm bored or have time"), with **Surprise me**,
which picks one of its open to-dos at random; and lists a person **adds
themselves** (Tasks ▸ Lists: name, whether its tasks can have due dates,
whether it offers Surprise me), renamed, reordered on the switch, deleted
(its tasks move to General). Every list but Today offers **Do it today** on
its cards.
**Where:** `assistant/db/todo_lists.py` (the model and the `todo_lists`
table), `assistant/features/tasks/tab_lists.py` (the switch),
`features/tasks/routes.py` (`/todos/lists*`), `playground/builtin/tasks.json`.
**How:** one base class, `TaskList`; `Today`, `General` and `Ideas` are
subclasses that change only their defaults (Ideas: `dated=False`,
`surprise=True`; Today and General: `calendar_sync=True`), and a person's list
is a `CustomList`. A built-in with no row is its defaults (nothing seeded, so
two synced machines never race to seed one); a row holds a person's settings
and the last Surprise me pick, and `assistant/sync` carries it like any table.
The Tasks switch is declared once (`segments` with `each: "todo_lists"` and a
template cards block) and built per list when the tab is read, so the PC and
the phone draw a new list with no code of their own; the options in
tasks.json are what a device draws before its first read. An undated list
drops every due date at the database (`create_todo` / `update_todo`), however
the to-do got there. A create naming a list that no longer exists lands on
General. **By voice** (DEVQA Q101): a list NAMED in the words is where the
to-do goes ("add pottery to my ideas", "put Dune on my reading list"; also
"move … to my ideas list" and "what's on my ideas list"), read from the
person's lists so a new one works at once; otherwise Q95's Today/General
rule. Only list words name a list ("<label> list", or "my <label>" ending
the ask; "show / read me my <label> list" for a question), never the bare
word. Since 2026-12-20 a named list also decides the KIND before anything
else, so "put call mom on my ideas list" is a to-do, not a call, and "what's
on my ideas list" reads that list, not the calendar; a "move" still waits for
the model to confirm the to-do it names. The phone's offline reader matches
the words to the stored names of the lists it knows (built-ins and the lists
its to-dos are on); one it does not know goes where an unlisted to-do goes.

### Tasks / to-dos
**What:** Lists (Today, General, Ideas and a person's own — above) with priorities, due dates, notes,
attachments, quantities ("pasta ×5") and subtasks.
**Where:** `assistant/db/todos.py` (`todos`, `subtasks`); Mac tasks pane; iOS
`playground/builtin/tasks.json` (the hand-built screens retired 2026-12-02); API `/todos*`.
**How:** Quantities parse from speech or typed titles
(`assistant/intent/quantity.py`, `split_quantity`); list is a column, not a
table — the two-list design is deliberate (see tag classes for the axis that
does grow). **Creating a task is idempotent:** a client mints one
`client_token` per task the user asked for and repeats it on every attempt —
the live `POST /todos` and each replay of the same queued create — and the
server returns the row it already stored (200, `{"id": …, "duplicate": true}`)
instead of inserting a second one. `todos.client_token` carries the key with a
unique index over non-empty values; in-process creators (voice, calendar sync,
the Mac tasks pane) leave it empty because they never cross the wire. Added
2026-09-06 after 32 copies of one task accumulated in Today, one per repeated
`POST /todos`.
**A content fingerprint is the second net**, because that index only referees
*non-empty* tokens — a caller that sends none was still an unconditional
insert. A token-less `POST /todos` naming a task that is already open, spelled
the same (case- and spacing-insensitive), in the same list, created less than
`todo.duplicate_window_seconds` ago (default 120, 0 = off) returns that row
(200, `{"id": …, "duplicate": true, "reason": "recent-identical"}`).
Completed rows never match, so re-adding a task you ticked off still works, and
an explicit token always wins — two genuinely separate asks that say the same
thing are told apart by their tokens. Added 2026-09-07: the token-less caller
turned out to be the unit suite itself (see below), and by then the list held
45 copies.

### The test suite cannot write through the live API
**What:** No test may reach the `assistant.api` running on this Mac.
**Where:** `tests/conftest.py` (`_no_live_api_calls`, `LiveAPIBlocked`);
regression tests in `tests/unit/test_no_live_api_writes.py`.
**How:** The `MACALENDAR_*` scratch overrides redirect what the *test process*
opens; they cannot redirect an HTTP request, which is served by the live API
process holding the real `~/.assistant_tools` stores. An autouse session
fixture wraps both transports the codebase uses — `requests.Session.request`
and `urllib.request.urlopen` — and raises on any call to loopback at the API
port (Ollama's 11434 and the rest of loopback are untouched). Found 2026-09-07:
`test_thinking_hud.py` clicks the HUD's Revert button for real, the widget's
own `revert_requested → _on_revert` wiring is live in the fixture, and
`_on_revert` re-POSTs the captured body to `127.0.0.1:8080/todos` from a daemon
thread — so every `pytest tests/unit` run added one more "buy groceries" to the
real Today list, arriving 30 s–3 min after the run.
`cli.check_engine()`'s live probe was doing the same to the real command memory
and trace bus via `POST /voice/text`. `scripts/dedup_todos.py` cleaned up the rows
already made (one-time; kept at the tag `engine-lab-2026-12`, see `retired/README.md`).

### Tag discovery — the class set grows with consent
**What:** When ≥5 distinct untagged tasks share a theme no existing class
covers, the app asks once ("Add 'X' as a tag?") in a popup while the user is
actively there; a reviewable history allows reversing or hiding past verdicts.
**Where:** `assistant/actions/todo/tag_discovery.py`; API `/tags/suggestion`,
`/tags/suggestion/answer`,
`/tags/suggestions/revise`; Mac popup in `calendar_ui/window.py`
(`_fetch_tag_suggestion`); iOS alert in `Views/ContentView.swift:498`, and the
history as the Tasks tab's `tag_suggestions` cards (answered again or hidden;
the phone's `TagHistoryView.swift` retired with Tasks on 2026-12-02).
**How:** Politeness is structural: evidence bar, ≤1 ask/7 days charged on
hand-out, refusals stored forever (`tag_suggestion_state` table), server never
pushes — clients pull only when foregrounded. Un-accepting from history
deletes the class again.

### Small slips in a command
**What:** "dentst" and "meetng" are written right before they become a name (a
short list of common nouns, one letter out, never a dictionary word); "train at
8:10 arriving 9:35" is the morning's; a name nothing matches is answered with
the closest one ("Did you mean 'Piano lesson'?") and nothing is changed; "hello"
and "thanks" typed get a word back (spoken ones stay silent: a quiet recording
often comes back as "Thank you."); "what is on my list" reads Today and names
what waits on General.
**Where:** `ingest/repair.py` (`_COMMON_NOUNS`, `small_talk`),
`common/naming.did_you_mean`, `QueryTodoIntent.and_general`.

### Voice in / voice out — capture controls
**What:** Push-to-talk (mic button, ⌘J, or a global hotkey — default
⌘⇧Space) with configurable stop phrases, silence auto-stop (2–12 s), a
review-before-send Redo/Add-more/Send bar with countdown, a configurable
event-separator phrase ("next event"), instant placeholder-event keywords,
and mic multi-tap gestures (second tap within 400 ms cancels). A **trash
button discards a recording outright** — beside the mic while it is listening
and in the review bar on both platforms. Replies
optionally spoken (mute, voice picker, speaking rate, Test Audio preview).
**Where:** STT `assistant/stt/` (engine-selectable: local Whisper CPU,
Apple-GPU mlx-whisper, which gives its 1.3 GB back after a minute's rest, or opt-in Google cloud STT); Mac capture
`pipeline.py` (`cancel_recording()`) + toolbar/review-bar buttons in
`calendar_ui/window.py`; iOS `Voice/VoiceRecorder.swift` (`cancel()`,
on-device stop-word recognition), `Views/VoiceButton.swift` (`discard()`),
`SpeechPlayer.swift`; TTS `assistant/tts/speaker.py` (macOS `say`).
**How:** Audio never leaves the machine on the default engines; the phone
streams over Tailscale (`/voice/stream`, NDJSON). `test_offline.py` blocks
non-loopback sockets in the build. Discarding happens entirely client-side —
the audio is dropped before any upload, so nothing is transcribed, executed or
remembered. On the phone `cancel()` also clears the PCM buffer, which
`start(resume: true)` ("Add more") deliberately keeps.
**Each device transcribes its own recordings** (2026-10-10 — Gil: *"whatever
device it comes from, just use that one … we don't want to do double work"*).
The phone's on-device recogniser (Apple, `SFSpeechRecognizer`, on-device only)
writes the command down; when the mic stops it waits ≤1.2 s for the last words
(`VoiceRecorder.heardText`) and sends the WORDS to `/voice/stream` with
`heard_on: "phone"` — the Mac runs them through the engine (vocabulary
corrections included) without Whisper, and the panel says "Heard on your
phone". Audio goes only when the phone has no transcript (speech recognition
refused or unavailable on-device, or Settings ▸ Voice & recording ▸ "Transcribe
on this phone" off), and Whisper on the Mac takes it as before. A command
queued offline replays its words as text (`PendingVoiceCommand.heardOnPhone`).
The Mac's own recordings use Whisper, as ever. `test_phone_transcribes_own`.

**You can SEE it hearing you** (2026-10-09 — Gil: *"see that the audio is
being captured so that I know that I'm not just talking to the air"*). Four
styles on both platforms, picked from a design canvas — **waveform**, **rings**,
**sunburst** and **dancing dots** — each moving with how loud you are; Settings
picks one per device. Phone (Settings ▸ Voice ▸ "While recording",
`AppSettings.micVisual`): default the **waveform card** above the mic — bars,
clock, what it has heard so far, trash. Mac (Settings ▸ Voice ▸ "While
listening", `ui.mic_visual`): default the **bars beside the toolbar mic**, the
card in miniature; rings / sunburst / dots are a `MicHalo` laid over the mic,
transparent to the mouse (`calendar_ui/mic_meter.py`, fed one RMS per chunk by
`AudioCapture`'s `level_callback`). **Settings shows each style as a live demo** (2026-10-10 — Gil: *"there should
be demo and toggle to which one is relevant, separate per device"*): four tiles,
each the real view drawing a made-up voice (`DemoVoice` / `demo_rms`), tap or
click one to use it on that device (`MicStylePicker`, `MicStyleTile`). Both use one scale, −55 dB (empty)
to −10 dB (full), and both turn orange — "No sound — check the mic" — when
nothing louder than the room has arrived after two seconds. The phone's
"Sending" step then says what was captured ("4.2 s of audio, loudest −18 dB"),
which tells a phone dropout from a Mac mishearing, and its recorder restarts
the audio engine when iOS reconfigures it mid-take (AirPods, a call) instead
of capturing nothing for the rest of the sentence.

**Changing your mind while it thinks** (phone, 2026-10-01 — Gil: *"why can't i
rerecord or cancel prompt … support cancelling/rerecording/adding to original
prompt more audio"*). The mic used to be disabled until the reply came. Now
the bar above it offers **Redo**, **Add more** (resumes the recorder, which
still holds what was sent, so the next send is the first words plus the new
ones) and **✕ Cancel**; tapping the mic itself re-records, and tapping it
while a reply is read stops the voice. The Mac already has the audio and
finishes the command, so the phone stops waiting at once and, when the reply
arrives, deletes what that command CREATED (its `committed` rows); a change or
delete it had already made is said in a note, not guessed back. Test:
`VoiceCancelUITests` against a deliberately slow fake Mac (skips without it).

### The edit-transcription round-trip (needs_edit)
**What:** When the vocabulary doubts words in a transcript, nothing executes —
the client shows an editor; the correction (or confirmation) is learned so the
gate fires less over time.
**Where:** gate in `assistant/engine/ingest/repair.py`; Mac dialog via
`pipeline.py` (`supports_edit: true`); iOS `EditTranscriptionSheet` in
`Views/VoiceButton.swift`; all `/voice*` routes forward `supports_edit`.
**How:** A changed word becomes a vocab alias + phonetic key immediately; an
unchanged resubmit counts toward whitelisting (2 confirmations); the resubmit
carries `edited_from` and bypasses the gate once.

### The confirm-create gate (confirm_create)
**What:** A question about creating something — "should I add yoga to my
calendar tomorrow?", "what if I booked town hall for the 3rd?" — is neither
executed nor silently dropped. The parse is finished and offered: the client
shows what it would create, Add creates it, No discards it.
**Where:** reader `is_interrogative_create` in `engine/segmentation/old_seg/segment.py:215`; rule
`_rule_interrogative_create_asks_first` in `engine/decompose_validate/object_rules.py:220`
(it lived in `validate.py` until that module was retired on 2026-09-08, `c3364df` —
the original is in `retired/decompose-validate-v1/`); short-circuit
`_confirm_proposal` / `_confirm_response` in `engine/__init__.py`; token store
and `POST /voice/confirm` in `api/server.py`; Mac `ask_create_confirm` in
`calendar_ui/window.py` (via `pipeline.py`, `supports_confirm: true`); iOS
"Add this?" alert in `Views/VoiceButton.swift`.
**How:** Gated on the client declaring `supports_confirm`, exactly like the
edit round-trip — an older client sees today's behaviour and nothing breaks.
The response carries `proposal`: ready-to-POST `/events` / `/todos` bodies,
the same trick one-tap revert uses, so accepting is a plain create through the
endpoints every client already speaks. Answering twice replays the first
answer, so a double-tapped Add creates once. A decline files the command
memory record as `rejected`, which feeds the review flows like any other bad
answer. Fires only when the question is the whole command; an interrogative
create never takes the fast track. Knob: `engine.confirm_create`.
*Ruling: Gil, 2026-09-07 (DEVQA Q9).*

### Background self-check & one-tap revert
**What:** Behind a fast answer, the deep track re-reasons: placeholder titles
renamed, missed asks added, suspected-extra rows reported (advisory by
default) — and when a destructive patch is applied, both surfaces show a
visible notice with one-tap revert.
**Where:** `_start_background_verify` in `assistant/engine/__init__.py`; poll
`GET /voice/verify/<token>`; Mac `_RevertBar` in `thinking_panel.py`; iOS
revert banner in `ThinkingView`.
**How:** Corrections carry ready-to-POST revert bodies captured before
deletion; revert is a plain re-create through the normal endpoints. Applied
changes echo to the Mac HUD as late trace steps.

### The review panel (thinking HUD) & iOS timeline
**What:** A floating always-on-top card (and the iOS sheet) showing every
step the assistant took, live, with timings — plus a searchable history of
every command ever run.
**Where:** `assistant/thinking_hud.py` + `calendar_ui/thinking_panel.py`;
trace source `assistant/trace.py` + `trace_bus.py`
(`~/.assistant_tools/trace_bus.jsonl`); iOS `ThinkingView` in
`Views/ThinkingView.swift` (moved out of `VocabularyView.swift` 2026-09-06).
**It gets out of the way** (2026-10-29, Gil: *"the review panel kinda clutters
and gets in the way"*). Mac: the card fades away `ui.thinking_hide_after_sec`
(6 s; Settings ▸ Assistant ▸ "Fade it away"; 0 = never) after a command
finishes, but not while the pointer is on it and not when the result needs you
(an error, a word to fix, a question, a queued command, a Revert). Fading is
not closing, so the next command brings it back. Phone (2026-10-27): the sheet
opens on a tap of the "Thinking…" capsule, not by itself.
**Launching it** (2026-09-14): `MACalendar HUD.app` → `launch_hud.sh` →
`python -m assistant.thinking_hud --show`, rebuilt by `scripts/build_hud_app.sh`.
Two traps live there. (1) The card is invisible until a command arrives, so
clicking the icon looked exactly like the app failing to start — `--show`
opens it, and `reopen()` re-fits so an idle card is not left at the last run's
height. (2) `osacompile` ad-hoc-signs the bundle and every PlistBuddy edit
afterwards BREAKS that seal; an unsealed bundle has no stable identity, so
macOS files it under the bare executable name "applet" in Settings ▸ Privacy ▸
Files and Folders, with no working toggle. Since the project lives under
~/Desktop, the HUD then dies with `realpath: .venv/bin/: Operation not
permitted` — which reads like a broken venv and is a missing TCC grant. The
build script re-signs last and VERIFIES, and fails the build if the seal or
the identifier is wrong. `scripts/hud_demo.py` streams a synthetic run to the
real bus (as `source: "test"`, which History filters) to watch the rail live.
**Live, from every surface** (2026-09-14, `003330b`) — and it was not, for the
bus's whole recorded history. `on_step` was hooked only when a CALLER supplied
a `trace_run`, which only the Mac GUI ever did; zero of 47 Swift files pass
one, so a phone command published nothing for its entire 4–40 seconds and then
appeared, already finished, in a single line. Not one `begin` line existed in
eight days of bus. The streaming machinery was complete, wired and dormant. The
engine now mints its own run id when the caller has none
(`engine/__init__.py:245-257`), so every command from every surface streams
`begin → step → step → result`. Two consequences to know: the durable
whole-run `trace` line is still written alongside, sharing ONE run id, because
`read_history` returns only whole-run lines and the first version of this
change silently emptied History (the HUD dedups on the id); and
`trace_bus.MAX_ENTRIES` moved 200 → 2000, since the budget counts LINES and a
streamed run occupies about ten where it used to occupy one.
**How:** The HUD talks to no process — it tails the bus file. Renders by
brain version: `CHAINS[BRAIN_VERSION]` scaffold rail with per-step ⓘ
(copy from `trace.STAGE_INFO`, mirrored in Swift, drift-pinned by
`test_stage_info_parity`). Red is reserved for fatal; review reads amber.
The rail shows every slot *while the run is in flight* — the unlit ones are
what is still ahead — and on finish folds each run of two or more unreached
slots into one "N steps not needed" line that clicks back open, so a
fast-lane answer no longer spends half a fixed-height card drawing the chain
it did not walk. An unreached slot's mark is one glyph (`SKIP_MARK`): it
shares a 14×14 box with the ✓ and the spinner, and the word that used to go
there rendered as "pp".
**The two non-object outcomes** — an item that leaves the object stage without
an object — are rendered APART, because they are not the same event: a chip
beside the step's title reads "not calendar work" (muted: the engine read the
words correctly and there is no calendar work in them) or "reached me damaged"
(amber: it *is* calendar work and something upstream handed the stage a broken
item). Engine side, `fastrule/objects.NOT_AN_ASK` / `BAD_ITEM` on the trace
step's `data["outcome"]`; panel side, `_StepRow._OUTCOMES`; tied together by
`test_panel_agreement`. Red stays reserved for the error stage.
*iOS has no equivalent badge yet — the Mac is ahead here.*
**The command graph** (2026-09-28, Gil: *"a more interactive viz option … like
a graph, but … that doesn't get too cluttered"*). A **Graph** button in the
header swaps the step list for the same command drawn as a graph: the
sentence, one lane per ask, the chip on each lane saying who decided it
(**rules** or **model**, with the model's time), and the node it ended in
(Event / To-do / Thrown out / Nothing, with its date). Hovering an ask lights
its lane and dims the rest; clicking any node — the sentence, an ask, a chip,
an outcome, the cross-check line — shows what is behind it in one line under
the graph, and clicking it again closes it. Nothing else is drawn on the
canvas. The choice sticks: History and LLM come Back to it, and the next
command opens in it, filling in live (unanswered asks pulse, dashed). Built
from the trace alone (`calendar_ui/command_graph.py`: `build_graph` is pure
and tested apart from the painted `CommandGraphView`). Engine side, the X2 /
X3 / X4 boundaries now also carry `parts` — one dict per item, every item,
built or not — beside the clipped display string, so a lane never has to be
parsed back out of text cut at 120 characters; traces from before that are
read from the strings. X4 is published before the rescue's model call, so a
lane X4 left empty takes its object from the execute steps, which are what
was actually written. `test_command_graph.py` drives it with real clicks and
mouse moves. *Mac only; iOS `ThinkingView` has no graph yet.*
**Looking at it:** `python -m scripts.shoot_panel "<command>" out.png [light]`
renders the real panel against a real engine trace (scratch stores, no Ollama
needed, `source: "test"`), writes the card unrolled to its full content
height, and prints content-vs-card **and any step row wider than the card**.
Three panel defects shipped green because every test read a label's text back
instead of looking at the pixels.
**Ergonomics:** menu-bar tray icon (show/hide/quit), sticky hide, corner
parking, drag-to-reposition persisted across launches, idle translucency
that solidifies on hover, minimise-to-header with live step count, joins
every macOS Space including over full-screen apps, right-click menu; result
cards carry click-to-fix word chips, uncertain-word candidate chips, Retry
now, 👍/👎, and the Revert bar.

### The LLM console

**What:** the panel's THIRD view — an "LLM" button in the header beside
"History", both flipping to "Back" — showing every model call
the system made, newest last, each row saying **where in the system it came
from**, how long it took and whether it was schema-constrained — and expanding
to the actual system prompt, user prompt and response. Search over caller,
prompt and response; two filters only, "Slow (>5s)" and "Failed"; a Clear
button. Shipped 2026-09-13/14 (`9db46f6`, `b7687ea`).
**Where:** the stream is `assistant/llm_bus.py`
(`~/.assistant_tools/llm_calls.jsonl`, override `MACALENDAR_LLM_BUS`); the view
is `_LLMRow` + `toggle_llm`/`_load_llm` in `calendar_ui/thinking_panel.py:1131`
and `:1686-1730`; the HUD process drains it with a second offset in
`thinking_hud.py:545-580`; tests `tests/unit/test_llm_console.py`. Adding it
also collapsed the view switching into one place: `_set_view` (`:1643`) is now
THE truth table for which view is visible — with two views the old pair of
recomputed booleans was a duplicate, with three it is where a drift would
have shown a card with two views at once.
**How — and why it is a SECOND file, not the trace bus.** Three properties of
the HUD's own code make sharing impossible: `apply_entry` keeps a single
`_current_run` and would tear the timeline when a call interleaves with a run;
`trace_bus.read_since` closes over a module-global `BUS_PATH` with no path
parameter and one scalar offset, so two streams need two readers; and the trim
budget counts LINES, so a chatty second stream would evict finished runs from
the durable record the History view reads back. So: its own file, its own
offset, its own budget (`MAX_ENTRIES = 400`), the same shape.
`caller_label()` (`llm_bus.py:190-214`) walks the stack for the OUTERMOST
interesting frame rather than the innermost — the immediate caller of a
transport is always the transport wrapper, and what a reader wants is the stage
(`llmjudge.extract_asks`, `_recheck_not_found`, `objects._parse_item`), so
frames inside `intent/parser.py`, `engine/llm.py` and the bus itself are
skipped.
**It holds real transcripts**, verbatim prompts and responses included, so it
lives beside the other personal stores in `~/.assistant_tools/`, honours its
env override, and drops `source: "test"` traffic entirely — the same rule the
NLU log and the History view already apply. Prompts are clipped at 4,000
characters with the original length kept, so the row can say "12 KB, showing
the first 4" instead of silently lying about the prompt.
**Why it exists:** "Slow" is the filter that matters. A `_recheck_not_found`
call spending ~40 s was invisible in every latency board because that path
records no `llm_ms` (`assistant/intent/parser.py:515-518` says so itself); the
console shows it regardless of what the boards count.

### Personal vocabulary
**What:** The user's names/places/phrases; transcripts auto-correct through it
before the brain sees them.
**Where:** `assistant/stt/vocab.py`; store: rows in `calendar.db` (the old `vocab.json` is taken in once);
editors: Mac panel tap-a-word + QuickFix, iOS `VocabularyView` /
`VocabImportView` / onboarding; API `/vocab*`.
**How:** Aliases + phonetic keys; learns from tap-a-word, the needs_edit
round-trip, and bulk import mining (contacts/messages candidates); iOS runs a
first-launch onboarding interview once the Mac is reachable. Doubt whitelist
counters live beside the store, never inside it.

### Command memory & feedback
**What:** Every command, what it did, and the user's verdict — explicit 👍/👎
or implicit (editing/deleting a voice-created row within 24h files as
corrected/rejected; a reformulated retry is mined as a correction pair).
**Where:** `assistant/intent/memory.py`; store
`~/.assistant_tools/nlu_memory.db`; hooks inside `db.update_/delete_*`;
review UIs: iOS `AssistantReviewView`, Mac `review_dialog.py`, Mac panel
feedback row. **The Fix… sheet shows EVERY object a command touched**
(2026-09-24, Gil: *"when reviewing it creates multiple objects yet only shows
one"*, and *"also option, that nothing should of been done"*): one row per
object in the order the command ran, each with Right / Change / take-it-back
(Remove a create, Restore a delete, Put back an edit, Reopen a tick);
Change opens pickers and, on a created object, an Event / To-do switch (the
commonest mistake, per Q47); a one-tap **"Nothing should have been done"**
takes everything back and stores the gold as `[]`; **"Missed something?"**
adds the object it left out; reason chips + a note say why. To make a delete
reviewable at all, the actions now note the row as it was before an update,
delete or complete (`context_memory.note_touched`), the commit step links it
(a delete used to link no record) and memory stores it beside the record
(`example_records.before_json`). One join serves both surfaces:
`assistant/intent/review.py` (`unreviewed`, `resolve`, and the sheet's rules
— `rows_for`, `ops_for`, `gold`, `plan`, `apply` — which the phone mirrors in
`FixObject`/`CorrectionSheet`).
**No nagging strip** (2026-10-29, Gil: *"the thing where thumbs up or down
whether answer was good and it adds up"* — *"clutters and gets in the way"*):
the phone's "N voice commands to review" strip across the top of every tab is
off by default; the count stays on Settings ▸ Review commands, and "Remind me
at the top of the screen" there brings the strip back
(`AppSettings.reviewReminder`).
**How:** Recorded per item (per-item attribution). Few-shot injection exists
but ships k=0 — measured to hurt the engine; the record feeds calibration
(TASKS row 57) and future fast-rule mining instead. Since 2026-09-22 a stored
correction is ANNOTATED with what it tells us, not only what it stores: per
action, `changed` (fields that differ from the engine's parse) and
`reachable` (which new values a parse of the words could produce —
`assistant/intent/correction.py`, rules in its docstring). The real-usage
board scores the corrected tier per reachable field on that.

### Tag suggestion history
covered under **Tag discovery** above — the review/reverse/hide record.

### Calendar import & connected calendars
**What:** Import events from an `.ics` file or scan macOS Calendar.app;
subscribe read-only to any ICS/webcal link (Gmail, iCloud, Outlook.com…);
a repeating event there is on every date it falls on, two months back to a year
ahead (`calendar_sync/repeats.py`), with moved and called-off dates respected;
connect **Google Calendar** or **Outlook** two-way from **Connected calendars
on the Mac (More ▸ Connected calendars…) AND the iPhone (Settings › Calendar)** — connect, account + last sync + error,
two-way switch, disconnect (keep or remove the synced events), Sync now. A
"set-up needed" state until the one-time client registration exists, and a
**"How to connect" walkthrough inside the section on both apps** (2026-09-24,
Gil: *"add in connected calendars simple tutorial of how to do, step by
step"*) — Gmail read-only, Google two-way, Outlook two-way, one action per
step with the button named as the page shows it, a link where there is
somewhere to go, and steps you tick off as you go. Written once in
`calendar_sync/guide.py` (`GET /calendar_sync/guide`); the long version with
the why is `DOCUMENTATION/CALENDAR_SYNC.md`.
**Where:** Mac `calendar_ui/connected_calendars.py` (in Settings and the
toolbar's Connected Calendars dialog, which also lists ICS links); iOS
`Views/ConnectedCalendarsView.swift` (Settings › Calendar › Connected calendars);
brain `assistant/calendar_sync/` (see Hosted calendar sync).
**How:** Both apps are clients of `/calendar_sync/*`; the brain holds the
tokens. Sign-in: Outlook by device code (same on both); Google by
authorization code + PKCE — a loopback listener on 127.0.0.1 for the Mac's
Desktop client, `ASWebAuthenticationSession` + the iOS client on the phone,
which posts the code back for the brain to exchange. Synced rows are marked
by source; an ICS row is editable for you alone, with a banner saying so (`feed_edits`).
A refresh that brings back something other than a whole calendar changes nothing, and one
that leaves out most of the events is believed only when the next one agrees; an edit of
yours is kept for 30 days after its event leaves the link.

### Workout & training scheduling
**What:** Workout templates, live sessions with set logging, stats, and an
observance-aware run/gym planner (fast days, motzei constraints, frequency
rules).
**Where:** `assistant/actions/workout_routine.py`, `schedule_workout.py`; db
`workout_*` tables; iOS `Features/Workout/*` (views + `WorkoutStore.swift`).
**How:** The planner reads the same observance windows as the calendar;
voice-triggered via `generate_workout_routine` / `schedule_workout` actions.
**On the computer the tab is its shipped description** (2026-12-24,
`playground/builtin/workout.json`, `catalog.MAC_RETIRED`; the hand-built
`workout_view.py` retired): New routine, this week's plan, the routines and
the drafts to approve, then a folded editor that builds or changes a routine
as one list of set rows (an exercise picked or a new name typed, which joins
the catalogue; reps, time or distance; rows of two exercises ticked "superset
with next" are one superset), the logged workouts, a folded editor that fixes
one (its times, notes and every set, skipped ones included), and the stats.
`features/workout/view.py` turns a routine or a workout into rows and back
(`PUT /workout/templates/<id>/rows`, `POST /workout/templates/rows`,
`PUT /workout/sessions/<id>/rows`); a bad row is refused before any new
exercise is added. The phone keeps its own screens: it logs a workout live,
with rest timers, on a phone with no Mac.

### Timer (work tracking)
**What:** Multi-project timers with earnings calculation and sub-sessions.
**Where:** db `timers`/`timer_sessions`; API `/timers*`, `/timer_sessions*`;
on both apps the tab is drawn from its shipped description,
`playground/builtin/timer.json` (the hand-built Mac `timer_view.py` and iOS
`TimerView.swift` with its timer and counter caches retired 2026-12-02,
`catalog.RETIRED`; totals and CSV in `features/timer/totals.py`).
**How:** Local-only SQLite; sessions editable after the fact. **The live
counter is clock-driven on both surfaces** and must agree: a card's duration
ticks on from the value the server read and its `as_of` instant, so neither
platform parses a timestamp string (the old phone screen once parsed nil for
every six-digit `isoformat()` fraction and showed 00:00 beside a Mac counting
up). The server still serves each session's instants as numbers
(`start_epoch`) beside the ISO strings.

### Sync between computers — the PC as hub, a copy on the Mac
**What:** One computer (the PC) holds the main copy; the Mac keeps its own
synced copy, so its window and voice keep working with the PC away. A change
on the Mac reaches the PC within about a second, the PC's (and the phone's)
reach the Mac within a few. DEVQA Q94.
**Where:** `assistant/sync/` (ARCHITECTURE.md); `GET /sync/pull`,
`POST /sync/push`; `sync:` in config.yaml; `python -m assistant.sync
status | reconcile [--apply]`.
**How:** SQLite triggers log every write to `_sync_log`; the Mac's API runs
the push/pull loop. Not yet: flashcards, memory, vocabulary, categories, Jude
chats, and users other than the default one.

### Backups — a copy every day, and one before each update
**What:** The PC copies your calendar, to-dos, flashcards, chats and settings once a day
and before every update of itself. It keeps the last seven days, four Sundays and the
latest three made for a reason, and sends them to the Mac as well. A copy counts only
once each file in it opens and passes SQLite's check. Photos' index is left out: it is
built again from the photos.
**Putting one back:** Settings ▸ Server ▸ Automatic updates ▸ Backups ▸ Restore…, on the PC
(or `python -m assistant.host.backup restore NAME`). Today is copied first, so it can be
undone. The calendar gets a new mark, so the Mac takes it whole instead of mixing the two.
**Once a week** (Sunday) the copy is also read for what does not add up: links to something
deleted, dates and times that are not one, the same event twice. A notification says how
many of each, and nothing is changed (`assistant/db/health.py`).
**Where:** `assistant/host/backup.py`, `sync/changelog.py` (`mark`), `~/.assistant_tools/backups/`.
Held by `tests/unit/test_backup.py`.

### What waits on the phone is never thrown away unread
**What:** If the phone cannot read part of its list of things to send, the rest still waits,
the file is copied aside whole, and the app says so once.
**How:** `LocalStore.kept` (both lists), written atomically. `tests/unit/test_phone_waiting_list.py`.

### Dates and times written one way, and a create that is one write
**What:** "9:00" is stored as "09:00", so a day's events sort in order; a time or a date that
does not exist ("30:00", 30 February) is refused with a sentence and nothing is stored. A
computer that stops half way through adding something leaves nothing behind, so the phone's
second try makes one row and not two.

**Where:** events, tasks and assignments, from every screen, the phone and a spoken command.

**How:** `assistant/db/when.py` `tidy()` at every create and update (`NotAWhen` is a 400 over
HTTP); `db.one_write()` holds the row and its `client_token` in one transaction
(`features/idempotency.py`). `tests/unit/test_dates_and_creates.py`.

### Every stored moment says its zone, and the app's time zone is a setting
**What:** When something was made, changed or finished is stored in UTC, and a timer's own
times with their offset, so two devices, or summer and winter time, never disagree about
which came first. Settings ▸ Appearance ▸ Time zone sets what "now" and "today" mean in the
app; it starts as the computer's own, and a change is used from the next start.

**How:** `CalendarDB._say_which_zone` converted the old rows once (schema 6); `ui.timezone`
is applied in `load_config`. Workout times stay in local time: the phone reads one fixed
form. `tests/unit/test_moments.py`.

### Versions of an event or a to-do, and two people changing the same one
**What:** Every change keeps the version before it, whoever made it: the window, the phone, a
spoken command or another computer. An event with earlier versions says so on its page;
each one shows what changed ("Location: Room 2 → Room 3"), and "Go back to before this"
puts it back. Going back is itself a change, so it can be undone the same way, and a
deleted item can be brought back. The last 30 of each item are kept, for 90 days.

Two computers that change different things in one item both keep their change. If they
change the same thing, the later one shows and a button on the calendar says it was
changed in two places, until you keep it or go back.

**Where:** PC, Mac and phone, on events; a clash shows for to-dos too, as a bar over every tab on
the phone. An edit made offline on the phone is joined the same way instead of being refused.

**How:** triggers in `assistant/db/versions.py`, written on the hub only; a replica sends the
fields it changed and what they were (`changelog.install`, `replica.push`), and
`hub.apply_push` puts them into the row as it stands. Routes `/versions/...` in
`features/calendar/routes.py`; `calendar_ui/versions_dialog.py`. `tests/unit/test_versions.py`.

### Sync that says what it could not do
**What:** One row that cannot come in is set aside and the rest arrive; a row the PC refuses stays on
the Mac. Both are named, with the reason, in Settings ▸ Server on the Mac. The same event made a
to-do on both sides is one to-do. A push sent again after a lost reply makes no second row. When
either computer's calendar gains a column, everything is read once more, so nothing set while one of
them was on older code is missed.
**Where:** `assistant/sync/` (`_sync_aside`, `_sync_receipts`, `changelog.layout`), `GET /sync/status`.
Held by `tests/unit/test_sync_steady.py`.

### The Mac as backup server — while the PC is away
**What:** When the phone cannot reach the PC, it switches to the Mac, which
reads its commands and takes the calendar's changes (events, to-dos, timers,
counters, coursework, workouts) and passes them on when the PC is back. The
phone switches back once the PC answers and the Mac has sent it everything.
Flashcards, Jude, vocabulary and other one-machine stores wait on the phone.
DEVQA Q96.
**Where:** iOS `APIClient.swift` ("The backup server"), Settings ▸ Your Mac
("Use your Mac when the main server is off", an optional address);
`GET /sync/replicas`, `GET /sync/status`; `sync.port` in config.yaml.
**How:** the Mac tells the PC its addresses on every pull and the phone asks
the PC for them, so nothing has to be typed once the PC runs this version.
Only a Mac that has synced at least once stands in, and only for the default
user, with no sign-in sent. Held by `tests/unit/test_backup_server.py`.

### Counters
**What:** Tap-counters with press history and payout tracking.
**Where:** db `counters`, `counter_presses`, `counter_payouts`; API
`/counters*`.
**How:** Same local-first pattern as timers. A press may carry its own
`amount` (the `+₪` button on the Mac card and the phone's counter row asks
for it, pre-filled with the price; the phone's press history shows it;
`POST /counters/<id>/press {"amount": 5}`), so one ride that cost 5 on a 7.5
counter is logged as 5. The payout is the sum of each press's worth —
`assistant.db.counter_press_amount` — not `count × price`. A new price is
for presses from then on (2026-12-06): changing it first writes the old price
onto every earlier press that had no amount (`CalendarDB.update_counter`), so
the payout so far does not move. Every click saves its worth when it is made
(`CalendarDB._click_worth`): a plus at the price then, a minus taking back the
latest plus still standing in the open cycle at that plus's worth (the price
for any unit past them). The payout is a plain sum of saved worths, measured
at 5,000 clicks well under a millisecond, so no running total is kept.

**Cash out** pays what is owed and starts a new cycle. Each press records the
cash-out that paid it (`counter_presses.payout_id`); a press none has paid is
owed (`assistant.db.open_presses`, the one rule the API and the Mac card
share). A cash-out pays the owed presses up to its own moment
(`CalendarDB.cash_out_counter`), so:
- a second tap, or a queued one replayed, finds nothing owed and writes
  nothing;
- a plus stamped after it, on the Mac or the phone, lands on top of the new
  cycle;
- a plus made offline before it but synced after it is still owed, never
  lost.

Deleting a cash-out makes its presses owed again. On the phone it moves at
the tap: the cache is zeroed first, then the Mac is asked, and the tapped
row is kept until that write lands.

**Which way the money runs** (2026-11-01): a counter or timer is
`direction` `owed_to_me` (the default, and every older row) or `i_owe` —
"Money: They owe me / I owe them" in the Mac dialogs and the phone's
new/edit sheet. It changes the words ("owed to you ₪87.50" / "you owe
₪87.50") and keeps money you owe out of "earned" in the Timer tab's totals;
the sums are the same either way.

**History by day, week or month** (2026-12-01): the press history has four
views, All (every press), Daily, Weekly and Monthly. A grouped row says its
date or date range, how many presses and what they were worth
(`features/timer/press_groups.py` `group`, `GET …/presses?group=`); a week
starts on the user's first weekday. Mac: buttons over the press list; phone:
a picker in the history sheet.

### Suggest words — more words for a magic word
**What:** On a magic word's page (and for a new one made from a photo),
"Suggest words…" opens a sheet: choose how many (5, 10, 15, 20), and the
device you're holding asks its own model — Apple's on-device model on the
phone. If it can't, your Mac's model is asked (when connected), and a phone
answer can be re-asked of the Mac ("Ask my Mac instead"); with neither, the
sheet says there's no model to ask. Nothing is added until you choose: Accept
all, or yes / no on each, then "Add N chosen". A word another magic word
already has is marked, and adding it moves it here.
**Why it had been empty** (TASKS 49, probed 2026-09-30): greedy sampling made
the small model repeat itself ("dragon" ×8), and repeats of existing words were
all filtered away; "Sukkah" tripped the default guardrail; an unbounded list
hit the context limit; and every failure was a silent `try?`. Now: a fixed
count per round, sampled, the permissive guardrail, rounds until there are
enough, and failures said in words. The simulator can't run the on-device
model at all (Apple's safety classifier has no data there), so its UI test
skips with that reason; a real iPhone runs it.
**Where:** `EasterEgg/EggWordSuggester.swift`, `EggSuggestSheet.swift`, the
cleaning in `EggRules.cleanWords` (tested on the models' real outputs); the
Mac's side `POST /magic/suggest-words` (`assistant/magic/routes.py`) — through
the model protocol like every generating call: `route_post` (the gate and
model helpers), the request's priority (`serving`), seed options, the call
bus. Tests: `tests/unit/test_magic_suggest.py`,
`test_suggested_words_are_cleaned_before_anyone_sees_them`.
**The built-in list** (`EggWordBank.swift`, shared with the Mac): when no model
answers, or one answers short, the sheet is topped up to the count from ~70
things people ask for (synonyms, kinds, the Jewish set), about a third of them
adjective phrases ("fluffy dog", "golden retriever"), in a seeded shuffle so
"Suggest again" gives a different handful. The footer says which came from
where. Test: `test_the_word_bank_tops_up_to_the_count_with_names_and_adjective_phrases`.

### One word, one thing — word conflicts
**What:** A word (or its plural) can summon only one thing. Adding a word that
another magic word already has asks: move it here, or keep it where it is — and
then does it. A new object made from a photo or a symbol asks the same before
saving. Settings lists any words already on two things ("Words on two things")
with a "Keep on…" menu to settle each. Suggestions never offer a taken word at
all: it is dropped deterministically and the built-in list fills the gap.
**Where:** `EggRules.sameWord` / `conflicts`, `EggStore.keepWord`,
`EggSettingsView`. Tests: `test_one_word_summons_one_thing`,
`test_suggestions_never_offer_a_word_another_object_has`, the UI test
`testATakenWordAsksKeepOrMove`.

### Your activities, drawn — the activities set
**What:** eleven new animated magic-word graphics for the things the calendar
actually holds (Gil, 2026-10-01: *"look at activities i have done like gym etc
and at tag categories and make some animations and graphics for that"*),
chosen from the live data read-only and in aggregate — dog walks, gym and
calisthenics, a running plan, groceries (the to-do list's biggest tag), Work,
Coursework, Errands, Admin, Wishlist, cycling, cooking. Each moves on its own:
a **dumbbell** lifted with sweat flying ("gym", "workout", "weights"), a chibi
doing **pull-ups** ("calisthenics", "pull ups"), a **running shoe** toeing off
with dust ("run", "easy run", "threshold run", "strides"), a **cart** rolling with
the shopping bouncing ("groceries", "supermarket"), a **laptop** typing code
("work", "coding"), **books** under a bobbing mortarboard ("study", "exam"), a
**bike** with wheels and pedals turning, a **clipboard** ticking itself off
("errands", "chores"), a **pot** rattling on the boil ("cooking", "meal prep"), a
**passport** being stamped ("passport", "visa"), and a **gift** popping hearts
("gift", "wishlist"). The dog also answers "dog walk", "walk the dog".
**What's made plays them too:** "what plays for what" links the event
categories Fitness, Work, Errand, Meal, Shabbat Meal and the tags Groceries,
Coursework, Errands, Admin, Wishlist, Shabbat to them. A saved map takes in
links added after it was saved and never brings back one the person cleared
(`madeMapKnown`) — before, a saved map replaced the defaults whole.
**Icons beside titles** learned the same words: calisthenics / pull-ups, and the
plan's run kinds (threshold, speed, interval… run; strides) for the runner — on the
11,700 corpus rows nothing changed; on the calendar's own 234 titles, 17 gained
one (3 distinct: "Easy 5 km + strides" → run, "Gym / Calisthenics" → dumbbell, bicep).
**Where:** `EasterEgg/EggActivities.swift` (shared — the Mac helper draws them),
the catalog and word bank; tests: the render sheet (51 graphics × every
motion), `test_the_made_map_takes_new_defaults_but_never_resurrects_a_cleared_one`,
`test_title_icons.py::test_a_training_plans_own_words`.

### Your own drawing, symbol or letters
**What:** Besides the built-in art, a photo or a drawn path, a magic word's
graphic can be a GraphicsLibrary drawing in a colour you pick (the Israel
flag, a star of David, a menorah, faces, a heart, a cake, a crown… — the
emoji picks until 2026-10-01, redrawn), one of Apple's SF Symbols in a colour
(a person, a crown, a graduation cap), or a few letters ("GO"). "Add a
drawing, symbol or letters…" on a magic word's page, or "New from a drawing,
symbol or letters…" for a new magic word with its own words (and Suggest
words). It hops and wobbles with a white sticker glow, and plays in every
motion, trail and loading-screen style. A mistyped symbol name draws a
question mark rather than nothing; an emoji saved before the drawings still
plays.
**Where:** `EasterEgg/EggSymbol.swift` (shared; the Mac helper draws it too,
loading the same SVGs from `MACALENDAR_ICONS_DIR`, which `magic_words.py`
sets), `EggSymbolEditor.swift`; stored as `EggVariant.Source.symbol(
"icon:name|#hex" | "sf:name|#hex" | "emoji:text")`. Test: the symbols sheet in
`test_every_graphic_renders_in_every_motion`, the UI test
`testADrawingBecomesAGraphic`.
**On the Mac** (the magic-words helper, `mac/MagicWords/MacWords.swift`): the
same three — Suggest words (this Mac's model through the API's
`/magic/suggest-words` first, then Apple's on-device model via the shared
`EggOnDevice.swift`, then the built-in list), the keep-or-move question and the
"Words on two things" repair, and "Add an emoji, flag or symbol…" / "New magic
word from an emoji, flag or symbol…". The calendar app now rebuilds the helper
whenever a Swift file it is built from has changed (`magic_words._stale`,
`tests/unit/test_magic_words_helper.py`) — it used to build it only when
missing, so Mac changes never arrived.

### The loading screen — your own wheel of death
**What:** Wherever the phone waits — the mic while a command thinks, the
thinking panel's "Working…", the to-do list loading, a queued command running
— one of the user's magic-word graphics plays instead of the plain spinner: by
default the German Shepherd running in a hamster wheel. A wait that runs long
(4 s by default; 0 = never) takes the middle of the screen with a line
("Still working on it…"), over sheets too, and never blocks a touch.
Except while the thinking panel is open (2026-10-06): the panel is already
the progress for a command, so NO wait takes the screen over it
(`EggWaits.panelOpen`) — the calendar's reload during a command, slow because
the Mac is busy with that command, was the one that kept showing. Closing the
panel mid-command brings the loader back.
Since 2026-10-27 the thinking panel opens on a TAP of the "Thinking…" capsule
above the mic, not by itself on every command (Settings ▸ Voice ▸ "Open it on
every command" brings that back), and while a command's capsule shows, the
stuck screen stays down too (`EggWaits.commandCapsule`).
Built in Settings ▸ Easter egg ▸ Loading screen: six styles (hamster wheel,
wheel of friends, spin, bounce, pulse, parade), up to four objects, trail,
speed, the ring and its colour, the threshold and the line; a live preview,
a tile per style, and a button that shows the "taking a while" screen.
**Where:** `EasterEgg/EggLoader.swift` (the drawing, platform-neutral),
`EggLoaderViews.swift` (`EggSpinner`, a drop-in for `ProgressView`;
`EggWaits` and its window), `EggLoaderSettingsView.swift`. Tests:
`test_every_loading_screen_style_draws`, `EasterEggUITests.testTheLoadingScreenBuilder`.
TASKS 48.
**On the Mac** (2026-10-01): the same drawing, with the Mac's own settings
(a "Loading screen" section in the magic-words window). A voice command is
bracketed `wait_begin` / `wait_end` (`pipeline._process_transcript`, in a
`finally`); one that runs past the threshold shows the loader in a
click-through panel in the middle of the screen. The thinking card is a
separate process that cannot ask the helper, so the helper also writes the
loader as a 4-second loop of frames beside its settings (`loader/current.json`)
and the card's "working…" plays them (`command_graph._loader_frames`).
`mac/MagicWords/MacLoader.swift`; `tests/unit/test_mac_loader.py`.

### How it runs — Mac + phone, or phone only
**What:** Settings ▸ How it runs (iPhone). "My Mac and this phone" shows the
setup in three steps: the installer's line (with a Copy button) and a link to
INSTALL.md, Tailscale on both, and pairing by QR. "This phone only"
runs with no Mac at all: calendar, to-dos and reminders as ever; voice
commands that add things read by Apple's on-device model; nothing to be
offline from, so no "offline" line. Anything made there is sent to a Mac if
one is set up later. **The strips at the top — "Offline…" and "N commands
waiting for your Mac" — are OFF by default** (Gil, 2026-10-10: "awkward";
one switch brings both back). Their facts live in **Settings ▸ Your Mac** as a
live status card: the connection (connected / can't be reached / switched off),
changes waiting to sync and voice commands waiting, each tapping through to its
queue; the "Your Mac" row says "· N waiting" too.
**Where:** `Views/SetupGuideView.swift`, `AppSettings.phoneOnly` /
`showConnectionBanner`, the banners in `ContentView`, `ConnectionStatusCard` in
`SettingsView`. With no Mac the phone
labels with the Mac's DEFAULT category and tag tables, compiled in
(`DefaultRules.swift`, generated by `scripts/gen_phone_rules.py`, pinned by
`tests/unit/test_phone_default_rules.py`).

### Magic words — the Easter egg
**What:** Say a magic word and its graphic plays over the phone for a few
seconds — a German Shepherd for "dog", a dragon, a fairy, fireworks for
"fireworks", confetti for "party": 26 built in (DEVQA Q75). A word inside a
command plays while the command runs; the command is processed as usual. A
word said on its own ("dragon!") plays and is never sent to the Mac.
**Where:** iPhone only (Settings ▸ Easter egg), `MACalendar-iOS/MACalendar-iOS/EasterEgg/`:
`EggArt`/`EggFigures`/`EggEffects` (the drawings), `EggCatalog` (objects and
the word matcher), `EggStage` (motions and rendering), `EggOverlay` (a window
above every sheet), `EggStore` (settings and photos, Documents/eggs/),
`EggImageTools` (cut-out, anime look, sticker edge, rig guess), `EggPuppet`,
`EggTrails`, `EggPathDrawer`, `EggLivePreview`, `EggWordSuggester`, `EggSettingsView`; hooked in `VoiceButton` and `VoiceRecorder`. Tests:
`tests/unit/test_easter_egg.py` (the matcher, packs and group words; every
graphic in every motion, trail and direction; every photo rig; the wheel
finder against a known car — compiled with `swiftc`), `EasterEggUITests` (the
page, the demo, and drawing a path with a finger, on a simulator). Preview harnesses in `MACalendar-iOS/Tools/`.
**How:** Each OBJECT is its keywords plus a list of graphics and a pointer to
the one that plays; the drawn original can't be deleted. Graphics are anime
cel-style vector figures drawn in code with moving legs, wings and rotors, or
full-screen effects, or the user's own photo — cut out automatically (Vision,
iOS 17+) or by a loop drawn with a finger, anime-styled with Core Image or
kept as is, with a white sticker edge. Words match whole words, plurals and
multi-word names ("german shepherd"); repeats make a pack. The phone reads the
words with its on-device recogniser before sending (it now runs whenever the
Easter egg is on), falling back to the Mac's transcript as it streams back.
Settings (everything also per word where it makes sense): on/off; when (on
its own / in a command / both); several at once (together / one after another
/ together only with a group word such as "pack"); how many a plural brings
("dogs" → 1, 2, 3 or 5); MOTION — sixteen, or a path drawn with a finger that
replays at the pace it was drawn (`EggPathDrawer`); DIRECTION (left→right,
right→left, surprise); TRAIL, the subgraphic behind it (sparkles, stars,
hearts, paw prints, flames, rainbow ribbon, bubbles, petals, notes, clouds,
leaves, none — `EggTrails`); TIMING in three steps (coming in, a pause in the
middle or "until I tap it", going out); LOOK (15–100% solid; solid, glowing
or outline only); TOUCH (touches go through to the app, or a tap vanishes it
/ hurries it then closes). A photo MOVES like a puppet (`EggPuppet`): walk
(legs swing), roll (wheels found in the silhouette and spun), flap, hop or
still — chosen automatically by Apple's on-device image classifier, or by
hand. A live preview tops the Easter egg page and every word's page, and
"Play … on the whole screen" is the full demo. Nothing leaves the phone;
Apple's on-device model suggests words where it is available.
**Added 2026-09-30 (later):** size as a slider (50–160%, never under 56 or
over 520 points), per word and per picture; where on the screen (top /
middle / bottom); every word's own timing, look, size, place and sound;
"three dogs" / "a couple of dragons" bring exactly that many; SOUND,
synthesised on the device (whoosh, chime, pop, boom, thunder, magic, shofar,
rattle — `EggSynth`) and haptics; keep it a surprise (one time in N, a
cooldown, quiet hours); play for what a command MADE (an event's category or
a task's tag → an object; the reply's `committed` rows); real legs for a photo
from Apple's animal body-pose detector. **The Jewish festivals set** (DEVQA
Q76): sukkah, lulav (shaken), etrog; shofar, apple and honey; menorah,
dreidel (spinning נ ג ה ש); Purim mask, grogger, hamantasch; matzah; Shabbat
candles, challah; a Torah (danced) — one switch, words only in season if
wished, a once-a-day festival greeting with its caption (none while Settings ▸ "Jewish features" is off), **"Shavua Tov!" over
fireworks on Saturday night** from the minute Shabbat is out where you are (phone,
Mac and PC; once, when the app is in front; not when a yom tov begins), a small festive
figure by the calendar's title, and a festival app icon (`EggFestivals`,
Hebrew dates by Foundation's Hebrew calendar). **The Mac** plays them too
(`mac/MagicWords`, a helper built from the same Swift; `assistant/magic_words.py`
talks to it; Settings ▸ Easter egg opens its settings window). The decisions
are one file both use (`EggRules`).
**The PC** (2026-12-21) has no Swift, so it plays the phone's own drawings as twelve
frames a figure (`assistant/magic/sprites`, drawn by `Tools/egg_sprites.swift`) over
the calendar's window (`calendar_ui/magic_player.py`), from the phone's word list
(`assistant/magic/words.json`, made by `scripts/gen_magic_words.py`). Its one setting
is on or off. `test_magic_here.py` holds both to the phone.
**A magic word the phone mis-heard still plays** (2026-10-01, Gil: "i said
val but it didnt show the graphic, it should always look for words even if it
doesnt make an event or task"): the Mac's transcript, corrected by the
vocabulary, is checked whenever the device's own hearing played nothing — on
the phone every transcription step and the final words (`EggStore.heardLate`),
on the Mac the reply's transcript (`magic_words.heard_late`) — whether or not
the command made anything. ONE rule for both apps and every magic word, the
user's own included (`EggRules.decideLate`; `test_late_words_play_for_every_magic_word`
covers a pet's photo, a two-word name and a flag under each "Show it"
setting). And the Mac read magic words AFTER tagging a Tasks-view command
"[TASKS VIEW] …", so a word said alone there was never "only a magic word" —
for any word; the words are read first now.
**Photos and drawn paths on the Mac** (2026-10-01, TASKS 46): its settings
window adds a photo to a word or makes a new word from one (a file, cut out
automatically or by a loop drawn with the mouse, anime look or as it is, the
rig picked by Apple's classifier, a live puppet preview), and draws a path
with the mouse — per word or for all of them. The pipeline is ONE copy,
`EggImageCore` (CGImage), which the phone's `EggImageTools` now wraps; the
Mac keeps its pictures in `eggs/` beside `magic_words.json`.
**Run on real photographs** (TASKS 44/47, `Tools/egg_photo.swift`, test
`test_real_photos_through_the_photo_pipeline`): the anime look turned real
photos nearly black — the ink traced every texture as an edge, the contrast
boost crushed dark subjects, and the flattening ran in linear light. Now the
ink is traced from the flattened picture at a high threshold, flattened in
sRGB, and a styled photo keeps 80-95% of its brightness (6 real photos).

### Teach — the labelling game
**What:** A phone tab that shows one title and the categories (or tags) as
buttons, hardest items first, so labelling is a few taps. It is where the label
classifiers' only non-circular training data comes from: an EXPLICIT pick, not
a label nobody objected to.
**Where:** `assistant/features/teach/` (`GET /labels/next`, `POST /labels`,
`POST /labels/retrain`); on the phone the tab is drawn from its shipped
description, `playground/builtin/teach.json` (a `pick_queue`; the hand-built
`LabelGameView.swift` retired 2026-12-02, `catalog.RETIRED`). iOS only by
design — `has_mac_panel = False`, reported in the manifest.
**How:** Declared once to the feature registry like every tab; answers land in
the label-feedback store the personal model is fitted on, and a refit still
passes the promotion gate.
What the rules and the model say of a title is remembered while the model and the categories
stay the same (`_say`), since the game reads its queue after every answer.

### Ask — a conversation about your own days
**What:** A chat tab on the Mac app and the phone. Ask what is on, when you are
free, what is still open, or "what if I moved choir to tomorrow?". It can offer
a change; a button does it. In its settings: which tabs it may see (calendar and
to-dos on; timer, coursework and workout off to begin with), the answer's length,
its tone (four manners or five invented characters, plus your own words; a character
answers plainly first, then adds one line of its own that may hold no name, day or number)
and the model. On the phone the settings button sits beside New, at the top of
the chat (also in the title's menu).
**On screen, the same on every device:** the answer in a sentence, and the days
behind it one press away as cards read from your calendar; one quiet line under
it (the days it covers, how long it took, and one ••• for Copy, Write it again and
Branch, also on a hold or right-click); no box around an answer unless chosen in
Settings; two or three questions to ask next (in the + menu by the box on the
phone). Hold or right-click a question to ask it again in other words. While it
works, its last three steps, or all of them with what each found, how long each
took, and a line when it is slower than usual or looks stuck; Cancel beside.
A question can be asked again in other words: that starts a new conversation and
keeps the old one. A branch nothing was said in can be taken back (Go back).
Conversations are renamed, copied and deleted from one menu, which the chat's title opens on the phone.
**Each part has its own shape and colour**: the question a bubble, the answer a
rounded box, every step a small square box. All three can be changed in Ask's
settings (`looks.py`). A row carries what the event says beside its title: how
long, where, who, its category, how it repeats, its notes.
**Shorthand**: a word in your vocabulary with a meaning (Settings ▸ Vocabulary) is found by
either spelling, the short one or the full one, and the model is told what it stands for
(`VocabStore.shorthand_in`). Titles and questions are never rewritten.
**An offered change is for the thing you named**: asked to delete "my call with Maya", it never offers
to delete another call; "we're not doing the planning" is offered as a cancel, not only noted; "reply to Noa by Monday" is offered as a to-do; and a
question about two weeks ("this week, and last week?") reads each apart with its own count (`question.py`).
An offer is one command, as the engine reads it: a swap is two moves, and a question asked with it is answered, not
put in the command. It keeps the hour you said, and "make it 2" is offered as the whole command. "When is my next free evening?" is worked out from the calendar.
**Slash commands** (`commands.py`): `/action`, `/event` and `/task` go to the engine
as typed text; `/today`, `/free`, `/find` and the like are answered by code, with
no model; `/help` is shown and never reaches the model.
**Answers in your language** (`tongue.py`, Settings ▸ "Answers in": the question's own language,
English, Hebrew, Spanish, German, French, Russian or Arabic; the last five offered once 291-299
of 300 answers each came out translated with every name, time and number in place): the model answers in English, which it reads and reasons in best. For any
other language, code takes every name, time and number out of the answer (for Hebrew its days
too; names come from what the look-ups returned, never guessed), the words around them are
translated into the question's language in one call, and a translation that lost, moved or
changed one, left letters of another alphabet in (Hebrew, Arabic, Cyrillic), or said more than
the answer is never shown: it is tried once more afresh, told what was wrong, then the English
stays. Asked without this, the model translated event names (Zahnarzt for Dentist). The English
shows while the translation is written, is kept beside it (an "English" button under the
answer), and is what the model is given back. A Hebrew or Arabic line reads and sits right to
left on the computer and the phone, each name held together inside it.
**Every event field with a value** is in what the model reads (the coming days, the days a
question names, its look-ups and picked rows): place, who, category, reminder, its to-do,
how it repeats, and its notes (whole for a few days, a line each for many). Empty fields are
left out. Before this it read only the hours and the title, and asked what to pack for a trip
it never saw the trip's own "Pack sport clothes".
The same holds in every tab it reads: a to-do's notes, quantity, files and linked event; a
timer's sessions, rate, earnings and session notes; a workout's length, skipped sets, each
exercise as done ("Squat: 8 reps at 60 kg") and notes; an assignment's course number,
partners and linked event.
**`/mcp`** runs one of the model's own look-ups by hand, with no model (`lookups.py`): picked
from the list it opens a form built from the look-up's fields (a day, a time, a number, a
switch, a choice or words; empty keeps its default), on the computer and the phone, and
it can be typed in full (`/mcp free_time from=2027-03-08`); `/mcp` alone lists them. The
hub checks every value and says what is wrong. What it found is a message with its list,
and a "Count in the conversation" switch, on to start, that gives it to the model with
the next question, saying how many tokens it takes.
**Long conversations** are shortened for the model by themselves, right after an
answer, once they fill 60% of what it can hold; `/compact` does it now and `/clear`
opens a new, empty chat, the old one kept in your chats (both also in the menu, which says how full it is). Every message
stays on screen. What is folded becomes two things (`facts.py`): **facts**, one line
each, which code keeps, joins when they say the same and counts each time they come up
(the most used are always given to the model, 600 tokens of them; the rest are still
found by a question that names them), and a **summary**, which the model may rewrite.
A question also gets, beside it, what you said earlier in the same words.
**Finding and filing chats** (T35): a side panel beside the chat on the computer (the
app's sidebar folds to a strip of icons while it is open; Ctrl+B hides it), a sheet on
the phone. Search on top (Ctrl+F) finds words in titles and in every message, with no
model (SQLite's FTS5 index, trigrams, so a Hebrew word with a letter written onto it is
found too), lights them up, and opens the chat at that message. Below it: Pinned,
folders within folders, the chats in no folder by Today / This week / Earlier, Show more
for every older one, and Recently deleted, where a chat waits 30 days and can be put
back (Delete has Undo). **Keep chats** (Settings, default 1 week; 1 month, 3 months, 1 year or until deleted): a chat with nothing said in it that long goes to Recently deleted by itself; pinned chats and chats in a folder are always kept (`store.expire`). **This answer is wrong** (an answer's menu, PC and phone): the question, the answer and its look-ups are kept apart for 90 days (`store.flags`), and `python -m scripts.ask_review` prints the week's flag rate and each one marked. A branch sits under the chat it came from. Drag a chat onto a
folder, rename in place, right-click (hold on the phone) to pin or "Move to"; deleting a
folder moves its chats up one. Several at once: Shift- or Ctrl-click on the computer,
Select on the phone, then move or delete them together. **Chats as files** (`files.py`, Settings): every chat is
also kept as one Markdown file, in folders like the panel's, on the computer that
answers (default `~/Documents/MACalendar Chats`). One way: changing the files there
changes nothing in the app, and it only ever moves or removes files it wrote.
**What Ask can do** (the menu, `guide.py`) explains each part with the piece itself.
**Magic words** play here too; one on its own is played, not asked.
**Where:** `assistant/features/ask/` (`chat.py` one answer from
start to end, `model.py` the calls to the model, `checks.py` what is checked in an answer, `facts.py`
the notes a long conversation is folded into, `tongue.py` the translation, `settings.py`, `tools.py`
what it may read, `question.py` the days and names a question says, `cards.py` the
list under an answer, `progress.py` its steps, `personas.py` who it talks as,
`store.py` the chats, `view.py` the screen's actions), the
playground's `chat` block (`playground/chat_block.py`), `playground/builtin/ask.json`, `PlaygroundChat.swift` on iOS.
The chats are in `ask_chats.db` in your own folder (`MACALENDAR_ASK`).
**How:** Rules in code, because a small local model breaks one it is only asked
to keep:
- **It reads, never writes.** Fixed, typed reads, no SQL. A change is a
  command you confirm, sent to the engine as if typed. An answer that says it
  offered a change without doing so is sent back once, then corrected on screen.
- **You can pick the data instead** (Data, in the box at the bottom): days, tabs,
  tags and words. What that finds is listed under it and follows every change. The question then carries those rows
  and the model gets no tools, so all it does is answer.
- **It is shown the data.** Every question carries the coming eight days (events
  and free gaps), the open to-dos, holidays and Shabbat times for five weeks, what was
  finished or trained in the last 30 days, open assignments and this week's tracked time
  (of the tabs on), read by code, and beside the question the
  days it names; the tools reach the rest. A day so far on ("in two weeks", "3 days
  from now", "a week from today") is counted by the engine's own date reader; the
  rest stays Ask's, since that reader makes a coming day of everything (a question
  about last Monday, the 11th just gone, or "3 days ago" would read as days ahead).
  It reads "the week after next" and "the week before last" too, and a message that asks for
  a change and something else gets both answered.
  Two dates joined ("5 to 9 March", "the 14th and 15th") are all the days between; several dates
  apart leave the choice to the model. A change is offered from the words alone only when they
  hold a day or an hour, never for a question ("Plan my week?").
- **What a question is about is said again beside it** (`tools.ALSO`): candle lighting, holidays, finished to-dos,
  workouts, assignments and tracked time, for the days it names; "what should I do first" gets the to-dos by due date.
  A tab that is off is said to be off, not worked out from events. "And before 9:30?" and "the day after?" keep the
  day of the question before (`question.going_on`).
  A holiday asked for by name is found however far off, an exercise by its name brings the sets, and "earned" the money.
- **Code does what a model gets wrong.** Hours are added up, the next and last
  time found, clashes and Shabbat times worked out, dates and weekdays written.
  A lookup is held to the days that were asked about, and a clock time that is in
  nothing the model was given is sent back once to be checked. What it said itself
  does not count as given, so a wrong time said twice is marked as worked out, not read.
- **Its memory stays small.** Rows a tool returned are dropped after the answer;
  a long chat's older turns are folded into notes, and stay on screen.

Answers are written in the background, so a slow one survives a closed screen.
**Which model:** automatic picks the largest that has room on the cards (Qwen 3.6
27B, else Qwen 3 14B, else the assistant's own). The first question loads it. With
no room the question waits, says why, and can be cancelled. See `DOCUMENTATION/GPU.md`.

### Jude — the Judaic study assistant
**What:** Ask about Torah, Talmud, halacha, midrash and machshava; a cited
answer streamed from ~289,000 Sefaria passages, every source linking back to
Sefaria. Three modes (Q&A, Study, Sources-only), halachic topic routing with
primary/secondary source grouping, a pipeline trace, clarification prompts and
topic-pivot confirmation.
**Where:** Jude itself is a **separate repository**
(github.com/GilCaplan/JudeTheJudaicChatBot) — deliberately not vendored and
never edited by us: it carries a ~1.2 GB corpus and a ~2 GB index and is worked
on separately. Everything on this side lives in `assistant/jude/`: how the
checkout is found and started (`integration.py`), the `/jude/*` blueprint
(`routes.py`), the standalone Mac app (`app.py` + `ui/`, 📖 in the calendar
toolbar, `Jude.app` built by `build_app.sh`), and the map
(`ARCHITECTURE.md`, which also carries the wire contract both clients build
against). The iOS tab is `MACalendar-iOS/MACalendar-iOS/Features/Jude/` — ON by
default with a Mac paired, and its switch is the phone's alone (`perDevice`,
DEVQA Q93): on the Mac Jude is its own app, so the Mac's `features.jude` (its
sidebar row, off by default) is never copied to the phone. Config: `jude:` in
config.yaml.
**How:** It is the first **integration** — an external app this assistant
hosts, gates and proxies without absorbing it. The generic half is
`assistant/integrations/` (`CONVENTION.md` is how to add another).

Three rules make it part of this system rather than a second system beside it.
**Its model calls go through our gate** — Jude makes five per question plus an
embedding per retrieval, and synthesis alone is 30-90 seconds, so unarbitrated
it was a fifth door onto the one ollama this machine has.
`integrations/ollama_gate.py` takes `model_protocol.hold()` around every
generating call and Jude is pointed at it with `OLLAMA_HOST`; because Jude also
hardcodes ollama's address for its ChromaDB embedding function, a
`sitecustomize` shim on the child's `PYTHONPATH` closes that hole without
editing Jude. Priority is `background`, so Jude yields the model to voice
commands rather than racing them. **Nothing reaches the internet** — Jude's own
default is a cloud cascade (Gemini → LLMod → ollama), so every role is pinned
to local ollama on `ollama.model` (one resident model, not two) and the cloud
keys are blanked, unless `jude.allow_cloud` is explicitly set. **It is reached
through this API** — both clients POST to `/jude/chat` on 8080 with the usual
key, and the server translates Jude's SSE into the NDJSON every client already
renders for `/voice/stream`, so Jude's own port never leaves the machine and no
client learns a second protocol.

**History and follow-ups** (Gil, 2026-10-20). Every turn is kept in
`jude_chats.db` on the Mac (`assistant/jude/history.py`, per user, outside the
checkout) whatever wrote the answer, so History reopens a conversation with its
answers and sources on the phone and in the Mac window, and you keep chatting
in it. A follow-up is answered **from the conversation's own sources** with no
new search (`followup.py` on the Mac; on the phone when it writes the answer);
"Search for new sources" (phone) / "New search" (Mac) asks Jude afresh.
The phone keeps its own copy of the list and of every chat it has opened
(`JudeCache` in `JudeClient.swift`, in the user's `LocalStore` folder), so
History opens at the tap and refreshes behind it; an unreachable Mac is a line
above the composer, never a screen over the conversation.

**Answered on the phone** (Gil, 2026-10-11, option A). The composer's
"Answer on" switch (Mac / iPhone, per device, Mac by default) lets the phone
write the answer with Apple's on-device model. The library cannot move
(1.2 GB of text, a 2 GB index), so the Mac still finds the sources, asked in
Jude's own `sources` mode (route, retrieve, filter, no synthesis), and only the
top six passages cross the wire, each trimmed to 650 characters to fit the
model's ~4k window (`Features/Jude/JudeOnDevice.swift`). The turn is badged
"Answered on this phone". Where Apple's model is missing or fails, the sources
still show, with a sentence saying to switch back to the Mac. The switch is
greyed out on phones without the model.
`MACalendarUITests/JudeOnPhoneUITests` drives it against a fake Mac and checks
the request was sources-only.

Missing checkout, switched off, or not started yet are all normal states that
produce a sentence naming what to do — `GET /jude/status` never errors. The
brain is untouched: these routes are plumbing, and Jude cannot be asked to
create an event.

**Prerequisite:** Jude's retriever hardcodes `nomic-embed-text`, so that model
must be pulled (`ollama pull nomic-embed-text`) even though every generating
role is pinned to `ollama.model`.

### Coursework
**What:** Courses + assignments tracking (the university tab).
**Where:** db `courses`/`assignments`, routes `features/coursework/routes.py`;
on both apps the tab is drawn from its shipped description,
`playground/builtin/coursework.json` (the hand-built Mac `coursework_view.py`
and iOS `CourseworkView.swift` / `CourseStore.swift` retired 2026-12-02,
`catalog.RETIRED`).
**How:** Toggleable tab (settings); feeds tags ("Coursework").

### Translate
**What:** A tab that translates a document between English and Hebrew and gives
back the SAME document (2026-12-10). Files dropped in make a PROJECT (2026-12-11),
shown page by page: leave pages out, add, reorder or remove documents, then press
Translate. One whole document keeps its format; pages left out, or several
documents joined, come back as one PDF (or each on its own). A finished one can be
opened again with "Change pages…". The pages zoom together. Inputs: a PDF, Word, PowerPoint, Excel or text file (or a picture: below)
in, the same kind of file out (or PDF / Word / text), every block where it was,
Hebrew right to left. A text box translates pasted text at once. The source and
translated pages show side by side; each sentence is listed with its
translation, and a correction rebuilds the file with your words. A font for each
language (David for Hebrew, Times New Roman for English) and the text size
(matched to the original by eye, or 80% to 150%) are chosen before sending
(under **Options** on the computer, with the kind of file, signatures and names) and
can be changed on a finished translation without translating it again.
How it was translated is shown (2026-12-12): the chain's steps run across the
top as they happen (read, language, already done, abbreviations, translate,
check, try again, rebuild, check the file; each with what it found and how long
it took), the progress bar says where it is and the time left (from this job's
own pace: passages translated, or scanned pages read), and clicking a sentence
shows its trail beside the list: what the translator was told, its first
answer, each check in words, the second try and whether it was used, any date
or sum set right by code, and what went into the file. The fonts are one menu
with a section per language offered, the language being translated into first. A job that stops part-way
goes on from where it was (2026-12-12): each passage is kept as it comes back, a
second try the moment it answers, an abbreviation's meaning once settled, and a
scanned page once read (`<store>.scans/`, 30 days); a model call that does not
get through is asked again after 5, 20 and 60 s, and if the model is still not
answering the job goes back in the queue (at most three times) instead of failing.
One that failed anyway has a "Try again" button (`POST /translate/jobs/<id>/retry`):
the same documents, direction and look, going on from what was kept.
The layout holds when the translation is longer (2026-12-12): a slide's text box
shrinks its text to the box it had (`normAutofit`), never grows over the box below
it; a Word file whose translation runs onto more pages than the original is
rebuilt a step smaller (to 80% at most) until it has the original's pages, counted
by LibreOffice, when the size is "match the original"; and a PDF or scan's section
numbers ("1.4.1.") stand in a column of their own with the text hanging beside them,
each level as deep as it was, on the other side when the text changes sides.
While `translate.pause_file` exists (on the PC, the GPU watchdog's `PAUSED`, written
when the cards run hot or flat out) a running job waits between passages and says
so on its bar, and goes on by itself.
Names (2026-12-12): the model is told what stays as written (the names of people,
companies, brands, products and publications; numbers, links, codes) and that every
other word is translated, a defined term in quotes ("Loan Date") and a law's or a
form's title included; a "Names" choice writes names in the translation's own letters
instead ("in its letters"). An answer in another alphabet that still holds a run of
ordinary capitalised English words is asked once more, and not marked if the model
keeps them (it is then most likely a title): a soft check.
A scan's doubtful words are read again (2026-12-12): on a line read well, a wide word
read with doubt is read once more on its own, in the line's whole height (three cuts,
the surest kept), so a word printed with a gap or misread as a number is translated
instead of showing through; a list number beside it keeps its first reading. Two full,
edge-to-edge lines of a scanned paragraph stay one paragraph, measured baseline to
baseline (a scan's word boxes stop at the x-height).
Charts are translated whole (2026-12-13): besides their titles, a chart's category
labels and series names (the cached values it is drawn with) in PowerPoint and Word,
and an Excel chart's own title; numbers stay, and the workbook behind a chart keeps
its original cells.
The finished page (2026-12-25): Word's table of contents, link fields and lines with a
tab in them are translated; in Excel so are notes, text boxes, the printed header and
footer, and a cell's prompt and list of choices, and a longer text widens its column (up
to twice), raises its row or runs on over the empty cells beside it instead of being cut.
A slide's text stays on the slide when its box hangs off the side, in a group too, or the bottom.
A PDF's coloured words stay coloured, a form's label stays off the line or box to fill in,
a paragraph stays in its own column, and a column's cells come out in like sizes. A dark screenshot is read as a light one.
A list's rows stay in their cards and on one side, a scanned form's labels are one size,
a line the scan reader was unsure of is tried again smaller, a letter half out of its box is
erased whole,
and a column that goes on below a break stays a column. LibreOffice is told where the
fonts that ship here are, so a preview and a page count are drawn in David, not in a
stand-in. The finished file is read again (`leftovers.py`): words still in the source
language are named to the person with where they stand; names and addresses are not
(measured on 272 files: 95 of 98 with leftovers were named, none of 174 without).
Pictures (2026-12-17): a PNG, JPEG, HEIC (an iPhone photo), WebP, TIFF, BMP or GIF
goes in like a document (`formats/image.py`): it is laid on a page of its own, a
small one enlarged up to three times so the scan reader sees its letters, read as
a scanned page and drawn back as a picture the size it was sent, in its own format
(HEIC and GIF come back as PNG), or as PDF or text. Any document can come back as
a picture too (PNG or JPEG): its pages one under the other; a TIFF keeps them as
pages. The phone has "Choose a photo" beside "Choose a document".
A sentence can be moved (2026-12-17): on a page drawn by the translation (a PDF,
a scan, a picture), tap a sentence on the phone or right-click it on the Mac and
put it Left, Centre or Right: as wide as it was, against the page text's margin
or in the middle of the page; Automatic puts it back. The file is drawn again,
nothing translated again (`PATCH /translate/jobs/<id>/segments/<i>` `{place}`).
A title centred on the PAGE stays centred when the text's own middle is not the
page's (a footer reaching further out), and a paragraph that changes sides keeps
the margin the lines around it keep.
The usual choices live on the main computer (2026-12-13, `GET/PUT /translate/usual`):
fonts, size, signatures, names, direction and output, as last chosen on the PC (the
window's old settings move there once) or saved from the phone with "Make this my usual";
every screen and every new document start from them. The phone's tab is its own,
simpler design: one line sums up the choices and opens them on a tap; a finished
translation shows its page, Share, Try again when it failed, and its sentences folded
under a count. The page zooms inside its own box (2026-12-20): pinch to enlarge, drag to look
around, double-tap a spot to zoom in there or back out to the whole page; the box keeps
its size, so nothing else on the screen moves. Projects, pages and abbreviations stay on the PC.
**Where:** `assistant/features/translate/` — `chain.py` (the steps), `markup.py`
(inline formatting as `<n>…</n>` spans and `<xN/>` atoms), `detect.py`,
`languages/` (one file per language), `checks.py`, `lists.py`, `style.py` (fonts and size; the open fonts a PDF embeds
are in `fonts/`), `translators.py`, `ocr.py`, `signatures.py`, `formats/` (`docx`, `pptx`, `xlsx`, `pdf` with `pdf_read`, `pdf_remove` and `pdf_draw`, `scan`, `text`, `charts`,
shared `runs.py`), `projects.py` (a project's documents and the pages that go in), `jobs.py` (the background worker), `store.py` (jobs and their sentences; its own
per-user `translations.db`, override `MACALENDAR_TRANSLATE`), `convert.py` (file kinds, page pictures), `routes.py`
(`/translate*`), `experiments/bakeoff.py` (the engine board); Mac/PC
`calendar_ui/translate_view.py`, `translate_pages.py` (zoom, page picker) and `translate_trail.py`
(the steps strip, time left, a sentence's trail; the chain keeps them in `trail.py`); iOS `Features/Translate/`. Settings:
`translate:` in config.yaml.
**How:** Every translation, a file or a pasted text, is a job on the main
computer: the clients hand it over and look in on it, so it goes on with the
tab, the window or the app closed, and a restart picks it up by itself
(`Feature.start_background`). Pasted texts have a lane of their own.
Nothing outside `languages/` names a language: the chain, the checks, each format
and both screens ask a `Language` (its alphabet and direction, fonts, commonest
words, old encodings, the scan reader's file) or read `GET /translate/options`. Adding one is one file
there, offered once it says the day it was measured. Portuguese (as Brazil writes), Spanish and Turkish
are offered since 2026-12-25: on the same 240 FLORES-200 sentences each way, Portuguese scores like French and
Turkish like Russian or better; Spanish scores like French on 200 news sentences each way. Mandarin (simplified signs) and Cantonese (traditional signs, as Hong Kong writes) have
their files and are not offered yet; the last two also lack their scan reader's files. An answer in simplified signs where
traditional ones were asked, or the other way round, fails the script check. Which ones a person translates
between is picked in the app (**Languages**: a menu on the PC, a row in the choices on
the phone), two or more of `languages.offered()`, the ones measured on FLORES-200 with
the tab's own model (`experiments/bakeoff.py`); kept on the main computer, so every
screen follows. config.yaml's list is the default until something is picked.
One step is a model; the rest are deterministic. `translate_document` is the list of them, a line each;
they share a `Translation` and its `Passage`s, and what differs by file type is asked of the
format's `Document`, what differs by engine of the `Translator`. Detect the format
from the bytes and the language from the alphabet → extract every paragraph as
one segment with its formatting marked inline → translate one segment per call,
its neighbours as context (local ollama LLM, gemma4 by the board and a blind
review; seeded, background priority so voice commands go first; a batch of
numbered segments came back shifted by one) →
check each segment (marks, numbers, script, length; a number written the other
language's way, "22 h 08" for 10:08 p.m., is not a lost one: `Language.numbers`; a
date, sum, unit or "17,500" left in the other language is rewritten first, by the target
language's own months, money, units and thousands: `languages/dates.py`; a failure is retried once
with the problem named, then repaired or kept and REPORTED) → write each one
back where it came from. Into Hebrew, Word paragraphs get `w:bidi` and their
runs the complex-script twins of their look (`bCs`, `iCs`, `szCs`: Word draws
Hebrew with those); PowerPoint paragraphs get `rtl="1"` and mirrored alignment
(DrawingML alignment is absolute); PDF blocks are re-drawn in the same box
(pypdfium2 reads, pikepdf removes the old text, fpdf2 + HarfBuzz writes), laid
out as columns at one size, and read back to verify. Digits whose stored value
disagrees with their shape are read from the page, and the notes say so. A cache keyed by segment makes a rerun
identical and free. No AGPL code (PyMuPDF was avoided on purpose: the repo is
PolyForm Noncommercial). Translated PDFs read right but copy as visual order
(a hidden logical text layer is a later step). What is already in the target
language is left as it is, and dates or sums the model left in the other one
are rewritten by code (`languages/dates.py`). A script written without spaces
(`Script.spaced`) is split into words and broken into lines by `languages.apart`, each language says how a
date is read and written in it (`Language.dates`, `date`), and a PDF falls back to the font its script names
(`Script.fallback`): Noto Sans SC ships here for both kinds of Chinese (`languages/chinese.py` holds
what they share: 二〇二四年, 1.75万 and 下午4点 read as plain numbers, and the full-width signs put back by code).
**Scans and signatures (2026-12-11):** a page that is a picture is read on this
computer by Tesseract (`ocr.py`; its language files are downloaded once, checked
against a pinned hash, into `~/.assistant_tools/ocr`, override
`MACALENDAR_OCR_DATA`), set straight, and its words become ordinary text for the
steps above (`formats/scan.py`); the old words are painted over with the paper's
own colour. A line read with doubt is left as it is and the notes say so.
Signatures stay as they are, or are removed (a switch beside the fonts, default
`translate.signatures`): `signatures.py` finds the drawings that could be one by
shape and place, and the local vision model says which are.
**Abbreviations, from Hebrew (2026-12-11):** `terms/` settles what each one stands
for once per document: what the document explains itself wins; one the model
knows, or an everyday one (`Language.everyday`), is left alone; for the rest it
chooses from word lists, or none, and is told the meaning with each sentence it
is in. An "Abbreviations" list beside the sentences shows them; click one to
choose another meaning, and only its sentences are translated again. The lists
(3,510 Hebrew abbreviations) are made on this computer from Wiktionary and
Wikipedia, once, by `python -m assistant.features.translate.terms.build`, into
`~/.assistant_tools/translate_terms` (override `MACALENDAR_TRANSLATE_TERMS`);
your own go in its `extra/*.tsv`. Their licences keep them out of the repository.
Without them translation works as before.

### Flashcards
**What:** An Anki-style study tab for any subject (2026-10-11). A subject holds
sets; you study one set, several or all of them mixed, in three modes — spaced
review (FSRS: due cards first, then new), all cards, or a multiple-choice exam
with a score per set. Seven card types: basic (optionally both ways), image,
cloze, multiple choice, order, typed (marks the words you missed) and
occlusion (a labelled picture with the labels hidden — the blank-map exam).
Right-to-left sets lay out right-to-left.
**Private:** the sets are personal study material and never enter the (public)
repo. They live only in the per-user store; `.gitignore` refuses set files
(`*.flashcards.yaml/json`, `/decks/`, `/study/`), PDFs, the inbox, the media
folder and the databases; and docs, tests and examples use neutral facts.
**Where:** `assistant/features/flashcards/` — `store.py` (its own per-user
`flashcards.db`, override `MACALENDAR_FLASHCARDS`, pictures in
`flashcards_media/`), `cardformat.py` (the one definition of a valid card),
`fsrs.py`, `routes.py` (`/flashcards*`), `FORMAT.md`; Mac
`calendar_ui/flashcards_view.py`; iOS `Features/Flashcards/` (with
`FSRS.swift`, held to the Python weights by a test).
**How:** Three doors, one format (`FORMAT.md`, also served at
`GET /flashcards/format`): the editors on both devices; Import (.yaml / .json,
or a .zip with pictures); and the **inbox** — an agent writes a set file into
`flashcards_inbox/` beside the store and it is imported the next time the tab
loads (`.append.` in the name adds to the set instead of replacing it).
On the computer the inbox's path and its how-to sit in Import ▾ ▸ Advanced ▸
Agent inbox, not on the library (2026-12-24 critique #17); a study card is
centred, capped in width and as tall as its text, and copying the question or
answer is under the card's ⋯.
Re-importing keeps progress on every card whose content did not change (tags,
page and explanation are not part of a card's identity). The phone caches every
set and its pictures and builds rounds locally, so it studies offline; reviews
carry the instant they happened and queue through `APIClient.mutate`.
A set leaves the phone only when it is DELETED (here, or on the Mac — `GET
/flashcards` lists deletes by id, and ids are never reused); an unreachable
Mac, an empty answer or an error never removes anything. Archive (subjects and
sets, both devices, queued offline) hides from the library and the study picker
and keeps cards, pictures and progress; archived items wait in a folded
"Archived" section with Unarchive and Delete. Subjects fold to their header
(remembered per subject) and rename from the header menu.
On the Mac, every subject header and set row has a "⋯" menu (also on
right-click): **Archive** keeps everything but takes the set — or a subject
and all its sets — out of the list, the header counts and the round, into an
"Archived (N)" section at the bottom (collapsed) whose rows offer Unarchive
and Delete; Delete always asks. A subject folds to its header (the fold is
remembered per subject in the Mac's UI-state QSettings, never in the store),
and double-clicking its name renames it.

**English beside the Hebrew** (DEVQA Q91, 2026-10-12): a card may carry `en`,
its own words in English field by field (FORMAT.md). On the question side the
English sits folded under an "English" toggle — opened once, it stays open
(phone `@AppStorage`, Mac UI-state QSettings); on the answer side it is shown
straight under the answer, and under the explanation. `en` is not part of a
card's identity, so adding it keeps progress, and an edit on either device
keeps whatever of it still fits the card. Existing sets get theirs with
`scripts/flashcards_english.py export` (every card lacking English, to a file
outside the repo), a translation pass that adds `en` and changes nothing else,
and `apply` (checked, refused if a card changed, then into the inbox).
**Copy** (2026-10-12): a copy button sits at the bottom right of the question
and, once shown, of the answer, on both devices — it copies the card's own
words (for a translator, a note), and ticks for a moment to say it did.
**Private by construction:** study material never enters the repo — the
stores live in `~/.assistant_tools`, and `.gitignore` refuses set files,
inbox/media folders, the translation round-trip file
(`flashcards-english*.json`) and PDFs; `test_no_personal_data_leaked.py`
names sample paths that must stay ignored.

### Ranker
**What:** A tool tab (2026-10-11): give it a table and, optionally, a
screenshot, and it ranks the table's rows. The screenshot's numbers narrow the
rows to the ones on screen (the kingdoms in your migration district); an empty
list means every row. First recipe, Gil's migration pick: more players, more
castles burned in the last day, fewer strong players (✨ blessed + ⭐ stars).
**Where:** `assistant/features/ranker/` — `table.py` (reads the first table
of an HTML page, or CSV / TSV / JSON; prefers a cell's precise `data-raw`
when it agrees with what is shown; reads `3.62B`), `ocr.py` +
`vision_numbers.swift` (Apple Vision, on this machine; Tesseract where there
is no Vision), `rank.py` (recipes), `store.py` (`ranker.json`, override
`MACALENDAR_RANKER`: recipes, the number list, the last table), `routes.py`
(`/ranker*`), `view.py` (what the described tab reads: the ranked grid, the
rankings whole); Mac: the described tab `playground/builtin/ranker.json`
(the hand-built `ranker_view.py` retired 2026-12-24); iOS `Features/Ranker/` —
`RankerEngine.swift` (the phone's own port of the table reader, the ranking
and the picture reader) and `RankerStore.swift` (its state, synced).
**How:** A recipe is derived columns (sums), conditions, and criteria — a
column, higher or lower is better, a weight. The score is a weighted average
of each criterion's PERCENTILE among the candidates, so scale does not matter
and each row shows why it ranked where it did. Numbers count only when a piece
of recognised text is nothing but numbers (`#1172`), which drops the stray
ones a game screen carries ("Ruling Guild: #1169", timers); on the first real
screenshot that kept exactly the 30 kingdoms. The picture reader was chosen by
measurement: Vision read 30 of 30, Tesseract 4 (2 wrong) — one screenshot, a
probe. Tables and pictures come by drag-and-drop, a file picker, or paste on
the Mac; on the phone from Files (iCloud Drive, Dropbox, Google Drive…) or
Photos. The Mac tab is DESCRIBED (2026-12-24): a drop zone on top (one line
saying the file, rows and columns once a table is loaded), the number list
(Edit: the list and the filter switch), the ranked grid as the hero (#, Score
and the key pinned; every column by default, a Columns menu kept in the
ranking; a header sorts; Copy, Export CSV; a row's percentiles as its tooltip;
at least ten rows of room), New search, the rankings (Use, Delete) above the
editor (the key column, Rank by, Only rows where, Added-up columns; Save,
Save as, "Unsaved changes"; the result follows on Save), and Past searches
folded. Big numbers read 568K (the old panel showed 568,000 as "5.68K"). The
column the numbers match is found from the data (`rank.best_key`), not asked.
**The phone needs no Mac** (DEVQA Q90, 2026-10-12): it reads the table,
reads the pictures with Apple Vision and ranks on the phone, so the tab works
on a train. The Mac only keeps the two in step: the recipes, the number list,
the filter switch and the last table go to it as queued overwrites
(`PUT /ranker/numbers`, `/ranker/presets/<name>`, `/ranker/table`), and a
pull on the tab takes anything newer from it. A table carries `table_at`
(when it was chosen or cleared), so whichever device chose later wins and a
replay that arrives late changes nothing.
**History** (DEVQA Q92, 2026-10-12): a finished search — New search, or a
different table replacing the one on screen — is kept with its table, numbers
and ranking. "History (N)" on the Mac and the clock button on the phone list
them newest first: Open puts one back on screen (and moving on updates that
entry instead of filing a copy), Archive moves it out of the list into
"Archived" and back, Delete asks once more and is final on both devices
(deleted ids are remembered so neither sends one back). Each device files its
own searches and sends them whole (`PUT /ranker/history/<id>`); the phone pulls
the Mac's on sync. The test fixture is invented numbers — real exports never
go in the repo.

### iOS app & offline queues
**What:** The full iPhone client — calendar, tasks, voice, review, vocabulary,
workout, timer — working offline and syncing when the Mac returns.
**Where:** `MACalendar-iOS/`; queues and caches in `LocalStore.swift`; the
circuit breaker and `bootstrap()` in `API/APIClient.swift`; polling via
`GET /changes`; the protocol written down in
`DOCUMENTATION/SYNC_PROTOCOL.md`.
**How:** Three queues (CRUD ops with temp-id repointing, queued voice
recordings, pending LLM commands) plus a local event/todo/tag/**holiday**
cache so views work offline; lost-stream recovery (checks whether the Mac
finished the command anyway); a background assertion keeps a voice command
alive when the app is backgrounded; burst-refresh after actions;
vertical-swipe month change; guests via the system Contacts picker with
per-guest Message/WhatsApp actions; reaches the Mac over Tailscale only.
**Every write survives the Mac being away.** Queueing used to be decided per
tab, and most tabs decided wrong: Coursework, Timer, Counters, Categories,
Vocabulary and Teach wrote straight to the Mac and swallowed the failure, so a
course deleted offline came back on the next sync and an assignment added
offline was gone by it. One helper decides now — `APIClient.mutate` performs the
write or enqueues it — and `tests/unit/test_ios_offline.py` fails the build for
a mutating call that goes around it without a declared reason. The writes whose
replay depends on *when* it happens carry the instant they happened
(`/timers/<id>/start` and `/stop`, `/counters/<id>/press` and `/cashout`), so a
timer started on the train is not billed from the moment the Mac woke up.

**Offline is instant, not eventually.** Reads always fell back to the cache —
but only after each request had spent its full 8 s timeout, and a cold start
ran several of those one after another, so the app opened on an empty calendar
for tens of seconds. Three changes: an **offline circuit breaker** (after one
failure, requests throw `.offline` immediately without touching the network;
only `/health` and `/changes` still probe, on a 3 s leash, backing off
2 → 20 s; the voice uploads check it too, so a recording is queued at once
instead of waiting out a 120 s timeout); **one bootstrap request**
(`GET /sync/bootstrap` — three months of events, tasks, tags, tag rules,
categories and holidays in a single round trip); and **painting the cache
before awaiting the network** on every month navigation.

### Heartbeats & the health CLI
**What:** `assistant doctor` — is every layer wired: LLM, storage, engine,
panel, macOS app, external devices.
**Where:** `assistant/cli.py`; `assistant/heartbeat.py`
(`~/.assistant_tools/heartbeats/`); devices POST `/heartbeat`.
**How:** See `DOCUMENTATION/CLI.md`. The engine layer is version-tied to
`BRAIN_VERSION`; a redesign that forgets the doctor fails the build.


## Purely backend

### Search & jump-to-date

**What:** the Mac toolbar has a search box: type words to find events (title/
location/description) and tasks (title/notes), pick a result to jump to its
date or the Tasks tab; type a day on its own ("2026-10-14", "14/10", "11.1.2027", "january 11",
"tomorrow", "monday") to jump straight there, the nearest one when no year is given. iOS gets a magnifying-glass sheet over the offline cache, so it works
away from the Mac.
**Where:** Mac `calendar_ui/window.py` (`_on_search`, `_parse_jump_date`);
server `GET /search` (`db.search_events/search_todos`); iOS
`Views/SearchView.swift`.
**How:** substring LIKE queries, events soonest-first, open tasks first; the
Mac GUI queries its local db directly (same path as rendering), iOS filters
`LocalStore` — no network needed on either.

### Share event as .ics

**What:** one event exported as a standard calendar file — "Share .ics" in
the Mac event dialog (saves via file dialog), share-sheet on iOS.
**Where:** `assistant/ics_export.py` (pure), `GET /events/<id>.ics`
(`server.py`), Mac `event_dialog.py`, iOS `EventDetailView.swift`.
**How:** one row → one VEVENT deliberately: series are materialized rows
here, so an RRULE would double-book on re-import and can't express
observance skips. Floating local times (the store has no timezone), RFC 5545
escaping + 75-octet folding. Import's symmetric half.

### Small conveniences

**What:** duplicate event (dialog button → one-off copy, undoable); ISO week
numbers in the month grid (`ui.show_week_numbers`); Timer totals → CSV export
of exactly the sessions the totals count.
**Where:** `event_dialog.py` + `window.py` (duplicate), `month_view.py`
(week numbers — the row's Monday names the ISO week, since a Sunday-first
row straddles two), `features/timer/totals.py` (`to_csv`, the Timer tab's
`session_totals` block).
**How:** duplicate strips series identity (a copied instance is a one-off,
same boundary as undo-restore); CSV derives rows from the panel's own
aggregation helper so file and tiles can't disagree.

**Mark a day on the month** (2026-12-10, Mac/PC and phone): a click or tap
on a day draws a square around it, and another on the same day clears it.
Nothing is marked for you: paging months ahead leaves the mark and Week/Day
alone. Switching to Week or Day goes to the marked day; with nothing marked
they stay where they last were. Today, a search result or a sidebar date
clears the mark. A double-click counts as one click. `month_view.py`
(`set_mark`, `marked_date`) + `window.py` (`_set_view`, `_go_to`);
`MonthGridView.swift` (`markedDate`) + `CalendarTabView.swift`
(`CalendarNavigator.markedDate`). Held by `test_month_mark_day_qt.py`.

### "How to Talk to Me" tips

**What:** a four-step **"How it works"** — what the assistant does with a
sentence: splits it into requests, a time makes an event and an errand
without one a to-do, "every Tuesday" makes a series, and it checks and asks
or tells you when it guessed — each one line with a spoken example (Gil,
2026-09-24), then five short tips on effective voice phrasing (say the day
AND the time for an event; say what it's about; one verb is one to-do; name a
day, not a week; one weekday per repeating series). Settings → Assistant →
"How to Talk to Me…"; deliberately about one phone screen (Gil, 2026-09-16:
don't overload the user with content). On the Mac and, since 2026-09-22
(DEVQA Q41), on the phone — the same words, fetched from `GET /tips` (`steps`,
decoded as optional by the phone so an older host still loads, and `tips`) so
there is one copy. The phone also draws a **contextual hint**: one line above the mic,
right after a reply, keyed on what the engine just did — "say what it's
about" when a bare 'meeting' committed, "lead with the thing" when a title
was refused. Shown once per hint code, dismissed by a tap or after twelve
seconds, never a modal. The two codes are the real-usage board's title
classes (`generic-title` was 42% of Gil's own failures); the engine keeps
COMMITTING a bare 'meeting' with its day and time (Q41), so the hint is what
improves the next title. The Mac GUI does not draw the hint yet.
**Where:** `assistant/tips.py` (`TIPS`, `HINTS`, `is_bare_title`,
`payload`), `calendar_ui/tips_dialog.py` (the Mac dialog, from
`settings_dialog.py`'s Assistant section), `assistant/engine/__init__.py::
_hint` (picks the code; the reply carries it as `hint`), `GET /tips`
(`server.py`), iOS `Views/TipsView.swift` (Settings → Assistant → How to
Talk to Me) and the card in `Views/VoiceButton.swift` (`hintCard`,
`AppSettings.shownHints` remembers which codes have been shown).
**How:** each step and tip is a factual claim about pipeline behavior,
verified LIVE against `assistant.engine.run_transcript` when written — with
the model shut out and with it on — and several candidates turned out false
when checked and were dropped (`tips.py`'s comments list them). Every quoted
sentence lands on the fast path, and `tests/unit/test_tips_examples.py`
re-runs each one with the model shut out on every build, so an engine change
that breaks an example goes red even without a version bump. Tied to
`assistant.trace.BRAIN_VERSION` via `TIPS_BRAIN_VERSION`: `tests/unit/
test_tips_current.py` fails the build the moment the engine version moves
past what the tips were verified against, the same "downstream of the
pipeline" contract `test_panel_agreement.py` holds the thinking panel to —
so a future engine change forces a re-verification rather than silently
shipping stale claims.

### Words that name a time
**What:** a word said instead of a clock is read as one, everywhere the
engine reads a time (Gil, 2026-09-30 / 10-01). Built in, not editable:
**now** (the present minute — "for now", "from now on", "two weeks from now",
"now that", "is now at 9", "do it now" are not), **midnight** 00:00, **noon**
12:00, and computed for that day at the configured place, offline: **at
sunrise**, **at sunset**, **at candle lighting**, **at nightfall** (tzeit).
**Your own**, in Settings ▸ How I say things ▸ "Words that name a time", in
two forms: a fixed time (`lunch break = 13:30`), or a word BOUND one way to a
key time (`straight away = now`, `first light = sunrise`, `mincha =
sunset-20`). A computed or personal word needs "at"/"around"/"about"/"by"
before it, so "watch the sunrise" keeps its name; a word bound to now, noon or
midnight is said bare, like its key. A word that names a time is a clock, so
Q26 makes the thing an event; "now" never rolls to tomorrow.
**Where:** `assistant/intent/time_words.py` (`time_for` — the one function;
"now"'s vetoes in `now_word.py`), read by FastRule's time reader, segmentation's
`find_time_refs` and stated-clock test, and Decompose/Validate's net; stored in
the personal lexicon (`time_words`, per user), refused with a sentence when not
`word = time` (`POST /lexicon/time_words` → 400). Tests:
`test_time_words.py`, `test_now_word.py`.

### Personal lexicon

**What:** the engine's word lists, extendable by the person who speaks them
(Gil, 2026-09-18): *"in the settings we should have a section where these are
all listed out and linked to what's in the code and can be dynamically updated
... so that it can be fine-tuned to how he speaks"*. Add "squeeze" to the
shorten-verbs and `"squeeze the event at 2pm to be 15 minutes"` starts working.

**Why it exists:** `"Can you shorten the event at 2pm walk Jada to be 15
minutes"` silently did nothing, because one hand-typed verb list had never
learned the word "shorten" while another had known it for weeks. There are
**239 pattern constants** under `intent/` and `engine/`; every one is a place
the engine's idea of English can fall behind its user.

**Where:** `assistant/intent/lexicon.py` (`LEXICONS` declares each list and the
module constant it mirrors; `LexiconStore` holds the person's additions in
`~/.assistant_tools/lexicon.json`, `MACALENDAR_LEXICON`). Read through
`rule_parser._extend_verbs()`, consulted by both the router and the
extend/shorten slot logic. API: `GET /lexicon`, `POST /lexicon/<name>`,
`DELETE /lexicon/<name>/<word>`.

**How it stays safe:**

- **Additive only.** `effective()` is `built_in | user`, always. No edit can
  take a word away, so tuning your phrasing can never break a command that
  used to work. A built-in has no removal path at all.
- **A declaration points at real code** — `built_in()` imports the module and
  reads the constant, so the settings screen shows fact rather than a second
  copy. A second copy is the defect this feature exists to prevent, and
  `test_lexicon.py` fails if a declaration names an attribute that no longer
  exists.
- **A corrupt store degrades to the built-ins** rather than raising inside a
  voice command; `~/.assistant_tools` is hand-editable by design.
- **A list may have a SHAPE** (2026-10-01): "Words that name a time" takes
  `word = time` entries only (`Lexicon.normalize`), so a malformed one is
  refused with the format — a 400 from the API, a message on the Mac — rather
  than stored where it could never resolve. See "Words that name a time".

**Both screens shipped 2026-09-18.** Mac: Settings ▸ Assistant ▸ *How I Say
Things…* (`calendar_ui/lexicon_dialog.py`). iPhone: Settings ▸ Assistant ▸ *How
I Say Things* (`Views/LexiconView.swift`), beside Vocabulary and deliberately
distinct from it — the **Vocabulary** is what WHISPER should hear ("Conello oil"
is a mishearing), the **lexicon** is what the PARSER acts on ("squeeze" is a word
it was never taught). Both show the built-in words read-only with the module
they come from, and both add rather than replace.

**Four lists are declared:** `extend_verbs` (6 words), `mutate_verbs` (27),
`title_strip_verbs` (40), `calendar_words` (17). Declaring a fifth is one line in
`LEXICONS` and both the API and the two screens pick it up with no further
wiring.

`mutate_verbs` is the list the whole feature was born from, and adding it meant
reshaping it first: it was a hand-typed REGEX sitting beside a hand-typed set,
which is exactly how "shorten" went missing from one while `rule_parser` had
known the word for weeks. The words are the source now and
`object_rules._verb_pattern` builds the pattern from them, so there is one
representation instead of two.

**What is NOT editable, and why it is a limitation rather than an oversight:**
the router's verb map (`rule_parser.INTENT_MAP`, 90 verbs) and the cadence
phrases (`recurrence._PATTERNS`) both map a word to a MEANING — "zap" to WHICH
action, "every weekend" to WHICH cadence — so adding one needs a two-field
screen this does not have. `test_lexicon.py` asserts every exposed list is a
flat set of words, so nothing mapped can be declared by accident.

### Tasks list scope — Both / Today / General

**What:** a segmented control under the tag filters on the iPhone's Tasks tab
(Gil, 2026-09-18). The TAG filter then applies only inside the chosen list, so
"Groceries" with **General** selected means general groceries rather than every
grocery task on both lists.

**Where:** retired with the hand-built Tasks screen (2026-12-02): the described
tab shows Today and General as two card lists, each with its own tag filter
(`cards.match`, `cards.filter`). `AppSettings.taskListScope` is no longer read.

**Three details it needs to be right:**

- **The chip counts are scoped too.** Otherwise a tag chip reads "7" while the
  list under it shows two, because the other five are on the list you are not
  looking at.
- **The add row follows the scope.** Typing a task while scoped to General used
  to file it under Today, where it vanished as you added it — the same instinct
  as `effectiveAutoTags`, which makes a new task inherit the tag you are
  filtering by.
- **A segmented control, not more chips.** The tag row is a MULTI-select of
  things that combine; this is a single choice between three that exclude each
  other. Making them look alike would say they behave alike.

### Mac window layout (clean-up, 2026-09-28)
**What:** Gil: the Mac app *"feels messy and not so nice to look at"*. The
toolbar carries the calendar only — ‹ › Today, search, the title with its
Hebrew date, Month/Week/Day/Agenda, one labelled **More** menu (Import,
Connected calendars, Tag suggestion history, Jude) — then the user chip,
settings, theme and the mic. The feature panels (Tasks, Timer, Account…)
are the **sidebar's section list**, lit for the current one; the date
arrows, Today and the four views hide on a panel, where "+ New Event" is a plain
button; More tabs unfolds while you are on a tab under it; a window narrower than
1100 px folds the sidebar to icons (all 2026-12-24); and a date picked in the mini-calendar
there opens that day. The **Account** page is the phone's design: a header
card, then one card per person with both directions of sharing and every
control about them on the card.
**Fixed on the way:** the month grid put every day one column left of its
header (Sunday squeezed into the week-number slot, Saturday always empty);
the mini-calendar's weekday row was a white bar in dark mode; the day view's
all-day pill clipped its own text; an unscoped toolbar stylesheet drew a line
under every toolbar widget and hid the mic's accent.
**Where:** `calendar_ui/window.py` (`_build_toolbar`, `_build_sidebar_nav`,
`_restyle_view_buttons`), `calendar_ui/sidebar.py`, `calendar_ui/month_view.py`,
`calendar_ui/account_panel.py`. Tests: `test_mac_layout_cleanup.py`,
`test_account_tab_controls.py`.

### Search in Settings (phone)
**What:** A search bar at the top of Settings, always shown. Type a word for a
control ("dark", "backup", "candle lighting", "timer") and it lists the
matching controls, each with the page it is on; tap one to open that page.
Works with every section folded. Gil, 2026-10-29.
**Where:** iOS `Views/SettingsView.swift` — `SettingsSearch.index` (every
control by its name and other words for it), `searchResults`, `destination`.
**How:** every word typed must appear in an entry; matches on the control's
own name come first. Tabs are found by name from `FeatureRegistry`.
`tests/unit/test_ios_settings_search.py` holds the index to the Settings
root (every row findable, every entry opens a page);
`SettingsSearchUITests` types and taps in the simulator.

### Foldable settings sections

> **Inside the long pages too, 2026-10-01** (Gil: *"minimize the sections …
> it takes too much time to scroll down to find the right thing"*; *"look at
> other subsections which might be heavy"*). Measured every settings page, then
> folded the long ones by the same start rule. Phone: the Easter egg page
> (When, Movement, Timing, Look, Sound & feel, Jewish festivals, Keep it a
> surprise, What gets made, Touch — the switch, preview and the magic words
> list stay open), each word's page, the loading-screen page, and Occasions'
> reference switches (`FoldSection` keys in `SettingsFold.sections`). Mac:
> Occasions' five sub-groups and Notifications' per-category reminders
> (`settings_dialog.fold`; Notifications was 1,598 px against a 631 px view),
> and the magic-words window's sections (`MacFoldSection`, remembered).
> Left whole: Account (a ruled design, Q65), Server (one panel), and forms
> such as the event editor. `EasterEggUITests.testTheEasterEggPageFolds`.

> **Back, with a choice, 2026-09-30** (TASKS 50, Gil: *"minimize options on
> calendar/notifications etc... and default keep it closed/open, or as last
> status … keep UI the same"*). On the phone each group's title (Calendar,
> Notifications & tabs, Assistant, Connection, Just for fun, About) folds it,
> with a chevron; on the Mac each sidebar group heading folds its rows. How
> they start is a setting — **All closed** (the default, Gil's 2026-09-18
> call), All open, or As I left them — phone: Appearance ▸ "Settings sections
> start" (`Views/SettingsFold.swift`, UserDefaults); Mac: Appearance ▸
> "Settings groups start" (`_FOLD_STARTS`, QSettings). Nothing else on either
> screen changed. Tests: `SettingsFoldUITests` (three, real taps),
> `test_settings_pages.py` (fold, default closed, closed→as-left).

> **The phone's half was replaced 2026-09-28** (Gil: *"settings feel a little
> messy reorganize perhaps?"*). Twelve fold-open sections on one scroll became
> a short grouped list the way iOS's own Settings is: the account at the top,
> then Calendar (Appearance, Events, Hebrew & Shabbat, Event colours,
> Connected calendars), Notifications & tabs, Assistant (Review commands,
> Voice & recording, Vocabulary, How I say things, How to talk to me),
> Connection (Your Mac) and About. Each row states where things stand and
> opens a page holding the old section's controls, unchanged. The list of
> names still fits on one screen, which was the point of folding. The Mac's
> dialog keeps its folding sections.

**What:** every section on both Settings screens folds away, and stays folded
until you open it again (Gil, 2026-09-17: *"perhaps add a minimize on each
section starting to be a lot of things there"*). Six sections on the Mac and
seven on the phone had grown past one screenful, so the ones nobody visits twice
were pushing Server and Notifications off the screen.
**Where:** Mac `calendar_ui/settings_dialog.py` — the existing `section()`
helper now returns a folding box, so all six got it in one change and a seventh
would too. iOS `Views/SettingsView.swift` — `CollapsibleSection`, which WRAPS
`GroupBox` rather than replacing it, so every section keeps exactly the look it
had.
**They start FOLDED, on BOTH screens** (Gil, 2026-09-18: *"By default can
everything be minimized in settings"*, then *"Default is minimized please"*).
Both shipped opening every section, reasoning that "a first run must not look
like an empty screen" — but six or seven open sections are a screen you scroll
through to find anything, and what was actually hard to find was a section's
NAME (the same day, Gil could not find the notification settings at all).
Folded, every name fits at once and the screen is its own table of contents.
**Only sections you have never touched change**: both stores write on change
and not on read — iOS `@AppStorage`, Mac `QSettings` holds a value for a
section only once it has been folded or opened by hand — so a deliberate
choice survives the new default.

The Mac's three collapse tests were inverted with it, and one changed
direction rather than just its expected value: it used to fold a section and
check it stayed folded, which a `return False` would also pass. It now OPENS
one and checks that survives, while an untouched neighbour stays folded.

**How:** the fold state is per-machine UI chrome and is stored as such — Mac
`QSettings` (redirected by `MACALENDAR_UI_STATE`, which `conftest.py` scratches),
iOS `@AppStorage` under `settingsSection.<key>`. Deliberately NOT in
`config.yaml`: the phone reads that file, and which boxes you keep folded on the
Mac is not something the phone should inherit.

Three things this cost, each worth keeping written down:

- **Not `QGroupBox.setCheckable`.** Qt's built-in way to make a group foldable
  puts a CHECKBOX beside the title, which reads as "switch this whole section
  off" — a different and alarming promise. An arrow that turns says only what it
  does.
- **A module-level `QSettings` is destroyed with the `QApplication` that
  outlived it**, and every later use raises `RuntimeError: wrapped C/C++ object
  has been deleted`. Invisible in a single test; it broke the three that build a
  real dialog after another test tore an app down. `_ui_state()` builds one per
  call for that reason.
- **Its default writes the user's REAL macOS preferences**, so the suite was
  folding boxes in the app Gil had open until the env override went in — the
  same class of accident as the four `~/.assistant_tools` stores.

`tests/unit/test_settings_collapse.py` drives it with `QTest.mouseClick` on the
header, per the repo rule that a UI test which never sends a mouse event tests
nothing: the body hides, the arrow turns, the neighbouring section does not
move, and a second dialog opens with the fold remembered.

### The day panel

**What:** One summary of today — the day's events in the order they happen,
then today's tasks — delivered once, at `notifications.digest_time` (07:00
local by default). **On or off, and that is the whole control** (Gil,
2026-09-11: *"it's on or off and it shows in a nice manner the event calendar
and tasks for today"*). It replaced a stream of "starting soon" banners.

**Where:** `assistant/notify.py` — `digest_verdict` (when, and whether a
Shabbat/yom tov window holds it) and `build_digest` (what it says);
`GET /digest[?date=]` serves it; the computer running the API fires it from
`notifier.py` (a macOS banner on a Mac, `notify-send` on the Linux PC hub)
(`DIGEST_KEY`, a negative sentinel in `reminder_log`, is the once-a-day
guard — the same UNIQUE row that dedupes reminders); the switch is
`notifications.daily_digest`, writable through the existing `PATCH /config`.

**How, and why it matters:** the SERVER owns the wording, not just the rows.
`build_digest` returns the finished `title` and `body`, so the Mac banner and
the phone's notification say the same thing — two clients formatting their own
drift the moment one learns about all-day events and the other does not. A
dated task belongs to its due date; an undated one is *outstanding*, which is
a today concept, so it appears on today's panel and no other day's. Unlike a
pre-event reminder, a late panel is NOT caught up: a reminder that arrives
late is still about something that has not happened, but a summary of the day
arriving at 4pm is the noise this replaced.

**On the phone** (2026-09-17): `ReminderScheduler` lodges ONE notification per
day, straight from the Mac's finished wording, and Settings › Notifications is
the one switch — shared with the Mac, so turning it off here stops its banner
too. Offline the switch goes to the write queue like any other change, and the
Mac's value is adopted on load only while nothing of this phone's is still
queued.

iOS notifications are **scheduled, not pushed**, and that is the one thing
this feature's shape turns on. There is no server that can reach the phone at
07:00 — iOS fires from a request lodged earlier — so the phone must already
hold tomorrow's panel tonight. `GET /digest/upcoming?days=7` returns the week
in one round trip; the phone caches it (`mc_digests.json`) and re-lodges the
lot on cold start, on foreground and whenever the `/changes` token moves. The
payoff is that a panel arrives on time with the Mac asleep, the tailnet down
and the app never opened — which is the whole reason the phone is the ringer.
Days held for Shabbat or yom tov come back with `fires_at: null` and the
reason, and the phone schedules nothing for them rather than re-deriving an
observance verdict it could not compute.

**The permission ask is part of the feature, not an afterthought.** The panel
ships ON, and until 2026-09-17 nothing on this path ever asked for
authorization: a clean install fetched the week, called `add` seven times and
iOS rejected all seven in silence. It now asks at the first moment it has a
real panel to lodge. `DayPanelUITests` drives a clean install and fails if the
ask stops happening — it is the test that found this.

### Pre-event notifications (dormant)

**Status:** `notifications.pre_event` ships **false** — the day panel replaced
these. On the MAC nothing is deleted: `reminder_minutes` is a frozen engine
contract, "with a 15 minute reminder" still parses and stores, and turning the
flag on restores the whole path below (pinned by `test_digest.py`). **On the
phone this half is retired, not dormant** (2026-09-17): `ReminderScheduler`
schedules panels now, so flipping the flag would bring the banners back on the
Mac alone. The scheduler still SWEEPS the old `evt-*` requests on every
reconcile, because an app updating from an older build has up to 55 of them
lodged with iOS that no code owns any more.

**What:** "remind me before it starts." The server computes each event's
`notify_at` (lead resolution: event override → category lead **or mute — a
category can opt out entirely** → global default, shipped opt-in) and embeds
it in every event payload; the phone schedules local notifications from its
offline cache (fires with the app closed and the Mac asleep); the Mac shows
best-effort banners (+ optional spoken heads-up) while the calendar stack
runs. Quiet windows: evaluated on the FIRE time — an event inside
Shabbat/yom tov gets no reminder (reason in the payload), a motzei lead is
clamped past havdala, fasts don't suppress, fail-open like the series skip.
Additive on top of the banner: an **"Up Next" Live Activity** — a persistent
lock-screen card (and Dynamic Island) showing today's remaining agenda, each
row's title/time/category colour, with the running event (or failing that
the soonest one) picked out by a coloured glow and the one after it by a
lighter version of the same — no countdown number, current always outranking
next. **This shape is LOCKED** (Gil, 2026-09-18; DEVQA Q23): the agenda was
chosen over a countdown with both built and rendered side by side, so it is
not up for redesign and a ticking number must not come back unless he asks
for one. Bug fixes inside it are ordinary work. **Your own calendar is always the
first page** (Gil, 2026-12-21): once today's events are over it says "Nothing more
today" and names the next one within a week; what others share stays on its own
page after it. **Clearing it keeps it cleared** (Gil, 2026-09-17: *"if i clear it, it
shouldn't reappear"*): dismissing a Live Activity records nothing, so the next
sync used to start a fresh card within seconds of the swipe. A dismissal now
writes `agendaCardSuppressedUntil` and the card returns at **06:00** the next
morning — best-effort via a `BGAppRefreshTask` (iOS decides the actual minute;
no APNs in a local-only app), and for certain on the first foreground after 6.
It has **its own Settings toggle**, no longer riding on the reminders switch,
and switching it back on clears a dismissal so you can have the card back
today. Its rows are **Liquid Glass** on iOS 26 (`.glassEffect` tinted with the
event's category colour) with a hand-built material + specular hairline below
26. **Two rows at a time, stepped by a button** (2026-09-23, Gil's
screenshot: *"when filled longer than whats in it, looks wonky and akward —
should be scrollable within"*). iOS cuts a lock-screen Live Activity at 160
pt, top and bottom, and the card drew every item (up to five) at ~56 pt a
row, so with three events the header vanished and the third row was cut in
half. A Live Activity cannot scroll — it is an archived snapshot whose only
input is a button — so the card shows a window of two rows (~151 pt) and,
when the day holds more, a "1–2 of 5 ⌄" button (iOS 17+, `UpNextScrollIntent`)
that steps the window down one row with a push transition and wraps to the
top. A sync that finds the agenda unchanged leaves the step where it is.
**It rolls itself once without the app:** when the card's stale date passes,
iOS redraws it with `isStale`, and the card works the next picture out from
the start and end times it already holds — the event that just began reads
NOW, the one that ended drops off (`ContentState.rolled(at:)`). And the
background refresh is now asked for at that boundary, not only at 06:00. The
only exact way to keep it current with the phone locked is an APNs push from
the Mac, which the project does not use (Q23). **Today's to-dos have a page on it**
(2026-09-24, Gil: *"to-do sure but build a structure so it looks nice and
not ai generated too much"*): after the day's event windows the step button
shows a TO-DO page — up to three open to-dos (overdue first, then due today,
then undated ones on the Today list) as plain lines with an outline circle,
a quiet "overdue", and "+N more" — deliberately not the event rows' glass.
With no event left today but a to-do open, the card shows just that page. **Two to-do pages, and a tick
that works from the lock screen** (same evening: *"that would be cool, add
perhaps subsection of general vs today"*): TODAY (overdue, due today, the
Today list) and then GENERAL (the General list's other open to-dos, dated
first) — the General list alone never brings the card up. Each line's outline
circle is a button (iOS 17+, `UpNextCompleteTodoIntent`): the line leaves the
card at once and the app marks the to-do done the Tasks tab's way — locally
first, queued if the Mac is away — then re-syncs the card. **A tap opens the right tab** (2026-09-24, Gil: *"when i
press on todo notification it should open to task tab, if on events ... then
to calendar"*): the card carries a `macalendar://` link — the to-do page opens
Tasks, an event page opens the calendar on the event it leads with (the same
seam a tapped reminder uses); registered as the app's URL scheme.
**The type is the lock screen's own size** (2026-09-24,
Gil: *"notifications text on lockscreen seem small"*): titles 17 pt (16 for a
later row), times 14, the header and stepper 12, to-dos 16 — a size up from
15/12/10/14, which read as the fine print under the notifications beside it.
The height budget was re-cut to keep two rows inside 160 pt (~154), and the
to-do page shows three lines instead of four. Also additive: a **"Show today's agenda now" button** in the phone's
Reminders settings — pops one local notification, on demand, with the
WHOLE day's events (not just what's left, and not gated on the reminders
toggle or a horizon), phrased the same way the Mac's own "Brief Me" reads it
aloud ("You have 3 events today: X at 9, Y at noon, and Z at 5").
**Where:** policy `assistant/notify.py`; store `events.reminder_minutes` +
`reminder_log` (`db.py`); API thread `assistant/notifier.py` (osascript on a
Mac, notify-send on Linux; speech only where macOS's `say` exists);
settings `settings_dialog.py` + iOS `SettingsView`; phone
`ReminderScheduler.swift` + `NotificationRouter` (tap deep-links to the
event); per-event picker **on the iPhone only** — `EventDetailView.swift:124`
(Inherit / None / N-minutes, `-1` meaning "no stored override") plus the plain
reading of `notify_suppressed_reason` at `:51-64`; config `notifications:`
section (PATCH /config). "Show today's agenda now": `SettingsView`'s
Reminders section, `LiveActivityManager.todaysAgendaSummary(now:events:)`
(a pure function over `LocalStore`'s cache, no server round-trip) fired
through the existing `APIClient.notify(title:body:)` immediate-local-
notification helper. Live Activity: app-side
`LiveActivityManager.swift`, shared contract
`MACalendar-iOS/MACalendar-iOS/Shared/UpNextActivityAttributes.swift` (compiled into both
targets), UI in the new `MACalendarWidgets` app-extension target
(`UpNextLiveActivity.swift`, bundle id `com.macalendar.app.widgets`,
deployment target 16.2, embedded via "Embed Foundation Extensions");
`NSSupportsLiveActivities` in the app's `Info.plist`.
**How:** no new sync surface — the event payload is the contract; the phone
reconciles ≤55 `UNCalendarNotificationTrigger`s (headroom under the 64 cap
for workout rest timers); `reminder_log` dedupes across `--reload`
restarts; late fires obey `catch_up_minutes`. The Live Activity needs no
push and never gets one: nothing in the card is system-animated any more —
it is a static snapshot the app pushes when the *agenda* changes, which it
does from the paths where it already wakes
(`ReminderScheduler.reconcile()`, ContentView's foreground handler, its
`/changes` branch and its 30 s tick), all funnelled through one debounced
`LiveActivityManager.sync()`. Cards carry a `staleDate` at exactly the
moment they stop being true (the running event ends, or nothing was
running and the next one starts), so a transition missed while the phone is
locked is dimmed by iOS rather than shown as a lie. Starts only within the
8 h ActivityKit cap, and respects the device-local reminders toggle.
**The Mac has no per-event picker** (corrected 2026-09-14 — this entry claimed
"both edit surfaces" and that was never true). `calendar_ui/event_dialog.py:147-238`
lays out Date, Time, Attendees, Location, Notes, Repeat, Until, Colour and
nothing else; `grep -ci remind` over that file returns 0. Everything under it
is already there — the column (`db.py:128`), the PATCH allow-set (`db.py:1182`)
— so it is one form row, not a feature. Worth knowing before building it:
reminders ship **opt-in** (`notifications.default_lead_minutes: 0`,
`config.example.yaml:141` / `NotificationsConfig` `config.py:218`), so until an
event or a category asks for a lead, nothing fires anywhere — a per-event
picker is exactly how an event would ask. (The 2026-09-14 audit called this
path "dormant behind `notifications.pre_event=false`"; there is no such
setting — `grep -rn pre_event` over the repo returns nothing. The opt-in
default is the real mechanism.)
**Voice phrase → lead time (phase 3) SHIPPED**, in two steps: the inline form
on 2026-09-06 (`1172811` — "book gym tomorrow at 6:30 and give me a heads-up
half an hour before" attaches `reminder_minutes=30`), then the reader moved
into `assistant/intent/lead_time.py` on 2026-09-07 (`816cea7`, `7ff29b8`) so
both tracks share one copy: `decompose.py:151-163` strips the clause per item
on the deep track, `rule_parser.py:471-472` strips it during FastRule
normalization, and `fastrule/objects.py:472-478` puts the slot on the intent.
Stripping happens BEFORE the until/through rule deliberately — a bare surviving
"before" reads as a recurrence-end marker.
**Two halves of phase 3 are still missing** (verified 2026-09-14): `_apply_slots`
applies `reminder_minutes` only when `item.action == "create_event"`
(`objects.py:476`), so there is no voice path for *changing* a reminder on an
event that already exists; and nothing announces a suppressed reminder in the
spoken reply — `notify.py:145-154` computes `notify_suppressed_reason` and the
iPhone renders it, but no reply string anywhere mentions it. The old plan,
`NOTIFICATIONS_PLAN.md`, is kept at the tag `engine-lab-2026-12`, see `retired/README.md`.

### The home-screen widget (iOS)

**What:** a small or medium home-screen widget — "UP NEXT" (or "NOW", once the
event is running) in that event's category colour, its title and clock time,
up to three rows on the medium size, and "N more today" alongside.
Unlike the lock-screen Live Activity next door, **the pointer advances on its
own**: the widget rolls to the next event at exactly its start time with the
app not running.
**Where:** `MACalendar-iOS/MACalendarWidgets/UpNextHomeWidget.swift` (342
lines — the widget, its timeline provider and both views), registered beside
the Live Activity in `MACalendarWidgetsBundle.swift`; the app↔extension
contract is `MACalendar-iOS/MACalendar-iOS/Shared/WidgetSnapshot.swift`
(compiled into BOTH targets, Foundation-only, like
`UpNextActivityAttributes.swift`); the app side is
`LocalStore.refreshWidgetSnapshot()` (`LocalStore.swift:208-231`) and
`LocalStore.widgetItems` (`:242-267`). Shipped `902e8a4`.
**How:** the two widgets are fed two opposite ways on purpose. A Live Activity
is *pushed* its content and can only change while the app is awake; a widget
timeline is handed to WidgetKit **once**, with future-dated entries, and the
system swaps them in with nothing of ours running. `changePoints()`
(`WidgetSnapshot.swift:135-148`) is that trick: every start, every end still
ahead, plus the next midnight, capped at 30 entries.
The extension runs in its own process and cannot see the app's Documents, so
the channel is an **App Group** (`group.com.macalendar.app`, declared in both
`.entitlements` files): the app mirrors a small JSON snapshot into the shared
container on every `LiveActivityManager.sync()` — and only when the content
actually moved, because WidgetKit budgets timeline reloads and spending them
redrawing an unchanged widget is how a widget ends up refusing to update at the
moment it matters. The extension owns no formatter, no locale knowledge and no
colour policy: `timeLabel` and `colorHex` arrive already resolved. Snapshot
caps: 12 items, `staleAfter` 36 h (older than that says "Not synced / Open
MACalendar" rather than pretending the day is empty).
**The honest caveat — it may never have drawn anything real.** App Groups need
a provisioning profile that carries the group. This page used to say the
widget extension had none; the notifications plan later proved that wrong by
decoding the profile in the 2026-09-06 device build: `com.macalendar.app.widgets`
WAS provisioned, with `group.com.macalendar.app` (the plan, `NOTIFICATIONS_PLAN.md`,
is kept at the tag `engine-lab-2026-12`, see `retired/README.md`). What stays true is that those free profiles last seven
days, and a headless `xcodebuild` cannot renew one ("No Accounts"). **That a
widget has drawn real events is still untested** — the 2026-09-14 audit could not verify it
either, and no commit after `902e8a4` records a device check. Every failure
path is handled (`WidgetBridge.containerURL` is nil, the app's mirror is a
silent no-op, the widget draws its placeholder), so nothing crashes; but
`902e8a4`'s own message says that if App Groups turn out to be unavailable the
widget *"placeholders forever and the honest fix is dropping it."* One Run from
Xcode.app with the phone reachable settles it.

### The engine (engine-v3) — the brain
**What:** Speech/text → events, tasks, answers. A fast track (confident rule
parse commits instantly, the deep track verifies behind it) and a deep chain of
six boxes, one stage per folder:

    X0 -> ingest -X1-> segmentation -X2-> decompose_validate
       -X3-> fastrule -X4-> llmjudge -> commit(+label)

**Where:** `assistant/engine/` (one FOLDER per stage — its code, its datasets,
its experiments and its own `ARCHITECTURE.md`; `state.py` holds the frozen
contracts and `state.STAGES` is the authoritative stage list); entered only via
`assistant.api` (`/voice*` routes).
**The chain was re-cut 2026-09-08** (`a962a9f`, Gil's drawing): decompose and
validate became one box, generate became `fastrule` (the stage IS
object-making), crosscheck became `llmjudge`, and label moved INSIDE commit so
a row can never be written and left unlabelled. `BRAIN_VERSION` is `engine-v3`
(`assistant/trace.py:22`) and `CHAINS["engine-v3"]` is what the review panel
draws. This entry described the superseded 7-step chain until 2026-09-14 — the
same drift `assistant/engine/__init__.py:23-26` admits to in its own docstring.
**How:** `DOCUMENTATION/ENGINE.md` is the canonical stage-contract reference
and `assistant/engine/ARCHITECTURE.md` is the map. Deterministic-first
everywhere — a stage may call the model only when its deterministic reading
found nothing; every LLM call schema-constrained and grounded on the raw
transcript. Per-stage tests (`test_engine_<stage>.py`), per-stage boards under
each folder, and `scripts/engine_stage_check.py --stage <name>` for one stage
against the real local LLM.
**LLMSeg is wired but deliberately INERT** (`MACALENDAR_LLMSEG`) — its presence
is not working behaviour. **The judge's loop-back is LIVE** (since 2026-09-10):
`rewrite_for_retry` builds a rewritten X1 in two tiers — the failed asks in the
speaker's own words, deterministically; then, when that has nothing new to
say, the model writes them — and both pass the same grounding guard, because
re-entering a DETERMINISTIC segmenter with unchanged text cannot produce a new
answer, which is why a rewrite is what re-enters rather than a plain re-run.
**Step 0 — is this a command at all?** `repair.is_ignorable()` runs at the
engine's front door, before the run lock and before the config is read, so
silence that transcribed to nothing and a recording that is only the word
which ended it ("execute", "that's it", "set events") cost microseconds
instead of queueing behind whatever is running. `run()` keeps the same check
for the custom stop phrases the front door has not read yet.
**Notable behaviours (each a named, tested rule):** ingest coalescing of
queued commands; stop-word peeling (every trailing keyword, not just the
last); trivial/false-start filtering (ignored AND not remembered); anaphora ("the one I just made" → context memory);
"another one at 7" title carry-over; not-found honesty on updates/deletes
with one LLM second opinion — never a guess; am/pm correction; past-date
bump; move-time fill ("from 9:30 to 9"); cadence rounding announced, never
silent; question-creates-nothing and remove-echo guards; junk/placeholder
event drop; quantity extraction ("5 apples" → one task ×5); shared-verb list
splitting ("buy chicken and rice"); same-activity multi-time split ("walk
the dog at 9 and 2:30" → two events); prompt-injection defense (refuses
"ignore previous instructions" transcripts); max-duration cap (a `create_event`
the engine itself builds longer than `engine.max_event_hours`, 4 by default,
is clipped from the end — never a manual GUI edit); quiet-hours flag (a start
or end time inside `engine.quiet_hours_start`/`_end`, 23:00–06:00 by default,
is flagged in the reply rather than changed, spoken or defaulted alike).

### The one-shot LLM engine — a measuring instrument

**What:** a PARALLEL brain that replaces the whole chain with a single
schema-constrained model call — transcript in, objects out. `MACALENDAR_ONESHOT=1`
routes every command to it; off by default, and the chain is untouched either
way. Gil, 2026-09-13: *"build a parallel engine which is just an LLM trying to
one shot"*. Shipped `9481853`.
**Where:** `assistant/engine/LLM_one_shot/__init__.py` (245 lines — `SCHEMA`,
`build_objects`, `_to_intents`, and a stage-shaped `run(state, cfg)`); the
branch point is `assistant/engine/__init__.py:403-413`; it is listed as a
component but explicitly NOT a stage in `assistant/cli.py` (`ENGINE_STAGES`'s
`LLM_one_shot` row), and `tests/unit/test_cli.py:86` pins that exception; the
sweep harness selects it with `CHECKPOINT_ENV` at `scripts/checkpoint_sweep.py:78`.
**Why it exists:** to answer a question the chain cannot answer from inside
itself — **does the six-box deep track earn its complexity?** It is deliberately
the dumbest honest baseline: the raw transcript, today's date, and a schema. No
vocabulary repair, no segmentation, no rules, no validation, no judge, no
retry. Anything it gets right it gets right from the model alone. It is not a
proposal to replace the engine.
**How:** Ollama is format-constrained by `SCHEMA`, so the model *cannot* emit a
shape the mapper does not understand — only wrong content, which is the thing
under test. Anything malformed is DROPPED rather than repaired, because quietly
fixing the output would measure the fixer. And it commits through the same
`_commit`: the objects become the same `(action, intent)` pairs on the same
`Item`s, so a scorer sees two runs that differ in HOW the objects were decided
and in nothing else.
**What it measured** (the checkpoint sweep, 2026-09-14):
**count-correctness 66.0% on the sealed 300** — `dataset/runs/checkpoint-sweep-oneshot-sealed/manifest.json`,
`count_ok_rate 0.66` on rows fingerprint `6dc8c8674e39:300` — against `main`'s
**77.3%** on the byte-identical rows
(`DOCUMENTATION/experiments/checkpoints/RUN_STATUS.md:105-113`); and
**count-correctness 50.3% on the personas 300** —
`dataset/runs/checkpoint-sweep-personas-v2/manifest.json`, `count_ok_rate
0.5033` on fingerprint `1a3064b09c1c:300` — against `main`'s **79.3%** on the
same rows. The error bar was measured for the first time by running `main`
twice on the sealed set: 77.3 / 76.7, so **0.6 pt**, and both gaps are far
outside it. Read plainly: one schema-constrained call is 11 points behind the
machine on clean prompts and 29 points behind on the persona voices, so the
chain IS holding the number up — which is worth knowing before anyone
simplifies it. It is also roughly seven times faster (p50 5.4 s vs 40.2 s on
the sealed 300), which is the other half of the trade. **Both boards are `split:"test"` rows and are RETROSPECTIVE
ONLY**: they may never pick the next thing to work on
(`DOCUMENTATION/experiments/ITERATION_PROTOCOL.md`).

### The action set
**What:** What a voice command can *do* — 15 registered actions: create /
update / delete event, query_schedule, clarify (ask instead of guess),
create / update / complete / delete todo, add / complete / delete subtask,
query_todos, generate_workout_routine, schedule_workout.
**Where:** `assistant/actions/` — one package per domain, `@register`
plugin classes.
**How:** The registry auto-builds the LLM's system prompt from the action
schemas, so adding an action is one class; fuzzy title+date matching for
targets; deletes clear context memory.

### Saved plans: a named set of events put on a week or a month
**What:** a plan is a named, reusable list of items (weekday or day of the
month, time, title, category, notes, optionally a linked to-do), saved once and
put onto any week, month or N days: "Sunday long run 06:00, Tuesday intervals,
Thursday tempo 06:30". A preview shows each event and what it would overlap;
applying makes ordinary events, linked by one application so the whole week can
be taken back off; "repeat" applies it again the next weeks/months as separate
events. A plan's cycle starts where the user says: a weekday for a week plan
(Sunday to Sunday, Tuesday to Tuesday), a day of the month for a month plan
(the 15th to the 15th); a day a short month lacks, for the start or for an
item, is that month's last day (the 31st in November is the 30th); the
start picked moves to the next such day and the preview names it. Any kind of plan (workouts, meals, a festival): the kind is a word in
the data, never code. Nothing is blocked: the events are the user's own.
**Where:** `assistant/plans/` (`model.py` pydantic shapes, `apply.py`
placement/preview/apply/remove, `routes.py` HTTP); rows in the calendar file
(`saved_plans`, `plan_applications`, `plan_application_items`), so they reach
the backup. JSON: `POST /plans` takes the same shape `GET /plans/<id>` gives,
so a plan written or generated elsewhere is imported as is. **On the Mac**:
More ▸ Saved plans… (`calendar_ui/plans_dialog.py`): the list, an editor
(name, kind, span, where its cycle starts, repeat, the items as a table),
Import JSON (a file or pasted), Export JSON (clipboard and file), Preview and
Apply from a date, and the applied uses, each removable. **On the phone**:
Calendar ▸ Plans (`PlansView.swift`), the same list, editor, import and apply.
**From the calendar** ("save this week as a plan", `plans/capture.py`,
`POST /plans/capture`): the events of the cycle holding today (the week from
its start weekday, the month from its start day, or N days) become a DRAFT plan
in the editor, each on its weekday, day of the month or offset, with its
times, place, notes and whether it has a linked to-do; nothing is saved until
Save. Events from a connected calendar are left out, and the editor says so.
Mac: "From the calendar" (uses the editor's span and start); phone: + ▸ This
week / This month as a plan.

### Task tags — a finite classification
**A second tag** (DEVQA Q100, 2026-11-30): every task keeps its main tag as
before; a second is added when another tag's OWN score (one-vs-rest, never
conditioned on the first) reaches `todo.second_tag_threshold` (default 0.6).
Off by default since 2026-12-01 (72c found it unreliable on unseen to-dos; on again after 72d); the switch and "How sure it must be" sit together in Settings
▸ Tasks (`label/model.py` `_with_second`). It costs one embedding call per new
task when the keyword rules already chose the first tag.
**What:** Tasks classify into a closed set of classes (builtin: Groceries,
Coursework… + user customs) with per-tag colours, filtering, and "tag mode"
(auto-apply one tag to every voice task).
**Where:** registry `todo_tags` table (`db.py`); classifier
`assistant/actions/todo/tagging.py`; applied in
`assistant/actions/todo/action.py`; tag UI in the Tasks tab's description (`tasks.json`).
**How:** Precedence: what the user said > tag mode > keyword inference
(`suggest_tags` over a large keyword→class map). `resolve_tags` heals LLM
near-misses to the closest class (case, plural stems incl. y↔ies, tight fuzzy
at 0.8) and drops far-off hallucinations — the finite set never grows by
accident.
**Inference is the STORE's, not each caller's** (2026-09-14): `create_todo`
infers when `tags` is `None` ("nobody chose") and leaves `[]` alone ("chosen to
be none" — what the Untagged filter relies on). It used to be every caller's
job and they disagreed: the API and the GUI quick-add inferred, calendar sync,
the workout planner and the coursework view did not, so a task's tag depended
on which surface made it. `update_todo` labels a renamed task that is still
untagged — how a calendar-sync task gets one when its event is renamed — and
never replaces a tag that already exists. Pinned by `tests/unit/test_autolabel.py`.
**The Mac's quick-add asks the full labeller** (2026-10-01, TASKS 41): the row
is created at once with the keyword rules' answer, then `auto_tags` — rules,
then the learned tagger — runs on a daemon thread and replaces it only if it
disagrees and the user has not re-tagged meanwhile (`todo_view.
_label_in_background`, retired 2026-12-02: a task typed in the described tab is
tagged by `POST /todos` with the same labeller, rules then tagger). It used to ask the rules alone, because the tagger's
embedding call can take seconds on the GUI thread, so a typed task was tagged
worse than the same words spoken. Written with `update_todo`, never
`set_todo_tags`, which files a user CORRECTION into the label feedback.
**Offline, on the phone:** the Mac serves the classifier's table at
`GET /tags/rules` (keywords, never-infer set, the real palette, and the user's
own vocabulary labels) and `TagClassifier.swift` scores against it, so a task
typed with the Mac away is tagged on the spot instead of landing untagged for
good — the Mac never re-tags a task it did not create. The table is served
rather than shipped: a second keyword list in a second language drifts, and
`personal_labels` ("Haxaga" is a course) cannot be compiled into an app at
all. The phone's answer is a **preview** — the queued create body still says
what the user said, so the Mac classifies it itself on replay and its answer
is the one that lands. `test_sync_bootstrap.py` transcribes the Swift
algorithm back into Python and asserts it agrees with `infer_tag`.
**Behind the keywords, a learned tagger with an embedding** (2026-09-24,
DEVQA Q46): when `suggest_tags` finds nothing and `labels.model_task` is on,
`engine/label/model.tags_for` asks the task model — one-vs-rest logistic
regression on the title's `nomic-embed-text` vector (local ollama), answering
only at or above its TRAIN-chosen threshold (0.625). No vector (ollama down,
slow, or `MACALENDAR_LLM_DISABLED`) → the word-feature model that shipped
before it answers exactly as it did. A tag the user deleted or renamed is
dropped from the model's answer (`_live_tags`). Numbers: label Board 6 in
`engine/label/experiments/RESULTS.md`.
**One labeller for every way a task arrives** (2026-09-30):
`tagging.auto_tags` — the rules, then `tags_for` — is what voice,
`POST /todos` and the store's own `db._infer_tags` all call. Until then only
voice asked the model, so a typed task (every task the phone makes by hand,
and every one it queued offline) got the rules alone.

### Phone calendar: sideways = full-screen schedule; the week's width
**What:** (2026-10-10, Gil) Turned sideways, the Calendar tab is just the
schedule: the tab bar, toolbar, Month/Week/Day switch, countdowns, status strips
and the mic/+ buttons tuck away (an error strip still shows), and one small
button brings them back. The Week view fits all seven days sideways; upright it
shows about three with a swipe for the rest, or all seven — Settings ▸ Calendar
▸ "Week shows". Titles read across in both (stacked cards start below a title
line).
**Where:** iOS `CalendarTabView` (`CalendarFocus`), `ContentView`, `WeekView`
(`daysInView`, judged by the view's own shape), `AppSettings.weekFitsAll`;
`CalendarTitlesUITests` rotates the simulator and checks the layout.
**Where the 3-day week opens** (2026-10-29, Gil: *"when it scrolls all the way
to the left, to like Sunday, you don't really see anything"*): Settings ▸
Calendar ▸ "Week opens on" — **Busiest days** (default: the stretch with the
most events, keeping today in view when today has any, nearest today among
equals), **Start of week** or **End of week**. It applies on opening the week
and on moving to another one; a tap on a day inside the week still brings that
day into view. `CalendarPrefs.weekLanding`, `AppSettings.weekScrollStart`;
`tests/unit/test_ios_week_landing.py` mirrors the rule.

### Events: categories, colours & binder stacking
**You can set it in the event editor, and that teaches the labeller**
(2026-10-10 — Gil: *"when i manually add events make sure the category ml model
runs and tags it accordingly"*). A typed event is labelled the same way a spoken
one is (keyword rules, the learned model behind them on the catch-all), but the
category could not be corrected anywhere, so the model's only real feedback was
five Teach-tab rows. Both editors now have **Category**: "Automatic" (the
labeller decides) or a choice. Only a category the user CHANGES is sent — an
edit is filed as a `correction`, a pick on a new event (`category_explicit`) as
`explicit` in `label_feedback.jsonl`; untouched categories, copies, undo and
offline replays never are. `test_event_category_pick`.

**What:** Every event auto-categorised and coloured — adjacent events never
share a colour, hand-picked colours are never overridden; overlapping events
stack like binders.
**Where:** `assistant/actions/calendar/categories.py`; stacking Mac-side in the
views + iOS `Features/Calendar/EventStacking.swift`. What the user changed
over the built-ins is rows in their calendar file since 2026-11-30 (DEVQA Q99,
`db/categories.py`, a pydantic `CategoryRow` checking every row in and out),
so it reaches the backup like the events it colours. A `categories.json` (the
old store, or a fixture a board points `MACALENDAR_CATEGORIES` at) is taken
in when it appears or changes, exactly once, and never written or moved; a
replica never takes its own in, its rows come from the hub.
**Renaming moves the label** (2026-09-14): renaming is how a manual add gets
fixed — book "meeting", correct it to "gym" — and the category used to keep
describing the typo, and with it the colour. `update_event` reclassifies when
the title changes and the caller passed no `category`. The colour follows only
if it is still the OLD category's colour, i.e. this code wrote it; `_AUTO_COLORS`
alone cannot tell, since it only recognises a colour nothing has touched and so
calls every categorised event hand-picked.
**How:** Deterministic classifier over title/attendees/location with a
per-category palette; `auto_category_and_color` runs inside event INSERTs so
every write path (voice, GUI, API) gets it.
**Behind the keywords, a learned classifier with an embedding** (2026-09-24,
DEVQA Q46): where the keywords fall through to `Personal` and
`labels.model_event` is on, `engine/label/model.category_for` asks the event
model — logistic regression on word + character n-grams plus the title's
`nomic-embed-text` vector, answering at or above its TRAIN-chosen threshold
(0.30); below it the rules' `Personal` stands. No vector → the n-gram model
that shipped before it. A category the user deleted or renamed never comes
back from the model (`_live_category`). `labels.model_first` still lets a
confident model answer win over the keywords.

### Event defaults: default length and chain gap
**What:** How long an event lasts when nobody said its end, and how far apart
chained events sit ("gym at 9, then lunch" — lunch starts the gap after the
gym ends). Both are SETTINGS, globally and per category (DEVQA Q51, Gil
2026-09-25): 60 minutes and 0 to start.
**Where:** the one read is `assistant/event_defaults.py`
(`length_minutes(category)`, `gap_minutes(category)`, `category_of(title)`).
Global values: `events.event_length_minutes` / `events.chain_gap_minutes` in
config.yaml (`EventsConfig`), served and written by `GET/PATCH /config`
(`events` is a patchable section, checked as whole minutes: length 5–1440, gap
0–1440). Per category: optional `default_minutes` / `chain_gap_minutes` on the
entry in categories.json, read and written through `GET/POST /categories`
(a key the body leaves out is kept, `null` clears it back to the global).
`GET /event_defaults?title=` / `?category=` answers the resolved pair for a
client that cannot classify a title itself. Mac: Settings › Events (two spin
boxes) and the category editor's two optional fields (empty = global). iOS:
Settings › Events (two steppers) and the category editor's Timing section.
**How:** each value resolves CATEGORY → GLOBAL → BUILT-IN. The engine's
choke point is `CalendarIntent.fill_defaults` (end = start + the title's
category's length, still capped at 23:59, end == start still read as
missing); the judge's `_is_derived_end` reads the same length so a defaulted
end is never reported as invented. The chain itself is built in
`decompose_validate` by the engine side, which reads `gap_minutes`. The Mac's
New Event dialog and the phone's event editor default the end to start + the
length and follow the start (and, on a new event, the title's category) until
the end is set by hand; the phone caches the values in UserDefaults
(`EventDefaults`) so it works offline.
**Series default end** (DEVQA Q57): the same Events section carries "A
repeating event with no end stops after" — daily/weekly/monthly/yearly counts
(`events.series_end_*`, 14/8/12/10) as four spin boxes on the Mac (ranged from
`SERIES_END_BOUNDS`) and four steppers on iOS (`SeriesEnd`, a commented copy of
those bounds), shared through `GET/PATCH /config`; see Recurring events.

### Sequences — chained asks
**What:** "X followed by Y followed by Z" is tracked as a sequence, not three
unrelated asks (DEVQA Q51, Gil 2026-09-25: *"so if we decide to segment, at
least we know the reason why. Then if we need to fix it … we know what the
relationship is"*). An untimed part starts when the part before it ends and
beats a default hour ("gym at 9, then lunch" is lunch at 10:00, not noon); a
to-do in the chain is chained too, as an event AND a linked to-do ("walk the
dog at 5, then do the laundry" books the walk at 17:00 and files the laundry
as a to-do linked to it).
**Where:** segmentation splits on the sequence words ("followed by", "then",
"after that", "afterwards", "right after") and marks the relationship on each
item (`Item.relation`, kind `sequence`) — `assistant/intent/sequence.py`
(`SEQUENCE_SEAM`, `verb_led_seams`, `closing_seams`), read from
`engine/segmentation/fastseg/fastseg.py`. `assistant/engine/decompose_validate/
chain.py` reads that relation and fills what the speaker left out: a part with
its own clock keeps it and the chain runs on from there; a part naming no day
takes the previous part's day; "right after <named earlier thing>" chains from
THAT item regardless of position.
**How:** the default gap between chained events and the default event length
are the SAME settings the event-defaults feature uses
(`assistant/event_defaults.py`, per category then global then 60 min / 0 gap
to start), so a chained event and a lone one agree.

### List management is thrown out as junk, and says why
**What:** a request to manage LISTS themselves — "open grocery list", "delete
this list", "save the new list", "what lists do I have" — is not sent to the
model at all; it is thrown out at once, with the reason kept so it is visible
rather than silently dropped (DEVQA Q52, Gil 2026-09-25: *"just ignore and
throw out as junk... just mark so we can see why we threw it out"*). NOT
junk: something put ON a list (a to-do), a list named for its contents, or
reading a list's contents (a to-do query) — those still execute normally.
**Where:** one rule, `assistant/intent/junk.py` (`junk_reason`), read by
FastRule's front door (`fastrule/fastrule.py::FastRule.run` — defers with
reason `"junk"` before any parse) and by segmentation's tagger, which tags the
item `other` and carries the reason on `Item.slots["junk"]` for the reply, the
trace and the review to show.
**How:** measured on the 2,699 non-sealed real commands (train pool, count-
correctness not applicable — a junk classification, not a parse): 61 rows are
junk whole (2.3%), 163 more carry a junk part (6.0%).

### Hebrew calendar & observance
**What:** Jewish/Israeli holidays in the views; Shabbat/yom tov/fast windows
computed from the sky (candle lighting → tzeit) at the user's actual location;
the observance check on AI-created one-offs (a FLAG since 2026-09-08, see
below); recurring series skip holy days (meals excepted, fasts inverted,
Shabbat-anchored kept).
**Where:** `assistant/observance.py`, `hebrew_calendar.py`;
`db._skip_for_observance`; engine gate in
`engine/decompose_validate/observance_gate.py` (moved out of the retired
`validate.py` on 2026-09-08, `c3364df`), consumed at
`decompose_validate/stage.py:213-221`; location from
the phone via `/observance/location`; iOS `HebrewDate.swift`,
`DeviceLocation.swift`.
**The one-off gate FLAGS, it no longer refuses** (Gil, 2026-09-08, same
commit): the verdict logic moved across intact — an engine-created one-off
inside Shabbat or yom tov must be leyning, a meal or davening, and on a fast a
meal must not be booked before the fast ends — but a positive verdict now lands
as `flag:observance` on the fix list and an `observance: <reason>` entry in
`item.slots["flags"]`, and the event is still created. The argument is in the
module header: a blocked item is a command that silently did nothing, and the
speaker is better served by the row existing with a note they can act on. The
SERIES rule (`db._skip_for_observance`) is unchanged and still skips.
**How:** `pyluach` + `astral`, sundown-bounded not midnight-bounded. All
gating sits behind `observance.enabled` (config, default on;
`MACALENDAR_OBSERVANCE` env override — the test harness turns it off).
**The per-day switch — "keep engine events off this day"** (DEVQA Q60, Gil
2026-09-26; it generalises Q59's exception days). Every day has one. **On:** an
engine-made one-off on that day is still added, with a note, and a repeating
series skips the day. **Off:** the engine books as on any day. It defaults
**on for Shabbat and yom tov** (Yom Kippur included) and **off for chol hamoed,
fasts and ordinary days**, and any single date can be flipped either way —
allow one yom tov, keep one chol hamoed Tuesday off. On Shabbat / yom tov "on"
is the halachic rule: candle lighting to tzeit, the eve's evening included,
meals / leyning / davening exempt; an allowed Shabbat / yom tov frees its whole
window and turns the fast-meal check off with it. Any other day kept off is
kept off for its whole CALENDAR day, 00:00–24:00, with no meal exemption (the
user chose the date), and the note names it ("you set Tue 29 Sep to keep
engine events off"). A series anchored on Shabbat still skips a weekday the
user kept off; one that starts on such a weekday still skips Shabbat. A meal
on a minor fast before it ends is still flagged by its own check.
`observance.enabled` sits above it all: off = no gating anywhere, whatever the
days say. The polarity lives in one place — `observance.SWITCH_LABEL` and
`observance.DEFAULT_KEPT_OFF`; `day_kind()` / `day_name()` / `kept_off()` /
`holy_kept_off()` / `whole_day_kept_off()` are what the two rules read.
**Store:** `~/.assistant_tools/observance_exceptions.json`
(`MACALENDAR_OBSERVANCE_EXCEPTIONS`), `{"allow": [...], "keep_off": [...]}`;
Q59's `{"dates": [...]}` still reads as `allow`. An override equal to its
day's default is dropped on write.
**Routes:** `GET /observance/days?start=&end=` (≤ 62 days; rows of
`{date, weekday, kind, name, default_kept_off, kept_off, override}`),
`PUT /observance/days` `{"date", "kept_off": true|false|null}` (null = back to
the default; junk is a 400 before any write), `GET /observance/week` (Sunday to
Saturday, widened to the whole of Sukkot — through Shmini Atzeret — or Pesach
when the week touches one), `GET /observance/overrides`. Q59's
`GET/PUT /observance/exceptions` still works, mapped onto `allow`.
**Where to set them:** Mac — Settings › Hebrew Calendar: the "Keep
engine-made events off Shabbat & yom tov" master checkbox
(`observance.enabled`); a folded **This week** box, one row per day ("Tue 29
Sep — Chol hamoed Succos") with a "Keep off" checkbox, a changed day in bold
with "(changed)"; and **Days you changed** (date picker, Keep off / Allow,
Add, Remove), written through `observance.set_day_overrides()` on Save and
only if edited. iPhone — Settings › Hebrew Calendar: the same master toggle
(`PATCH /config`), a **This week** DisclosureGroup of Toggles and a **Days
you changed** list (swipe to put a day back; DatePicker + Keep off / Allow +
Set), each change one `PUT /observance/days`, queued offline, every day named
by the server.

### Each kind of day in its own colour (TASKS 78)
**What:** every Jewish day is tinted, the whole day, by its kind: Shabbat,
chag (yom tov; Yom Kippur too), chol hamoed, a major fast (Tisha B'Av), a minor
fast, a festive day (Chanukah, Purim, Tu BiShvat, Lag BaOmer), an Israeli
national day. Display only: Chanukah, Purim, the fasts and chol hamoed stay
bookable; Shabbat and chag keep the Q60 switch.
**Where:** `observance.display_kind`, `DISPLAY_KINDS`, `DEFAULT_DAY_COLORS`,
`day_colors()`; config `hebrew_calendar.tint_days` and `day_colors`;
`GET /observance/days` rows carry `display_kind` and `color`, and the answer a
`legend`. **On the Mac** (`calendar_ui/day_tint.py`) the month cells, week
columns and day timeline take a faint wash of the day's colour, under the
events and under the Shabbat wash; Settings ▸ Hebrew Calendar has "Colour each
day by its kind" and the legend, whose swatches ARE the colour setting:
click one to pick its colour, "Default colours" to undo; only a colour that
differs from the built-in is saved (`hebrew_calendar.day_colors`). The phone follows in its own PR.

### Shabbat & yom tov lines
**What:** A yellow line on the Day and Week grids, on both apps, at the exact
minute Shabbat or yom tov begins (candle lighting on the eve) and another where
it ends (tzeit on the last day), each with a small label — "Shabbat · 18:41",
"Shabbat ends · 19:36"; a yom tov is called by its name, and consecutive holy
days (Rosh Hashanah into Shabbat) are one window with no line in between. A
very faint yellow wash fills the time between, under the events. iOS's Month
view shows the minute in small yellow type (flame = begins, moon = ends).
Gil, 2026-09-24: *"important because the exact minute is important. mark in
yellow."*
**Where:** `observance.holy_windows` / `holy_windows_payload` /
`place_key`; `GET /observance/windows?start=&end=&israel=` (`server.py`,
beside the other `/observance` routes) and the `holy_windows` block of
`GET /sync/bootstrap`; Mac `calendar_ui/holy_times.py` (used by
`week_view.DayColumn` and `day_view.DayTimeline`); iOS `HolyWindow` in
`Models.swift`, `HolyTimes`/`HolyTint`/`HolyLines` at the bottom of
`WeekView.swift`, cached by `LocalStore.cacheHolyWindows`
(`mc_holy_windows.json`). Switch: `hebrew_calendar.show_shabbat_times`
(default on), shared by Mac Settings → Hebrew Calendar and iOS Settings →
Hebrew Calendar.
**How:** One source of truth — the same `candle_lighting` / `tzeit` the
recurring-series skip (`db._skip_for_observance`) compares against, with the
same settings (`current_settings()`, which follows a reported device
position), so the line and the calendar's refusal are one instant; a test pins
that the minute the line is drawn in still books and the next is refused.
Times travel as ISO 8601 with seconds and an offset, and are drawn to the
SECOND in the observance place's WALL CLOCK — not converted to the viewer's
zone, because events are naive local times and the skip compares an event's
naive start with that wall clock (converting drew Shabbat at noon on a
simulator whose clock was New York while the place was Jerusalem). Labels never make Shabbat look shorter: candle
lighting truncated to the minute, nightfall rounded up. A window whose
boundary cannot be computed (polar latitudes) is left out — no line at a
guessed minute. The Mac GUI reads `observance` directly (as it already reads
`enumerate_holidays`) but through `settings_from_config()`, not the
in-process cache, and re-checks `place_key` on its minute tick, so a phone's
new position moves the Mac's lines too. The phone caches windows with the
`place_key` they were computed for; an answer for a different place replaces
the whole cache, not just the refetched month. **Following the phone:**
`DeviceLocation` now checks on launch AND every return to the foreground
(throttled to one fix per 5 min, kilometre accuracy), and sends when it has
moved 5 km (was 25 km — about a minute of sunset east–west) or changed time
zone; after a send the calendar re-reads the windows. "Sundown follows this
device" stays OFF by default; without it the lines are for the host's
configured place. Tests: `tests/unit/test_holy_windows.py`,
`tests/unit/test_shabbat_lines_view.py` (offscreen render, pixel at the minute,
`childAt` + `QTest.mouseClick` through the line).

### Recurring events
**What:** daily / weekly / monthly / **yearly** series, or **every N** of them
("every 3 days", "every second tuesday", "fortnightly", "every other month":
`events.recur_every`, 1 for every time). "Every weekday" is Sunday to Thursday
with the Jewish calendar's Israel setting, else Monday to Friday, and the reply
names the days. Anything else ("twice a week") is
rounded and the rounding is announced; "until" excludes its day,
"through"/"including" keep it; weekly series start on the soonest named
weekday, and a weekly series may name **several** weekdays.
**Where:** `db.create_event` + `db._next_date` (`db.py:459-505`) do the series
instancing; the cadence is read by `decompose_validate/resolve.py:450` (`resolve_recurrence`) on
the deep track and by `intent/recurrence.py` on the fast track; the rounding
announcement is `_rule_cadence_round_and_announce`
(`decompose_validate/object_rules.py:253`), whose unsupported-cadence table
is `decompose_validate/text_helpers.py:35-43` (`unsupported_cadence`, `:98`).
**How:** Series instances materialise as rows sharing `series_id`; observance
skipping applies per instance at creation.
**A default end** (DEVQA Q57, 2026-09-26): a series the ENGINE builds with no
end said stops after daily 14 days, weekly 8 weeks, monthly 12 months, yearly
10 years — `events.series_end_*` in config.yaml, served and written by
`GET/PATCH /config`, set in Settings › Events on both apps — and the reply
names the end and says it is the default.
A stated "until/through" always wins; a series made by hand in the app is
untouched (the DB's own horizon still applies there). Read by
`event_defaults.series_default_until`, applied by
`object_rules._rule_series_default_end`; the judge treats a defaulted end as
derived, not invented (`llmjudge/render._is_derived_end`).
**The fourth cadence** (Gil, 2026-09-08; `61f2fe6`): rounding a yearly ask to
monthly is 12× wrong and fires eleven times nobody asked for, so `yearly` is a
real cadence rather than a rounding. `db.py:495-504` steps it from the ANCHOR
month/day, because chaining from the previous instance would turn one leap-day
series into a permanent 28th.
**Several weekdays** (`3fa9bde`, 2026-09-08): `events.recur_days`
(`db.py:110,132`) carries "tuesday,thursday" for a WEEKLY series, so "gym every
tuesday and thursday" steps to the next NAMED day instead of always +7. It is
which days a weekly series lands on, not a fifth cadence. It is filled on the
deep track only — `resolve.py:689` → `stage.py:117,147` → `CalendarIntent.recur_days`
→ `db.py:923`.
**The fast-path yearly bug is fixed** (re-verified 2026-09-26; this section
used to say it was still live as of 2026-09-14). `intent/recurrence.py`'s
pattern list now maps "every year" / "yearly" / "annually" straight to
`"yearly"` with `needs_announcing=False`, so a confident rule parse of "book
the check-up every year" books a yearly series, matching the deep track's
resolver. The reply string is fixed too — `object_rules.py`'s
`_rule_cadence_round_and_announce` now says *"I can only repeat daily,
weekly, monthly or yearly"*, naming the fourth cadence.

**One rounding announcement is still stale.** `text_helpers.py`'s
`_UNSUPPORTED_CADENCE` still lists `every <x>day and <y>day` ("two days a
week") and announces a rounding — but `object_rules.py` already skips that
specific announcement when the committed object's own `recur_days` has more
than one entry (the deep track's `resolve.py` reads every named weekday, so
nothing was actually lost), so the false alarm only fires when a caller
without that check reads the label directly.

### The API server
**What:** The single front door — 154 endpoints as of 2026-09-25 (`python scripts/gen_api_reference.py` regenerates the list and its count); every surface is its client.
**Where:** `assistant/api/server.py` (HTTP only — no parsing/execution);
generated reference `DOCUMENTATION/API_REFERENCE.md`
(`scripts/gen_api_reference.py`).
**How:** Flask with `--reload`; NDJSON streaming for voice; optional API key;
binds Tailscale with `--tailscale`. Colour-coded logs
(`api/log_color.py`, see `DOCUMENTATION/LOGGING.md`).

### Hosted calendar sync
**What:** Optional two-way Google and Outlook sync and read-only ICS
subscriptions — supported, not required; the default posture is fully local
(nothing is contacted until a source is connected). Runs **in the brain** every
`calendar_sync.interval_minutes` (15), so it keeps syncing with the calendar
window closed — until 2026-09-24 it was a QTimer in the Mac window.
**Where:** `assistant/calendar_sync/` — `scheduler.py` (the loop, started by one
line in `create_app`, never under `MACALENDAR_NO_WARMUP`; `sync_now` shared by
the loop and every Sync-now button), `google_sync.py` + `google_client.py` +
`google_oauth.py`, `outlook_sync.py` + `actions/calendar/graph_client.py`,
`ics_subscription.py`, `connect.py` (flows/status/disconnect), `routes.py`;
`calendar_sources` (+ `last_error`, `account`, `sync_token`),
`calendar_sync_deletes`, `events.source/sync_dirty/updated_at`.
**How:** Google pulls incrementally with a `syncToken` (410 → full re-list,
which reconciles upstream deletes) and pushes dirty rows (PATCH, or INSERT for
a mirrored local event) plus its own tombstones; last-write-wins on UTC
`updated_at` vs Google's `updated`, and a remote delete of an event edited
since re-creates it. Each provider pops only ITS tombstones — popping all of
them let Outlook's push silently drop any other provider's deletes. Tokens
(`MACALENDAR_GOOGLE_TOKEN`, `MACALENDAR_MSAL_CACHE`) and the Google client JSON
(`MACALENDAR_GOOGLE_CLIENT_SECRET`) are redirected by `tests/conftest.py`;
`tests/unit/test_calendar_sync.py` mocks every Google call.

### The self-improvement loop
**What:** The AI system improves itself: measure against a 3,000-utterance
ground truth → read failures → predict → change one component → verify —
autonomous, with every score/change/decision recorded and plottable.
**Where:** `DOCUMENTATION/SELF_IMPROVEMENT.md` (the map);
`dataset/` (DATASET.md, HYPOTHESES.md, RESULTS.md, loop_log.csv,
loop_changes.csv); harness `scripts/engine_dataset_compare.py`,
`scripts/field_quality.py`, `scripts/plot_loop.py`; questions in `DEVQA.md`.
**How:** Frozen-clock replays at each row's recorded timestamp; metrics:
count-correctness, item-level P/R/F1, field quality (when-paramount,
similarity titles, classification tags), latency; noise floor and graduation
rules in `DOCUMENTATION/experiments/ITERATION_PROTOCOL.md`. Metrics are
organised BY COMPONENT, not as one flat list — `dataset/METRICS.md` is the map,
and REAL USAGE (`weekly_review`) outranks the rest because it is the only
instrument measuring real speech.
**Two standing constraints on it**, both live as of 2026-09-14:
- **A SEALED 300.** Since 2026-09-07 the stratified 300 in
  `dataset/inputs/test_split.json` is excluded from every run by default; the
  other 2,699 rows are free for mining and training. A `--test` run reports
  aggregates only and never spawns a hypothesis — direction comes from
  training-pool failures alone.
- **Whole-engine cycles RESUMED on 2026-09-20** (Gil, DEVQA Q31) after the
  stage-isolation pause of 2026-09-07; `dataset/loop_log.csv` runs on in era 2
  (run 47 on 2026-09-22). A stage-internal change is still boarded alone on its
  own stage first, then read on the whole chain (CLAUDE.md, "Measuring a change").

### Diagnostics & self-observation logs
**What:** The system writes evidence about itself: `NLU_TRACKING.md` (every
parse with path + source), `SCENARIO_BUG.md` (an LLM-as-judge records cases
where the rule parser and the model disagreed), the hand-written audit
corpus (regression floor), and a routing-confidence calibration checker.
**Where:** appended by the engine/server; `scripts/audit_assistant.py`,
`scripts/calibration.py`. The audit corpus writes
`DOCUMENTATION/ASSISTANT_AUDIT_SUMMARY.md`; it is a **regression floor only**,
not the primary number (that is the verification dataset — see the
self-improvement loop).
**How:** All read-only instruments — they observe the live system, never
steer it.
**The calibration checker is measuring the wrong line** (verified 2026-09-14,
not fixed here). `scripts/calibration.py` hardcodes 0.85 as the routing
threshold in five places (`:3, 93, 99, 102, 112-120`), while the live one is
`RULE_THRESHOLD = 0.80` (`assistant/intent/rule_parser.py:102`, tuned
2026-09-07) with a sub-item bar of 0.60
(`assistant/engine/fastrule/objects.py:46`). So its "at or above 0.85 / below
0.85" split does not name the decision the engine actually makes — anything it
says about where to move the threshold is answering a question nobody asked.

### Published explainer pages
**What:** Public artifact pages (architecture, explorer, internals) whose
quoted constants are build-enforced against the code.
**Where:** `DOCUMENTATION/artifacts/*.html`;
guard `tests/unit/test_artifact_claims.py`;
brief `DOCUMENTATION/ARTIFACT_BUILDER.md`.
**How:** Any drifting number (endpoint counts, thresholds) turns the build
red naming the page. Beside them, one animated page per system that uses a language
model (`engine`, `mactranslate`, `machat`, `macphotos`) and one for four other tabs (`tabs`), each showing the flow and the
architecture at three levels, down to the functions that run; each names the commit it was checked at, and `scripts/system_pages.py` lists
what has changed since.

### Weekly review
**What:** A Wednesday 10:00 report over real usage — flag rate, honest
accuracy (refuses below 3 approvals, drops verdict bursts).
**Where:** `scripts/weekly_review.py`; LaunchAgent;
`WEEKLY_REVIEW.md` output.
**How:** The real-world scoreboard the dataset loop eventually hands off to.


### Learned labellers — event category and task tags
**What:** Two classifiers that label what the assistant writes: a title → one
of thirteen event categories (and its colour), or → a set of task tags. They
**stack behind** the keyword rules rather than replacing them, and ship **off by
default**.
**Where:** `assistant/engine/label/` (`model.py`, `train.py`, `feedback.py`,
`datasets/`, `experiments/`); config `labels.model_event` /
`labels.model_task`; call sites `db.auto_category_and_color` and
`tagging.auto_tags` (voice, `POST /todos`, `db._infer_tags`); on the phone
`Labeller.swift` / `LabelModel.swift` over `GET /labels/model/<kind>`
(`engine/label/export.py`); tests `tests/unit/test_label_learning.py`,
`tests/unit/test_label_export.py`.
**How:** Logistic regression over word 1-2 grams ∪ char_wb 3-5 grams. The rules
answer first and keep their measured 91.7% precision; the model only fills a row
they had no opinion about; below a confidence bar it abstains to the catch-all.
Two tiers — a BASE model identical for every user, built from committed
class-conditional datasets on first use, and a PERSONAL one fitted on top from
that user's own corrections and never leaving the machine. On vocabulary the
training never saw: event category 49.1% vs the rules' 33.0%, task tags 95.7%
exact-set on real data vs 88.6%. Numbers and method:
`engine/label/experiments/RESULTS.md`.
**On the phone, offline** (2026-09-30): each model's n-gram half is served as
data and run by `LabelModel.swift`, stacked behind the phone's ports of the
rules (`TagClassifier`, `CategoryClassifier` over `GET /categories/rules`), so a
task typed, an event made, or the offline reader's provisional rows are
labelled — and events coloured — with the Mac away. It is the Mac with ollama
down (no embedding, the fallback bar), a preview the Mac replaces on replay,
and held to the Mac on every title in the label datasets
(`DOCUMENTATION/SYNC_PROTOCOL.md`).

### Type a command instead of saying it
**What:** On every app, a command can be typed. Phone: a small keyboard badge
on the mic's edge (no extra button in the row) opens a short box with the
keyboard up; Send runs it. Mac: a ⌨ button beside the mic, or ⌘K, pops a box
under it; Enter runs it. 2026-10-01 (Gil: "offer on all app versions an option
type out instead of audio prompt … intuitive … without taking too much space").
**Where:** iOS `VoiceButton.sendTyped` + `TypeCommandSheet`; Mac
`Pipeline.submit_typed` and `_send_transcript` (the spoken road from the words
on), `window._open_type_box`, `toolbar_icons.keyboard_icon`.
**How:** From the words on it is the spoken command's road — the thinking
panel, review, magic words, cancel, the "Typed" step in the trace (`POST
/voice/text`). Away from the Mac a typed command queues like a recording, its
text final (`LocalStore.enqueueTyped`), and the offline reader books what it
can. Tests: `TypeCommandUITests`, `tests/unit/test_typed_commands.py`.

### Switching accounts on the phone
**What:** Account ▸ **Switch user** (right under who you are) opens sign-in
WITHOUT signing out first — Cancel keeps you as you were — and the people who
have used this phone are names to tap, so switching is a tap and a password.
The Mac already had Switch user… on its name chip. 2026-10-01.
**Where:** `UserSession.switchTo` / `recent`, `APIClient.endSession`,
`LoginView(switching:)`, `AccountView`. Test: `SwitchUserUITests` (against a
scratch two-person server).
**How:** The new person signs in first; only then is the old sign-in ended on
the Mac, so a wrong password leaves nothing changed and no stale entry is left
in "Signed-in devices". Remembered names never include a password; a name can
be forgotten from the device (long-press).

### Profile photos
**What:** Anyone can give their account a photo. It replaces the coloured
initial everywhere people are shown: your header, the People list, a person's
page, and the faces on the phone's sign-in screen. Remove it and the initial
comes back. The admin overrides anyone's: Set / Change their photo and
Remove photo on each person's card (Mac) or page (phone). 2026-10-06.
**Where:** `registry.set_avatar` / `clear_avatar` / `avatar_file`; routes
`PUT|DELETE /users/me/avatar`, `PUT|DELETE /admin/users/<id>/avatar`,
`GET /users/<id>/avatar`; Mac
`account_panel.py` (Add photo… / Remove, `photo_bytes`); iOS `AccountView`
(tap your picture: `PhotosPicker`), `PersonAvatar`, `AvatarCache`.
**How:** The client crops the photo square from the middle, shrinks it to
512 px and sends a JPEG. That way the server needs no image library: it only
checks the bytes are a JPEG or PNG of 2 MB or less, and keeps them in the
person's own folder (`users/<uid>/avatar.jpeg`). Removing a person moves the
photo to `legacy/` along with the rest of their data. The registry stamps
`avatar: {type, v}`, and clients fetch `?v=<v>`. A new photo is therefore a
new URL, and the phone keeps each version on disk for good, so faces still
show on the sign-in screen before anyone may ask the Mac. Tests:
`test_users_avatar.py`, `test_account_tab_controls.py` (real clicks).

### Icons beside titles
**What:** An event or a to-do whose title clearly names something gets that
thing's drawing beside it — a dog for "walk my dog", a heart for "date with
Noa", a scroll and a synagogue for "shiur at shul". None, one or two per title
(Settings ▸ Assistant or Settings ▸ Easter egg, either app; one shared value),
off by default (TASKS 51, 2026-10-01). **Which kinds** — animals, sport,
health, food, occasions, travel, home, work, Jewish life — each has its own
switch, shown with its own drawing ("Which kinds…" on the Mac, "Which kinds"
on the phone; `title_emoji.<kind>`, all on unless set off). **The title stays
words** (since 2026-10-01, Gil: *"i dont want emojis, rather custom made
graphics"*): until then an emoji was written INTO the stored title; now nothing
is written, the views draw the icons, so Google never receives a picture,
switching a kind off takes effect on every row at once, and a typed or synced
event gets its icon too.
**Where:** `assistant/engine/label/title_icons.py` (a Component of the Label
stage: `icons(title, count, groups)`, `attach(rows)`); the API serves each
row's `icons` (`GET /events`, `/events/<id>`, `/todos`, `/search`); the Mac
draws them through `view_prefs.title_icons` in the month pill, week and day
blocks, agenda and to-do rows; the phone through `IconTitle` (week, day,
tasks, search). Config `title_emoji.count` (the key predates the drawings);
Mac `settings_dialog` (two combos kept in step), iOS `TitleEmojiPicker`.
Tests `tests/unit/test_title_icons.py`, `test_icons.py`, the settings test in
`test_settings_real_shapes.py`; board `label/experiments/title_emoji_board.py`.
**How:** A word list (~150 words) where every word with two senses carries the
neighbours that CONFIRM the icon's sense or VETO it — "eat a date", "due
date", "book a table", "run errands", "train for the marathon" get none; with
no confirmation it is silent, and there is no model call. One icon once per
title; a title saved with an emoji before 2026-10-01 is read by its words.
**Measured** (count 2, every fired title read, 2026-10-01): 81 of 216 real
titles get one, none in a wrong sense; on the 3,000 real commands (a stress set
full of "update the date", "book a…") and 2,070 generated titles, the wrong
senses found ("the interview date", "bottle bank", "cling film", "meter
reading" …) became vetoes, then a seeded random 150 of the rest read 1 mild
miss ("eye exam", also vetoed). Moving from emoji to icons changed no reading:
the stress set fires on the same 949 of 2,999 titles.

### Jewish features, one switch
**What:** Everything Jewish in the app follows ONE switch, Settings ▸ Hebrew &
Shabbat ▸ "Jewish features", on the PC, the Mac and the phone (Gil, 2026-12-26:
*"anything including animations, shabbat times, macjude etc"*). Off, it is all
gone: Hebrew dates, holidays, day colours, Shabbat times and what is kept off
them, the quiet on Shabbat, the weekly extras, days said by their Jewish name,
MACJude and "Ask Jude", the Jewish icons, animations and greetings, the word
packs, the Prayer and Shabbat Meal categories, the voice and chat answers about
holidays and Shabbat, and the settings of all these. On, each part keeps its own
control. The parts keep their own lines in config.yaml while it is off. The
switch is shared by the phone and the hub; how the calendar is drawn on the phone
stays the phone's own while it is on. A new install starts with it OFF (DEVQA
Q86); a file older than the switch is on when any part of the calendar was.
Hebrew as a LANGUAGE (Translate, a Hebrew title) is not part of it.
**Where:** `config.jewish_in` and `JEWISH_OFF` (what off means, block by block),
`features/settings.jewish_on` (the cheap read everything else asks),
`settings_dialog.py` (`jewish_calendar_cb`, `_jewish_all`, `_jewish_shown`),
`AppSettings.setJewishFeatures` on the phone, `hebrew_calendar.enabled` in
`/config`. Tests: `test_settings_real_shapes.py`
(`test_with_jewish_features_off_nothing_jewish_is_left` and the three before it).

### The phone on its own
**What:** The iPhone app works with NO Mac (Gil, 2026-10-02: *"improve so the
app can work alone if no server connected, with the audio engine features
etc… and so it could potentially be published to the appstore"*; DEVQA Q85).
A fresh install asks: **Use it on this iPhone** or **Connect my Mac**. On the
phone alone, a spoken or typed command is read and DONE there — add, move,
push back, extend, rename, delete, tick off, and "what do I have tomorrow?" —
on any iPhone, deterministic first, Apple's on-device model (iOS 26) taking
only what the rules cannot read. The Mac's rulings come with it (Q25/Q26/Q47/
Q50/Q56/Q57/Q61, the bare-hour convention), and so does its caution: an edit
that cannot name ONE row asks "Which one…?" or says it found nothing. Series,
the icons beside titles, the holidays and Shabbat / yom tov lines are worked
out on the phone; Jude, Teach and Account (which need the Mac) are hidden.
Connecting a Mac later sends everything up through the change queue — which
now folds edits into a never-synced create and drops a create deleted before
it was sent. With a Mac paired nothing changes: the Mac reads, and wins (Q66).
**Where:** `MACalendar-iOS/Engine/` — `LocalEngine.swift` (the reader),
`LocalCommand.swift` (does it, through the normal APIClient writes),
`TitleIcons.swift` + generated `TitleIconsData.swift`
(`scripts/gen_title_icons_swift.py`), `HebrewCalendar.swift` (pyluach's rules
and astral's sun, ported); `LocalStore` (series drawn from one row, queue
compaction); `WelcomeView` in `SetupGuideView.swift`; `FeatureRegistry.needsMac`;
`DELETE /auth/me` and the phone's account deletion; privacy manifests;
`DOCUMENTATION/APP_STORE.md` (what review needs, what is left — mostly Gil's
developer account — a privacy policy draft and review notes).
**How it is held:** `scripts/phone_engine_board.py` — on the FastRule set's
single-ask TRAIN rows (n=4,023): action 93.9%, create title 93.3%, edit target
87.5%, repeat 99.3%; on real speech (HWU-64 outside the sealed 300, n=2,699)
the right action 82.1%; the FastRule TEST half reads action 80.5%, title
46.7% (unseen wordings — reported, never tuned on). Tests:
`test_phone_engine.py` (the rulings), `test_title_icons.py` (the phone draws
what the Mac draws on 4,000+ titles), `test_hebrew_calendar_phone.py` (every
holiday 2024–2030 both schedules, every window over three years to the
minute), `test_users_auth.py` (deleting your own account), and the UI test
`StandaloneUITests` (welcome, then add / ask / delete with no server).

### Drawn icons, no emoji
**What:** No emoji anywhere — the Mac calendar, Jude, the server's tray, the
magic-words helper and the phone draw every picture as a line drawing from
the shared GraphicsLibrary (`../GraphicsLibrary`, 24×24, one stroke, tinted
like text), so the two apps and the Easter egg read as one set (Gil,
2026-10-01). 121 drawings were made for it — animals, sport, food, travel,
home, study, Jewish life, the interface (calendar, hourglass, repeat, users,
record, bell…) and faces for the egg — and live in the library for the next
project. The mic's status, the sidebar's sections, Settings' tiles, occasion
and holiday banners, the event dialog's sync and series badges, Timer's
Work/Personal, Jude's modes and sources, the egg's picker: all drawn.
Typographic marks (✓ ✕ ⌘ ▾ ★ ⚑ ☑) stay text; log lines and notification text,
which cannot draw, lost their emoji instead.
**Where:** `scripts/sync_icons.py` copies the names in
`calendar_ui/icons/LIBRARY.txt` to the Mac (`calendar_ui/icons/*.svg`, drawn by
`calendar_ui/icons.py`: `icon`, `pixmap`, `html` for rich text, `draw_row` for
painted rows, all at 2× for Retina) and the phone (`Assets.xcassets/Icons/`,
template images, drawn by `Ico` / `IconTitle` in `Views/AssistantIcons.swift`).
New drawings are made in the library (`tools/add_icons.py`, judged on
`tools/preview.py`'s 48/24/16 contact sheet), never here. The retired rumps
menu-bar app is in `retired/rumps-menu-bar/`. Tests `tests/unit/test_icons.py`:
every name the code draws exists on both platforms, the Mac and the phone give
each occasion and each kind the same drawing, and no emoji reaches a screen.

### Passive label learning — corrections become training data
**What:** When a person *changes* an assigned category or tag, that correction
is recorded and the personal model is refitted once enough have accumulated.
**Where:** `engine/label/feedback.py`; hooks in `db.update_event` and
`db.set_todo_tags`; `~/.assistant_tools/label_feedback.jsonl`
(`MACALENDAR_LABEL_FEEDBACK`).
**How:** **Only corrections and explicit picks are gold.** A label the system
assigned and nobody objected to is recorded but never trained on — silence is
not agreement, and training on it would teach the model its own output. Refits
trigger on new *gold* rows, not new items. A refit ships only through a
promotion gate: it must not regress on a frozen generic set and must improve on
a time-ordered held-out slice of that user's own corrections, with the incumbent
re-scored on the same rows.

### Offline command queue — see it, edit it, hold it
**What:** A command spoken while the Mac is unreachable shows what the phone
heard, can be corrected before it runs, and is not sent while you are editing it.
**Where:** iOS `LocalStore.swift` (`PendingVoiceCommand`), `APIClient.swift`
(`syncPendingVoice`), `ContentView.swift` (`VoiceQueueView`,
`QueuedCommandEditor`), `VoiceButton.swift`.
**How:** The on-device recogniser's `liveText` is kept as a draft when the
command is queued, so the row is not anonymous. Untouched → the audio is sent
and the Mac transcribes it properly; edited → the *text* is sent, because a
correction beats any re-transcription. `heldForEdit` makes every flush —
reconnect, foregrounding, the poll loop, opening the screen — walk past a row
being edited.
**Runs once, however often it is sent** (2026-09-28). "Walk Jada every day…"
reached the Mac three times in 55 s and booked three identical series: the
phone puts a row back to `.queued` on anything it reads as offline (the app
backgrounded, the network blinking mid-upload) and resends it, while the Mac
is still running the first copy. Each queued command now sends its own id as
`client_id` (`/voice` form field, `/voice/text` JSON key), and
`assistant/api/receipts.py` runs each id once: a resend during the run waits
for it and gets its answer, a later one gets the stored answer (kept an hour,
in memory), a FAILED run frees the id so a real retry still runs. The
vocabulary's learn-from-edit is inside the once too. `test_voice_run_once.py`.
With no id (every phone build before this) `/voice` keys the run on the
recording's sha256 — the same bytes again are the same command resent; that
caught a fourth upload from the installed, older app.
**The same event is never booked twice** (Gil, 2026-09-28: *"reason
duplicates if same event were created"*). The receipt stops the same UPLOAD;
`CreateEventAction` stops the same EVENT however it arrives: before writing,
`CalendarDB.find_duplicate_event` looks for the same title (case and spacing
aside), day, start time and repeat, and if it is there the reply says
"'walk jada' is already on your calendar … — I didn't add it again", no
linked to-do is filed, and "it" points at the existing event. A one-off never
blocks a series; a different time is a different event. Engine-created events
only — a manual add in the event editor is deliberate. `test_duplicate_event.py`.
**Tap a row for the run** (Gil, 2026-09-28). Every row opens
`QueuedCommandDetail`: a finished command shows the same step-by-step
`ThinkingView` a live one does, rebuilt from the answer the phone now keeps
(`PendingVoiceCommand.response`); one still running shows how long it has been
running, ticking; a failed one shows why.


### Other people's calendars sit behind yours

**What.** Events from a read-only link feed (a team calendar) or from someone
who shared theirs draw UNDER your own, translucent and flat, with text chosen
for the colour they really show. Every item from such a calendar, all-day or
timed, is a small chip with its title, not a block on the hours (Gil,
2026-12-15: "a small square with the title showing not tied to hour"): in the
all-day strip on the PC and Mac — three per day in the week, six in the day,
the rest under "+N more", the time in the tooltip — and on the phone one chip per
line (Gil, 2026-12-16) — the whole week in a full-width list under the day
headers, a day's own above its hours, each with its time — three lines showing and
the rest behind "+N more" / "Show less". They no longer stretch the visible hours to 24.
Your own events keep their block; when a day has several all-day ones, the first
made is the block and each further one is a chip on the grid under its name, opened
with one click (Q103), on the phone too. (Gil, 2026-12-13/15/24.)
**One of them can be shown as a normal event** (Gil, 2026-12-24): "Show as a normal
event" on the edit page of a linked calendar's event, off by default, puts that one on
the hours, drawn and reminded like your own (an all-day one stays a chip). It is your
change only and survives every refresh (`events.on_hours`, kept in `feed_edits`).

**Where.** `calendar_ui/feed_events.py` (`behind`, `split_all_day`, `when`,
`muted`, `ink`), `allday_pill.py`, `stack_layout.py`, `day_view.py`,
`week_view.py`; iOS `Features/Calendar/FeedChips.swift`, `WeekView.swift`,
`DayView.swift`.

**How.** `behind` is `shared` OR `source == "ics"`; the stacker sorts by it so
both overlap layouts put these first (bottom). Whether one can be edited is the
database's rule (`_is_externally_locked`); see "A linked calendar's events are
yours to change". Tests: `test_feed_events_views.py`.

### A linked calendar's events are yours to change

**What.** An event from a calendar link (a team calendar) can be edited,
moved or deleted like your own, from the calendar, the phone or by voice. The
change is yours alone: nothing reaches the shared calendar. It survives every
refresh (every 15 minutes); fields you did not touch keep following the feed,
a deleted one stays deleted, and an event the feed drops takes your edit with
it. (Gil, 2026-12-13.)

**Where.** `db/sources.py` (`record_feed_edit`, `_feed_edit`, the overlay in
`upsert_external_event`), `db/events.py` (no lock on `ics`; `update_event` and
`delete_event` record), the `feed_edits` table in `db/schema.py`;
`event_dialog.py`'s banner; iOS `Models.swift` (`isReadOnly` is `can_edit`
only).

**How.** `feed_edits` is keyed by the feed's own id and holds the fields you
changed (JSON) and whether you deleted it. It replicates like any table, so an
edit on the Mac reaches the hub, where the feed is read; it has no UNIQUE so a
push can never fail on a clash, and rows for one event merge oldest first.
Only what the caller changed is recorded, never the colour a rename refills.
Tests: `test_feed_edits.py`.

### Go to what a command made

**What.** At the bottom of the result card, one button per row the command
wrote: "Go to event · Tue 15 Dec" for one, a labelled button each for up to
three, the rest under "N more…". A click opens the event on its day (Day view)
or the to-do in Tasks; a closed calendar is started first (on a Mac its
launcher app, on Linux the window itself). The iPhone's result card has the
same buttons with the same words (2026-12-20): a tap closes the card and lands
on the event's day, or the to-do in Tasks.

**Where.** `engine/__init__.py` (`_go_to_rows` → `go_to` in the response),
`thinking_panel.py` (`_ResultCard._add_go_to`), `thinking_hud.py`
(`_on_open_item`, `_start_calendar`), `single_instance.tell`, `main.py`,
`window.show_item`; the phone: `Models.swift` (`VoiceResponse.goTo`),
`GoTo.swift`, `ThinkingView.swift` (`goToButtons`, `openRow`).

**How.** `go_to` is read back from the calendar, so a deleted row gets no
button; additive, `committed` is untouched. The HUD tells the calendar over
its local socket (`{"do": "show_item", …}`). Tests: `test_linked_reasoning.py`,
`test_result_card_go_to.py`, `test_show_item_message.py`,
`test_go_to_everywhere.py` (the phone's fields and words, the Linux start).

### An event that is also a to-do says why

**What.** When one thing is filed as an event AND a to-do (a chained to-do,
Q51; a repeating one, Q61), the trace gets an "Event and to-do" step giving the
reason for both, and the reply carries `linked` (event id, to-do id, why).

**Where.** `engine/__init__.py` (`_note_linked_todo`, `_why_linked`); the rules
that ask for the companion set `slots["linked_todo_why"]` (`chain.py`,
`kind_router.py`, `segmentation/__init__.py`).

**How.** The to-do is read back before it is claimed.

### Paste any share link

**What.** "Add link" (Mac and phone) accepts a Google embed link, the whole
`<iframe>`, a bare calendar id or an iCal address and subscribes to the
calendar's feed. Public calendars only; the guide says what to do otherwise.

**Where.** `calendar_sync/ics_subscription.py` (`normalize_calendar_link`),
applied in `POST /calendar_sources` and the Mac's dialog; guide in
`calendar_sync/guide.py` and `CALENDAR_SYNC.md`. Tests:
`test_calendar_link_normalize.py`.

## Request protocol

**What it is.** One ollama serves four processes on the Mac and every phone on
the tailnet. This decides two things — *whose words may be spoken in one breath*
and *who gets the model next* — which are the same question, because identity
answers both.

**Where it lives.** `assistant/model_protocol.py`, wired into
`assistant/api/server.py` (verification, the `/devices/*` routes, the pending
flush), `assistant/intent/parser.py` and `llmseg` (the gate), and both clients.

**How it works.**

- **Enrolment.** `POST /devices/enroll` returns a server-generated id and an
  HMAC-SHA256 token over `(source, id)`. Clients enrol once and send both. A
  self-chosen id is only a claim: two devices could collide by accident, and any
  caller could elect to be your phone.
- **Merge or queue.** One device's queued commands coalesce into
  `("a")and("b")` — one person's backlog, one parse. Different devices never
  concatenate. Two iPhones are two people.
- **Unverified means ISOLATED, not refused.** A caller presenting an id it
  cannot prove lands in `ios:untrusted:<hash>` — its own queue. So spoofing buys
  nothing, a revoked device cannot rejoin the stream it owned, and old clients
  that send nothing keep working.
- **Priority.** A live device beats a background board, and a real device beats
  a test. It is a *yield* signal, not a mutex: LIVE tries for 50ms then proceeds
  anyway (a command degrades to slow, never to failed), BACKGROUND blocks and
  releases between every call.
- **The gate is `fcntl.flock`**, chosen because the kernel releases it when the
  holder dies — a crashed board must not wedge the assistant.
- **A failed retry stops batching.** A batch is all-or-nothing, so one
  unparseable command used to bump every row beside it; first attempt coalesces,
  every attempt after runs alone.

**Measured** (2026-09-10): before it existed, a trivial five-token call behind a
running board took 2.0s → 42.5s → 43.9s. With it, live waits 52-74ms while a
board is mid-inference; a killed board frees the gate in 0ms.


### Users, sign-in & sharing
**What:** An admin (Gil) plus other users (DEVQA Q65, 2026-09-28). Each person
has their own calendar, to-dos, vocabulary, command memory, labels and
History; signs in on the Mac and the phone (a device can switch user);
shares their WHOLE calendar + to-dos with chosen people, VIEW or EDIT; sees
shared rows in their own category colour, with the owner's colour as the
card's edge and "Dana · " before the title (Q67). The admin
sees and edits everything, toggles a user into his own view (off by default),
creates users, resets passwords (hashed; a new one shown once, must change
at sign-in), disables, removes (the data moves to `legacy/`, never deleted),
shares his vocabulary with chosen users, sets "require sign-in
everywhere", sets everyone else's password rules (shortest, default 3, and
whether an empty one is allowed — his own follows none), chooses auto sign-out (Off — a sign-in lasts until signed out —
or after N days unused), and signs a person out of every device. All of it
lives in the **Account tab** (last; hideable in Settings › Tabs like any other — the toolbar chip and the phone's Settings › Account reach the same pages): the admin's dashboard (people,
policy, signed-in devices, his own account); for anyone else a minimal page
— password, sharing, display settings, sign out. On the phone each person on
the dashboard opens a page with every control visible (what the admin sees
of them, what he shares with them, password, sign-out, disable). **Shared calendars notify SEPARATELY** (Q67, amended 2026-12-20): what
someone shares with you appears in its own "Shared" section, apart from your
events and to-dos, one switch per surface (Settings › Notifications on the
Mac and phone) — the lock screen card and widgets on by default (a "Shared"
page on the card, a "SHARED" row and "N shared" on the widgets), the day
panel's digest and per-event reminders ("title · Owner") off. A calendar linked by its address counts as shared too (`notify.linked`, 2026-12-21), under its own
name; a signed-in Google or Outlook account is yours. The admin's
view toggles never add to his notifications. A shared event keeps its own
category colour, with the owner's colour as its left edge; overlapping events
stack as a binder whose buried cards step right far enough to read, your own
on top. Shared to-dos are mixed in with a Whose filter (Everyone · Mine · each
person), or grouped into a section per person (the Account setting).
**Where:** `assistant/users/` (context, paths, registry, passwords, sessions,
sharing, routes, local_session, migrate), `scripts/migrate_users.py`;
`assistant/features/account/` (the tab), Mac `calendar_ui/account_panel.py`,
`calendar_ui/users_dialogs.py`, `calendar_ui/merged_db.py`, the toolbar
chip in `window.py`, sign-in in `main.py`; iOS `API/UserSession.swift`,
`Views/UsersViews.swift`, `LocalStore.switchUser`. Plan and phases:
`DOCUMENTATION/USERS_PLAN.md`.
**How:** The user travels as a `ContextVar` (the request-priority pattern),
never through `EngineState`: the API binds the session's user per request,
the Mac window and HUD set a process default, `users.thread` carries it into
worker threads. Every store resolves its path through `users.paths.resolve`
— unchanged when nobody is bound, `users/<uid>/<name>` when someone is.
Other people's row ids are published as `(seq << 32) | id`; a by-id request
runs AS the owner (`sharing.for_request`) so side effects land in their
stores. A voice command only ever touches the speaker's own calendar — a
spoken delete can never reach a shared row. Tests: `test_users_*.py`
(foundation/isolation, auth, sharing, Mac with real clicks, notifications);
every Account-tab control is clicked in `test_account_tab_controls.py`, and
every request the phone's Account screens make is held to a real route and
replayed in `test_account_ios_contract.py`.

### Offline reader on the phone
**What:** When the Mac can't be reached, the phone reads the command itself
with Apple's on-device model (iOS 26, Apple Intelligence) and books what it
can at once — events and to-dos only, provisionally ("Added on this phone…
your Mac will check it"). On reconnect the Mac re-reads the same command and
its reading wins: the phone's placeholders give way to the Mac's rows, and a
different reading is announced. Moves, changes and deletes are never done
offline. (DEVQA Q66, 2026-09-28.) **Phone first** (Q87, 2026-10-09): with
the Mac reachable, the phone still reads and does the command itself and
answers at once — on its own copy only, nothing sent or queued; the Mac
reads the same command in the background, its rows replace the phone's,
and a different reading is announced. A page already open on the phone's copy
saves to the row that replaced it (`LocalStore.became`). Settings ▸ How it runs ▸ "Read on
this phone first" (on). **Read as of when it was said** (Q88): a queued
command carries its `recordedAt` as `said_at`, and the Mac reads "today",
"tomorrow" and "tonight" from that moment (`assistant/clock.py`).
**Where:** `assistant/offline/` (spec, reconcile, log, routes,
`PROTOCOL.md`); iOS `Voice/OfflineReader.swift`, `LocalStore.bookProvisional`,
`APIClient.settle` / `settleWaiting`, the queued-command labels, Settings'
status line.
**How:** The item shape is a compiled `@Generable` struct (`SCHEMA`); what
the model is told is served by the Mac (`GET /offline/reader`, versioned by a
hash of its text) so a fix ships without a reinstall. The resend carries
`offline_reading`; the Mac compares it with what the engine committed
(`committed` in the reply) and answers `same / changed / pending / deferred /
unverified`. Every comparison is logged per user; `GET /offline/agreement`
reads it back. Tests: `test_offline_protocol.py`.
