# STATUS — where we are

**One-screen reference. A fresh conversation reads this first, then CLAUDE.md.**
Keep it current and short; details live in the files it points to. Every number
names its dataset, split, n and metric. _Rewritten 2026-09-26 — the long
narrative it replaced (to 2026-09-20) is in git: `git show 430a1c25:STATUS.md`._

## The system

`assistant.api` is the brain's front door and `assistant/engine/` is the brain
(`assistant/engine/ARCHITECTURE.md` is the map, `DOCUMENTATION/ENGINE.md` the
stage contracts). `Engine.run` tries the **fast track first** — FastRule on the
whole command, no model — and only when it declines runs the deep chain:
ingest → segmentation → decompose_validate → fastrule → llmjudge → commit.
LLMSeg is wired and INERT; the judge makes no model call; the model is called by
`llmjudge/rescue.py` (parsing what FastRule deferred) and the judge's loop-back.

## Users (DEVQA Q65, shipped 2026-09-28)

An admin (`gil`) plus users, each with their own stores under
`~/.assistant_tools/users/<uid>/` (migrated 2026-09-28, backup
`~/.assistant_tools.backup-20260928-151343`). Whole-calendar sharing view/edit,
per-user learning; shared calendars notify in their own section, one switch per surface (Q67, amended 12-20). The
**MACAccount tab** (both platforms, same design) is one card or row per person —
both directions of sharing, and for the admin their account controls — then
Tasks, Sign-in (require sign-in, auto sign-out Off / N days), Devices.
"Require sign-in everywhere" is still OFF — Gil's switch. Map:
`DOCUMENTATION/USERS_PLAN.md`. A demo user (`demo`, sharing view with gil)
exists for trying the MACAccount tab and overlaps — delete it from the MACAccount
tab when done.

**Offline reader (DEVQA Q66, 2026-09-28):** away from the Mac, the phone reads
with Apple's on-device model and books creates provisionally; the Mac re-reads
and wins. Since Q87 (2026-10-09) the phone reads and does every command
FIRST even with the Mac reachable, on its own copy, without waiting; the Mac
checks in the background and its rows replace the phone's.
`assistant/offline/PROTOCOL.md`; agreement at `GET /offline/agreement`.

**Old versions, finished experiments and old board runs left `main` on
2026-12-21** — at the tag `engine-lab-2026-12`; `retired/README.md` is the index
and says how to get one back.

**Engine improvement is PAUSED (Gil, 2026-09-28)** to gather real-usage data
before the next cycle — no engine cycles until he restarts them.

## The finish line (DEVQA Q64, agreed 2026-09-27)

Done when: **real usage** ≈90% fully right with no destructive error in the
last 100 (≥100 reviewed); **real speech held-out** single-ask ≥95% and
multi-ask ≥80% (answer key aligned to the rulings by rule); **sealed 300**
≥85% adjusted, read once to sign off. Latest (2026-09-28, held-out real
speech n=2,099, key v2): single-ask 91.0%, multi-ask 74.2%; sealed 75%
adjusted (09-22); real usage too thin. Generated boards (FastRule,
Board D) are the fast inner loop, not the finish line.

## Where it stands (2026-09-27)

**As production runs it** — Board D `--product` (ingest, then the front door,
then the deep chain: `dbd5c94b` made the board run ingest first, as
`Engine.run` does), FastRule 7,200 set, 1,200 rows per split, seeded, fresh,
current gold (Q55/Q56/Q61/Q62). Before today's harm cycles (`fcd02957`,
old instrument) against `4d070b41`; records in `llmjudge/experiments/runs/`
(`board_d_{train,test}_1200_20260927T*`). TEST is a milestone read (every few
cycles), never a steering signal:

