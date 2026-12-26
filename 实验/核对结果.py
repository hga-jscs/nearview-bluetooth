"""核对冻结题库、发包计划、两端日志与回放输入。按链路、批次和整套实验分开汇总。"""
import csv, hashlib, json, math, random, statistics, zipfile
from collections import Counter
import itertools
from pathlib import Path
from PIL import Image
from .视觉测试 import ROOT as V, SIZES, TYPES, SEED, grade, dump, filehash

ROOT=V.parent
ASSETS=ROOT/"手机端/app/src/main/assets"
def read(p):
    with p.open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))
def check(ok,why):
    if not ok:raise ValueError(why)
def median(x):
    return round(statistics.median(x),3) if x else ""
def pct(x):
    return round(sorted(x)[math.ceil(len(x)*.95)-1],3) if x else ""
def collect(group,k):
    return [float(r[k]) for r in group if r[k]!=""]
def speed(group,k):
    return median(collect(group,k))

def validate_visual():
    labels=read(V/"题库.csv");rows=read(V/"逐题.csv");cfg=json.loads((V/"固定配置.json").read_text("utf8"))
    check(Counter(x["类别"] for x in labels)==dict(zip(TYPES,[20,20,10])),"50 题分类错误")
    check(filehash(V/"题库.csv")==cfg["manifest"],"题库与冻结配置不符")
    order=[(r["编号"],str(s)) for r in labels for s in SIZES]
    random.Random(SEED+1).shuffle(order)
    check(set(order)=={(x["编号"],x["长边"]) for x in rows} and len(set(order))==len(rows)==150,"缺题或重复")
    check(len(cfg["images"])==len(rows),"图片总数异常")
    frozen=dict(zip(order,cfg["images"]))
    byid={x["编号"]:x for x in labels}
    for n,t in byid.items():
        check(filehash(V/"原图"/(n+".png"))==t["原图摘要"],"原图有变动 "+n)
    for x in rows:
        n=x["编号"];side=x["长边"];p=V/side/(n+".jpg");target=byid[n]
        check(filehash(p)==frozen[n,side],f"JPEG 有变动 {side} {n}")
        check(p.stat().st_size==int(x["字节"])==int(target["字节"+side]),"JPEG 总量变化")
        with Image.open(p) as im:check(max(im.size)==int(side),"尺寸错误")
        check(all(x[k]==target[k] for k in ("类别","参考答案","问题")),"标注与题库不符")
        check(x["判定"]==("运行失败" if x["错误"] else grade(x["原始回答"],target["参考答案"])),"判分不一致")
    for r in read(V/"汇总.csv"):
        subset=[t for t in rows if t["长边"]==r["长边"] and r["类别"] in ("全部",t["类别"])]
        check(len(subset)==int(r["题数"]),"汇总题数不一致")
        for status in ("答对","读错","漏答","看不清","运行失败"):
            check(sum(t["判定"]==status for t in subset)==int(r[status]),"汇总计数不一致")
        if r["类别"]=="全部":print(r["长边"],r["答对"],sum(int(x["字节"]) for x in subset),"bytes")
    return byid
def validate_assets():
    index={i["文件"]:i for i in read(ROOT/"实验/回放清单.csv")}
    file=ROOT/"手机端/近景助手.apk"
    check({p.name for p in ASSETS.iterdir() if p.is_file()}==set(index),"手机素材目录与回放清单不一致")
    for name,row in index.items():
        path=ASSETS/name
        check(filehash(path)==row["SHA256"] and path.stat().st_size==int(row["字节"]),name+" 源素材已变化")
        if name.startswith("q") and name.endswith(".jpg"):
            check(row["SHA256"]==filehash(V/"640"/name[1:]),name+" 与纯视觉输入不一致")
    if not file.exists():
        print("已核对源素材，未找到 APK，跳过安装包回读校验")
        return index
    with zipfile.ZipFile(file) as apk:
        check({n[7:] for n in apk.namelist() if n.startswith("assets/")}==set(index),"APK 素材文件有出入")
        for name,row in index.items():
            b=apk.read("assets/"+name)
            check(len(b)==int(row["字节"]) and hashlib.sha256(b).hexdigest()==row["SHA256"]==filehash(ASSETS/name),name+" 文件错误")
            if name.startswith("q") and name.endswith(".jpg"):
                check(row["SHA256"]==filehash(V/"640"/name[1:]),name+" 与纯视觉输入不一致")
    print("APK",len(index),"个文件一致")
    return index

