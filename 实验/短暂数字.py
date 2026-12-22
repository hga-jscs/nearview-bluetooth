"""本地合成回归。比较末帧、整图五帧及两种自适应五帧布局，不读取手机照片。"""
import csv
import hashlib
import re
import tempfile
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .压缩回环 import ROOT, compile_sender
from .公开视频对照 import mobile
from 电脑端.多帧传输 import GROUP, ITEM
from 电脑端.画面重建 import METHODS, Rebuilt
from 电脑端.离线检查 import LocalOnly
from 电脑端.识图 import Vision

QUESTION = "中间闪过的数字是几？只回答数字"
CASES = ("77377", "88288", "14411", "46444", "00080", "66966",
         "33133", "55955", "02000", "44424", "66116", "99599",
         "11811", "70077", "38333", "55575", "22622", "99889")


def render(sequence, jitter):
    font = ImageFont.truetype("arialbd.ttf", 386)
    offsets = [(0, 0, 0), (6, -4, 5), (-7, 3, -7), (4, 7, 8), (-5, -6, -3)]
    for digit, offset in zip(sequence, offsets):
        dx, dy, light = offset if jitter else (0, 0, 0)
        im = Image.new("RGB", (480, 640), (244 + light,) * 3)
        ink = tuple(v + light for v in (17, 22, 28))
        ImageDraw.Draw(im).text((240 + dx, 315 + dy), digit, fill=ink, font=font, anchor="mm")
        yield np.asarray(im)


def evaluate(vision, frames, mode, question=QUESTION):
    photo = Rebuilt(b"")
    photo.frames = frames
    photo.times = [(i + 1) * 500000 for i in range(len(frames))]
    photo.meta = {"标记": mode}
    start = time.perf_counter()
    answer = "".join(vision.ask(photo, question)).strip()
    return answer, photo.meta, round((time.perf_counter() - start) * 1000)


def run(vision, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, path.open("w", encoding="utf-8-sig", newline="") as out:
        sender = compile_sender(tmp)
        for i, seq in enumerate(CASES):
            jitter = i >= 12
            packets = list(mobile(sender, list(render(seq, jitter))))
            full = [(size, Image.fromarray(rgb)) for _, m, _, size, rgb in packets if m == METHODS[0]]
            adaptive = [(size, Image.fromarray(rgb)) for _, m, _, size, rgb in packets if m == METHODS[2]]
            if len(full) != 5 or len(adaptive) != 5:
                raise ValueError("未完成全部五帧的重建")
            header = GROUP.size + 5 * ITEM.size
            frames = [frame for _, frame in adaptive]
            arms = [("末帧", [full[-1][1]], "现场"), ("整图新版", [f for _, f in full], "现场"),
                    ("原版", frames, "对照"), ("新版", frames, "现场")]
            # 每题轮换执行顺序。两种自适应布局共用相同画面和时间戳。
            start = i % len(arms)
            results = {name: evaluate(vision, images, mode)
                       for name, images, mode in arms[start:] + arms[:start]}
            current, current_meta, _ = evaluate(vision, frames, "现场", "数字是几")
            if "各帧变化分数" in current_meta:
                raise RuntimeError("普通读数意外触发了变化帧选择")
            target, = set(seq) - {seq[0]}
            meta = results["新版"][1]
            selected = meta.get("放大帧序号")
            row = {"组别": ("调试", "新增", "新增带扰动")[i // 6], "序列": seq, "目标": target,
                   "末帧像素校验值": hashlib.sha256(full[-1][1].tobytes()).hexdigest(),
                   "末帧字节": full[-1][0], "整图五帧字节": header + sum(n for n, _ in full),
                   "自适应五帧字节": header + sum(n for n, _ in adaptive),
                   "放大帧序号": selected, "选帧正确": int(bool(selected) and seq[selected - 1] == target),
                   "首尾差异": meta["首尾差异"], "各帧变化分数": meta["各帧变化分数"]}
            for name, _, _ in arms:
                answer, _, elapsed = results[name]
                row[name + "回答"] = answer
                row[name + "数字正确"] = int(re.findall(r"[0-9]+", answer) == [target])
                row[name + "仅答数字"] = int(answer == target)
                row[name + "推理耗时毫秒"] = elapsed
            row["另问数字是几"] = current
            row["当前数字正确"] = int(re.findall(r"[0-9]+", current) == [seq[-1]])
            if i == 0:
                writer = csv.DictWriter(out, fieldnames=row.keys())
                writer.writeheader()
            writer.writerow(row)
            out.flush()
            print(seq, selected, [row[name + "回答"] for name, _, _ in arms], flush=True)


if __name__ == "__main__":
    LocalOnly().start()
    engine = Vision()
    try:
        engine.warmup()
        run(engine, ROOT / "本机检查" / time.strftime("短暂数字-%Y%m%d-%H%M%S.csv"))
    finally:
        engine.close()