| metric (`dataset/METRICS.md`) | TRAIN before | TRAIN now | TEST before | TEST now |
|---|---|---|---|---|
| headline correct (action + title) | 93.2% (1118) | **95.1%** (1141) | 79.6% (955) | **80.6%** (967) |
| rows fixed / broken | | 26 / 3 | | 12 / **0** |
| count-correct | 92.7% (852/919) | 93.1% (856/919) | 86.2% (755/876) | same |
| objects F1 (P · R) | 96.0% (97.0 · 95.0) | 96.1% (97.4 · 94.9) | 92.2% (95.9 · 88.8) | same |
| title word F1 · exact | 92.5% · 80.1% | 92.9% · 81.6% | 80.0% · 44.5% | same |
| date · start · range right | 96.0 · 100 · 100% | same | 93.6 · 100 · 100% | same |
| cadence · reminder · invented time | 94.2 · 82.5 · 3.3% | same | 97.8 · 97.0 · 3.2% | same |
| harm (wrong rows) | 139 (82) | **101** (59) | 260 (245) | **241** (233) |
| destructive update_event | 21 | 13 | 25 | 18 |
| vague target refused | 81.4% (35/43) | 79.1% (34/43) | 77.1% (27/35) | same |
| rows needing a model call | 19.5% | 20.3% | 21.2% | 21.7% |
| latency p50 / p95 with a model | 4.4s / 10.3s | 4.3s / 10.3s | 4.2s / 11.7s | 4.0s / 11.5s |

Reading: TEST gained about half of what TRAIN did and broke nothing — the
delete-kind and change-kind fixes transfer; the mutation frame (TRAIN-derived
words only since `4d070b41`; its first version leaked TEST words) mostly does
not. The 3 TRAIN breaks are ingest defects the board never saw before it ran
ingest: a trailing ", done" stripped, "my reminder" passing the generic-target
veto once the hedges are gone, and the repaired "set a reminder to X next week"
read as an event.

