"""单条 RFCOMM 上的 JPEG + 单声道 PCM 传输。所有时差只取同一设备的单调时钟。"""
import csv, hashlib, json, math, queue, re, select, struct, threading, time
from .传输 import Kind as K, clock_us, send, receive, metadata
from .语音 import Speech
from .识图 import decode
from .手机追问 import REPLIES

TRACE=struct.Struct("!iiiqqq")
def p95(values):
    return round(sorted(values)[math.ceil(len(values)*.95)-1]/1000,3) if values else ""
def ms(t):
    return "" if t is None or t<0 else round(t/1000,3)
def save_csv(path,row):
    with path.open("a",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(row))
        if not f.tell():writer.writeheader()
        writer.writerow(row)
def safe_cell(s):
    return "'"+s if s.startswith(("=","+","-","@")) else s

def exchange(conn,report,req,meta,ask,event,start,info,*,enhanced=False,scheduled_voice=False):
    mode,policy,sample=map(meta.get,("mode","policy","sample"))
    if mode not in ("transport","voice","paired","window") or policy not in ("A","B","C","D"):raise ValueError("未知传输方案")
    if not isinstance(sample,str) or not re.fullmatch("[a-z0-9_]{1,48}",sample):raise ValueError("样本编号非法")
    if meta.get("window") not in (2048,4096,8192,16384) or meta.get("format")!="pcm16le-16000-mono":raise ValueError("窗口或音频格式错误")
    if not all(type(meta.get(k))==int and 0<=meta[k]<=10000 for k in ("size","seconds","rep")):raise ValueError("实验参数错误")
    pure=mode in ("transport","window")
    if mode=="window" and (sample!="size120_voice1" or policy!="D" or meta["size"]!=120 or meta["seconds"]!=1):
        raise ValueError("窗口实验条件错误")
    if pure and (meta["size"] not in (40,120) or meta["seconds"] not in (1,3) or not 1<=meta["rep"]<=5):
        raise ValueError("回放条件错误")
    run=report.batch
    folder=report.folder
    base={"batch":run,"request_id":req,"policy":policy,"sample":sample}
    source="本机回环" if info["model"]=="Java 回环" else "蓝牙"
    if not pure and info.get("推理方式")=="Codex":source="蓝牙与Codex"
    row={"批次":run,"请求":req,"链路":source,"机型":info["model"],"模式":mode,"策略":policy,"样本":sample,
         "重复":meta["rep"],"设定KiB":meta["size"],"设定秒":meta["seconds"],"窗口字节":meta["window"] if policy=="D" else "",
         "图片字节":0,"音频字节":0,"松手前已写图字节":"","图片在途峰值":"","说话毫秒":"","图像就绪毫秒":"",
         "松手至确认毫秒":"","松手至首字毫秒":"","松手至全文毫秒":"","语音队列P95毫秒":"","语音间隔P95毫秒":"",
         "语音最大间隔毫秒":"","电脑收齐毫秒":"","识别定稿毫秒":"","模型首字毫秒":"","结果":"中断","错误":"",
         "图像摘要":"","音频摘要":"","回放识别":"","回放回答":"","语音识别":"","精听毫秒":"",
         "语音入口":"","角色音色":"","配音结果":"","进度句数":"","正文句数":"","首句发出毫秒":"",
         "录音起点来源":"","按下至录音起点毫秒":"","追问音频字节":0}
    pc=[];mobile=[];trace=[];arrivals=[]
    def record(name,seq=0,size=0,stamp=None,**extra):
        pc.append(dict(base,event=name,seq=seq,bytes=size,us=clock_us() if stamp is None else stamp,**extra))
    stopped=threading.Event()
    def post(name,payload):
        if not stopped.is_set():event(name,payload)
    record("BEGIN",stamp=start)
    post("mixed_start",base|{"mode":mode})
    def partial(text):post("partial",text)
    # 冻结配对回放的转写器。精听只作用于现场语音。
    speech=None if pure else (Speech(partial,enhanced=True) if enhanced and mode=="voice" else Speech(partial))
    image=bytearray()
    n=chunk=count=0
    enhanced_voice=mode=="voice" and meta.get("dialogue")==1
    no_picture=enhanced_voice and not meta["picture"]
    if enhanced_voice:
        row.update({"语音入口":meta["entry"],"配音结果":"未启用" if not meta["read"] else "待处理","进度句数":0,"正文句数":0})
    audio_end=canceled=False
    img_end=no_picture
    checksum=hashlib.sha256()
    size=None;expected="";problem="";answer="";transcript=""
    result={};restored=None
    def packet():
        k,r,i,b=receive(conn)
        if r!=req:raise ValueError("请求编号不一致")
        return k,i,b
    try:
        while not (audio_end and img_end):
            k,i,b=packet()
            at=clock_us()
            record(k.name,i,len(b),at)
            if k==K.CANCEL:
                canceled=True;stopped.set();break
            if k==K.MUTE and enhanced_voice and not b and not i:
                meta["read"]=False;row["配音结果"]="已静音";continue
            if k==K.AUDIO and not audio_end:
                if n!=i or len(b)!=640 or n>=1000:raise ValueError("语音分帧或序号错误")
                n+=1;arrivals.append(at);checksum.update(b)
                row["音频字节"]+=len(b)
                if speech:speech.q.put_nowait(b)
                if n%5==0:
                    post("level",min(1.,max(abs(v) for v in struct.unpack("<320h",b))/12800))
            elif k==K.AUDIO_END and not audio_end:
                if i!=n or len(b)!=(16 if enhanced_voice else 0):raise ValueError("语音结束标记错误")
                if enhanced_voice:
                    origin,release=struct.unpack("!QQ",b)
                    if (not 8<=n<=750 or not 0<meta["start"]<=origin<=release<2**60
                            or release-meta["start"]>17_000_000 or abs(release-origin-20000*n)>1_200_000):
                        raise ValueError("录音时刻或帧数不匹配")
                    meta["origin"],meta["release"]=origin,release
                audio_end=True
                if speech:speech.q.put_nowait(None)
            elif k==K.IMG_BEGIN and not no_picture and size is None and not i:
                obj=metadata(b);size=obj.get("length");expected=obj.get("sha256")
                if type(size)!=int or not 0<size<=report.max_image or not re.fullmatch(r"[0-9a-f]{64}",str(expected)):
                    raise ValueError("图片声明无效")
                if policy=="A" and not audio_end:raise ValueError("策略 A 过早传图")
            elif k==K.DATA and size and not img_end:
                if i!=chunk or not b or len(b)!=min(1024,size-len(image)):raise ValueError("图片分块错误")
                image.extend(b);chunk+=1;row["图片字节"]=len(image)
                send(conn,K.IMG_ACK,req,len(image))
                record("IMG_ACK",chunk-1,len(image))
            elif k==K.END and size and not img_end:
                if i!=chunk or b or len(image)!=size or hashlib.sha256(image).hexdigest()!=expected:raise ValueError("图片校验失败")
                img_end=True
            else:raise ValueError("流状态非法")
        if not canceled:
            if pure and n!=meta["seconds"]*50:raise ValueError("回放音频帧数不一致")
            report.arrival=clock_us()
            send(conn,K.READY,req)
            ready=clock_us()
            row["电脑收齐毫秒"]=ms(ready-start)
            record("READY",stamp=ready)
            # 仅电脑队列里的内置回放可保留素材摘要，日常录音和随手拍仍不留指纹。
            if mode!="voice" or scheduled_voice:
                row.update({"图像摘要":expected,"音频摘要":checksum.hexdigest()})
            if enhanced_voice:
                from .语音交互 import reply
                answer,problem,count,canceled,transcript,restored=reply(
                    conn,req,meta,report.dialogue,ask,speech,bytes(image),event,stopped,record,row,ready,start)
            elif not pure:
                restored=report.restore(bytes(image)) if mode=="voice" else bytes(image)
                outputs=queue.Queue()
                def infer():
                    try:
                        decode(restored)
                        outputs.put(("decoded",clock_us()))
                        text=speech.finish()
                        outputs.put(("question",(text,clock_us())))
                        if stopped.is_set():return
                        if ask is None:raise RuntimeError("没有启用视觉模型")
                        outputs.put(("model",clock_us()))
                        for value in ask(restored,text):
                            if stopped.is_set():return
                            outputs.put(("text",value))
                        outputs.put(("done",None))
                    except Exception as e:outputs.put(("error",str(e)[:130]))
                threading.Thread(target=infer,daemon=True).start()
                while True:
                    if select.select([conn],[],[],0)[0]:
                        k,i,b=packet()
                        if k!=K.CANCEL:raise ValueError("回答阶段消息非法")
                        canceled=True;stopped.set();break
                    try:name,val=outputs.get(timeout=.04)
                    except queue.Empty:
                        if clock_us()-ready>160000000:raise TimeoutError("模型回答超时")
                        continue
                    if name=="decoded":record("IMAGE_DECODED",stamp=val)
                    elif name=="question":
                        transcript,when=val
                        row["识别定稿毫秒"]=ms(when-start)
                        record("ASR_FINAL",stamp=when)
                        post("photo",(restored,transcript))
                    elif name=="model":
                        model_start=val;record("MODEL_START",stamp=val)
                    elif name=="text" and val and (count or val.strip()):
                        if not count:
                            row["模型首字毫秒"]=ms(clock_us()-model_start); record("FIRST_TEXT")
                        send(conn,K.TEXT,req,count,val.encode("utf8"))
                        answer+=val;count+=1;post("text",val)
                    elif name in ("done","error"):
                        if name=="error" or not count:
                            problem=val or "未收到回答"
                            send(conn,K.ERROR,req,data=problem.encode("utf8"))
                        break
        send(conn,K.DONE,req,count)
        record("ANSWER_END",count)
        while True:
            k,i,b=packet()
            if k==K.CANCEL:
                canceled=True;stopped.set();continue
            if k==K.MUTE and enhanced_voice and not b and not i:continue
            if enhanced_voice and meta.get("phoneInput") and k in REPLIES:continue
            if k==K.RESULT and i==0:
                result=metadata(b);break
            if k!=K.TRACE or i!=len(trace) or len(trace)+len(b)//TRACE.size>report.max_image//1024+1000 or not b or len(b)%TRACE.size:raise ValueError("时间线错误")
            trace.extend(TRACE.iter_unpack(b))
        canceled=canceled or result.get("cancel") is True
        audioQ=[];nb={5:0,12:0};lengths={5:0,12:0}
        def phone(name,ts,seq=0,length=0):
            mobile.append(dict(base,event=name,seq=seq,bytes=length,us=meta["start"]+ts))
        phone("PRESS",0)
        if enhanced_voice and audio_end:
            offset=meta["origin"]-meta["start"]
            phone("AUDIO_START",offset)
            row["录音起点来源"]={"timestamp":"采样时间戳","read":"读取时间回推","start":"启动返回"}.get(result.get("originSource"),"旧版未标记")
            row["按下至录音起点毫秒"]=ms(offset)
        for typ,seq,length,prod,write,done in trace:
            if typ not in nb or seq!=nb[typ] or not 0<=prod<=write<=done:raise ValueError("发送时间线异常")
            nb[typ]+=1;lengths[typ]+=length
            if typ==12:audioQ.append(write-prod)
            phone("PCM" if typ==12 else "IMG_CHUNK",write,seq,length)
            mobile[-1].update(capture_us=meta["start"]+prod,finish_us=meta["start"]+done)
        if not canceled:
            if enhanced_voice and result["release"]!=meta["release"]-meta["start"]:raise ValueError("松手时刻不一致")
            if lengths!={5:len(image),12:n*640}:raise ValueError("两端日志字节数不符")
            if policy=="D" and result["peak"]>meta["window"]:raise ValueError("图片窗口超限")
            if policy=="A" and result["early"]!=0:raise ValueError("提前传图违反基线")
            if not 0<=result["ready"]<=result["done"]<=(1500000000 if enhanced_voice else 180000000):raise ValueError("收齐计时错误")
            if not pure and not problem and not result["ready"]<=result["first"]<=result["done"]:raise ValueError("回答计时错误")
        for key,name in [("release","RELEASE"),("imageReady","IMAGE_READY"),("ready","READY"),("first","FIRST_TEXT"),("done","DONE")]:
            if result[key]>=0:phone(name,result[key]+(0 if key in ("release","imageReady") else result["release"]))
        gaps=[b-a for a,b in zip(arrivals,arrivals[1:])]
        row.update({"松手前已写图字节":result["early"],"图片在途峰值":result["peak"],"说话毫秒":ms(result["release"]),
             "图像就绪毫秒":ms(result["imageReady"]),"松手至确认毫秒":ms(result["ready"]),
             "松手至首字毫秒":ms(result["first"]),"松手至全文毫秒":ms(result["done"]) if not pure else "",
             "语音队列P95毫秒":p95(audioQ),"语音间隔P95毫秒":p95(gaps),"语音最大间隔毫秒":ms(max(gaps,default=-1)),
             "结果":"取消" if canceled else ("失败" if problem else "通过"),"错误":problem})
        if enhanced_voice and canceled:row["配音结果"]="取消"
        if mode=="paired":
            row.update({"回放识别":safe_cell(transcript),"回放回答":safe_cell(answer)})
    except Exception as e:
        row["错误"]=str(e)[:140];raise
    finally:
        stopped.set()
        if speech:
            if (canceled or not audio_end) and hasattr(speech,"cancelled"):speech.cancelled.set()
            if not audio_end:speech.q.put_nowait(None)
            if transcript:
                row["语音识别"]=getattr(speech,"engine","Vosk")
                row["精听毫秒"]=getattr(speech,"refine_ms","")
        for side,events in (("手机",mobile),("电脑",pc)):
            with (folder/f"{run}-{side}.jsonl").open("a",encoding="utf8") as f:
                for value in sorted(events,key=lambda x:x["us"]):f.write(json.dumps(value,ensure_ascii=False,separators=(",",":"))+"\n")
        save_csv(folder/f"{run}-混合.csv",row)
        if mode=="voice" and (canceled or problem) and report.images is not None:
            report.images.clear()
        if mode=="voice" and not canceled and not problem and hasattr(restored,"kind"):
            row.update({"帧型":restored.kind,"压缩方式":restored.method})
            if row["结果"]=="通过" and report.clock is not None:
                report.frames(restored,req,"语音",row["松手至确认毫秒"],row["松手至首字毫秒"],row["松手至全文毫秒"],row["说话毫秒"])
        event("mixed",row)
    send(conn,K.DONE,req)
    return answer if mode=="voice" and not canceled and not problem else ""
