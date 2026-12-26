"""随身助手联测，固定 16 字节大端头。内部时间统一用微秒，导出表格以毫秒为单位。"""
from pathlib import Path
from enum import IntEnum
import csv
import hashlib
import json
import re
import statistics
import socket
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
    SPEAK=18
    REPLY_AUDIO=19
    AUDIO_LOADED=20
    SYNC=21
    SYNC_END=22
    METER=23
    PROGRESS=25
    SENTENCE=26
    SOUND=27
    SOUND_END=28
    TEXT_END=29
    VOICE_END=30
    MUTE=31
    VOICE_PROFILE=32
    DROP_SOUND=33
    PLAN=34
    ALERT=35
    WARM_ROLE=36
    ASK_FORM=37
    FORM_ANSWER=38
    DICTATE=39
    DICTATE_END=40
    FORM_DRAFT=41
    FORM_CLOSED=42
    QUEUE=43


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


def validate_begin(obj,max_image=2*1024**2):
    kind,size,rep=obj.get("kind"),obj.get("length"),obj.get("repeat")
    if type(size) is not int or type(rep) is not int or not 0<size<=max_image:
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
         "手机收齐确认毫秒","手机首字毫秒","手机全文毫秒","电脑收包毫秒","电脑识图首字毫秒","含确认有效速率kbps",
         "回答方式","压缩方式","帧数","失败环节","异常类型")


class Recorder:
    def __init__(self,folder):
        self.folder=Path(folder)
        self.batch=time.strftime("%Y%m%d-%H%M%S")+f"-{time.time_ns()%1000000:06d}"
        self.rows=[]
        self.images=None
        self.clock=None
        self.max_image=2*1024**2
        self.route="本地模型"
        self.fresh=None

    def frames(self,photo,req,mode,ready,first,done,release=-1):
        if not hasattr(photo,"meta"):return
        from .时钟同步 import record
        corrected=self.clock.convert(photo.times)
        trace={**photo.meta,**corrected,"回答方式":self.route,"请求":req,"模式":mode,"收齐毫秒":ready,
               "首字毫秒":first,"全文毫秒":done,"提问至松手毫秒":release}
        if trace["标记"]=="现场" and corrected and self.arrival>=corrected["校正采集微秒"][-1]-corrected["对时半宽微秒"]:
            trace["末帧采样至电脑收齐毫秒"]=round((self.arrival-corrected["校正采集微秒"][-1])/1000,3)
        record(self,"多帧",trace)

    def restore(self,data):
        if data.startswith(b"NVS1"):
            if self.clock is None:raise ValueError("请升级两端后再使用多帧")
            from .多帧传输 import restore_group
            photo=restore_group(data)
            if photo.meta["标记"]!="现场" and self.route!="本地模型":
                raise ValueError("多帧与能耗实验仅使用本地模型")
            return photo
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


