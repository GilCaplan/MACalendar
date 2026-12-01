"""TASK TAGS — the first tag and the second, on a generated set with held-out subjects (TASKS 72c).

    python -m assistant.engine.label.experiments.tag_board              # both splits
    python -m assistant.engine.label.experiments.tag_board --split test -n 1000

**The data, and which half is real.** The 20k tier of `datasets/task_tags`
(`generate.load_rows("task", "20k")`): the LABEL comes first and the text is
generated from it, so the gold is independent of the rules. Its test half uses
subjects the train half never saw. Only rows whose gold lies inside the tags
this assistant ships (Groceries, Errands, Work, Coursework) are scored; the
tier's two extra classes are left out. The PROPORTIONS are not real: the set is
balanced, while a real list was 80 of 127 Groceries (`TODO_TAGS_TAXONOMY.md`),
so the per-class lines matter more than the headline. The board prints its own
make-up: rows, distinct subjects, distinct phrasings, two-tag rows.

**What it scores** (the shipped path, `tagging.infer_tag` then the learned
tagger, as `label/model.tags_for` stacks them):
    first tag right    the first tag is one of the gold tags (all rows)
    rules right        the rules' tag is gold, on the rows the rules answer
    no tag             neither the rules nor the model answered
    second tag         per threshold: how many second tags were added, how many
                       were right (precision), and on the two-tag rows how many
                       got their second right (recall)
**Threshold rule:** the second tag's threshold is CHOSEN on the train split
and only REPORTED on test; test numbers never steer it (CLAUDE.md).
Background priority, no generation: the model's embedding head only.
"""
from __future__ import annotations

import argparse
import collections
import os
import sys
import time

os.environ.setdefault("MACALENDAR_LLM_PRIORITY", "background")

LIVE = ("Coursework", "Errands", "Groceries", "Work")
THRESHOLDS = (0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.9)


def rows_for(split: str, limit: int | None = None) -> list[dict]:
    from assistant.engine.label.datasets import generate
    rows = [r for r in generate.load_rows("task", "20k")
            if r["split"] == split and set(r["labels"]) <= set(LIVE)]
    return rows[:limit] if limit else rows


def make_up(rows: list[dict]) -> dict:
    return {"rows": len(rows),
            "per_tag": dict(collections.Counter(l for r in rows for l in r["labels"])),
            "two_tag_rows": sum(len(r["labels"]) == 2 for r in rows),
            "distinct_subjects": len({r["subject"] for r in rows}),
            "distinct_phrasings": len({r["text"].replace(r["subject"], "{S}") for r in rows})}


def score(rows: list[dict], model) -> dict:
    from assistant.actions.todo import tagging
    first_ok = rules_n = rules_ok = none = 0
    per = collections.defaultdict(lambda: [0, 0])          # tag -> [right, rows]
    second = {t: [0, 0, 0] for t in THRESHOLDS}            # added, right, two-tag hits
    two_tag = 0
    t0 = time.time()
    for i, r in enumerate(rows, 1):
        gold = set(r["labels"])
        rule = tagging.infer_tag(r["text"], list(LIVE))
        scores = (model.class_scores(r["text"]) or {}) if model else {}
        scores = {k: v for k, v in scores.items() if k in LIVE}
        if rule:
            rules_n += 1
            rules_ok += rule in gold
            first = rule
        else:
            best = max(scores, key=scores.get) if scores else None
            bar = getattr(getattr(model, "embed_head", None), "threshold", 0.625)
            first = best if best and scores[best] >= bar else None
        if first is None:
            none += 1
        first_ok += bool(first and first in gold)
        for g in gold:
            per[g][1] += 1
            per[g][0] += bool(first == g)
        if len(gold) == 2:
            two_tag += 1
        if first:
            ranked = sorted(((v, k) for k, v in scores.items() if k != first), reverse=True)
            for t in THRESHOLDS:
                if ranked and ranked[0][0] >= t:
                    second[t][0] += 1
                    hit = ranked[0][1] in gold
                    second[t][1] += hit
                    second[t][2] += bool(hit and len(gold) == 2)
        if i % 500 == 0 or i == len(rows):
            rate = i / max(time.time() - t0, 1e-9)
            print(f"  {i}/{len(rows)}  {rate:.0f} rows/s  eta {(len(rows) - i) / rate:.0f}s",
                  file=sys.stderr, flush=True)
    n = len(rows)
    return {"first_tag_right": round(first_ok / n, 4), "no_tag": round(none / n, 4),
            "rules_answered": round(rules_n / n, 4),
            "rules_right_when_answering": round(rules_ok / max(rules_n, 1), 4),
            "per_tag_first_right": {g: round(a / b, 4) for g, (a, b) in sorted(per.items())},
            "second_tag": {str(t): {"added": a, "precision": round(ok / a, 4) if a else None,
                                    "recall_on_two_tag_rows": round(h / max(two_tag, 1), 4)}
                           for t, (a, ok, h) in second.items()},
            "two_tag_rows": two_tag}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--split", choices=["train", "test", "both"], default="both")
    ap.add_argument("-n", type=int, default=None, help="first n rows of each split (a probe)")
    a = ap.parse_args(argv)
    from assistant.engine.label import model as lm
    model = lm._cached("task")
    print("model:", "loaded" if model else "NONE (rules only)", file=sys.stderr)
    import json
    out = {}
    for split in (["train", "test"] if a.split == "both" else [a.split]):
        rows = rows_for(split, a.n)
        out[split] = {"make_up": make_up(rows), "score": score(rows, model)}
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
