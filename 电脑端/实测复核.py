"""第一轮数据的只读复算。汇总与原始日志有差异时保留并提示。"""
import json
from statistics import median
from .能耗 import calculate,pairs
from .时钟同步 import fit,center,interpolate,calibrated
from .多帧传输 import GROUP, VOICE_GROUP, ITEM, COUNTS, ALL_METHODS
from .画面重建 import METHODS
from 实验.核对结果 import read

def data(path):
    return [json.loads(s) for s in path.read_text("utf8").splitlines() if s.strip()]

def mid(values):
    v=[float(x) for x in values if x not in ("",None)]
    return round(median(v),3) if v else ""

def compare(expected,actual):
    if any(actual.get(k)!=v for k,v in expected.items()):
        raise ValueError("记录与复算不一致")

def clocks(rows):
    details=[]
    for ix,row in enumerate(rows,1):
        check=fit(row["样本"])
        compare(dict(check,轮次=ix),row)
        details.append({"轮次":ix,"有效":bool(check["交集有效"] and check["独立复核相容"]),
                        "手机减电脑微秒":-check["电脑减手机微秒"],"半宽毫秒":check["半宽微秒"]/1000,
                        "最短往返毫秒":check["最短往返微秒"]/1000,"复核中点差毫秒":check["复核中点差微秒"]/1000})
    for i in range(1,len(rows)-1):
        x,y,z=rows[i-1:i+2]
        guess=interpolate(x,z,center(y))
        if details[i]["有效"] and guess is not None:
            details[i]["前次偏移残差微秒"]=abs(y["电脑减手机微秒"]-x["电脑减手机微秒"])
            details[i]["离线插值残差微秒"]=abs(y["电脑减手机微秒"]-guess)
    good=[r for r in details if r["有效"]]
    return [{"方法":"有效轮次","总轮数":len(rows),"有效轮数":len(good),
             "半宽中位毫秒":mid(r["半宽毫秒"] for r in good),
             "留出轮次":sum("离线插值残差微秒" in r for r in good),
             "前次偏移残差中位微秒":mid(r.get("前次偏移残差微秒") for r in good),
             "离线插值残差中位微秒":mid(r.get("离线插值残差微秒") for r in good),
             "最大半宽毫秒":max((r["半宽毫秒"] for r in good),default=""),
             "最短往返毫秒":min((r["最短往返毫秒"] for r in good),default="")}],details

