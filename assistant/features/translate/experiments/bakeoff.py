"""P0 of the Translate tab: which local engine translates English <-> Hebrew best?

One run scores every ARM (a translation engine) on FLORES-200 devtest — 1,012
sentences with human translations in both languages — in both directions, on
two VARIANTS of each sentence:

    plain   the sentence as it is
    tagged  the same sentence with one or two spans wrapped in <1>…</1> / <2>…</2>,
            the way the Translate pipeline will hand over a run of bold or a link

Metrics per (arm, direction, variant), with n = sentences scored:

    chrF++      corpus chrF++ against the human reference (tags stripped first)
    script_ok   share of outputs whose letters are mostly in the TARGET script
    empty       share of outputs that came back empty
    tags_ok     (tagged only) share whose tags came back complete and well nested
    s_per_sent  wall-clock seconds per sentence

Two kinds of arm. NMT arms are dedicated translation models run through
CTranslate2 (greedy, so fully deterministic). LLM arms are the models on the
local ollama, called through `model_protocol.route_post` at BACKGROUND priority
with a fixed seed and temperature 0, so a live voice command never waits behind
this board.

The NMT arms need `ctranslate2`, `sentencepiece` and `transformers`, which the
app's venv does not carry; run the board from the lab venv with the repo on
PYTHONPATH (see README.md beside this file). Nothing here is committed data:
FLORES, the models and the outputs live under --lab (default
~/.cache/macalendar-translate-lab).

    PYTHONPATH=. $LAB/venv/bin/python -m assistant.features.translate.experiments.bakeoff \
        --arms nllb-1.3B,gemma4 --limit 0
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import random
import re
import time

os.environ.setdefault("MACALENDAR_LLM_PRIORITY", "background")
os.environ.setdefault("MACALENDAR_LLM_SEED", "7")

LAB = pathlib.Path(os.environ.get("TRANSLATE_LAB",
                                  pathlib.Path.home() / ".cache" / "macalendar-translate-lab"))
OLLAMA = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")

LANG = {"en": ("English", "eng_Latn"), "he": ("Hebrew", "heb_Hebr"),
        # the other languages the tab has files for, measured before they are offered (Gil, 2026-12-22)
        "fr": ("French", "fra_Latn"), "ru": ("Russian", "rus_Cyrl"), "ar": ("Arabic", "arb_Arab")}
_OTHERS = ("en-fr", "fr-en", "en-ru", "ru-en", "en-ar", "ar-en")

# name -> (kind, model, directions it can do)
ARMS = {
    "opus-mt": ("nmt", {"en-he": "opus-mt-en-he", "he-en": "opus-mt-tc-big-he-en"}, ("en-he", "he-en")),
    "nllb-1.3B": ("nllb", "nllb-200-distilled-1.3B", ("en-he", "he-en")),
    "nllb-3.3B": ("nllb", "nllb-200-3.3B", ("en-he", "he-en")),
    "gemma4": ("llm", "gemma4:12b", ("en-he", "he-en", *_OTHERS)),
    "mistral-small": ("llm", "mistral-small3.2:24b", ("en-he", "he-en")),
    "qwen3-30b": ("llm", "qwen3:30b-a3b", ("en-he", "he-en")),
    "qwen3.6-27b": ("llm", "qwen3.6:27b", ("en-he", "he-en")),
}

TAG_RE = re.compile(r"</?(\d)>")
HEB = re.compile(r"[֐-׿]")
LAT = re.compile(r"[A-Za-z]")


# ---------------------------------------------------------------- data

def load_flores(limit: int) -> dict[str, list[str]]:
    base = LAB / "data" / "flores" / "flores200_dataset" / "devtest"
    out = {}
    for code, (_, fl) in LANG.items():
        lines = (base / f"{fl}.devtest").read_text(encoding="utf-8").splitlines()
        out[code] = lines[:limit] if limit else lines
    return out


def tag_sentence(text: str, seed: int) -> str:
    """Wrap one or two non-overlapping word spans in <1>…</1>, <2>…</2>.
    Seeded by the row index, so every arm sees the same tagged sentence."""
    words = text.split(" ")
    if len(words) < 4:
        return f"<1>{text}</1>"
    rng = random.Random(seed)
    k = 2 if len(words) >= 10 else 1
    spans, used = [], set()
    for t in range(1, k + 1):
        for _ in range(20):
            ln = rng.randint(1, min(4, len(words) // 3))
            st = rng.randint(0, len(words) - ln)
            rng_ = set(range(st - 1, st + ln + 1))
            if not rng_ & used:
                used |= set(range(st, st + ln))
                spans.append((st, st + ln, t))
                break
    for st, en, t in sorted(spans, reverse=True):
        words[st] = f"<{t}>" + words[st]
        words[en - 1] = words[en - 1] + f"</{t}>"
    return " ".join(words)


def strip_tags(s: str) -> str:
    return re.sub(r"\s{2,}", " ", TAG_RE.sub("", s)).strip()


def tags_ok(src: str, out: str) -> bool:
    want = sorted(re.findall(r"<(\d)>", src))
    if sorted(re.findall(r"<(\d)>", out)) != want or sorted(re.findall(r"</(\d)>", out)) != want:
        return False
    stack = []
    for m in re.finditer(r"<(/?)(\d)>", out):
        if not m.group(1):
            stack.append(m.group(2))
        elif not stack or stack.pop() != m.group(2):
            return False
    return not stack


#: each target's own letters; Latin for English and French
_OWN = {"he": HEB, "ar": re.compile(r"[\u0600-\u06ff]"), "ru": re.compile(r"[\u0400-\u04ff]")}
_ANY = re.compile(r"[\u0590-\u05ff\u0600-\u06ff\u0400-\u04ffA-Za-z]")


def script_ok(out: str, tgt: str) -> bool:
    """Most of its letters are the target's own alphabet."""
    every = len(_ANY.findall(out))
    if not every:
        return True
    return len(_OWN.get(tgt, LAT).findall(out)) / every >= 0.6