def send_speech(conn,report,req,answer,event,*,role_check=None):
    """请求 0 为固定短句的静音检测。其余只能朗读刚刚完成的现场回答。"""
    from .离线朗读 import synthesize
    started=clock_us()
    speed=report.voice_speed
    if role_check is not None:
        voice,role,speed=role_check
        engine="GPT-SoVITS · "+role
        try:
            from .语音交互 import speakable
            line=speakable(answer) if req else "角色朗读已就绪。"
            # 静态装载最多 30 秒，长答复保留屏幕全文，绝不合成手机提供的任意文本。
            if len(line)>90:line=line[:80]+"。更多内容请看屏幕。"
            pcm=voice(role,line,speed) if line and re.search(r"\w",line) else b""
            if not pcm or len(pcm)>32000*30 or len(pcm)%2:pcm=b""
        except Exception as exc:
            event("progress","角色合成失败（"+type(exc).__name__+"），已保留文字。")
            pcm=b""
    elif report.voice_speed is not None:
        from .自然朗读 import voice
        pcm,engine=voice(answer,report.voice_speed)
    else:pcm,engine=synthesize(answer),"系统音色"
    ready=clock_us()
    digest=hashlib.sha256(pcm).hexdigest().encode("ascii") if pcm else b""
    send(conn,Kind.READY,req,data=digest)
    count=0
    for pos in range(0,len(pcm),4096):
        send(conn,Kind.REPLY_AUDIO,req,count,pcm[pos:pos+4096])
        count+=1
    send(conn,Kind.DONE,req,count)
    kind,r,seq,data=receive(conn)
    play=None
    if report.clock is not None and req and seq==1 and len(data)==8:
        delay=struct.unpack("!q",data)[0]
        if not -1<=delay<=45_000_000:raise ValueError("播放计时错误")
        play=milliseconds(delay)
        data=b""
    if (kind,r,data)!=(Kind.AUDIO_LOADED,req,b"") or seq not in (0,1) or (seq and not pcm):
        raise ValueError("手机音频确认无效")
    result={"手机请求至播放调用毫秒":play,"音色":engine,"语速":speed,"请求":req,"静音检测":req==0,"音频字节":len(pcm),"合成毫秒":milliseconds(ready-started),
            "发送至手机装载确认毫秒":milliseconds(clock_us()-ready),"手机已装载":bool(seq)}
    with (report.folder/(report.batch+"-朗读.jsonl")).open("a",encoding="utf8") as f:
        f.write(json.dumps(result,ensure_ascii=False)+"\n")
    event("reply_audio",result)


