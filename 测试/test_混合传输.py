"""本地协议测试，只使用 socketpair。真实数据的完整校验另见 实验.核对结果。"""
import csv,json
import pytest
from 电脑端.传输 import Kind as K,send,receive
from 电脑端.混合传输 import p95
from .test_transport import start

def control(client,policy="D",id=1,**change):
    args={"kind":"mixed","mode":"transport","policy":policy,"sample":"size40_voice1","rep":1,
          "size":40,"seconds":1,"window":4096,"format":"pcm16le-16000-mono","start":100}
    args.update(change);send(client,K.BEGIN,id,data=json.dumps(args).encode())

def test_cancel_and_ping(tmp_path):
    client,worker,errors=start(tmp_path)
    with client:
        for i in (1,2):
            control(client,id=i)
            send(client,K.AUDIO,i,0,bytes(640));send(client,K.CANCEL,i)
            assert receive(client)==(K.DONE,i,0,b'')
            result={"release":500,"ready":-1,"first":-1,"done":300,"early":0,"peak":0,"imageReady":-1,"cancel":True}
            send(client,K.RESULT,i,data=json.dumps(result).encode())
            assert receive(client)==(K.DONE,i,0,b'')
            send(client,K.PING);assert receive(client)==(K.PONG,0,0,b'')
    worker.join(3)
    assert not worker.is_alive() and not errors
    with next(tmp_path.glob("*混合.csv")).open(encoding="utf-8-sig") as f:
        rows=list(csv.DictReader(f))
    assert [r["结果"] for r in rows]==["取消","取消"]
    assert not any(r["松手至首字毫秒"] or r["松手至确认毫秒"] for r in rows)

@pytest.mark.parametrize("opt",[{"window":0},{"policy":"unknown"},{"sample":"../../a"},{"format":"stereo"},{"seconds":2}])
def test_meta(tmp_path,opt):
    c,t,errors=start(tmp_path)
    with c:
        control(c,**opt)
        assert receive(c)[0]==K.ERROR
    t.join(2)
    assert isinstance(errors[0],ValueError)

@pytest.mark.parametrize("policy,kind,seq,body",[
    ("A",K.IMG_BEGIN,0,json.dumps({"length":10,"sha256":"a"*64}).encode()),
    ("B",K.AUDIO,1,bytes(640)),("C",K.AUDIO,0,bytes(639)),("D",K.DATA,0,bytes(20)),
    ("A",K.AUDIO_END,1,b"")])
def test_frame_order(tmp_path,policy,kind,seq,body):
    c,t,errors=start(tmp_path)
    with c:
        control(c,policy)
        send(c,kind,1,seq,body)
        assert receive(c)[0]==K.ERROR
    t.join(3)
    assert isinstance(errors[0],ValueError)

def test_quantiles():
    assert p95([])==""
    assert p95(range(1000,101000,1000))==95.0
    assert p95([27000])==27
