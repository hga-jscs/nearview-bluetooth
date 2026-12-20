"""固定 50 道题与 9 种合成提问。噪声只在内存混合，绝不采集麦克风。"""
import hashlib
import io
import json
import random
import wave
from datetime import datetime
from pathlib import Path
import numpy as np
from 电脑端.模型 import MODEL,QWEN,VISION
from 电脑端.离线检查 import LocalOnly
from 电脑端.识图 import Vision
from 电脑端.语音 import Speech
from .核对结果 import ROOT,ASSETS,read,validate_visual,validate_assets
from .语音对照 import normalize,distance
from .视觉测试 import grade,dump,filehash

NOISE={
    "人群交谈":("Babble_1.wav","b0a51acb7f1ed9410be5b8e4e3e9d3178a460de7542c9c563ff4516290e9720d"),
    "道路交通":("Traffic_1.wav","6965ebb2629e62c970b011056b9486046ed7214233521233db9b31057c032d3a")}
URL="https://raw.githubusercontent.com/microsoft/MS-SNSD/master/noise_train/"
def materials(download=False):
    result={}
    for kind,(name,digest) in NOISE.items():
        p=MODEL/"环境声"/name
        if download and not p.exists():
            import requests
            data=requests.get(URL+name,timeout=60);data.raise_for_status()
            if hashlib.sha256(data.content).hexdigest()!=digest:raise ValueError("环境声版本不符")
            p.parent.mkdir(exist_ok=True,parents=True)
            p.write_bytes(data.content)
        if filehash(p)!=digest:raise ValueError("请核对 MS-SNSD 录音")
        with wave.open(str(p)) as src:
            if src.getparams()[:3]!=(1,2,16000):raise ValueError("需要单声道 16 kHz PCM")
            result[kind]=np.frombuffer(src.readframes(src.getnframes()),"<i2")
    return result

def mix(data,noise,snr):
    x=np.frombuffer(data,"<i2").astype(float)
    n=np.asarray(noise,dtype=float)
    if x.size!=n.size:raise ValueError("长度不同")
    n=n-n.mean()
    if not np.any(n) or not np.any(x):raise ValueError("无声输入")
    n*=np.linalg.norm(x)/np.linalg.norm(n)*10**(-snr/20)
    y=x+n
    gain=min(1.,32000/max(1.,np.max(np.abs(y))))
    return np.rint(y*gain).astype("<i2").tobytes(),round(gain,6)

def transcribe(pcm):
    recog=Speech(lambda _:None,enhanced=True)
    for pos in range(0,len(pcm),640):recog.q.put(pcm[pos:pos+640])
    recog.q.put(None)
    try:return recog.finish(),recog.engine
    except ValueError as e:
        if "没有识别" not in str(e):raise
        return "","未识别"

def aggregate(clips,rows):
    ans=[]
    for kind,snr in dict.fromkeys((r["环境"],r["信噪比dB"]) for r in clips):
        def sel(data):return [r for r in data if (r["环境"],r["信噪比dB"])==(kind,snr)]
        rec=sel(clips);qs=sel(rows)
        chars=sum(len(normalize(r["问题"])) for r in rec)
        err=[distance(normalize(r["问题"]),normalize(r["转写"])) for r in rec]
        correct=sum(grade(r["回答"],r["参考答案"])=="答对" for r in qs)
        ans.append({"环境":kind,"信噪比dB":snr,"录音条件数":len(rec),"逐字一致":err.count(0),
                    "字错率%":round(100*sum(err)/chars,2),"题次":len(qs),"答对":correct,
                    "正确率%":round(100*correct/len(qs),2),"未识别题次":sum(not r["转写"] for r in qs)})
    return ans

def run():
    guard=LocalOnly().start()
    labels=validate_visual()
    index=validate_assets()
    noises=materials()
    dest=ROOT/"联测记录"/("环境噪声-"+datetime.now().strftime("%Y%m%d-%H%M%S"))
    dest.mkdir(parents=True)
    print(dest,flush=True)
    rng=random.Random(20261220)
    ids={}
    for num in labels:ids.setdefault(index["q"+num+".pcm"]["SHA256"],num)
    if len(ids)!=9:raise ValueError("录音数量变化")
    conditions=[("原始","无",0)]+[(k,str(v),rep) for k in noises for v in (20,10,0) for rep in (1,2,3)]
    clips=[];by_key={};offsets={}
    for kind,snr,rep in conditions:
        for digest,num in ids.items():
            raw=(ASSETS/("q"+num+".pcm")).read_bytes()
            start=0;gain=1.;pcm=raw
            if rep:
                n=noises[kind];size=len(raw)//2
                start=offsets.setdefault((kind,digest,rep),rng.randrange(len(n)-size))
                pcm,gain=mix(raw,n[start:start+size],int(snr))
            text,engine=transcribe(pcm)
            r={"环境":kind,"信噪比dB":snr,"片段":rep,"起始样点":start,"防削波增益":gain,
               "提问摘要":digest,"混音摘要":hashlib.sha256(pcm).hexdigest(),"问题":labels[num]["问题"],
               "转写":text,"识别器":engine}
            clips.append(r);by_key[kind,snr,rep,digest]=r
        dump(dest/"转写.csv",clips)
        print("已转写",len(clips),flush=True)
    model=Vision()
    rows=[];cache={}
    try:
        for kind,snr,rep in conditions:
            for num,q in labels.items():
                d=index["q"+num+".pcm"]["SHA256"]
                clip=by_key[kind,snr,rep,d]
                text=clip["转写"];key=(num,text)
                reused=key in cache
                if not reused:
                    cache[key]="".join(model.ask((ASSETS/("q"+num+".jpg")).read_bytes(),text)).strip() if text else ""
                value=cache[key]
                rows.append({**clip,"题号":num,"参考答案":q["参考答案"],"回答":value,
                             "判定":grade(value,q["参考答案"]),"复用相同图文":int(reused)})
            dump(dest/"逐题.csv",rows)
            print("完成",len(rows),"组，实际推理",sum(bool(k[1]) for k in cache),flush=True)
        device=model.model.device
    finally:model.close()
    table=aggregate(clips,rows)
    dump(dest/"汇总.csv",table)
    (dest/"条件.json").write_text(json.dumps({"设备":device,"输入":"原始合成提问和 MS-SNSD 两段真实环境录音的数字混音",
        "信噪比":"整段均方根，含停顿，峰值超过 32000 时同步缩放","声源":NOISE,"种子":20261220,
        "视觉模型":filehash(QWEN),"投影":filehash(VISION),"外网拦截":guard.blocked,
        "实际视觉推理次数":sum(bool(k[1]) for k in cache),"范围":"同图同转写只推理一次，未识别计漏答。未测真实麦克风。"},
        ensure_ascii=False,indent=2),encoding="utf8")
    if aggregate(read(dest/"转写.csv"),read(dest/"逐题.csv"))!=table or guard.blocked:raise ValueError("复算失败")
    print(table)
if __name__=="__main__":
    import sys
    if "--download" in sys.argv:materials(True)
    run()
