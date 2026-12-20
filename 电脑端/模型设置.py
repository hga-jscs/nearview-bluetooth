"""工作台只提供两种模式。选择在线模式不触发上传。"""
from PySide6.QtWidgets import QDialog,QVBoxLayout,QLabel,QComboBox,QPushButton,QHBoxLayout
from .在线问答 import Codex,executable,OnlineError
from .自然朗读 import available

class ModelSettings(QDialog):
    def __init__(self,parent,active=None,speed=None):
        super().__init__(parent)
        self.config=active
        self.setWindowTitle("近景助手  ·  问答与朗读")
        self.setMinimumWidth(470)
        self.setStyleSheet("""
          QDialog{background:#f7f9fe} QLabel{color:#405376;font-size:14px}
          QComboBox,QPushButton{background:white;border:1px solid #d4dded;padding:9px;border-radius:8px;color:#1e3156;font-size:14px}
          QPushButton#apply{background:#304fe0;color:white;font-weight:600}
        """)
        box=QVBoxLayout(self);box.setContentsMargins(24,20,24,20);box.setSpacing(12)
        def title(text):
            label=QLabel(text);label.setStyleSheet("color:#142442;font-weight:600;font-size:16px")
            box.addWidget(label)
        title("回答方式")
        self.mode=QComboBox()
        self.mode.addItems(["本地模型   ·   Qwen3-VL","在线回答   ·   Codex"])
        self.mode.setCurrentIndex(int(active is not None))
        box.addWidget(self.mode)
        self.note=QLabel();self.note.setWordWrap(True);box.addWidget(self.note)
        self.mode.currentIndexChanged.connect(self.explain);self.explain()
        title("电脑离线朗读")
        self.voice=QComboBox()
        self.voice.addItem("Windows 中文音色",None)
        if available():
            for tag,v in [("舒缓",.9),("标准",1.),("轻快",1.12)]:self.voice.addItem("MeloTTS   ·   "+tag,v)
            self.voice.setCurrentIndex({.9:1,1.:2,1.12:3}.get(speed,0))
        box.addWidget(self.voice)
        hint=QLabel("手机勾选「朗读回答」后才播放。有手机离线音色时优先使用手机。")
        hint.setWordWrap(True);box.addWidget(hint)
        bar=QHBoxLayout();box.addLayout(bar);bar.addStretch()
        for name,slot in (("取消",self.reject),("应用设置",self.apply)):
            b=QPushButton(name);b.clicked.connect(slot);bar.addWidget(b)
        b.setObjectName("apply")
    def explain(self):
        self.note.setText("在线模式将多帧画面和问题文字发给 Codex，使用已有 ChatGPT 登录和额度。语音本机识别。只支持现场问答，手机需确认。" if self.mode.currentIndex()
                          else "画面、录音和回答保留在手机与电脑之间。推理无需连接互联网。")
    def apply(self):
        if self.mode.currentIndex():
            try:executable()
            except OnlineError as exc:self.note.setText(str(exc));return
            self.config=Codex()
        else:self.config=None
        self.speed=self.voice.currentData()
        self.accept()
