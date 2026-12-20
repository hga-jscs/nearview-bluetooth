"""真实 H.264/H.265 码流的接收、审计和手机端像素转换。无需联网或使用摄像头。"""
from fractions import Fraction
import shutil
import subprocess
import av
import numpy as np
import pytest
from 电脑端.多帧传输 import GROUP,ITEM,restore_group
from 电脑端.实测复核 import images
from .test_transport import ROOT


def encode(mode,count,edge):
    enc=av.CodecContext.create("libx264" if mode==3 else "libx265","w")
    enc.width=edge*3//4
    enc.height=edge
    enc.time_base=Fraction(1,10)
    enc.framerate=Fraction(10,1)
    enc.pix_fmt="yuv420p"
    enc.thread_count=1
    enc.max_b_frames=0
    enc.gop_size=20
    enc.options={"preset":"ultrafast","tune":"zerolatency",
                 ("x264-params" if mode==3 else "x265-params"):
                  "scenecut=0:repeat-headers=1"+(":frame-threads=1:log-level=error:pools=none" if mode==4 else "")}
    packets=[]
    for i in range(count):
        picture=np.full((edge,edge*3//4,3),(240-20*i,20,20+20*i),np.uint8)
        frame=av.VideoFrame.from_ndarray(picture,format="rgb24")
        frame.pts=i
        packets.extend(enc.encode(frame))
    packets.extend(enc.encode(None))
    assert len(packets)==count
    return [bytes(p) for p in packets]


def pack(mode,parts,edge):
    header=GROUP.pack(b"NVS1",edge,len(parts),mode,0,0,1000,(len(parts)+1)*1000000)
    return header+b"".join(ITEM.pack((i+2)*1000000,len(v))+v for i,v in enumerate(parts))


@pytest.mark.parametrize("mode",[3,4])
@pytest.mark.parametrize("count,edge",[(5,320),(10,640),(10,960)])
def test_video_group(mode,count,edge):
    parts=encode(mode,count,edge)
    photo=restore_group(pack(mode,parts,edge))
    assert photo.method==("H.264" if mode==3 else "H.265")
    assert photo.meta["各帧字节"]==list(map(len,parts))
    assert photo.meta["帧型"][0]=="整图" and "预测" in photo.meta["帧型"]
    assert len(photo.frames)==count==len(photo.times)
    for i,image in enumerate(photo.frames):
        rgb=np.asarray(image)[50,50].astype(int)
        assert max(abs(rgb-[240-20*i,20,20+20*i]))<12
    row=dict(photo.meta,请求=1,模式="拍照",收齐毫秒=50,首字毫秒=60,全文毫秒=80)
    summary,details=images([row])
    assert summary[0]["方法"]==photo.method and details[0]["帧数"]==count
    with pytest.raises(ValueError):restore_group(pack(mode,[b"invalid"]+parts[1:],edge))
    with pytest.raises(ValueError):restore_group(pack(mode,parts,640 if edge==320 else 320))


@pytest.mark.skipif(not shutil.which("javac"),reason="需要 JDK")
def test_offline_and_pixels(tmp_path):
    src=ROOT/"手机端/app/src/main/java/campus/companion"
    subprocess.run(["javac","-encoding","UTF-8","-d",tmp_path,src/"OfflineVoice.java",
                    src/"VideoPixels.java",ROOT/"测试/MediaCheck.java"],check=True,timeout=45)
    subprocess.run(["java","-cp",tmp_path,"campus.companion.MediaCheck",
                    ROOT/"手机端/app/src/main/assets/mandarin.bin"],check=True,timeout=30)
