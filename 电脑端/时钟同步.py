"""所有时刻为单调时钟读数（微秒）。只校正实验时间戳，不修改系统时间。"""
import json
import struct
from .传输 import clock_us, send, Kind

COUNT=9
def fit(samples):
    if len(samples)!=COUNT:raise ValueError("对时样本不完整")
    bounds=[]
    for t1,t2,t3,t4 in samples:
        # 在单次测量内假定偏移稳定。两向时延非负，不强行假定两向对称。
        lo,hi=t3-t4,t2-t1
        if not (0<=t3-t2<=t4-t1<=8_000_000):raise ValueError("对时读数无效")
        bounds.append((lo,hi))
    left=max(s[0] for s in bounds[:-1])
    right=min(s[1] for s in bounds[:-1])
    ok=left<=right
    if not ok:left,right=min(bounds[:-1],key=lambda x:x[1]-x[0])
    offset=(left+right)//2
    radius=max(offset-left,right-offset)
    a,b=bounds[-1]
    return {"电脑减手机微秒":offset,"半宽微秒":radius,"交集有效":ok,
            "独立复核相容":a<=right and b>=left,"最短往返微秒":min(y-x for x,y in bounds[:-1]),
            "复核中点差微秒":(a+b)//2-offset,"样本":samples}

def center(row):
    probes=row["样本"][:-1]
    return sum(a+d for a,b,c,d in probes)/(2*len(probes))

def interpolate(left,right,t):
    """只在两个相邻有效测量间做离线内插。偏移变化在这个短区间内近似线性。"""
    if not all(r["交集有效"] and r["独立复核相容"] for r in (left,right)):return None
    start,end=center(left),center(right)
    if not (start<=t<=end and 0<end-start<=150_000_000):return None
    alpha=(t-start)/(end-start)
    return round((1-alpha)*left["电脑减手机微秒"]+alpha*right["电脑减手机微秒"])

def calibrated(rows,times):
    out=[]
    for t in times:
        for left,right in zip(rows,rows[1:]):
            shift=interpolate(left,right,t)
            if shift is not None:
                out.append(t+shift)
                break
        else:return []
    return out

def record(report,name,d):
    with (report.folder/(report.batch+"-"+name+".jsonl")).open("a",encoding="utf8") as f:
        f.write(json.dumps(d,ensure_ascii=False,separators=(",",":"))+"\n")

class Clock:
    def __init__(self):
        self.frames=[]
        self.latest=None
        self.round=0

    def packet(self,conn,report,kind,n,data,received,event):
        if kind==Kind.SYNC:
            if n!=len(self.frames) or n>=COUNT or len(data)!=8:raise ValueError("对时探针顺序错误")
            start=struct.unpack("!q",data)[0]
            if not 0<start<2**60:raise ValueError("对时时间戳无效")
            self.frames.append((start,received,clock_us()))
            send(conn,Kind.SYNC,0,n,struct.pack("!3q",*self.frames[-1]))
            return
        if n!=COUNT or len(self.frames)!=n or len(data)!=8*n:raise ValueError("对时确认不完整")
        samples=[(*v,end) for v,end in zip(self.frames,struct.unpack("!9q",data))]
        self.frames.clear()
        out=fit(samples)
        self.round+=1
        out["轮次"]=self.round
        self.latest=out
        record(report,"对时",out)
        send(conn,Kind.SYNC_END,0,n,struct.pack("!qq?",out["电脑减手机微秒"],out["半宽微秒"],
             out["交集有效"] and out["独立复核相容"]))
        event("clock",out)

    def convert(self,times):
        d=self.latest
        if not d or not d["交集有效"] or not d["独立复核相容"]:return {}
        # 间隔过长或者发生休眠后不外推。半宽只描述探针测量时的约束。
        if abs(times[-1]-d["样本"][-1][-1])>70_000_000:return {}
        return {"对时轮次":self.round,"电脑减手机微秒":d["电脑减手机微秒"],"对时半宽微秒":d["半宽微秒"],
                "校正采集微秒":[v+d["电脑减手机微秒"] for v in times]}