def images(rows,sync=None):
    groups={};details=[]
    for r in rows:
        stamps=r["采集微秒"]
        voice=r.get("模式")=="语音" and "首音频微秒" in r
        counts=(1,2,3) if voice else COUNTS
        header=VOICE_GROUP if voice else GROUP
        if not (len(stamps)==len(r["各帧字节"])==len(r["帧型"])==r["帧数"] and r["帧数"] in counts
                and r["总字节"]==sum(r["各帧字节"])+header.size+len(stamps)*ITEM.size
                and r["压缩"] in ALL_METHODS and all(a<b for a,b in zip(stamps,stamps[1:]))):
            raise ValueError("帧数、时间顺序或字节总量不符")
        if "对时轮次" in r:
            if sync is not None:
                ref=sync[r["对时轮次"]-1]
                if not ref["独立复核相容"] or not ref["交集有效"]:raise ValueError("对时轮次无效")
                compare({"电脑减手机微秒":ref["电脑减手机微秒"],"对时半宽微秒":ref["半宽微秒"]},r)
            compare({"校正采集微秒":[s+r["电脑减手机微秒"] for s in stamps]},r)
        gaps=[round((b-a)/1000,2) for a,b in zip(stamps,stamps[1:])]
        d={"回答方式":r.get("回答方式","未记录"),"请求":r["请求"],"标记":r["标记"],"模式":r["模式"],"压缩":r["压缩"],"长边":r["长边"],
           "帧数":r["帧数"],"间隔毫秒":str(gaps),"处理":r["处理"],"总字节":r["总字节"],
           "收齐毫秒":r["收齐毫秒"],"首字毫秒":r["首字毫秒"],"全文毫秒":r["全文毫秒"],
           "编码毫秒":r.get("编码毫秒",""),"含准备首字毫秒":r.get("含准备首字毫秒",""),"帧型":" / ".join(r["帧型"]),"各帧字节":str(r["各帧字节"]),"采集微秒":str(stamps),
           "校正采集微秒":r.get("校正采集微秒",""),"对时轮次":r.get("对时轮次",""),
           "末帧至收齐毫秒":r.get("末帧采样至电脑收齐毫秒","") if r["标记"]=="现场" else ""}
        for field in ("首尾差异","各帧变化分数","放大帧序号"):
            d[field]=r.get(field,"")
        if sync:d["离线插值采集微秒"]=calibrated(sync,stamps) or ""
        details.append(d)
        if r["标记"]=="预热":continue
        key=tuple(r[k] for k in ("标记","模式","长边","帧数","计划间隔毫秒","处理"))
        key+=(r.get("回答方式","未记录"),)
        if r["标记"]=="对照":key+=tuple(stamps)
        groups.setdefault(key,{}).setdefault(r["压缩"],[]).append(r)
    table=[]
    for key,g in groups.items():
        complete=set(g)==set(METHODS) and len({len(v) for v in g.values()})==1
        ref=sum(r["总字节"] for r in g[METHODS[0]]) if key[0]=="对照" and complete else 0
        for method in ALL_METHODS:
            if method not in g:continue
            block=g[method]
            table.append({"方法":method,"标记":key[0],"模式":key[1],"长边":key[2],"帧数":key[3],
                          "间隔毫秒":key[4],"处理":key[5],"回答方式":key[6],"次数":len(block),
                          "平均字节":round(sum(r["总字节"] for r in block)/len(block),2),
                          "节省%":round(100*(1-sum(r["总字节"] for r in block)/ref),2) if ref else "",
                          **{k+"中位毫秒":mid(r[k+"毫秒"] for r in block) for k in ("收齐","首字","全文")},
                          "编码中位毫秒":mid(r.get("编码毫秒") for r in block),
                          "含准备首字中位毫秒":mid(r.get("含准备首字毫秒") for r in block),
                          "首条请求":block[0]["请求"]})
    return table,details

def power(rows,shots):
    details=[]
    for r in rows:
        if r["total"]!=len(r["原始"]) or r["load"]!=(r["count"]>0):raise ValueError("电池记录长度不符")
        check=calculate(r["原始"])
        # 旧版仅接受状态 3。本地重算允许未插电的状态 4，同时保留原判。
        if r["状态"]!="非纯放电，剔除" or any(x[3]!=0 for x in r["原始"]):
            compare(check,r)
        if r["load"]:
            group=[s for s in shots if r["first"]<=s["请求"]<r["first"]+r["count"] and s["标记"]=="对照"]
            if (len(group)!=r["count"] or len({tuple(s["采集微秒"]) for s in group})!=1 or
                    any(sum(s["压缩"]==m for s in group)*3!=len(group) for m in METHODS)):
                raise ValueError("测量窗口与同源三种压缩记录不匹配")
        details.append({"组":r["pair"],"任务":"连续问答" if r["load"] else "持续取景",
                        "次数":r["count"],"首条请求":r["first"],"首次判定":r["状态"],**check})
    return [dict(方法=f"第 {r['组']} 组",**r) for r in pairs([{**r,**calculate(r["原始"])} for r in rows])],details

def voices(rows):
    table=[]
    for name in dict.fromkeys((r.get("音色","系统中文"),r.get("语速"),r["静音检测"]) for r in rows):
        part=[r for r in rows if (r.get("音色","系统中文"),r.get("语速"),r["静音检测"])==name]
        ok=[r for r in part if r["手机已装载"]]
        table.append({"方法":name[0]+(" · 静音" if name[2] else " · 朗读"),"语速":name[1] or "默认",
                      "次数":len(part),"手机装载":len(ok),"合成中位毫秒":mid(r["合成毫秒"] for r in ok),
                      "发送至装载中位毫秒":mid(r["发送至手机装载确认毫秒"] for r in ok),
                      "请求至播放调用中位毫秒":mid(r.get("手机请求至播放调用毫秒") for r in ok)})
    return table,rows

