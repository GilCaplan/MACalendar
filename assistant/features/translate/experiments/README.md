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
