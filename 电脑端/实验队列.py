"""单条连接上的无人值守队列。控制消息只在普通实验的完整请求之间交换。"""
from collections import Counter
import hashlib
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from 实验.实验计划 import MAIN, EXTRA, ACTIONS, COUNTS, ROOT, check, schedule, fingerprint, expected, read
from 实验.核对结果 import validate_assets
from .压缩实验 import verify as verify_compression


def wall():
    return datetime.now().isoformat(timespec="milliseconds")


def save(path, obj):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf8")
    tmp.replace(path)


def load_rows(path):
    if not path.is_file():
        return []
    if path.suffix==".jsonl":
        return [json.loads(s) for s in path.read_text("utf8").splitlines() if s.strip()]
    return read(path)


def awake(enable):
    if os.name=="nt":
        import ctypes
        return bool(ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if enable else 0x80000000))
    return False


def metadata():
    result={"系统":platform.platform(),"电脑端":"0.9.3","Python":platform.python_version()}
    if os.name=="nt":
        import ctypes
        values=(ctypes.c_ubyte*12)()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(values)):
            result["电脑接电"]=values[0]
        try:
            # 从系统已装蓝牙硬件读取型号，不保留设备地址。
            import subprocess
            cmd="Get-CimInstance Win32_PnPEntity -Filter \"PNPClass='Bluetooth'\" | Where-Object DeviceID -like 'USB*' | Select-Object -ExpandProperty Name"
            out=subprocess.run(["powershell.exe","-NoProfile","-Command","[Console]::OutputEncoding=[System.Text.Encoding]::UTF8;"+cmd],
                capture_output=True,encoding="utf8",errors="replace",timeout=8,creationflags=subprocess.CREATE_NO_WINDOW)
            result["蓝牙适配器"]=out.stdout.strip() or "未识别"
        except (OSError,subprocess.SubprocessError):
            result["蓝牙适配器"]="未识别"
    return result


def output_root(live):
    return Path("D:/NearView-实验") if live else ROOT/"本机检查"/"队列回环"


def run_analysis(folder):
    with (folder/"分析日志.txt").open("wb") as log:
        subprocess.Popen([sys.executable,"-B","-X","utf8","-m","实验.队列分析",str(folder.resolve())],
            cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))


