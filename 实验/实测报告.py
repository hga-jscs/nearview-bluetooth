"""复核真机批次并生成离线网页。仅嵌入表格及 16 段固定样音，不读取现场图像或录音。"""
import base64,html,json,wave
from pathlib import Path
from statistics import median
import numpy as np
from 电脑端.实测复核 import data,images,clocks,power
from 电脑端.画面重建 import METHODS
from .核对结果 import ROOT,read
from .视觉测试 import dump
from .关键词复核 import compare
from .朗读对照 import SPEED,TEXTS
LOG=ROOT/"联测记录"
def path_for(kind):
    return max(LOG.glob(kind+"-*/汇总.csv")).parent

def txt(s):return html.escape(str(s))
def tbl(labels,rows):
    body="<thead><tr>"+"".join(f"<th>{txt(x)}</th>" for x in labels)+"</tr></thead>"
    cells=lambda row:"".join(f"<td>{txt(x)}</td>" for x in row)
    return '<div class="scroll"><table>'+body+"<tbody>"+"".join("<tr>"+cells(r)+"</tr>" for r in rows)+"</tbody></table></div>"
def view(rows,keys):
    return tbl(keys,[[r.get(k,"—") for k in keys] for r in rows])

def link(p,name):
    return '<a href="'+txt(p.relative_to(ROOT).as_posix())+'">'+txt(name)+' ↗</a>'

