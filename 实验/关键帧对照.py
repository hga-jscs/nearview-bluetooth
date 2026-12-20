"""时间覆盖、重建偏差和字节的可重现对照。使用 Java 手机算法与桌面 JPEG，不计作手机测速。"""
import io,struct,subprocess,tempfile
from pathlib import Path
from datetime import datetime
from functools import lru_cache
import numpy as np
from .核对结果 import ROOT,read
from .视觉测试 import dump
from 电脑端.多帧传输 import restore_group
from 电脑端.画面重建 import METHODS
from 电脑端.压缩实验 import source
CASES=("静止","细节闪现","场景切换","局部移动")

@lru_cache(maxsize=4)
def base(frame):return source(1,frame)[0]

def expected(scene,age):
    frame=2 if scene==1 and age==500 else 5 if scene==2 and age>=1000 else 0
    rgb=base(frame)
    if scene==3:
        x=60+age//10
        rgb=rgb.copy();rgb[213:242,x:x+44]=[255,179,32]
    return rgb

def coverage(n,g,duration):
    # 固定 0 到 1500 ms 前（含端点），每 25 ms 放置一次事件的终止时刻。
    # 事件覆盖 [距现在的结束时间, 距现在的结束时间+持续时间)。
    end=range(0,1501,25)
    hit=sum(any(t<=i*g<t+duration for i in range(n)) for t in end)
    return round(100*hit/len(end),1)

def aggregate(rows):
    if len(rows)!=108:raise ValueError("关键帧对照不完整")
    out=[]
    for n in (2,3,4):
        for g in (250,500,1000):
            group=[r for r in rows if int(r["帧数"])==n and int(r["间隔毫秒"])==g]
            if {(r["场景"],r["方法"]) for r in group}!={(s,m) for s in CASES for m in METHODS}:
                raise ValueError("缺少场景或方法")
            sums=[sum(int(r["总字节"]) for r in group if r["方法"]==m) for m in METHODS]
            out.append({"帧数":n,"间隔毫秒":g,"回看毫秒":g*(n-1),"短事件覆盖%":coverage(n,g,250),
                        "半秒事件覆盖%":coverage(n,g,500),"整图总字节":sums[0],"复用总字节":sums[1],
                        "自适应总字节":sums[2],"自适应节省%":round(100*(1-sums[2]/sums[0]),2)})
    return out

def run():
    dest=ROOT/"联测记录"/("关键帧对照-"+datetime.now().strftime("%Y%m%d-%H%M%S"))
    src=ROOT/"手机端/app/src/main/java/campus/companion"
    files=[*(src/(x+".java") for x in ("Link","Mixed","FrameEncoder","FrameSeries","CompressionTrial")),
           ROOT/"测试/CompressionCheck.java",ROOT/"实验/KeyframeStudy.java"]
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["javac","-encoding","UTF-8","-d",tmp,*files],check=True,timeout=90)
        result=subprocess.run(["java","-Xmx256m","-XX:ActiveProcessorCount=1","-cp",tmp,
            "campus.companion.KeyframeStudy"],stdout=subprocess.PIPE,check=True,timeout=120)
    stream=io.BytesIO(result.stdout)
    rows=[]
    for n in (2,3,4):
        for gap in (250,500,1000):
            ages=list(range((n-1)*gap,-1,-gap))
            for case,scene in enumerate(CASES):
                for method in METHODS:
                    size,=struct.unpack("!I",stream.read(4))
                    p=restore_group(stream.read(size))
                    if p.method!=method or p.times!=[6_000_000-age*1000 for age in ages]:
                        raise ValueError("手机选帧与计划不符")
                    errors=[];detail=""
                    for im,age in zip(p.frames,ages):
                        error=np.abs(np.asarray(im).astype(np.int16)-expected(case,age))
                        errors.append(error.mean())
                        if case==1 and age==500:detail=round(float(error[285:291,210:214].mean()),2)
                    rows.append({"场景":scene,"帧数":n,"间隔毫秒":gap,"方法":method,"总字节":size,
                                 "各帧类型":"、".join(p.meta["帧型"]),"平均绝对误差":round(float(np.mean(errors)),3),
                                 "细节区域误差":detail})
    if stream.read():raise ValueError("画面组数量不符")
    dest.mkdir(parents=True)
    dump(dest/"逐条.csv",rows)
    dump(dest/"汇总.csv",aggregate(read(dest/"逐条.csv")))
    print(dest)
if __name__=="__main__":run()
