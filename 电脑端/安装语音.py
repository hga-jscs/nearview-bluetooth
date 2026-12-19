"""按需下载并核对 Vosk 中文小模型，已有模型保持不变。"""
import hashlib
from pathlib import Path
import shutil
import tempfile
import zipfile
import requests
from .模型 import MODEL

NAME="vosk-model-small-cn-0.22"
SOURCE=f"https://alphacephei.com/vosk/models/{NAME}.zip"
DIGEST="a313b87cc3c904138a1830886dcc6b6cdcbbd21c7f95edb72b8d6b751fad03cc"


def fingerprint(folder):
    digest=hashlib.sha256()
    for p in sorted((p for p in folder.rglob("*") if p.is_file()),key=lambda p:p.relative_to(folder).as_posix()):
        with p.open("rb") as f:
            digest.update(p.relative_to(folder).as_posix().encode()+b"\0"+hashlib.file_digest(f,"sha256").digest())
    return digest.hexdigest()


def install():
    target=MODEL/NAME
    MODEL.mkdir(exist_ok=True,parents=True)
    if target.exists():
        if not (target/"am/final.mdl").is_file():raise RuntimeError(f"{target} 已存在，缺少语音模型文件，请检查。")
        print("已找到 Vosk 中文模型");return
    print("下载 Vosk 中文模型，约 42 MiB。")
    with tempfile.TemporaryDirectory(dir=MODEL) as temp:
        root=Path(temp)
        bundle=root/"voice.zip"
        with requests.get(SOURCE,timeout=(12,60),stream=True) as r,bundle.open("wb") as f:
            r.raise_for_status()
            for block in r.iter_content(1024*128):
                f.write(block)
                if f.tell()>64*1024*1024:raise ValueError("文件过大")
        with zipfile.ZipFile(bundle) as archive:
            if sum(it.file_size for it in archive.infolist())>160*1024*1024:raise ValueError("模型包大小异常")
            for entry in archive.infolist():
                if entry.is_dir():continue
                name=entry.filename
                if not name.startswith(NAME+"/") or ":" in name or "\\" in name or ".." in name.split("/"):
                    raise ValueError("压缩包路径异常")
                out=root/name
                out.parent.mkdir(exist_ok=True,parents=True)
                with archive.open(entry) as inp,out.open("xb") as dest:shutil.copyfileobj(inp,dest)
        if fingerprint(root/NAME)!=DIGEST:raise ValueError("模型内容与已验证版本不一致，未安装")
        (root/NAME).rename(target)
    print("语音模型已核对并安装。")


if __name__=="__main__":install()
