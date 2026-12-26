from pathlib import Path
import csv
import hashlib
import json
import socket
import threading
import time
import shutil
import subprocess
import sys

import pytest
from 电脑端.传输 import Kind, HEADER, TIMES, MAGIC, receive, send, serve, expected_payload
from 电脑端.蓝牙 import SERVICE, Peer, endpoint
from .标签 import card

ROOT=Path(__file__).resolve().parents[1]
SAMPLE=b'{"model":"TEST","sdk":21,"android":"sample"}'


class Stream:
    def __init__(self,content=b''):
        self.data=content

    def sendall(self,v):
        self.data+=v

    def recv(self,count):
        n=min(count,3)
        chunk,self.data=self.data[:n],self.data[n:]
        return chunk


def test_unicode_and_stream_boundaries():
    stream=Stream()
    phrase="读到中文 27".encode()
    send(stream,Kind.TEXT,7607,0,phrase)
    send(stream,Kind.DONE,7607,1)
    assert receive(stream)==(Kind.TEXT,7607,0,phrase)
    assert receive(stream)==(Kind.DONE,7607,1,b"")
    with pytest.raises(EOFError):
        receive(stream)


@pytest.mark.parametrize("raw",[
    HEADER.pack(0,1,2,0,0,0),HEADER.pack(MAGIC,1,5,1,0,1048576),HEADER.pack(MAGIC,2,6,2,0,0),
    HEADER.pack(MAGIC,1,238,0,0,0)])
def test_bad_messages(raw):
    with pytest.raises(ValueError):
        receive(Stream(raw))


def test_partial_packet():
    with pytest.raises(EOFError):
        receive(Stream(HEADER.pack(MAGIC,1,5,2,0,3)+b"xx"))


def test_address():
    address=endpoint(0x112233445566)
    raw=bytes(address)
    assert len(raw)==30 and raw[2:8].hex()=="665544332211"
    assert raw[10:26]==SERVICE.bytes_le and raw[26:]==b"\0"*4


def start(folder,ask=None):
    client,server=socket.socketpair()
    client.settimeout(6)
    server.settimeout(6)
    errors=[]

    def run():
        try:
            with server:
                serve(server,folder,ask)
        except Exception as e:
            errors.append(e)

    worker=threading.Thread(target=run,daemon=True)
    worker.start()
    send(client,Kind.HELLO,data=SAMPLE)
    assert receive(client)==(Kind.READY,0,0,b'')
    return client,worker,errors


def begin(s,request,content):
    data=dict(kind="bulk",length=len(content),repeat=1,question="",sha256=hashlib.sha256(content).hexdigest())
    send(s,Kind.BEGIN,request,data=json.dumps(data).encode())


def test_disconnect_then_reconnect(tmp_path):
    data=expected_payload(10240,1)
    conn,thread,errors=start(tmp_path)
    begin(conn,1,data)
    send(conn,Kind.DATA,1,0,data[:1024])
    conn.close()
    thread.join(3)
    assert not thread.is_alive() and not errors
    s,worker,errors=start(tmp_path)
    with s:
        send(s,Kind.PING)
        assert receive(s)==(Kind.PONG,0,0,b"")
        begin(s,1,data)
        for i in range(10):
            send(s,Kind.DATA,1,i,data[i*1024:(i+1)*1024])
        send(s,Kind.END,1,10)
        assert receive(s)==(Kind.READY,1,0,b"")
        send(s,Kind.RESULT,1,data=TIMES.pack(8000,100000,-1,-1))
        assert receive(s)==(Kind.DONE,1,0,b"")
    worker.join(3)
    assert not errors
    rows=[]
    for f in tmp_path.glob("*.csv"):
        if "汇总" not in f.name:
            with f.open(encoding="utf-8-sig") as source:
                rows.extend(csv.DictReader(source))
    assert sorted(r["结果"] for r in rows)==["中断","通过"]
    assert len({r["连接批次"] for r in rows})==2
    assert [r["含确认有效速率kbps"] for r in rows if r["结果"]=="通过"]==["819.2"]


@pytest.mark.parametrize("fault",["hash","seq","request","ending"])
def test_corrupt_payload(tmp_path,fault):
    data=expected_payload(10240,1)
    conn,worker,errors=start(tmp_path)
    with conn:
        begin(conn,1,data)
        if fault in ("seq","request"):
            send(conn,Kind.DATA,2 if fault=="request" else 1,int(fault=="seq"),data[:1024])
        else:
            if fault=="hash":
                data=b'\x00'+data[1:]
            for i in range(10):
                send(conn,Kind.DATA,1,i,data[i*1024:(i+1)*1024])
            send(conn,Kind.END,1,11 if fault=="ending" else 10)
        assert receive(conn)[0]==Kind.ERROR
    worker.join(3)
    assert len(errors)==1 and isinstance(errors[0],ValueError)
    report=next(p for p in tmp_path.glob("*.csv") if "汇总" not in p.name)
    with report.open(encoding="utf-8-sig") as source:
        row=next(csv.DictReader(source))
    assert row["异常类型"]=="ValueError"
    assert row["失败环节"]==("载荷校验" if fault=="hash" else "蓝牙接收")


