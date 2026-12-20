"""仅在收语音时初始化本机识别器。音频不落盘。"""
import json, threading, queue, time
from .模型 import MODEL

_lock=threading.Lock()
_model=None

def warm_speech():
    global _model
    with _lock:
        if _model is None:
            from vosk import Model,SetLogLevel
            SetLogLevel(-1)
            folder=MODEL/"vosk-model-small-cn-0.22"
            if not folder.is_dir():raise RuntimeError("离线中文语音包不存在")
            # Vosk 的 Windows DLL 对非 ASCII 绝对路径兼容不佳。
            from contextlib import chdir
            with chdir(folder.parent):
                _model=Model(folder.name)
        return _model

class Speech:
    def __init__(self,on_text,*,enhanced=False):
        self.enhanced=enhanced
        self.engine='Vosk'
        self.refine_ms=''
        self.cancelled=threading.Event()
        self.q=queue.Queue(maxsize=1010)
        self.error=None
        self.text=""
        self.on_text=on_text
        self.thread=threading.Thread(target=self._run,daemon=True)
        self.thread.start()
    def _run(self):
        try:
            from vosk import KaldiRecognizer
            recog=KaldiRecognizer(warm_speech(),16000)
            audio=bytearray() if self.enhanced else None
            n=0
            while True:
                packet=self.q.get()
                if packet is None:break
                if self.cancelled.is_set():return
                if audio is not None:audio.extend(packet)
                n+=1
                if recog.AcceptWaveform(packet):
                    self.text+=json.loads(recog.Result()).get("text","")
                if n%12==0:
                    partial=(self.text+json.loads(recog.PartialResult()).get("partial","")).replace(" ","")
                    if partial:self.on_text(partial)
            self.text=(self.text+json.loads(recog.FinalResult()).get("text","")).replace(" ","")
            # 安静或误触时沿用原来的空语音拒答，避免二次识别产生虚构提问。
            if audio and self.text and not self.cancelled.is_set():
                from .精听 import transcribe
                started=time.perf_counter()
                self.engine="Vosk（精听回退）"
                try:
                    revised=transcribe(audio)
                    if revised and any(c.isalnum() for c in revised):
                        self.text=revised
                        self.engine="SenseVoice"
                except Exception:
                    pass  # 精听模型不可用时仍用本地初稿，界面与记录均标明回退。
                finally:
                    self.refine_ms=round(1000*(time.perf_counter()-started),3)
        except Exception as e:self.error=e
    def finish(self):
        self.thread.join(25)
        if self.thread.is_alive():raise RuntimeError("本机语音识别超时")
        if self.error:raise RuntimeError(str(self.error))
        if not self.text:raise ValueError("没有识别到有效语音，请靠近麦克风再试")
        return self.text