**TEST milestone 2 (2026-09-27)**, `4d070b41` -> `d8aecf26` (three TRAIN
cycles: the bare-kind veto, the rescue's to-do narrowing, Q63), same gold:

| TEST line | before | after |
|---|---|---|
| Board D headline | 80.6% | **82.1%** (18 fixed / **0 broken**) |
| Board D count-correct · objects F1 | 86.2% · 92.2% | 87.1% · **93.9%** (extra 42 -> 24) |
| Board D harm (wrong rows) | 241 (233) | **221** (215) |
| Board D vague target refused | 77.1% | 80.0% (28/35) |
| Board D title exact · word F1 | 44.5% · 80.0% | 43.9% · 79.8% (**worse**) |
| segmentation exact-row | 83.5% (551/660) | **85.5%** (564/660) |
| relation · dv · chain | | identical |
| FastRule harm | 168 | 165 |
| FastRule non-atomic HALF-EXECUTED | 26 | **38 (worse)** |

The half-executed rise has no TRAIN counterpart (61 -> 61). From aggregates
only: "deferred by accident" fell 8.8 -> 6.7% — no-time multi-ask commands
that used to defer for a missing event date now commit as to-dos, and some of
TEST's phrasings drop an ask. Next: grow TRAIN multi-ask no-time phrasings so
the shape can be fixed from TRAIN (never from the TEST rows).

**TEST milestone 3 — the generalisation check (2026-09-27)**, `d8aecf26` ->
`85b08b76`, six TRAIN cycles (semicolon, compound noun / "i have to", deep
delete/complete frames, "is now at", polite "put X in my calendar", the
second train-only pool). Gil asked for it: *"careful that we are managing to
generalize on patterns and not just finetune to very specific examples."*

| instrument | result |
|---|---|
| Board D TEST (same 1,200 rows) | headline 82.1 -> 82.6% (**6 fixed / 0 broken**); harm 221 -> 209; destructive update_event 18 -> 12; count-correct 87.1 -> 87.9%; objects F1 93.9 -> 94.2% |
| FastRule shape TEST | correct-on-handled 83.7 -> 84.1% |
| segmentation, relation, dv, chain TEST | identical |
| **real speech** (fast_sandbox, 2,699 non-sealed utterances) | **identical** (94.4%, 1,078/1,142 committed) |

Reading: the STRUCTURAL fixes transfer (destructive update_event on TEST 18 ->
12 — the compound-noun and speaker-obligation readings); the TEMPLATE-shaped
ones (the deep delete frame, 6 of its 7 TRAIN fixes one family; the polite
openers; "is now at") show little on TEST and nothing on real speech, whose
utterances do not contain those templates at all. Rows fixed on TRAIN across
the six cycles came from few families each. Rule from here
(memory: generalise-not-templates): a fix needs its trigger in ≥3 TRAIN
families or in real speech, structural readings before word lists, and every
cycle reports rows AND distinct families.

**The fast path alone** — FastRule shape board, FastRule 7,200 set, `04810fae`:

| line | TRAIN (atomic n=4,068) | TEST (atomic n=1,472) |
|---|---|---|
| handled (committed) | 75.2% | 70.5% |
| correct-on-handled | 96.7% | 83.2% |
| harm (wrong commits) | 113 (101) | 176 (174) |
| title word F1 (precision · recall) | 92.1% (91.6 · 96.8), n=2,251 | 78.3% (71.8 · 96.0), n=674 |
| date right | 95.0% (n=1,061) | 93.3% (n=345) |
| explicit time · range · cadence | 99.8% · 100% · 93.1% | 99.5% · 100% · 88.2% |
| invented a time | 0.0% (n=527) | 0.0% (n=137) |

The train/test gap is mostly TITLE PRECISION on unseen phrasings (leaked words:
time residue and unclassified leftovers). The fix is more varied TRAIN
phrasings, never the test rows.

**Real usage** — the only instrument on real speech, and it outranks every
board: last read 2026-09-22 (`DOCUMENTATION/experiments/real_usage/RESULTS.md`,
run 4, 75 reviewed commands). It needs more reviewed usage before it can carry a
claim; nothing since has re-read it.

**SEALED 300 (TEST)** — milestone only, aggregates only: last read 2026-09-22,
count-correct 73% raw / 75% adjusted (`dataset/RESULTS.md`). Never a
hypothesis source.

## What changed this week

Rulings **Q49–Q62** (top of `DEVQA.md`) — sequences (Q51), a role call is an
event + a linked to-do (Q50), list management is junk (Q52), one time reader
(Q53); on 2026-09-26: the 4-hour cap is only for ends the engine made (Q54),
errand verbs (Q55) and the person (Q56) stay in titles, a series with no end
gets a per-cadence default end (Q57), the fast-path fence is retired with
conditions (Q58), and every day has a "keep engine events off" switch (Q59,
Q60). On 2026-09-27: a to-do that repeats is an event series with ONE rolling
linked to-do (Q61, `cf74dec3`), and "buy A and B" is two to-dos (Q62,
`d3facf4c`). All built. On 2026-09-28: users, login and sharing (Q65), the phone's offline
reader (Q66), and overlaps / shared colours / own-only notifications / to-dos
grouped by person (Q67); plus the Account tab on both platforms, the phone's
Settings regrouped and the Mac window cleaned up (FEATURES.md). On 2026-09-29:
the phone's offline reader measured on Apple's model with the guard and dates
in code (Q68, `assistant/offline/experiments/RESULTS.md`), and the server as a
menu-bar app that devices join by QR or Wi-Fi without typing (Q69), model
helpers on other computers and a one-file installer for macOS / Linux / Windows
(Q70; INSTALL.md has the automatic, AI-agent and by-hand paths); then the
installer's detect / ask / tidy-up (Q71), one menu-bar icon, Show hours, an
assistant-off switch and Settings laid out like the phone's (Q72, Show hours
AMENDED to draw only the chosen hours), occasions and extra calendars (Q73)
and days said by name — Hebrew dates, holidays, own occasions, each family a
switch (Q74). Last: a click-everything crash sweep of the Mac app
(`tests/unit/test_gui_crash_sweep.py`), which found and fixed an Account &
Sharing crash after requiring sign-in and the native cursor crash from the
Mac's crash reports. On 2026-09-30 / 10-01 (app side, plus two engine
fixes Gil asked for directly): magic words grew suggest-words with a word bank,
one word one thing, your own emoji / flag / symbol, a loading screen, and the
Mac got them (Q79); Settings groups fold on both apps, starting closed (Q80);
**"now" is the present minute** and **words that name a time** are one table
with personal entries (Q81, Q82) — measured on all 11,700 corpus rows, only
fixes changed, no board line moved; and "call X at 8pm" no longer goes to
tomorrow after 9 AM. On 2026-10-09 → 10-12 (app side): tasks edit in
place and move Today ⇄ General on the phone; a live mic-level meter on both
apps (four styles each, Settings ▸ Voice; Mac default bars, phone default
card); theme, accent and Hebrew-calendar display are per device (Q89);
the Flashcards and Ranker tabs; **Ranker ranks on the phone with no Mac**,
the Mac only syncs (Q90); flashcards carry English beside the Hebrew and a
copy button (Q91); Ranker inputs and study material are gitignored. Numbers per
cycle:
`assistant/engine/fastrule/experiments/RESULTS.md`,
`assistant/engine/llmjudge/experiments/RESULTS.md`, and the commit messages.