def collect(root,make):
    for folder in (root/"联测记录",root/"联测记录/在线记录",root/"在线记录"):
        if not folder.is_dir():continue
        link="蓝牙 · Codex" if folder.name=="在线记录" else "蓝牙 · 本地"
        for kind in ("多帧","对时","能耗","朗读"):
            for path in folder.glob("*-"+kind+".jsonl"):
                batch=path.name.removesuffix("-"+kind+".jsonl")
                details=[]
                try:
                    rows=data(path)
                    if not rows:continue
                    if kind=="对时":summary,details=clocks(rows)
                    if kind=="多帧":
                        sync=data(folder/(batch+"-对时.jsonl"))
                        clocks(sync)
                        summary,details=images(rows,sync)
                    if kind=="能耗":summary,details=power(rows,data(folder/(batch+"-多帧.jsonl")))
                    if kind=="朗读":summary,details=voices(rows)
                    state="逐条复核" if kind!="朗读" else "装载记录"
                    if not summary or (kind=="能耗" and (len(summary)%3 or any(r["状态"]=="未完成" for r in summary))):
                        state="未完成"
                    elif kind=="能耗" and any("取景瓦" not in r for r in summary):state="读数不足"
                    elif kind=="对时" and not summary[0]["有效轮数"]:state="无有效对时"
                    def source(row):
                        method=row.get("回答方式")
                        if method in ("本地模型","API","Codex"):return "蓝牙 · "+method
                        return link if kind=="多帧" else "蓝牙"
                    yield make(batch,kind,path,[dict(链路=source(r),**r) for r in summary],details,state,
                               "已按原始记录复算。"+path.name if summary else "已记录预热，等待后续请求。")
                except (OSError,TypeError,ValueError,KeyError,IndexError,ArithmeticError) as e:
                    yield make(batch,kind,path,[],details,"需检查","可能仍在写入。"+str(e)[:100])
    for kind in ("环境噪声","朗读对照","图像处理","关键帧对照","多帧理解"):
        for path in (root/"联测记录").glob(kind+"-*/汇总.csv"):
            batch=path.parent.name.removeprefix(kind+"-")
            details=[]
            try:
                if kind=="环境噪声":
                    from 实验.环境噪声 import aggregate
                    details=read(path.parent/"逐题.csv")
                    clips=read(path.parent/"转写.csv")
                    computed=aggregate(clips,details)
                    from 实验.关键词复核 import compare as compare_terms
                    keywords,_=compare_terms(clips,details)
                else:
                    if kind=="朗读对照":
                        from 实验.朗读对照 import aggregate
                    elif kind=="多帧理解":
                        from 实验.多帧理解 import aggregate
                    elif kind=="关键帧对照":
                        from 实验.关键帧对照 import aggregate
                    else:
                        from 实验.图像处理 import aggregate
                    details=read(path.parent/"逐条.csv")
                    computed=aggregate(details)
                if read(path)!=[{k:str(v) for k,v in r.items()} for r in computed]:raise ValueError("汇总与原始记录不符")
                if kind=="环境噪声":
                    computed=keywords
                    for r in computed:r["方法"]=r["环境"]+(" "+r["信噪比dB"]+" dB" if r["信噪比dB"]!="无" else "")
                if kind=="多帧理解":
                    for r in computed:r["方法"]=f'{r["长边"]} px / {r["帧数"]} 帧'
                if kind=="关键帧对照":
                    for r in computed:r["方法"]=f'{r["帧数"]} 帧 / {r["间隔毫秒"]} ms'
                yield make(batch,kind,path,[dict(链路="本机对照",**r) for r in computed],details,"逐条复核",
                           "已从明细复算全部条件。"+path.parent.name)
            except (OSError,ValueError,KeyError,TypeError,IndexError,ArithmeticError) as e:
                yield make(batch,kind,path,[],details,"需检查",str(e)[:100])
