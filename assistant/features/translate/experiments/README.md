# Translate: engine bake-off (P0)

`bakeoff.py` scores local translation engines on FLORES-200 devtest (1,012
human-translated sentences, English <-> Hebrew, both directions), plain and with
inline formatting tags. It decides which engine the Translate tab uses; see its
docstring for the metrics.

Nothing it reads or writes is in the repo. The lab lives in
`~/.cache/macalendar-translate-lab` (override with `TRANSLATE_LAB`):

    data/flores/...      FLORES-200 (dl.fbaipublicfiles.com/nllb/flores200_dataset.tar.gz)
    models/<name>/       CTranslate2 conversions (ct2-transformers-converter, int8_float16)
    venv/                ctranslate2, sentencepiece, transformers, sacrebleu, requests,
                         nvidia-cublas-cu12, nvidia-cudnn-cu12
    runs/<stamp>/        one jsonl per (arm, direction, variant) + summary.json

Run (the LD_LIBRARY_PATH points CTranslate2 at the pip CUDA libraries):

    LAB=~/.cache/macalendar-translate-lab
    SP=$LAB/venv/lib/python3.*/site-packages/nvidia
    LD_LIBRARY_PATH=$(echo $SP/cublas/lib):$(echo $SP/cudnn/lib) \
    MACALENDAR_CHECKPOINTS=$LAB/checkpoints PYTHONPATH=. \
    $LAB/venv/bin/python -m assistant.features.translate.experiments.bakeoff

LLM arms go through `model_protocol.route_post` at background priority, seeded.

**Found on the first smoke run:** a JSON-schema reply loses Hebrew text, because
Hebrew writes abbreviations with a double quote (ד"ר, יו"ר) and the model's `"`
closes the JSON string. The board's model answers in numbered lines instead,
parsed in code (`parse_numbered`); the app asks one passage per call, so it needs neither.

## What each clean-up step of the scan reader is worth (2026-12-25)

Ten public forms and guidelines (Hebrew and English, 86 pages) drawn as pictures, four copies
each at 150 to 300 dpi with blur, noise and JPEG marks, and read against the text they
hold. Split by document. Words read right with every step on, and lost with one off:

| | TRAIN, 5 documents, 60,712 words | TEST, 5 documents, 78,336 words |
|---|---|---|
| every step | 54,637 (90.0%) | 74,427 (95.0%) |
| without the second look at another alphabet | -719 | -384 |
| without the lines passed over | -315 | -11 |
| without the doubtful words | -255 | -130 |
| without the doubtful lines | -46 | -93 |
| without a heading's number set apart | -46 | -32 |
| without the numbers checked in order | -38 | -167 |
| without any of them | -1,638 | -854 |

All six stay: each helps on both sides, for 0.4 seconds a page together. The same
pages showed "$60,000" read as "560,000", which `scan._dollars` now puts right.