def sound(folder):
    files={}
    for row in read(folder/"逐条.csv"):
        if not row["首轮样音"]:continue
        name=row["类型"];voice=row["音色"]
        filename=name+"-"+voice+".wav"
        if row["首轮样音"]!=filename or name not in TEXTS or voice not in SPEED:raise ValueError("样音文件名异常")
        p=folder/filename
        with wave.open(str(p)) as f:
            if f.getparams()[:3]!=(1,2,16000):raise ValueError("音频格式错误")
            x=np.frombuffer(f.readframes(f.getnframes()),"<i2").astype(float)
        a=x[:len(x)//160*160].reshape(-1,160)
        rms=np.sqrt((a*a).mean(axis=1));voiced=np.flatnonzero(rms>.035*rms.max())
        j=round((max(np.diff(voiced))-1)*10)
        files.setdefault(name,[]).append(dict(name=voice,audio="data:audio/wav;base64,"+base64.b64encode(p.read_bytes()).decode(),
                duration=row["时长秒"],pause=j,input=row["输入文字"],asr=row["样音复听转写"]))
    if sum(map(len,files.values()))!=16:raise ValueError("首轮样音未齐")
    return json.dumps(files,ensure_ascii=False).replace("<","\\u003c")

def matched(rows):
    rows=[r for r in rows if r["标记"]=="对照"]
    if not rows or len(rows)%3:raise ValueError("以连续三次为一组，需等待当前组完成")
    out=[]
    for i in range(0,len(rows),3):
        block=rows[i:i+3]
        g={r["压缩"]:r for r in block}
        if set(g)!=set(METHODS) or len({tuple(x["采集微秒"]) for x in block})!=1 or len({x["选择时刻微秒"] for x in block})!=1:
            raise ValueError("条件不同，禁止配对")
        if [r["请求"] for r in block]!=list(range(block[0]["请求"],block[0]["请求"]+3)):raise ValueError("请求不连续")
        for name in METHODS[1:]:
            a,b=g[METHODS[0]],g[name]
            d={"组":1+i//3,"方法":name,"整图请求":a["请求"],"比较请求":b["请求"]}
            for field in ("总字节","收齐毫秒","首字毫秒","全文毫秒","编码毫秒","含准备首字毫秒","含准备全文毫秒"):
                if field in a and field in b:d[field+"差"]=round(b[field]-a[field],3)
            out.append(d)
    return out

def alternative(m):
    # 对厂商保持到下一次更新的电流做梯形积分，保留跨阶段滞后，用于敏感性检查。
    s=m["原始"]
    w=[abs(v[1])*v[2]/1e9 for v in s]
    return sum((u+v)/2*(b[0]-a[0]) for u,v,a,b in zip(w,w[1:],s,s[1:]))/(s[-1][0]-s[0][0])

def energy(meter,frames):
    paired,windows=power(meter,frames)
    if not paired or len({r["run"] for r in meter})!=1:raise ValueError("指定一轮完整长测")
    for r in paired:
        if "问答瓦" not in r:continue
        a,b=sorted([t for t in meter if t["pair"]==r["组"]],key=lambda m:m["load"])
        if "电池服务" in r["来源"]:
            r["保留滞后值焦耳"]=round((alternative(b)-alternative(a))*b["时长秒"]/b["count"],4)
        r["问答时长秒"]=b["时长秒"]
        r["取景时长秒"]=a["时长秒"]
    valid=[r for r in paired if "问答瓦" in r]
    if not valid:raise ValueError("未找到有效功耗对照，请检查电池采样")
    def avg(k):return sum(r[k+"瓦"]*r[k+"时长秒"] for r in valid)/sum(r[k+"时长秒"] for r in valid)
    total=sum(r["次数"] for r in valid)
    j=sum((r["问答瓦"]-r["取景瓦"])*r["问答时长秒"] for r in valid)/total
    return valid,windows,avg("取景"),avg("问答"),j,paired

def run(batch,preview=False,authors="",online=None):
    path=lambda k:LOG/(batch+"-"+k+".jsonl")
    dest=LOG/("第一轮复核-"+batch)
    sync,shots,meter=[data(path(k)) for k in ("对时","多帧","能耗")]
    if not preview and len(meter)!=6:raise ValueError("需完成 6 段测量")
    end=max(m["start"]+m["原始"][-1][0] for m in meter)
    sync=[r for r in sync if r["样本"][0][0]<=end+5_000_000]
    ids={i for m in meter if m["load"] for i in range(m["first"],m["first"]+m["count"])}
    chosen=[s for s in shots if s["请求"] in ids]
    if len(chosen)!=len(ids) or any(s["标记"]!="对照" for s in chosen):raise ValueError("问答记录不一致")
    if len({tuple(s["采集微秒"]) for s in chosen})!=1:raise ValueError("本报告只比较同一组关键帧")
    times=chosen[0]["采集微秒"]
    gaps="、".join(f"{(b-a)/1000:.1f}" for a,b in zip(times,times[1:]))
    ab=matched(chosen)
    fp,detail=images(chosen,sync)
    if len(fp)!=3:raise ValueError("缺少完整三种方法")
    ok,windows,base,active,extra,paired=energy(meter,chosen)
    c,crows=clocks(sync)
    earlier=sorted(p for p in LOG.glob("*-对时.jsonl") if p<path("对时"))
    prior=data(earlier[-1]) if earlier else sync
    cf,old=clocks(prior)
    fc=cf[0]
    pre=earlier[-1].name.removesuffix("-对时.jsonl") if earlier else batch
    a,b,d=fp
    total=len(chosen)
    n=total//3
    def med(field,method=METHODS[2]):
        return median([r[field+"差"] for r in ab if r["方法"]==method])
    change=med("含准备首字毫秒")
    wins=sum(r["含准备首字毫秒差"]<0 for r in ab if r["方法"]==METHODS[2])
    transfer=med("收齐毫秒")
    save=d["节省%"]
    def diff(v,scale=1):
        return ("缩短" if v<0 else "延长" if v>0 else "相差")+f" {abs(v):.{scale}f}"
    picture=path_for("图像处理")
    voice=path_for("朗读对照")
    noise=path_for("环境噪声")
    keys=path_for("关键帧对照")
    from .图像处理 import aggregate as picture_summary
    from .朗读对照 import aggregate as voice_summary
    from .关键帧对照 import aggregate as sequence_summary
    pictures=picture_summary(read(picture/"逐条.csv"))
    voices=voice_summary(read(voice/"逐条.csv"))
    keyrows=read(keys/"逐条.csv")
    sequence=sequence_summary(keyrows)
    nv,_=compare(read(noise/"转写.csv"),read(noise/"逐题.csv"))
    for folder,computed in ((picture,pictures),(voice,voices),(keys,sequence)):
        if read(folder/"汇总.csv")!=[{k:str(v) for k,v in r.items()} for r in computed]:raise ValueError("明细与汇总不符")
    engine=json.loads((noise/"条件.json").read_text("utf8"))
    for r in nv:r["条件"]=r["环境"]+(" "+r["信噪比dB"]+" dB" if r["信噪比dB"]!="无" else "")
    deck=[]
    for e in (320,640,960):
        p=[r for r in pictures if r["长边"]==e]
        deck.append([str(e)+" px",f'{p[0]["图像字节"]/50/1024:.1f} KiB']+[f'{r["答对"]} / 50' for r in p])
    nn=[]
    for r in nv:
        nn.append([r["条件"],f'{r["逐字一致"]} / {r["录音条件数"]}',f'{r["字错率%"]:.2f}%',
                   f'{r["未原样保留"]} / {r["关键词总数"]}',f'{r["答对"]} / {r["题次"]}',f'{r["正确率%"]:.2f}%',
                   f'{r["原本答对后变错"]} / {r["原本未答对后答对"]}'])
    if not preview:
        dest.mkdir(exist_ok=True)
        for name,rows in (("多帧汇总",fp),("多帧时间",detail),("逐组差值",ab),("电量窗口",windows),("能耗配对",paired),
                          ("对时探针",crows),("前批对时",old),("噪声与关键词",nv)):
            fields=list(dict.fromkeys(k for row in rows for k in row))
            dump(dest/(name+".csv"),[{k:r.get(k,"") for k in fields} for r in rows])
    metrics=[
        ("同一组三帧少传",f"{save:.1f}%","自适应与整图比较"),
        ("含准备首字配对差",f"{change:+.0f} ms",f"{n} 组中 {wins} 组更快"),
        ("连续问答平均功率",f"{active:.2f} W",f"手机端 · {len(ok)} 组有效配对"),
        ("交谈声下正确率",f'{nv[3]["正确率%"]:.0f}%',"0 dB · 原始录音 52%")]
    headline="".join(f"<div><small>{x}</small><strong>{y}</strong><small>{z}</small></div>" for x,y,z in metrics)
    bars=[]
    for r in fp:
        vals=[f'{r["平均字节"]/1024:.2f} KiB',f'{r["收齐中位毫秒"]:.1f} ms',f'{r["含准备首字中位毫秒"]:.1f} ms']
        numbers=[r["平均字节"],r["收齐中位毫秒"],r["含准备首字中位毫秒"]]
        bars.append({"name":r["方法"],"values":numbers,"labels":vals})
    beam=tbl(["方法","轮数","每组字节","编码","收齐确认","发送至首字","含准备首字","含准备全文"],[
        [r["方法"],r["次数"],format(int(r["平均字节"]),","),*[f'{float(v):.1f}' for v in (r["编码中位毫秒"],r["收齐中位毫秒"],r["首字中位毫秒"],r["含准备首字中位毫秒"],
          median(z["含准备全文毫秒"] for z in chosen if z["压缩"]==r["方法"]))]] for r in fp])
    etable=tbl(["配对","取景 W","问答 W","完成次数","每次增量 J","含滞后样本 J","判定"],
        [[r["组"],*[f"{r[k]:.3f}" if k in r else "—" for k in ("取景瓦","问答瓦")],r.get("次数","—"),
          r.get("每次增量焦耳","—"),r.get("保留滞后值焦耳","—"),r["状态"]] for r in paired])
    rates=tbl(["使用强度","6 次/小时","30 次/小时","120 次/小时"],[
        ["问答增加的平均功率"]+[f"{1000*extra*f/3600:.1f} mW" for f in (6,30,120)],
        ["8 小时内增加的能量"]+[f"{8*extra*f/3600:.3f} Wh" for f in (6,30,120)]])
    deltas=[r["每次增量焦耳"] for r in ok]
    updates=[w["电流更新次数"] for w in windows if "电流更新次数" in w]
    sensing=f"每段电流实际只更新了 {min(updates)} 至 {max(updates)} 次" if updates else "电流更新次数未知"
    negative="存在问答功率低于取景功率的配对，短时波动足以影响符号。请把增量作为探索性估计。" if min(deltas)<=0 else "各组方向一致，样本量仍然很小。"
    report=Path(__file__).with_name("报告模板.html").read_text("utf8")
    def interpolated(template,fields):
        import re
        return re.sub(r"@@([A-Za-z0-9_]+)@@",lambda m:str(fields[m[1]]),template)
    smoke=""
    for kind in ("本地","在线"):
        dirs=sorted((ROOT/"本机检查").glob(kind+"多帧回环-*/结果.txt"))
        if not dirs:continue
        result=dirs[-1]
        lines=[s.split() for s in result.read_text("utf8").splitlines() if s.strip()]
        log=data(next(result.parent.glob("*-多帧.jsonl")))
        if lines:
            smoke+=f'<p>{kind}回环共 {len(lines)} 个拍照请求，{sum(x[-1]=="蓝色" for x in lines)} 个正确返回蓝色。320 像素整图条件下，首条回答用时 {log[0]["首字毫秒"]/1000:.2f} 秒。{link(result,"合成题返回记录")}</p>'
    temporal=""
    locations=sorted(LOG.glob("多帧理解-*/汇总.csv"))
    if locations:
        from .多帧理解 import aggregate as temporal_summary
        t=temporal_summary(read(locations[-1].parent/"逐条.csv"))
        temporal=view(t,list(t[0]))+"<p>只改变颜色卡的顺序、帧数和分辨率，分别追问首帧与末帧。时间从本地提交图片算起，不含蓝牙。"+link(locations[-1].parent/"逐条.csv","多帧理解明细")+"</p>"
    if len(locations)>1:
        old_values=read(locations[-2].parent/"逐条.csv")
        new_values=read(locations[-1].parent/"逐条.csv")
        if len(new_values)==len(old_values)==26 and all(all(x[k]==y[k] for k in ("顺序","长边","帧数","问法","预期")) for x,y in zip(old_values,new_values)):
            score=lambda rows:sum(r["判定"]=="答对" for r in rows)
            temporal=(f'<p>长测后给每张图增加序号，并标明第一帧和最后一帧。对相同的 26 道色卡题，合格短答从 {score(old_values)} 个变为 {score(new_values)} 个。原 960 像素四帧的两题中，一题带有多余角色前缀，另一题没有给出有效短答。表中给出改动后的复测结果。{link(locations[-2].parent/"逐条.csv","调整前明细")}</p>'+temporal)
    recorded=""
    if path("朗读").exists():
        checks=[v for v in data(path("朗读")) if v["静音检测"] and v["手机已装载"]]
        if checks:
            r=checks[-1]
            recorded=(f'<p>本批真机静音检测通过。标准音色合成固定短句用时 {r["合成毫秒"]:.0f} 毫秒，回传 {r["音频字节"]:,} 字节至手机确认装载用了 {r["发送至手机装载确认毫秒"]:.0f} 毫秒，两段合计 {(r["合成毫秒"]+r["发送至手机装载确认毫秒"])/1000:.2f} 秒。仅测一次。{link(path("朗读"),"装载记录")}</p>')
    live=""
    if online is not None:
        if not all(c in "0123456789-" for c in online):raise ValueError("在线批次无效")
        folder=ROOT/"在线记录"
        check=json.loads((folder/(online+"-验收.json")).read_text("utf8"))
        real=data(folder/(online+"-多帧.jsonl"))
        if not (len(real)==1 and check["批次"]==online and check["请求"]==real[0]["请求"] and check["传输结果"]=="通过"):
            raise ValueError("在线计时或回传确认不符")
        r=real[0]
        live=(f'<p class="note">真机在线验收已收到手机的回传确认。经授权后，红米通过蓝牙发送 {r["帧数"]} 帧 {r["长边"]} 像素数字卡及文字问题。目标为 7，判定为<b>{txt(check["判定"])}</b>。从准备到首字 {r["含准备首字毫秒"]/1000:.2f} 秒，发送到收齐确认 {r["收齐毫秒"]:.0f} 毫秒。只测试了这一题。{link(folder/(online+"-多帧.jsonl"),"真机在线计时")}</p>')
    byline="<p>"+txt(authors)+"</p>" if authors else ""
    button_audio=sound(voice)
    frames_data=json.dumps(bars,ensure_ascii=False)
    addendum=[]
    if earlier and (LOG/(pre+"-多帧.jsonl")).exists():
        former,_=images(data(LOG/(pre+"-多帧.jsonl")),prior)
        for r in former:
            if r["方法"]==METHODS[2] and r["节省%"]!="":
                addendum.append(f'{r["节省%"]:.2f}%')
    short="此前两个短测片段的自适应节省比例分别为 "+"、".join(addendum)+"。" if addendum else ""
    top={"save":f"{save:.2f}","first":diff(change),"transfer":diff(transfer),
         "extra":f"{extra:.3f}","base":f"{base:.3f}","active":f"{active:.3f}","low":f"{min(deltas):.3f}","high":f"{max(deltas):.3f}",
         "nvalid":len(ok),"base_bytes":f'{a["平均字节"]:,.0f}',"adaptive_bytes":f'{d["平均字节"]:,.0f}',
         "old":pre,"half":fc["半宽中位毫秒"],"rounds":fc["总轮数"],"good":fc["有效轮数"],"wide":fc["最大半宽毫秒"],
         "out":fc["留出轮次"],"prev":fc["前次偏移残差中位微秒"],"interp":fc["离线插值残差中位微秒"],
         "actual":engine["实际视觉推理次数"],"clock_count":c[0]["有效轮数"],"radius":c[0]["半宽中位毫秒"],
         "words":tbl(["条件","逐字一致","字错率","缺词次数","答对题次","正确率","变错 / 纠正"],nn),
         "vision":tbl(["长边","平均载荷","原图","轻锐化","增强对比度"],deck),
         "quality":view([r for r in keyrows if r["帧数"]=="3" and r["间隔毫秒"]=="500" and r["场景"]=="细节闪现"],["方法","总字节","各帧类型","细节区域误差"]),
         "samples":view(sequence,["帧数","间隔毫秒","回看毫秒","短事件覆盖%","半秒事件覆盖%","自适应总字节","自适应节省%"]),
         "tts":view(voices,["方法","数字毫秒","编号毫秒","短语毫秒","整句毫秒","整句音频秒"]),
         "evidence":"　".join(link(p,label) for p,label in ((dest/"多帧时间.csv","逐条计时"),(dest/"逐组差值.csv","配对差值"),(dest/"能耗配对.csv","能耗复核"),(dest/"前批对时.csv","对时复核"),(path("能耗"),"电池原始数据"),(path("多帧"),"多帧原始数据"),(path("对时"),"对时原始数据"),(picture/"逐条.csv","450 条视觉结果"),(noise/"逐题.csv","950 条题次"),(keys/"逐条.csv","108 组编解码"),(voice/"逐条.csv","48 次合成")))}
    result=interpolated(report,{**locals(),**top})
    target=ROOT/("本机检查/报告预览.html" if preview else "第一轮实测报告.html")
    target.write_text(result,encoding="utf8")
    print(target,total,base,active,extra,change)
if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--batch",default=None)
    parser.add_argument("--preview",action="store_true")
    parser.add_argument("--authors",default="")
    parser.add_argument("--online",default=None)
    args=parser.parse_args()
    batch=args.batch or max(LOG.glob("*-能耗.jsonl")).name.removesuffix("-能耗.jsonl")
    if not all(c in "0123456789-" for c in batch):raise ValueError("请指定数字批次")
    run(batch,args.preview,args.authors,args.online)
