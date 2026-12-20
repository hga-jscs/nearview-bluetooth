from pathlib import Path
import json,queue,shutil,socket,subprocess,struct
import numpy as np
import pytest
from 电脑端 import 混合传输, 在线问答
from 电脑端.时钟同步 import fit
from 电脑端.传输 import serve
from 电脑端.能耗 import calculate,pairs
from 电脑端.多帧传输 import restore_group,GROUP,ITEM
from 实验.环境噪声 import mix
from .test_transport import ROOT

def test_clock_signed_offset():
    samples=[(100,310,320,145)]*8+[(105,317,320,132)]
    d=fit(samples)
    assert d["独立复核相容"] and d["电脑减手机微秒"]==192 and d["半宽微秒"]==18
    assert not fit(samples[:-1]+[(105,600,610,140)])["独立复核相容"]
    with pytest.raises(ValueError):fit(samples[:-1]+[(105,600,700,140)])
    assert fit([(500,20,30,530)]*9)["电脑减手机微秒"]==-490

def test_meter_integral():
    samples=[[i*500000,-200000-(i%2)*100000,4000,0,3,-1,-1,0] for i in range(21)]
    r=calculate(samples)
    assert r["平均瓦"]==1 and r["能耗焦耳"]==10
    b=dict(r,run=123,pair=1,load=False)
    g=dict(b,load=True,count=5,平均瓦=1.5)
    assert pairs([g,b])[0]["每次增量焦耳"]==1
    assert pairs([g])[0]["状态"]=="未完成"
    samples[1][3]=1
    assert "平均瓦" not in calculate(samples)
    for s in samples:s[1]=-1;s[3]=0
    assert "平均瓦" not in calculate(samples)

def test_mixed_level():
    rng=np.random.default_rng(12)
    x=rng.integers(-3000,3000,16000,dtype="<i2")
    for db in [0,10,20]:
        pcm,gain=mix(x.tobytes(),rng.normal(size=len(x)),db)
        assert gain==1
        noise=np.frombuffer(pcm,"<i2").astype(float)-x
        assert abs(20*np.log10(np.linalg.norm(x.astype(float))/np.linalg.norm(noise))-db)<.02

def test_bad_series():
    for bad in (b"",b"NVS1",GROUP.pack(b"NVS1",960,6,0,0,0,500,30),
                GROUP.pack(b"NVS1",960,3,2,0,0,500,30)+ITEM.pack(50,7)+b"1234567"):
        with pytest.raises(ValueError):restore_group(bad)

def test_online_restricted(monkeypatch):
    monkeypatch.setattr(在线问答,"executable",lambda:"codex")
    args=在线问答.arguments(["frame1","frame2"])
    assert args.count("--image")==2 and "read-only" in args and "--ephemeral" in args
    msg={"type":"item.completed","item":{"type":"agent_message","text":"蓝色"}}
    assert 在线问答.read_result(json.dumps(msg).encode())=="蓝色"
    with pytest.raises(在线问答.OnlineError):在线问答.read_result(b'{"item":{"type":"command_execution"}}')

def test_desktop_codex(tmp_path,monkeypatch):
    # 从快捷方式启动时，PATH 中可能没有 Codex，也没有权限列出 WindowsApps。
    roots=[tmp_path/"商店应用 1",tmp_path/"商店应用 2"]
    binaries=[root/"app/resources/codex.exe" for root in roots]
    for binary in binaries:
        binary.parent.mkdir(parents=True)
        binary.touch()
    calls=[]
    def lookup(args,**kwargs):
        assert "Get-AppxPackage -Name OpenAI.Codex" in args[-1]
        root=roots[len(calls)]
        calls.append(args)
        return subprocess.CompletedProcess(args,0,(str(root)+"\r\n").encode("utf-8-sig"))
    monkeypatch.setattr(在线问答,"_app_cli",None)
    monkeypatch.setattr(在线问答.subprocess,"run",lookup)
    monkeypatch.setattr(在线问答.shutil,"which",lambda name:None)
    if 在线问答.os.name=="nt":
        from 电脑端.识图 import AnswerChoices,Vision
        assert AnswerChoices(Vision()).offer()=={"routes":3,"defaultRoute":0}
        assert 在线问答.executable()==str(binaries[0])
    assert 在线问答._windows_codex()==binaries[0]
    assert len(calls)==1
    binaries[0].unlink()
    assert 在线问答._windows_codex()==binaries[1]

def test_desktop_codex_timeout(monkeypatch):
    def timeout(args,**kwargs):
        raise subprocess.TimeoutExpired(args,kwargs["timeout"])
    monkeypatch.setattr(在线问答,"_app_cli",None)
    monkeypatch.setattr(在线问答.subprocess,"run",timeout)
    assert 在线问答._windows_codex() is None

