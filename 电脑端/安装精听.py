"""只下载指定版本并验证摘要。包中仅提取识别所需的两个文件。"""
import hashlib
from pathlib import Path
import shutil
import tarfile
import tempfile

import requests
from .精听 import FOLDER

NAME = "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09"
SOURCE = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{NAME}.tar.bz2"
DIGEST = "7305f7905bfcf77fa0b39388a313f3da35c68d971661a65475b56fb2162c8e63"
FILES = {
    "model.int8.onnx": "12ca1a2ae7ecf3e0019ef2822307ee0b5cadc9196569e379b4c4026f8205276d",
    "tokens.txt": "f449eb28dc567533d7fa59be34e2abca8784f771850c78a47fb731a31429a1dc",
}


def verify(path, expected):
    with path.open("rb") as fp:
        if hashlib.file_digest(fp, "sha256").hexdigest() != expected:
            raise ValueError(f"{path.name} 内容校验失败")


def install():
    FOLDER.parent.mkdir(exist_ok=True, parents=True)
    if FOLDER.exists():
        for name, digest in FILES.items():
            verify(FOLDER / name, digest)
        print("已核对 SenseVoice 中文语音模型")
        return
    print("下载可选的 SenseVoice 语音模型，约 158 MiB。")
    with tempfile.TemporaryDirectory(dir=FOLDER.parent) as temp:
        bundle = Path(temp) / "model.tar.bz2"
        with requests.get(SOURCE, stream=True, timeout=(12, 60)) as response, bundle.open("xb") as dst:
            response.raise_for_status()
            for chunk in response.iter_content(256 * 1024):
                dst.write(chunk)
                if dst.tell() > 165783878:
                    raise ValueError("模型包过大")
        verify(bundle, DIGEST)
        stage = Path(temp) / "model"
        stage.mkdir()
        with tarfile.open(bundle, "r|bz2") as archive:
            for member in archive:
                for name in FILES:
                    if member.name == NAME + "/" + name and member.isfile():
                        with archive.extractfile(member) as src, (stage / name).open("xb") as dst:
                            shutil.copyfileobj(src, dst)
        for name, digest in FILES.items():
            verify(stage / name, digest)
        stage.rename(FOLDER)
        print("精听模型已安装")


if __name__ == "__main__":
    install()
