"""本机临时 HTTP 服务器验证视觉接口，无需任何真实密钥或联网。"""
import base64
import hashlib
import io
import json
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import socket
import threading

import pytest
from PIL import Image
from 电脑端.传输 import Kind as K,serve,send,receive,TIMES
from 电脑端.视觉接口 import ApiConfig,ApiError,ApiModel,BAILIAN_BASE,BAILIAN_MODEL
from 电脑端.在线问答 import Codex,CodexVision
from 电脑端.识图 import Vision

ROOT=Path(__file__).resolve().parents[1]
PHOTO=(ROOT/"视觉测试/640/01.jpg").read_bytes()
TEST_KEY="local-test-only"
QUESTION="从上到下第二个长方形是什么颜色？只回答颜色。"

@pytest.fixture
def endpoint():
    calls=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append((self.path,self.headers.get("Authorization"),data))
            model=data["model"]
            status=200;kind="text/event-stream"
            if model=="ordinary":
                kind="application/json";body=json.dumps({"choices":[{"message":{"content":"黄色"}}]})
            elif model in ("401","429","302"):
                status=int(model);body="private "+TEST_KEY
            elif model=="error":
                body='data: {"error":{"message":"'+TEST_KEY+'"}}\n\n'
            elif model=="invalid":
                body="data: unexpected\n\n"
            else:
                body=": keepalive\n\n"+'data: {"choices":[{"delta":{"role":"assistant"}}]}\n\n'
                for token in "黄色":
                    body+="data: "+json.dumps({"choices":[{"delta":{"content":token}}]},ensure_ascii=False)+"\n\n"
                if model!="truncated":body+="data: [DONE]\n\n"
            payload=body.encode()
            self.send_response(status)
            if status==302:self.send_header("Location","/not-allowed")
            self.send_header("Content-Type",kind)
            self.send_header("Content-Length",str(len(payload)));self.end_headers()
            try:self.wfile.write(payload)
            except (BrokenPipeError,ConnectionError):pass
    srv=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    thread=threading.Thread(target=lambda:srv.serve_forever(.02),daemon=True);thread.start()
    try:yield f"http://127.0.0.1:{srv.server_port}/v1",calls
    finally:srv.shutdown();srv.server_close();thread.join(2)

@pytest.mark.parametrize("addr",["http://example.org","https://example.org/v1?a=1","https://name:p@example.org/v1",
                                "https://example.org/#a","https://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/v1",
                                "https://example.org:xyz/v1","https://example.org\\a/v1"])
def test_addresses(addr):
    with pytest.raises(ApiError):ApiConfig(addr,"model",TEST_KEY)

@pytest.mark.parametrize("model",["ordinary","stream"])
def test_inference(endpoint,model):
    base,calls=endpoint
    cfg=ApiConfig(base+"/chat/completions/",model,TEST_KEY)
    vision=Vision(api=cfg)
    vision.warmup()
    v=vision.model
    assert isinstance(v,ApiModel)
    try:
        assert v.device==model and calls==[]
        tokens=list(v.ask(Image.open(io.BytesIO(PHOTO)),QUESTION))
        assert tokens==(["黄色"] if model=="ordinary" else ["黄","色"])
        assert TEST_KEY not in repr(cfg)
        assert len(calls)==1
        path,auth,req=calls[0]
        assert path=="/v1/chat/completions" and auth=="Bearer "+TEST_KEY
        assert req["stream"] and "enable_thinking" not in req
        image,text=req["messages"][1]["content"]
        assert text=={"type":"text","text":QUESTION}
        prefix,value=image["image_url"]["url"].split(",",1)
        assert prefix=="data:image/jpeg;base64"
        pic=Image.open(io.BytesIO(base64.b64decode(value)))
        assert pic.size==(480,640) and not pic.getexif()
    finally:v.close()

@pytest.mark.parametrize("model",["302","401","429","error","invalid","truncated"])
def test_redaction_and_no_retry(endpoint,model):
    base,calls=endpoint
    v=ApiModel(ApiConfig(base,model,TEST_KEY))
    try:
        with pytest.raises(ApiError) as failure:list(v.ask(Image.open(io.BytesIO(PHOTO)),QUESTION))
        assert TEST_KEY not in str(failure.value) and len(calls)==1
    finally:v.close()

