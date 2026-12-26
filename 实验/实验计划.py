"""读取两张原表，按清单校验队列。只向手机下发内置素材的文件名。"""
from collections import Counter
from pathlib import Path
import csv
import hashlib
import math
from .核对结果 import read, check, ROOT, ASSETS, validate_assets

MAIN = "近景助手_实验排期与批次登记.csv"
EXTRA = "近景助手_语音与下行记录.csv"
LEVEL = {"short":16, "standard":40, "full":41, "extra":0}
ACTIONS = {"T":("test",20), "S":("transport",80), "C":("compression",54),
           "W":("window",20), "P":("paired",100), "V":("voice",1), "R":("checkRole",1)}
NAMES = {"T":"蓝牙测速","S":"四种调度对照","C":"三种压缩对照","W":"四档窗口对照","P":"50 题配对回放"}
COUNTS = ("通过","失败","取消","中断","待查","未启动")


def write(path, rows):
    if not rows:
        return
    tmp = path.with_suffix(path.suffix+".tmp")
    with tmp.open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def fingerprint(assets):
    value="".join(name+":"+assets[name]["SHA256"]+"\n" for name in sorted(assets))
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def schedule(options, assets, root=ROOT):
    tier=options["tier"]
    check(tier in LEVEL and all(type(options[k])==bool for k in ("role","voice")), "实验选项无效")
    check(type(options["minutes"])==int and 0<=options["minutes"]<=1440, "时间预算无效")
    rows=read(root/MAIN)
    check(len(rows)==41, "主表必须为 41 行")
    for i,r in enumerate(rows):
        code=r["模块"]
        group=f"G{i//4+1:02d}" if i<40 else "P01"
        action,n=ACTIONS[code]
        check(int(r["序号"])==i+1 and r["分组"]==group and r["计划ID"]==(group+"-"+code if i<40 else "P01")
              and r["手机动作"]==action and int(r["预计新增条数"])==n and r["按钮文本前缀"]==NAMES[code]
              and r["需要本地问答"]==str(int(code=="P")) and 0<float(r["排期基数秒"])<3600
              and r["最低档位"]==("短版" if i<16 else "标准版" if i<40 else "含问答版"), f"主表第 {i+1} 行异常")
    check(all(sorted(r["模块"] for r in rows[i:i+4])==list("CSTW") for i in range(0,40,4))
          and rows[-1]["模块"]=="P","主表缺少对照")
    plan=rows[:LEVEL[tier]]
    if options["voice"] or options["role"]:
        extra=read(root/EXTRA)
        check(len(extra)==65,"扩展计划不完整")
        for i,r in enumerate(extra):
            check(int(r["序号"])==i+1,"扩展表顺序错误")
            if i>=54:
                check(r["模块"]=="R" and r["计划ID"]==f"R{i-54:02d}" and r["用途"]==("预热" if i==54 else "正式"),"静音计划错误")
                continue
            group=f"V{i//3+1:02d}"
            pcm=r["PCM文件"]
            digest=assets[pcm]
            c=r["条件"]
            check(r["模块"]=="V" and r["配对组"]==group and c in ("U","J","M") and r["计划ID"]==group+"-"+c
                and pcm.endswith(".pcm") and pcm.startswith("q") and digest["SHA256"]==r["PCM_SHA256"]
                and int(digest["字节"])==int(r["PCM字节"])==int(r["PCM包数"])*640==int(r["标称录音毫秒"])*32
                and r["策略"]=="D" and r["窗口字节"]=="4096","语音素材或条件不匹配")
            seq=r["候选JPEG"].split("|")
            if c=="U":
                check(not r["采样偏移百分比"] and seq==[""],"纯语音不应附图")
            else:
                check(len(seq)==6 and all(n in assets and n.endswith(".jpg") for n in seq)
                    and r["采样偏移百分比"]=="5|15|40|50|80|90","候选图或时间错误")
                a,b=seq[0],seq[2]
                check(seq==[a,a,b,b,a,a] and (a==b)==(c=="J"),"取景顺序不符")
        groups=[extra[i:i+3] for i in range(0,54,3)]
        check(len({r["PCM_SHA256"] for r in extra[:54]})==9 and all(len({r["PCM文件"] for r in g})==1
             and sorted(x["条件"] for x in g)==list("JMU") for g in groups)
             and set(Counter("".join(r["条件"] for r in g) for g in groups).values())=={3},"语音配对组不完整")
        plan.extend(r for r in extra if options["voice" if r["模块"]=="V" else "role"])
    check(plan and len({r["计划ID"] for r in plan})==len(plan),"没有有效计划或存在重复计划")
    for row in plan:
        for key in ("连接批次","请求号","状态","通过","起始请求"):
            check(not row.get(key),"请使用未填结果的原始计划")
    return plan


def expected(code):
    if code=="W":
        return [("D","size120_voice1",i//4+1,120,1,2048<<((i+i//4)%4)) for i in range(20)]
    result=[]
    for line in (ASSETS/(ACTIONS[code][0]+".txt")).read_text("ascii").splitlines():
        policy,a,b,rep,size,seconds=line.split()
        result.append((policy,a+"_"+b,int(rep),int(size),int(seconds),4096 if policy=="D" else 0))
    return result


if __name__=="__main__":
    assets=validate_assets()
    for tier in LEVEL:
        opts=dict(tier=tier,minutes=0,voice=tier=="extra",role=tier=="extra")
        jobs=schedule(opts,assets)
        print(tier,len(jobs),sum(ACTIONS[x["模块"]][1] for x in jobs),Counter(x["模块"] for x in jobs))