def serve(conn,folder,ask=None,notify=None,*,api=None,enhanced=False,voice_speed=None,choices=None,dialogue=None):
    """单连接顺序处理。仅记录设备版本和测量值，提问与图片不写入日志。"""
    report=Recorder(folder)
    report.voice_speed=voice_speed
    from .在线问答 import Codex,OnlineError
    from .视觉接口 import ApiConfig,ApiError
    online=isinstance(api,Codex)
    if api is not None and not (online or isinstance(api,ApiConfig) and choices is not None):
        raise ValueError("API 需要手机选择并明确确认")
    event=notify or (lambda name, data: None)
    req=previous=0
    queue=None
    original_timeout=conn.gettimeout() if hasattr(conn,"gettimeout") else None
    row=None
    try:
        kind,req,seq,data=receive(conn)
        if (kind,req,seq)!=(Kind.HELLO,0,0):
            raise ValueError("缺少手机握手")
        hello=metadata(data)
        info=device_info(hello)
        settings={}
        switchable=choices is not None and hello.get("routeChoice")==1
        if switchable:
            settings.update(choices.offer())
            info["手机选择模型"]=True
        elif isinstance(api,ApiConfig):
            raise ValueError("请更新手机以支持 API 确认")
        if switchable and hello.get("dialogue")==1 and dialogue is not None:
            settings.update(dialogue.offer())
            if hello.get("voiceControl")==1 and settings["segments"]:
                settings["voiceControl"]=info["voiceControl"]=1
                if hello.get("roleTools")==1:
                    settings["roleTools"]=info["roleTools"]=1
                    settings["replyAudio"]=info["replyAudio"]=1
            if hello.get("phoneInput")==1 and settings.get("tasks"):
                settings["phoneInput"]=info["phoneInput"]=1
            info["dialogue"]=1
            report.dialogue=dialogue
            if dialogue.task_error:event("progress",dialogue.task_error)
        selectable=hello.get("voiceChoice")==1
        if selectable:info["voiceChoice"]=1
        if (selectable or not info["tts"]) and type(hello.get("replyAudio")) is int and hello["replyAudio"]==1:
            from .离线朗读 import available
            if voice_speed is not None or available():
                settings["replyAudio"]=1
                info["replyAudio"]=1
                if selectable:settings["naturalVoice"]=int(voice_speed is not None)
        if type(hello.get("series")) is int and hello["series"]==1:
            from .时钟同步 import Clock
            settings["series"]=info["series"]=1
            report.clock=Clock()
            if hello.get("maxFrames")==10:
                from .视频解码 import support
                report.max_image=6*1024**2
                settings["maxFrames"]=info["maxFrames"]=10
                settings["video"]=support()
                info["video"]=settings["video"] & (hello["video"] if type(hello.get("video")) is int else 0)
        trial=None
        if type(hello.get("frameCodec")) is int and hello["frameCodec"]==1:
            from .画面重建 import Decoder
            from .压缩实验 import CompressionTrial
            settings["frameCodec"]=1
            if api is None or switchable:report.images=Decoder()
            trial=CompressionTrial(report.folder,report.batch,"本机回环" if info["model"]=="Java 回环" else "蓝牙")
        if api is not None and not switchable:
            if online and hello.get("codex")!=1:raise ValueError("请先更新手机端再启用 Codex")
            report.route="Codex"
            info.update({"推理方式":"Codex","视觉模型":api.model})
            settings["codex"]=1
        if hello.get("queue")==1 and settings.get("frameCodec") and settings.get("series"):
            settings["queue"]=1
            info["手机版本"]=str(hello.get("app","未知"))[:24]
        greeting=json.dumps(settings).encode("utf8") if settings else b""
        report.device(info)
        if api is not None and not switchable:
            (report.folder/(report.batch+"-推理.json")).write_text(json.dumps(
                {"推理方式":info["推理方式"],"模型":api.model,"批量回放":api.allow_batch},ensure_ascii=False,indent=2),encoding="utf8")
        send(conn,Kind.READY,data=greeting)
        event("device",info)
        if voice_speed is not None and settings.get("replyAudio") and not settings.get("roleTools"):
            from .自然朗读 import warm_in_background
            warm_in_background()
        reply=""
        while True:
            kind,req,seq,data=receive(conn)
            received=clock_us()
            if kind==Kind.QUEUE and settings.get("queue") and not (req or seq):
                from .实验队列 import Queue
                data=metadata(data)
                try:
                    if queue is None:
                        queue=Queue(report,info,event,live=getattr(conn,"family",None)==getattr(socket,"AF_BLUETOOTH",32))
                        response=queue.start(data,previous,settings,choices,dialogue)
                    else:
                        response=queue.next(data)
                except Exception as ex:
                    message="队列停止 · "+str(ex)[:160]
                    event("progress",message)
                    queue.finish(message)
                    response={"finish":message}
                if "finish" in response:
                    queue=None
                    conn.settimeout(original_timeout)
                else:
                    conn.settimeout(55 if response["action"] in ("test","compression") else 195)
                send(conn,Kind.QUEUE,data=json.dumps(response,ensure_ascii=False).encode("utf8"))
                continue
            if report.images is not None:report.images.expire()
            if report.clock is not None and req==0:
                if kind in (Kind.SYNC,Kind.SYNC_END):
                    report.clock.packet(conn,report,kind,seq,data,received,event)
                    continue
                if kind==Kind.METER and not seq:
                    from .能耗 import receive_meter
                    value=receive_meter(report,metadata(data),previous)
                    if value:event("power",value)
                    send(conn,Kind.DONE)
                    continue
            if kind==Kind.WARM_ROLE and settings.get("roleTools") and not (req or seq):
                args=metadata(data)
                if set(args)!={"butler","voicePrefs"} or type(args["butler"]) is not bool:
                    raise ValueError("预热选项无效")
                options=dialogue.preferences(args)
                role=options.butler if args["butler"] else options.role
                if hasattr(dialogue.voice,"warm"):
                    dialogue.voice.warm(role,lambda note:event("voice_warm",note))
                send(conn,Kind.DONE)
                continue
            if kind==Kind.SPEAK:
                if queue is not None:
                    if req or seq:raise ValueError("队列只接受静音检测")
                    queue.begin(0,metadata(data))
                if data and not (req or seq) and settings.get("voiceControl")==1:
                    test=metadata(data)
                    if set(test)!={"butler","voicePrefs"} or type(test["butler"]) is not bool:
                        raise ValueError("角色检测参数无效")
                    options=dialogue.preferences(test)
                    role=options.butler if test["butler"] else options.role
                    send_speech(conn,report,0,"",event,role_check=(dialogue.voice,role,options.speed))
                elif data and req and req==previous and reply and not seq and settings.get("roleTools"):
                    args=metadata(data)
                    if set(args)!={"voicePrefs"}:raise ValueError("拍照朗读选项无效")
                    options=dialogue.preferences(args)
                    send_speech(conn,report,req,reply,event,role_check=(dialogue.voice,options.role,options.speed))
                elif "replyAudio" not in settings or seq or data or (req and (req!=previous or not reply)):
                    raise ValueError("朗读请求无效")
                else:
                    send_speech(conn,report,req,reply if req else "离线朗读已就绪。",event)
                reply=""
                continue
            reply=""
            if kind==Kind.PING and not (req or seq or data):
                send(conn,Kind.PONG)
                continue
            start=clock_us()
            if kind!=Kind.BEGIN or req<=previous or seq!=0:
                raise ValueError("请求头或序号无效")
            previous=req
            meta=metadata(data)
            if queue is not None:queue.begin(req,meta)
            if meta.get("kind")=="compression":
                if trial is None:raise ValueError("未协商压缩协议")
                trial.receive_frame(conn,req,meta,len(data),notify)
                continue
            current_ask=ask
            enhanced_voice=meta.get("dialogue")==1
            if enhanced_voice:
                if not info.get("dialogue") or meta.get("kind")!="mixed":raise ValueError("未协商语音交互")
                if "voicePrefs" in meta and not settings.get("voiceControl"):raise ValueError("未协商角色设置")
                dialogue.validate(meta)
                meta["phoneInput"]=bool(settings.get("phoneInput") and meta["entry"]=="task")
            if enhanced_voice and meta["entry"]=="task":
                report.route="Codex 任务";current_ask=None
                event("route",report.route)
            elif switchable and meta.get("kind") in ("image","mixed"):
                live=meta["kind"]=="image" or meta.get("mode")=="voice"
                report.route,current_ask=choices.select(meta,live)
                event("route",report.route)
            if meta.get("kind")=="mixed":
                if meta.get("mode")=="window" and trial is None:raise ValueError("未协商窗口实验")
                if not switchable and api is not None and meta.get("mode")=="paired" and not api.allow_batch:
                    raise ValueError("在线模式不允许批量回放，请切换本地模型")
                from .混合传输 import exchange
                reply=exchange(conn,report,req,meta,current_ask,event,start,info,enhanced=enhanced,
                               scheduled_voice=queue is not None and queue.current["模块"]=="V")
                if enhanced_voice or "replyAudio" not in settings:reply=""
                continue
            task,size,rep=validate_begin(meta,report.max_image)
            stage="蓝牙接收"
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
            report.arrival=clock_us()
            row["电脑收包毫秒"]=milliseconds(report.arrival-start)
            stage="载荷校验"
            if hashlib.sha256(buf).hexdigest()!=meta["sha256"]:
                raise ValueError("文件内容校验失败")
            send(conn,Kind.READY,req)
            problem=""
            if task=="image":
                if current_ask is None:
                    raise ValueError("当前未启用识图")
                stage="画面解码"
                row["回答方式"]=report.route
                if buf.startswith(b"NVS1") and len(buf)>=8:
                    from .多帧传输 import ALL_METHODS
                    row["帧数"]=buf[6]
                    row["压缩方式"]=ALL_METHODS[buf[7]] if buf[7]<len(ALL_METHODS) else "未知"
                photo=report.restore(bytes(buf))
                stage="模型推理"
                event("photo",(photo,meta["question"]))
                started=clock_us()
                count=0
                try:
                    for token in current_ask(photo,meta["question"]):
                        if not token or (not count and not token.strip()):
                            continue
                        if not count:
                            row["电脑识图首字毫秒"]=milliseconds(clock_us()-started)
                        stage="回答回传"
                        send(conn,Kind.TEXT,req,count,token.encode("utf-8"))
                        stage="模型推理"
                        event("text",token)
                        if "replyAudio" in settings and len(reply)<=160:reply+=token
                        count+=1
                except (ApiError,OnlineError) as exc:
                    # 0.8 手机收到 ERROR 就会关闭连接。仅在已收齐图片的模型故障时，
                    # 用提示文字结束本题并收回 RESULT，下一题仍按原协议进行。
                    problem=("回答不完整" if count else "本次提问失败")+"，"+str(exc)[:120]+"。蓝牙仍连接，可以再问。"
                    row.update({"失败环节":"模型推理","异常类型":type(exc).__name__})
                    row.pop("电脑识图首字毫秒",None)
                    reply=problem if "replyAudio" in settings else ""
                    send(conn,Kind.TEXT,req,count,(("\n" if count else "")+"【"+problem+"】").encode("utf-8"))
                    count+=1
                if not count:
                    stage="模型未返回文字"
                    raise ValueError("模型未返回答案")
                stage="回答回传"
                send(conn,Kind.DONE,req,count)
            stage="手机确认"
            k,r,i,values=receive(conn)
            if (k,r,i)!=(Kind.RESULT,req,0) or len(values)!=TIMES.size:
                raise ValueError("没有收到手机计时")
            ping,ready,first,done=TIMES.unpack(values)
            if not (0<=ping<=180_000_000 and 0<ready<=180_000_000):
                raise ValueError("手机计时超出范围")
            if (task=="bulk" and (first,done)!=(-1,-1)) or (task=="image" and not ready<=first<=done<=180_000_000):
                raise ValueError("手机回答计时不一致")
            row.update({"结果":"失败" if problem else "通过","手机往返毫秒":milliseconds(ping),"手机收齐确认毫秒":milliseconds(ready),
                        "手机首字毫秒":"" if problem else milliseconds(first),"手机全文毫秒":"" if problem else milliseconds(done),
                        "含确认有效速率kbps":round(size*8000/ready,3)})
            complete,row=row,None
            report.record(complete)
            if problem:
                complete["错误"]=problem
            elif task=="image" and hasattr(photo,"kind"):
                complete.update({"帧型":photo.kind,"压缩方式":photo.method})
                if hasattr(photo,"meta") and "encodingUs" in meta:
                    enc,before=meta.get("encodingUs"),meta.get("beforeSendUs")
                    if type(enc)!=int or type(before)!=int or not 0<=enc<=before<=180_000_000:
                        raise ValueError("手机端准备时间无效")
                    photo.meta.update({"编码毫秒":milliseconds(enc),"准备毫秒":milliseconds(before),
                                       "含准备首字毫秒":milliseconds(before+first),"含准备全文毫秒":milliseconds(before+done)})
                report.frames(photo,req,"拍照",milliseconds(ready),milliseconds(first),milliseconds(done))
            send(conn,Kind.DONE,req)
            event("result",complete)
    except Exception as error:
        if row is not None:
            row["结果"]="中断" if isinstance(error,(OSError,EOFError)) else "失败"
            row["失败环节"]=stage
            row["异常类型"]=type(error).__name__
            report.record(row)
            event("result",row)
        if not isinstance(error,(EOFError,ConnectionError)):
            try:
                msg=str(error) if isinstance(error,(ValueError,OnlineError)) else "电脑端本轮失败，请检查电脑提示"
                send(conn,Kind.ERROR,req,data=msg[:160].encode("utf-8"))
            except OSError:
                pass
        if not isinstance(error,EOFError):
            raise
    finally:
        if queue is not None and not queue.finished:
            queue.finish("连接中断，未自动重试")
        if dialogue is not None:dialogue.close()
        if report.images is not None:report.images.clear()
    return report
