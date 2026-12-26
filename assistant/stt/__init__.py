"""Speech to text. Which engine runs is `stt_engine` in config.yaml."""


def _on_apple_chip(cfg) -> bool:
    """"mlx" (the Mac's graphics chip) where its package is installed; without
    it the ordinary engine answers instead of nothing (a copied config.yaml)."""
    import importlib.util
    return cfg.stt_engine == "mlx" and importlib.util.find_spec("mlx_whisper") is not None


def build_stt(cfg):
    """The speech-to-text provider, for the server and the desktop app alike."""
    if _on_apple_chip(cfg):
        from assistant.stt.mlx_whisper_stt import MlxWhisperSTT
        return MlxWhisperSTT(cfg.mlx_whisper)
    from assistant.stt.whisper_stt import WhisperSTT
    return WhisperSTT(cfg.whisper)


def speech_model(cfg, download: bool = False) -> str:
    """The speech model's name; raises when its files are not on this computer.
    `download` fetches them: only the installer does, never the running app."""
    from pathlib import Path
    if _on_apple_chip(cfg):
        from huggingface_hub import snapshot_download as get
        name, weights = cfg.mlx_whisper.model, "weights.*"
    else:
        from faster_whisper import download_model as get
        name, weights = cfg.whisper.model_size, "model.bin"
    folder = Path(name if Path(name).is_dir() else get(name, local_files_only=not download))
    if not any(folder.glob(weights)):               # a download that was cut short
        raise FileNotFoundError(name)
    return name
