"""按需加载离线中文 MeloTTS，统一为 16 kHz PCM。"""
import functools
import os
import re
import threading
from .模型 import MODEL
from .离线朗读 import MAX_BYTES,synthesize

FOLDER=MODEL/"vits-melo-tts-zh_en"
LOCK=threading.Lock()
def available():
    from importlib.util import find_spec
    return (find_spec("sherpa_onnx") is not None and (FOLDER/"model.onnx").is_file()
            and (FOLDER/"model.onnx").stat().st_size==170429550
            and all((FOLDER/n).is_file() for n in ("tokens.txt","lexicon.txt")))

@functools.lru_cache(maxsize=1)
def _engine():
    import sherpa_onnx as s
    if not available():raise RuntimeError("未安装离线中文音色")
    v=s.OfflineTtsVitsModelConfig(model=str(FOLDER/"model.onnx"),tokens=str(FOLDER/"tokens.txt"),
                                 lexicon=str(FOLDER/"lexicon.txt"))
    # 给蓝牙、界面和同时工作的识别模块留出资源，短句合成最多用八线程。
    threads=8 if (os.cpu_count() or 4)>=16 else 4
    return s.OfflineTts(s.OfflineTtsConfig(model=s.OfflineTtsModelConfig(vits=v,num_threads=threads,provider="cpu")))

def warm():
    with LOCK:_engine()

def warm_in_background():
    """手机支持回传音频时提前加载。只加载模型，不合成、缓存或播放回答。"""
    if _engine.cache_info().currsize:return
    def load():
        try:warm()
        except Exception:
            # 首次请求仍会重试，失败时沿用系统音色回退。
            pass
    threading.Thread(target=load,name="MeloTTS",daemon=True).start()

def spoken(text):
    # 问答中编号按位读，保留开头的零。避免离线词表丢掉阿拉伯数字。
    text=text.strip()
    # 极短的孤立数字音节容易被截断。增加量词提示，保留编号中的前导零。
    if re.fullmatch(r"[0-9零一二三四五六七八九][。.!！]?",text):text="数字"+text[0]
    text=re.sub(r"编号(?:是|为)?\s*([0-9]{2,})",r"编号为\1",text)
    text=re.sub(r"(?<=\d)\.(?=\d)","点",text)
    def percent(m):
        n=m[1]
        if n=="100":n="一百"
        elif len(n)==2 and n.isdigit() and n[0]!="0":
            n=("" if n[0]=="1" else n[0])+"十"+("" if n[1]=="0" else n[1])
        return "百分之"+n
    text=re.sub(r"(\d+(?:点\d+)?)[%％]",percent,text)
    text=text.translate(str.maketrans("0123456789","零一二三四五六七八九"))
    text=re.sub(r"[\s*#'\x60]+"," ",text).strip()
    text=re.sub(r"[,，、]+","，",text)
    text=re.sub(r"(?<=[一-龥])，(?=左边|右边|上面|下面|前面|后面)","。",text)
    if text and text[-1] not in "。！？!?…":text+="。"
    return text

def generate(text,speed=1.0):
    import numpy as np
    text=spoken(text)
    if not text or len(text)>160 or not .8<=speed<=1.3:return b""
    with LOCK:
        audio=_engine().generate(text,sid=0,speed=speed)
        x=np.asarray(audio.samples,dtype=np.float64)
    rate=audio.sample_rate
    if x.size<16 or x.size>rate*30 or not np.all(np.isfinite(x)):return b""
    # 低通后再重采样，减少降采样混叠。保留短数字的起音。
    t=np.arange(-40,41)
    f=7200/rate
    h=2*f*np.sinc(2*f*t)*np.hamming(len(t))
    filt=np.convolve(x,h/h.sum(),"same")
    y=np.interp(np.arange(0,len(filt)-1,rate/16000),np.arange(len(filt)),filt)
    if np.max(np.abs(y))<1e-4:return b""
    y=y*(.88/np.max(np.abs(y)))
    pcm=np.rint(y*32767).astype("<i2").tobytes()
    return pcm if len(pcm)<=MAX_BYTES else b""

def voice(text,speed):
    try:pcm=generate(text,speed)
    except Exception:pcm=b""
    if pcm:return pcm,"MeloTTS"
    return synthesize(text),"系统音色回退"