def record_files(folder,pattern):
    """自动队列的封存副本只由队列分析读取，常规汇总不得在 raw 里写表。"""
    return (p for p in folder.rglob(pattern) if "队列回环" not in p.parts and p.parent.name!="raw")


def stream(path,batch):
    """两端均按请求写一段有序的事件。只在内存里保留当前请求。"""
    prior=0
    if not path.is_file():return
    with path.open(encoding="utf8") as f:
        records=(json.loads(line) for line in f if line.strip())
        for req,rows in itertools.groupby(records,lambda e:e["request_id"]):
            part=list(rows)
            check(req>prior and all(e["batch"]==batch for e in part),"事件顺序或批次异常")
            yield req,part
            prior=req


class Events:
    def __init__(self,path,batch):
        self.source=stream(path,batch)
        self.current=next(self.source,None)

    def take(self,req):
        while self.current and self.current[0]<req:
            self.current=next(self.source,None)
        if self.current and self.current[0]==req:
            _,part=self.current
            self.current=next(self.source,None)
            return part
        return []


def verify_one(r,send,recv,assets):
    p=r["策略"];pic,voice=r["样本"].split("_")
    for k,suffix,name in [("图像",".jpg",pic),("音频",".pcm",voice)]:
        m=assets[name+suffix]
        check(r[k+"摘要"]==m["SHA256"],"素材摘要错误")
        check(r[("图片" if k=="图像" else k)+"字节"]==m["字节"],"PCM 或 JPEG 字节错误")
    for side in (send,recv):
        check(all(a["batch"]==r["批次"] and a["policy"]==p and a["sample"]==r["样本"] for a in side),"日志关联失败")
    for a,b,c in [("PCM","AUDIO","音频字节"),("IMG_CHUNK","DATA","图片字节")]:
        x=[(item["seq"],item["bytes"]) for item in send if item["event"]==a]
        y=[(item["seq"],item["bytes"]) for item in recv if item["event"]==b]
        check(x==y and sum(v for _,v in x)==int(r[c]) and [i for i,_ in x]==list(range(len(y))),"分帧不符")
    stamps={t["event"]:t["us"] for t in send}
    check(stamps["READY"]-stamps["RELEASE"]==round(float(r["松手至确认毫秒"])*1000),"确认时差不符")
    if r["松手至首字毫秒"]:
        check(stamps["FIRST_TEXT"]-stamps["RELEASE"]==round(float(r["松手至首字毫秒"])*1000),"首字时差不符")
    if r["松手至全文毫秒"]:
        check(stamps["DONE"]-stamps["RELEASE"]==round(float(r["松手至全文毫秒"])*1000),"全文时差不符")
    if p=="D":
        window=int(r["窗口字节"])
        check(window in (2048,4096,8192,16384) and (r["模式"]=="window" or window==4096)
              and 0<=int(r["图片在途峰值"])<=window,"窗口超限")
    if p=="A":check(int(r["松手前已写图字节"])==0,"顺序策略提前传图")
    pcm=[i for i in send if i["event"]=="PCM"]
    incoming=[i for i in recv if i["event"]=="AUDIO"]
    # 从本端 BEGIN 到首包，避免把先传图导致的整段静音排除在间隔统计之外。
    started=next(i["us"] for i in recv if i["event"]=="BEGIN")
    r["电脑首包等待毫秒"]=(incoming[0]["us"]-started)/1000
    r["手机首包排队毫秒"]=(pcm[0]["us"]-pcm[0]["capture_us"])/1000
    r["手机最大排队毫秒"]=max((i["us"]-i["capture_us"])/1000 for i in pcm)
    r["语音排队复算"]=pct([(i["us"]-i["capture_us"])/1000 for i in pcm])
    check(r["语音排队复算"]==float(r["语音队列P95毫秒"]),"语音排队不符")
    for attr,events,tag,key in [("采集",send,"PCM","capture_us"),("接收",recv,"AUDIO","us")]:
        z=[x[key] for x in events if x["event"]==tag]
        gaps=[(b-a)/1000 for a,b in zip(z,z[1:])]
        r[attr+"间隔P95毫秒"]=pct(gaps);r[attr+"最大间隔毫秒"]=max(gaps)
    check(float(r["语音间隔P95毫秒"])==r["接收间隔P95毫秒"],"音频接收间隔不符")
    check(float(r["语音最大间隔毫秒"])==r["接收最大间隔毫秒"],"最大空档不符")
    r["含首包最长等待毫秒"]=max(r["电脑首包等待毫秒"],r["接收最大间隔毫秒"])

