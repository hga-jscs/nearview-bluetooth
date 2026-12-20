"""随身助手联测，固定 16 字节大端头。内部时间统一用微秒，导出表格以毫秒为单位。"""
from pathlib import Path
from enum import IntEnum
import csv
import hashlib
import json
import statistics
import struct
import time

HEADER=struct.Struct("!HBBIII")
TIMES=struct.Struct("!4q")
MAGIC=0x5651
SIZES=(10,40,80,160)


class Kind(IntEnum):
    HELLO=1
    PING=2
    PONG=3
    BEGIN=4
    DATA=5
    END=6
    READY=7
    TEXT=8
    DONE=9
    ERROR=10
    RESULT=11
    AUDIO=12
    AUDIO_END=13
    IMG_BEGIN=14
    IMG_ACK=15
    CANCEL=16
    TRACE=17


def read_exact(conn, count):
    buf=bytearray()
    while len(buf)<count:
        chunk=conn.recv(count-len(buf))
        if not chunk:
            raise EOFError("手机断开连接")
        buf.extend(chunk)
    return bytes(buf)


def receive(conn):
    magic,version,kind,request,seq,size=HEADER.unpack(read_exact(conn,HEADER.size))
    if magic!=MAGIC or version!=1:
        raise ValueError("消息标识或版本不匹配")
    if size>(1024 if kind==Kind.DATA else 4096):
        raise ValueError("单包载荷超限")
    return Kind(kind),request,seq,read_exact(conn,size)


def send(conn,kind,request=0,seq=0,data=b""):
    conn.sendall(HEADER.pack(MAGIC,1,kind,request,seq,len(data))+data)


def metadata(data):
    obj=json.loads(data.decode("utf-8"))
    if type(obj) is not dict:
        raise ValueError("需要对象格式的控制消息")
    return obj


def device_info(obj):
    if type(obj.get("sdk")) is not int or not 21<=obj["sdk"]<=1000:
        raise ValueError("手机系统版本无效")
    for key in ("model","android"):
        if not isinstance(obj.get(key),str) or len(obj[key])>96:
            raise ValueError("设备信息无效")
    return {key:obj[key] for key in ("model","android","sdk")} | {"tts":obj.get("tts") is True}


def expected_payload(size,repeat):
    return bytes((i*37+(i>>8)+repeat*17)&255 for i in range(size))


def validate_begin(obj):
    kind,size,rep=obj.get("kind"),obj.get("length"),obj.get("repeat")
    if type(size) is not int or type(rep) is not int or not 0<size<=2*1024**2:
        raise ValueError("传输大小无效")
    if not isinstance(obj.get("sha256"),str) or len(obj["sha256"])!=64:
        raise ValueError("缺少内容摘要")
    if kind=="image":
        q=obj.get("question")
        if not isinstance(q,str) or not q.strip() or len(q)>180 or rep!=0:
            raise ValueError("问题无效")
    elif kind!="bulk" or size not in [k*1024 for k in SIZES] or not 1<=rep<=5:
        raise ValueError("未知样本")
    return kind,size,rep


def clock_us():
    return time.perf_counter_ns()//1000


def milliseconds(value):
    return "" if value<0 else round(value/1000,3)


COLUMNS=("时间","连接批次","请求编号","类别","轮次","载荷字节","收到字节","结果","手机往返毫秒",
         "手机收齐确认毫秒","手机首字毫秒","手机全文毫秒","电脑收包毫秒","电脑识图首字毫秒","含确认有效速率kbps")


class Recorder:
    def __init__(self,folder):
        self.folder=Path(folder)
        self.batch=time.strftime("%Y%m%d-%H%M%S")+f"-{time.time_ns()%1000000:06d}"
        self.rows=[]
        self.images=None

    def restore(self,data):
        if self.images is None:
            if data.startswith(b"NVF1"):raise ValueError("当前连接未启用差分画面")
            return data
        return self.images.for_question(data)[0]

    def device(self,info):
        self.folder.mkdir(parents=True,exist_ok=True)
        target=self.folder/"设备.json"
        target.write_text(json.dumps(info|{"最近连接":time.strftime("%Y-%m-%d %H:%M:%S")},
                                     ensure_ascii=False,indent=2),encoding="utf8")

    def record(self,row):
        self.rows.append(row.copy())
        self.folder.mkdir(parents=True,exist_ok=True)
        dest=self.folder/(self.batch+".csv")
        with dest.open("a",encoding="utf-8-sig",newline="") as f:
            out=csv.DictWriter(f,fieldnames=COLUMNS)
            if not f.tell():
                out.writeheader()
            out.writerow(row)
        if row["类别"]=="数据":
            self.summary()

    def summary(self):
        with (self.folder/(self.batch+"-汇总.csv")).open("w",encoding="utf-8-sig",newline="") as f:
            out=csv.writer(f)
            out.writerow(("大小KiB","成功","尝试","收齐确认中位毫秒","含确认有效速率中位kbps","往返中位毫秒"))
            for n in SIZES:
                group=[r for r in self.rows if r["类别"]=="数据" and r["载荷字节"]==n*1024]
                passed=[r for r in group if r["结果"]=="通过"]
                def middle(key):
                    return round(statistics.median(r[key] for r in passed),3) if passed else ""
                out.writerow((n,len(passed),len(group),middle("手机收齐确认毫秒"),
                              middle("含确认有效速率kbps"),middle("手机往返毫秒")))


