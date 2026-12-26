"""覆盖未启动、半途中断、同连接第二次运行和错配素材等情况。"""
import json
from types import SimpleNamespace
import pytest
from 实验.实验计划 import MAIN, EXTRA, ROOT, read, write, fingerprint, validate_assets, schedule, ACTIONS
from 实验.队列分析 import analyze, read_run
from 实验.队列统计 import scheduling, WAIT, FIRST, GAP, questions
from 电脑端 import 实验队列


@pytest.fixture(scope="module")
def assets():
    return validate_assets()


def options(assets,**kwargs):
    return dict(op="start",tier="short",minutes=0,voice=False,role=False,assets=fingerprint(assets))|kwargs


@pytest.fixture
def controller(tmp_path,monkeypatch):
    monkeypatch.setattr(实验队列,"awake",lambda flag:True)
    monkeypatch.setattr(实验队列,"metadata",lambda:{})
    logs=tmp_path/"原始"
    logs.mkdir()
    saved=[]
    queue=实验队列.Queue(SimpleNamespace(batch="本批次",folder=logs),{},lambda *_:None,
        live=False,root=tmp_path/"运行",analyze=saved.append)
    return queue,saved


@pytest.mark.parametrize("tier,count",(("short",696),("standard",1740),("full",1840),("extra",65)))
def test_plans(tier,count,assets):
    extra=tier=="extra"
    rows=schedule(options(assets,tier=tier,role=extra,voice=extra),assets)
    assert sum(ACTIONS[r["模块"]][1] for r in rows)==count
    assert len({r["计划ID"] for r in rows})==len(rows)


def test_changed_input_and_reused_plan(tmp_path,assets):
    rows=read(ROOT/MAIN)
    write(tmp_path/MAIN,rows)
    extra=read(ROOT/EXTRA)
    extra[0]["PCM_SHA256"]="0"*64
    write(tmp_path/EXTRA,extra)
    with pytest.raises(ValueError):schedule(options(assets,voice=True),assets,tmp_path)
    rows[0]["连接批次"]="其他连接"
    write(tmp_path/MAIN,rows)
    with pytest.raises(ValueError):schedule(options(assets),assets,tmp_path)


def test_fail_before_dispatch(controller,assets):
    q,saved=controller
    for opt,setting in ((options(assets),{"tasks":1}),(options(assets),{"defaultRoute":1}),
                        (options(assets)|{"assets":"wrong"},{}),(options(assets,minutes=-1),{})):
        with pytest.raises(ValueError):q.start(opt,0,setting,None,None)
    assert q.dir is None and not saved


def test_budget_blocks_whole_group(controller,assets):
    q,saved=controller
    result=q.start(options(assets,minutes=1),0,{},None,None)
    assert "预算未启动" in result["finish"]
    output=analyze(saved[0],False)
    assert not output.figures and output.total["未启动"]==696 and not output.issues
    assert read(output.out/MAIN)[15]["状态"]=="预算未启动"
    assert read(output.out/MAIN)[16]["状态"]==""
    (q.raw/MAIN).write_text("改动",encoding="utf8")
    with pytest.raises(ValueError,match="原始摘要不符"):read_run(q.dir)


def test_role_unavailable(controller,assets):
    q,saved=controller
    q.start(options(assets,tier="extra",role=True),0,{},None,None)
    output=analyze(saved[0],False)
    assert output.total["未启动"]==11
    assert not output.figures and not output.issues
    assert "无角色资源" in read(output.out/EXTRA)[54]["状态"]


@pytest.mark.parametrize("cancel",[True,False])
def test_disconnect_after_begin(controller,assets,cancel):
    q,saved=controller
    q.start(options(assets),40,{},None,None)
    t=dict(kind="bulk",repeat=1,length=10240)
    with pytest.raises(ValueError,match="请求不连续"):q.begin(43,t)
    with pytest.raises(ValueError,match="测速请求错误"):q.begin(41,t|{"length":20480})
    q.begin(41,t)
    if cancel:q.next({"op":"next","id":"G01-T","cancel":True})
    else:q.finish("连接中断")
    q.finish("不能再次归档")
    assert len(saved)==1
    output=analyze(saved[0],False)
    assert output.total["取消" if cancel else "中断"]==1
    assert output.total["开始后人工介入次数"]==int(cancel)
    assert output.total["未启动"]==695 and not output.figures
    assert output.total["已发起"]==1 and output.total["通过"]==0


