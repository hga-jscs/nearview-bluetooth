"""覆盖差分引用、协议兼容、合成对照、日志复算和现场图像回环。"""
import shutil
import struct
import io
import numpy as np
import pytest
from PIL import Image

from 电脑端.画面重建 import Decoder,HEADER,MAGIC
from 电脑端.识图 import decode
from 电脑端.压缩实验 import source,verify
from 电脑端.数据审计 import collect_batches
from 实验.压缩回环 import run

JDK=pytest.mark.skipif(not shutil.which("javac"),reason="Java 跨端测试需要 JDK")


def jpeg(w,h,color):
    f=io.BytesIO()
    Image.new("RGB",(w,h),color).save(f,"JPEG",quality=70)
    return f.getvalue()


def packet(kind,id,base,body=b"",fields=(),dx=0,dy=0,method=2):
    return HEADER.pack(MAGIC,method,kind,id,base,dx,dy,len(fields))+struct.pack(f"!{len(fields)}H",*fields)+body


def anchor(decoder):
    frame=decoder.restore(packet(0,1,0,jpeg(480,640,"white")))
    assert frame.blocks==300 and frame.number==1
    return frame


def test_anchor_is_not_mutated():
    d=Decoder()
    original=anchor(d)
    patch=d.restore(packet(2,2,1,jpeg(32,32,"red"),(32,32,32,32)))
    assert patch.pixels[40,40,1]<5 and patch.pixels[41,0,1]>250
    assert np.array_equal(d.restore(packet(1,3,1)).pixels,original.pixels)
    assert original.pixels[40,40,1]>250
    d.clear()
    with pytest.raises(ValueError):d.restore(packet(1,4,1))


@pytest.mark.parametrize("data",[
    b"x",packet(1,2,2),packet(1,2,1,dx=3),packet(1,16,1),packet(1,2,1,b"x"),
    packet(2,2,1,b"",(0,0,32,32)),packet(2,2,1,b"",(0,620,32,32)),
    packet(2,2,1,jpeg(16,16,"black"),(0,0,32,32)),
    packet(3,2,1,b"",(0,0)),packet(3,2,1,b"",(300,)),packet(3,2,1,b"",(2,1)),
    packet(1,2,1,method=1),packet(0,1,0,jpeg(480,640,"white")),packet(1,2,1,method=3)])
def test_bad_reference_or_invalid_region(data):
    d=Decoder();anchor(d)
    with pytest.raises(ValueError):d.restore(data)
    assert d.last==1


def test_expire_and_plain_jpeg():
    d=Decoder();anchor(d);d.created-=90;d.expire()
    assert d.reference is None
    anchor(d)
    raw=jpeg(64,64,"black")
    assert d.for_question(raw)==(raw,None) and d.reference is None


@JDK
def test_real_java_three_methods_and_audit(tmp_path):
    folder=tmp_path/"本机检查"
    summary=run(folder)
    assert len(summary)==3 and all(row["帧数"]==18 for row in summary)
    assert summary[2]["图像总字节"]<summary[1]["图像总字节"]<summary[0]["图像总字节"]
    assert summary[2]["小目标误差中位数"]<summary[1]["小目标误差中位数"]
    batches=collect_batches(tmp_path)
    assert len(batches)==1 and batches[0].state=="逐帧复核"
    rows=batches[0].details
    assert [r["帧型"] for r in rows[12:18]]==["整图","复用","局部","分块","复用","整图"]
    assert [rows[16][k] for k in ("水平偏移","垂直偏移")]==["2","-1"]
    for field,value in [("序号",4),("输入摘要","x"),("参考帧","99"),("图像字节","-1"),
                        ("传输至确认毫秒","nan"),("结果","中断")]:
        bad=rows.copy();bad[1]={**rows[1],field:value}
        with pytest.raises(ValueError):verify(bad)
    with pytest.raises(ValueError):verify(rows[:-1])
    path=batches[0].path
    path.write_bytes(b"".join(path.read_bytes().splitlines(keepends=True)[:7]))
    partial=collect_batches(tmp_path)[0]
    assert partial.state=="未完成" and len(partial.details)==6 and not partial.summary


@JDK
def test_real_java_live_photo_and_mixed_for_same_reference(tmp_path,monkeypatch):
    from 电脑端 import 混合传输
    import queue
    class FakeSpeech:
        def __init__(self,partial):self.q=queue.Queue()
        def finish(self):
            assert self.q.qsize()==5
            return "请检查画面"
    monkeypatch.setattr(混合传输,"Speech",FakeSpeech)
    seen=[]
    def answer(data,question):
        image=decode(data)
        assert question=="请检查画面"
        expected,_=source(0,len(seen))
        pixels=np.asarray(image)
        assert np.mean(np.abs(pixels.astype(float)-expected))<15
        seen.append(data.kind)
        yield "OK"
    report=run(tmp_path,live=True,ask=answer)
    assert seen==["整图","复用","局部","分块","复用","整图"]
    assert report.images.reference is None
    for path in tmp_path.iterdir():
        assert path.suffix in (".json",".jsonl",".csv")
        assert "请检查画面".encode() not in path.read_bytes()


def test_summary_only_and_invalid_input(tmp_path):
    d=tmp_path/"联测记录"
    d.mkdir()
    (d/"demo-配对汇总.csv").write_text("链路,策略,首字中位毫秒\n蓝牙,A,50\n",encoding="utf8")
    (d/"partial-压缩逐帧.csv").write_text("链路,方法\n蓝牙,自适应\n",encoding="utf8")
    batches=collect_batches(tmp_path)
    assert {b.state for b in batches}=={"未完成","仅汇总"}
