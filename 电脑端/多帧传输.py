"""同一次提问内的独立画面组。每组从完整图像开始，不引用其它问题。"""
from io import BytesIO
import struct
from PIL import Image,ImageEnhance,ImageFilter
from .画面重建 import Decoder, Rebuilt, METHODS, MAGIC, HEADER as DELTA

from .视频解码 import VIDEO_METHODS,decode_units

COUNTS=(2,3,4,5,10)
ALL_METHODS=METHODS+VIDEO_METHODS
GROUP=struct.Struct("!4sHBBBBHQ")
ITEM=struct.Struct("!QI")
FILTERS=("原图","轻锐化","增强对比度")
def enhance(im,method):
    if method==1:return im.filter(ImageFilter.UnsharpMask(radius=1.2,percent=80,threshold=4))
    if method==2:return ImageEnhance.Contrast(im).enhance(1.25)
    return im

def restore_group(packet):
    if len(packet)<GROUP.size:raise ValueError("画面组头缺失")
    magic,edge,n,mode,adjust,trial,gap,press=GROUP.unpack_from(packet)
    if (magic!=b"NVS1" or edge not in (320,640,960) or n not in COUNTS
        or mode>=len(ALL_METHODS) or (mode>=3 and trial!=0) or adjust>2 or trial>2 or gap not in (250,500,1000) or not 0<press<2**60):
        raise ValueError("画面组参数无效")
    decoder=Decoder(edge)
    pos=GROUP.size
    times=[];sizes=[];images=[];kinds=[];units=[]
    for i in range(n):
        if pos+ITEM.size>len(packet):raise ValueError("帧描述不完整")
        stamp,size=ITEM.unpack_from(packet,pos)
        pos+=ITEM.size
        if (not 0<size<=len(packet)-pos or not 0<stamp<=press or press-stamp>(5_000_000 if n<=4 else 11_000_000)
                or (times and stamp<=times[-1])):
            raise ValueError("画面长度或采集时间不符")
        data=packet[pos:pos+size]
        pos+=size
        times.append(stamp);sizes.append(size)
        if mode>=3:
            units.append(data)
            continue
        if mode:
            if len(data)<DELTA.size or not data.startswith(MAGIC) or data[4]!=mode or DELTA.unpack_from(data)[3]!=i+1:
                raise ValueError("组内差分帧不匹配")
            pixels,frame=decoder.for_question(data)
            kinds.append(pixels.kind)
            im=Image.fromarray(frame.pixels)
        else:
            with Image.open(BytesIO(data),formats=["JPEG"]) as raw:
                if raw.size!=(edge*3//4,edge):raise ValueError("分辨率不匹配")
                im=raw.convert("RGB")
            kinds.append("整图")
        images.append(enhance(im,adjust))
    if pos!=len(packet) or press-times[-1]>1_200_000:raise ValueError("尾帧过期或载荷未结束")
    if units:
        decoded,kinds=decode_units(units,mode,edge)
        images=[enhance(im,adjust) for im in decoded]
    out=BytesIO()
    images[-1].save(out,format="PNG",compress_level=1)
    photo=Rebuilt(out.getvalue())
    photo.frames=images
    photo.times=times
    photo.sent_size=len(packet)
    photo.method=ALL_METHODS[mode]
    photo.kind=f"{n} 帧 · {edge}px"
    photo.meta={"帧数":n,"长边":edge,"压缩":photo.method,"处理":FILTERS[adjust],
                "标记":("现场","对照","预热")[trial],"计划间隔毫秒":gap,"选择时刻微秒":press,
                "采集微秒":times,"帧型":kinds,"各帧字节":sizes,"总字节":len(packet)}
    return photo

# NVT1 专用于一次录音。独立 JPEG 和录音使用同一个手机单调时钟，单位为微秒。
VOICE_GROUP=struct.Struct("!4sHBBQQQ")
def restore_voice(packet,expected_start):
    if len(packet)<VOICE_GROUP.size:raise ValueError("语音画面组不完整")
    magic,edge,n,reserved,press,origin,release=VOICE_GROUP.unpack_from(packet)
    if (magic!=b"NVT1" or edge not in (320,640,960) or not 1<=n<=3 or reserved or press!=expected_start
            or not 0<press<=origin<=release<2**60 or release-press>17_000_000):
        raise ValueError("语音画面参数或录音时刻无效")
    times=[];images=[];raws=[];pos=VOICE_GROUP.size
    for i in range(n):
        if pos+ITEM.size>len(packet):raise ValueError("语音帧描述不完整")
        stamp,size=ITEM.unpack_from(packet,pos);pos+=ITEM.size
        if (not 0<size<=len(packet)-pos or not 0<stamp<=release or stamp<press-1_200_000
            or (i and (stamp<=times[-1] or stamp<press))):raise ValueError("画面采样时间或长度错误")
        raw=packet[pos:pos+size];pos+=size
        with Image.open(BytesIO(raw),formats=["JPEG"]) as frame:
            if frame.size!=(edge*3//4,edge):raise ValueError("语音帧尺寸错误")
            images.append(frame.convert("RGB"))
        times.append(stamp);raws.append(raw)
    if pos!=len(packet):raise ValueError("语音画面存在额外数据")
    photo=Rebuilt(raws[-1]);photo.frames=images;photo.originals=raws;photo.times=times
    photo.origin=origin;photo.release=release;photo.sent_size=len(packet);photo.method="JPEG";photo.kind=f"{n} 帧 · 语音取景"
    photo.meta={"帧数":n,"长边":edge,"压缩":"JPEG","处理":"原图","标记":"现场","计划间隔毫秒":0,
                "选择时刻微秒":release,"按下微秒":press,"首音频微秒":origin,"采集微秒":times,
                "帧型":["整图"]*n,"各帧字节":list(map(len,raws)),"总字节":len(packet)}
    return photo
