import csv
import json
import socket
import sys
from types import SimpleNamespace
import pytest

from 电脑端 import 语音, 精听
from 电脑端.离线检查 import LocalOnly
from 电脑端.现场记录 import Trial, summarize, verify, verdict
from 实验.语音对照 import normalize, distance, summary


def test_network_scope():
    guard = LocalOnly()
    ip = SimpleNamespace(family=socket.AF_INET)
    guard("socket.connect", (ip, ("127.0.0.1", 3210)))
    guard("socket.getaddrinfo", ("::1", 80, 0, 0, 0))
    if hasattr(socket, "AF_BLUETOOTH"):
        guard("socket.connect", (SimpleNamespace(family=socket.AF_BLUETOOTH), ("paired", 2)))
    for event, args in [("socket.bind", (ip, ("0.0.0.0", 1001))),
                        ("socket.connect", (ip, ("192.0.2.1", 443))),
                        ("socket.sendto", (ip, ("2001:db8::1", 53))),
                        ("socket.getaddrinfo", ("example.org", 443, 0, 0, 0)),
                        ("socket.gethostbyname", ("example.org",))]:
        with pytest.raises(PermissionError):
            guard(event, args)
    assert guard.blocked == 5 and guard.connections == 1


@pytest.mark.parametrize("enhanced,revised,engine,expected", [
    (False, "复核", "Vosk", "原文"),
    (True, "复核", "SenseVoice", "复核"),
    (True, "", "Vosk（精听回退）", "原文"),
    (True, "。", "Vosk（精听回退）", "原文"),
    (True, None, "Vosk（精听回退）", "原文"),
])
def test_speech(monkeypatch, enhanced, revised, engine, expected):
    raw = bytes(640)
    class Decoder:
        def AcceptWaveform(self, data):
            return False
        def PartialResult(self):
            return json.dumps({"partial":"初稿"})
        def FinalResult(self):
            return json.dumps({"text":"原 文"})
    monkeypatch.setattr(语音, "warm_speech", lambda:None)
    monkeypatch.setitem(sys.modules, "vosk", SimpleNamespace(KaldiRecognizer=lambda *args:Decoder()))
    calls = []
    def recognize(data):
        calls.append(bytes(data))
        if revised is None:
            raise RuntimeError("不可用")
        return revised
    monkeypatch.setattr(精听, "transcribe", recognize)
    partial = []
    s = 语音.Speech(partial.append, enhanced=enhanced)
    for _ in range(12):
        s.q.put(raw)
    s.q.put(None)
    assert s.finish() == expected
    assert s.engine == engine and partial == ["初稿"]
    assert calls == ([raw*12] if enhanced else [])
    assert (s.refine_ms != "") == enhanced


def photo(t, batch, req, reply):
    t.receive("photo", (b"private", "不落盘的提问"))
    t.receive("text", reply)
    return t.receive("result", {"连接批次":batch, "请求编号":req, "类别":"照片", "结果":"通过",
                              "手机首字毫秒":123, "手机全文毫秒":150, "收到字节":4102})


def test_field_reconnect_and_privacy(tmp_path):
    folder = tmp_path/"联测记录"/"现场验收-20261220"
    folder.mkdir(parents=True)
    t = Trial(folder)
    t.targets = list("2039")
    t.connect()
    t.receive("mixed_start", {"mode":"paired"})
    t.receive("text", "固定回放")
    t.receive("mixed", {"模式":"paired"})
    assert not t.rows
    t.receive("mixed", {"模式":"voice", "批次":"甲","请求":1,"结果":"取消"})
    assert t.index == 0
    assert photo(t, "甲", 2, "二。")["判定"] == "答对"
    t.receive("mixed_start", {"mode":"voice"})
    t.receive("text","0")
    t.receive("mixed", {"模式":"voice","批次":"甲","请求":3,"结果":"通过","图片字节":4096,
                         "音频字节":640,"松手至首字毫秒":912,"松手至全文毫秒":950,"语音识别":"SenseVoice"})
    assert photo(t, "甲", 4, "其他回答")["判定"] == "未命中"
    assert not t.active and not verify(t.rows)
    assert photo(t, "甲", 5, "9") is None
    t.disconnect()
    t.connect()
    photo(t, "乙", 1, "9")
    assert len(t.rows) == 5 and verify(t.rows)
    assert not t.active
    groups = summarize(t.rows)
    assert [r["首字中位毫秒"] for r in groups] == [912,123]
    content = t.path.read_text("utf-8-sig")
    for private in ["初稿","固定回放","private","其他回答","不落盘的提问"]:
        assert private not in content
    assert verify(list(csv.DictReader(content.splitlines())))
    for error in [{"帧型":"复用"}, {"批次":"甲"}, {"首字毫秒":190}, {"卡片":3}]:
        with pytest.raises(ValueError):
            verify(t.rows[:-1] + [t.rows[-1] | error])
    from 电脑端.数据审计 import collect_batches
    batch = collect_batches(tmp_path)[0]
    assert batch.kind == "现场" and batch.state == "需检查"  # 缺少独立的传输原表


