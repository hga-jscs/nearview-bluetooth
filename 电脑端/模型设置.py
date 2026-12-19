"""工作台的推理模式选择。默认使用本地服务，不将密钥写到磁盘。"""
import os
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog,QWidget,QVBoxLayout,QHBoxLayout,QLabel,
                              QLineEdit,QPushButton,QCheckBox)
from .视觉接口 import ApiConfig,ApiError,BAILIAN_BASE,BAILIAN_MODEL


class ModelSettings(QDialog):
    def __init__(self,parent,active=None):
        super().__init__(parent)
        self.config=None
        self.setWindowTitle("近景助手  ·  模型设置")
        self.setMinimumWidth(492)
        self.setStyleSheet("""
            QDialog {background:white;}
            QLabel {font-size:13px;color:#445674;}
            QLineEdit {background:#F5F7FC;color:#132445;border:1px solid #DCE4F2;border-radius:9px;padding:8px;}
            QLineEdit:focus {background:white;border:1px solid #345AE4;}
            QPushButton {border:1px solid #D5DFF0; border-radius:10px; background:#FFFFFF; color:#1A3360; padding:9px 15px; font-weight:600;}
            QPushButton:checked, QPushButton#save {background:#304FE0;color:white;border-color:#304FE0;}
            QCheckBox {font-size:13px; color:#344465;spacing:6px;}
        """)
        outer=QVBoxLayout(self);outer.setContentsMargins(23,20,23,20);outer.setSpacing(11)
        title=QLabel("视觉推理");title.setStyleSheet("color:#142442;font-size:20px;font-weight:bold;")
        outer.addWidget(title)
        top=QHBoxLayout();outer.addLayout(top)
        self.local=QPushButton("本地模型");self.online=QPushButton("视觉 API")
        for index,b in enumerate((self.local,self.online)):
            b.setCheckable(True);b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False,i=index:self.choose(i));top.addWidget(b,1)
        self.note=QLabel();self.note.setWordWrap(True);outer.addWidget(self.note)
        self.form=QWidget()
        fields=QVBoxLayout(self.form);fields.setContentsMargins(0,0,0,0);fields.setSpacing(7)
        def edit(title,value):
            fields.addWidget(QLabel(title))
            field=QLineEdit(value);field.setAccessibleName(title)
            fields.addWidget(field);return field
        base=active.base if active else os.getenv("NEARVIEW_API_BASE",BAILIAN_BASE)
        self.endpoint=edit("服务地址   ·   支持兼容 Chat Completions 的视觉服务",base)
        self.model=edit("模型名称",active.model if active else os.getenv("NEARVIEW_API_MODEL",BAILIAN_MODEL))
        self.key=edit("API 密钥   ·   仅本次运行有效","")
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText("请粘贴密钥，不含 Bearer 前缀")
        self.key.setText(active.key if active else os.getenv("NEARVIEW_API_KEY",""))
        # 修改服务地址时清空口令，防止切换服务时沿用上一家服务的密钥。
        self.endpoint.textChanged.connect(lambda _:self.key.clear())
        self.batch=QCheckBox("允许 API 批量回放（每组 100 次请求，可能计费）")
        self.batch.setChecked(bool(active and active.allow_batch));fields.addWidget(self.batch)
        self.warning=QLabel("推荐百炼北京节点，也可填业务空间的兼容地址。保存不会联网。「测速一次」会发送合成题图，可能计费。")
        self.warning.setWordWrap(True);self.warning.setStyleSheet("color:#536783; background:#EDF3FF; border-radius:9px; padding:10px;")
        fields.addWidget(self.warning);outer.addWidget(self.form)
        self.error=QLabel();self.error.setStyleSheet("color:#A63223;");self.error.setWordWrap(True)
        self.error.setVisible(False);outer.addWidget(self.error)
        tail=QHBoxLayout();outer.addLayout(tail);tail.addStretch()
        back=QPushButton("取消");back.clicked.connect(self.reject);tail.addWidget(back)
        self.save=QPushButton("应用设置");self.save.setObjectName("save")
        self.save.clicked.connect(self.apply);tail.addWidget(self.save)
        self.choose(1 if active else 0)

    def choose(self,index):
        online=index==1
        self.local.setChecked(not online);self.online.setChecked(online)
        self.note.setText("图片和问题文字将发送至指定接口。语音识别在电脑上完成，不向接口发送录音。"
                          if online else "Qwen3-VL 2B 在电脑上运行，手机通过蓝牙传输。离线模式不向外部服务发送数据。")
        self.form.setVisible(online);self.error.hide();self.adjustSize()
    def apply(self):
        try:
            self.config=(ApiConfig(self.endpoint.text(),self.model.text(),self.key.text(),self.batch.isChecked())
                         if self.online.isChecked() else None)
        except ApiError as exc:
            self.error.setText(str(exc));self.error.show();self.adjustSize();return
        self.key.clear()
        self.accept()
