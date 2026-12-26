"""只在同一连接、同套、同输入中做配对。所有差值先按重复相减，再汇总。"""
from collections import defaultdict
from statistics import quantiles
from .核对结果 import check, median, speed
from 电脑端.压缩实验 import CASES, METHODS

WAIT="松手至确认毫秒"
FIRST="电脑首包等待毫秒"
GAP="接收间隔P95毫秒"
TEXT="松手至首字毫秒"
END="松手至全文毫秒"
MEASURES=(WAIT,FIRST,GAP)
LOADS=[(k,s) for k in (40,120) for s in (1,3)]


def groups(rows,*keys):
    out=defaultdict(list)
    for row in rows:
        out[tuple(row[k] for k in keys)].append(row)
    return out


def delta(r, b, k):
    return round(float(r[k])-float(b[k]),3) if r.get(k,"")!="" and b.get(k,"")!="" else ""


def describe(a):
    if not a:return {}
    q=quantiles(a,n=4,method="inclusive") if len(a)>1 else a*3
    return dict(中位数=median(a),下四分位=round(q[0],3),上四分位=round(q[2],3),
                改善套数=sum(v<0 for v in a),完整套数=len(a))


def refs(rows):
    return dict(计划ID="、".join(dict.fromkeys(r["计划ID"] for r in rows)),
                有效数量=len(rows),原始文件="、".join(dict.fromkeys(r["原始文件"] for r in rows)),
                原始定位="、".join(str(r.get("请求",r.get("原始定位",""))) for r in rows))


def baseline(rows):
    result=[]
    for (plan,),run in groups(rows,"计划ID").items():
        for (size,),part in groups(run,"载荷字节").items():
            result.append(dict(**refs(part),载荷KiB=int(size)//1024,
                确认毫秒=speed(part,"手机收齐确认毫秒"),有效速率kbps=speed(part,"含确认有效速率kbps"),
                本套往返中位毫秒=speed(run,"手机往返毫秒"),本套往返次数=len(run)))
    return result


