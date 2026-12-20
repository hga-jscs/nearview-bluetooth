"""可选的本地二次转写。只在显式启用后读模型，运行时不下载。"""
from functools import lru_cache
from importlib.util import find_spec
from threading import Lock
from .模型 import MODEL

FOLDER = MODEL / "SenseVoice-2025-09-09"
MODEL_FILE = FOLDER / "model.int8.onnx"
TOKENS = FOLDER / "tokens.txt"
_lock = Lock()


def available():
    try:
        return (MODEL_FILE.stat().st_size == 237115547 and TOKENS.stat().st_size == 315894
                and find_spec("sherpa_onnx") is not None)
    except OSError:
        return False


@lru_cache(maxsize=1)
def _load():
    if not available():
        raise RuntimeError("请先安装完整的精听语音包")
    import sherpa_onnx
    return sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=str(MODEL_FILE), tokens=str(TOKENS), num_threads=6,
        language="zh", use_itn=False, provider="cpu")


def warm():
    with _lock:
        return _load()


def transcribe(pcm):
    import numpy as np
    if not pcm or len(pcm) > 640000 or len(pcm) % 2:
        raise ValueError("语音长度异常")
    data = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
    with _lock:
        engine = _load()
        stream = engine.create_stream()
        stream.accept_waveform(16000, data)
        engine.decode_stream(stream)
        return stream.result.text.strip()
