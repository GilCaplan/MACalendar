"""Blind review of the engine board by a Claude reviewer (Gil, 2026-12-10:
"Have a claude model check the tab and translation tool").

chrF++ counts shared characters; it cannot tell a fluent translation from a
literal one, or a wrong word that looks right. So a sample of FLORES sentences
goes to a reviewer with every engine's translation side by side, the engines
hidden behind letters shuffled per sentence, and the human reference shown as
a guide. The reviewer scores each translation 1–5 on ADEQUACY (is the meaning
all there and right) and FLUENCY (would a native speaker write it), and names
the worst error. The key maps letters back to engines only at scoring time.

    python -m assistant.features.translate.experiments.judge packets --n 60
        -> <run>/judge/packet_<dir>_<k>.json  (what the reviewer sees)
           <run>/judge/key.json               (letters -> engines; never shown)
    (the reviewer writes <run>/judge/scores_<dir>_<k>.json, one per packet)
    python -m assistant.features.translate.experiments.judge score
        -> <run>/judge/judge_summary.json  per engine x direction: mean
           adequacy, fluency, n, and how often it was ranked best

The sample is seeded and drawn from the same rows for every engine, so the
engines are compared on identical sentences. FLORES is public; nothing
personal goes into a packet.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import random
import statistics

RUN = pathlib.Path.home() / ".cache" / "macalendar-translate-lab" / "runs" / "full-1012"
LETTERS = "ABCDEFGHIJ"
SCHEMA = {
    "instructions": (
        "You are reviewing machine translations between English and Hebrew. For each item, "
        "read the SOURCE, then each candidate translation (A, B, C…). The REFERENCE is a "
        "professional human translation, shown only as a guide: a candidate may differ from it "
        "and still be right. Score each candidate 1-5 for ADEQUACY (5 = all the meaning, nothing "
        "wrong or missing; 1 = meaning lost) and FLUENCY (5 = what a native speaker would write; "
        "1 = broken), and give its worst error in a few words, or '' if none. Then name the best "
        "candidate. Judge each candidate on its own; ties are fine. Write the scores file as JSON: "
        '{"items": [{"id": <item id>, "scores": {"A": {"adequacy": n, "fluency": n, "error": "..."}, '
        '...}, "best": "A"}]}'),
}


def _load(run: pathlib.Path, engine: str, d: str) -> dict[int, dict]:
    p = run / f"{engine}.{d}.plain.jsonl"
    return {r["i"]: r for r in map(json.loads, p.read_text(encoding="utf-8").splitlines())}


def packets(run: pathlib.Path, n: int, per_packet: int, engines: list[str] | None, seed: int) -> None:
    out = run / "judge"
    out.mkdir(exist_ok=True)
    key = {}
    for d in ("en-he", "he-en"):
        tail = f".{d}.plain.jsonl"                   # engine names may hold dots (nllb-1.3B)
        names = sorted(p.name[:-len(tail)] for p in run.glob(f"*{tail}"))
        if engines:
            names = [e for e in names if e in engines]
        data = {e: _load(run, e, d) for e in names}
        rows = sorted(set.intersection(*(set(v) for v in data.values())))
        rng = random.Random(seed)
        sample = sorted(rng.sample(rows, min(n, len(rows))))
        items = []
        for i in sample:
            order = names[:]
            rng.shuffle(order)
            first = data[order[0]][i]
            items.append({"id": f"{d}:{i}", "source": first["src"], "reference": first["ref"],
                          "candidates": {LETTERS[k]: data[e][i]["hyp"] for k, e in enumerate(order)}})
            key[f"{d}:{i}"] = {LETTERS[k]: e for k, e in enumerate(order)}
        for k in range(0, len(items), per_packet):
            (out / f"packet_{d}_{k // per_packet}.json").write_text(json.dumps(
                {**SCHEMA, "direction": d, "items": items[k:k + per_packet]},
                ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "key.json").write_text(json.dumps(key, ensure_ascii=False), encoding="utf-8")
    print(f"packets in {out}")


def score(run: pathlib.Path) -> None:
    out = run / "judge"
    key = json.loads((out / "key.json").read_text())
    acc: dict[tuple, dict] = {}
    for f in sorted(out.glob("scores_*.json")):
        for item in json.loads(f.read_text())["items"]:
            letters = key.get(item["id"])
            if not letters:
                continue
            d = item["id"].split(":")[0]
            for letter, sc in item.get("scores", {}).items():
                e = letters.get(letter)
                if e is None:
                    continue
                a = acc.setdefault((e, d), {"adequacy": [], "fluency": [], "best": 0, "errors": []})
                a["adequacy"].append(sc["adequacy"])
                a["fluency"].append(sc["fluency"])
                if sc.get("error"):
                    a["errors"].append(sc["error"])
            best = letters.get(item.get("best", ""))
            if best:
                acc.setdefault((best, d), {"adequacy": [], "fluency": [], "best": 0, "errors": []})["best"] += 1
    summary = [{"engine": e, "direction": d, "n": len(a["adequacy"]),
                "adequacy": round(statistics.mean(a["adequacy"]), 2) if a["adequacy"] else None,
                "fluency": round(statistics.mean(a["fluency"]), 2) if a["fluency"] else None,
                "ranked_best": a["best"], "sample_errors": a["errors"][:5]}
               for (e, d), a in sorted(acc.items())]
    (out / "judge_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    for r in summary:
        print(r["engine"], r["direction"], r["n"], r["adequacy"], r["fluency"], r["ranked_best"])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["packets", "score"])
    ap.add_argument("--run", default=str(RUN))
    ap.add_argument("--n", type=int, default=60, help="sentences per direction")
    ap.add_argument("--per-packet", type=int, default=20)
    ap.add_argument("--engines", default="", help="comma list; default every engine with plain outputs")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    run = pathlib.Path(a.run)
    if a.action == "packets":
        packets(run, a.n, a.per_packet, [e for e in a.engines.split(",") if e] or None, a.seed)
    else:
        score(run)


if __name__ == "__main__":
    main()
