"""在已知顺序的颜色卡上验证模型是否能用到首帧；同时测固定分辨率下的帧数开销。"""
from datetime import datetime
import time,statistics,random
from PIL import Image,ImageDraw
from .核对结果 import ROOT,read
from .视觉测试 import dump,grade
from 电脑端.识图 import Vision
from 电脑端.离线检查 import LocalOnly
from 电脑端.画面重建 import Rebuilt

COLORS={"红":"#e53529","蓝":"#206ddd","黄":"#f4d92b","绿":"#12904a"}

def card(color,edge):
    w=edge*3//4
    im=Image.new("RGB",(w,edge),"white")
    ImageDraw.Draw(im).rectangle((w//6,edge//4,w*5//6,edge*3//4),fill=COLORS[color])
    return im

def query(model,n,take,edge,rotate):
    keys=list(COLORS)
    sequence=(keys[rotate:]+keys[:rotate])[:n]
    prompt="第一个画面" if take==0 else "最后一个画面"
    payload=Rebuilt(b"")
    payload.frames=[card(x,edge) for x in sequence]
    payload.times=[500000*(i+1) for i in range(n)]
    start=time.perf_counter()
    first=None;answer=""
    for token in model.ask(payload,prompt+"中央的长方形是什么颜色？只回答颜色。"):
        if first is None:first=(time.perf_counter()-start)*1000
        answer+=token
    return {"长边":edge,"帧数":n,"顺序":"、".join(sequence),"问法":prompt,"预期":sequence[take],"回答":answer.strip(),
            "判定":grade(answer,sequence[take]),"首字毫秒":round(first,2)}

def run():
    guard=LocalOnly().start();model=Vision()
    out=ROOT/"联测记录"/("多帧理解-"+datetime.now().strftime("%Y%m%d-%H%M%S"))
    out.mkdir(parents=True)
    print(out,flush=True)
    order=[(n,t,640,i) for i in range(4) for t in (0,-1) for n in (2,3,4)]
    random.Random(1307).shuffle(order)
    rows=[]
    try:
        model.warmup()
        query(model,2,-1,320,0)
        for args in order+[(4,0,960,0),(4,-1,960,1)]:
            rows.append(query(model,*args))
            if len(rows)%6==0:dump(out/"逐条.csv",rows)
    finally:model.close()
    if guard.blocked:raise RuntimeError("存在外部请求")
    dump(out/"逐条.csv",rows)
    table=aggregate(rows)
    dump(out/"汇总.csv",table)
    print(table,flush=True)

def aggregate(rows):
    if len(rows)!=26:raise ValueError("多帧理解题数不符")
    for r in rows:
        seq=r["顺序"].split("、")
        target=seq[0] if r["问法"]=="第一个画面" else seq[-1]
        if len(seq)!=int(r["帧数"]) or r["预期"]!=target or r["判定"]!=grade(r["回答"],target):
            raise ValueError("多帧顺序或判分不符")
    table=[]
    for n,e in ((2,640),(3,640),(4,640),(4,960)):
        g=[r for r in rows if int(r["长边"])==e and int(r["帧数"])==n]
        if any(sum(x["问法"]==q for x in g)!=(4 if e==640 else 1) for q in ("第一个画面","最后一个画面")):
            raise ValueError("缺少首帧或末帧对照")
        table.append({"长边":e,"帧数":n,"每类次数":len(g)//2,
            "首帧答对":sum(r["判定"]=="答对" and r["问法"]=="第一个画面" for r in g),
            "末帧答对":sum(r["判定"]=="答对" and r["问法"]=="最后一个画面" for r in g),
            "首字中位毫秒":round(statistics.median(float(r["首字毫秒"]) for r in g),2)})
    return table
if __name__=="__main__":run()