# ---------------------------------------------------------------- engines

class NMT:
    """opus-mt (Marian) or NLLB through CTranslate2, greedy decoding."""

    def __init__(self, kind: str, model_dir: str, src: str, tgt: str):
        import ctranslate2
        from transformers import AutoTokenizer
        path = LAB / "models" / model_dir
        self.kind = kind
        self.tgt_code = LANG[tgt][1]
        self.tr = ctranslate2.Translator(str(path), device="cuda", device_index=0,
                                         compute_type="int8_float16")
        if kind == "nllb":
            self.tok = AutoTokenizer.from_pretrained(str(path), src_lang=LANG[src][1])
        else:
            # Marian: the two .spm files directly (transformers' MarianTokenizer
            # would not load for opus-mt-en-he); pieces + </s> is its input.
            import sentencepiece as spm
            self.sp_src = spm.SentencePieceProcessor(model_file=str(path / "source.spm"))
            self.sp_tgt = spm.SentencePieceProcessor(model_file=str(path / "target.spm"))

    def __call__(self, batch: list[str]) -> list[str]:
        if self.kind != "nllb":
            toks = [self.sp_src.encode(s, out_type=str) + ["</s>"] for s in batch]
            res = self.tr.translate_batch(toks, beam_size=1, max_decoding_length=512)
            return [self.sp_tgt.decode([t for t in r.hypotheses[0] if t != "</s>"]) for r in res]
        toks = [self.tok.convert_ids_to_tokens(self.tok.encode(s)) for s in batch]
        kw = dict(beam_size=1, max_decoding_length=512)
        if self.kind == "nllb":
            kw["target_prefix"] = [[self.tgt_code]] * len(batch)
        res = self.tr.translate_batch(toks, **kw)
        out = []
        for r in res:
            hyp = r.hypotheses[0]
            if self.kind == "nllb":
                hyp = hyp[1:]
            out.append(self.tok.decode(self.tok.convert_tokens_to_ids(hyp),
                                       skip_special_tokens=True))
        return out