def transport(rows):
    out=[]
    for kb in ("40","120"):
        for secs in ("1","3"):
            for policy in "ABCD":
                group=[r for r in rows if (r["设定KiB"],r["设定秒"],r["策略"])==(kb,secs,policy)]
                good=[r for r in group if r["结果"]=="通过"]
                check(len(group)==5,"五次重复不齐")
                out.append({"链路":rows[0]["链路"],"设定KiB":kb,"语音秒":secs,"策略":policy,"总数":5,"通过":len(good),
                    "确认中位毫秒":speed(good,"松手至确认毫秒"),"提前写图中位字节":speed(good,"松手前已写图字节"),
                    "首包排队中位毫秒":speed(good,"手机首包排队毫秒"),"电脑首包等待中位毫秒":speed(good,"电脑首包等待毫秒"),
                    "含首包最长等待中位毫秒":speed(good,"含首包最长等待毫秒"),
                    "队列P95中位毫秒":speed(good,"语音队列P95毫秒"),"采集间隔P95中位毫秒":speed(good,"采集间隔P95毫秒"),
                    "接收间隔P95中位毫秒":speed(good,"语音间隔P95毫秒"),"最大空档毫秒":max(collect(good,"语音最大间隔毫秒"),default="")})
    return out

def paired(rows,labels):
    details=[];summary=[];timeline={};grade_counts={}
    for r in rows:
        n=r["样本"][1:3];p=r["策略"]
        check((n,p) not in timeline,"题号与策略重复")
        timeline[n,p]=r
        r["判定"]=grade(r["回放回答"],labels[n]["参考答案"]) if r["结果"]=="通过" else "运行失败"
    for n,t in labels.items():
        a,d=timeline[n,"A"],timeline[n,"D"]
        row={k:t[k] for k in ("编号","类别","问题","参考答案")}
        for p,r in [("A",a),("D",d)]:
            for k in ("请求","回放识别","回放回答","判定","松手至确认毫秒","松手至首字毫秒","松手至全文毫秒"):
                row[p+k]=r[k]
        for k in ("松手至确认毫秒","松手至首字毫秒","松手至全文毫秒"):
            row["D减A"+k]=round(float(d[k])-float(a[k]),3) if a[k] and d[k] else ""
        row["识别一致"]=int(a["回放识别"]==d["回放识别"])
        row["答案一致"]=int(a["回放回答"]==d["回放回答"])
        details.append(row)
    for p in "AD":
        group=[r for r in rows if r["策略"]==p];ok=[r for r in group if r["结果"]=="通过"]
        counts=Counter(r["判定"] for r in group)
        summary.append({"链路":rows[0]["链路"],"策略":p,"题数":len(group),
            **{k:counts[k] for k in ("答对","读错","看不清","漏答","运行失败")},
            "准确率":f'{counts["答对"]/len(group):.1%}',"失败率":f'{(len(group)-len(ok))/len(group):.1%}',
            "确认中位毫秒":speed(ok,"松手至确认毫秒"),"首字中位毫秒":speed(ok,"松手至首字毫秒"),
            "首字P95毫秒":pct(collect(ok,"松手至首字毫秒")),"全文中位毫秒":speed(ok,"松手至全文毫秒"),
            "全文P95毫秒":pct(collect(ok,"松手至全文毫秒"))})
    print("A、D 识别相同",sum(i["识别一致"] for i in details),"回答相同",sum(i["答案一致"] for i in details),
        "逐题 D-A 首字中位差",speed(details,"D减A松手至首字毫秒"))
    return details,summary

