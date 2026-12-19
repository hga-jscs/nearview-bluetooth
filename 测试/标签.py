"""生成固定颜色、变化位置和标签的合成开发卡。供本地问答与手机现场拍摄使用。"""
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from base64 import b64encode
import io
import os
import json
import csv
import argparse
import re
import time
import statistics
from 电脑端.识图 import Vision

ROOT=Path(__file__).resolve().parents[1]
PROMPT="蓝色盒子上的编号是多少？只回答数字。"
NUMBERS=("27","42","89","31","56","74","15","68","93","24")
COLORS=("#1757bd","#be3234","#137544")
LABELS=("网线","电池","胶带")


def card(index):
    image=Image.new("RGB",(480,640),"#f7f6f1")
    draw=ImageDraw.Draw(image)
    font=Path(os.environ["WINDIR"])/"Fonts"/"msyhbd.ttc"
    text=ImageFont.truetype(str(font),47)
    digits=ImageFont.truetype(str(font),84)
    for i in range(3):
        color=COLORS[(i+index)%3]
        name=LABELS[(i+index//2)%3]
        number=NUMBERS[(index+i*3)%len(NUMBERS)]
        y=26+i*199
        draw.rounded_rectangle((20,y,460,y+180),16,fill=color)
        draw.rounded_rectangle((40,y+29,244,y+151),10,fill="white")
        draw.text((142,y+86),number,font=digits,fill="#121920",anchor="mm")
        draw.text((351,y+86),name,font=text,fill="white",anchor="mm")
        if color==COLORS[0]:
            expected=number
    stream=io.BytesIO()
    image.save(stream,format="JPEG",quality=70)
    return stream.getvalue(),expected


def page():
    samples=[b64encode(card(i)[0]).decode("ascii") for i in range(10)]
    template=(Path(__file__).parent/"标签模板.html").read_text(encoding="utf8")
    (ROOT/"测试"/"联测卡片.html").write_text(template.replace("__CARDS__",json.dumps(samples)),encoding="utf8")


def run(cpu=False):
    folder=ROOT/"本机检查"
    folder.mkdir(exist_ok=True)
    model=Vision(cpu)
    rows=[]
    try:
        for n in [-1]+list(range(10)):
            jpeg,expected=card(max(0,n))
            t=time.perf_counter()
            first=None
            reply=""
            for part in model.ask(jpeg,PROMPT):
                if part.strip() and first is None:
                    first=time.perf_counter()
                reply+=part
            end=time.perf_counter()
            if first is None:
                raise RuntimeError("空回答")
            value=re.sub(r"[。\s！!.,，]","",reply.strip())
            row=["首次加载" if n<0 else "预热后",max(0,n)+1,len(jpeg),expected,reply.strip(),int(value==expected),
                 round((first-t)*1000,2),round((end-t)*1000,2),model.model.device]
            print(row,flush=True)
            rows.append(row)
        path=folder/("标签问答-"+time.strftime("%Y%m%d-%H%M%S")+".csv")
        with path.open("x",encoding="utf-8-sig",newline="") as f:
            w=csv.writer(f)
            w.writerow(["阶段","卡片","JPEG字节","蓝盒编号","回答","答对","首个非空输出毫秒","整句毫秒","推理设备"])
            w.writerows(rows)
        print("本机合成卡预热后答对",sum(r[5] for r in rows[1:]),"/10，首个输出中位数",statistics.median(r[6] for r in rows[1:]))
    finally:
        model.close()


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--test",action="store_true")
    p.add_argument("--cpu",action="store_true")
    a=p.parse_args()
    page()
    if a.test:
        run(a.cpu)
