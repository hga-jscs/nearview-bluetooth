"""仅在本项目的用户数据目录安装 Windows x64 版 Codex，不修改系统 PATH。"""

from pathlib import Path
import argparse, base64, hashlib, os, platform, shutil, tarfile, tempfile
from .安装角色 import ROOT, download

VERSION = "0.179.0"
DEST = ROOT.parent / "任务工具" / VERSION
EXE = DEST / "bin/codex.exe"
URL = f"https://registry.npmjs.org/@openai/codex/-/codex-{VERSION}-win32-x64.tgz"
SHA512 = "+5PWoSzczP4pq5IiBTSSyQme0kbpYBRYqKbpZ8lxkH3InEa93WlHhYEAJ/yWem1zE2/YboHeF4hgoSC8Aj+mdg=="
PREFIX = "package/vendor/x86_64-pc-windows-msvc/"


def install(package=None):
    if os.name != "nt" or platform.machine().lower() not in ("amd64", "x86_64"):
        raise RuntimeError("此安装包适用于 Windows x64")
    DEST.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DEST.parent) as tmp:
        if package is None:
            package = Path(tmp) / "codex.tgz"
            download(URL, package)
        with package.open("rb") as fp:
            if hashlib.file_digest(fp, "sha512").digest() != base64.b64decode(SHA512):
                raise ValueError("安装包和发布记录不一致")
        staged = Path(tmp) / VERSION
        with tarfile.open(package) as archive:
            for member in archive:
                if not member.name.startswith(PREFIX) or not member.isfile():
                    continue
                target = (staged / member.name[len(PREFIX) :]).resolve()
                if not target.is_relative_to(staged.resolve()):
                    raise ValueError("安装路径无效")
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(member) as src, target.open("wb") as dest:
                    shutil.copyfileobj(src, dest)
        for f in ("bin/codex.exe", "codex-resources/codex-command-runner.exe", "codex-path/rg.exe"):
            if not (staged / f).is_file():
                raise ValueError("安装包缺少 " + f)
        if DEST.exists():
            for f in staged.rglob("*"):
                if f.is_file():
                    installed = DEST / f.relative_to(staged)
                    if not installed.is_file():
                        raise ValueError("本地版本不完整，请检查 " + str(DEST))
                    with f.open("rb") as a, installed.open("rb") as b:
                        if (
                            hashlib.file_digest(a, "sha256").digest()
                            != hashlib.file_digest(b, "sha256").digest()
                        ):
                            raise ValueError("本地文件与原版不同，请检查 " + str(installed))
        else:
            staged.rename(DEST)
    print("已校验", EXE)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--安装包", type=Path)
    install(parser.parse_args().安装包)
