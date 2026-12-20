"""正式合成视觉基准。固定输入、题目、判分、温度和随机种子，开发样本单独存放。"""
import csv, hashlib, io, json, os, random, re, time
from pathlib import Path
from collections import Counter
from statistics import median
from PIL import Image, ImageDraw, ImageFont
from 电脑端.识图 import Vision
from 电脑端.模型 import QWEN, VISION, instruction

ROOT=Path(__file__).resolve().parents[1]/"视觉测试"
SIZES=(320,640,960)
SEED=613790
TYPES=("颜色位置","编号文字","计数")
COLORS={"红":"#c92b36","蓝":"#1058c8","绿":"#12824d","黄":"#ffcd23"}
POSITIONS=["上","中","下"]
FONT=Path(os.environ["WINDIR"])/"Fonts"
def font(size,face="arialbd.ttf"):
    return ImageFont.truetype(str(FONT/face),size)
def dump(path,rows):
    assert rows
    temp=path.with_suffix(".tmp")
    with temp.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
    temp.replace(path)
def label(d,x,y,s,size,face="arialbd.ttf",fill="#11212d"):
    d.text((x,y),s,font=font(size,face),fill=fill,anchor="mm")
def build():
    rng=random.Random(SEED)
    rows=[]
    for sub in ("原图","320","640","960"):
        (ROOT/sub).mkdir(parents=True,exist_ok=True)
    for i in range(50):
        idx=f"{i+1:02d}"
        image=Image.new("RGB",(1080,1440),rng.choice(["#e2e7e7","#efe9de","#d4d7dc","#d2dcd2"]))
        d=ImageDraw.Draw(image)
        dx,dy=rng.randint(-40,40),rng.randint(-60,60)
        d.rounded_rectangle((60+dx,110+dy,1020+dx,1330+dy),38,"#faf9f5",outline="#89949a",width=4)
        if i<20:
            colors=rng.sample(list(COLORS),3)
            index=(i*2+1)%3
            for k,c in enumerate(colors):
                y=dy+346+k*374
                d.rounded_rectangle((145+dx,y-141,935+dx,y+141),24,COLORS[c])
                label(d,dx+540,y,rng.choice(["转接头","网线","耳机","电源","鼠标","硬盘"]),65,"msyhbd.ttc","#15202a" if c=="黄" else "white")
            if i<10:
                task="颜色"
                q=f"从上到下第{['一','二','三'][index]}个长方形是什么颜色？只回答颜色。"
                expected=colors[index]
            else:
                task="位置"
                q=f"{colors[index]}色长方形位于上、中、下哪个位置？只回答上、中或下。"
                expected=POSITIONS[index]
            cat=TYPES[0]
        elif i<40:
            cat=TYPES[1]
            task="编号" if i<30 else "短文字"
            expected=str(3017+((i*719)%6127)) if i<30 else "".join(rng.sample("ABDEFGHKLMNPRSTUXYZ",4))
            size=(112,66,44,32,24)[i%5]
            x,y=540+dx,720+dy+rng.randint(-240,240)
            d.rounded_rectangle((150+dx,y-182,930+dx,y+182),26,"#fefefe",outline="#344756",width=6)
            d.rounded_rectangle((220+dx,y-271,860+dx,y-147),16,"#203c51")
            label(d,x,y-213,"物资编号" if i<30 else "仓库代码",48,"msyhbd.ttc","white")
            label(d,x,y+17,expected,size,"consolab.ttf")
            q="图中物资编号是多少？只回答四位数字。" if i<30 else "仓库代码是什么？只回答四个大写英文字母。"
        else:
            cat=task=TYPES[2]
            n=[6,3,8,5,10,4,7,2,9,1][i-40]
            coords=rng.sample([(x,y) for y in [340,594,848,1102] for x in [273,540,807]],n)
            for x,y in coords:
                x+=dx+rng.randint(-20,20); y+=dy+rng.randint(-20,20)
                radius=rng.randint(63,89)
                d.ellipse((x-radius,y-radius,x+radius,y+radius),fill="#1b58ba")
            q="图中有几个蓝色圆点？只回答数字。"
            expected=str(n)
        image.save(ROOT/"原图"/(idx+".png"))
        row={"编号":idx,"类别":cat,"任务":task,"问题":q,"参考答案":expected,
             "原图摘要":hashlib.sha256((ROOT/"原图"/(idx+".png")).read_bytes()).hexdigest()}
        for side in SIZES:
            p=ROOT/str(side)/(idx+".jpg")
            image.resize((side*3//4,side),Image.Resampling.LANCZOS).save(p,quality=70,optimize=False,subsampling=2)
            row[f"字节{side}"]=p.stat().st_size
        rows.append(row)
    assert Counter(r['类别'] for r in rows)==dict(zip(TYPES,[20,20,10]))
    assert len({r["原图摘要"] for r in rows})==50
    dump(ROOT/"题库.csv",rows)
    return rows

def grade(raw,target):
    norm=re.sub(r'[\s。！!.,，、：:‘’“”*"\']','',raw).upper()
    if not norm:return "漏答"
    if any(k in norm for k in ("看不清","看不见","无法辨认","无法确定","无数字","不清楚","无法识别")):return "看不清"
    accept={target}
    if target in COLORS:accept.add(target+"色")
    if target in POSITIONS:accept.update([target+k for k in ("面","方","部","间","边","层","排","部位置")])
    if target.isdigit():
        norm=norm.removesuffix("个")
        norm=norm.translate(str.maketrans("零一二三四五六七八九","0123456789")).replace("十","10").replace("两","2")
    return "答对" if norm in accept else "读错"

def summary(rows,output_dir=ROOT):
    output=[]
    for side in SIZES:
        for typ in ["全部",*TYPES]:
            rr=[r for r in rows if int(r['长边'])==side and (typ=="全部" or r["类别"]==typ)]
            if not rr:continue
            c=Counter(r["判定"] for r in rr)
            good=[float(r["首字毫秒"]) for r in rr if r["首字毫秒"]!=""]
            output.append({"长边":side,"类别":typ,"题数":len(rr),**{x:c[x] for x in ("答对","读错","漏答","看不清","运行失败")},
             "正确率":f"{c['答对']/len(rr):.1%}","平均字节":round(sum(int(r["字节"]) for r in rr)/len(rr),1),
             "首字中位毫秒":round(median(good),2) if good else ""})
    dump(output_dir/"汇总.csv",output)
def filehash(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def run(rerun=False):
    output_dir=ROOT
    if rerun:
        output_dir=ROOT.parent/"本机检查"/time.strftime("视觉复测-%Y%m%d-%H%M%S")
        print("复测输出",output_dir,flush=True)
    path=output_dir/"逐题.csv"
    if (ROOT/"题库.csv").exists():
        with (ROOT/"题库.csv").open(encoding="utf-8-sig") as f: cases=list(csv.DictReader(f))
    else: cases=build()
    order=[(row,side) for row in cases for side in SIZES]
    random.Random(SEED+1).shuffle(order)
    config=dict(seed=SEED,temperature=0,model_seed=42,tokens=36,jpeg_quality=70,
                model=QWEN.name,weights=filehash(QWEN),projection=filehash(VISION),
                manifest=filehash(ROOT/"题库.csv"),instruction=[instruction(r["问题"]) for r in cases],
                images=[filehash(ROOT/str(s)/(r["编号"]+".jpg")) for r,s in order])
    cfg=output_dir/"固定配置.json"
    if rerun:
        if json.loads((ROOT/"固定配置.json").read_text("utf8"))!=config:
            raise RuntimeError("题库、模型、提示或图片与冻结配置不一致，无法按原条件复测")
        output_dir.mkdir(parents=True,exist_ok=False)
    done=[]
    if path.exists():
        if json.loads(cfg.read_text("utf8"))!=config:raise RuntimeError("固定输入或模型已变动，请另存新一批")
        with path.open(encoding="utf-8-sig") as f:done=list(csv.DictReader(f))
    else:cfg.write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding="utf8")
    seen={(r["编号"],int(r["长边"])) for r in done}
    if len(seen)==150:return summary(done,output_dir)
    v=Vision()
    try:
        from 测试.标签 import card
        list(v.ask(card(0)[0],"请描述图像。"))
        for r,side in order:
            idx=r["编号"]
            if (idx,side) in seen:continue
            jpeg=(ROOT/str(side)/(idx+".jpg")).read_bytes()
            start=time.perf_counter(); first=None; raw=""; err=""
            try:
                for t in v.ask(jpeg,r["问题"]):
                    if t.strip() and first is None:first=time.perf_counter()
                    raw+=t
                status=grade(raw,r["参考答案"])
            except Exception as e:
                err=str(e)[:180];status="漏答" if "空回答" in err else "运行失败"
            done.append({"编号":idx,"类别":r["类别"],"长边":side,"字节":len(jpeg),"问题":r["问题"],"参考答案":r["参考答案"],
             "原始回答":raw.strip(),"判定":status,"首字毫秒":round((first-start)*1000,2) if first else "",
             "全文毫秒":round((time.perf_counter()-start)*1000,2),"设备":v.model.device,"错误":err})
            dump(path,done)
            if len(done)%15==0:print("completed",len(done),flush=True)
    finally:v.close()
    summary(done,output_dir)
    assert len(done)==150 and len({(r["编号"],int(r["长边"])) for r in done})==150
    if rerun and any(r["错误"] for r in done):
        raise RuntimeError("部分推理失败，请检查复测目录的逐题.csv")
if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--rerun",action="store_true",help="按冻结条件重新推理 150 次，结果另存至本机检查")
    run(parser.parse_args().rerun)
