"""对相同题图的净损失做配对核查。关键词保留要求原词出现，不猜测近音词语义。"""
from collections import Counter
from pathlib import Path
from .环境噪声 import normalize,grade,aggregate,read,dump,ROOT

def terms(question):
    s=normalize(question)
    if "从上到下" in s:
        return ("从上到下",next(v for v in ("第一个","第二个","第三个") if v in s),"长方形","颜色")
    if "长方形位于" in s:return (s[:2],"长方形","位置","上中下")
    if "物资编号" in s:return ("物资编号","四位数字")
    if "仓库代码" in s:return ("仓库代码","四个","大写英文字母")
    if "圆点" in s:return ("几个","蓝色","圆点")
    raise ValueError("未知问题，需补充判定词")

def verify(clips,rows):
    idx={};cache={};base={}
    for c in clips:
        key=c["环境"],c["信噪比dB"],str(c["片段"]),c["提问摘要"]
        if key in idx:raise ValueError("重复转写记录")
        idx[key]=c
    seen=set()
    for r in rows:
        k=r["环境"],r["信噪比dB"],str(r["片段"])
        c=idx[k+(r["提问摘要"],)]
        if any(r[f]!=v for f,v in c.items()):raise ValueError("转写记录不符")
        key=k+(r["题号"],)
        if key in seen or grade(r["回答"],r["参考答案"])!=r["判定"]:raise ValueError("重复题次或判分不符")
        seen.add(key)
        if not r["转写"] and r["回答"]:raise ValueError("未识别却有回答")
        i=r["题号"],r["转写"]
        if int(r["复用相同图文"])!=int(i in cache) or cache.setdefault(i,r["回答"])!=r["回答"]:
            raise ValueError("推理复用记录不符")
        if k[0]=="原始":base[r["题号"]]=r
    if len(idx)!=171 or len(seen)!=950 or len(base)!=50:raise ValueError("条件不全")
    for r in rows:
        if any(base[r["题号"]][k]!=r[k] for k in ("参考答案","提问摘要","问题")):raise ValueError("原始组和噪声组题图标注不匹配")
    return base

def compare(clips,rows):
    base=verify(clips,rows)
    table=[];detail=[]
    for cond in aggregate(clips,rows):
        def matches(r):return all(r[k]==cond[k] for k in ("环境","信噪比dB"))
        rec=[r for r in clips if matches(r)]
        qs=[r for r in rows if matches(r)]
        if len(rec)!=(9 if cond["环境"]=="原始" else 27) or len(qs)*9!=50*len(rec):raise ValueError("组内数量异常")
        lost=restored=0
        for r in qs:
            a,b=base[r["题号"]]["判定"]=="答对",r["判定"]=="答对"
            lost+=a and not b
            restored+=b and not a
        absent=Counter();total=bad=0
        for r in rec:
            words=terms(r["问题"])
            missing=[k for k in words if k not in normalize(r["转写"])]
            total+=len(words)
            absent.update(missing)
            bad+=bool(missing)
            detail.append({**{k:r[k] for k in ("环境","信噪比dB","片段","问题","转写")},
                          "核对词":"、".join(words),"未原样保留":"、".join(missing)})
        table.append({**cond,"关键词总数":total,"未原样保留":sum(absent.values()),"有缺词录音":bad,
                      "原本答对后变错":lost,"原本未答对后答对":restored,
                      "缺词详情":" ".join(k+"×"+str(v) for k,v in absent.most_common())})
    return table,detail

def run(folder):
    table,detail=compare(read(folder/"转写.csv"),read(folder/"逐题.csv"))
    dump(folder/"关键词明细.csv",detail)
    dump(folder/"关键词汇总.csv",table)
if __name__=="__main__":
    import sys
    run(Path(sys.argv[1]) if len(sys.argv)>1 else max((ROOT/"联测记录").glob("环境噪声-*/汇总.csv")).parent)
