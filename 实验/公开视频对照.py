"""用已有的 CIF 测试片段检查真实运动条件。可选依赖 av、opencv-python-headless。"""
from collections import Counter
from fractions import Fraction
from pathlib import Path
import argparse
import hashlib
import io
import statistics
import struct
import subprocess
import tempfile
import time

import cv2
import numpy as np

from .压缩回环 import compile_sender,ROOT
from .视觉测试 import dump
from 电脑端.模型 import HOME
from 电脑端.画面重建 import Decoder,METHODS,TYPES,unpack_jpeg


def clips(folder):
    for name in ("foreman","hall_monitor","mobile"):
        for start in (0,72,216):
            path=folder/f"{name}_{start}.npz"
            with np.load(path,allow_pickle=False) as data:
                raw=data["yuv"]
            if raw.shape!=(12,432,352) or raw.dtype!=np.uint8:raise ValueError("需要 12 帧 CIF I420")
            frames=[]
            for yuv in raw:
                rgb=cv2.cvtColor(yuv,cv2.COLOR_YUV2RGB_I420)
                portrait=cv2.rotate(rgb,cv2.ROTATE_90_CLOCKWISE)
                frames.append(cv2.resize(portrait,(524,640),interpolation=cv2.INTER_LINEAR)[:,22:502].copy())
            yield name,start,frames


def mobile(sender,frames):
    raw=struct.pack("!II",1,len(frames))+b"".join(im.tobytes() for im in frames)
    output=subprocess.run(sender+["sequences"],input=raw,stdout=subprocess.PIPE,check=True,timeout=75)
    stream=io.BytesIO(output.stdout)
    decoders=[Decoder() for _ in METHODS]
    for i,rgb in enumerate(frames):
        for m,name in enumerate(METHODS):
            size=struct.unpack("!I",stream.read(4))[0]
            data=stream.read(size)
            if m==0:
                pixels,kind=unpack_jpeg(data,480,640),"整图"
            else:
                frame=decoders[m].restore(data)
                if frame.method!=m or frame.number!=i+1:raise ValueError("序列不一致")
                pixels,kind=frame.pixels,TYPES[frame.kind]
            yield i,name,kind,size,pixels
    if stream.read(1):raise ValueError("末尾有多余数据")


def video(frames,hevc):
    import av
    enc=av.CodecContext.create("libx265" if hevc else "libx264","w")
    dec=av.CodecContext.create("hevc" if hevc else "h264","r")
    enc.width,enc.height,enc.pix_fmt=480,640,"yuv420p"
    enc.time_base=Fraction(1,5)
    enc.framerate=Fraction(5,1)
    enc.thread_count=dec.thread_count=1
    enc.gop_size=15
    enc.max_b_frames=0
    options={"preset":"veryfast","tune":"zerolatency","crf":"28" if hevc else "23"}
    if hevc:
        options["x265-params"]="frame-threads=1:pools=none:scenecut=0:log-level=error:repeat-headers=1"
    else:
        options["x264-params"]="scenecut=0:repeat-headers=1"
    enc.options=options
    enc.open();dec.open()
    for i,rgb in enumerate(frames):
        frame=av.VideoFrame.from_ndarray(rgb,format="rgb24")
        frame.pts=i
        packets=enc.encode(frame)
        if len(packets)!=1:raise ValueError("编码输出帧数错误")
        data=bytes(packets[0])
        decoded=dec.decode(av.Packet(data))
        if len(decoded)!=1:raise ValueError("解码输出帧数错误")
        yield i,"H.265" if hevc else "H.264","整图" if packets[0].is_keyframe else "预测",len(data),decoded[0].to_ndarray(format="rgb24")
    if enc.encode(None) or dec.decode(None):raise ValueError("末尾有延迟帧")


def run(folder,output):
    rows=[]
    with tempfile.TemporaryDirectory() as work:
        sender=compile_sender(work)
        for name,start,frames in clips(folder):
            for result in (mobile(sender,frames),video(frames,False),video(frames,True)):
                for i,method,kind,size,pixels in result:
                    rows.append({"序列":name,"片段起点":start,"帧":i+1,"方法":method,"类型":kind,
                        "图像字节":size,"峰值信噪比":round(cv2.PSNR(frames[i],pixels),4),
                        "输入摘要":hashlib.sha256(frames[i]).hexdigest()})
            print(name,start,"完成",flush=True)
    summary=[]
    for name in ("foreman","hall_monitor","mobile","全部"):
        for method in (*METHODS,"H.264","H.265"):
            selected=[r for r in rows if (name=="全部" or r["序列"]==name) and r["方法"]==method]
            if len(selected)!=(108 if name=="全部" else 36):raise ValueError("帧数不完整")
            kinds=Counter(r["类型"] for r in selected)
            volume=sum(r["图像字节"] for r in selected)
            if method==METHODS[0]:
                base=volume
                inputs=[r["输入摘要"] for r in selected]
            elif inputs!=[r["输入摘要"] for r in selected]:raise ValueError("输入不匹配")
            summary.append({"序列":name,"方法":method,"帧数":len(selected),"整图帧数":kinds["整图"],
                "图像总字节":volume,"相对整图节省百分比":round(100*(1-volume/base),2),
                "平均峰值信噪比":round(statistics.mean(r["峰值信噪比"] for r in selected),3)})
    output.mkdir(parents=True,exist_ok=False)
    dump(output/"公开序列逐帧.csv",rows);dump(output/"公开序列汇总.csv",summary)
    print(output)
    for line in summary:
        print(*line.values())


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--folder",type=Path,default=HOME/"公开序列")
    args=parser.parse_args()
    run(args.folder,ROOT/"本机检查"/("公开视频-"+time.strftime("%Y%m%d-%H%M%S")))
