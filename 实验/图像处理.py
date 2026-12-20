"""在相同像素尺寸、相同 JPEG 上比较三种接收端处理方式。"""
import random,time,json
from io import BytesIO
from datetime import datetime
from statistics import median
from PIL import Image
from 电脑端.离线检查 import LocalOnly
from 电脑端.模型 import QWEN,VISION
from 电脑端.多帧传输 import FILTERS,enhance,Rebuilt
from 电脑端.识图 import Vision
from .核对结果 import ROOT,V,validate_visual,read
from .视觉测试 import grade,dump,filehash

def aggregate(rows):
    labels={r["编号"]:r for r in read(V/"题库.csv")}
    mapping={(int(r["长边"]),r["方法"],r["编号"]):r for r in rows}
    if len(rows)!=450 or len(mapping)!=450:raise ValueError("图像处理实验不完整或重复")
    out=[]
    for edge in (320,640,960):
        for method in FILTERS:
            answers=[mapping[edge,method,num] for num in labels]
            improved=lost=0
            for r in answers:
                n=r["编号"];label=labels[n]
                correct=grade(r["回答"],label["参考答案"])
                if (correct!=r["判定"] or r["问题"]!=label["问题"] or r["参考答案"]!=label["参考答案"]
                    or label["字节"+str(edge)]!=str(r["字节"])):raise ValueError("图像处理题库或判分不符")
                ref=mapping[edge,FILTERS[0],n]
                improved+=correct=="答对" and ref["判定"]!="答对"
                lost+=correct!="答对" and ref["判定"]=="答对"
            hit=sum(r["判定"]=="答对" for r in answers)
            out.append({"长边":edge,"方法":method,"题数":50,"答对":hit,"正确率%":2*hit,"纠正":improved,
                "变错":lost,"图像字节":sum(int(r["字节"]) for r in answers),
                "处理中位毫秒":round(median(float(r["处理毫秒"]) for r in answers),3)})
    return out

def run():
    guard=LocalOnly().start()
    labels=validate_visual()
    dest=ROOT/"联测记录"/("图像处理-"+datetime.now().strftime("%Y%m%d-%H%M%S"))
    dest.mkdir(parents=True)
    print(dest,flush=True)
    order=[(side,n,m) for side in (320,640,960) for n in labels for m in range(3)]
    random.Random(20261220).shuffle(order)
    rows=[]
    model=Vision()
    try:
        device=model.warmup()
        for edge,n,m in order:
            label=labels[n]
            p=V/str(edge)/(n+".jpg")
            with Image.open(p) as src:im=src.convert("RGB")
            start=time.perf_counter()
            new=enhance(im,m)
            cost=round((time.perf_counter()-start)*1000,4)
            out=BytesIO();new.save(out,"PNG",compress_level=1)
            value="".join(model.ask(Rebuilt(out.getvalue()),label["问题"])).strip()
            rows.append({"编号":n,"长边":edge,"方法":FILTERS[m],"问题":label["问题"],"参考答案":label["参考答案"],
                "回答":value,"判定":grade(value,label["参考答案"]),"字节":p.stat().st_size,"处理毫秒":cost})
            if len(rows)%25==0:
                dump(dest/"逐条.csv",rows)
                print(len(rows),flush=True)
    finally:model.close()
    table=aggregate(read(dest/"逐条.csv"))
    if guard.blocked:raise RuntimeError("存在外部请求")
    (dest/"条件.json").write_text(json.dumps({"设备":device,"抽样种子":20261220,"题库":filehash(V/"题库.csv"),
        "视觉模型":filehash(QWEN),"投影":filehash(VISION),"外网拦截":guard.blocked,
        "说明":"冻结单帧 JPEG。电脑端锐化或增强对比度，未重复有损编码。"},ensure_ascii=False,indent=2),encoding="utf8")
    dump(dest/"汇总.csv",table)
    print(table)
if __name__=="__main__":run()
