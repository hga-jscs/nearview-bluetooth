"""本地视觉模型。服务器进程随调用方退出，不占用固定端口。"""
import base64
import contextlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import threading
import time

import requests

BASE = Path(__file__).resolve().parents[1]
HOME = Path(os.environ.get("GLASSES_HOME", Path(os.environ.get("LOCALAPPDATA", Path.home())) / "离线眼镜实验"))
MODEL = HOME / "模型"
QWEN = MODEL / "Qwen3VL-2B-Instruct-Q4_K_M.gguf"
VISION = MODEL / "mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf"

LLAMA = HOME / "推理引擎" / "llama-server.exe"


def instruction(prompt):
    # 单个数字读数与一般物体描述、带条件的编号检索分开。
    question=re.sub(r"[\W_]+","",prompt)
    if re.fullmatch(r"(?:请问|请看|请告诉我|请识别|请说出|帮我看一下)?"
                    r"(?:这|这个|你|它|图中|图上|照片里|图片上|画面中|屏幕上)?"
                    r"(?:是|有)?(?:什么|哪个|哪一个)?数字(?:是几|是什么|是多少|几)?"
                    r"(?:只回答数字|只输出数字|只回答一个数字)?",question):
        return "你是数字识别助手。读取图片中最醒目的阿拉伯数字。只输出数字。没有可辨认的数字时回答“无数字”。"
    if any(term in prompt for term in ("号码","编号","几号","读出","文字","写的什么","标签")):
        return "只根据这张图片用一句简短中文回答，看不清就说看不清，不猜编号。"
    return "你是随身视觉助手。根据照片用一句简短中文直接回答问题。问这是什么时，指出画面中心最主要的物体或场景。能分辨大类就回答大类，读不清的文字不用猜。"


def data_url(frame):
    import cv2
    h, w = frame.shape[:2]
    if max(h, w) > 960:
        scale = 960 / max(h, w)
        frame = cv2.resize(frame, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
    ok, data = cv2.imencode(".png", frame)
    if not ok:
        raise ValueError("无法准备推理图像")
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


class LocalModel:
    def __init__(self, cpu=False):
        self.process = None
        self.cpu = cpu
        self.http = requests.Session()
        self.http.trust_env = False
        self.lock = threading.Lock()

    def __enter__(self):
        for path in (LLAMA, QWEN, VISION):
            if not path.is_file():
                raise FileNotFoundError(f"缺少 {path.name}，请检查离线模型目录")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        device = None
        if not self.cpu:
            with contextlib.suppress(Exception):
                probe = subprocess.run([str(LLAMA), "--list-devices"], capture_output=True,
                                       timeout=15, creationflags=flags)
                info = (probe.stdout + probe.stderr).decode(errors="replace")
                result = re.search(r"(Vulkan\d+):[^\r\n]*(?:NVIDIA|Radeon RX)", info)
                if result:
                    device = result.group(1)
        for dev in ([device, None] if device else [None]):
            self.device = dev or "CPU"
            args = [str(LLAMA), "-m", QWEN.name, "--mmproj", VISION.name, "--host", "127.0.0.1",
                    "--port", str(port), "-c", "8192", "-np", "1", "-t", "5", "-b", "512",
                    "-ub", "256", "--no-webui", "--no-warmup", "--no-slots"]
            args += ["--device", dev, "-ngl", "99"] if dev else ["-ngl", "0", "--no-mmproj-offload"]
            with open(os.devnull,"wb") as log:
                self.process = subprocess.Popen(args, cwd=MODEL, stdout=log,
                                                stderr=log, creationflags=flags)
            try:
                deadline = time.monotonic() + 120
                while self.process.poll() is None and time.monotonic() < deadline:
                    try:
                        if self.http.get(self.url + "/health", timeout=1).status_code == 200:
                            return self
                    except requests.RequestException:
                        pass
                    time.sleep(0.25)
            except BaseException:
                self.close()
                raise
            self.close()
        raise RuntimeError(f"视觉模型未能启动，请检查显卡占用并尝试 CPU 模式")

    def close(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(6)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(5)
        self.process = None

    def __exit__(self, *exc):
        self.close()
        self.http.close()

    def ask(self, frames, prompt, limit=72):
        if not frames or not prompt.strip():
            raise ValueError("需要图像和非空问题")
        content = []
        for i,frame in enumerate(frames,1):
            if len(frames)>1:
                mark="（第一帧）" if i==1 else "（最后一帧）" if i==len(frames) else ""
                content.append({"type":"text","text":f"画面 {i}{mark}"})
            content.append({"type":"image_url","image_url":{"url":data_url(frame)}})
        text = ("按拍摄顺序给出画面，最后一张是当前画面。" if len(frames) > 1 else "")
        content.append({"type": "text", "text": text + prompt})
        payload = {"model": "local", "stream": True, "cache_prompt": False, "temperature": 0, "seed": 42, "max_tokens": limit,
                   "messages": [{"role": "system", "content": instruction(prompt.split("。",1)[-1] if len(frames)>1 and prompt.startswith("各图相对") else prompt)},
                                {"role": "user", "content": content}]}
        yield from self._stream(payload)

    def chat(self,text,style,funny=False):
        payload={"model":"local","stream":True,"cache_prompt":False,
                 "temperature":.2,"max_tokens":240,
                 "messages":[{"role":"system","content":style},{"role":"user","content":text}]}
        if funny:
            # 2B 本地模型在长系统提示下容易只给出标点。用短剧本引导，约束单句格式，
            # 由同一个模型生成实际内容，无第二轮改写，也不在程序里匹配用户的要求。
            script=("荒诞喜剧《管家又闹笑话了》\n"
                    "主人：给我一点底气。管家：已将您的鞋底充满气。\n"
                    "主人：我需要冷静。管家：已将您的头脑放进冰箱。\n"
                    f"主人：{text}\n管家：")
            payload.update(messages=[{"role":"user","content":script}],temperature=.72,max_tokens=100,
                grammar='root ::= ("好的，已将" | "先生，已把" | "遵命，我把" | "已将") [一-鿿0-9]{3,43} "。"')
        yield from self._stream(payload)

    def _stream(self,payload):
        with self.lock, self.http.post(self.url + "/v1/chat/completions", json=payload, stream=True,
                                       timeout=(3, 90)) as response:
            response.raise_for_status()
            response.encoding = "utf-8"
            for line in response.iter_lines(decode_unicode=True, chunk_size=1):
                if not line.startswith("data:"):
                    continue
                event = line[5:].strip()
                if event == "[DONE]":
                    break
                value = json.loads(event)
                if "error" in value:
                    raise RuntimeError("本地推理失败")
                choices = value.get("choices") or []
                if choices:
                    token = choices[0].get("delta", {}).get("content", "")
                    if token:
                        yield token
