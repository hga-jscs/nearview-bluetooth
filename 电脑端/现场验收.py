"""独立的本地问答验收入口。重用工作台的 RFCOMM 连接与推理路径。"""
import argparse
from datetime import datetime
import sys
import threading

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QSizePolicy
from .工作台 import Desk, ROOT, badge, button, label, stack, INK, MUTED, GREEN
from .现场记录 import Trial
from .离线检查 import LocalOnly, NetworkCheck


class Target(QDialog):
    def __init__(self, desk):
        super().__init__(desk)
        self.setWindowTitle("近景助手  ·  现场验收")
        self.resize(800, 602)
        self.setMinimumSize(540, 420)
        self.setStyleSheet("QDialog {background:#F2F5FB;}")
        outer = stack(self, True, 12, (20, 14, 20, 16))
        top = stack()
        outer.addLayout(top)
        top.addWidget(label("现场验收", 21, INK, True))
        self.state = label("")
        top.addWidget(self.state)
        top.addStretch()
        top.addWidget(label("仅本地推理", 13, GREEN, True))
        top.addWidget(button("数据审计", desk.audit, "light"))
        self.digit = QLabel()
        self.digit.setAlignment(Qt.AlignCenter)
        self.digit.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        outer.addWidget(self.digit, 1)
        self.hint = label("", 16, INK, True)
        self.hint.setAlignment(Qt.AlignCenter)
        self.hint.setWordWrap(True)
        outer.addWidget(self.hint)
        self.status = label("", 13, MUTED)
        self.status.setAlignment(Qt.AlignCenter)
        self.status.setWordWrap(True)
        outer.addWidget(self.status)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.draw()

    def draw(self):
        big = len(self.digit.text()) == 1
        family = "Arial" if big else "Microsoft YaHei UI"
        size = max(12, int(min(self.digit.height()*.90, self.digit.width()*1.1))) if big else 34
        self.digit.setStyleSheet("color:#101720;background:#FAFAF6;border-radius:18px;"
                                 f"font-family:'{family}';font-size:{size}px;font-weight:bold;")

    def update_card(self, trial, message=""):
        if trial.index == 4:
            hits = sum(r["判定"]=="答对" for r in trial.rows)
            tag, text, hint = "已结束", "问答完成", f"共答对 {hits} 次，查看数据审计核对每轮结果"
        elif not trial.connected:
            tag, text, hint = "等待连接", "等待手机", "手机上点「等待电脑连接」，请保持应用在前台"
        elif not trial.active:
            tag, text, hint = "等待重连", "请重新连接", "在手机点「断开」，再点「等待电脑连接」"
        else:
            tag = ("第一张", "第二张", "第三张", "重连验证")[trial.index]
            text = trial.targets[trial.index]
            hint = "对准数字，直接点「拍照提问」即可。也可按住说话问「这是什么数字？」"
        badge(self.state, tag, "ok" if trial.active or trial.index==4 else "wait")
        self.digit.setText(text)
        self.draw()
        self.hint.setText(hint)
        self.status.setText(message or "回答返回后自动换卡    ·    请只拍中间区域，等相机对焦")


class FieldDesk(Desk):
    def __init__(self, folder, **kwargs):
        super().__init__(folder=folder, **kwargs)
        self.main_folder = folder.parent
        self.settings.hide()
        self.refine.setChecked(self.refine.isEnabled())
        self.refine.setToolTip('现场验收优先使用本地精听，仅影响按住说话。' if self.refine.isEnabled() else self.refine.toolTip())
        self.trial = Trial(folder)
        self.target = Target(self)
        self.target.update_card(self.trial)

    def set_model(self, config):
        if config is not None:
            raise ValueError("现场验收仅允许本地模型")

    def cards(self):
        self.target.showNormal()
        self.target.raise_()

    def stop(self, why):
        self.trial.disconnect()
        super().stop(why)
        self.running = ""
        if not self.closed:
            self.target.update_card(self.trial, why)

    def event_inbox(self, ticket, name, data):
        if self.closed or ticket not in (-1, self.token):
            return
        was_connected = self.trial.connected
        super().event_inbox(ticket, name, data)
        if name == "offline":
            # 保留设备选择，用户只需在同一部手机上重新监听。
            if was_connected and self.trial.index < 4:
                old = self.token
                QTimer.singleShot(1400, lambda: self.link(300) if not self.closed and self.token==old else None)
        elif name == "device":
            self.trial.connect()
            self.target.update_card(self.trial, "已连接    ·    确认手机画面中只有一个数字")
            self.cards()
        elif name == "oops":
            self.target.update_card(self.trial, "模型预热未完成，请检查工作台")
        elif name in ("photo","mixed_start","text","result","mixed") and self.target.isVisible():
            row = self.trial.receive(name, data)
            if row:
                status = "上次"+row["判定"] if row["结果"]=="通过" else row["结果"]+"，请重试当前卡片"
                self.target.update_card(self.trial, status+"    ·    现场问答内容不写入记录")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--connect")
    parser.add_argument("--seconds", type=int, default=600)
    args = parser.parse_args()
    guard = LocalOnly().start()
    app = QApplication([sys.argv[0]])
    app.setStyle("Fusion")
    folder = ROOT/"联测记录"/("现场验收-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    folder.mkdir(parents=True)
    print(folder, flush=True)
    audit = NetworkCheck(guard, folder)
    thread = threading.Thread(target=audit.run, daemon=True)
    thread.start()
    desk = FieldDesk(folder)
    desk.showNormal()
    QTimer.singleShot(50, desk.prepare)
    if args.connect:
        QTimer.singleShot(100, lambda: desk.connect_named(args.connect, args.seconds))
        QTimer.singleShot(250, desk.cards)
    else:
        desk.note("选择配对手机并点击「连接手机」，连接后将自动显示数字卡。")
    try:
        sys.exit(app.exec())
    finally:
        audit.done.set()
        thread.join(2)


if __name__ == "__main__":
    main()
