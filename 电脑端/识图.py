"""按需加载视觉模型。首轮包含进程启动，后续共用同一个本地服务。"""
import io
import threading
from PIL import Image
from .画面重建 import Rebuilt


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
                if self.api is not None:
                    from .视觉接口 import ApiModel
                    self.model=ApiModel(self.api)
                else:
                    from .模型 import LocalModel
                    self.model=LocalModel(self.cpu).__enter__()
            return self.model.device

    def ask(self,jpeg,question):
        image=decode(jpeg)
        with self.lock:
            self.warmup()
            if self.closed:
                raise RuntimeError("已退出")
            if self.api is not None:
                yield from self.model.ask(image,question)
            else:
                import numpy as np
                frame=np.ascontiguousarray(np.asarray(image)[:,:,::-1])
                yield from self.model.ask([frame],question,limit=36)

    def close(self):
        self.closed=True
        with self.lock:
            if self.model is not None:
                if self.api is not None:self.model.close()
                else:self.model.__exit__(None,None,None)
                self.model=None
