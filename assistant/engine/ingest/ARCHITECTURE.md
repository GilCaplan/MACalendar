# Ingest

**The step between "what Whisper wrote" and "words worth parsing."** Everything
Segmentation sees has been through here.

## What it is FOR (Gil, 2026-09-20)

> *"The idea of ingest is **a.** to fix deterministically bad transcribe
> wording **b.** finetuned list of vocabulary from user to fix."*

Two aims, and keeping them apart is what decides where a fix belongs:

**(a) GENERIC, DETERMINISTIC repair.** Damage that happens to everybody, fixed
the same way for everybody, with no reference to who is speaking: stop
keywords, openers, stutters, filler phrases, trailing hedges,
self-corrections — and the COMMAND FRAMES the routing depends on. "remind me
to" is not personal; every speaker says it, and `_ROUTE_OVERRIDES` matches on
it, so a mangled frame ("rewind me to", "remind mitt to") is misrouted for
everyone. It belongs here.

**(b) THE SPEAKER'S OWN WORDS.** Names, places, shorthand, loanwords — things
English does not know and only this person says. `assistant/stt/vocab.py` and
the aliases learned from their corrections.

**Putting a fix on the wrong shelf is a real bug, not a tidiness question.**
"remind me to" was briefly taught as a per-user alias on the word "rewind" —
and because an alias is exact and unguarded, it then rewrote "rewind the video
to the start" for that user and helped nobody else. Ask which aim a repair
serves before writing it: if every speaker needs it, it is (a).

**Only (a) may be deterministic in the strict sense.** (b) LEARNS — an alias
added today changes tomorrow's answer — so the vocabulary path is
path-dependent by design. Measured on 400 cases: identical across repeats and
across entry order, and differing only with learning on, where all ten changes
were repairs that became correct and none regressed.

Two jobs, and they were in two different places before this folder existed:

```
   audio transcript(s)
          |
          v
   +-------------------+
   |      INGEST       |
   |  coalesce.py      |  several queued recordings -> ONE input
   |  repair.py        |  spoken noise, command frames, vocabulary fixes,
   |                   |  false starts, uncertain words
   |  follow_up.py     |  "it" -> the name of the last thing touched
   +-------------------+
          |
          v      state.text, state.corrections, state.needs_edit
      SEGMENTATION
```

## coalesce.py — concatenation

Commands arriving while a run is in progress are queued (FIFO). Before the next
run starts, queued inputs are coalesced up to a token budget
(`engine.coalesce_max_tokens`) into one input as `("…")and("…")`. The wrapper
keeps each command's logic independent for Segmentation, and is deterministic
to split back. Overflow beyond the budget stays queued and runs sequentially.
The phone's bracket-batched requests feed the same mechanism.

## repair.py — the words

Reads `state.raw_text`, `state.source`, `state.supports_edit`; writes
`state.text`, `state.corrections`, `state.needs_edit`, `state.ignored`, and
`VOCAB` trace steps.

- trailing stop keywords go — except a "done" that is the completion the
  command is about ("mark pay rent as done", "it's done"; 2026-09-24). Aim
  (a), generic. Measured: across 45,620 distinct corpus transcripts the
  exemption changes 322, every one a completion after as / is / it's /
  that's; real speech (4,199 distinct) ends in "done" 0 times. Cross-store
  board (model-free, change rows), TRAIN: right 470/732 → 485/732 (64.2% →
  66.3%), 0 broken; TEST: 144/380 → 144/380 (the test half carries no
  "as done" shape).
- spoken noise comes off, once, for both tracks (`intent/cleanup.py::
  strip_spoken_noise`, aim (a)): openers, stutters, fillers, trailing hedges
  and interjections, self-corrections
- the COMMAND FRAMES and misspelled command words are put back
  (`repair_command_frames`: `_FRAME_REPAIRS`, `_WORD_REPAIRS`, aim (a))
- false starts are declared trivial — **and never remembered**, because
  recording one teaches the model that junk is normal. A stop word or false
  start alone is caught even earlier, by `is_ignorable`, which `Engine.run`
  calls before taking the run lock
- the personal vocabulary repairs what it is confident about (aim (b)).
  Words that already spell one of its phrases are left whole: "Tel Aviv",
  itself an entry, came back "Tal Aviva" when an alias took "Tel" and a
  sound-alike took "Aviv" (2026-10-31). A shared list, which runs after the
  speaker's, leaves the speaker's settled words alone too (`correct(keep=)`)
- what it is **not** confident about is surfaced: as `needs_edit` when the
  client can show an editor and the setting asks for one, as advisory
  `uncertain_words` otherwise

## follow_up.py — what "it" is (2026-12-26)