def run_series(tmp_path,monkeypatch,vision=None,config=None):
    class Speech:
        def __init__(self,partial):self.q=queue.Queue()
        def finish(self):return "中心是什么颜色"
    monkeypatch.setattr(混合传输,"Speech",Speech)
    src=ROOT/"手机端/app/src/main/java/campus/companion"
    files=[*(src/(x+".java") for x in ("Link","Mixed","FrameEncoder","FrameSeries","CompressionTrial")),
           ROOT/"测试/CompressionCheck.java",ROOT/"测试/SeriesCheck.java"]
    subprocess.run(["javac","-encoding","UTF-8","-d",tmp_path,*files],check=True,timeout=90)
    def ask(p,q):
        assert len(p.frames) in (3,5,10) and p.times==sorted(p.times)
        assert all(im.width*4==im.height*3 for im in p.frames)
        if vision:yield from vision.ask(p,q)
        else:yield "蓝色"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0));sock.listen();sock.settimeout(10)
        args=["java","-Dfile.encoding=UTF-8","-cp",tmp_path,"campus.companion.SeriesCheck",str(sock.getsockname()[1])]
        if config:args.append("once")
        with subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as child:
            try:
                conn,_=sock.accept()
                with conn:
                    conn.settimeout(110);conn.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
                    serve(conn,tmp_path,ask,api=config)
                out,err=child.communicate(timeout=10)
                assert child.returncode==0,err
                try:print(out.decode("utf8"))
                except UnicodeDecodeError:print(out.decode("gb18030"))
            finally:
                if child.poll() is None:child.terminate()
    rows=[json.loads(x) for x in next(tmp_path.glob("*-多帧.jsonl")).read_text("utf8").splitlines()]
    assert len(rows)==(1 if config else 12)
    assert all(sum(r["各帧字节"])+GROUP.size+r["帧数"]*ITEM.size==r["总字节"] for r in rows)
    for item in rows:
        if item["模式"]=="拍照":
            assert item["编码毫秒"]<=item["准备毫秒"]
            assert abs(item["含准备首字毫秒"]-item["首字毫秒"]-item["准备毫秒"])<0.002
    if not config:
        assert sum(r["模式"]=="语音" for r in rows)==2
        assert [r["帧数"] for r in rows]==[3]*10+[5,10]
        assert rows[-1]["采集微秒"][-1]-rows[-1]["采集微秒"][0]==9000000
        assert all(r["帧型"][1]=="复用" for r in rows if r["压缩"]!="整图 JPEG")
        assert len(next(tmp_path.glob("*-对时.jsonl")).read_text("utf8").splitlines())==4

@pytest.mark.skipif(not shutil.which("javac"),reason="需要 JDK")
def test_group_end_to_end(tmp_path,monkeypatch):
    run_series(tmp_path,monkeypatch)

def test_drift_and_no_extrapolation():
    from 电脑端.时钟同步 import calibrated,interpolate,Clock
    from 电脑端.实测复核 import clocks
    rows=[]
    for i in range(3):
        t=1_000_000+i*60_000_000;offset=1000-20*i
        rows.append(dict(fit([[t,t+offset+10,t+offset+12,t+22]]*9),轮次=i+1))
    summary,detail=clocks(rows)
    assert summary[0]["离线插值残差中位微秒"]==0
    assert detail[1]["前次偏移残差微秒"]==20
    assert calibrated(rows,[31_000_011])==[31_001_001]
    assert not calibrated(rows,[0,50_000_000])
    c=Clock();c.latest=rows[0];c.round=1
    assert not c.convert([80_000_000])
    rows[1]["独立复核相容"]=False
    assert not calibrated(rows,[31_000_011])
    with pytest.raises(ValueError):clocks(rows)

def test_slow_android_sensor():
    # 最初值承接上一段。不能用每秒轮询次数冒充独立电流读数。
    raw=[[i*500_000,50_000 if i<76 else 600_000 if i<170 else 800_000,4000,0,4,-1,-1,0,-1,-1] for i in range(201)]
    assert "平均瓦" not in calculate(raw[:120])
    r=calculate(raw)
    assert r["平均瓦"]==2.8 and r["电流更新次数"]==2 and "低频" in r["来源"]
    for i,s in enumerate(raw):s[9]=-500_000-100_000*(i%2)
    assert calculate(raw)["平均瓦"]==2.2 and "电量计节点" in calculate(raw)["来源"]
    raw[-1][3]=2
    assert "平均瓦" not in calculate(raw)