def test_bailian(monkeypatch):
    from requests import Response,Session
    calls=[]
    def fake_post(self,url,**kw):
        calls.append((url,kw))
        r=Response();r.status_code=200;r._content=b'data: {"choices":[{"delta":{"content":"yes"}}]}\n\ndata: [DONE]\n\n'
        r._content_consumed=True;r.headers["Content-Type"]="text/event-stream";return r
    monkeypatch.setattr(Session,"post",fake_post)
    v=ApiModel(ApiConfig(BAILIAN_BASE,BAILIAN_MODEL,TEST_KEY))
    try:
        assert "".join(v.ask(Image.open(io.BytesIO(PHOTO)),QUESTION))=="yes"
        url,kw=calls[0]
        assert url.endswith("/compatible-mode/v1/chat/completions")
        assert kw["json"]["enable_thinking"] is False and not kw["allow_redirects"]
    finally:v.close()

def test_photo_wire_to_codex(endpoint,tmp_path,monkeypatch):
    base,calls=endpoint
    old=ApiConfig(base,"stream",TEST_KEY)
    with pytest.raises(ValueError):serve(None,tmp_path,api=old)
    config=Codex();v=Vision(api=config)
    requests=[]
    def echo(self,photos,text,times):
        requests.append((len(photos),text))
        yield "黄色"
    monkeypatch.setattr(CodexVision,"ask",echo)
    phone,pc=socket.socketpair();phone.settimeout(5);pc.settimeout(5)
    errors=[]
    def worker():
        try:
            with pc:serve(pc,tmp_path,v.ask,api=config)
        except Exception as e:errors.append(e)
    t=threading.Thread(target=worker,daemon=True);t.start()
    with phone:
        send(phone,K.HELLO,data=b'{"model":"tester","android":"test","sdk":22,"codex":1}')
        assert json.loads(receive(phone)[3])=={"codex":1}
        send(phone,K.BEGIN,1,data=json.dumps(dict(kind="image",length=len(PHOTO),sha256=hashlib.sha256(PHOTO).hexdigest(),
                                                 question=QUESTION,repeat=0)).encode())
        for i in range(0,len(PHOTO),1024):send(phone,K.DATA,1,i//1024,PHOTO[i:i+1024])
        send(phone,K.END,1,(len(PHOTO)+1023)//1024)
        assert receive(phone)==(K.READY,1,0,b"")
        assert receive(phone)==(K.TEXT,1,0,"黄色".encode())
        assert receive(phone)==(K.DONE,1,1,b"")
        send(phone,K.RESULT,1,data=TIMES.pack(1000,2000,3000,4000))
        assert receive(phone)==(K.DONE,1,0,b"")
        send(phone,K.BEGIN,2,data=b'{"kind":"mixed","mode":"paired"}')
        assert receive(phone)[0]==K.ERROR
    t.join(4);v.close()
    assert len(errors)==1 and "批量" in str(errors[0]) and not calls
    assert requests==[(1,QUESTION)]
    for path in tmp_path.iterdir():
        b=path.read_bytes();assert TEST_KEY.encode() not in b and QUESTION.encode() not in b

def test_dialog_never_sends_by_default(endpoint,tmp_path,monkeypatch):
    monkeypatch.setattr("电脑端.模型设置.executable",lambda:"codex")
    from 电脑端.工作台 import Desk,QApplication
    from 电脑端.模型设置 import ModelSettings
    app=QApplication.instance() or QApplication([])
    w=Desk(folder=tmp_path/"联测记录",peers=lambda:("test",[]))
    try:
        assert w.api is None
        d=ModelSettings(w)
        assert d.mode.count()==3 and d.mode.currentIndex()==0 and d.api_fields.isHidden()
        assert d.key.echoMode()==d.key.EchoMode.Password
        d.mode.setCurrentIndex(1);d.apply()
        assert not d.config.allow_batch
        w.set_model(d.config)
        assert w.folder==tmp_path/"在线记录" and w.answer_title.text()=="Codex 回答"
        w.set_model(None)
        assert w.folder==tmp_path/"联测记录" and w.answer_title.text()=="本地回答"
        api=ModelSettings(w);api.mode.setCurrentIndex(2)
        api.base.setText(endpoint[0]);api.model.setText("stream");api.key.setText(TEST_KEY);api.apply()
        w.set_model(api.config)
        assert w.api_config==api.config and w.answer_title.text()=="API 回答"
        w.set_model(None);assert w.api_config==api.config
        assert not endpoint[1]
    finally:w.close()

def test_three_choices_one_connection(tmp_path,endpoint,monkeypatch):
    from 电脑端.识图 import AnswerChoices
    from 电脑端.多帧传输 import GROUP,ITEM
    from 电脑端.实测复核 import images
    monkeypatch.setattr("电脑端.识图.executable",lambda:"codex")
    base,calls=endpoint
    default=Vision()
    def answer(photo,prompt):
        assert len(photo.frames)==10
        yield "本地"
    monkeypatch.setattr(default,"ask",answer)
    monkeypatch.setattr(CodexVision,"ask",lambda self,frames,q,times: iter(["Codex"]))
    choices=AnswerChoices(default,ApiConfig(base,"stream",TEST_KEY))
    for meta,live in [({"route":1},True),({"route":2,"confirm":True},False),({"route":3},True),({},True)]:
        with pytest.raises(ValueError):choices.select(meta,live)
    phone,pc=socket.socketpair();phone.settimeout(10);pc.settimeout(10)
    errors=[]
    def worker():
        try:
            with pc:serve(pc,tmp_path,default.ask,choices=choices)
        except Exception as exc:errors.append(exc)
    t=threading.Thread(target=worker,daemon=True);t.start()
    with phone:
        send(phone,K.HELLO,data=json.dumps(dict(model="test",android="5",sdk=22,series=1,maxFrames=10,routeChoice=1,video=3)).encode())
        reply=receive(phone)[3];offer=json.loads(reply)
        assert offer["routes"]==7 and offer["maxFrames"]==10 and TEST_KEY.encode() not in reply
        group=GROUP.pack(b"NVS1",640,10,0,0,0,1000,11000000)
        group+=b"".join(ITEM.pack(2000000+i*1000000,len(PHOTO))+PHOTO for i in range(10))
        for req,(route,expected) in enumerate([(0,"本地"),(2,"黄色"),(1,"Codex"),(0,"本地")],1):
            meta=dict(kind="image",length=len(group),sha256=hashlib.sha256(group).hexdigest(),
                      question=QUESTION,repeat=0,route=route,confirm=route!=0)
            send(phone,K.BEGIN,req,data=json.dumps(meta).encode())
            for i in range(0,len(group),1024):send(phone,K.DATA,req,i//1024,group[i:i+1024])
            send(phone,K.END,req,(len(group)+1023)//1024)
            assert receive(phone)==(K.READY,req,0,b"")
            chunks=[]
            while True:
                kind,r,seq,chunk=receive(phone)
                assert r==req and seq==len(chunks)
                if kind==K.DONE:break
                assert kind==K.TEXT;chunks.append(chunk)
            assert b"".join(chunks).decode()==expected
            send(phone,K.RESULT,req,data=TIMES.pack(1000,2000,3000,4000))
            assert receive(phone)==(K.DONE,req,0,b"")
    t.join(4);choices.close();default.close()
    assert not errors and not t.is_alive() and len(calls)==1
    content=calls[0][2]["messages"][-1]["content"]
    assert len(content)==11 and all(x["type"]=="image_url" for x in content[:-1])
    assert "-9000" in content[-1]["text"] and QUESTION in content[-1]["text"]
    rows=[json.loads(x) for x in next(tmp_path.glob("*-多帧.jsonl")).read_text("utf8").splitlines()]
    assert [r["回答方式"] for r in rows]==["本地模型","API","Codex","本地模型"]
    assert len(images(rows)[0])==3
    for p in tmp_path.iterdir():
        if p.is_file():assert TEST_KEY.encode() not in p.read_bytes() and QUESTION.encode() not in p.read_bytes()
