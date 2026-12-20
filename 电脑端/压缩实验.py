"""合成序列的跨端压缩实验。测量终点是接收端重建完成并确认，不含语音或模型。"""
import csv
import hashlib
import io
import math
import statistics
import struct
from pathlib import Path

import numpy as np
from PIL import Image

from .传输 import Kind as K, clock_us, receive, send, HEADER
from .画面重建 import Decoder, Frame, METHODS, TYPES, WIDTH, HEIGHT, unpack_jpeg

CASES=("首帧","静止","细节变化","分散变化","轻微平移","场景切换")
COUNT=54
TIMINGS=struct.Struct("!qq")


def source(repeat,case):
    """与 Java 分别实现同一生成规则，以 ARGB 摘要确认实际输入。"""
    y,x=np.ogrid[:HEIGHT,:WIDTH]
    a=np.maximum(0,x-(2 if case==4 else 0))
    b=np.minimum(HEIGHT-1,y+int(case==4))
    texture=(a*37+b*17+((a*b)>>3)+repeat*29)&31
    v=38+texture+((a//40+b//40)%2)*27
    rgb=np.stack((v,v+21,v+42),axis=2).astype(np.uint8)
    rgb[(a>=80)&(a<400)&(b>=130)&(b<510)]=(237,239,245)
    rgb[(a>=144)&(a<336)&(b>=252)&(b<388)]=(48,82,216)
    if case==2:
        rgb[285:291,210:214]=255
    elif case==3:
        rgb[68:116,34:90]=(255,179,32)
        rgb[546:608,382:436]=(255,179,32)
    elif case==5:
        rgb[:]=texture[:,:,None]+[212,129,63]
    argb=np.full((HEIGHT,WIDTH,4),255,np.uint8)
    argb[:,:,1:]=rgb
    return rgb,hashlib.sha256(argb).hexdigest()


def metrics(pixels,expected,case):
    error=pixels.astype(np.float32)-expected
    mse=float(np.mean(error**2))
    peak=round(10*math.log10(255**2/mse),3) if mse else "无损"
    local=round(float(np.mean(np.abs(error[285:291,210:214]))),3) if case==2 else ""
    return peak,local


def summarize(rows):
    if len(rows)!=COUNT:raise ValueError("压缩对照未完成")
    for i,row in enumerate(rows):
        if (int(row["序号"])!=i+1 or int(row["重复"])!=1+i//18 or row["场景"]!=CASES[i%6]
            or row["方法"]!=METHODS[(i//18+i//6)%3] or row["批次"]!=rows[0]["批次"]
            or row["链路"]!=rows[0]["链路"] or row["结果"]!="通过"):
            raise ValueError("压缩对照顺序或批次不符")
    for case in range(6):
        for repeat in range(3):
            group=[r for r in rows if r["场景"]==CASES[case] and int(r["重复"])==repeat+1]
            if len({r["输入摘要"] for r in group})!=1:raise ValueError("三种方式没有使用相同的输入")
    result=[]
    for method in METHODS:
        group=[r for r in rows if r["方法"]==method]
        total=sum(int(r["图像字节"]) for r in group)
        if not result:base=total
        def median(key):
            return round(statistics.median(float(r[key]) for r in group if r[key]!=""),3)
        result.append({"批次":group[0]["批次"],"链路":group[0]["链路"],"方法":method,"帧数":len(group),
            "图像总字节":total,"上行总字节":sum(int(r["上行字节"]) for r in group),
            "图像节省百分比":round(100*(1-total/base),2),"编码中位毫秒":median("编码毫秒"),
            "重建中位毫秒":median("重建毫秒"),"传输至确认中位毫秒":median("传输至确认毫秒"),
            "编码至确认中位毫秒":median("编码至确认毫秒"),
            "平均峰值信噪比":round(statistics.mean(float(r["峰值信噪比"]) for r in group),3)
                if all(r["峰值信噪比"]!="无损" for r in group) else "含无损帧",
            "小目标误差中位数":median("小目标误差")})
    return result


def verify(rows):
    result=summarize(rows)
    sources={}
    first=int(rows[0]["请求"])
    last_key=0
    for index,row in enumerate(rows):
        case=index%6
        key=(index//18,case)
        if key not in sources:sources[key]=source(*key)[1]
        n=int(row["图像字节"])
        fields=(float(row["编码毫秒"]),float(row["传输至确认毫秒"]),float(row["重建毫秒"]),float(row["编码至确认毫秒"]))
        if (sources[key]!=row["输入摘要"] or not 0<n<=2097152 or int(row["请求"])!=first+index
                or int(row["上行字节"])<=n or any(not math.isfinite(x) or x<0 for x in fields)
                or fields[0]+fields[1]>fields[3]+.002 or row["帧型"] not in TYPES):
            raise ValueError("压缩输入、长度或计时异常")
        if row["帧型"]=="整图":
            if int(row["参考帧"])!=0:raise ValueError("关键帧不应引用旧帧")
            last_key=index+1
        elif case==0 or int(row["参考帧"])!=last_key or row["方法"]==METHODS[0]:
            raise ValueError("差分引用错误")
    return result


def save(path,rows,append=False):
    with path.open("a" if append else "w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=rows[0])
        if f.tell()==0:writer.writeheader()
        writer.writerows(rows)


class CompressionTrial:
    def __init__(self,folder,batch,source_name):
        self.folder=Path(folder)
        self.batch=batch
        self.source=source_name
        self.rows=[]
        self.decoder=Decoder()

    def receive_frame(self,conn,req,meta,header_size,event):
        index=meta.get("index")
        size=meta.get("length")
        encode=meta.get("encode")
        method=meta.get("method")
        if (type(index)!=int or not 0<=index<COUNT or type(method)!=int or method!=(index//18+index//6)%3
                or type(encode)!=int or not 0<=encode<=45000000 or type(size)!=int or not 0<size<=2*1024**2):
            raise ValueError("压缩计划参数错误")
        if index==0:
            self.rows=[]
            self.name=f"{self.batch}-{req:04d}"
        if index!=len(self.rows):raise ValueError("压缩回放不连续")
        case=index%6
        if case==0:self.decoder.clear()
        data=bytearray()
        seq=0
        while len(data)<size:
            k,r,i,b=receive(conn)
            if (k,r,i)!=(K.DATA,req,seq) or len(b)!=min(1024,size-len(data)):
                raise ValueError("压缩分片错误")
            data.extend(b)
            seq+=1
        if receive(conn)!=(K.END,req,seq,b"") or hashlib.sha256(data).hexdigest()!=meta.get("sha256"):
            raise ValueError("压缩帧校验失败")
        started=clock_us()
        if method==0:
            frame=Frame(unpack_jpeg(bytes(data),WIDTH,HEIGHT),0,0,index+1,0,blocks=300)
        else:
            frame=self.decoder.restore(bytes(data))
            if frame.method!=method or frame.number!=index+1:
                raise ValueError("压缩方式或帧号与计划不符")
        decode=clock_us()-started
        send(conn,K.READY,req)
        k,r,i,timing=receive(conn)
        if (k,r,i)!=(K.RESULT,req,0) or len(timing)!=TIMINGS.size:
            raise ValueError("缺少编码耗时")
        ready,elapsed=TIMINGS.unpack(timing)
        if not 0<=ready<=elapsed<=90000000 or encode+ready>elapsed+1:
            raise ValueError("压缩计时不一致")
        original,digest=source(index//18,case)
        if digest!=meta.get("source"):raise ValueError("合成输入与标准不符")
        peak,local=metrics(frame.pixels,original,case)
        row={"批次":self.name,"链路":self.source,"请求":req,"序号":index+1,"重复":index//18+1,
             "场景":CASES[case],"方法":METHODS[method],"帧型":TYPES[frame.kind],"参考帧":frame.base,
             "水平偏移":frame.dx,"垂直偏移":frame.dy,"块数":frame.blocks,"图像字节":size,
             "上行字节":size+header_size+(seq+2)*HEADER.size,"编码毫秒":encode/1000,"重建毫秒":decode/1000,
             "传输至确认毫秒":ready/1000,"编码至确认毫秒":elapsed/1000,"峰值信噪比":peak,"小目标误差":local,
             "输入摘要":digest,"传输摘要":meta["sha256"],"结果":"通过"}
        self.rows.append(row)
        save(self.folder/(self.name+"-压缩逐帧.csv"),[row],True)
        if index==COUNT-1:
            save(self.folder/(self.name+"-压缩汇总.csv"),summarize(self.rows))
        send(conn,K.DONE,req)
        if event:
            preview=io.BytesIO()
            Image.fromarray(frame.pixels).save(preview,"PNG",compress_level=1)
            event("compression",(row,preview.getvalue()))
