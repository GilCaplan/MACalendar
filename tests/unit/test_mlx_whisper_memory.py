"""The Mac's speech model gives its memory back when nobody has spoken for a while."""
import sys
import threading
import types

import numpy as np

from assistant.stt import mlx_whisper_stt as stt


def _fake(monkeypatch):
    freed = []
    holder = type("ModelHolder", (), {"model": None, "model_path": None})
    whisper, inner = types.ModuleType("mlx_whisper"), types.ModuleType("mlx_whisper.transcribe")

    def transcribe(audio, path_or_hf_repo, **_):
        holder.model, holder.model_path = "weights", path_or_hf_repo
        return {"text": " hello "}
    whisper.transcribe, inner.ModelHolder = transcribe, holder
    mlx, core = types.ModuleType("mlx"), types.ModuleType("mlx.core")
    core.clear_cache, mlx.core = (lambda: freed.append(1)), core
    for m in (whisper, inner, mlx, core):
        monkeypatch.setitem(sys.modules, m.__name__, m)
    monkeypatch.setattr(stt, "vocab_prompt", lambda: "")
    return holder, freed


def test_the_model_is_let_go_after_a_rest_and_comes_back(monkeypatch, tmp_path):
    holder, freed = _fake(monkeypatch)
    monkeypatch.setattr(stt, "IDLE_S", 0.05)
    one = stt.MlxWhisperSTT(types.SimpleNamespace(model=str(tmp_path), language="en"))
    assert holder.model
    one._rest.join(5)
    assert holder.model is None and freed
    assert one.transcribe(np.zeros(10)) == "hello" and holder.model


def test_a_model_used_again_is_kept(monkeypatch, tmp_path):
    holder, freed = _fake(monkeypatch)
    one = stt.MlxWhisperSTT(types.SimpleNamespace(model=str(tmp_path), language="en"))
    first = one._rest
    one.transcribe(np.zeros(10))
    assert first.finished.is_set()                       # its timer was called off
    late = threading.Thread(target=one._release)         # and one that had already gone off does nothing
    late.start(), late.join()
    assert holder.model and not freed
    one._rest.cancel()
