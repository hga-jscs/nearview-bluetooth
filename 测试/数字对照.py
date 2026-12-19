"""同一模型同一问法，唯一变量为系统提示词。仅读取合成数字样本。"""
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
import csv
import time
import cv2
import numpy as np
from 电脑端.模型 import LocalModel

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "测试" / "数字样本.zip"
QUESTION = "请问这是什么数字"
OLD = "只根据这张图片用一句简短中文回答，看不清就说看不清，不猜编号。"


def render():
    """可选。用安装了 Playwright 和 Edge 的环境重新渲染标准输入。"""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p, ZipFile(SAMPLES, "w") as out:
        browser = p.chromium.launch(channel="msedge", headless=True, args=["--disable-gpu", "--no-first-run"])
        try:
            page = browser.new_page(viewport={"width": 480, "height": 640})
            page.goto((ROOT / "测试" / "数字卡片.html").as_uri())
            for _ in range(10):
                expected = page.locator("#digit").text_content()
                out.writestr(expected+".jpg", page.screenshot(type="jpeg", quality=70))
                page.keyboard.press("Space")
            assert sorted(out.namelist()) == [f"{n}.jpg" for n in range(10)]
        finally:
            browser.close()


def images():
    with ZipFile(SAMPLES) as src:
        for name in src.namelist():
            yield name[0], cv2.imdecode(np.frombuffer(src.read(name), np.uint8), cv2.IMREAD_COLOR)
    yield "空白", np.full((640, 480, 3), 245, np.uint8)


def run():
    results = []
    with LocalModel() as model:
        for target, frame in images():
            with patch("电脑端.模型.instruction", return_value=OLD):
                old = "".join(model.ask([frame], QUESTION, limit=24)).strip()
            new = "".join(model.ask([frame], QUESTION, limit=24)).strip()
            results.append((target, old, new))
            print(target, old, new, flush=True)
    report = ROOT / "本机检查" / time.strftime("数字提示对照-%Y%m%d-%H%M%S.csv")
    report.parent.mkdir(exist_ok=True)
    with report.open("x", encoding="utf-8-sig", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(("合成卡片", "原提示回答", "修订提示回答"))
        writer.writerows(results)
    print(report.name)


if __name__ == "__main__":
    run()