def run_java(directory,ask):
    src=ROOT/"手机端/app/src/main/java/campus/companion/Link.java"
    subprocess.run(["javac","-encoding","UTF-8","-d",str(directory),str(src),str(ROOT/"测试/Loopback.java")],
                   check=True,timeout=90)
    data,_=card(0)
    file=directory/"card.jpg"
    file.write_bytes(data)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        sock.listen(1)
        sock.settimeout(20)
        args=["java","-Dfile.encoding=UTF-8","-cp",str(directory),"campus.companion.Loopback",
              str(sock.getsockname()[1]),str(file)]
        with subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as child:
            try:
                conn,_=sock.accept()
                with conn:
                    conn.settimeout(180)
                    conn.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
                    state=serve(conn,directory,ask)
                stdout,stderr=child.communicate(timeout=12)
                assert child.returncode==0,(stdout,stderr)
                assert str(SERVICE).encode() in stdout
                assert [r["结果"] for r in state.rows]==["通过"]*21
                assert all(sum(r["载荷字节"]==size*1024 for r in state.rows)==5 for size in (10,40,80,160))
                return stdout.decode("utf-8",errors="replace")
            finally:
                if child.poll() is None:
                    child.terminate()


def test_java_interop(tmp_path):
    if not shutil.which("javac"):
        pytest.skip("未找到 JDK")
    def reply(jpeg,question):
        assert jpeg==card(0)[0] and question=="蓝色盒子上的编号是多少？只回答数字。"
        yield "2"
        yield "7"
    assert "answer=27" in run_java(tmp_path,reply)


def test_controller_connection(tmp_path):
    import tkinter as tk
    from 电脑端.联测 import Console
    phone,server=socket.socketpair()
    phone.settimeout(4)
    server.settimeout(4)
    peers=[Peer("耳机",2,False),Peer("手机",3,True),Peer("手机",4,True),Peer("联测用机",5,True)]
    selected=[]
    def connect(peer):
        selected.append(peer)
        return server
    window=tk.Tk()
    window.withdraw()
    ui=Console(window,devices=lambda:("本机",peers),connector=connect,folder=tmp_path)
    try:
        for invalid in ("耳机","手机","其他"):
            ui.connect_named_phone(invalid)
            assert ui.worker is None and not selected
        ui.connect_named_phone("联测用机")
        send(phone,Kind.HELLO,data=SAMPLE)
        assert receive(phone)==(Kind.READY,0,0,b"")
        assert selected==[peers[-1]]
        end=time.monotonic()+3
        while time.monotonic()<end and "TEST" not in ui.phone.cget("text"):
            window.update()
            time.sleep(.01)
        assert "TEST" in ui.phone.cget("text")
        assert "API 21" in ui.phone.cget("text")
        worker=ui.worker
        ui.stop()
        worker.join(2)
        assert not worker.is_alive() and ui.start.cget("text")=="连接手机"
    finally:
        phone.close()
        server.close()
        ui.quit()


def test_digit_card_and_prompt():
    # 工作台用独立进程打开数字卡。保持同样的生命周期，避免复用旧控制台已销毁的 Tcl 解释器。
    subprocess.run([sys.executable, "-B", "-c",
        "from 测试.test_transport import verify_digit_card; verify_digit_card()"],
        cwd=ROOT,check=True,timeout=25)


def verify_digit_card():
    import tkinter as tk
    from 电脑端.数字卡片 import DIGITS, DigitCard
    from 电脑端.模型 import instruction
    assert sorted(DIGITS)==list("0123456789")
    digit=instruction("请问这是什么数字")
    assert digit==instruction("这是什么数字？只回答数字。")==instruction("你是什么数字？")
    assert "只输出数字" in digit and "无数字" in digit
    assert not any(c.isdigit() for c in digit)
    assert instruction("蓝色盒子上的编号是多少？只回答数字。")!=digit
    assert instruction("图中有几个数字？")!=digit
    assert instruction("请问这是什么") == "你是随身视觉助手。根据照片用一句简短中文直接回答问题。"
    window=tk.Tk()
    window.withdraw()
    try:
        view=DigitCard(window)
        for value in DIGITS:
            assert view.label.cget("text")==value
            view.step(1)
        assert view.label.cget("text")=="7"
        view.step(-1)
        assert view.label.cget("text")==DIGITS[-1]
    finally:
        window.destroy()
