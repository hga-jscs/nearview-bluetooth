"""配置工作台默认模型和可选视觉接口。选择模式不发起网络请求。"""
import os
from PySide6.QtWidgets import QDialog,QVBoxLayout,QLabel,QComboBox,QPushButton,QHBoxLayout,QLineEdit,QWidget,QFormLayout
from .在线问答 import Codex,executable,OnlineError
from .自然朗读 import available
from .视觉接口 import ApiConfig,ApiError,BAILIAN_BASE,BAILIAN_MODEL

class ModelSettings(QDialog):
    def __init__(self,parent,active=None,speed=None):
        super().__init__(parent)
        self.config=active
        cached=active if isinstance(active,ApiConfig) else getattr(parent,"api_config",None)
        self.setWindowTitle("近景助手  ·  问答与朗读")
        self.setMinimumWidth(470)
        self.setStyleSheet("""
          QDialog{background:#f7f9fe} QLabel{color:#405376;font-size:14px}
          QLineEdit,QComboBox,QPushButton{background:white;border:1px solid #d4dded;padding:9px;border-radius:8px;color:#1e3156;font-size:14px}
          QPushButton#apply{background:#304fe0;color:white;font-weight:600}
        """)
        box=QVBoxLayout(self);box.setContentsMargins(24,20,24,20);box.setSpacing(12)
        def title(text):
            label=QLabel(text);label.setStyleSheet("color:#142442;font-weight:600;font-size:16px")
            box.addWidget(label)
        title("默认回答方式")
        self.mode=QComboBox()
        self.mode.addItems(["本地模型   ·   Qwen3-VL","在线回答   ·   Codex","视觉 API   ·   兼容 Chat Completions"])
        self.mode.setCurrentIndex(2 if isinstance(active,ApiConfig) else int(active is not None))
        box.addWidget(self.mode)
        self.api_fields=QWidget()
        form=QFormLayout(self.api_fields);form.setContentsMargins(0,0,0,0)
        self.base=QLineEdit(cached.base if cached else os.getenv("NEARVIEW_API_BASE",BAILIAN_BASE))
        self.model=QLineEdit(cached.model if cached else os.getenv("NEARVIEW_API_MODEL",BAILIAN_MODEL))
        self.key=QLineEdit();self.key.setEchoMode(QLineEdit.Password)
        self.key.setText(cached.key if cached else os.getenv("NEARVIEW_API_KEY",""))
        self.key.setPlaceholderText("仅此工作台进程使用")
        self.base.textEdited.connect(self.key.clear)
        for name,edit in [("服务地址",self.base),("视觉模型",self.model),("API 密钥",self.key)]:
            form.addRow(name,edit)
        box.addWidget(self.api_fields)
        self.note=QLabel();self.note.setWordWrap(True);box.addWidget(self.note)
        self.mode.currentIndexChanged.connect(self.explain);self.explain()
        title("电脑离线朗读")
        self.voice=QComboBox()
        self.voice.addItem("Windows 中文音色",None)
        if available():
            for tag,v in [("舒缓",.9),("标准",1.),("轻快",1.12)]:self.voice.addItem("MeloTTS   ·   "+tag,v)
            self.voice.setCurrentIndex({.9:1,1.:2,1.12:3}.get(speed,0))
        box.addWidget(self.voice)
        hint=QLabel("在手机「设置」开启朗读，选择「电脑拟人」后使用此音色。")
        hint.setWordWrap(True);box.addWidget(hint)
        bar=QHBoxLayout();box.addLayout(bar);bar.addStretch()
        for name,slot in (("取消",self.reject),("应用设置",self.apply)):
            b=QPushButton(name);b.clicked.connect(slot);bar.addWidget(b)
        b.setObjectName("apply")
    def explain(self):
        mode=self.mode.currentIndex()
        self.api_fields.setVisible(mode==2)
        self.note.setText(("本地推理无需互联网。手机端可在设置中选择每次问答的模型。",
                           "手机确认后，画面和问题文字会交给 Codex，使用现有登录和额度。录音留在本机。",
                           "此处修改仅本次运行有效。更换服务地址请重新填密钥。手机确认后才发图提问，可能计费。")[mode])
    def apply(self):
        if self.mode.currentIndex()==2:
            try:self.config=ApiConfig(self.base.text(),self.model.text(),self.key.text())
            except ApiError as exc:self.note.setText(str(exc));return
        elif self.mode.currentIndex()==1:
            try:executable()
            except OnlineError as exc:self.note.setText(str(exc));return
            self.config=Codex()
        else:self.config=None
        self.speed=self.voice.currentData()
        self.accept()
