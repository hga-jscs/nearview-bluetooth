"""工作台独有的任务范围、音色选择和逐次原生审批。"""

from pathlib import Path
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QComboBox,
    QDoubleSpinBox,
    QCheckBox,
    QPushButton,
    QPlainTextEdit,
    QFileDialog,
    QLineEdit,
    QFormLayout,
    QDialogButtonBox,
    QScrollArea,
    QWidget,
)
from .任务会话 import TaskOptions
from .语音交互 import Options
from .角色朗读 import ROLES, available


def hint(text):
    w = QLabel(text)
    w.setWordWrap(True)
    w.setTextFormat(Qt.PlainText)
    w.setStyleSheet("color:#526581;font-size:13px;")
    return w


class Preferences(QDialog):
    def __init__(self, parent, current, connected):
        super().__init__(parent)
        self.setWindowTitle("语音与任务")
        self.setMinimumWidth(526)
        self.options = current
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 20, 24, 18)
        box.setSpacing(11)
        self.tasks = QCheckBox("在已选手机上启用 Codex 任务")
        cfg = current.tasks
        self.tasks.setChecked(cfg is not None)
        box.addWidget(self.tasks)
        box.addWidget(
            hint(
                "电脑本地转写，文字和主动附加的画面发给 Codex。连续对话仅限本次连接。原生审批需要你在电脑上作出决定。"
            )
        )
        row = QHBoxLayout()
        box.addLayout(row)
        self.folder = QLineEdit(str(cfg.folder) if cfg else "")
        self.folder.setPlaceholderText("选择任务工作目录")
        row.addWidget(self.folder, 1)
        self.choose = QPushButton("浏览…")
        self.choose.clicked.connect(self.browse)
        row.addWidget(self.choose)
        row = QHBoxLayout()
        box.addLayout(row)
        self.write = QCheckBox("允许写入工作区")
        self.write.setChecked(bool(cfg and cfg.writable))
        self.search = QCheckBox("启用联网搜索")
        self.search.setChecked(bool(cfg and cfg.search))
        row.addWidget(self.write)
        row.addWidget(self.search)
        self.tasks.setEnabled(not connected)

        def toggle():
            for widget in (self.choose, self.folder, self.write, self.search):
                widget.setEnabled(not connected and self.tasks.isChecked())

        self.tasks.toggled.connect(toggle)
        toggle()
        box.addWidget(
            hint(
                "已连接。修改目录或权限需先断开，调整音色不影响会话。"
                if connected
                else "默认只读，不自动授予额外权限。请勿选择包含个人凭据的目录。"
            )
        )
        title = QLabel("GPT-SoVITS  ·  中文配音")
        title.setStyleSheet("color:#2447b6;font-weight:600;margin-top:5px;")
        box.addWidget(title)
        form = QFormLayout()
        box.addLayout(form)

        def voices(name, role):
            combo = QComboBox()
            combo.addItems(ROLES)
            combo.setCurrentText(role)
            form.addRow(name, combo)
            return combo

        self.role = voices("普通语音与 Codex", current.role)
        self.butler = voices("贾维斯代配", current.butler)
        self.speed = QDoubleSpinBox()
        self.speed.setRange(0.75, 1.35)
        self.speed.setSingleStep(0.05)
        self.speed.setValue(current.speed)
        form.addRow("语速", self.speed)
        self.notice = hint(
            "仅改变声音，任务权限保持不变。首句需要加载权重。贾维斯只在语音交互中接梗。"
            if available()
            else "尚未安装角色语音。运行电脑端的安装角色朗读脚本后重启工作台。"
        )
        box.addWidget(self.notice)
        actions = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        actions.button(QDialogButtonBox.Ok).setText("保存")
        actions.button(QDialogButtonBox.Cancel).setText("取消")
        actions.accepted.connect(self.save)
        actions.rejected.connect(self.reject)
        box.addWidget(actions)

    def browse(self):
        folder = QFileDialog.getExistingDirectory(self, "选择任务工作目录", self.folder.text())
        if folder:
            self.folder.setText(folder)

    def save(self):
        cfg = None
        if self.tasks.isChecked():
            try:
                directory = Path(self.folder.text().strip())
                if not directory.is_absolute():
                    raise ValueError()
                cfg = TaskOptions(directory, self.write.isChecked(), self.search.isChecked())
            except (ValueError, OSError):
                self.notice.setText("请选择现有的工作目录，不能选择磁盘根目录。")
                return
        self.options = Options(cfg, self.role.currentText(), self.butler.currentText(), self.speed.value())
        self.accept()


def decide(parent, request):
    if request.ready.is_set():
        return
    dialog = QDialog(parent)
    dialog.setWindowTitle(request.kind)
    dialog.resize(560, 390)
    outer = QVBoxLayout(dialog)
    outer.setContentsMargins(20, 20, 20, 18)
    prompt = QLabel(request.kind)
    prompt.setStyleSheet("font-size:18px;font-weight:600;")
    outer.addWidget(prompt)
    edits = {}
    if request.questions:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        sheet = QWidget()
        scroll.setWidget(sheet)
        form = QVBoxLayout(sheet)
        for q in request.questions:
            form.addWidget(hint(q.get("question", "")))
            choices = q.get("options") or []
            if choices:
                form.addWidget(hint("\n".join(x["label"] + "  " + x.get("description", "") for x in choices)))
            edit = QLineEdit()
            edit.setPlaceholderText("输入回答，可填写选项原文")
            if q.get("isSecret"):
                edit.setEchoMode(QLineEdit.Password)
            form.addWidget(edit)
            edits[q["id"]] = edit
        form.addStretch()
    else:
        outer.addWidget(hint("仅对下面这次操作或本轮权限作出决定。拒绝后 Codex 会收到拒绝结果。"))
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setPlainText(request.detail)
        outer.addWidget(details, 1)
    buttons = QDialogButtonBox()
    outer.addWidget(buttons)
    ok = buttons.addButton("提交回答" if edits else "允许本次", QDialogButtonBox.AcceptRole)
    no = buttons.addButton("取消回答" if edits else "拒绝", QDialogButtonBox.RejectRole)
    ok.setAutoDefault(False)
    no.setDefault(True)
    no.setFocus()
    timer = QTimer(dialog)
    timer.timeout.connect(lambda: dialog.reject() if request.ready.is_set() else None)
    timer.start(150)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    try:
        accepted = dialog.exec() == QDialog.Accepted
        request.resolve(
            ({k: {"answers": [e.text()]} for k, e in edits.items()} if edits else True) if accepted else None
        )
    finally:
        timer.stop()
        dialog.deleteLater()
