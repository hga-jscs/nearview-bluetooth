import os
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from 电脑端.蓝牙 import Peer
from 电脑端.工作台 import QApplication,Desk
from 电脑端.视觉结果 import Review,WIDTHS,SOURCE,BluetoothComparison,load

def test_explorer():
    a=QApplication.instance() or QApplication([])
    w=Review()
    try:
        for name,count in zip(["全部","颜色位置","编号文字","计数"],[50,20,20,10]):
            w.select(name)
            assert len(w.filtered)==count
            for i in range(count):
                w.picker.setCurrentIndex(i)
                assert all(w.panels[s][0].frame.height()==int(s) for s in WIDTHS)
                assert w.expected.text().endswith(w.filtered[i]["参考答案"])
        w.select("全部");w.step(1);assert w.picker.currentIndex()==1
    finally:w.close()

def test_only_verified_bluetooth_in_view(tmp_path):
    a=QApplication.instance() or QApplication([])
    w=BluetoothComparison()
    try:
        cases=load("题库.csv")
        assert not w.refresh(cases,tmp_path)
        assert not w.refresh(cases,SOURCE.parent/"本机检查")
        # 保持与验收前的全新环境兼容。有完整数据时检查全部 50 张卡。
        verified=list((SOURCE.parent/"联测记录").rglob("*-配对汇总.csv"))
        if verified:
            assert w.refresh(cases)
            assert len(w.rows)==50
            for q in cases:
                n=q["编号"]
                w.change(n,cases)
                for tag in "AD":
                    _,asr,verdict,answer,times=w.group[tag]
                    row=w.rows[n]
                    assert row[tag+"判定"] in verdict.text()
                    assert asr.text()==(row[tag+"回放识别"] or "无有效识别")
                    assert answer.text()==(row[tag+"回放回答"] or "未回答")
                    assert not w.picture.frame.isNull()
                    assert w.picture.frame.height()==640
                    for key,display in times.items():
                        t=row[tag+"松手至"+key+"毫秒"]
                        assert display.text()==(f"{float(t):,.1f} ms" if t else "—")
    finally:w.close()

def test_events_and_retired_connection(tmp_path):
    a=QApplication.instance() or QApplication([])
    w=Desk(folder=tmp_path,peers=lambda:("模拟电脑",[Peer("模拟终端",1,True)]))
    try:
        w.event_inbox(0,"device",{"model":"模拟终端","android":"5.1.1"})
        w.event_inbox(0,"mixed_start",{"mode":"voice","policy":"D"})
        w.event_inbox(0,"partial","颜色")
        data=(SOURCE/"640"/"01.jpg").read_bytes()
        w.event_inbox(0,"photo",(data,"什么颜色"))
        w.event_inbox(0,"text","青");w.event_inbox(0,"text","色")
        assert w.answer.toPlainText()=="青色"
        w.event_inbox(0,"mixed",{"请求":1,"模式":"voice","策略":"D","结果":"通过","图片字节":len(data),
            "音频字节":640,"松手至确认毫秒":3,"松手至首字毫秒":410})
        assert w.numbers[1][1].text()=="410.0 ms"
        assert w.question.toPlainText()=="什么颜色" and not w.viewer.frame.isNull()
        w.stop("退出")
        w.event_inbox(0,"text","上一轮")
        assert not w.answer.toPlainText() and not w.question.toPlainText() and w.viewer.frame.isNull()
        assert not list(tmp_path.iterdir())
    finally:w.close()


def test_task_disconnect_after_worker_closed(tmp_path):
    a=QApplication.instance() or QApplication([])
    w=Desk(folder=tmp_path,peers=lambda:("模拟电脑",[Peer("模拟终端",1,True)]))
    try:
        w.event_inbox(0,"mixed_start",{"mode":"voice","policy":"D"})
        w.event_inbox(0,"mixed",{"请求":1,"模式":"voice","策略":"D","结果":"中断","语音入口":"task"})
        assert w.dialogue is None
        w.event_inbox(0,"offline","断开连接")
        assert "结果未知" in w.status.toolTip() and "不会自动重发" in w.status.toolTip()
        w.event_inbox(0,"text","来自上一轮的迟到回答")
        assert not w.answer.toPlainText()
        w.stop("普通断开")
        assert w.status.toolTip()=="普通断开"
    finally:w.close()


def test_phone_result_closes_desktop_question():
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QDialog, QLineEdit
    from 电脑端.交互设置 import decide
    from 电脑端.任务会话 import Decision
    from 电脑端.手机追问 import PhoneForm
    from 电脑端.传输 import Kind
    from 电脑端.语音交互 import public_progress

    app=QApplication.instance() or QApplication([])
    decision=Decision("Codex 追问","",[{"id":"field","question":"需要哪一版？"}])
    form=PhoneForm(lambda *_:None,False)
    assert form.open(decision,public_progress)
    observed=[]
    def phone_reply():
        dialog=app.activeModalWidget()
        if isinstance(dialog,QDialog):
            observed.append(dialog.windowTitle())
            dialog.findChild(QLineEdit).setText("电脑尚未提交的草稿")
        form.receive(Kind.FORM_ANSWER,form.token,'["手机已确认"]'.encode())

    def timeout():
        observed.append("超时")
        if app.activeModalWidget():app.activeModalWidget().reject()

    guard=QTimer()
    guard.setSingleShot(True)
    guard.timeout.connect(timeout)
    guard.start(3000)
    QTimer.singleShot(40,phone_reply)
    try:
        decide(None,decision)
        assert observed==["Codex 追问"]
        assert decision.value=={"field":{"answers":["手机已确认"]}}
        assert app.activeModalWidget() is None
    finally:guard.stop()
