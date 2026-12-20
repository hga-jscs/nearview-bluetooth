"""运行真实 Android Java 差分逻辑与电脑端协议。JDK 代替 Android 的 JPEG 库，链路为本机 TCP。"""
import csv
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from 电脑端.传输 import serve
from 电脑端.压缩实验 import summarize

ROOT=Path(__file__).resolve().parents[1]


def compile_sender(out):
    java=ROOT/"手机端/app/src/main/java/campus/companion"
    sources=[java/(s+".java") for s in ("Link","Mixed","FrameEncoder","CompressionTrial")]
    subprocess.run(["javac","-encoding","UTF-8","-d",out,*sources,ROOT/"测试/CompressionCheck.java"],check=True)
    return ["java","-Dfile.encoding=UTF-8","-cp",out,"campus.companion.CompressionCheck"]


def run(folder,live=False,ask=None,notify=None):
    with tempfile.TemporaryDirectory() as out,socket.socket() as server:
        sender=compile_sender(out)
        server.bind(("127.0.0.1",0))
        server.listen(1)
        server.settimeout(12)
        args=sender+[str(server.getsockname()[1]),"live" if live else "trial"]
        with subprocess.Popen(args) as process:
            try:
                conn,_=server.accept()
                with conn:
                    conn.settimeout(40)
                    conn.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
                    report=serve(conn,folder,ask,notify)
                if process.wait(10):raise RuntimeError("Java 压缩回环未通过")
            finally:
                if process.poll() is None:process.terminate()
    if live:return report
    path=next(folder.glob(report.batch+"-*-压缩逐帧.csv"))
    with path.open(encoding="utf-8-sig",newline="") as f:
        return summarize(list(csv.DictReader(f)))


if __name__=="__main__":
    folder=ROOT/"本机检查"/("压缩回环-"+time.strftime("%Y%m%d-%H%M%S"))
    for row in run(folder):print(row)
    print(folder)