**The development run (2026-11-28 → 12-01, the PC as hub; items 60-80 in
`DOCUMENTATION/TASKS.md` ▸ ORDER OF PLAY).** Done: the code map refresh (60),
installer baseline and fast check (61), the device naming itself right (62),
History in Account (63), the data-layer security audit (64: parameterised SQL
by test, a hostile-payload corpus, a cross-user sweep of every route), Sunday
events (65), JSON upload and the "+" (68), iPhone date entry (69), linked
events and to-dos (70), series edits back to / forward from a date (71, Q98),
to-do tags with a second tag and the 40k tagger (72, Q100), logs in English
(76), one "update everything" for all three machines (77), and each kind of
Jewish day in its own colour (78). Also: counter history by day / week /
month, saved plans (named sets of events put on a week or month; Mac, phone,
JSON, and "this week as a plan"), and **Q99 done**: categories, occasions,
the per-day switches and the vocabulary are rows in `calendar.db`, so the
backup carries them. Phone parts of 62-63, 69-72, 77i, 78, counter history and
saved plans install at the phone's next update near the Mac. Open: 73 (tab
playground) and what waits on it (74, 75, 79, 80); 66 and 67 wait on Gil.

## Next

**Waiting on Gil at the PC (2026-12-01):** the phone next to the PC, to install and walk the phone checklist (section P1 of the local dev plan: every phone part merged since 2026-11-28, each with what passing looks like), and for 66
(auto-reinstall) and the pending phone installs; 67 (which device feels slow,
and when); a check of edit / delete on a repeating event (71); and step 6 of
item 4 below (GitHub Support, for the old pull-request refs). Saved plans by
voice waits for engine work (Gil, 2026-12-01).


**Waiting on Gil's Mac (prepped, nothing to write — say the word):**
run from a Claude session ON the Mac (Desktop app, or `claude remote-control`
in the checkout), which can reach the apps; a cloud session cannot.