"Make it 5", "sorry, I meant wednesday", "it's at the clinic", "mark it as done"
and "delete it" within ten minutes of the last thing touched are rewritten with
its name, in the form the later stages already read ("move eye test to 5"). The
exact row goes to the actions as `context.meant`, so a second entry of that name
is never the one changed. A sentence it does not know keeps its "it", and
validate says what is out of reach instead of filing it as a new to-do. With
nothing touched lately no sentence changes, so no board row does.

"Them" and "both" are every row the last command touched (`context.group`), "same
time on thursday" is the event again on that day, "also eggs" goes on with an add
and "and tuesday?" with a question. "Delete eye test and yoga" becomes two requests
only when both names are on the calendar or a list and the whole is not.

The vocabulary is hand-curated and lives outside the repo in
`~/.assistant_tools/`. Writing junk into it quietly degrades the assistant, so
any script exercising this stage must set `MACALENDAR_VOCAB` to a scratch path.

## Status

No dataset folder and no board of its own inside this folder. The fixes below
were each counted over the clean corpora and boards that live elsewhere
(`scripts/vocab_repair_bench.py` for the vocabulary, `scripts/cross_store_board.py`
for the misspelled command words, the FastRule and segmentation sets for the
negative surface).

## Cycle 37 — disfluent speech (2026-09-22)

Three shapes from Gil's own commands that the spoken-noise passes
(`intent/cleanup.py`, aim (a): generic, no vocabulary) did not know, and one
bug they exposed:

- **A trailing interjection**, said to nobody after the command: *"…at 6.30.
  excuse me. excuse me."*, *"…, meeting, excuse me."* Both became part of the
  title. `_TRAILING_INTERJECTION` peels them off the end, each one after
  punctuation, so "I'm sorry" inside a command and a title that merely ends in
  one of the words are left alone. "thank you"/"thanks" are deliberately not
  in the list: they are stop keywords the speaker configures, and *"remind me
  to say thank you"* is a command.
- **Hold-on chatter**: *"…at 11 o'clock, in one second, one moment, one
  moment, bear with me, i want…"* was cut into three asks by the commas it
  left. The filler list knows the phrases now, and the pass matches with a
  LOOKBEHIND instead of consuming the separator — a pattern that ate the comma
  before each match took the comma the previous filler needed and left one
  behind.
- **A one-word swap**: *"with pelic sorry, i mean edo"*. The clause rule
  wants a clause to survive after the marker and rightly refuses a single
  word; `_WORD_SWAP_CORRECTION` reads the narrower shape first.
- **The bug**: the filler pass ate ", i mean," before `_SELF_CORRECTION` could
  see it, so the rule's own docstring example — *"buy milk, I mean, buy
  bread"* — produced *"buy milk buy bread"*, two items where one was meant.
  "i mean" is a filler only without a comma before it now.

Every rewrite counted first over the clean corpora (2,699 real utterances
minus the sealed 300, 4,800 FastRule train rows, 1,592 segmentation rows):
**0 of 9,091 outputs changed** — these shapes exist only in real speech. The
explorer's ingest walkthrough is regenerated (`scripts.gen_ingest_demo
--write`) and its claims test names the two new passes.

## "Note to self" (2026-09-24)

Aim (a), generic: a leading "note to self, X" is "remind me to X"
(`repair._FRAME_REPAIRS`). Said as a lead-in with a comma, segmentation used to
cut it into an item of its own that nothing could read. Only at the START of the
command and only before an ask, so "send a note to self" and "a note to self is
useful" are untouched (`tests/unit/test_ingest_frames.py`).

## "The event now for …" (2026-10-01)

Aim (a), generic: "Add event now for walking my dog" heard as "The event now
for …" filed a to-do (Gil's real speech, 2026-09-30). It is put back as "add an
event now for …" — but only at the START, and only when a time word (now, right
now, today, tonight, tomorrow) is followed by "for", because an UPDATE also
opens "the event" ("the event tomorrow is now at 6", "the meeting with … has
been changed"). Fires on 0 of 12,900 commands (FastRule 8,700, the pool's
3,000, real speech 1,200), so no board line can move; the positive is the one
real command (`tests/unit/test_now_word.py`). Narrow by design: one real case
is not breadth, so it claims nothing more than that sentence's shape.

## Misspelled command words (2026-09-24)

Aim (a), generic damage: `repair._WORD_REPAIRS` puts back fourteen misspelled
COMMAND words ("updat", "remindar", "shedule", "delet", "cancle",
"apointment" …), every one a non-word, so no real word can be rewritten
(a test holds that against /usr/share/dict/words). Negative surface before
adding: 2 of 3,003 real HWU-64 commands touched ("shedule"), 0 of Gil's 76.
Found by the save step's cross-store board: "updat walk the dog on my list"
CREATED a task called 'updat walk the dog'. On that board (whole engine,
FastRule TRAIN change rows, n=746) wrong creates fell 27 -> 14; the 13 rows
now change nothing, which is honest — "update X on my list" names no change.