class Queue:
    def __init__(self,report,info,notify,*,live,root=None,analyze=run_analysis):
        self.report,self.batch,self.info=report,report.batch,info.copy()
        self.source=report.folder
        self.notify,self.live,self.analyze=notify,live,analyze
        self.root=Path(root) if root else output_root(live)
        self.finished=False
        self.current=None
        self.plans=[]
        self.steps=[]
        self.group_times=[]
        self.estimates={}
        self.group_start={}
        self.skipped={}
        self.pos=0
        self._awake=False
        self.dir=None

    def path(self,suffix):
        return self.source/(self.batch+suffix)

    def log(self,event,**values):
        record=dict(事件=event,时间=wall(),连接批次=self.batch,**values)
        with (self.dir/"队列事件.jsonl").open("a",encoding="utf8") as f:
            f.write(json.dumps(record,ensure_ascii=False)+"\n")

    def start(self,params,previous,settings,choices,dialogue):
        check(params.get("op")=="start" and not params.get("cancel"),"未开始或已取消")
        check(not settings.get("tasks") and not settings.get("codex") and settings.get("defaultRoute",0)==0,
              "请关闭在线任务并选择本地模型后重连")
        assets=validate_assets()
        check(params.get("assets")==fingerprint(assets),"手机素材与 107 项冻结清单不符")
        self.plans=schedule(params,assets)
        self.frozen={m:expected(m) for m in "SWP" if any(p["模块"]==m for p in self.plans)}
        self.previous=previous
        self.max_seconds=params["minutes"]*60
        self.opts={k:params.get(k) for k in ("tier","voice","role","minutes","level","power","assets")}
        self.folder_id=datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        self.dir=self.root/self.folder_id
        self.raw=self.dir/"raw"
        self.raw.mkdir(parents=True)
        for sub in ("derived","figures"):
            (self.dir/sub).mkdir()
        for name in (MAIN,EXTRA):
            if (ROOT/name).exists():
                shutil.copyfile(ROOT/name,self.raw/name)
        self.initial={}
        for suffix in (".csv","-混合.csv","-多帧.jsonl","-朗读.jsonl","-对时.jsonl","-手机.jsonl","-电脑.jsonl"):
            p=self.path(suffix)
            if p.is_file():
                with p.open("rb") as f:
                    self.initial[suffix]=[p.stat().st_size,sum(1 for _ in f)]
        self.run=dict(运行ID=self.folder_id,连接批次=self.batch,来源="真机 RFCOMM" if self.live else "本机回环",
                      设备=self.info,配置=self.opts,起始游标=self.initial,起始请求前值=previous,
                      建立时间=wall(),开始后人工介入次数=0,**(metadata() if self.live else {}))
        self.started=time.monotonic()
        self.run["开始时刻"]=wall()
        self.log("准备",计划=[r["计划ID"] for r in self.plans])
        roles=bool(settings.get("roleTools") and dialogue is not None and dialogue.voice is not None)
        if roles and params["role"] and self.live:
            from .角色朗读 import available
            roles=available()
        for job in self.plans:
            if job["模块"]=="R" and not roles:
                self.skipped[job["计划ID"]]="无角色资源，未启动"
        if any(r["模块"] in "PV" for r in self.plans):
            check(choices is not None and choices.default.api is None,"需要本地问答模型")
            if params["voice"]:
                check(settings.get("dialogue")==1,"电脑未协商普通语音")
            from .语音 import warm_speech
            self.notify("progress","正在检查本地视觉模型和 Vosk")
            choices.default.warmup()
            warm_speech()
        self._awake=awake(True)
        self.run["保持唤醒"]=self._awake
        self.checkpoint("已就绪")
        return self.advance()

    def checkpoint(self,status):
        save(self.dir/"检查点.json",dict(self.run,状态=status,已用秒=round(time.monotonic()-self.started,3),
            计划=self.plans,已结算=self.steps,执行中=self.current,未派发原因=self.skipped))

    def cost(self,row):
        return self.estimates.get(row["模块"],float(row.get("排期基数秒") or 0))

    def remaining(self):
        values=[r for r in self.plans[self.pos:] if r["计划ID"] not in self.skipped]
        groups={r["分组"] for r in values if r["模块"] in "TSCW"}
        seconds=sum(float(r["排期基数秒"]) for r in values if r["模块"]=="P")
        for group in groups:
            if self.group_times and group not in self.group_start:
                seconds+=statistics.median(self.group_times)
            else:
                seconds+=sum(self.cost(r) for r in values if r.get("分组")==group)
        voice=[s["实际秒"] for s in self.steps if s["模块"]=="V" and s["完整"]]
        role=[s["实际秒"] for s in self.steps if s["模块"]=="R" and s["完整"]]
        for r in values:
            if r["模块"]=="V":
                seconds+=statistics.mean(voice) if len(voice)>=9 else int(r["标称录音毫秒"])/1000
            if r["模块"]=="R" and len(role)>1:
                seconds+=statistics.median(role[1:])
        return seconds

    def advance(self):
        while self.pos<len(self.plans):
            row=self.plans[self.pos]
            mod,ident=row["模块"],row["计划ID"]
            if ident in self.skipped:
                self.pos+=1
                continue
            now=time.monotonic()
            first=mod in "TSCW" and row["分组"] not in self.group_start
            cost=self.cost(row)
            if first:
                cost=statistics.median(self.group_times) if self.group_times else sum(
                    self.cost(r) for r in self.plans if r.get("分组")==row["分组"])
            if self.max_seconds and mod not in "VR" and now-self.started+cost>self.max_seconds:
                return self.finish("预算未启动")
            if first:self.group_start[row["分组"]]=now
            action,n=ACTIONS[mod]
            suffix={"T":".csv","C":f"-{self.previous+1:04d}-压缩逐帧.csv","R":"-朗读.jsonl"}.get(mod,"-混合.csv")
            cursor=len(load_rows(self.path(suffix)))
            if mod=="C":check(cursor==0,"压缩子批次已存在")
            seconds=self.remaining()
            label=f"{self.pos+1}/{len(self.plans)}  {ident}  ·  余约 {max(1,round(seconds/60))} 分钟"
            if mod=="R" and not any(s["模块"]=="R" and s["计划ID"]!="R00" for s in self.steps):
                label=f"{ident}  ·  静音校准中"
            self.current={"计划ID":ident,"模块":mod,"开始时刻":wall(),"游标":cursor,"文件":self.batch+suffix,
                "计划条数":n,"起始请求":"","结束请求":"","已发起":0,"余时估算秒":round(seconds,2)}
            self.t0=now
            self.log("派发",**self.current)
            self.checkpoint("执行中")
            self.notify("progress",label)
            return dict(id=ident,action=action,count=n,label=label,pcm=row.get("PCM文件",""),photos=row.get("候选JPEG",""))
        return self.finish("队列结束")

    def begin(self,req,meta):
        item=self.current
        check(item is not None and item["已发起"]<item["计划条数"],"多余的实验请求")
        code=item["模块"]
        index=item["已发起"]
        check(req==self.previous+1 or (req==0 and code=="R"),"队列请求不连续")
        if code=="R":
            check(req==0 and meta.get("butler") is False and meta.get("voicePrefs")=={"speed":100},"静音参数错误")
        elif code=="C":
            check(meta.get("kind")=="compression" and meta.get("index")==index,"压缩帧顺序异常")
        elif code=="T":
            check(meta.get("kind")=="bulk" and meta.get("repeat")==index//4+1
                  and meta.get("length")==1024*(10,40,80,160)[(index+index//4)%4],"测速请求错误")
        else:
            check(meta.get("kind")=="mixed" and meta.get("mode")==ACTIONS[code][0] and meta.get("route",0)==0,"回放类型或模型不符")
            if code=="V":
                check(meta.get("entry")=="chat" and meta.get("policy")=="D" and meta.get("window")==4096
                      and meta.get("read") is False and meta.get("picture")== (self.plans[self.pos]["条件"]!="U"),"模拟语音配置不符")
            else:
                policy,sample,rep,kb,sec,window=self.frozen[code][index]
                check((meta.get("policy"),meta.get("sample"),meta.get("rep"),meta.get("size"),meta.get("seconds"))==
                      (policy,sample,rep,kb,sec) and (policy!="D" or meta.get("window")==window),"请求与冻结回放计划不符")
        if index==0:item["起始请求"]=req
        if req:self.previous=req
        item["已发起"]+=1
        item["结束请求"]=req
        self.log("发起",计划ID=item["计划ID"],请求=req,序号=index+1)

    def settle(self,params=None):
        s=self.current
        mod=s["模块"]
        plan=self.plans[self.pos]
        rows=load_rows(self.source/s["文件"])[s["游标"]:]
        error=""
        counts=Counter()
        if mod=="R":
            if rows:
                s["朗读行号"]=s["游标"]+1
                counts["通过" if rows[0].get("手机已装载") else "失败"]=1
        else:
            for r in rows:counts[r["结果"] if r["结果"] in COUNTS[:4] else "待查"]+=1
        try:
            check(len(rows)==s["已发起"]==s["计划条数"],"新增记录数或发起次数不符")
            if mod=="R":
                r=rows[0]
                check(r["请求"]==0 and r["静音检测"] and r["语速"]==1,"静音检测记录不符")
                if not hasattr(self,"role"):self.role=r["音色"]
                check(r["音色"]==self.role,"静音音色改变")
            else:
                key="请求编号" if mod=="T" else "请求"
                check(all(int(r[key])==s["起始请求"]+i for i,r in enumerate(rows)),"请求编号不连续")
                if mod=="T":
                    for i,r in enumerate(rows):
                        rep=i//4+1
                        size=(10,40,80,160)[(i+rep-1)%4]*1024
                        check(r["连接批次"]==self.batch and r["类别"]=="数据" and int(r["轮次"])==rep
                              and int(r["载荷字节"])==size,"测速次序不符")
                        if r["结果"]=="通过":
                            check(int(r["收到字节"])==size and abs(size*8/float(r["手机收齐确认毫秒"])-float(r["含确认有效速率kbps"]))<.002,"测速复算不符")
                elif mod=="C":
                    s["压缩子批次"]=self.batch+f'-{s["起始请求"]:04d}'
                    check(all(r["批次"]==s["压缩子批次"] and int(r["序号"])==i+1 for i,r in enumerate(rows)),"压缩序号异常")
                    verify_compression(rows)
                else:
                    check(all(r["批次"]==self.batch and r["模式"]==ACTIONS[mod][0] for r in rows),"混入其他模式")
                    if mod=="V":
                        r=rows[0]
                        check(r["音频摘要"]==plan["PCM_SHA256"] and int(r["音频字节"])==int(plan["PCM字节"]),"语音摘要不符")
                        s["回放"]={k:params[k] for k in ("targets","actual","selected","origin","release")}
                        shots=s["回放"]
                        check(len(shots["targets"])==len(shots["actual"])==(0 if plan["条件"]=="U" else 6),"候选记录数不符")
                        check((int(r["图片字节"])==0)==(plan["条件"]=="U"),"语音附图不符")
                    else:
                        for r,ref in zip(rows,self.frozen[mod]):
                            check((r["策略"],r["样本"],int(r["重复"]),int(r["设定KiB"]),int(r["设定秒"]),int(r["窗口字节"] or 0))==ref,"与内置回放计划不符")
            check(not (counts["取消"] or counts["中断"] or counts["待查"]),"存在非正常结束记录")
            check(params is not None,"记录已落盘，但未收到手机完成回执")
        except (KeyError,IndexError,TypeError,ValueError,ZeroDivisionError) as exc:
            error=str(exc)[:140]
        complete=not error
        if len(rows)>s["已发起"]:
            counts=Counter({"待查":s["已发起"]})
        missing=s["已发起"]-sum(counts.values())
        counts["取消" if params and params.get("cancel") else "中断"]+=missing
        counts["未启动"]=s["计划条数"]-s["已发起"]
        s.update({k:counts[k] for k in COUNTS})
        s.update(结束时刻=wall(),实际秒=round(time.monotonic()-self.t0,3),完整=complete,异常=error,
                 状态=("完整" if not counts["失败"] else "完整含失败") if complete else "未完整")
        self.steps.append(s)
        self.log("结算",**s)
        self.current=None
        self.pos+=1
        if mod in "TSCW" and complete:
            self.estimates[mod]=statistics.median(t["实际秒"] for t in self.steps if t["模块"]==mod and t["完整"])
        if mod in "TSCW" and self.pos%4==0 and complete:
            self.group_times.append(time.monotonic()-self.group_start[plan["分组"]])
        self.checkpoint("已结算")
        return error

    def next(self,params):
        check(self.current and params.get("op")=="next" and params.get("id")==self.current["计划ID"],"完成回执不匹配")
        error=self.settle(params)
        if params.get("cancel"):
            self.run["开始后人工介入次数"]=1
            return self.finish("取消或失焦")
        if error:return self.finish("停止："+error)
        return self.advance()

    def finish(self,reason):
        if self.finished:return {"finish":reason}
        self.finished=True
        if self._awake:awake(False)
        if not self.dir or not hasattr(self,"run"):return {"finish":reason}
        if self.current:self.settle()
        self.run["结束时刻"]=wall()
        for r in self.plans[self.pos:]:
            self.skipped.setdefault(r["计划ID"],"预算未启动" if reason=="预算未启动" else "未启动")
        self.log("停止",原因=reason)
        self.checkpoint(reason)
        self.archive()
        self.analyze(self.dir)
        detail=next(iter(self.skipped.values())) if self.skipped and not self.steps else reason
        message=f'{detail} · 完整 {sum(s["完整"] for s in self.steps)}/{len(self.plans)} 套，电脑正在生成摘要。'
        self.notify("progress",message+" "+str(self.dir))
        return {"finish":message}

    def archive(self):
        for name in ("检查点.json","队列事件.jsonl"):
            shutil.copyfile(self.dir/name,self.raw/name)
        suffixes={s["文件"][len(self.batch):] for s in self.steps}
        suffixes.update((".csv","-混合.csv","-手机.jsonl","-电脑.jsonl","-对时.jsonl","-多帧.jsonl","-朗读.jsonl"))
        for suffix in suffixes:
            source=self.path(suffix)
            if not source.is_file():continue
            offset=self.initial.get(suffix,[0,0])[0]
            if source.stat().st_size==offset and suffix!="-对时.jsonl":continue
            with source.open("rb") as f,(self.raw/source.name).open("wb") as out:
                if offset and suffix!="-对时.jsonl":
                    if suffix.endswith(".csv"):out.write(f.readline())
                    f.seek(offset)
                shutil.copyfileobj(f,out)
        files=sorted(x for x in self.raw.iterdir() if x.is_file())
        digests={}
        for p in files:
            with p.open("rb") as f:
                digests[p.name]=hashlib.file_digest(f,"sha256").hexdigest()
        save(self.dir/"原始摘要.json",digests)
