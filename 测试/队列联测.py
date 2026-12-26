"""Java 手机协议与 Python 接收端真实回环，默认跳过等时播放，仅检验流程。"""
import socket,sys,subprocess,tempfile,queue,threading
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from 实验.实验计划 import ASSETS, ROOT, validate_assets, fingerprint
from 电脑端.传输 import serve
from 电脑端.实验队列 import Queue


class LocalAnswer:
    """联测固定回答。不会调用推理、在线或语音模型。"""
    api=None
    def warmup(self):pass
    def ask(self,*args):yield "五"
    chat=ask


class ReplaySpeech:
    def __init__(self,*args,**kwargs):
        self.q=queue.Queue()
        self.cancelled=threading.Event()
    def finish(self):return "这是什么数字"


def run(tier="short", paced=False):
    assert tier in ("short","standard","full","extra")
    dest=ROOT/"本机检查"/"队列回环"
    captured=[]
    def archive(folder):
        captured.append(folder)
        print(folder,flush=True)
    original=Queue.__init__
    def setup(self,*a,**k):
        assert not k["live"]
        original(self,*a,**k,root=dest,analyze=archive)
    with tempfile.TemporaryDirectory() as tmp,socket.socket() as server,patch.object(Queue,"__init__",setup):
        out=Path(tmp)
        src=ROOT/"手机端/app/src/main/java/campus/companion"
        files=[src/(s+".java") for s in ("Link","Mixed","FrameEncoder","CompressionTrial","VoiceFrames","VoiceReplay")]
        subprocess.run(["javac","-encoding","UTF-8","-d",tmp,*files,ROOT/"测试/CompressionCheck.java",ROOT/"测试/QueueCheck.java"],check=True)
        server.bind(("127.0.0.1",0));server.listen(1);server.settimeout(20)
        command=["java","-Dfile.encoding=UTF-8","-cp",tmp,"campus.companion.QueueCheck",str(server.getsockname()[1]),
                 str(ASSETS),fingerprint(validate_assets()),tier]
        if paced:command.append("paced")
        p=subprocess.Popen(command)
        try:
            conn,_=server.accept()
            with conn,ExitStack() as stack:
                conn.settimeout(60);conn.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
                services={}
                if tier in ("full","extra"):
                    from 电脑端.识图 import AnswerChoices
                    from 电脑端.语音交互 import Dialogue
                    stack.enter_context(patch("电脑端.语音.warm_speech"))
                    stack.enter_context(patch("电脑端.混合传输.Speech",ReplaySpeech))
                    choices=AnswerChoices(LocalAnswer())
                    choices.configs={0:None}
                    services=dict(choices=choices,dialogue=Dialogue(voice=lambda *args:bytes(32000)))
                assert not services or services["choices"].offer()==dict(routes=1,defaultRoute=0)
                serve(conn,out/"记录",notify=lambda name,value:print(value,flush=True) if name=="progress" else None,**services)
            assert p.wait(10)==0 and len(captured)==1
        finally:
            if p.poll() is None:p.terminate();p.wait(5)
    return captured[0]


if __name__=="__main__":
    tier=next((s for s in ("standard","full","extra") if "--"+s in sys.argv),"short")
    run(tier,"--paced" in sys.argv)
