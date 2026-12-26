"""核验一次封存的运行。用法：python -m 实验.队列分析 D:/NearView-实验/运行ID"""
import argparse
from collections import defaultdict
import hashlib
import itertools
import json
from pathlib import Path

from .实验计划 import ACTIONS, COUNTS, MAIN, EXTRA, read, write, check, expected, schedule, fingerprint
from .核对结果 import Events, validate_assets, validate_visual, verify_one, pct
from .队列统计 import (WAIT,FIRST,TEXT,GAP,END,baseline,scheduling,compression,
                         questions,voice_pairs,groups,refs)
from 电脑端.压缩实验 import verify as verify_compression
from 电脑端.实测复核 import clocks, data

DEFAULTS={"T":"蓝牙测速","S":"调度","C":"压缩","W":"窗口","P":"配对问答","V":"模拟取景","R":"角色静音检测"}
COUNTERS=("计划条数","已发起",*COUNTS)
ERRORS=(ValueError,IndexError,KeyError,TypeError,ZeroDivisionError,StopIteration,AssertionError)


def read_run(folder):
    raw=folder/"raw"
    expected_hash=json.loads((folder/"原始摘要.json").read_text("utf8"))
    check(set(expected_hash)=={p.name for p in raw.iterdir() if p.is_file()},"原始文件清单变化")
    for name,digest in expected_hash.items():
        with (raw/name).open("rb") as f:
            check(hashlib.file_digest(f,"sha256").hexdigest()==digest,"原始摘要不符 "+name)
    return json.loads((raw/"检查点.json").read_text("utf8"))


def check_events(r,phone,pc,assets):
    check(phone and pc,"缺少逐包事件")
    verify_one(r,phone,pc,assets)
    acks=[e["bytes"] for e in pc if e["event"]=="IMG_ACK"]
    sent=[e["bytes"] for e in pc if e["event"]=="DATA"]
    check(acks==list(itertools.accumulate(sent)),"图片累计确认异常")
    r["累计确认字节"]=acks[-1] if acks else 0
    r["语音间隔数"]=sum(e["event"]=="AUDIO" for e in pc)-1
    starts={e["event"]:e["us"] for e in pc}
    for name in ("ASR_FINAL","MODEL_START","FIRST_TEXT"):
        if name in starts:r["电脑开始至"+name+"毫秒"]=(starts[name]-starts["BEGIN"])/1000


def timeline(r,phone,pc):
    for side,events,origin,names in (("手机",phone,"PRESS",("PCM","IMG_CHUNK","RELEASE","READY")),
                                     ("电脑",pc,"BEGIN",("DATA","AUDIO","IMG_ACK"))):
        start=next(e["us"] for e in events if e["event"]==origin)
        for e in events:
            if e["event"] in names:
                yield dict(**refs([r]),原始端=side,事件文件=r["批次"]+"-"+side+".jsonl",策略=r["策略"],事件=e["event"],相对毫秒=(e["us"]-start)/1000,
                           序号=e["seq"],字节=e["bytes"],松手前已写图字节=r["松手前已写图字节"],
                           电脑首包等待毫秒=r[FIRST])


