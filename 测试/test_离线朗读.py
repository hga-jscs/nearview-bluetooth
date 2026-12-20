"""静音验证独立的朗读请求，覆盖旧版、合成失败和两种现场问答。"""
import json
import queue
import shutil
import socket
import subprocess
import threading

import pytest

from 电脑端 import 混合传输, 离线朗读
from 电脑端.传输 import Kind, receive, send, serve
from .test_transport import Stream, ROOT


@pytest.mark.parametrize("speed,reply,expected",[(1.0,1,True),(None,1,False),(1.0,0,False)])
def test_prepare_phone_voice(tmp_path,monkeypatch,speed,reply,expected):
    from 电脑端 import 自然朗读
    called=[]
    monkeypatch.setattr(自然朗读,"warm_in_background",lambda:called.append(True))
    monkeypatch.setattr(离线朗读,"available",lambda:True)
    request=Stream()
    hello=dict(model="test",android="5",sdk=22,tts=True,voiceChoice=1,replyAudio=reply)
    send(request,Kind.HELLO,data=json.dumps(hello).encode())
    send(request,Kind.PING)
    response=Stream()
    request.sendall=response.sendall
    serve(request,tmp_path,voice_speed=speed)
    assert called==([True] if expected else [])
    assert receive(response)[0]==Kind.READY
    assert receive(response)==(Kind.PONG,0,0,b"")
    assert not response.data and not list(tmp_path.glob("*-朗读.jsonl"))


def test_voice_warmup_does_not_block_or_speak(monkeypatch):
    from 电脑端 import 自然朗读
    import functools
    started=threading.Event()
    release=threading.Event()
    done=threading.Event()
    @functools.lru_cache(maxsize=1)
    def engine():
        started.set()
        release.wait(3)
        done.set()
        return object()
    monkeypatch.setattr(自然朗读,"_engine",engine)
    try:
        自然朗读.warm_in_background()
        assert started.wait(2) and not done.is_set()
    finally:
        release.set()
        assert done.wait(2)
    自然朗读.warm()
    assert engine.cache_info().misses==1


def test_voice_fallback(monkeypatch):
    monkeypatch.setattr(离线朗读, "_run", lambda text: None)
    assert not 离线朗读.available()
    assert not 离线朗读.synthesize("数字七")
    for invalid in (b"", b"\0"*800, b"odd", b"a"*(离线朗读.MAX_BYTES+2)):
        monkeypatch.setattr(离线朗读, "_run", lambda text: invalid)
        assert not 离线朗读.synthesize("数字七")
    monkeypatch.setattr(离线朗读, "_run", lambda text: b"ok")
    assert not 离线朗读.synthesize("啊"*161)


@pytest.mark.parametrize("ready,local,version",[(True,False,0),(False,False,1),(True,True,1)])
def test_voice_negotiation(tmp_path,monkeypatch,ready,local,version):
    monkeypatch.setattr(离线朗读,"available",lambda:ready)
    stream=Stream()
    hello=dict(model="test",android="5",sdk=22,tts=local,replyAudio=version)
    send(stream,Kind.HELLO,data=json.dumps(hello).encode())
    send(stream,Kind.SPEAK)
    # 分离收发队列，未协商的端点不能触发合成。
    response=Stream()
    stream.sendall=response.sendall
    with pytest.raises(ValueError,match="朗读请求无效"):
        serve(stream,tmp_path)
    assert receive(response)==(Kind.READY,0,0,b'')
    assert receive(response)[0]==Kind.ERROR


def run_speech(directory,monkeypatch,real=False):
    class Speech:
        def __init__(self,partial):self.q=queue.Queue()
        def finish(self):return "测试语音"
    monkeypatch.setattr(混合传输,"Speech",Speech)
    calls=[]
    engine=离线朗读.synthesize
    def synthesis(text):
        calls.append(text)
        if "失败" in text:return b""
        return engine(text) if real else bytes(range(256))*34
    monkeypatch.setattr(离线朗读,"synthesize",synthesis)
    if not real:monkeypatch.setattr(离线朗读,"available",lambda:True)
    src=ROOT/"手机端/app/src/main/java/campus/companion"
    subprocess.run(["javac","-encoding","UTF-8","-d",directory,src/"Link.java",src/"Mixed.java",
                    ROOT/"测试/SpeechCheck.java"],check=True,timeout=60)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1",0))
        listener.listen()
        listener.settimeout(12)
        args=["java","-cp",directory,"campus.companion.SpeechCheck",str(listener.getsockname()[1]),
              ROOT/"手机端/app/src/main/assets/q01.jpg"]
        with subprocess.Popen(args) as child:
            try:
                conn,_=listener.accept()
                with conn:
                    conn.settimeout(20)
                    conn.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
                    serve(conn,directory,lambda photo,question:iter(["回答",question]))
                assert child.wait(timeout=5)==0
            finally:
                if child.poll() is None:child.terminate()
    assert calls==["离线朗读已就绪。","回答测试照片","回答测试语音","回答合成失败"]
    log=next(directory.glob("*-朗读.jsonl")).read_text(encoding="utf8")
    assert all(text not in log for text in calls)
    rows=[json.loads(line) for line in log.splitlines()]
    assert [x["请求"] for x in rows]==[0,1,2,3]
    assert [x["手机已装载"] for x in rows]==[True,True,True,False]
    assert all(x["音频字节"]>4096 for x in rows[:3]) and not rows[-1]["音频字节"]
    return rows


@pytest.mark.skipif(not shutil.which("javac"),reason="需要 JDK")
def test_java_speech(tmp_path,monkeypatch):
    run_speech(tmp_path,monkeypatch)