def scheduling(rows,window=False):
    cells,pairs,per_set,stable=[],[],[],[]
    for (plan,kb,sec),load in groups(rows,"计划ID","设定KiB","设定秒").items():
        key="窗口字节" if window else "策略"
        conf={"设定KiB":int(kb),"设定秒":int(sec)}
        same=groups(load,"重复","图像摘要","音频摘要")
        for (p,),part in groups(load,key).items():
            cells.append(dict(**refs(part),**conf,条件=int(p)//1024 if window else p,
                提前写入百分比=median([100*int(r["松手前已写图字节"])/int(r["图片字节"]) for r in part]),
                峰值字节=max(int(r["图片在途峰值"]) for r in part),
                **{k:speed(part,k) for k in MEASURES+("采集间隔P95毫秒","语音排队复算","接收最大间隔毫秒")}))
        contrasts=[(str(k*1024),"4096") for k in [2,4,8,16]] if window else ["DA","BA","CB","DC"]
        for a,b in contrasts:
            term=(str(int(a)//1024)+"−4 KiB") if window else a+"−"+b
            matched=[]
            for (rep,_,_),part in same.items():
                index={r[key]:r for r in part}
                check(len(index)==len(part),"配对键不唯一")
                if a not in index or b not in index:continue
                left,right=index[a],index[b]
                diff=dict(**refs([left,right]),**conf,对照=term,重复=int(rep),
                          **{k:delta(left,right,k) for k in MEASURES})
                diff["有效数量"]=1
                matched.append(diff)
            pairs.extend(matched)
            complete={m["重复"] for m in matched}==set(range(1,6)) and len(matched)==5 and all(r["套完整"] for r in load)
            per_set.append(dict(**refs(matched),**conf,对照=term,完整=complete,缺对数=5-len(matched),
                              **{k:speed(matched,k) if complete else "" for k in MEASURES}))
            per_set[-1].update(计划ID=plan,原始文件=load[0]["原始文件"])
    for (kb,sec,term),sets in groups(per_set,"设定KiB","设定秒","对照").items():
        good=[s for s in sets if s["完整"]]
        for metric in MEASURES:
            data=[s[metric] for s in good]
            mid=len(sets)//2
            stable.append(dict(**refs(good),设定KiB=kb,设定秒=sec,对照=term,指标=metric,
                缺对数=sum(s["缺对数"] for s in sets),各套值=" / ".join(str(s[metric]) if s["完整"] else "缺" for s in sets),
                前半程=median([s[metric] for s in sets[:mid] if s["完整"]]),
                后半程=median([s[metric] for s in sets[mid:] if s["完整"]]),**describe(data)))
    return cells,pairs,per_set,stable


def compression(rows):
    diffs=[]
    for (plan,scene,rep,digest),part in groups(rows,"计划ID","场景","重复","输入摘要").items():
        idx={r["方法"]:r for r in part}
        if len(idx)!=3:continue
        base=idx[METHODS[0]]
        for name in METHODS[1:]:
            r=idx[name]
            info=refs([r,base])
            info["有效数量"]=1
            diffs.append(dict(**info,场景=scene,重复=rep,方法=name,帧型=r["帧型"],
                 **{k:int(r[k]) for k in ("上行字节","图像字节")},
                 **{"整图"+k:int(base[k]) for k in ("上行字节","图像字节")},
                 **{k:r[k] for k in ("峰值信噪比","小目标误差","编码毫秒","传输至确认毫秒","重建毫秒","编码至确认毫秒")},
                 **{"整图"+k:base[k] for k in ("峰值信噪比","小目标误差","编码毫秒","传输至确认毫秒","重建毫秒","编码至确认毫秒")},
                 **{k+"差":delta(r,base,k) for k in ("编码毫秒","传输至确认毫秒","重建毫秒","编码至确认毫秒")}))
    summary=[]
    for (scene,name),part in groups(diffs,"场景","方法").items():
        def saved(k):
            return round(100*(1-sum(r[k] for r in part)/sum(r["整图"+k] for r in part)),3)
        lossy=[r for r in part if r["峰值信噪比"]!="无损"]
        summary.append(dict(**refs(part),场景=scene,方法=name,上行节省百分比=saved("上行字节"),
            图像节省百分比=saved("图像字节"),回退整图数=sum(r["帧型"]=="整图" and scene!="首帧" for r in part),
            无损帧=len(part)-len(lossy),有损信噪比=speed(lossy,"峰值信噪比"),
            **{k:speed(part,k) for k in ("编码毫秒差","传输至确认毫秒差","重建毫秒差","编码至确认毫秒差","小目标误差","整图小目标误差")}))
    return diffs,summary


def questions(rows,labels):
    from .视觉测试 import grade
    detail=[]
    for (num,),part in groups([dict(r,题号=r["样本"][1:3]) for r in rows],"题号").items():
        pair={r["策略"]:r for r in part}
        if set(pair)!={"A","D"}:continue
        a,d=pair["A"],pair["D"]
        check((a["图像摘要"],a["音频摘要"])==(d["图像摘要"],d["音频摘要"]),"配对输入不同")
        row=refs([d,a])
        row.update(题号=num,先行=part[0]["策略"],有效数量=1)
        for p,r in pair.items():
            row[p+"判定"]=grade(r["回放回答"],labels[num]["参考答案"])
            row[p+"确认后至首字毫秒"]=round(float(r[TEXT])-float(r[WAIT]),3)
            row[p+"请求"]=r["请求"]
        for m in (WAIT,TEXT,END):
            row[m]=delta(d,a,m)
        detail.append(row)
    summary=[]
    for prefix in ("全部","A","D"):
        part=[r for r in detail if prefix=="全部" or r["先行"]==prefix]
        if part:
            summary.append(dict(**refs(part),先行=prefix,**{p+"答对":sum(r[p+"判定"]=="答对" for r in part) for p in "AD"},
                **{m:speed(part,m) for m in (WAIT,TEXT,END)},首字更快=sum(r[TEXT]<0 for r in part),
                首字持平=sum(r[TEXT]==0 for r in part),首字更慢=sum(r[TEXT]>0 for r in part)))
    return detail,summary


def voice_pairs(rows):
    result=[]
    for (group,),part in groups(rows,"配对组").items():
        idx={r["条件"]:r for r in part}
        for a,b in ("JU","MJ"):
            if a in idx and b in idx:
                r=refs([idx[a],idx[b]])
                r.update(有效数量=1,配对组=group,对照=a+"−"+b,确认差毫秒=delta(idx[a],idx[b],WAIT))
                result.append(r)
    return result
