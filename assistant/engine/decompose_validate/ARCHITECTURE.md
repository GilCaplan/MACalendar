# decompose_validate

Stage 3 of the chain. **`X2 = (items, X1)` in, `X3 = (items, X1)` out**, where
the items arrive with `(action, time, tag)` and leave with every field an object
needs.

    segmentation          decides WHICH WORDS belong to which item
    decompose_validate    decides WHAT THOSE WORDS MEAN

That is the whole division of labour, and it is why the two stages are scored on
different things: segmentation on **words**, this stage on **values**. The names
come from ISO-TimeML / TempEval-3, which splits a time expression the same way —
its *extent* (segmentation's board) and its normalized *WREN* against an anchor
(this one).

Combined into one folder (Gil, 2026-09-08) because they are one concern. **The
functions stay separate** — this is a folder, not a merge.

## The two halves

> **decompose RESOLVES. validate CHECKS. Neither one SPLITS.**

Splitting is segmentation's job and asking twice is how items get double-cut.
"walk the dog at 9 and 2:30" is two items *before* this stage sees it; a
recurrence is **not** a split — "every tuesday" is ONE item with a cadence.

> **The code still carries splitters** (checked 2026-09-26): `stage.run` calls
> `decompose.py::run` before the resolver, and it still cuts an event with two
> clock times joined by "and" into two items (`_split_times`, with a
> self-skipping model call for wordier phrasings, `_llm_split_times`) and a
> to-do list via `intent/list_split.py` when every part is an ask
> (`_split_tasks`); it also reads a to-do's quantity and an event's lead-time
> clause into `slots`. The sentence above is the design; those backstops are
> what runs.

**decompose** (`resolve.py`) turns each item's spoken `time` into values. Pure
functions, one item at a time, no transcript scan, no list to index into:

| in | out |
|---|---|
| `resolve_date` | `date` — ISO, floored to today |
| `resolve_clock` | `start_time` — "HH:MM" |
| `resolve_range` | `start_time` + `end_time` |
| `resolve_recurrence` | `recurrence` + `recur_days` + `recurrence_rounded` |
| `resolve_until` | `recur_until` — the series' END |
| `resolve_lead_time` | `reminder_minutes` |
| `resolve_quantity` | `quantity` |

**validate** (`checks.py`) compares the completed items back against `X1`, repairs
what it can prove, and **flags** the rest. 7 fix rules, 5 flag rules.

The repair that is always available: read the item's own words again and let them
win — because an item may arrive with values from the LLM judge, FastRule's partial
parse or a rewritten retry, not just from `resolve.py`. Two guards keep that from
being destructive: where the words name **nothing** the existing value stands
(silence is not evidence), and only fields the words speak to are touched.

A rule **flags** when the disagreement is real but the wrong half is unknowable —
a series whose end precedes its start could have either end mistaken, so guessing
would either book a series nobody asked for or drop one they did.

**Flags, never blocks** (Gil, 2026-09-08). A blocked item is a command that
silently did nothing. A flagged one is committed with a note the speaker can see.

## Before either half: event or to-do (`kind_router.py`, 2026-09-24)

The kind is settled FIRST, because both halves and FastRule read it. `decompose`
branches on it: an event is time-split, a to-do is list-split and gets its
quantity read. The converter then narrows the create action by it. Gil
(DEVQA Q47): *"basic rules, otherwise model"*.

    rule fired?   fastseg.tag_path names the reader that decided the kind
                  (stated_clock, encounter, task_frame, lexicon_event, …),
                  plus the rulings' own regexes on the catch-all path
                  -> its answer stands
    otherwise     path == "default": `_kind_of` fell through to its catch-all
                  `event` and nothing moved it
                  -> models/kind_router.joblib decides (logistic regression
                     over the words' shape + the tagger's verdict; sklearn,
                     lazily loaded, no model server)

"No rule fired" is a CODE PATH, not a confidence, so the model can never
overturn a reading any rule gave, and therefore never a ruling. A missing
artefact, or `engine.kind_router: false`, leaves the tagger's answer standing.
The front door (`fastrule/fast_track.py`) does not pass through here. It
commits only when the rule parser is confident, which is a rule firing.

Fitted and measured by `experiments/kind_router_board.py --fit`, on TRAIN
halves only. The numbers are in `experiments/RESULTS.md`. Label category is
not a feature: it added −0.2 to +0.4 pt beyond shape on 6,844 TEST items,
from the same results file.

## Why every resolver takes ONE item's own time

The stage this replaces read the **whole transcript**, produced a flat list of
dates, and pinned them to events by index (`ev_idx`, `n_events`,
`orig_event_dates`). That is a bug class, not a bug: `relative_dates` returns two
dates for three events on *"add gym on tuesday … and add yoga on tuesday … and
add my conference on the 20th of November"* — because the bare-ordinal branch
correctly refuses to claim a month-named ordinal — and the conference lands in
September. It caused `a987aba`.

Segmentation already decided which words belong to which item. So a resolver
takes one item's time and nothing else, there is no list to index into, and
**"which event does this date belong to" is never asked.** That is the fix; the
rest of `resolve.py` is doing the arithmetic carefully.

## The conventions, and who decided them

Each of these is a choice rather than a fact, so it is written once and applied
everywhere instead of being guessed per sentence.

| convention | rule |
|---|---|
| **the date floor** | no day named ⇒ **today** — unless the stated clock has already gone by at the moment of speaking, then **tomorrow** (Gil, 2026-09-22, DEVQA Q42: *"if 5pm passed then we are referring to tomorrow"*; `_rule_passed_clock_means_tomorrow`, and the fast path's SPEC floor applies the same rule so the tracks agree). A NAMED day is never touched by this — that is the past-date bump. The clock is never invented. **"now" never rolls** — its minute has "passed" a second after it is read (Q81). The fast path's ENCOUNTER default ("call mom at 8pm", no day) applies the same test to the STATED time; until 2026-10-01 it compared the clock with its own 9 AM default, so after 9 every stated time went to tomorrow. |
| **words that name a time** | now = the present minute, midnight 00:00, noon 12:00; at sunrise / sunset / candle lighting / nightfall = that day's, at the configured place; plus the person's own, fixed (`lunch break = 13:30`) or bound one way to a key (`mincha = sunset-20`) — DEVQA Q81/Q82, one table, `intent/time_words.py`. A computed or personal word needs "at"/"around"/"about"/"by" before it. This stage's net (`_rule_now_means_now`, the name kept) moves an object left at the 00:00 default to the word's time; FastRule's reader and segmentation's time refs read the same table. |
| **bare hour** | 1–8 is PM. "gym at 5" is not 5am. **7 and 8 are ASKED about** when the client can render a prompt (Gil, 2026-09-20, DEVQA Q28) — they used to be the boundary that needed an evening word, which is how this stage came to read "at 7" as 07:00 while the front door read 19:00 for the same sentence. With no one to ask, PM is the answer on BOTH tracks and the reply says so. A morning word still wins, and "8 o'clock" is left AM (both tracks agree and the gold does too). |
| **compact clocks** | "910am", "230PM" are 09:10 and 14:30 anywhere; a bare "830" / "1040" is a clock only after a clock preposition (at, for, from, until, by, around) AND before the end, punctuation or a time/command word — "for 200 people" stays a count. Inside a range ("from 1030 to 1130") the compact form counts like any bare number there. Both tracks carry the same two patterns (`_COMPACT_AP`, `_COMPACT_BARE`; `rule_parser._COMPACT_*_RE`). Real usage, 2026-09-22 (cycle 35): six of the real-usage board's eight remaining generic-title failures had lost a stated time to one of these. Zero fires over the clean corpora (3,000 real minus the sealed 300, FastRule 4,800 train, segmentation 1,592). |
| **the dotted meridiem** | "a.m." / "p.m." end in a period, and a `\b` after one needs a word character next — so `\ba\.m\.\b` matched "a.m. tomorrow" and missed "for 5 p.m." at the end of a sentence. Every meridiem pattern in this stage ends in `(?!\w)` now; 26 of the 3,000 real utterances carry a sentence-final dotted meridiem the old boundary never matched. Shacharit counts as a morning word, mincha and maariv as evening. |
| **a meal's own hour** | no clock stated ⇒ breakfast **09:00**, lunch and brunch **13:00**, dinner and supper **19:00** (Gil, 2026-09-20, DEVQA Q32). A stated clock wins; an explicit "all day" keeps its block. Matched on the TITLE at a word boundary, so "lunchbox" is not lunch. The general untimed event — a dated "book the dentist" — is **09:00 on both tracks** (Gil, 2026-09-20, DEVQA Q36); all-day is what the speaker ASKS for, not what we fall back to. |
| **until / through** | "until" EXCLUDES the day it names; "through" and "including" keep it (CLAUDE.md). |
| **one thing over several days** | "visiting from January 18 to 21": first day, daily, last day, all day when no hour is said. Whoever built the event: the model has no field for a last day (2026-12-25). `_rule_days_joined`, before the default end |
| **a series with no stated end** | DEVQA Q57 (2026-09-26) rules a default end — daily 2 weeks, weekly 8 weeks, monthly 12 months, yearly 10 years, each a setting; a stated end always wins. **Built 2026-09-26**: `object_rules._rule_series_default_end` fills an empty `recur_until` from `event_defaults.series_default_until` and marks `series_end_defaulted`, which the reply announces. |
| **a sequence's untimed part** | starts when the part before it ends, plus the gap, and lasts its own stated duration, else the default length (DEVQA Q51, `chain.py`). Gap 0 and length 60 min to start, both settings and per category (`assistant/event_defaults.py`). A stated clock always wins, and the chain continues from it. |
| **a series' first instance** | the **soonest** weekday the sentence names — not the first one said. An explicit "starting X" outranks the cadence but must still land on a day the cadence names. |
| **recurrence** | `daily` / `weekly` / `monthly` / `yearly`; anything else is rounded and the rounding is **announced in the reply**, never done quietly. |
| **parts of day** | windows, ruled 2026-09-08: morning 09:00–12:00 · afternoon 12:00–17:00 · late afternoon 17:00–19:00 · evening & tonight 19:00–22:00 · night 21:00–23:00 · lunchtime 12:00–13:00. **A stated clock always wins** — "this evening at 8pm" is 20:00, and then no window end applies. "early evening" and "first thing in the morning" still have no ruling: the former would land inside late afternoon, the latter implies earlier than 09:00 by an unstated amount. |
| **recurrence, the fourth cadence** | `yearly` is representable (Gil, 2026-09-08) rather than rounded. Rounding it to monthly is 12× wrong and fires eleven times nobody asked for — the one cadence rounding could not honestly cover. |
| **"next week"** | too vague to resolve — context-dependent, so it is left unresolved (Gil). |
| **a duration is not a count** | "extend the blood test by 30 minutes" has no quantity. |
| **`reminder_minutes` is about THIS item** | "an hour before **sales call**" measures from a different event; it is a relation, not a lead time. |

## Datasets and boards

    datasets/normalization.py      the gold's CLOSED LOOKUP TABLE — 248 fillers, by hand
    datasets/generate.py           composes gold items from segmentation's own templates
    datasets/banks/grown_*.json    THIS stage's own families and filler pools
    datasets/generated.jsonl       2,884 rows / 3,797 items / 320 families / 16 anchors
    eval_metrics/score.py          the boards + a 12-check self-test
    eval_metrics/run_board.py      --split train (default, full detail) | test (aggregates)
    eval_metrics/end_to_end.py     board H, segmentation → this stage (below)
    experiments/kind_router_board.py   the kind router, fitted and scored on TRAIN halves
    datasets/chain/chain.jsonl     Q51's chain: 3,580 rows, resolved per item (README there)
    experiments/chain_board.py     segmentation + this stage's text pass on it, frozen clock

**The chain set (2026-09-25, DEVQA Q51)** is generated with segmentation's
sequence set (`segmentation/datasets/sequence/generate.py`, one generator, same
rows and split) and gives every item its kind, date, start, end and
`linked_todo` by construction against a fixed anchor, Wed 2026-09-09 06:00.
`chain_board.py` scores the STAGE's own values per item (unmatched = wrong),
with a chained-only slice, a per-role table, an "as built" line (the object
layer's meal-hour/09:00 and one-hour completion applied, so "left for the
object" and "wrong" separate), and damaged / decoy / rollover slices beside the
headline. Baseline at the worktree that built it (no chaining yet): chained
items with all five fields right 0.0% (0/3,153 TRAIN items); start 0.1%.
`chain.py` has since shipped; no post-chaining reading of this board is logged
in `experiments/RESULTS.md` yet.

### Size TIERS — base / 10k / 40k (2026-10-02)

Gil, 2026-10-01: *"they should be at least 40k with enough variation in the
data … you can have different level of the same dataset as well, sometimes can
let user choose."* Both sets this stage scores have tiers. **`base` is the
committed file, byte-identical and the default**; a larger tier is a SUPERSET
(the base lines verbatim, then new rows) in a gitignored `tiers/` folder,
rebuilt deterministically by the generator or on demand by the board.

| set | tier | rows | distinct texts | families | TRAIN rows / fam | TEST rows / fam | items |
|---|---|---:|---:|---:|---:|---:|---:|
| `datasets/generated.jsonl` | base | 2,884 | 2,806 (2,884 text·anchor) | 320 | 2,004 / 298 | 880 / 22 | 3,797 |
| | 10k | 10,934 | 10,856 | 1,659 | 7,404 / 1,117 | 3,530 / 542 | 21,657 |
| | 40k | 41,229 | 41,151 | 1,659 | 27,679 / 1,117 | 13,550 / 542 | 89,169 |
| `datasets/chain/chain.jsonl` | base | 3,580 | 3,580 | 154 | 2,886 / 124 | 694 / 30 | — |
| | 10k | 10,886 | 10,886 | 1,340 | 8,732 / 1,073 | 2,154 / 267 | — |
| | 40k | 41,192 | 41,192 | 1,340 | 32,998 / 1,073 | 8,194 / 267 | — |

(Texts repeat only inside the committed base, where one text under two anchors
is two rows on purpose; no tier row repeats any text. The chain tiers are the
same rows as segmentation's sequence tiers — one generator — described in
`segmentation/ARCHITECTURE.md` §4b.)

    ./.venv/bin/python -m assistant.engine.decompose_validate.datasets.generate --tier 10k   # or 40k
    ./.venv/bin/python -m assistant.engine.decompose_validate.eval_metrics.run_board --tier 10k
    ./.venv/bin/python -m assistant.engine.decompose_validate.experiments.chain_board --tier 40k

**How to choose.** `base` for any comparison with a number already in this
file; `10k` as the working size for a stage board; `40k` when a claim needs n
and diversity behind it. TEST stays aggregates only at every tier.

**What the new `generated` rows are.** The committed file is not what
`generate.py` writes today (FastRule's bank grew 48 families; 183 rows' gold
differs from a regeneration), so the tiers start from it verbatim and grow only
where the gold can be computed exactly as the base's was — this generator's
own `_gold_item` over segmentation's `derive`, normalised by
`normalization.py`:

* 273 base families whose every committed row a regeneration reproduces
  exactly (text, anchor and gold) — more renders each, over all 16
  `GROWN_ANCHORS`; the 44 that do not reproduce are not grown, and are listed by
  `generate.py --tier 40k --report`.
* FastRule's 48 newer complex families (none `force_split: "test"`) — ORIGINAL
  bank families by this generator's rule, so TRAIN.
* 1,291 of segmentation's tier families (`segmentation/datasets/tiers.py`): 29
  hand-written templates and the COMPOSED 2–4-ask families — shared so the two
  stages agree by construction about item boundaries. They are GROWN families:
  split 60/40 by nuance with this generator's `stratified_split`, over the tier
  families alone.

A filler `normalization.py` cannot resolve still drops the row (never guessed);
dates and times come only from the closed banks; subject words widen with
segmentation's `datasets/banks/tier_fillers.json`. 40k tier by asks:
1 · 6,738 / 2 · 23,805 / 3 · 7,923 / 4 · 2,763.

### The split — train 2,004 / test 880

Per `engine/TRAIN_TEST_SPLIT_CONVENTION.md`, and the reason it had to be built by
GROWTH rather than division is worth keeping:

> The original 268 families were tuned against until the board read 100%. A test
> set carved out of them measures memorisation, not generalisation. The only
> honest sealed half is made of material the code has never seen.

|  | rows | families | source |
|---|---:|---:|---|
| train | 2,004 | 298 | the 268 original (train **by construction**) + 30 grown |
| test | 880 | 22 | grown only — never mined, never printed |

(2026-09-16 added the `period_clock` families: 80 train rows / 2 families,
40 test rows / 1 family, on top of the 1,924 / 840 first carved.)

Family-disjoint and **asserted, not assumed**: `build()` raises if a family
appears on both sides, and raises if an original family ever reaches test.
Stratified by nuance over a stable hash so no construction class lands entirely on
one side — all 11 grown buckets have families in both.

`run_board` defaults to `--split train`. `--split test` prints aggregates only,
and there is deliberately **no flag that unlocks test row detail** — the safe path
is the default path.

Two filler banks, for a load-bearing reason: the grown pools live here rather than
in `fastrule/datasets/banks/`, because editing that file would reshuffle
FastRule's own 7,200-row split, and widening a pool the original families draw
from would change which filler each existing row picks.

The 16 anchors are chosen for the arithmetic they break — a leap day, a year end
and start, a 31st, two month ends, and the five weekdays the original five never
covered (they are Tue/Sun/Wed/Sun/Thu, so no Monday, Friday or Saturday anchor
existed at all).

### Where the growth came from — mined, not invented

11,932 corpus texts (the sealed 300 excluded, and the exclusion asserted
non-empty before mining) scanned for time expressions and diffed against the gold
table. The dataset grew where real speech actually lives: `"march 5th"` occurs
**147x** and named months were barely tested; `"morning"` / `"evening"` /
`"afternoon"` occur **484 / 335 / 233x** and the gold declines all three.

Every new value is adjudicated from the **written conventions**, never from what
`resolve.py` returns. Two entries stopped being `AMBIGUOUS` by *derivation*:
`the end of the month` (CLAUDE.md already rules that "the end of September" names
the final day) and the four bare ranges (the bare-hour convention fixes the start,
`end_before_start` then forces the end — "from 6 to 8" cannot be 18:00–08:00).

**The gold and the code are deliberately different implementations.**
`normalization.py` is a closed table; `resolve.py` is a general parser. Copying
the table would make the two move together and the board would measure nothing.
Nothing in `assistant/engine/` is consulted for a gold VALUE.

Rows come from **segmentation's own template derivation**, so the two stages
agree BY CONSTRUCTION about where an item's boundaries are — a
decompose_validate score can never be quietly measuring a segmentation
disagreement.

The original 5 anchors were chosen to make hard cases **reachable rather than
hoped for**:
a mid-month Tuesday, a Sunday past the 15th (so "the 15th" must roll a month),
a month end, December (so it must roll the year), and a short February.

### The boards

Nine, because a single figure hides WHICH WAY a run fails and the ways cost
differently.

| | board | what it answers |
|---|---|---|
| **A** | VALUES | did the words become the right value — per field, and all-fields-exact |
| **B** | TRACEABILITY | a value no words support is an **INVENTION** · must be 0 |
| **B2** | ABSTENTION | of items whose gold named a value, did we commit one — catches the degenerate resolver that declines everything and so scores 0 inventions |
| **C** | HONOURED | every time phrase in the text reached some item's value · must be 0 lost |
| **D** | CONTRADICTIONS | impossible on their own terms — **needs no gold**, so it runs on real traffic |
| **D2** | HARM | wrong fields weighted by cost. `recurrence` is worst: the only failure that REPEATS ITSELF |
| **E** | COST | model calls and seconds per row |
| **F** | COMPOSITION | what the number was computed OVER — by anchor, by trap |
| **G** | FIXES | validate's repairs: improved / **BROKE** / still wrong. Never summed |

**A's denominator counts a field when EITHER side names it**, so an invented
value is a miss. B2's counts only gold. When the two disagree — `45/48` against
`45/45` — the gap *is* the information: three values were invented.

**G never sums improved and BROKE.** A repair that damages a correct item is not
paid for by one that helps elsewhere; that is the over/under-split precedent from
segmentation.

### validate's dataset — injected defects

`datasets/perturb.py`. Validate cannot be scored on "text → values"; that is
decompose's board. Its question is **"(a broken item, the transcript) → repaired,
or flagged"**, which the existing gold gives once a defect is injected. 11 defect
classes, from the settled check table rather than invented.

**A third of items are left alone.** Those controls are the only rows that can see
the failure that actually matters — a rule that rewrites what was already right —
and without them a rule that overwrites everything scores perfectly.

One class is deliberately excluded: shifting a date that came from the **floor**.
The words then name no day at all, so there is nothing to repair from, and scoring
it as a failure would push validate toward guessing. That is a test of
clairvoyance, not of validation.

### Where it stands — 2026-09-16

**Gold-fed items**, so a segmentation slip is never charged here.

The stage has two jobs, so it is measured two ways. **Clean** runs validate over
decompose's own output and asks *does it damage correct work?* **Perturbed**
injects defects and asks *does it repair?*

Grown a `period_clock` family this cycle (period-separated clock times,
"11.15am" / bare "14.30") after a real live-usage row split "11.15 AM" into
"11" + "15 AM" and read the clock as 15:00 — traced and fixed in `fastseg.py`
and `resolve.py`, then this family added so it stays fixed. 100.0% (80/80
train, 40/40 sealed test) on its own.

| | train (2,004 / 298 fam) | **sealed test (880 / 22 fam)** |
|---|---|---|
| all fields exact — clean | **100.0%** (2003/2004) | **98.8%** (873/880) |
| perturbed, WITHOUT validate | — | — |
| date · start_time (clean) | 100% · 99.9% | 99.5% · 99.9% |
| end_time · recurrence · quantity · reminder | 100% each | **100% each** |
| inventions · lost · contradictions | 0 · 0 · 0 | 0 · 0 · 0 |
| board G (perturbed) — improved / **BROKE** | — | 706 / **1** |
| harm / matched item | 0.002 | 0.019 |
| cost | 0 model calls, 0.000 s/row | same |

The one remaining train failure is `series_bound`, unrelated to this cycle:
"every thursday training session at morning through tonight" resolves
09:00–12:00 in gold ("at morning") but 19:00–22:00 in practice — `window_for`
matches whichever coarse part-of-day word it checks first when TWO appear in
one sentence in different roles (the daily clock vs. the series' own bound),
not by which one is actually in the daily-time clause. Not traced further
this cycle. `--perturb`'s "WITHOUT validate" baseline for train and the
prior table's exact re-run were not re-measured this pass; re-run with
`--perturb` for a fresh baseline before citing that row again.

### Invariance — position PROVEN, title PROBED (2026-09-19)

Gil, 2026-09-18: *"decompose validate is given the whole text, all the
information to create the item. We need to make sure that it's invariant when
it creates the features."* Two axes, and the stage is clean on both:

| axis | instrument | dataset | result |
|---|---|---|---|
| **position** (where the time sits) | `scripts/dv_invariance.py` — the item held byte-identical, only X1 moves | FastRule 7,200 train half, 1,548 groups | **100.0% identical** (1,548/1,548). The 6.3% the cross-stage board charges this boundary is inherited from segmentation |
| **title content** (does the title change the values) | a probe, not yet a board: each train time phrase held fixed, the title swapped | 1,477 distinct time phrases × 115 titles (85 bank + 30 adversarial in 9 trigger classes) = 169,855 pairs | the five time fields moved in **0 undesigned pairs**. Only the three written couplings fired: evening words flip a bare 7/8 (726 pairs), a duration in the action sets the end (2,649), a count is read from the action (7,385) |

Two things the probe showed that the nine boards above **cannot**, and why:
the title banks carry no digit, no duration and two evening words; board B
grounds any digit in the item's own words; and the gold's `resolve_time`
applies the same evening-word rule to `time + text` that `resolve.py` does, so
board A shares the coupling. So (1) `resolve_quantity` reads ANY digit followed
by a word as a count — "chapter 5 review" → 5, "form 1040 prep" → 1040 — and
no board can see it; in the 2,699 mineable real utterances that shape occurs 0
times as an identifier and once as an address, so it is filed, not fixed. And
(2) the resolver handed title words INSIDE the time string (the shape an item
with no separated time produces) loses both clocks when a range is followed by
anything ("between 2 and 4 dentist appointment" → None/None): 7.4% of bank
pairs with the title after the time. On the live deep path segmentation
separates the two, so it does not reach; on the fast path dv receives the
intent's title alone, which names no time.

The leak that DID reach a user was upstream of this stage: FastRule's temporal
reader let a title word beat a stated clock or day in 4 of 9 probe commands.
Fixed 2026-09-19 with this stage's own conventions (a stated clock always wins;
a window is the last resort) — `fastrule/experiments/RESULTS.md` cycle 24.

### H · END TO END — the honest number, and the attribution (2026-09-09)

Every board above is **gold-fed**: items arrive as gold `(text, time)` pairs, which
excludes segmentation error by construction. That is correct for measuring a
resolver — a segmentation slip must not be charged here — but it says nothing about
what a speaker gets. `eval_metrics/end_to_end.py` asks that, and it is much harsher:

    ITEM RECALL       89.6%  (2292/2557 gold items reached the stage)
    spurious items      162
    rows fully right   51.6%  (993/1924)      <- against 99.9% gold-fed

**And then it attributes the blame**, which is what makes the number usable — a raw
end-to-end figure blames the pair and tells you nothing about which half to fix:

    1445 value errors on matched items
       words DIFFER -> upstream       1445  100.0%
       words AGREE  -> THIS stage        0    0.0%

**Zero.** Every value this stage got wrong on real input, it computed correctly
from the words it was handed — the words were not the ones the sentence called for.
Plus two malformed-item counts that need no gold at all: **54 items with two clocks
crammed into one** and **52 whose action ends in a dangling joiner**.

That is the evidence that sent the next work to segmentation rather than here, and
the reason to keep this board: if a change to `resolve.py` ever regresses, the
words-AGREE bucket is where it appears, and it must stay at 0.

**The live path uses this** as of 2026-09-08: `run_objects` (then in
`validate.py`, now `stage.py`) calls the per-item resolver instead of `_rule_relative_date_pin` and eight sibling rules.
The audit regression floor is at **parity — 72% exact / 75% recall, the same 7
failures as the legacy path**, which is what a swap of this size has to show
before it is worth keeping.

**98.1% is the honest end-to-end figure** (words → values). Perturbed reads higher
for a structural reason: there validate restores gold values from the words, while
in clean mode it inherits decompose's 16 residual errors, which it cannot fix —
the resolver is what is wrong there.

Those 16 sit in a construction class **train has no failing instance of** (train is
100%), so the next step is growing train in the date-heavy classes, never looking
at test rows. Test has been read at milestones only, aggregates only.

### The recurring board bug, and its structural fix

**Seven of this stage's defects were the traceability check knowing SOME
spellings of the truth**, never all of them: it had not heard of "twice a week"
(115 correct recurrences reported as invented), wanted a bare `9` from `"09:30"`,
looked for "six" in `"twenty to seven"`, wanted an end time derived from a
duration to appear in words that cannot contain it, treated a series' derived
start as invented, lacked `"night"`, and lacked `"yearly"`.

Its vocabulary is a hand-maintained regex, so it drifts behind the resolver every
time a form is added. **The fix is to derive it from `normalization.py`'s closed
tables** — the GOLD's own words. That keeps the board independent of
`resolve.py`, which is the property that lets it catch bugs at all, while
removing the drift. Not done yet: it is a board refactor rather than a
vocabulary patch. What exists instead is a guard:
`tests/unit/test_decompose_validate_score_vocab.py` fails the moment the gold's
`RECURRENCES` table uses a word the board's hand-kept list lacks.

### The bug no board could have found

`resolve()` ALWAYS returns a date, because of the floor. So `agree_with_words` was
treating **today** as evidence and overwriting any date whose words name no day —
destroying values an LLM or FastRule had supplied. **2,764 scored rows could never
catch it**: the gold applies the same floor, so both sides agreed and every item
scored correct. A unit test caught it in one line.

`resolve()` now reports `date_floored`, and the floor is applied by the rule whose
job that is. It also took board G's BROKE column on the sealed half from 4 to 0 —
those broken items were validate imposing the floored date on items that had
arrived correct.

The lesson generalises: **a board cannot see a defect its gold shares.** Unit tests
and boards fail differently, which is why both exist.

### The saturation this replaced

Before the growth the board read **100% (795/795)** and had stopped being an
instrument: it measured only patterns the generator already emitted. Adding new
constructions dropped it to **80.0%** immediately, which is the whole argument for
growing a dataset rather than polishing against a saturated one. The original
families now read 95.9% rather than 100% — improving the gold made those rows
harder, so part of that 100% was a measure of what the gold declined to ask.

## What the boards caught, and what that cost

**23 defects fixed on this stage so far, and only 14 were in the code** — 6 were
the boards, 2 the gold, 1 the dataset. That ratio is the lesson worth keeping:
read the failing ROWS, because a metric moving sharply against a change is as
likely to be wrong as the change is.

The board bugs all had one shape: **the check knew a single spelling of the
truth.** It had never heard of "twice a week", so 115 correct recurrences were
reported as invented; it demanded a bare `9` from `"09:30"`; it looked for "six"
in `"twenty to seven"` (a *to*-hour is one MORE than the hour it resolves to); it
wanted the digits of an end time derived from a duration to appear in words that
cannot contain them; and it treated a series' derived start date as an invention.

The two board bugs both had the same shape — the check knew **one spelling of
the truth**. A digits-only search for the hour called 26 correct answers
inventions because "ten thirty" contains no digit; the day-of-month check
demanded the START equal an ordinal that an `until` puts on the END.

The dataset fix is the one to be careful about, so it is written down: **3 rows
were dropped whose gold contradicts ITSELF** — a series ending before it begins
("every weekend until this afternoon"), or starting on a day its cadence never
names ("every monday tonight"). The template pairs cadence and bound
mechanically and nobody says these. A row that cannot teach a correct value must
not be answered by either side — the same treatment an ambiguous filler gets.
No family was lost: the generator retried other anchors, so all 268 remain.

## Status

| piece | state |
|---|---|
| `resolve.py` — the decompose half | **done** — all fields exact, clean, gold-fed: 100.0% train (2,003/2,004) / 98.8% sealed test (873/880), the 2026-09-16 table above |
| `datasets/` + `eval_metrics/` | **done**, 9 boards, self-test green, split sealed |
| `checks.py` — the validate half | **done**, nine rules in `checks.RULES`, board G live (BROKE 1 on the sealed half in the 2026-09-16 table) |
| `datasets/perturb.py` + board G | **done**, 11 defect classes, a third controls |
| the observance **flag** | **done** — reuses `db._skip_for_observance`, says nothing when observance cannot be computed |
| wiring into `stage.py` | **done**: `resolve_values` puts the values in `item.slots` on the text pass; `run_objects` writes them onto the intents (`_resolve_onto_intent`) |
| FastRule reading `slots` | **done** (2026-09-10) — `fastrule/build.py` COPIES all eight values from `item.slots` and re-derives none |
| `run_objects` | still the object pass: it carries the rules that need an intent (targeting, past-date roll, the duration cap, the question gates, the observance flag), so it is not being deleted |
| the kind router | **live** (2026-09-24), `engine.kind_router` / `MACALENDAR_KIND_ROUTER` |
| the sequence chain | **live** (2026-09-25, DEVQA Q51), `chain.py`, scored by `experiments/chain_board.py` |

## Both open questions are now RULED (Gil, 2026-09-08)

Parts of day became windows and `yearly` became a fourth cadence — see the
conventions table. Together they cover roughly 1,000 corpus occurrences that the
gold previously declined. What implementing them exposed, in order:

- **A stated clock has to beat a coarse window.** With the part-of-day branch
  first in `resolve_clock`, "this evening at 8pm" returned 19:00 and "tomorrow
  morning at 9" was right only by coincidence. Both sides now apply the window
  last, after every explicit form has had its chance.
- **A time vocabulary lives inside other English words.** `"night"` matched
  inside **"tonight"** (21:00 for a phrase the gold calls evening) and inside
  **"fortnightly"** (a clock time invented on a cadence naming none). Third
  substring bug of the session — `"pm"` inside `"4pm"`, `"weekly"` inside
  `"biweekly"` — so the vocabulary is matched on word boundaries throughout now.
- **The fourth cadence had to reach the DB.** `_next_date` gained a `yearly`
  branch, and Feb 29 is its whole difficulty: stepping a leap day clamps to the
  28th, so the step is computed from the ANCHOR month/day rather than chained
  from the previous instance — otherwise one leap-day series becomes a permanent
  28th. `recurrence` is a TEXT column with no constraint, so no migration.

`PLAN.md` holds the design record: what existed, the five reasons it was
convoluted, the X3 field spec and what validate can do that segmentation cannot.