def window_summary(rows):
    out=[]
    for window in (2048,4096,8192,16384):
        group=[r for r in rows if int(r["窗口字节"])==window]
        good=[r for r in group if r["结果"]=="通过"]
        check(len(group)==5,"各档窗口应有五次重复")
        out.append({"链路":group[0]["链路"],"窗口KiB":window//1024,"总数":len(group),"通过":len(good),
                    "确认中位毫秒":speed(good,"松手至确认毫秒"),
                    "电脑首包等待中位毫秒":speed(good,"电脑首包等待毫秒"),
                    "接收间隔P95中位毫秒":speed(good,"接收间隔P95毫秒"),
                    "在途峰值字节":max((int(r["图片在途峰值"]) for r in good),default="")})
    return out


def process(path,labels,assets,write=dump):
    rows=read(path)
    if not rows:return 0
    batch=path.stem.removesuffix("-混合")
    check(all(r["批次"]==batch and r["链路"]==rows[0]["链路"] for r in rows),"批次或链路混入")
    paths=lambda name:path.parent/(batch+"-"+name)
    mobile=Events(paths("手机.jsonl"),batch)
    desktop=Events(paths("电脑.jsonl"),batch)
    for r in rows:
        if r["模式"] in ("transport","paired","window") and r["结果"] not in ("取消","中断"):
            req=int(r["请求"])
            verify_one(r,mobile.take(req),desktop.take(req),assets)
    full=0
    for mode in ("transport","paired","window"):
        plan=([("D","size120","voice1",str(rep),"120","1") for rep in range(1,6) for _ in range(4)]
              if mode=="window" else [s.split() for s in (ASSETS/(mode+".txt")).read_text("ascii").splitlines() if s.strip()])
        trials=[r for r in rows if r["模式"]==mode]
        if not trials:continue
        target={"transport":80,"paired":100,"window":20}[mode]
        check(len(plan)==target,"计划长度错误")
        sets=[];part=[]
        for r in trials:
            if r["结果"] in ("取消","中断"):
                part=[];continue
            if mode=="window":
                if r["重复"]=="1" and r["窗口字节"]=="2048" and part:
                    print(batch,"窗口实验重新开始，保留之前未完成的逐轮记录")
                    part=[]
                expected=2048<<((len(part)%4+len(part)//4)%4)
                check(int(r["窗口字节"])==expected,"窗口顺序错误")
            method,pic,speech,rep,size,seconds=plan[len(part)]
            check((r["策略"],r["样本"],r["重复"],r["设定KiB"],r["设定秒"])==(method,pic+"_"+speech,rep,size,seconds),"与冻结计划不一致 "+r["请求"])
            part.append(r)
            if len(part)==target:sets.append(part);part=[]
        if not sets:print(batch,mode,"未完成，保留原始数据，不合并");continue
        for idx,s in enumerate(sets):
            full+=1
            prefix=f"第{idx+1}组-" if len(sets)>1 else ""
            print(batch,s[0]["链路"],mode,len(s),Counter(x["结果"] for x in s))
            if mode=="transport":
                write(paths(prefix+"调度汇总.csv"),transport(s))
                write(paths(prefix+"调度逐轮.csv"),s)
            elif mode=="window":
                write(paths(prefix+"窗口汇总.csv"),window_summary(s))
                write(paths(prefix+"窗口逐轮.csv"),s)
            else:
                details,summary=paired(s,labels)
                write(paths(prefix+"配对逐题.csv"),details);write(paths(prefix+"配对汇总.csv"),summary)
    return full
def run():
    labels=validate_visual();assets=validate_assets()
    for folder in [ROOT/"本机检查",ROOT/"联测记录",ROOT/"在线记录",ROOT/"接口记录"]:
        total=sum(process(p,labels,assets) for p in sorted(record_files(folder,"*-混合.csv")))
        for path in sorted(record_files(folder,"*-压缩逐帧.csv")):
            from 电脑端.压缩实验 import COUNT,verify
            values=read(path)
            if len(values)<COUNT:
                print(path.name,"未完成，不汇总")
                continue
            result=verify(values)
            dump(path.with_name(path.name.replace("压缩逐帧","压缩汇总")),result)
            total+=1
        print(folder.name,"完成整套实验",total)
if __name__=="__main__":run()