def test_paired_order_and_size():
    from 实验.实测报告 import matched
    from 电脑端.实测复核 import images
    from 电脑端.画面重建 import METHODS
    entries=[dict(请求=i+1,压缩=m,标记="对照",采集微秒=[100,200],选择时刻微秒=201,帧数=2,
            各帧字节=[50,50-i*15],总字节=144-i*15,帧型=["整图","整图"],模式="拍照",长边=640,
            处理="原图",收齐毫秒=15,首字毫秒=40-i,全文毫秒=50,计划间隔毫秒=500) for i,m in enumerate(METHODS)]
    assert matched(entries)[1]["首字毫秒差"]==-2
    assert images(entries)[0][1]["节省%"]==10.42
    with pytest.raises(ValueError):matched(entries[:-1])
    entries[-1]["采集微秒"]=[100,201]
    with pytest.raises(ValueError):matched(entries)
    entries[-1]["总字节"]+=1
    with pytest.raises(ValueError):images(entries)

def test_reading_and_keywords():
    from 电脑端.自然朗读 import spoken
    from 实验.关键词复核 import terms
    from 实验.关键帧对照 import coverage
    assert spoken("7")=="数字七。"
    assert spoken("编号是 0826。")=="编号为零八二六。"
    assert spoken("还剩 80%")=="还剩 百分之八十。"
    assert "黄色" in terms("黄色长方形位于上、中、下哪个位置？")
    assert coverage(4,500,500)==100 and coverage(3,500,500)==67.2

def test_online_has_no_legacy_fallback(monkeypatch):
    from 电脑端.识图 import Vision
    with pytest.raises(ValueError):Vision(api=object())
    with pytest.raises(ValueError):serve(None,Path("."),api=object())
    with pytest.raises(在线问答.OnlineError):在线问答.read_result(b'{"type":"turn.failed"}')

def test_optional_online_failure_does_not_reveal_content(monkeypatch):
    from PIL import Image
    monkeypatch.setattr(在线问答,"executable",lambda:"codex")
    monkeypatch.setenv("OPENAI_API_KEY","local-only-placeholder")
    used=[]
    def run_without_network(args,**kwargs):
        assert "OPENAI_API_KEY" not in kwargs["env"] and args.count("--image")==2
        used.append(Path(kwargs["cwd"]))
        assert len(list(used[0].glob("frame*.png")))==2
        return subprocess.CompletedProcess(args,1,b"",b"private error message")
    monkeypatch.setattr(在线问答.subprocess,"run",run_without_network)
    with pytest.raises(在线问答.OnlineError) as e:
        list(在线问答.CodexVision().ask([Image.new("RGB",(32,32))]*2,"private question",[10,12]))
    assert "private" not in str(e.value) and not used[0].exists()

def test_frame_labels_preserve_sequence(monkeypatch):
    from 电脑端 import 模型
    import threading
    seen=[]
    class Response:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def raise_for_status(self):pass
        def iter_lines(self,**opts):yield 'data: {"choices":[{"delta":{"content":"蓝"}}]}'
    class Mock:
        def post(self,url,**kw):
            seen.append(kw["json"]["messages"][-1]["content"])
            return Response()
    monkeypatch.setattr(模型,"data_url",lambda frame:frame)
    obj=模型.LocalModel.__new__(模型.LocalModel)
    obj.url="http://127.0.0.1";obj.lock=threading.Lock();obj.http=Mock()
    assert "".join(obj.ask(["a","b","c"],"颜色"))=="蓝"
    assert [s["image_url"]["url"] for s in seen[-1] if s["type"]=="image_url"]==["a","b","c"]
    assert seen[0][0]["text"]=="画面 1（第一帧）" and seen[0][4]["text"]=="画面 3（最后一帧）"
    list(obj.ask(["x"],"颜色"))
    assert len(seen[1])==2 and seen[1][1]["text"]=="颜色"

def test_meter_wire_keeps_all_ten_columns(tmp_path):
    from types import SimpleNamespace
    from 电脑端.能耗 import receive_meter
    from 电脑端.实测复核 import data
    meter=SimpleNamespace(folder=tmp_path,batch="test")
    raw=[[500000*i,-400000-(i%2)*100000,4000,0,4,-1,-1,0,-1,-1] for i in range(30)]
    header=dict(run=1,pair=2,first=8,count=81,start=123,offset=0,total=len(raw),load=True,data=raw[:24])
    assert receive_meter(meter,header,88) is None
    with pytest.raises(ValueError):receive_meter(meter,dict(header,offset=23,data=raw[24:]),88)
    decision=receive_meter(meter,dict(header,offset=24,data=raw[24:]),88)
    assert decision["平均瓦"]==1.8 and data(tmp_path/"test-能耗.jsonl")[0]["原始"]==raw

def test_meter_no_refresh_not_zero_energy():
    raw=[[500000*i,-420000,4000,0,4,-1,-1,0,-1,-1] for i in range(50)]
    assert calculate(raw)["状态"]=="无可靠电池读数"
    for i in range(25,50):raw[i][1]=-450000
    assert "平均瓦" not in calculate(raw)
