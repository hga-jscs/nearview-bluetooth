"""私有常驻进程。只有模型名称、待播句子和语速进入本地合成器。"""

import json, os, struct, subprocess, threading, time
from pathlib import Path
from .安装角色 import ROOT, ENGINE, MODEL, MANIFEST, ROLES

PYTHON = ROOT / "环境/Scripts/python.exe"


def available():
    return (
        PYTHON.is_file()
        and (ENGINE / "源版本.txt").is_file()
        and (ENGINE / "源版本.txt").read_text("utf8") == MANIFEST["engine"]
        and (ENGINE / "GPT_SoVITS/text/G2PWModel/g2pW.onnx").is_file()
        and all(
            (MODEL / f["name"]).is_file() and (MODEL / f["name"]).stat().st_size == f["size"]
            for f in MANIFEST["files"]
        )
    )


class Speaker:
    def __init__(self):
        self.worker = None
        self.lock = threading.RLock()
        self.guard = threading.Lock()
        self.closed = False
        self.loaded = None
        self.generation = 0

    def _kill(self, process):
        with self.guard:
            if self.worker is not process or process is None:
                return
            self.worker = None
            self.loaded = None
            if process.poll() is None:
                process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
        for pipe in (process.stdin, process.stdout):
            if pipe:
                try:
                    pipe.close()
                except OSError:
                    pass

    def close(self):
        self.closed = True
        self._kill(self.worker)

    def __call__(self, role, text, speed=1.0):
        if role not in ROLES or not text.strip() or len(text) > 120:
            raise ValueError("角色或文本无效")
        with self.lock:
            if self.closed:
                raise RuntimeError("配音服务已关闭")
            if self.worker is not None and self.worker.poll() is not None:
                self._kill(self.worker)
            with self.guard:
                if self.closed:
                    raise RuntimeError("配音服务已关闭")
                if self.worker is None:
                    if not available():
                        raise RuntimeError("请安装 GPT-SoVITS 角色语音")
                    env = {
                        k: v for k, v in os.environ.items() if not k.upper().endswith(("_API_KEY", "_TOKEN"))
                    }
                    self.worker = subprocess.Popen(
                        [str(PYTHON), "-B", "-X", "utf8", str(Path(__file__).with_name("配音服务.py"))],
                        cwd=ENGINE,
                        env=env,
                        stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                process = self.worker
            # 冷启动可能超过 100 秒。给手机 180 秒的装载超时保留传输余量。
            watchdog = threading.Timer(145 if self.loaded is None else 45, self._kill, (process,))
            watchdog.daemon = True
            watchdog.start()
            try:
                process.stdin.write(
                    (json.dumps(dict(role=role, text=text, speed=round(speed, 2))) + "\n").encode()
                )
                process.stdin.flush()
                size = struct.unpack(">I", process.stdout.read(4))[0]
                if size < 2400 or size > 1920000 or size % 2:
                    raise ValueError("未收到音频")
                pcm = process.stdout.read(size)
                if len(pcm) != size:
                    raise ValueError("合成音频不完整")
                self.loaded = role
                return pcm
            except Exception as e:
                self._kill(process)
                raise RuntimeError("角色语音合成失败，请检查依赖、音色和显存") from e
            finally:
                watchdog.cancel()

    def warm(self, role, done):
        self.generation += 1
        tag = self.generation

        def run():
            try:
                with self.lock:
                    if self.closed or tag != self.generation:
                        return
                    if self.loaded != role:
                        self(role, "语音已经就绪。", 1.0)
                result = role + " 预热完成"
            except Exception:
                result = "配音预热失败，可继续使用文字"
            if not self.closed and tag == self.generation:
                done(result)

        threading.Thread(target=run, daemon=True, name="预热配音").start()


if __name__ == "__main__":
    from .安装角色 import valid

    if not available() or not all(valid(MODEL / item["name"], item) for item in MANIFEST["files"]):
        raise RuntimeError("依赖或配音资源不完整，请运行安装角色朗读脚本")
    service = Speaker()
    try:
        for name in ROLES:
            begin = time.perf_counter()
            pcm = service(name, "你好，近景助手已经准备好了。")
            print(
                f"{name}    合成 {time.perf_counter()-begin:.2f} 秒    音频 {len(pcm)/32000:.2f} 秒",
                flush=True,
            )
    finally:
        service.close()