def test_interrupted_session(tmp_path):
    t = Trial(tmp_path)
    t.targets = list("2019")
    t.connect()
    photo(t, "一", 1, "2")
    t.receive("text","过期回答")
    t.disconnect()
    t.connect()
    assert t.index == 0 and t.answer == ""
    for i, digit in enumerate("201", 1):
        photo(t, "二", i, digit)
    t.disconnect()
    t.connect()
    photo(t, "三", 1, "9")
    assert verify(t.rows)
    assert verdict("9 或 7","9") == "未命中"


def test_distinct_recordings():
    assert normalize(" 我 是，谁？") == "我是谁"
    assert distance("物资", "物质") == 1
    assert distance("", "文字") == 2
    row = {"问题":"语音？", "Vosk":"雨音", "SenseVoice":"语音", "精听毫秒":250,
           "类别":"颜色位置", "Vosk判定":"看不清", "SenseVoice判定":"答对"}
    old, new = summary([row, row], {"clip":row})
    assert old["不同录音"]==1 and old["字错率百分比"]==50
    assert new["逐字一致"]==1 and new["提问一致"]==new["题数"]==2


def test_audit_matches_original(tmp_path):
    from 电脑端.现场记录 import check_logs
    from 电脑端.混合传输 import save_csv
    t = Trial(tmp_path)
    t.connect()
    batch = "20260101-110000-000001"
    row = photo(t, batch, 1, "5")
    save_csv(tmp_path/(batch+".csv"), {"类别":"照片","连接批次":batch,"请求编号":1,
             "收到字节":4102,"手机首字毫秒":123,"手机全文毫秒":150,"结果":"通过"})
    check_logs(tmp_path, [row])
    for error in ({"首字毫秒":128}, {"图像字节":4500}, {"批次":"../old"}):
        with pytest.raises(ValueError):
            check_logs(tmp_path, [row | error])


def test_sample_review_and_changed_grade(tmp_path):
    from 实验.语音对照 import verify as rescore
    from 实验.核对结果 import ROOT, read
    from 实验.视觉测试 import dump
    import shutil
    folder = tmp_path/"样例"
    shutil.copytree(ROOT/"开发说明/语音对照", folder)
    labels = {r["编号"]:r for r in read(ROOT/"视觉测试/题库.csv")}
    assets = {r["文件"]:r for r in read(ROOT/"实验/回放清单.csv")}
    table, rows = rescore(folder, labels, assets)
    assert [r["答对"] for r in table] == [20,26]
    rows[0]["Vosk判定"] = "已修改"
    dump(folder/"语音逐题.csv", rows)
    with pytest.raises(ValueError):
        rescore(folder, labels, assets)


def test_field_window(tmp_path):
    from 电脑端.现场验收 import FieldDesk, QApplication, Qt
    from 电脑端.蓝牙 import Peer
    app = QApplication.instance() or QApplication([])
    desk = FieldDesk(tmp_path,peers=lambda:("电脑",[Peer("手机",1,True)]))
    desk.target.setAttribute(Qt.WA_DontShowOnScreen,True)
    try:
        assert desk.settings.isHidden() and desk.api is None
        with pytest.raises(ValueError):
            desk.set_model(object())
        desk.event_inbox(0,"device",{"model":"手机","android":"5.1"})
        app.processEvents()
        assert desk.target.digit.text() == desk.trial.targets[0]
        assert desk.target.digit.font().pixelSize() >= 150
        desk.stop("已结束")
        desk.event_inbox(0,"text","过期")
        assert not desk.trial.connected and not desk.trial.answer
    finally:
        desk.close()
