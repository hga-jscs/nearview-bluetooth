"""同一 Java 调度代码经 127.0.0.1 的协议验收。永不写入真机联测目录。"""
import argparse, socket, subprocess, tempfile, time, csv
from pathlib import Path
from 电脑端.识图 import Vision
from 电脑端.传输 import serve

ROOT=Path(__file__).resolve().parents[1]
def trial(mode,count,extra=False):
    folder=ROOT/"本机检查"/("回环-"+mode+"-"+time.strftime("%Y%m%d-%H%M%S"))
    folder.mkdir(parents=True)
    java=ROOT/"手机端/app/src/main/java/campus/companion"
    assets=ROOT/"手机端/app/src/main/assets"
    v=Vision()
    def event(name,value):
        if name=="mixed":
            print(value["请求"],value["策略"],value["结果"],value["松手至确认毫秒"],value["回放识别"],value["回放回答"],flush=True)
    try:
        if mode=="paired":
            from 电脑端.语音 import warm_speech
            from 测试.标签 import card
            warm_speech()
            list(v.ask(card(0)[0],"请描述图像。"))
        with tempfile.TemporaryDirectory() as out,socket.socket() as server:
            subprocess.run(["javac","-encoding","UTF-8","-d",out,str(java/"Link.java"),str(java/"Mixed.java"),str(ROOT/"测试/ReplayCheck.java")],check=True)
            server.bind(("127.0.0.1",0));server.listen(1);server.settimeout(20)
            args=["java","-Dfile.encoding=UTF-8","-cp",out,"campus.companion.ReplayCheck",str(server.getsockname()[1]),str(assets),mode,str(count)]
            if extra:args.append("cancel")
            with (folder/"发送端.log").open("wb") as log,subprocess.Popen(args,stdout=log,stderr=log) as client:
                try:
                    conn,_=server.accept()
                    with conn:
                        conn.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
                        conn.settimeout(180)
                        serve(conn,folder,v.ask,event)
                    if client.wait(10)!=0:raise RuntimeError("Java 调度器失败，见发送端日志")
                finally:
                    if client.poll() is None:client.terminate()
            with next(folder.glob("*混合.csv")).open(encoding="utf-8-sig") as f:
                rows=list(csv.DictReader(f))
            assert len(rows)==count+int(extra)
            if extra:assert rows[-1]["结果"]=="取消"
            if mode in ("transport","window"):assert all(r["结果"]=="通过" for r in rows[:count])
            print("logged:",folder)
    finally:v.close()
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=["transport","paired","window"])
    p.add_argument("count",type=int)
    p.add_argument("--cancel",action="store_true")
    args=p.parse_args()
    trial(args.mode,args.count,args.cancel)