def check_voice(r,step,plan,phone,pc,frames,assets):
    meta=step["回放"]
    times=meta["actual"]
    selected=meta["selected"]
    total=int(plan["标称录音毫秒"])*1000
    goal=[] if plan["条件"]=="U" else [meta["origin"]+total*k//100 for k in (5,15,40,50,80,90)]
    check(meta["targets"]==goal and len(times)==len(goal),"候选时间表不符")
    check(r["音频摘要"]==plan["PCM_SHA256"] and r["音频字节"]==plan["PCM字节"],"语音原件不符")
    stamps={e["event"]:e["us"] for e in phone}
    check(stamps["RELEASE"]==meta["release"] and stamps["AUDIO_START"]==meta["origin"],"音频起止不符")
    sound=[e for e in phone if e["event"]=="PCM"]
    arrivals=[e for e in pc if e["event"]=="AUDIO"]
    check(len(sound)==len(arrivals)==int(plan["PCM包数"]) and all(e["seq"]==i and e["bytes"]==640
          for part in (sound,arrivals) for i,e in enumerate(part)),"音频分帧不符")
    check((stamps["READY"]-stamps["RELEASE"])==round(1000*float(r[WAIT])),"语音收齐计时错误")
    lateness=[(e["capture_us"]-meta["origin"]-i*20000)/1000 for i,e in enumerate(sound,1)]
    row=dict(**refs([r]),配对组=plan["配对组"],条件=plan["条件"],实际帧数=len(selected),
             图片字节=int(r["图片字节"]),松手至确认毫秒=r[WAIT],松手至首字毫秒=r[TEXT],
             目标微秒=goal,实际微秒=times,候选晚到毫秒=[(x-y)/1000 for x,y in zip(times,goal)],
             选中序号=selected,音频晚到P95毫秒=pct(lateness),音频最晚毫秒=max(lateness))
    if not goal:
        check(not selected and not row["图片字节"] and int(r["请求"]) not in frames,"无图条件出现附图")
        return row
    frame=frames[int(r["请求"])]
    check(1<=len(selected)<=3 and selected==sorted(set(selected)) and all(1<=i<=6 for i in selected),"选择序号不符")
    sizes=[int(assets[plan["候选JPEG"].split("|")[i-1]]["字节"]) for i in selected]
    check(frame["模式"]=="语音" and frame["帧数"]==len(selected) and frame["各帧字节"]==sizes and
          frame["总字节"]==row["图片字节"]==32+12*len(selected)+sum(sizes) and
          frame["采集微秒"]==[times[i-1] for i in selected],"语音 NVT1 长度或选帧时刻不符")
    row.update(松手至图像就绪毫秒=(stamps["IMAGE_READY"]-stamps["RELEASE"])/1000,
               图像就绪至确认毫秒=(stamps["READY"]-stamps["IMAGE_READY"])/1000,
               包含中间画面=bool({3,4}.intersection(selected)))
    return row


class Audit:
    def __init__(self,folder):
        self.folder=Path(folder)
        self.raw=self.folder/"raw"
        self.out=self.folder/"derived"
        self.out.mkdir(exist_ok=True)
        self.run=read_run(self.folder)
        self.batch=self.run["连接批次"]
        self.assets=validate_assets()
        check(fingerprint(self.assets)==self.run["配置"]["assets"],"运行素材已变更")
        check(schedule(self.run["配置"],self.assets,self.raw)==self.run["计划"],"原始排期与执行计划不符")
        self.base={"运行ID":self.run["运行ID"],"连接批次":self.batch,"来源":self.run["来源"]}
        self.issues=[]
        self.plans=[]
        self.records=defaultdict(list)
        self.lines=[]
        self.figures={}
        self.tables={}
        self.entries={}

    def path(self,suffix):
        return self.raw/(self.batch+suffix)

    def save(self,name,rows,unit="",span=""):
        self.tables[name]=rows
        context=dict(self.base)
        if unit:context.update(单位=unit,计时起止=span)
        if rows:write(self.out/(name+".csv"),[context|r for r in rows])

    def chart(self,name,rows,unit,span):
        if rows:
            self.save(name,rows,unit,span)
            self.figures[name]=rows

    def issue(self,plan,msg,req=""):
        self.issues.append(dict(计划ID=plan,请求=req,异常=str(msg) or type(msg).__name__))

    def inspect(self):
        log=data(self.raw/"队列事件.jsonl")
        seen=defaultdict(list)
        for e in log:
            check(e["连接批次"]==self.batch,"队列事件混入其他连接")
            if e["事件"]=="发起":seen[e["计划ID"]].append(e["请求"])
        steps={s["计划ID"]:s for s in self.run["已结算"]}
        phone,pc=(Events(self.path("-"+side+".jsonl"),self.batch) for side in ("手机","电脑"))
        frames={r["请求"]:r for r in data(self.path("-多帧.jsonl"))} if self.path("-多帧.jsonl").is_file() else {}
        files={}
        previous=self.run["起始请求前值"]
        for plan in self.run["计划"]:
            ident,mod=plan["计划ID"],plan["模块"]
            n=ACTIONS[mod][1]
            step=steps.get(ident)
            if step is None:
                check(not seen[ident],"未启动的任务有发起记录")
                reason=self.run["未派发原因"].get(ident,"未启动")
                step=dict(计划ID=ident,模块=mod,状态=reason,完整=False,计划条数=n,已发起=0,实际秒="",
                          **{k:n if k=="未启动" else 0 for k in COUNTS})
            check(n==step["计划条数"]==step["已发起"]+step["未启动"]==sum(step[k] for k in COUNTS),"计数不守恒 "+ident)
            reqs=seen[ident]
            check(len(reqs)==step["已发起"] and reqs==([0]*len(reqs) if mod=="R" else list(range(previous+1,previous+1+len(reqs)))),
                  "发起事件或请求号异常 "+ident)
            if reqs and mod!="R":previous=reqs[-1]
            self.plans.append(step)
            self.entries[ident]=step
            if step.get("异常"):self.issue(ident,step["异常"])
            if not reqs:continue
            name=step["文件"]
            check(Path(name).name==name and name.startswith(self.batch),"批次文件名不符")
            if name not in files:
                path=self.raw/name
                files[name]=(data(path) if name.endswith(".jsonl") else read(path)) if path.is_file() else []
            offset=self.run["起始游标"].get(name[len(self.batch):],[0,0])[1]
            start=step["游标"]-max(0,offset-int(name.endswith(".csv")))
            part=files[name][start:start+len(reqs)]
            if len(part)!=len(reqs):self.issue(ident,"发起数与落盘数不同")
            if mod=="C" and step["完整"]:
                try:verify_compression(part)
                except ERRORS as exc:
                    self.issue(ident,exc)
                    continue
            refs_plan=expected(mod) if mod in "SWP" else None
            points=[]
            for j,(req,raw) in enumerate(zip(reqs,part)):
                try:
                    row=dict(raw,计划ID=ident,原始文件=name,原始定位=req,请求=req,套完整=step["完整"])
                    check(req==int(raw["请求编号" if mod=="T" else "请求"]),"请求号不匹配")
                    if mod=="R":
                        num=step["朗读行号"]
                        check(num==step["游标"]+1 and req==0 and raw["静音检测"] and raw["语速"]==1,"角色设置或行号不符")
                        row.update(原始定位=num,朗读行号=num,用途=plan["用途"],下行音频字节=raw["音频字节"],有效数量=1)
                        self.records[mod].append(row)
                        continue
                    if raw["结果"]!="通过":continue
                    if mod=="T":
                        size=int(raw["载荷字节"])
                        check(raw["连接批次"]==self.batch and raw["类别"]=="数据" and size==int(raw["收到字节"]) and
                              size==1024*(10,40,80,160)[(j+j//4)%4] and int(raw["轮次"])==j//4+1 and
                              abs(size*8/float(raw["手机收齐确认毫秒"])-float(raw["含确认有效速率kbps"]))<.002,"测速字节或速率复算不符")
                    elif mod=="C":
                        check(raw["批次"]==self.batch+f'-{reqs[0]:04d}' and int(raw["序号"])==j+1,"压缩子批次不符")
                    else:
                        check(raw["批次"]==self.batch and raw["模式"]==ACTIONS[mod][0],"批次或模式不符")
                        left,right=phone.take(req),pc.take(req)
                        if mod=="V":
                            row=check_voice(row,step,plan,left,right,frames,self.assets)
                            row.update(请求=req,套完整=step["完整"])
                        else:
                            check((raw["策略"],raw["样本"],int(raw["重复"]),int(raw["设定KiB"]),int(raw["设定秒"]),
                                   int(raw["窗口字节"] or 0))==refs_plan[j],"回放顺序错误")
                            check_events(row,left,right,self.assets)
                            if mod=="S" and (raw["设定KiB"],raw["设定秒"],raw["重复"])==("120","1","1"):
                                points.extend(timeline(row,left,right))
                    self.records[mod].append(row)
                except ERRORS as exc:self.issue(ident,exc,req)
            if mod=="S" and step["完整"] and not self.lines and len({p["策略"] for p in points})==4:
                self.lines=points
        self.sync={}
        if self.path("-对时.jsonl").exists():
            try:
                summary,detail=clocks(data(self.path("-对时.jsonl")))
                self.sync=summary[0]
                self.save("连接对时逐轮",detail)
                self.save("连接对时汇总",summary)
            except ERRORS as exc:self.issue("连接对时",exc)
        self.register()

    def register(self):
        extra={r["计划ID"]:r for k in "VR" for r in self.records[k]}
        for name in (MAIN,EXTRA):
            if not (self.raw/name).exists():continue
            rows=read(self.raw/name)
            for r in rows:
                ident=r["计划ID"]
                if ident not in self.entries:continue
                s=self.entries[ident]
                for key in r.keys() & s.keys():
                    r[key]=s[key]
                if s["已发起"]:
                    r["连接批次"]=self.batch
                    if name==MAIN:r["日志目录"]="../raw"
                    else:r["请求号"]=s["起始请求"]
                if ident in extra:
                    item=extra[ident]
                    for k in r.keys() & item.keys():r[k]=item[k]
            write(self.out/name,rows)
        overview=[]
        for (m,),steps in groups(self.plans,"模块").items():
            row=dict(模块=m,项目=DEFAULTS[m],计划ID="、".join(r["计划ID"] for r in steps),
                **{k:sum(s[k] for s in steps) for k in COUNTERS},完整套数=sum(s["完整"] for s in steps),
                计划套数=len(steps),实际秒=round(sum(s["实际秒"] or 0 for s in steps),3),
                原始文件="检查点.json",原始定位="已结算 / 未派发原因",有效数量=len(self.records[m]))
            if m=="R":row["有效数量"]=sum(r["手机已装载"] and r["用途"]=="正式" for r in self.records[m])
            overview.append(row)
        self.total=dict(模块="全部",项目="含切换用时",计划ID="全部所选",
            **{k:sum(s[k] for s in overview) for k in COUNTERS+("完整套数","计划套数","有效数量")},
            实际秒=self.run["已用秒"],开始后人工介入次数=self.run["开始后人工介入次数"],
            原始文件="检查点.json",原始定位="开始时刻至结束时刻")
        self.save("表1 样本与时间成本",overview+[self.total],"次、套、秒","派发至结算，合计按整次墙钟")
        self.save("队列逐套",self.plans)

    def aggregate(self):
        for code,rows in self.records.items():
            if code in "TSWCP":self.save(DEFAULTS[code]+"逐轮",rows)
        self.chart("图1 链路基线",baseline(self.records["T"]),"ms、kbps","手机开始发送至收到 READY，另计 PING 往返")
        self.chart("图2 图音发送时间线",self.lines,"ms、B","手机相对 PRESS，电脑相对 BEGIN，ACK 字节为累计值")
        stable=[]
        for mod,chart in (("S","图3 调度取舍"),("W","图4 窗口")):
            title=DEFAULTS[mod]
            rows=self.records[mod]
            cells,pairs,per_set,summary=scheduling(rows,mod=="W")
            for cell in cells:
                step=self.entries[cell["计划ID"]]
                cell["本格未通过或缺失"]=5-cell["有效数量"]
                cell["本套失败"]=step["失败"]
            self.chart(chart,cells,"ms、B、%","手机松手至确认，电脑 BEGIN 至首包及相邻音频包间隔")
            self.save(title+"逐对差",pairs,"ms","同套同输入同重复相减")
            self.save(title+"逐套差",per_set,"ms","五对差值的中位数")
            self.save(title+"跨套差",summary,"ms","各完整套配对中位数的分布")
            if mod=="S":
                main=[r for r in per_set if (r["设定KiB"],r["设定秒"],r["对照"])==(120,1,"D−A")]
                if any(r["完整"] for r in main):
                    self.chart("图3补充 逐套变化",main,"ms","120 KiB 和 1 秒，D 减 A，每套五对的中位数")
                for r in main:
                    stable.append(r|{"模块":"S"})
            self.save(title+"核对表",[dict(计划ID=s["计划ID"],通过=s["通过"],核验通过=sum(r["计划ID"]==s["计划ID"] for r in rows),
               缺对数=sum(r["缺对数"] for r in per_set if r["计划ID"]==s["计划ID"])) for s in self.plans if s["模块"]==mod])
        diffs,summary=compression([r for r in self.records["C"] if r["套完整"]])
        self.save("压缩逐对差",diffs,"ms、B、dB","同一输入减整图 JPEG")
        self.chart("图5 压缩",summary,"%、ms、dB","同场景上行总量比，编码开始至手机确认配对差")
        if self.records["P"]:
            detail,order=questions(self.records["P"],validate_visual())
            self.save("配对先后顺序",order)
            self.chart("图6 配对问答",detail,"ms","松手至确认、首字、全文的 D 减 A")
        if self.records["V"]:
            self.chart("图7 模拟取景",self.records["V"],"B、ms、μs","松手至确认，时间戳为手机单调时钟")
            self.save("取景逐对差",voice_pairs(self.records["V"]))
        if self.records["R"]:
            rows=self.records["R"]
            self.save("角色静音逐轮",rows)
            self.chart("图7补充 音频下行",[r for r in rows if r["用途"]=="正式" and r["手机已装载"]],
                "ms、B","合成与发送至手机装载确认，未计预热、外放")
        self.save("核验异常",self.issues)
        to_check={"S":("调度逐对差",80),"W":("窗口逐对差",15),"C":("压缩逐对差",36),"P":("图6 配对问答",50)}
        for code,(name,n) in to_check.items():
            actual=sum(1 for r in self.tables.get(name,[]) if r.get("对照")!="4−4 KiB")
            want=n*sum(s["模块"]==code and s["已发起"]>0 for s in self.plans)
            if want:
                stable.append(dict(计划ID="全部已启动"+code,模块=code,对照="全部对照",有效数量=actual,缺对数=want-actual,
                                   原始文件="检查点.json",原始定位=name))
        count=len({r["配对组"] for r in self.run["计划"] if r["模块"]=="V" and self.entries[r["计划ID"]]["已发起"]})
        if count:
            actual=len(self.tables.get("取景逐对差",[]))
            stable.append(dict(计划ID="全部已启动V",模块="V",对照="J−U、M−J",有效数量=actual,缺对数=2*count-actual,
                               原始文件="检查点.json",原始定位="取景逐对差"))
        stable.append(dict(计划ID="本连接",模块="对时",有效数量=self.sync.get("有效轮数",""),
                           原始文件=self.batch+"-对时.jsonl",原始定位="全连接",核验异常数=len(self.issues),**self.sync))
        self.save("表2 稳定性",stable,"ms、次","按套配对，对时每轮独立复核")


def analyze(folder,render=True):
    a=Audit(folder)
    a.inspect()
    a.aggregate()
    if render:
        from .队列图表 import report
        report(a)
    print(a.base,a.total,"核验异常",len(a.issues))
    return a


if __name__=="__main__":
    parser=argparse.ArgumentParser(description="仅分析指定运行目录，不扫描其他连接")
    parser.add_argument("folder",type=Path)
    parser.add_argument("--no-plots",action="store_true",help="只生成数据表")
    args=parser.parse_args()
    run=analyze(args.folder,not args.no_plots)
    if run.issues:raise SystemExit(2)
