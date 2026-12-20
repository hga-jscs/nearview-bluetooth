"""离线合成对照。只保存固定句子的音频文件，不调用扬声器。"""
from datetime import datetime
from statistics import median
import time, wave, random
from .核对结果 import ROOT, read
from .视觉测试 import dump
from 电脑端.离线朗读 import synthesize
from 电脑端.自然朗读 import generate, warm, spoken
from 电脑端.精听 import transcribe

TEXTS={"数字":"7","编号":"编号是 0826。","短语":"蓝色的杯子。","整句":"桌子上有两本书，右边那本是蓝色的。"}
SPEED={"系统中文":None,"舒缓":.9,"标准":1.0,"轻快":1.12}

def aggregate(rows):
    out=[]
    for name in SPEED:
        part=[r for r in rows if r["音色"]==name]
        if sorted((r["类型"],int(r["轮次"])) for r in part)!=sorted((k,i) for i in range(1,4) for k in TEXTS):
            raise ValueError("朗读对照组不完整")
        out.append({"方法":name,"次数":len(part),"合成中位毫秒":round(median(float(r["合成毫秒"]) for r in part),2),
                    **{k+"毫秒":round(median(float(r["合成毫秒"]) for r in part if r["类型"]==k),2) for k in TEXTS},
                    "整句音频秒":round(median(float(r["时长秒"]) for r in part if r["类型"]=="整句"),2)})
    if len(rows)!=48:raise ValueError("朗读样本行数异常")
    return out

def run():
    folder=ROOT/"联测记录"/("朗读对照-"+datetime.now().strftime("%Y%m%d-%H%M%S"))
    folder.mkdir(parents=True)
    print(folder,flush=True)
    warm()
    for fn in (generate,synthesize):
        if not fn("测试。"):raise RuntimeError("音色不可用 "+fn.__name__)
    rng=random.Random(168)
    rows=[]
    for rep in range(1,4):
        order=[(n,k) for n in SPEED for k in TEXTS]
        rng.shuffle(order)
        for name,kind in order:
            text=TEXTS[kind]
            speed=SPEED[name]
            t=time.perf_counter()
            pcm=synthesize(text) if speed is None else generate(text,speed)
            ms=(time.perf_counter()-t)*1000
            if not pcm:raise RuntimeError("合成失败 "+name+kind)
            filename=""
            if rep==1:
                filename=kind+"-"+name+".wav"
                with wave.open(str(folder/filename),"wb") as f:
                    f.setparams((1,2,16000,0,"NONE","NONE"))
                    f.writeframes(pcm)
            rows.append({"音色":name,"类型":kind,"轮次":rep,"显示文字":text,"输入文字":spoken(text) if speed else text,
                         "合成毫秒":round(ms,3),"时长秒":round(len(pcm)/32000,4),"首轮样音":filename,"样音复听转写":""})
        dump(folder/"逐条.csv",rows)
    for row in rows:
        if not row["首轮样音"]:continue
        with wave.open(str(folder/row["首轮样音"]),"rb") as f:
            row["样音复听转写"]=transcribe(f.readframes(f.getnframes()))
    dump(folder/"逐条.csv",rows)
    result=aggregate(read(folder/"逐条.csv"))
    dump(folder/"汇总.csv",result)
    print(result)
if __name__=="__main__":run()
