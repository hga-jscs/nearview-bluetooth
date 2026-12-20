"""按题库原序，每 10 题重置背景。Java 编码，Python 重建，固定本地文字提问。"""
from collections import Counter
import hashlib
import io
import json
import tempfile
import time
import numpy as np
from PIL import Image

from .公开视频对照 import mobile
from .压缩回环 import compile_sender,ROOT
from .视觉测试 import dump,grade,filehash
from .核对结果 import validate_visual
from 电脑端.画面重建 import METHODS,Rebuilt
from 电脑端.模型 import QWEN,VISION,instruction
from 电脑端.识图 import Vision
from 测试.标签 import card


def prepare():
    questions=list(validate_visual().values())
    directory=ROOT/"视觉测试"
    cfg=json.loads((directory/"固定配置.json").read_text("utf8"))
    if filehash(QWEN)!=cfg["weights"] or filehash(VISION)!=cfg["projection"] or cfg["instruction"]!=[instruction(q["问题"]) for q in questions]:
        raise ValueError("模型或提示词与固定配置不一致")
    cases=[]
    with tempfile.TemporaryDirectory() as temp:
        sender=compile_sender(temp)
        for pos in range(0,len(questions),10):
            inputs=[]
            for q in questions[pos:pos+10]:
                with Image.open(directory/"原图"/(q["编号"]+".png")) as image:
                    inputs.append(np.asarray(image.convert("RGB").resize((480,640),Image.Resampling.LANCZOS)))
            group=list(mobile(sender,inputs))
            for i in range(10):
                for m in range(3):
                    idx,method,kind,size,pixels=group[3*i+(i+m)%3]
                    assert idx==i
                    buf=io.BytesIO()
                    Image.fromarray(pixels).save(buf,"PNG",compress_level=1)
                    cases.append((questions[pos+i],method,kind,size,Rebuilt(buf.getvalue()),hashlib.sha256(pixels).hexdigest()))
    return cases


def run():
    cases=prepare()
    folder=ROOT/"本机检查"/("压缩问答-"+time.strftime("%Y%m%d-%H%M%S"))
    folder.mkdir(parents=True)
    print(folder,flush=True)
    vision=Vision()
    rows=[]
    try:
        list(vision.ask(card(0)[0],"请描述图像。"))
        for q,method,kind,size,data,digest in cases:
            raw="";error=""
            try:
                raw="".join(vision.ask(data,q["问题"]))
                result=grade(raw,q["参考答案"])
            except Exception as e:
                error=str(e)[:120]
                result="运行失败"
            rows.append({"编号":q["编号"],"类别":q["类别"],"方法":method,"帧型":kind,"图像字节":size,
                "原图摘要":q["原图摘要"],"重建像素摘要":digest,"问题":q["问题"],"参考答案":q["参考答案"],
                "回答":raw.strip(),"判定":result,"设备":vision.model.device,"错误":error})
            if len(rows)%15==0:
                dump(folder/"压缩问答逐题.csv",rows)
                print("完成",len(rows),flush=True)
    finally:vision.close()
    summary=[]
    original={r["编号"]:r for r in rows if r["方法"]==METHODS[0]}
    assert len(original)==50
    for method in METHODS:
        selected=[r for r in rows if r["方法"]==method]
        assert {r["编号"] for r in selected}==original.keys() and len(selected)==50
        count=Counter(r["判定"] for r in selected)
        volume=sum(r["图像字节"] for r in selected)
        if not summary:base=volume
        summary.append({"方法":method,"题数":len(selected),"图像总字节":volume,"图像节省百分比":round(100*(1-volume/base),2),
            "整图数":sum(r["帧型"]=="整图" for r in selected),
            "答对":count["答对"],"读错":count["读错"],"看不清":count["看不清"],"漏答":count["漏答"],"失败":count["运行失败"],
            "对转错":sum(original[r["编号"]]["判定"]=="答对" and r["判定"]!="答对" for r in selected),
            "错转对":sum(original[r["编号"]]["判定"]!="答对" and r["判定"]=="答对" for r in selected)})
        print(summary[-1])
    dump(folder/"压缩问答汇总.csv",summary)


if __name__=="__main__":run()
