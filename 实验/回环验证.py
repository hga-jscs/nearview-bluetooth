"""同一 Java 调度代码经 127.0.0.1 的协议验收。永不写入真机联测目录。"""
import argparse, socket, subprocess, tempfile, time, csv
from pathlib import Path
from 电脑端.识图 import Vision
from 电脑端.传输 import serve

ROOT=Path(__file__).resolve().parents[1]
def silent_assets(out,assets):
    # 只读固定的合成图片与录音。文件名不含参考答案，测试不操作麦克风或扬声器。
    from zipfile import ZipFile
    from .核对结果 import validate_assets
    validate_assets()
    order="7385149260"
    target=Path(out)/"cards"
    target.mkdir()
    plan=[]
    with ZipFile(ROOT/"测试/数字样本.zip") as source:
        for i,digit in enumerate(order):
            (target/f"card{i}.jpg").write_bytes(source.read(digit+".jpg"))
            plan.append(f"D card{i} voice3 0 0 0 4096")
    (target/"voice3.pcm").write_bytes((assets/"voice3.pcm").read_bytes())
    (target/"voice.txt").write_text("\n".join(plan),"ascii")
    return target,order


def trial(mode,count,extra=False):
    folder=ROOT/"本机检查"/("回环-"+mode+"-"+time.strftime("%Y%m%d-%H%M%S"))
    folder.mkdir(parents=True)
    java=ROOT/"手机端/app/src/main/java/campus/companion"
    assets=ROOT/"手机端/app/src/main/assets"
    v=Vision()
    if mode=="voice":
        from 电脑端.离线检查 import LocalOnly
        from 电脑端.精听 import warm
        from 电脑端.现场记录 import verdict
        from 实验.视觉测试 import dump
        if not 1<=count<=10:raise ValueError("静音测试支持 1 至 10 张卡片")
        guard=LocalOnly().start()
        warm()
        results=[]
        current={}
    def event(name,value):
        if mode=="voice":
            if name=="photo":current.update(question=value[1],answer="")
            if name=="text":current["answer"]+=value
            if name=="mixed" and value["模式"]=="voice" and len(results)<count:
                expected=order[len(results)]
                results.append({"目标":expected,"识别器":value["语音识别"],"结果":value["结果"],
                    "合成提问转写":current.get("question",""),"模型回答":current.get("answer",""),
                    "判定":verdict(current.get("answer",""),expected) if value["结果"]=="通过" else "未评分",
                    "精听毫秒":value["精听毫秒"],"回环松手至首字毫秒":value["松手至首字毫秒"]})
                current.clear()
                dump(folder/"静音回环.csv",results)
        if name=="mixed":
            print(value["请求"],value["策略"],value["结果"],value["松手至确认毫秒"],value["回放识别"],value["回放回答"],flush=True)
    try:
        if mode in ("paired","voice"):
            from 电脑端.语音 import warm_speech
            from 测试.标签 import card
            warm_speech()
            list(v.ask(card(0)[0],"请描述图像。"))
        with tempfile.TemporaryDirectory() as out,socket.socket() as server:
            subprocess.run(["javac","-encoding","UTF-8","-d",out,str(java/"Link.java"),str(java/"Mixed.java"),str(ROOT/"测试/ReplayCheck.java")],check=True)
            server.bind(("127.0.0.1",0));server.listen(1);server.settimeout(20)
            if mode=="voice":assets,order=silent_assets(out,assets)
            args=["java","-Dfile.encoding=UTF-8","-cp",out,"campus.companion.ReplayCheck",str(server.getsockname()[1]),str(assets),mode,str(count)]
            if extra:args.append("cancel")
            with (folder/"发送端.log").open("wb") as log,subprocess.Popen(args,stdout=log,stderr=log) as client:
                try:
                    conn,_=server.accept()
                    with conn:
                        conn.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
                        conn.settimeout(180)
                        serve(conn,folder,v.ask,event,enhanced=mode=='voice')
                    if client.wait(10)!=0:raise RuntimeError("Java 调度器失败，见发送端日志")
                finally:
                    if client.poll() is None:client.terminate()
            with next(folder.glob("*混合.csv")).open(encoding="utf-8-sig") as f:
                rows=list(csv.DictReader(f))
            assert len(rows)==count+int(extra)
            if extra:assert rows[-1]["结果"]=="取消"
            if mode in ("transport","window"):assert all(r["结果"]=="通过" for r in rows[:count])
            if mode=="voice":
                print("静音回环",sum(r["判定"]=="答对" for r in results),"/",count,"外部拦截",guard.blocked)
                if guard.blocked or len(results)!=count or any(r["识别器"]!="SenseVoice" for r in results):
                    raise RuntimeError("静音回环未完整执行精听")
            print("logged:",folder)
    finally:v.close()
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=["transport","paired","window","voice"])
    p.add_argument("count",type=int)
    p.add_argument("--cancel",action="store_true")
    args=p.parse_args()
    trial(args.mode,args.count,args.cancel)
