"""本机离线。按音频摘要去重，对每张图交替使用两个转写结果，不修改冻结回放。"""
import json
import re
from collections import Counter
from datetime import datetime
from .核对结果 import ASSETS, ROOT, V, check, median, pct, read, validate_assets, validate_visual
from .视觉测试 import dump, filehash, grade
from 电脑端.模型 import QWEN, VISION, instruction
from 电脑端.精听 import warm, MODEL_FILE, TOKENS
from 电脑端.语音 import Speech, warm_speech
from 电脑端.识图 import Vision
from 电脑端.离线检查 import LocalOnly
from 测试.标签 import card


def normalize(text):
    return re.sub(r"[\W_]", "", text).lower()


def distance(ref, hyp):
    prev = list(range(len(hyp) + 1))
    for i, x in enumerate(ref, 1):
        row = [i]
        for j, y in enumerate(hyp, 1):
            row.append(min(prev[j] + 1, row[-1] + 1, prev[j-1] + (x != y)))
        prev = row
    return prev[-1]


def recognize(data, enhanced):
    check(len(data) % 640 == 0 and 0 < len(data) <= 640000, "分帧错误")
    s = Speech(lambda text: None, enhanced=enhanced)
    for start in range(0, len(data), 640):
        s.q.put(data[start:start+640])
    s.q.put(None)
    text = s.finish()
    check(s.engine == ("SenseVoice" if enhanced else "Vosk"), "识别器未按预期运行")
    return text, s.refine_ms


def summary(rows, audio):
    output = []
    for name in ("Vosk", "SenseVoice"):
        base = list(audio.values())
        n = sum(len(normalize(r["问题"])) for r in base)
        errors = [distance(normalize(r["问题"]), normalize(r[name])) for r in base]
        results = Counter(r[name+"判定"] for r in rows)
        costs = [float(r["精听毫秒"]) for r in base] if name == "SenseVoice" else []
        output.append({"链路":"本机离线","方法":name,"不同录音":len(base),"逐字一致":errors.count(0),
                       "编辑距离合计":sum(errors),"参考字符":n,"字错率百分比":round(100*sum(errors)/n,2),
                       "精听中位毫秒":median(costs),"精听P95毫秒":pct(costs),
                       "题数":len(rows),"提问一致":sum(normalize(r[name])==normalize(r["问题"]) for r in rows),
                       **{k:results[k] for k in ("答对","读错","看不清","漏答")},
                       **{t+"答对":sum(r["类别"]==t and r[name+"判定"]=="答对" for r in rows)
                          for t in ("颜色位置","编号文字","计数")}})
    return output


def verify(folder, labels, assets):
    """无需模型。利用已保存的合成题回答重算判分、去重转写与汇总。"""
    rows = read(folder/"语音逐题.csv")
    clips = read(folder/"录音逐条.csv")
    audio = {r["音频摘要"]: r for r in clips}
    check(len(clips) == len(audio) == 9, "录音清单不完整")
    check(len(rows) == 50 and [r["编号"] for r in rows] == list(labels), "语音题目不完整或顺序错误")
    for i, r in enumerate(rows):
        q = labels[r["编号"]]
        h = assets["q"+r["编号"]+".pcm"]["SHA256"]
        check(r["音频摘要"] == h and all(r[k] == audio[h][k] for k in
              ("问题","Vosk","SenseVoice","精听毫秒")), "同一录音的转写结果不一致")
        check(all(r[k] == q[k] for k in ("问题","类别","参考答案")), "题目不匹配")
        check(r["先测"] == ("Vosk","SenseVoice")[i%2], "对照顺序有误")
        check(0 <= float(r["精听毫秒"]) < 25000, "精听计时异常")
        for model in ("Vosk","SenseVoice"):
            check(grade(r[model+"回答"], q["参考答案"]) == r[model+"判定"], "回答判定不一致")
    table = summary(rows, audio)
    check(read(folder/"语音汇总.csv") == [{k:str(v) for k,v in r.items()} for r in table],
          "语音汇总与原始记录不一致")
    return table, rows


def run():
    guard = LocalOnly().start()
    labels = validate_visual()
    assets = validate_assets()
    cfg = json.loads((V/"固定配置.json").read_text("utf8"))
    check(filehash(QWEN)==cfg["weights"] and filehash(VISION)==cfg["projection"]
          and cfg["instruction"]==[instruction(q["问题"]) for q in labels.values()], "模型或提示词不匹配")
    folder = ROOT/"本机检查"/("语音对照-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    folder.mkdir(parents=True)
    print(folder, flush=True)
    warm_speech()
    warm()
    recognize((ASSETS/"voice1.pcm").read_bytes(), True)
    audio = {}
    for num, q in labels.items():
        name = "q"+num+".pcm"
        h = assets[name]["SHA256"]
        if h in audio:
            check(q["问题"] == audio[h]["问题"], "同一录音的标注不一致")
            continue
        data = (ASSETS/name).read_bytes()
        old, _ = recognize(data, False)
        new, cost = recognize(data, True)
        audio[h] = {"音频摘要":h, "问题":q["问题"], "Vosk":old, "SenseVoice":new, "精听毫秒":cost}
    dump(folder/"录音逐条.csv", list(audio.values()))
    print("转写完成", len(audio), flush=True)
    rows = []
    vision = Vision()
    try:
        list(vision.ask(card(0)[0], "请描述图像。"))
        for i, (num, q) in enumerate(labels.items()):
            jpeg = (ASSETS/("q"+num+".jpg")).read_bytes()
            row = {"编号":num, "类别":q["类别"], "参考答案":q["参考答案"],
                   **audio[assets["q"+num+".pcm"]["SHA256"]]}
            order = ("Vosk", "SenseVoice")[::1 if i%2 == 0 else -1]
            row["先测"] = order[0]
            answers = {}
            for name in order:
                answers[name] = "".join(vision.ask(jpeg, row[name])).strip()
            for name in ("Vosk","SenseVoice"):
                row[name+"回答"] = answers[name]
                row[name+"判定"] = grade(answers[name], q["参考答案"])
            rows.append(row)
            if len(rows)%10 == 0:
                dump(folder/"语音逐题.csv", rows)
                print("已完成",len(rows),flush=True)
        device = vision.model.device
    finally:
        vision.close()
    check(len(rows) == 50 and not guard.blocked, "未完成或出现外部连接尝试")
    result = summary(rows, audio)
    dump(folder/"语音汇总.csv", result)
    meta = {"视觉设备":device, "语音模型":filehash(MODEL_FILE), "字表":filehash(TOKENS),
            "视觉模型":cfg["weights"],"投影":cfg["projection"],"题库":cfg["manifest"],
            "Python外部拦截":guard.blocked,"Python回环连接":guard.connections,
            "范围":"本机文件，禁用 API，Python 网络限回环，llama.cpp 离线模式，未断开电脑网络"}
    (folder/"运行信息.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2),"utf8")
    verify(folder, labels, assets)
    print(result)


if __name__ == "__main__":
    run()