def parse_numbered(text: str, n: int) -> list[str]:
    """`1<TAB>…` lines -> n strings ('' where a number is missing). A batch of
    one may come back without its number; take the whole reply then.

    Lines, not a JSON schema: Hebrew writes abbreviations with a double quote
    (ד"ר, יו"ר), and under grammar-constrained JSON the model's `"` closes the
    string — the first bake-off smoke run lost the rest of the sentence so."""
    out = [""] * n
    for line in text.splitlines():
        m = re.match(r"\s*(\d+)\s*(?:\t|[.):]\s*)(.*)$", line)
        if m and 1 <= int(m.group(1)) <= n and not out[int(m.group(1)) - 1]:
            out[int(m.group(1)) - 1] = m.group(2).strip()
    if n == 1 and not out[0]:
        out[0] = text.strip()
    return out


class LLM:
    """One ollama model; a batch per call, the reply constrained to N strings."""

    def __init__(self, model: str, src: str, tgt: str, tagged: bool):
        self.model, self.src, self.tgt, self.tagged = model, src, tgt, tagged

    def prompt(self, batch: list[str]) -> list[dict]:
        s, t = LANG[self.src][0], LANG[self.tgt][0]
        rules = [
            f"Translate each numbered item from {s} into {t}.",
            "Translate faithfully and completely; do not summarise, explain or add anything.",
            "Keep numbers, names, URLs and units as they are written, in natural target-language order.",
            f"Write natural, fluent {t} as a professional translator would.",
            f"Answer with exactly {len(batch)} lines and nothing else: each line is the item's "
            "number, a tab, then its translation on that one line, in the same order.",
        ]
        if self.tagged:
            rules.append("Items contain tags like <1>…</1>. Keep every tag, exactly once each, "
                         "around the words that translate the tagged words.")
        items = "\n".join(f"{i + 1}. {x}" for i, x in enumerate(batch))
        return [{"role": "system", "content": " ".join(rules)},
                {"role": "user", "content": items}]

    def __call__(self, batch: list[str]) -> list[str]:
        # NOT a JSON schema: Hebrew writes abbreviations with a double quote
        # (ד"ר, יו"ר), and under grammar-constrained JSON the model's `"` closes
        # the string — the smoke run lost the rest of the sentence that way.
        # Numbered lines are parsed in code; a missing number is retried alone.
        got = self._ask(batch)
        for i, g in enumerate(got):
            if not g and batch[i].strip():
                got[i] = self._ask([batch[i]])[0]
        return got

    def _ask(self, batch: list[str]) -> list[str]:
        from assistant import model_protocol
        payload = {"model": self.model, "messages": self.prompt(batch), "stream": False,
                   "think": False, "keep_alive": "5m",
                   "options": {"temperature": 0, "num_ctx": 8192, **model_protocol.seed_options()}}
        from assistant.exceptions import GpuUnavailableError
        for _wait in range(120):               # live use keeps its room: wait for the card, up to 30 min
            try:
                r = model_protocol.route_post("/api/chat", payload, 600, OLLAMA)
                break
            except GpuUnavailableError:
                time.sleep(15)
        else:
            raise GpuUnavailableError(f"{self.model}: the card stayed busy for 30 minutes")
        r.raise_for_status()
        return parse_numbered(r.json().get("message", {}).get("content", ""), len(batch))




def make_engine(arm: str, src: str, tgt: str, tagged: bool):
    kind, model, _ = ARMS[arm]
    if kind == "llm":
        return LLM(model, src, tgt, tagged)
    if kind == "nmt":
        return NMT("marian", model[f"{src}-{tgt}"], src, tgt)
    return NMT("nllb", model, src, tgt)


# ---------------------------------------------------------------- run

