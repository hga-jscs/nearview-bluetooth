"""仅安装中文 V2 朗读所需的固定版本文件。权重、运行库都放在项目以外。"""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote
import argparse, hashlib, json, os, shutil, subprocess, zipfile

ROOT = (
    Path(os.environ.get("GLASSES_HOME") or Path(os.environ["LOCALAPPDATA"]) / "离线眼镜实验") / "角色朗读"
    if os.name == "nt"
    else Path(os.getenv("GLASSES_HOME", ".")) / "角色朗读"
)
MODEL = ROOT / "资源"
ENGINE = ROOT / "GPT-SoVITS"
MANIFEST = json.loads(Path(__file__).with_name("配音资源.json").read_text("utf8"))
ROLES = ("派蒙", "九条裟罗", "奥兹", "戴因斯雷布")


def valid(file, entry):
    if not file.is_file() or file.stat().st_size != entry["size"]:
        return False
    if entry["sha256"]:
        with file.open("rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest() == entry["sha256"]
    return hashlib.sha1(f"blob {entry['size']}\0".encode() + file.read_bytes()).hexdigest() == entry["blob"]


def download(url, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "curl.exe" if os.name == "nt" else "curl",
            "-fsSL",
            "--proto",
            "=https",
            "--proto-redir",
            "=https",
            "--retry",
            "3",
            "--connect-timeout",
            "20",
            "--max-time",
            "1200",
            "-o",
            str(dest),
            url,
        ],
        check=True,
    )


def fetch(entry):
    f = MODEL / entry["name"]
    if valid(f, entry):
        return
    tmp = f.with_name(f.name + ".part")
    url = "https://huggingface.co/{repo}/resolve/{rev}/".format(**entry) + quote(entry["name"])
    download(url, tmp)
    if not valid(tmp, entry):
        raise RuntimeError("校验失败 " + entry["name"])
    tmp.replace(f)
    print("校验通过", entry["name"], flush=True)


def source(archive=None):
    commit = MANIFEST["engine"]
    if archive is None:
        archive = ROOT / "引擎.zip"
        if not archive.is_file():
            download("https://codeload.github.com/RVC-Boss/GPT-SoVITS/zip/" + commit, archive)
    with zipfile.ZipFile(archive) as z:
        if z.comment.decode() != commit:
            raise RuntimeError("推理引擎版本不一致")
        tree = hashlib.sha256()
        for info in sorted(z.infolist(), key=lambda item: item.filename):
            if not info.is_dir():
                tree.update(
                    info.filename.split("/", 1)[1].encode() + b"\0" + hashlib.sha256(z.read(info)).digest()
                )
        if tree.hexdigest() != "92024f1f93b937a55b1f7f5a1a47f2031c713379ff67948719896196b84e5f50":
            raise RuntimeError("推理源码校验失败")
        for info in z.infolist():
            if info.is_dir():
                continue
            name = Path(*Path(info.filename).parts[1:])
            dest = (ENGINE / name).resolve()
            if not dest.is_relative_to(ENGINE.resolve()):
                raise ValueError("源码包路径错误")
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as i, dest.open("wb") as out:
                shutil.copyfileobj(i, out)
    (ENGINE / "源版本.txt").write_text(commit, "utf8")


def pronunciation():
    language = ENGINE / "GPT_SoVITS/pretrained_models/fast_langdetect/lid.176.bin"
    if not language.is_file():
        download("https://dl.fbaipublicfiles.com/fasttext/supervised-models/lid.176.bin", language)
    with language.open("rb") as fp:
        if (
            hashlib.file_digest(fp, "sha256").hexdigest()
            != "7e69ec5451bc261cc7844e49e4792a85d7f09c06789ec800fc4a44aec362764e"
        ):
            raise RuntimeError("语言识别文件校验失败")
    archive = ROOT / "G2PWModel_1.1.zip"
    if not archive.exists():
        download("https://www.modelscope.cn/models/kamiorinn/g2pw/resolve/master/G2PWModel_1.1.zip", archive)
    with archive.open("rb") as f:
        if (
            hashlib.file_digest(f, "sha256").hexdigest()
            != "b116f6930a7ee55eef6576a8d8e14bf40c1106583439e8ae924b901512379c64"
        ):
            raise RuntimeError("多音字模型校验失败")
    dest = ENGINE / "GPT_SoVITS/text/G2PWModel"
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            if not info.is_dir():
                with z.open(info) as src, (dest / Path(info.filename).name).open("wb") as out:
                    shutil.copyfileobj(src, out)


def resources():
    choices = MANIFEST["files"]
    with ThreadPoolExecutor(3) as pool:
        pending = [pool.submit(fetch, f) for f in choices]
        errors = []
        for job in pending:
            try:
                job.result()
            except Exception as exc:
                errors.append(str(exc))
        if errors:
            raise RuntimeError("\n".join(errors))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--源码包", type=Path)
    a = p.parse_args()
    source(a.源码包)
    pronunciation()
    resources()
    print("四套中文配音及推理环境已校验")