1. **Update and restart — DONE 2026-10-14.** Pulled to PR #37; the GUI and
   HUD restarted on the new code; the phone app built clean in `xcodebuild`
   (the first compile of PRs #33/#34's Swift) and was installed with
   `xcrun devicectl`. Not yet confirmed running on the phone: it dropped off
   Wi-Fi right after the install. Xcode's "Thread 1: signal SIGKILL" at
   `dyld`/`lldb_image_notifier` is the debugger launch being killed (locked
   phone / slow Wi-Fi attach), not an app crash — open it from the home screen.
2. **Flashcards English — DONE 2026-10-14.** All 2,295 cards in 14 sets have
   `en`; every set re-imported with 0 added / 0 removed, so progress is kept,
   and a fresh `export` reports 0 cards left.
**Gil wants items 3 and 4 run from the next Mac session** (2026-10-30: "add
branch and scrubbing to prompt for when mac Claude session runs"). Both
delete or rewrite things on GitHub, so the session raises them with Gil at
the start, gets one yes, and then runs them through, 3 before 4.

0. **Check the real calendar before restarting on the db split** (PR for
   `db-split`, 2026-10-30). After pulling, run `./.venv/bin/python -m
   assistant.db.verify`: it copies the admin's `calendar.db`, opens the copy
   with the new code and compares every row. "OK" means restart the apps as
   usual; "NOT OK" means keep the old checkout running and report what it
   lists. The original file is only read. **Run 2026-10-31 (OK, 704 rows) and
   2026-11-02 for schema 3** — it said NOT OK only because the `payout_id`
   backfill queued 98 writes in `_sync_log`; the checker now expects outbox
   growth (PR #67), and reads OK.
3. **Old branches — DONE 2026-11-01** (Gil ran the delete; the remote holds
   `main` only). Run the same line again after a batch of merges: `git fetch
   --prune origin && git branch -r --merged origin/dev | grep -v -E
   'origin/(main|dev|HEAD)' | sed 's#origin/##' | xargs git push origin --delete`.
4. **Ranker history scrub — DONE 2026-12-01 from the PC** (Gil: "yes, scrub").
   A copy was saved first (the Mac's Desktop `kingdoms.html`, and
   `~/.assistant_tools` on the PC; same checksum); `git filter-repo` on a full
   mirror rewrote every branch and tag, main's tree unchanged; a fresh clone
   finds the file in no branch or tag. The PC and the Mac's checkouts were moved
   onto the new history (the Mac's one unpushed branch kept as a bundle beside
   the checkout). **Left for Gil:** step 6, asking GitHub Support to purge the
   pull-request refs (#27, #29, #33 still point at old commits). Any older
   clone must not push: re-clone, or reset onto origin/main first.
   The original steps, for the record:
   **Ranker: your real export into the app, out of GitHub's history** (Gil,
   2026-10-12: "my real data … shouldn't be uploaded to GitHub, but you can
   upload it to the phone app"). The repo's test file is invented numbers
   now (`tests/fixtures/ranker/kingdoms_synthetic.html`); the real export
   (`tests/fixtures/ranker/migration_3scrolls.html`) is gone from `main` but
   still in old commits (re-checked 2026-10-29: `fe4caee6`, `df70a869` on
   main's history). In order, stopping at the first step that fails:
   1. Keep a copy FIRST and give it to Ranker: `git show 94c120f3:tests/fixtures/ranker/migration_3scrolls.html
      > ~/Desktop/kingdoms.html`, check it is not empty, drop it on the Mac's
      MACRanker tab; the phone gets it by sync (and keeps it in History).
   2. Nothing else may be writing: no other session mid-push, and no open PR
      still being worked on (merge or close it first).
   3. Rewrite history without it — this changes every commit id:
      `brew install git-filter-repo && git clone --mirror https://github.com/GilCaplan/MACalendar.git /tmp/scrub && cd /tmp/scrub && git filter-repo --invert-paths --path tests/fixtures/ranker/migration_3scrolls.html && git remote add origin https://github.com/GilCaplan/MACalendar.git && git push --force --all origin && git push --force --tags origin`
   4. Verify on a fresh clone: `git log --all --oneline --
      tests/fixtures/ranker/migration_3scrolls.html` prints nothing.
   5. Every other checkout still holds the old history and would push it
      back: re-clone the Mac's checkouts (this one and `../MACalendar-app`),
      and on the PC hub stop the API, `git fetch origin && git reset --hard
      origin/main`, start it again. Cloud sessions clone fresh anyway.
   6. Gil's step: GitHub keeps pull-request refs nobody can overwrite (PRs
      #27, #29, #33 touched the file); ask GitHub Support to purge cached
      views and PR refs for the repo, or the file stays reachable from them.
5. **Open question:** TestFlight — parked by Gil (2026-10-12).

**App side (while the engine is paused):** the 2026-09-30 order of play is
answered (DEVQA Q83) and built on 2026-10-01 — compact density, the Mac's
quick-add tagger, the event fallback bar measured (kept), photos / paths /
loading screen on the Mac, the photo pipeline run on real photos (the anime
look was blackening them), emoji in titles, and "the event now for …". Open:
**38** measured and not shipped: offering `add_occasion` to the model moved
nothing on TRAIN or TEST except +1 harm and +2 destructive to-do updates on
TEST (llmjudge RESULTS.md); its Board D run also found a Q81 regression ("X is
due friday now, update it" became an EVENT update), fixed. Then the offline agreement after
a week (40) and one look at the photo path on a real phone's camera roll.

**Engine, when Gil resumes it:**

1. **Align the real-speech answer key to the rulings, by rule.** The dev
   failures are triaged (2026-09-28, `dataset/inputs/dev_triage_d8b3e81d.json`,
   `dataset/RESULTS.md` TRIAGE): of 93, **47 key out of date** (Q38, Q52,
   questions labelled `set`, Q47), **36 engine**, 10 unanswerable. Re-keyed,
   dev would read single 96.4% / multi 88.0% — unconfirmed until the K rules
   are encoded in `audit_dataset_conventions.py` and the held-out range read.
   Engine priority from it: the 4 mutations from non-destructive commands
   and the vocabulary rewriting "earse".
   **Held-out read under key v2 (2026-09-28, n=2,099, `dataset/RESULTS.md`):
   single-ask 91.0% (target ≥95%), multi-ask 74.2% (target ≥80%) — neither
   met.** Single-ask's gap is the engine's (the key moved it 0.1 pt).
2. **Multi-ask commands on real speech** (event + to-do 29%, two to-dos 60%,
   two events 71%; dev range n=182), fixes mined from the dev range with ≥3
   distinct phrasings each, verdict on the held-out range.
3. **Real usage**: re-read the board once there is new reviewed usage (needs
   Gil's reviews in the HUD / phone) — the reason for the pause.
4. **Sealed 300 (TEST)** milestone read, aggregates only.
5. **Train phrasing growth** for the FastRule title-precision gap (train
   91.6% vs test 71.8%).
6. Small queue in `DOCUMENTATION/TASKS.md` 19–27.

## Standing rulings worth remembering

- The real-speech dataset is DROPPED (the artefacts stay in `dataset/realspeech/`).
- Segmentation and FastRule: implementation fixes yes, structure no (Gil,
  2026-09-12). Standing preference: *"i don't really want to make structural
  changes if i don't have to."*
- The Live Activity card is the day's AGENDA, not a countdown (DEVQA Q23).
- A measurement must be fresh, seeded, watchable, resumable — and read on every
  metric, not the headline (CLAUDE.md).

## Working notes

- The API reloads itself; the calendar GUI and the thinking HUD do not — restart
  them by hand. The phone needs a reinstall.
- `scripts/run_tests.sh` is what CI runs (`pytest tests/`, each Qt file in
  its own process); the integration folder
  talks to the real model when Ollama is up (`tests/integration/conftest.py`).
  `python -m assistant.cli doctor` checks the running stack.
- One model-loading job at a time; never edit files under `assistant/` while a
  board replays them.
- `git status` before assuming HEAD is what is on disk.