def test_prior_rows_are_outside_run(controller,assets):
    q,saved=controller
    rows=[dict(连接批次=q.batch,类别="数据",请求编号=req,轮次=1,载荷字节=10240,收到字节=10240,
               结果="通过",手机收齐确认毫秒=100,含确认有效速率kbps=819.2,手机往返毫秒=4) for req in [1,2]]
    write(q.path(".csv"),rows)
    q.start(options(assets),2,{},None,None)
    for i in range(20):
        size=1024*(10,40,80,160)[(i+i//4)%4]
        q.begin(i+3,dict(kind="bulk",repeat=i//4+1,length=size))
        rows.append(dict(rows[0],请求编号=i+3,轮次=i//4+1,载荷字节=size,收到字节=size,含确认有效速率kbps=size*8/100))
    write(q.path(".csv"),rows)
    assert q.next(dict(op="next",id="G01-T"))["id"]=="G01-S"
    q.finish("连接中断")
    out=analyze(saved[0],False)
    assert [r["请求"] for r in out.records["T"]]==list(range(3,23))
    assert len(read(q.raw/"本批次.csv"))==20
    assert len(read(q.path(".csv")))==22 and out.total["通过"]==20
    assert out.total["未启动"]==676 and out.total["完整套数"]==1


def test_role_zero_uses_original_line_and_excludes_warmup(controller,assets):
    q,saved=controller
    log=q.path("-朗读.jsonl")
    log.write_text('{"请求":0}\n',encoding="utf8")
    item=q.start(options(assets,role=True,tier="extra"),3,{"roleTools":1},None,SimpleNamespace(voice=True))
    for i in range(11):
        q.begin(0,dict(butler=False,voicePrefs=dict(speed=100)))
        row=dict(请求=0,静音检测=True,语速=1,手机已装载=True,音色="测试",音频字节=100,合成毫秒=130,发送至手机装载确认毫秒=40)
        with log.open("a",encoding="utf8") as f:f.write(json.dumps(row)+"\n")
        item=q.next(dict(op="next",id=item["id"]))
    out=analyze(saved[0],False)
    assert not out.issues and out.total["通过"]==11 and out.total["有效数量"]==10
    assert [r["朗读行号"] for r in out.figures["图7补充 音频下行"]]==list(range(3,13))


def test_median_of_pair_differences_and_missing_inputs():
    rows=[]
    for i,(a,d) in enumerate(zip([10,20,30,1000,2000],[15,25,900,2,9]),1):
        for k,v in zip("AD",(a,d)):
            rows.append(dict(计划ID="G01-S",原始文件="记录",设定KiB=120,设定秒=1,策略=k,重复=i,图像摘要="图",音频摘要="音",
                松手前已写图字节=0,图片字节=1,图片在途峰值=1,套完整=True,采集间隔P95毫秒=20,语音排队复算=1,接收最大间隔毫秒=33,
                **{WAIT:v,FIRST:5,GAP:22}))
    def main():
        return next(r for r in scheduling(rows)[2] if r["对照"]=="D−A")
    assert main()[WAIT]==5
    rows[-1]["图像摘要"]="别图"
    assert main()[WAIT]=="" and main()["缺对数"]==1


def test_paired_by_question_even_when_answer_wrong():
    rows=[dict(计划ID="P01",样本="q01_q01",请求=i,策略=k,图像摘要="图",音频摘要="音",原始文件="混合",
               回放回答="错误",松手至确认毫秒=t,松手至首字毫秒=t+40,松手至全文毫秒=t+50)
          for i,k,t in ((1,"D",20),(2,"A",80))]
    detail,summary=questions(rows,{"01":{"参考答案":"5"}})
    assert detail[0][WAIT]==-60 and summary[0]["首字更快"]==1 and summary[0]["D答对"]==0
    assert detail[0]["D确认后至首字毫秒"]==40


def test_sealed_copies_excluded(tmp_path):
    from 实验.核对结果 import record_files
    original=tmp_path/"记录-混合.csv"
    original.touch()
    for d in (tmp_path/"队列回环"/"2026"/"raw",tmp_path/"其他实验"/"raw"):
        d.mkdir(parents=True)
        (d/original.name).touch()
    assert list(record_files(tmp_path,"*-混合.csv"))==[original]


def test_audit_opens_latest_experiment(monkeypatch,tmp_path):
    from 电脑端 import 数据审计
    opened=[]
    monkeypatch.setattr(数据审计.os,"startfile",opened.append,raising=False)
    monkeypatch.setattr(实验队列,"output_root",lambda live:tmp_path)
    for name in ("20261201-120000-000001","20261202-110000-000002"):
        d=tmp_path/name
        d.mkdir()
        (d/"检查点.json").touch()
    数据审计.Audit.queue_results(None)
    page=d/"实验摘要.html"
    page.touch()
    数据审计.Audit.queue_results(None)
    assert opened==[str(d),str(page)]
