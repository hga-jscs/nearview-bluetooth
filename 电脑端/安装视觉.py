"""准备 Windows x64 本地视觉模型。已存在的模型或引擎不覆盖。"""
import hashlib
import shutil
import tempfile
import zipfile
from pathlib import Path

import requests

from .模型 import LLAMA, QWEN, VISION

BASE = ("https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF/resolve/"
        "52d6c8ffea26cc873ac5ad116f8631268d7eb503/")
WEIGHTS = (
    (QWEN, 1107409952, "089d75c52f4b7ffc56ba998ffc50aae89fcafc755f9e7208aacca281dca6c2ae"),
    (VISION, 445053216, "f9a68fabba69c3b81e153367b2c7521030b0fa8bb0de400c9599c8e6725f9c82"),
)
ENGINE = "https://github.com/ggml-org/llama.cpp/releases/download/b13171/llama-b13171-bin-win-vulkan-x64.zip"
ENGINE_HASH = "71436f810fce3195ce5f90603184cc14da31f5401c60d1624ef8c723ff74a0cd"


def verify(path, size, expected):
    if path.stat().st_size == size:
        with path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() == expected:
                return
    raise ValueError(f"{path} 与固定版本不符。请检查后移走该文件再重试。")


def download(url, path, size, digest):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        verify(path, size, digest)
        print("已核对", path.name)
        return
    part = path.with_name(path.name + ".part")
    offset = part.stat().st_size if part.exists() else 0
    if offset < size:
        print(f"下载 {path.name}，共 {size / 2**20:.1f} MiB", flush=True)
        headers = {"Range": f"bytes={offset}-"} if offset else {}
        try:
            with requests.get(url, stream=True, headers=headers, timeout=(20, 90)) as response:
                response.raise_for_status()
                if response.status_code == 200:
                    offset = 0
                elif (response.status_code != 206 or
                      response.headers.get("Content-Range") != f"bytes {offset}-{size-1}/{size}"):
                    raise ValueError("下载区间不符，请检查下载源后重试")
                with part.open("ab" if offset else "wb") as out:
                    for chunk in response.iter_content(1024 * 1024):
                        if out.tell() + len(chunk) > size:
                            raise ValueError("下载内容超过预期长度")
                        out.write(chunk)
                        if out.tell() // 2**27 != (out.tell() - len(chunk)) // 2**27:
                            print(f"  {out.tell() / size:.0%}", flush=True)
        except requests.RequestException as exc:
            raise RuntimeError(f"{path.name} 下载中断（{type(exc).__name__}），重新运行可续传。"
                               f"也可手动下载到 {path} 后重试。\n{url}") from None
    verify(part, size, digest)
    part.rename(path)


def install_engine(target):
    if target.exists():
        if not (target / "llama-server.exe").is_file():
            raise RuntimeError(f"已有目录 {target} 缺少 llama-server.exe，请检查后再安装。")
        print("沿用已安装的 llama-server，未替换。复现实验建议使用 b13171。")
        return
    archive = target.parent / ENGINE.rsplit("/", 1)[-1]
    download(ENGINE, archive, 39010051, ENGINE_HASH)
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        stage = Path(folder) / "engine"
        stage.mkdir()
        with zipfile.ZipFile(archive) as bundle:
            for item in bundle.infolist():
                name = Path(item.filename).name
                if item.is_dir() or not (name.endswith((".dll", ".exe")) or name.startswith("LICENSE")):
                    continue
                with bundle.open(item) as src, (stage / name).open("xb") as out:
                    shutil.copyfileobj(src, out)
        for name in ("llama-server.exe", "llama-server-impl.dll", "mtmd.dll", "ggml.dll"):
            if not (stage / name).is_file():
                raise ValueError("推理引擎文件不完整")
        stage.rename(target)


def install():
    install_engine(LLAMA.parent)
    for path, size, digest in WEIGHTS:
        download(BASE + path.name, path, size, digest)
    print("本地视觉模型就绪。")


if __name__ == "__main__":
    install()