def serve(conn,folder,ask=None,notify=None,*,api=None,enhanced=False):
    """单连接顺序处理。仅记录设备版本和测量值，提问与图片不写入日志。"""
    report=Recorder(folder)
    event=notify or (lambda name, data: None)
    req=previous=0
    row=None
    try:
        kind,req,seq,data=receive(conn)
        if (kind,req,seq)!=(Kind.HELLO,0,0):
            raise ValueError("缺少手机握手")
        hello=metadata(data)
        info=device_info(hello)
        settings={}
        trial=None
        if type(hello.get("frameCodec")) is int and hello["frameCodec"]==1:
            from .画面重建 import Decoder
            from .压缩实验 import CompressionTrial
            settings["frameCodec"]=1
            if api is None:report.images=Decoder()
            trial=CompressionTrial(report.folder,report.batch,"本机回环" if info["model"]=="Java 回环" else "蓝牙")
        if api is not None:
            info.update({"推理方式":"API","视觉模型":api.model})
            settings.update({"api":True,"batch":api.allow_batch})
        greeting=json.dumps(settings).encode("utf8") if settings else b""
        report.device(info)
        if api is not None:
            (report.folder/(report.batch+"-推理.json")).write_text(json.dumps(
                {"推理方式":"API","模型":api.model,"批量回放":api.allow_batch},ensure_ascii=False,indent=2),encoding="utf8")
        send(conn,Kind.READY,data=greeting)
        event("device",info)
        while True:
            kind,req,seq,data=receive(conn)
            if report.images is not None:report.images.expire()
            if kind==Kind.PING and not (req or seq or data):
                send(conn,Kind.PONG)
                continue
            start=clock_us()
            if kind!=Kind.BEGIN or req<=previous or seq!=0:
                raise ValueError("请求头或序号无效")
            previous=req
            meta=metadata(data)
            if meta.get("kind")=="compression":
                if trial is None:raise ValueError("未协商压缩协议")
                trial.receive_frame(conn,req,meta,len(data),notify)
                continue
            if meta.get("kind")=="mixed":
                if meta.get("mode")=="window" and trial is None:raise ValueError("未协商窗口实验")
                if api is not None and meta.get("mode")=="paired" and not api.allow_batch:
                    raise ValueError("API 批量回放未启用，请先检查电脑模型设置")
                from .混合传输 import exchange
                exchange(conn,report,req,meta,ask,event,start,info,enhanced=enhanced)
                continue
            task,size,rep=validate_begin(meta)
            row={"时间":time.strftime("%Y-%m-%d %H:%M:%S"),"连接批次":report.batch,"请求编号":req,
                 "类别":"数据" if task=="bulk" else "照片","轮次":rep,"载荷字节":size,"收到字节":0}
            buf=bytearray()
            index=0
            while len(buf)<size:
                k,r,i,part=receive(conn)
                if (k,r,i)!=(Kind.DATA,req,index) or len(part)!=min(size-len(buf),1024):
                    raise ValueError("数据分块长度或顺序错误")
                buf.extend(part)
                row["收到字节"]=len(buf)
                index+=1
            if receive(conn)!=(Kind.END,req,index,b""):
                raise ValueError("缺少结束标志")
            row["电脑收包毫秒"]=milliseconds(clock_us()-start)
            if hashlib.sha256(buf).hexdigest()!=meta["sha256"]:
                raise ValueError("文件内容校验失败")
            send(conn,Kind.READY,req)
            if task=="image":
                if ask is None:
                    raise ValueError("当前未启用识图")
                photo=report.restore(bytes(buf))
                event("photo",(photo,meta["question"]))
                started=clock_us()
                count=0
                for token in ask(photo,meta["question"]):
                    if not token or (not count and not token.strip()):
                        continue
                    if not count:
                        row["电脑识图首字毫秒"]=milliseconds(clock_us()-started)
                    send(conn,Kind.TEXT,req,count,token.encode("utf-8"))
                    event("text",token)
                    count+=1
                if not count:
                    raise ValueError("模型未返回答案")
                send(conn,Kind.DONE,req,count)
            k,r,i,values=receive(conn)
            if (k,r,i)!=(Kind.RESULT,req,0) or len(values)!=TIMES.size:
                raise ValueError("没有收到手机计时")
            ping,ready,first,done=TIMES.unpack(values)
            if not (0<=ping<=180_000_000 and 0<ready<=180_000_000):
                raise ValueError("手机计时超出范围")
            if (task=="bulk" and (first,done)!=(-1,-1)) or (task=="image" and not ready<=first<=done<=180_000_000):
                raise ValueError("手机回答计时不一致")
            row.update({"结果":"通过","手机往返毫秒":milliseconds(ping),"手机收齐确认毫秒":milliseconds(ready),
                        "手机首字毫秒":milliseconds(first),"手机全文毫秒":milliseconds(done),
                        "含确认有效速率kbps":round(size*8000/ready,3)})
            complete,row=row,None
            report.record(complete)
            if task=="image" and hasattr(photo,"kind"):
                complete.update({"帧型":photo.kind,"压缩方式":photo.method})
            send(conn,Kind.DONE,req)
            event("result",complete)
    except Exception as error:
        if row is not None:
            row["结果"]="中断" if isinstance(error,(OSError,EOFError)) else "失败"
            report.record(row)
            event("result",row)
        if not isinstance(error,(EOFError,ConnectionError)):
            try:
                msg=str(error) if isinstance(error,ValueError) else "电脑端本轮失败，请检查电脑提示"
                send(conn,Kind.ERROR,req,data=msg[:160].encode("utf-8"))
            except OSError:
                pass
        if not isinstance(error,EOFError):
            raise
    finally:
        if report.images is not None:report.images.clear()
    return report
