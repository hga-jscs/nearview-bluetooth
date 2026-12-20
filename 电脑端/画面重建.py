"""近景助手的差分画面接收器。一条连接独占一份参考图，回放与现场分离。"""
import io
import struct
import time
from dataclasses import dataclass
import numpy as np
from PIL import Image

MAGIC=b"NVF1"
HEADER=struct.Struct("!4sBBIIbbH")
WIDTH,HEIGHT,TILE=480,640,32
METHODS=("整图 JPEG","背景复用","自适应")
TYPES=("整图","复用","局部","分块")


def unpack_jpeg(data,width,height):
    try:
        with Image.open(io.BytesIO(data),formats=["JPEG"]) as image:
            if image.size!=(width,height):
                raise ValueError("图像尺寸与区域不符")
            return np.asarray(image.convert("RGB"))
    except OSError:
        raise ValueError("区域 JPEG 无法解码") from None


@dataclass
class Frame:
    pixels: np.ndarray
    method: int
    kind: int
    number: int
    base: int
    dx: int=0
    dy: int=0
    blocks: int=0


class Rebuilt(bytes):
    """仅标记本地重建的无损图，以原始上行长度统计传输量。"""


class Decoder:
    def __init__(self,edge=640):
        if edge not in (320,640,960):raise ValueError("分辨率不符")
        self.WIDTH,self.HEIGHT,self.TILE=edge*3//4,edge,edge//20
        self.clear()

    def clear(self):
        self.reference=None
        self.last=0
        self.created=0

    def expire(self):
        if self.reference is not None and time.monotonic()-self.created>60:
            self.clear()

    def restore(self,data):
        if len(data)<HEADER.size:
            raise ValueError("缺少画面区域头")
        magic,method,kind,number,base,dx,dy,count=HEADER.unpack_from(data)
        if (magic!=MAGIC or method not in (1,2) or kind>3 or number<=self.last
                or abs(dx)>2 or abs(dy)>2 or count>300 or len(data)<HEADER.size+count*2):
            raise ValueError("画面区域头错误")
        if method==1 and (dx or dy or kind==3):
            raise ValueError("背景复用不允许平移或分块")
        fields=struct.unpack_from(f"!{count}H",data,HEADER.size)
        body=data[HEADER.size+2*count:]
        if kind==0:
            if base or dx or dy or count:
                raise ValueError("关键帧不能依赖历史画面")
            anchor=Frame(unpack_jpeg(body,self.WIDTH,self.HEIGHT),method,kind,number,base,blocks=300)
            self.reference=anchor
            self.created=time.monotonic()
            self.last=number
            return anchor
        ref=self.reference
        if not ref or base!=ref.number or method!=ref.method or not 0<number-base<15:
            raise ValueError("缺少匹配的参考帧，请重连并发送整图")
        if dx or dy:
            ys=np.clip(np.arange(self.HEIGHT)-dy,0,self.HEIGHT-1)
            xs=np.clip(np.arange(self.WIDTH)-dx,0,self.WIDTH-1)
            frame=ref.pixels[ys[:,None],xs]
        else:
            frame=ref.pixels.copy()
        blocks=0
        if kind==1:
            if count or body:raise ValueError("复用帧不得携带区域")
        elif kind==2:
            if count!=4:raise ValueError("矩形字段错误")
            x,y,w,h=fields
            if not w or not h or x+w>self.WIDTH or y+h>self.HEIGHT or any(v%self.TILE for v in fields):
                raise ValueError("矩形区域越界或未对齐")
            frame[y:y+h,x:x+w]=unpack_jpeg(body,w,h)
            blocks=w*h//(self.TILE*self.TILE)
        else:
            if not count or fields[-1]>=300 or list(fields)!=sorted(set(fields)):
                raise ValueError("分块编号重复或越界")
            cols=min(10,count)
            atlas=unpack_jpeg(body,cols*self.TILE,((count+cols-1)//cols)*self.TILE)
            for i,pos in enumerate(fields):
                x,y=pos%15*self.TILE,pos//15*self.TILE
                a,b=i%cols*self.TILE,i//cols*self.TILE
                frame[y:y+self.TILE,x:x+self.TILE]=atlas[b:b+self.TILE,a:a+self.TILE]
            blocks=count
        self.last=number
        return Frame(frame,method,kind,number,base,dx,dy,blocks)

    def for_question(self,data):
        """保持旧版 JPEG 不变。模型和查看器共用无损重建的 RGB 画面。"""
        if not data.startswith(MAGIC):
            self.clear()
            return data,None
        frame=self.restore(data)
        if frame.kind==0:
            jpeg=data[HEADER.size:]
        else:
            buf=io.BytesIO()
            Image.fromarray(frame.pixels).save(buf,format="PNG",compress_level=1)
            jpeg=buf.getvalue()
        output=Rebuilt(jpeg)
        output.sent_size=len(data)
        output.method=METHODS[frame.method]
        output.kind=TYPES[frame.kind]
        return output,frame
