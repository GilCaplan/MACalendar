# To-do tags: what the history says (TASKS 72a)

**Status: a probe, not a measurement.** The user's to-do history is small, so
these numbers describe it and point at a question; they are not a basis for a
model. Run `python -m scripts.todo_tag_census` to regenerate them. It reads the
calendar file read-only and prints aggregates only: a tag the user made
appears as "(custom)", and no title is ever printed.

## The data

| file | to-dos | read |
|---|---:|---|
| the live calendar (2026-11-30) | 6 | too few to read anything from |
| the last backup before the users migration (2026-09-28) | 127 | the table below |

The second file is the history before the per-user split; the command memory
holds 54 voice-created to-do records, most of them the same rows.

**Dataset:** 127 to-dos, 125 typed or spoken, 2 from calendar sync. **Distinct
shapes:** few. 80 are one kind of item (shopping), so the remaining 47 carry
every other class.

| tag | uses |
|---|---:|
| Groceries | 80 |
| (custom tags, 3 of them) | 12 |
| Errands | 6 |
| Work | 4 |
| Coursework | 3 |
| Personal | 2 |

- **Tags per to-do:** 0 tags on 21, one tag on 105, two tags on **1**. A
  secondary tag had almost no use: the one pair was a custom tag with Errands.
- **The keyword rules against the tags the user kept** (metric: first rule tag
  in the kept tags): agree on 87, disagree on 1, no guess on 32, and a guess on
  7 of the 21 untagged. So the rules are right when they speak (87 of 88), and
  silent on a quarter of the titles. A learned model would earn its keep on
  that silent quarter, not on what the rules already get.

## What this means for the rest of TASKS 72

1. **Primary tag:** the five built-ins cover 95 of the 106 tagged to-dos; the
   custom tags cover the rest. The class set is not the problem. Coverage is:
   32 of 127 get no guess from the rules.
2. **Secondary tag:** one use in 127. A secondary only "above a threshold" (72b)
   would rarely fire on this history; it may be worth it for a mixed list
   (work and errands), but nothing here shows the need.
3. **The evaluation set (72c, about 1,000+):** this history cannot supply it.
   It would be generated, built on these real class proportions, saying which
   half is real, as the project's other benches do.

The question these raise is DEVQA Q100.
