"""Android 电池端估计。充电、异常单位、采样不足、时间断档都不能当零功耗。"""
from statistics import median
from .时钟同步 import record

def calculate(samples):
    t=[s[0] for s in samples]
    if len(t)<2 or t[-1]-t[0]<8_000_000:return {"状态":"采样不足"}
    duration=(t[-1]-t[0])/1e6
    base={"时长秒":round(duration,4),"样本":len(t)}
    if any(x[3]!=0 or x[4] not in (3,4) for x in samples):return dict(base,状态="非纯放电，剔除")
    if any(not 2500<=s[2]<=5000 for s in samples):return dict(base,状态="电压无效")
    if any(not 0<b-a<=2_500_000 for a,b in zip(t,t[1:])):return dict(base,状态="采样间隔异常")
    # 仅用可解释的微安读数。部分厂商放电为正，单独记录极性，不把正负交替强取绝对值。
    # Android 的 plugged=0 表示电池供电。部分 MIUI 版本返回 NOT_CHARGING (4)。
    # 同一窗口取刷新次数最多的合法通道，并列优先标准接口。仅使用普通应用可读的电流。
    choices=[]
    sources=[(1,"电池服务" if not samples[0][7] else "只读电流节点"),(8,"电池节点"),(9,"电量计节点")]
    for col,name in sources:
        if col==1 and len({s[7] for s in samples})!=1:continue
        if any(len(s)<=col for s in samples):continue
        current=[s[col] for s in samples]
        if not all(1000<=abs(i)<=8_000_000 for i in current) or min(current)<0<max(current):continue
        updates=[i for i in range(1,len(t)) if current[i]!=current[i-1]]
        if len(updates)<2:continue
        choices.append((name,current,updates))
    if choices:
        name,currents,updates=max(choices,key=lambda x:len(x[2]))
        watts=[abs(i)*s[2]*1e-9 for i,s in zip(currents,samples)]
        base["电流更新次数"]=len(updates)
        segments=[t[0]]+[t[i] for i in updates]+[t[-1]]
        base["最长保持秒"]=round(max(b-a for a,b in zip(segments,segments[1:]))/1e6,3)
        if base["最长保持秒"]>5:
            # 无法获知厂商电量计的平均周期。舍弃继承前一阶段的首个滞留值。
            # 对窗口内新上报的不同读数求均值，仅作为低频估计，不伪造高频样本。
            joules=duration*sum(watts[i] for i in updates)/len(updates)
            origin=name+"低频估计"
        else:
            joules=sum((u+v)/2*(b-a)/1e6 for u,v,a,b in zip(watts,watts[1:],t,t[1:]))
            origin=name+"电流积分"
        if currents[0]>0:origin+="（反向极性）"
    elif samples[0][6]>samples[-1][6]>0:
        joules=(samples[0][6]-samples[-1][6])*3.6e-6
        origin="电量计能量差"
    elif samples[0][5]>samples[-1][5]>0:
        joules=(samples[0][5]-samples[-1][5])*median(s[2] for s in samples)*3.6e-6
        origin="电量计电荷差"
    else:return dict(base,状态="无可靠电池读数")
    if not 0.03<=joules/duration<=25:return dict(base,状态="电流单位或幅值异常")
    return dict(base,状态="可估计",来源=origin,平均瓦=round(joules/duration,6),能耗焦耳=round(joules,6))

def receive_meter(report,obj,previous):
    keys=("run","pair","first","count","start","offset","total")
    if (not all(type(obj.get(k)) is int and 0<=obj[k]<2**62 for k in keys)
        or not 1<=obj["pair"]<=3 or type(obj.get("load")) is not bool
        or not 1<=obj["total"]<=4000 or obj["count"]>300
        or obj["load"]!=(obj["count"]>0)
        or obj["load"] and obj["first"]+obj["count"]-1!=previous):
        raise ValueError("功耗窗口无效")
    data=obj.get("data")
    if not isinstance(data,list) or not 1<=len(data)<=24 or any(
        not isinstance(s,list) or len(s) not in (8,10) or any(type(x)!=int or abs(x)>2**63 for x in s) for s in data):
        raise ValueError("电池读数无效")
    meta={k:obj[k] for k in (*keys,"load") if k!="offset"}
    if not obj["offset"]:report.meter=(meta,[])
    info,rows=getattr(report,"meter",(None,[]))
    if info!=meta or obj["offset"]!=len(rows) or len(rows)+len(data)>obj["total"]:
        raise ValueError("功耗分片不连续")
    if len({len(s) for s in data}|({len(rows[0])} if rows else set()))!=1:raise ValueError("测量格式发生变化")
    rows.extend(data)
    if len(rows)==obj["total"]:
        result={**meta,**calculate(rows)}
        record(report,"能耗",{**result,"原始":rows})
        report.meter=(None,[])
        return result

def pairs(rows):
    out=[]
    for run in sorted({x["run"] for x in rows}):
        for pair in (1,2,3):
            group=[r for r in rows if r["run"]==run and r["pair"]==pair]
            if not group:continue
            r={"实验":run,"组":pair,"状态":"未完成"}
            if len(group)==2 and {g["load"] for g in group}=={True,False}:
                a,b=sorted(group,key=lambda x:x["load"])
                if a["状态"]!=b["状态"] or a["状态"]!="可估计":
                    r["状态"]="/".join(dict.fromkeys(x["状态"] for x in group))
                elif a["来源"]!=b["来源"]:r["状态"]="两段传感器不同"
                else:
                    extra=(b["平均瓦"]-a["平均瓦"])*b["时长秒"]/b["count"]
                    r.update({"状态":"可估计" if extra>0 else "差异未检出","来源":a["来源"],
                              "次数":b["count"],"取景瓦":a["平均瓦"],"问答瓦":b["平均瓦"],
                              "每次增量焦耳":round(extra,4)})
            out.append(r)
    return out