def run_cell(arm, src, tgt, variant, data, out_dir, resume, batch_size):
    from assistant.checkpoint import Checkpoint
    srcs = data[src]
    if variant == "tagged":
        srcs = [tag_sentence(s, i) for i, s in enumerate(srcs)]
    batches = [list(range(i, min(i + batch_size, len(srcs)))) for i in range(0, len(srcs), batch_size)]
    name = f"translate_bakeoff_{arm}_{src}-{tgt}_{variant}_{len(srcs)}"
    ck = Checkpoint(name, total=len(batches), every=max(1, len(batches) // 10), resume=resume)
    eng = None
    t0 = time.monotonic()
    for b in batches:
        key = str(b[0])
        if ck.has(key):
            continue
        eng = eng or make_engine(arm, src, tgt, variant == "tagged")
        tb = time.monotonic()
        outs = eng([srcs[i] for i in b])
        ck.record(key, {"ids": b, "out": outs, "s": round(time.monotonic() - tb, 3)})
    ck.finish()
    rows = {}
    secs = 0.0
    for v in ck._done.values():
        secs += v.get("s", 0)
        for i, o in zip(v["ids"], v["out"]):
            rows[i] = o
    hyps = [rows.get(i, "") for i in range(len(srcs))]
    with (out_dir / f"{arm}.{src}-{tgt}.{variant}.jsonl").open("w", encoding="utf-8") as fh:
        for i, (s, h) in enumerate(zip(srcs, hyps)):
            fh.write(json.dumps({"i": i, "src": s, "ref": data[tgt][i], "hyp": h},
                                ensure_ascii=False) + "\n")
    return score(srcs, hyps, data[tgt], tgt, variant, secs or (time.monotonic() - t0))


def score(srcs, hyps, refs, tgt, variant, secs):
    import sacrebleu
    clean = [strip_tags(h) for h in hyps]
    n = len(hyps)
    res = {
        "n": n,
        "chrF++": round(sacrebleu.corpus_chrf(clean, [refs], word_order=2).score, 2),
        "script_ok": round(100 * sum(script_ok(h, tgt) for h in clean) / n, 1),
        "empty": round(100 * sum(not h.strip() for h in clean) / n, 1),
        "s_per_sent": round(secs / n, 3),
    }
    if variant == "tagged":
        res["tags_ok"] = round(100 * sum(tags_ok(s, h) for s, h in zip(srcs, hyps)) / n, 1)
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--arms", default=",".join(ARMS))
    ap.add_argument("--dirs", default="en-he,he-en")
    ap.add_argument("--variants", default="plain,tagged")
    ap.add_argument("--limit", type=int, default=0, help="rows per direction; 0 = all 1,012")
    ap.add_argument("--resume", action="store_true", help="resume a crashed run at the same commit")
    ap.add_argument("--llm-batch", type=int, default=8)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    data = load_flores(a.limit)
    out_dir = pathlib.Path(a.out) if a.out else LAB / "runs" / time.strftime("%Y%m%dT%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = out_dir / "summary.json"
    summary = json.loads(summary_path.read_text()) if summary_path.exists() else {}
    for arm in a.arms.split(","):
        for d in a.dirs.split(","):
            if d not in ARMS[arm][2]:
                continue
            src, tgt = d.split("-")
            for variant in a.variants.split(","):
                bs = a.llm_batch if ARMS[arm][0] == "llm" else 32
                try:
                    res = run_cell(arm, src, tgt, variant, data, out_dir, a.resume, bs)
                except Exception as e:                       # one arm failing is a row, not a crash
                    res = {"error": f"{type(e).__name__}: {e}"[:300]}
                summary[f"{arm}|{d}|{variant}"] = res
                summary_path.write_text(json.dumps(summary, indent=1, ensure_ascii=False))
                print(f"[bakeoff] {arm:14s} {d} {variant:6s} {res}", flush=True)
    print(f"[bakeoff] outputs in {out_dir}")


if __name__ == "__main__":
    main()
