"""按需加载视觉模型。首轮包含进程启动，后续共用同一个本地服务。"""
import io
import threading
from PIL import Image
from .画面重建 import Rebuilt
from .在线问答 import Codex, CodexVision, OnlineError, executable
from .视觉接口 import ApiConfig, ApiModel


def decode(jpeg):
    # 手机纵向预览长边为 640。本机测试卡同样为 480 × 640。
    with Image.open(io.BytesIO(jpeg),formats=["JPEG","PNG"] if isinstance(jpeg,Rebuilt) else ["JPEG"]) as image:
        w,h=image.size
        if min(w,h)<8 or max(w,h)>1920:
            raise ValueError("图片尺寸不在联测范围内")
        image.load()
        return image.convert("RGB")


class Vision:
    def __init__(self,cpu=False,api=None):
        if api is not None and not isinstance(api,(Codex,ApiConfig)):raise ValueError("不支持的问答方式")
        self.api=api
        self.cpu=cpu
        self.model=None
        self.lock=threading.RLock()
        self.closed=False

    def warmup(self):
        with self.lock:
            if self.closed:
                raise RuntimeError("已退出")
            if self.model is None:
                if isinstance(self.api,Codex):self.model=CodexVision()
                elif isinstance(self.api,ApiConfig):self.model=ApiModel(self.api)
                else:
                    from .模型 import LocalModel
                    self.model=LocalModel(self.cpu).__enter__()
            return self.model.device

    def ask(self,jpeg,question):
        images=getattr(jpeg,'frames',None) or [decode(jpeg)]
        with self.lock:
            self.warmup()
            if self.closed:
                raise RuntimeError("已退出")
            if isinstance(self.api,(Codex,ApiConfig)):
                yield from self.model.ask(images,question,getattr(jpeg,"times",()))
            else:
                import numpy as np
                frames=[np.ascontiguousarray(np.asarray(im)[:,:,::-1]) for im in images]
                if len(frames)>1:
                    from .短暂变化 import asks_about_change,locate,overview
                    meta=getattr(jpeg,"meta",{})
                    if meta.get("标记")=="现场" and asks_about_change(question):
                        index=locate(frames,meta)
                        if index is not None:
                            meta["放大帧序号"]=index+1
                            frames=[overview(frames,index)]
                if hasattr(jpeg, "origin"):
                    yield from self.model.ask(frames,question)
                else:
                    yield from self.model.ask(frames,question,limit=36)

    def chat(self,text,style,funny=False):
        if not text.strip():raise ValueError("语音为空")
        with self.lock:
            self.warmup()
            if self.closed:raise RuntimeError("已退出")
            yield from self.model.chat(text,style,funny)

    def close(self):
        self.closed=True
        with self.lock:
            if self.model is not None:
                if self.api is not None:self.model.close()
                else:self.model.__exit__(None,None,None)
                self.model=None

class AnswerChoices:
    """手机只选择数字编号。地址、模型名和密钥均由电脑提供。"""
    names=("本地模型","Codex","API")
    def __init__(self,default,api_config=None):
        self.default=default
        self.configs={0:None}
        try:
            executable()
            self.configs[1]=Codex()
        except OnlineError:
            pass
        if isinstance(api_config,ApiConfig):
            self.configs[2]=api_config
        self.initial=1 if isinstance(default.api,Codex) else 2 if isinstance(default.api,ApiConfig) else 0
        self.configs[self.initial]=default.api
        self.models={self.initial:default}

    def offer(self):
        from urllib.parse import urlsplit
        offer={"routes":sum(1<<i for i in self.configs),"defaultRoute":self.initial}
        if 2 in self.configs:
            cfg=self.configs[2]
            offer["apiName"]=urlsplit(cfg.base).hostname+" / "+cfg.model
        return offer

    def select(self,meta,live):
        i=meta.get("route")
        if type(i) is not int or i not in self.configs:raise ValueError("所选问答方式不可用，请检查电脑设置")
        if i and (not live or meta.get("confirm") is not True):raise ValueError("仅允许已确认的在线现场问答")
        if i not in self.models:self.models[i]=Vision(self.default.cpu,self.configs[i])
        return self.names[i],self.models[i].ask

    def close(self):
        for v in self.models.values():
            if v is not self.default:v.close()
