"""安装可选的中文与英文离线朗读模型，仅提取运行需要的文件。"""
import hashlib,tarfile,tempfile,shutil
from pathlib import Path
import requests
from .自然朗读 import FOLDER,available

URL="https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-melo-tts-zh_en.tar.bz2"
DIGEST="e58351ed7149f290a54534538badd4077cdbe6fddc964b24d0bee870415d1514"

def install():
    if available():return
    if FOLDER.exists():raise RuntimeError("模型目录已存在，请先检查原有文件及 sherpa-onnx 依赖。")
    FOLDER.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=FOLDER.parent) as base:
        path=Path(base)/"model.tar.bz2"
        with requests.get(URL,stream=True,timeout=(20,90)) as r,path.open("xb") as out:
            r.raise_for_status()
            for part in r.iter_content(256*1024):
                out.write(part)
                if out.tell()>167006755:raise ValueError("下载文件大小异常")
        with path.open("rb") as fp:
            if hashlib.file_digest(fp,"sha256").hexdigest()!=DIGEST:raise ValueError("模型校验失败")
        stage=Path(base)/"model"
        stage.mkdir()
        with tarfile.open(path,"r|bz2") as tar:
            for item in tar:
                for name in ("model.onnx","tokens.txt","lexicon.txt","README.md"):
                    if item.name==FOLDER.name+"/"+name and item.isfile():
                        with tar.extractfile(item) as src,(stage/name).open("xb") as target:
                            shutil.copyfileobj(src,target)
        stage.rename(FOLDER)
        if not available():raise RuntimeError("请安装与精听相同的 sherpa-onnx 运行库")
if __name__=="__main__":install()
