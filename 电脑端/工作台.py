"""近景助手桌面工作台。UI 仅消费测量事件，RFCOMM 和模型工作均在后台。"""
import argparse, io, os, socket, subprocess, sys, threading, time
from pathlib import Path
from PySide6.QtCore import Qt, Signal, QTimer, QPointF, QRectF, QSize
from PySide6.QtGui import (QPainter,QPainterPath,QPen,QBrush,QFont,QColor,QIcon,QPixmap,QLinearGradient,QRadialGradient)
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QFrame,QLabel,QPushButton,QComboBox,
    QVBoxLayout,QHBoxLayout,QSizePolicy,QGridLayout,QPlainTextEdit,QProgressBar,QCheckBox)
from . import 蓝牙
from .识图 import Vision
from .语音 import warm_speech
from . import 精听
from .传输 import serve

ROOT=Path(__file__).resolve().parents[1]
BLUE="#304FE0"
INK="#142442"
MUTED="#61718B"
GREEN="#007860"
MINT="#67E6CA"
FONT="Microsoft YaHei UI"
CENTER=Qt.AlignCenter

STYLE="""
QMainWindow, QWidget#root {background: #F2F5FB;}
QWidget {color:#142442;font-family:'Microsoft YaHei UI';font-size:14px;}
QLabel {background:transparent; border:none; padding:0;}
QFrame#card {background:white;border:1px solid #E2E8F3;border-radius:17px;}
QPushButton {border:1px solid #DBE3F1;border-radius:10px;background:white;
 padding:6px 14px;font-weight:600;color:#344465;}
QPushButton:hover {background:#F1F5FF;border-color:#B6C7FB;}
QPushButton:pressed {background:#E2EBFF;}
QPushButton#go {background:#304FE0;border-color:#304FE0;color:white;}
QPushButton#go:hover {background:#213FCA;}
QPushButton#go:pressed {background:#1936A8;}
QPushButton#light {background:#EAF0FF;color:#274AC9;border:0;}
QPushButton#light:hover {background:#DBE6FF;}
QPushButton:disabled,QPushButton#go:disabled,QPushButton#light:disabled {color:#8794AD;background:#E5EAF4;border-color:#E5EAF4;}
QComboBox {background:#F5F7FC;border:1px solid #DBE3F1;border-radius:9px;padding:6px 13px;font-weight:600;}
QComboBox::drop-down {width:26px;border:0;background:transparent;}
QComboBox QAbstractItemView {padding:6px; background:white;color:#172642;selection-background-color:#E5EDFF;selection-color:#254AD3;}
QPlainTextEdit {background:transparent;border:0;padding:0;selection-background-color:#DAE7FF;selection-color:#132345;}
QScrollBar:vertical{background:#EFF2F9;width:6px;border:none;border-radius:3px;}
QScrollBar::handle:vertical{background:#BCCBE0;border-radius:3px;min-height:15px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}
QProgressBar {border:none;background:#E6ECF7;border-radius:3px;}
QProgressBar::chunk {background:#4B68EA;border-radius:3px;}
"""
def font(size,bold=False):
    f=QFont(FONT);f.setPixelSize(size);f.setBold(bold);return f

def icon(kind,color=BLUE):
    pix=QPixmap(96,96);pix.fill(Qt.transparent)
    p=QPainter(pix);p.setRenderHint(QPainter.Antialiasing);p.scale(4,4)
    pen=QPen(QColor(color),1.75,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin)
    p.setPen(pen)
    def line(a,b,c,d):p.drawLine(QPointF(a,b),QPointF(c,d))
    if kind=="brand":
        p.setPen(Qt.NoPen);p.setBrush(QColor(BLUE));p.drawRoundedRect(QRectF(0,0,24,24),6,6)
        path=QPainterPath(QPointF(3,12));path.quadTo(12,1,21,12);path.quadTo(12,23,3,12)
        p.fillPath(path,QColor("white"));p.drawEllipse(QPointF(12,12),4,4)
        p.setBrush(QColor(MINT));p.drawEllipse(QPointF(12,12),2.1,2.1)
    elif kind=="folder":
        path=QPainterPath(QPointF(3,7));path.lineTo(3,5);path.lineTo(10,5);path.lineTo(12,8)
        path.lineTo(21,8);path.lineTo(21,19);path.lineTo(3,19);path.closeSubpath();p.drawPath(path);line(4,11,20,11)
    elif kind=="card":
        p.drawRoundedRect(QRectF(3,4,18,16),3,3)
        line(10,8,9,16);line(15,8,14,16);line(7,10,17,10);line(7,14,17,14)
    elif kind=="refresh":
        p.drawArc(QRectF(4,4,16,16),50*16,280*16);line(19,4,19,10);line(19,10,13,10)
    elif kind=="wave":
        for k,h in enumerate((3,6,9,5,2)):line(4+k*4,12-h,4+k*4,12+h)
    elif kind=="chip":
        p.drawRoundedRect(QRectF(5,5,14,14),3,3);p.drawRect(QRectF(9,9,6,6))
        for v in (9,15):
            line(2,v,4,v);line(20,v,22,v);line(v,2,v,4);line(v,20,v,22)
    elif kind=="bluetooth":
        line(6,7,17,16);line(17,16,11,21);line(11,21,11,3);line(11,3,17,8);line(17,8,6,17)
    p.end()
    return QIcon(pix)

def label(text,size=14,color=INK,bold=False):
    t=QLabel(text);t.setTextFormat(Qt.PlainText)
    t.setStyleSheet(f"font-size:{size}px;color:{color};font-weight:{700 if bold else 400};")
    return t
def button(text,callback,kind="",symbol=None):
    b=QPushButton(text);b.setObjectName(kind);b.setCursor(Qt.PointingHandCursor);b.setFixedHeight(38)
    if symbol:b.setIcon(icon(symbol,"white" if kind=="go" else BLUE));b.setIconSize(QSize(18,18))
    b.clicked.connect(callback);return b
def stack(parent=None,vertical=False,spacing=10,margin=(0,0,0,0)):
    layout=QVBoxLayout(parent) if vertical else QHBoxLayout(parent)
    layout.setContentsMargins(*margin);layout.setSpacing(spacing);return layout
def card(padding=(20,16,20,16),gap=10):
    shell=QFrame();shell.setObjectName("card");return shell,stack(shell,True,gap,padding)
def badge(widget,text,state):
    fg,bg={"idle":("#566882","#E4EAF4"),"ok":(GREEN,"#D9F6ED"),"wait":(BLUE,"#E6ECFF"),"bad":("#9F402D","#FDEBE8")}[state]
    widget.setText("●  "+text);widget.setAlignment(CENTER);widget.setFixedHeight(29)
    widget.setStyleSheet(f"color:{fg};background:{bg};border-radius:14px;padding:0 13px;font-size:12px;font-weight:600;")
def reader(size,bold=False):
    t=QPlainTextEdit();t.setReadOnly(True);t.setTabChangesFocus(True)
    t.setStyleSheet(f"font-size:{size}px;font-weight:{700 if bold else 400};color:{INK};")
    t.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Ignored);return t

class Devices(QComboBox):
    def paintEvent(self,event):
        super().paintEvent(event)
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(MUTED),1.6,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
        x=self.width()-16;y=self.height()/2
        p.drawLine(QPointF(x-4,y-2),QPointF(x,y+2));p.drawLine(QPointF(x,y+2),QPointF(x+4,y-2));p.end()

class Viewer(QWidget):
    def __init__(self):
        super().__init__();self.frame=QPixmap();self.message="等待手机连接"
        self.hint="连接后，这里会显示本次收到的照片"
        self.tag="单帧预览";self.setMinimumSize(320,275)
    def reset(self,message,hint):
        self.frame=QPixmap();self.message=message;self.hint=hint;self.tag="单帧预览";self.update()
    def photo(self,data):
        self.frame.loadFromData(data)
        total=getattr(data,"sent_size",len(data))
        self.tag=f"{self.frame.width()} × {self.frame.height()}    /    {total/1024:.1f} KiB"
        if hasattr(data,"kind"):self.tag+="    /    "+data.kind
        self.update()
    def paintEvent(self,e):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        w,h=self.width(),self.height();area=QRectF(0,0,w,h);cx=w/2;cy=h/2
        path=QPainterPath();path.addRoundedRect(area,18,18);p.setClipPath(path)
        grad=QLinearGradient(0,0,w,h)
        grad.setColorAt(0,QColor("#1A325F"));grad.setColorAt(.55,QColor("#111F3C"));grad.setColorAt(1,QColor("#091830"))
        p.fillPath(path,grad)
        if not self.frame.isNull():
            scaled=self.frame.scaled(w-12,h-12,Qt.KeepAspectRatio,Qt.SmoothTransformation)
            p.drawPixmap((w-scaled.width())//2,(h-scaled.height())//2,scaled)
        else:
            glow=QRadialGradient(cx,cy-32,200)
            glow.setColorAt(0,QColor(56,99,218,115));glow.setColorAt(1,QColor(24,50,108,0));p.fillPath(path,glow)
            p.setPen(QPen(QColor(141,188,255,29),1.6,Qt.SolidLine,Qt.RoundCap))
            for x in range(18,w,20):
                for y in range(18,h,20):p.drawPoint(x,y)
            y=cy-30
            for r in (40,55,72):
                p.setPen(QPen(QColor(155,193,255,85 if r==40 else 39),1))
                p.drawEllipse(QPointF(cx,y),r,r)
            p.setPen(QPen(QColor("#E9F1FF"),2.8,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
            p.drawRoundedRect(QRectF(cx-21,y-13,42,29),6,6);p.drawEllipse(QPointF(cx,y+1.5),8.5,8.5)
            p.drawLine(QPointF(cx-7,y-17),QPointF(cx+7,y-17))
            p.setPen(Qt.NoPen);p.setBrush(QColor(MINT));p.drawEllipse(QPointF(cx+14,y-6),2.2,2.2)
            p.setFont(font(19,True));p.setPen(QColor("#F2F7FF"));p.drawText(QRectF(4,cy+27,w-8,32),CENTER,self.message)
            p.setFont(font(13));p.setPen(QColor("#B9CAE7"));p.drawText(QRectF(4,cy+61,w-8,23),CENTER,self.hint)
        p.setPen(QPen(QColor(MINT),2.2,Qt.SolidLine,Qt.RoundCap))
        for x,sx in ((21,1),(w-21,-1)):
            for y,sy in ((21,1),(h-21,-1)):
                p.drawLine(x,y,x+13*sx,y);p.drawLine(x,y,x,y+13*sy)
        p.setFont(font(12,True));m=p.fontMetrics().horizontalAdvance(self.tag)+21
        p.setPen(Qt.NoPen);p.setBrush(QColor(10,24,49,195));p.drawRoundedRect(QRectF(38,13,m,25),9,9)
        p.setPen(QColor("#D4E2FD"));p.drawText(QRectF(38,13,m,25),CENTER,self.tag);p.end()

class Levels(QWidget):
    def __init__(self):
        super().__init__();self.setFixedSize(104,26);self.values=[0.]*21
    def feed(self,v):
        self.values=self.values[1:]+[v];self.update()
    def clear(self):
        self.values=[0.]*21;self.update()
    def paintEvent(self,e):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing)
        for i,v in enumerate(self.values):
            p.setPen(QPen(QColor(BLUE if v else "#C8D4EA"),3,Qt.SolidLine,Qt.RoundCap))
            h=int(10*v**.5)+1;p.drawLine(2+5*i,13-h,2+5*i,13+h)
        p.end()

class Desk(QMainWindow):
    push=Signal(int,str,object)
    def __init__(self,cpu=False,folder=None,peers=蓝牙.paired,connector=蓝牙.connect):
        super().__init__()
        self.vision=Vision(cpu);self.find=peers;self.connector=connector
        self.folder=Path(folder) if folder else ROOT/"联测记录"
        self.main_folder=self.folder;self.cpu=cpu;self.api=None
        from .视觉接口 import ApiConfig,ApiError
        try:self.api_config=ApiConfig.from_env() if os.getenv("NEARVIEW_API_KEY") else None
        except ApiError:self.api_config=None
        from .自然朗读 import available as has_voice
        self.voice_speed=1. if has_voice() else None
        from .语音交互 import Options
        from .角色朗读 import Speaker,available
        self.options=Options()
        self.dialogue=None
        self.uncertain_task=False
        self.speaker=Speaker() if available() else None
        self.devices=[];self.closed=False;self.token=0;self.worker=None;self.conn=None
        self.lines=[];self.steps=0;self.last_mode=None;self.running="";self.ready=False
        self.setWindowTitle("近景助手  ·  离线工作台");self.setWindowIcon(icon("brand"))
        self.setMinimumSize(914,647)
        screen=QApplication.primaryScreen().availableGeometry()
        self.resize(min(1150,screen.width()-34),min(807,screen.height()-58))
        self.setStyleSheet(STYLE)
        main=QWidget();main.setObjectName("root");self.setCentralWidget(main)
        self.outer=stack(main,True,14,(24,16,24,18))
        head=stack(spacing=11);self.outer.addLayout(head)
        logo=label("");logo.setPixmap(icon("brand").pixmap(42,42));head.addWidget(logo)
        head.addWidget(label("近景助手",23,INK,True));head.addWidget(label("离线工作台",14,MUTED))
        head.addStretch(1)
        self.state=label("");badge(self.state,"未连接","idle");head.addWidget(self.state);head.addSpacing(5)
        head.addWidget(button("语音与任务",self.configure_dialogue,"light"))
        head.addWidget(button(" 视觉测试",self.review,"light","wave"))
        head.addWidget(button(" 数字卡",self.cards,"","card"))
        head.addWidget(button("数据审计",self.audit,"light"))
        head.addWidget(button(" 联测记录",self.records,"","folder"))
        dock,panel=card((17,13,17,12),7);self.outer.addWidget(dock)
        row=stack(spacing=8);panel.addLayout(row)
        row.addWidget(label("蓝牙设备",14,INK,True))
        self.box=Devices();self.box.setFixedHeight(38);self.box.setMinimumWidth(153);self.box.setMaximumWidth(282)
        self.box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.box.setAccessibleName("选择已配对的手机")
        row.addWidget(self.box,2)
        self.rescan=button("",self.scan,"","refresh");self.rescan.setFixedWidth(40);self.rescan.setToolTip("刷新已配对设备")
        self.rescan.setAccessibleName("刷新");self.rescan.setStyleSheet("padding:0;");row.addWidget(self.rescan)
        self.link_button=button(" 连接手机",lambda:self.link(120),"go","bluetooth");row.addWidget(self.link_button)
        row.addStretch(1)
        self.refine=QCheckBox("语音精听");row.addWidget(self.refine)
        self.refine.setEnabled(精听.available())
        self.refine.setToolTip("现场说话先显示实时转写，松手后由 SenseVoice 本地复核。配对回放始终用 Vosk。"
                               if self.refine.isEnabled() else "安装开发环境.cmd -EnhancedSpeech 可启用此选项")
        self.settings=button("本地模型  ·  设置",self.configure);row.addWidget(self.settings)
        self.warm=button(" 预热模型",self.prepare,"light","chip");row.addWidget(self.warm)
        self.status=label("正在读取设备…",13,MUTED);self.status.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred);panel.addWidget(self.status)
        stage=stack(spacing=15);self.outer.addLayout(stage,5)
        self.viewer=Viewer();stage.addWidget(self.viewer,10)
        right=stack(vertical=True,spacing=13);stage.addLayout(right,12)
        speech,layout=card(gap=6);right.addWidget(speech,3)
        row=stack();layout.addLayout(row);row.addWidget(label("提问",14,MUTED,True))
        self.mode=label("拍照或语音",12,BLUE,True);row.addWidget(self.mode)
        row.addStretch();self.levels=Levels();self.levels.setToolTip("最近接收到的语音峰值");row.addWidget(self.levels)
        self.question=reader(16);self.question.setMinimumHeight(30);self.question.setPlaceholderText("手机发来的问题会显示在这里");layout.addWidget(self.question,2)
        line=QFrame();line.setFixedHeight(1);line.setStyleSheet("background:#E8EDF6;");layout.addWidget(line)
        row=stack();layout.addLayout(row);self.answer_title=label("本地回答",15,BLUE,True);row.addWidget(self.answer_title);row.addStretch()
        self.detail=label("等待提问",12,MUTED);row.addWidget(self.detail)
        self.answer=reader(22,True);self.answer.setMinimumHeight(42)
        self.answer.setPlaceholderText("等待回答…");layout.addWidget(self.answer,3)
        stats,metrics=card((17,12,17,12));right.addWidget(stats)
        row=stack(spacing=12);metrics.addLayout(row);self.numbers=[]
        for i,name in enumerate(("收齐确认","首字到达","图像大小")):
            if i:
                rule=QFrame();rule.setFixedWidth(1);rule.setStyleSheet("background:#E7EDF6;");row.addWidget(rule)
            col=stack(vertical=True,spacing=4);row.addLayout(col,1)
            title=label(name,13,MUTED);value=label("—",21,BLUE if i==1 else INK,True)
            col.addWidget(title);col.addWidget(value);self.numbers.append((title,value))
        recent,log=card((19,12,19,11),6);self.outer.addWidget(recent)
        row=stack();log.addLayout(row)
        row.addWidget(label("本次连接",16,INK,True));self.count=label("0 条记录",13,MUTED);row.addWidget(self.count);row.addStretch()
        self.activity=label("尚未开始",13,MUTED);row.addWidget(self.activity)
        self.bar=QProgressBar();self.bar.setTextVisible(False);self.bar.setFixedSize(125,6);self.bar.setValue(0);row.addWidget(self.bar)
        self.grid=QGridLayout();self.grid.setContentsMargins(0,0,0,0);self.grid.setVerticalSpacing(0)
        self.grid.setHorizontalSpacing(14);log.addLayout(self.grid)
        self.cells=[]
        for j,title in enumerate(("请求","任务","策略","上行载荷","收齐确认","首字到达","结果")):
            self.grid.setColumnStretch(j,(6,12,12,11,10,10,7)[j])
            lab=label(title,12,MUTED);lab.setFixedHeight(25);self.grid.addWidget(lab,0,j)
        for i in range(3):
            cells=[]
            for j in range(7):
                lab=label("",13,INK if j!=6 else GREEN,j==6);lab.setFixedHeight(27)
                self.grid.addWidget(lab,i+1,j);cells.append(lab)
            self.cells.append(cells)
        self.empty=label("收到第一轮数据后，这里将显示传输和回答耗时。",13,MUTED)
        self.empty.setAlignment(CENTER);self.empty.setFixedHeight(45);log.addWidget(self.empty)
        self.host=label("",12,MUTED);foot=stack();self.outer.addLayout(foot);foot.addWidget(self.host);foot.addStretch()
        self.privacy=label("经典蓝牙  /  RFCOMM       本地推理  ·  现场照片和录音不落盘",12,MUTED);foot.addWidget(self.privacy)
        self.erase=QTimer(self);self.erase.setSingleShot(True)
        self.erase.timeout.connect(self.clear_private)
        self.push.connect(self.event_inbox,Qt.QueuedConnection)
        self.draw_rows();self.scan()
    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,"empty"):
            self.outer.setSpacing(9 if self.height()<710 else 14)
            self.draw_rows()
    def draw_rows(self):
        self.count.setText(f"{len(self.lines)} 条记录")
        self.empty.setVisible(not self.lines)
        cap=1 if self.height()<665 else 2 if self.height()<744 else 3
        for i,cells in enumerate(self.cells):
            visible=i<cap and i<len(self.lines)
            for j,lab in enumerate(cells):
                lab.setVisible(visible)
                if visible:
                    value=self.lines[-1-i][j];lab.setText(value)
                    if j==6:lab.setStyleSheet("font-weight:bold;font-size:13px;color:"+ (GREEN if value=="通过" else "#AD4F2D"))
    def note(self,message):
        self.status.setToolTip(message)
        self.status.setText(self.status.fontMetrics().elidedText(message,Qt.ElideRight,max(710,self.status.width()-2)))
    def audit(self):
        from .数据审计 import Audit
        if not hasattr(self,"audit_view"):self.audit_view=Audit(self,self.main_folder.parent)
        self.audit_view.refresh()
        self.audit_view.showNormal();self.audit_view.raise_();self.audit_view.activateWindow()

    def records(self):
        self.folder.mkdir(parents=True,exist_ok=True);os.startfile(str(self.folder))
    def review(self):
        from .视觉结果 import Review
        if not hasattr(self,"report"):self.report=Review()
        self.report.showNormal();self.report.raise_();self.report.activateWindow()
    def cards(self):
        subprocess.Popen([sys.executable,"-B","-m","电脑端.数字卡片"],cwd=ROOT,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    def scan(self):
        self.box.clear();self.devices=[]
        try:
            machine,self.devices=self.find()
            self.host.setText("本机   "+machine)
            self.box.addItems([p.label() for p in self.devices])
            phones=[i for i,p in enumerate(self.devices) if p.is_phone or "redmi" in p.name.lower()]
            if phones:self.box.setCurrentIndex(phones[0])
            if self.devices:self.note("请在手机端选择 "+machine+"，点「等待电脑连接」，再连接手机。")
            else:self.note("请先在系统蓝牙设置中配对手机，然后刷新。")
        except OSError as e:self.note("蓝牙不可用，请检查系统蓝牙开关。"+str(e)[:100])
        self.link_button.setEnabled(bool(self.devices))

    def configure_dialogue(self):
        from .交互设置 import Preferences
        if self.running:
            self.note("请等本轮结束后再切换音色。");return
        dialog=Preferences(self,self.options,self.worker is not None)
        try:
            if not dialog.exec():return
            previous=self.options
            self.options=dialog.options
            if self.dialogue is not None:self.dialogue.options=self.options
            summary="任务已启用" if self.options.tasks else "任务未启用"
            self.note(summary+" · "+self.options.role+" · 贾维斯由"+self.options.butler+"代配")
            if self.speaker:
                changed_butler=self.options.butler!=previous.butler and self.options.role==previous.role
                role=self.options.butler if changed_butler else self.options.role
                self.speaker.warm(role,lambda value:self.push.emit(-1,"voice_warm",value) if not self.closed else None)
        finally:dialog.deleteLater()

    def configure(self):
        if self.worker is not None:
            self.note("切换推理服务前请先断开手机。重新连接后，手机将显示新模式。");return
        from .模型设置 import ModelSettings
        dialog=ModelSettings(self,self.api,self.voice_speed)
        try:
            if dialog.exec():
                self.voice_speed=dialog.speed
                self.set_model(dialog.config)
                if self.voice_speed:self.note("已选 MeloTTS 离线朗读 · 按手机媒体音量播放。")
        finally:dialog.deleteLater()

    def set_model(self,config):
        if self.worker is not None:raise RuntimeError("连接期间不可切换推理服务")
        from .在线问答 import Codex
        from .视觉接口 import ApiConfig
        if config is not None and not isinstance(config,(Codex,ApiConfig)):raise ValueError("问答方式无效")
        if isinstance(config,ApiConfig):self.api_config=config
        if self.api==config:return
        old=self.vision
        self.api=config;self.vision=Vision(self.cpu,config)
        # 旧请求释放模型锁后再关闭对应会话，避免界面等待网络超时。
        threading.Thread(target=old.close,daemon=True).start()
        self.folder=self.main_folder if config is None else self.main_folder.parent/"在线记录"
        self.ready=False;self.lines.clear();self.draw_rows()
        self.steps=0;self.last_mode=None;self.bar.setValue(0)
        self.activity.setText("尚未开始")
        self.warm.setEnabled(True)
        self.warm.setText(" 测速一次" if config else " 预热模型")
        self.warm.setToolTip("发送一张内置合成题图，可能计费。" if config else "在电脑上加载本地模型")
        name="API" if isinstance(config,ApiConfig) else "Codex" if config else "本地模型"
        self.settings.setText(name+"  ·  设置")
        self.settings.setToolTip(config.model if config else "Qwen3-VL 2B")
        self.show_route(name)
        self.note((name+"    ·    未发送请求，可用合成题图测速。") if config else "已切回本地推理。")
    def show_route(self,name):
        online=name!="本地模型"
        self.answer_title.setText(name+" 回答" if online else "本地回答")
        self.setWindowTitle("近景助手  ·  "+(name+" 工作台" if online else "离线工作台"))
        if name=="Codex 任务":
            self.privacy.setText("本地转写  /  Codex 任务    ·    操作审批在电脑完成")
            return
        self.privacy.setText("蓝牙接收    /    画面和问题发往 "+name+"    ·    语音本机识别" if online else
                             "经典蓝牙  /  RFCOMM       本地推理  ·  现场照片和录音不落盘")
    def prepare(self):
        if not self.warm.isEnabled():return
        api=self.api;current=self.vision;refine=self.refine.isChecked()
        self.settings.setEnabled(False);self.warm.setEnabled(False)
        self.warm.setText(" 测速中…" if api else " 预热中…")
        def work():
            try:
                if api:
                    # 明确点击后只调用一次，不上传相机历史帧。
                    jpeg=(ROOT/"视觉测试/640/01.jpg").read_bytes()
                    start=time.perf_counter();first=None
                    for token in current.ask(jpeg,"从上到下第二个长方形是什么颜色？只回答颜色。"):
                        if first is None and token.strip():first=time.perf_counter()
                    if first is None:raise ValueError("未收到首字")
                    elapsed=time.perf_counter()-start
                    self.push.emit(-1,"probe",f"{api.model} 合成图测速    首字 {(first-start)*1000:.0f} ms    全文 {elapsed*1000:.0f} ms    不含蓝牙和语音识别")
                else:
                    if self.voice_speed and not self.speaker:
                        try:
                            from .自然朗读 import warm as warm_voice
                            warm_voice()
                        except Exception:pass
                    from PIL import Image
                    raw=io.BytesIO();Image.new("RGB",(240,320),"white").save(raw,"JPEG")
                    list(current.ask(raw.getvalue(),"图片的背景是什么颜色？只答颜色。"))
                    try:
                        warm_speech();speech=True
                    except (ImportError,RuntimeError,FileNotFoundError):speech=False
                    status="Vosk" if speech else ""
                    if refine and speech:
                        try:
                            精听.warm();status="SenseVoice"
                        except Exception:status="精听不可用"
                    self.push.emit(-1,"warm",(current.model.device,status))
            except Exception as e:
                from .在线问答 import OnlineError
                from .视觉接口 import ApiError
                self.push.emit(-1,"oops",str(e) if not api or isinstance(e,(ApiError,OnlineError)) else "请检查服务配置及题图文件")
        threading.Thread(target=work,daemon=True).start()
    def connect_named(self,name,wait):
        people=[i for i,p in enumerate(self.devices) if p.name==name and p.is_phone]
        if len(people)!=1:self.note("没有找到唯一匹配的手机，请手动选择。");return
        self.box.setCurrentIndex(people[0]);self.link(wait)
    def link(self,wait):
        if self.worker is not None:self.stop("已断开，可重新连接。");return
        i=self.box.currentIndex()
        if i<0 or i>=len(self.devices):return
        device=self.devices[i];self.token+=1;ticket=self.token
        enhanced=self.refine.isChecked();self.refine.setEnabled(False)
        if enhanced:
            def preload():
                try:精听.warm()
                except Exception:
                    if not self.closed and ticket==self.token:self.push.emit(ticket,"speech_unavailable",None)
            threading.Thread(target=preload,daemon=True).start()
        self.box.setEnabled(False);self.rescan.setEnabled(False);self.link_button.setText(" 取消连接")
        badge(self.state,"连接中","wait")
        self.note(f"请在{device.name}上点「等待电脑连接」并保持前台。"+(f"将在 {wait} 秒内自动重试。" if wait else ""))
        self.viewer.reset("正在连接手机","保持蓝牙开启，让手机靠近电脑")
        def post(key,obj):
            if not self.closed and ticket==self.token:self.push.emit(ticket,key,obj)
        def work():
            try:
                until=time.monotonic()+wait
                while ticket==self.token and not self.closed:
                    try:
                        stream=self.connector(device);break
                    except OSError as exc:
                        if (getattr(exc,"winerror",0) not in (10049,10061,10108,10060,10064) and not isinstance(exc,TimeoutError)) or time.monotonic()>=until:raise
                        time.sleep(min(5,max(0,until-time.monotonic())))
                else:return
                with stream as conn:
                    if ticket!=self.token or self.closed:return
                    self.conn=conn
                    from .识图 import AnswerChoices
                    choices=AnswerChoices(self.vision,self.api_config)
                    from .语音交互 import Dialogue
                    dialogue=Dialogue(self.options,self.speaker)
                    self.dialogue=dialogue
                    try:
                        serve(conn,self.folder,self.vision.ask,post,api=self.api,enhanced=enhanced,
                              voice_speed=self.voice_speed,choices=choices,dialogue=dialogue)
                    finally:
                        if self.dialogue is dialogue:self.dialogue=None
                        choices.close()
                post("offline","手机已断开，可以重新连接。")
            except Exception as exc:
                post("offline","连接未完成或已中断。请先在手机端点「等待电脑连接」，再重试。 "+str(exc)[:105])
        self.worker=threading.Thread(target=work,daemon=True);self.worker.start()
    def stop(self,why):
        if self.uncertain_task or (self.running=="voice" and self.dialogue and self.dialogue.tasks and self.dialogue.tasks.turn_id):
            why="任务断开，结果未知。文件可能已写入，请先核对，系统不会自动重发。"
        self.uncertain_task=False
        self.erase.stop();self.token+=1;self.worker=None;self.running="";conn=self.conn;self.conn=None
        if self.dialogue and self.dialogue.tasks:self.dialogue.tasks.interrupt()
        self.dialogue=None
        if conn:
            try:conn.shutdown(socket.SHUT_RDWR)
            except OSError:pass
            conn.close()
        from .视觉接口 import ApiConfig
        self.show_route("API" if isinstance(self.api,ApiConfig) else "Codex" if self.api else "本地模型")
        self.note(why);badge(self.state,"未连接","idle")
        self.question.clear();self.answer.clear();self.levels.clear();self.detail.setText("等待提问")
        self.viewer.reset("等待手机连接","连接后，这里会显示本次收到的照片")
        self.metrics(None,None,None)
        self.refine.setEnabled(精听.available())
        self.box.setEnabled(True);self.rescan.setEnabled(True);self.link_button.setText(" 连接手机")
        self.mode.setText("拍照或语音")

    def clear_private(self):
        if self.running:return
        self.question.clear();self.answer.clear();self.levels.clear()
        self.viewer.reset("等待画面","上次画面已清除，可以再次提问")
        self.mode.setText("拍照或语音");self.detail.setText("等待提问")
    def event_inbox(self,ticket,name,data):
        if self.closed or ticket not in (-1,self.token):return
        if name=="decision":
            from .交互设置 import decide
            decide(self,data);return
        if name=="voice_warm":
            if not self.running:self.note(data)
            return
        if name=="progress":
            self.note(data);return
        if name in ("warm","probe","oops"):
            self.settings.setEnabled(True)
            self.ready=name!="oops"
            if name=="warm":
                device,speech=data
                self.warm.setText(" 已预热");self.warm.setToolTip("本机推理设备 "+str(device))
                if not speech:self.note("本地视觉已预热。未配置 Vosk，仍可拍照和测速。")
                elif speech=="精听不可用":self.note("精听模型加载失败，语音会使用 Vosk。")
                else:self.warm.setToolTip(f"本机推理设备 {device}    /    现场语音 {speech}")
            else:
                self.warm.setEnabled(True)
                self.warm.setText(" 测速一次" if self.api else " 重新预热")
                self.note(data if name=="probe" else ("测速未完成  " if self.api else "预热失败  ")+data[:140])
        elif name=="speech_unavailable":self.note("无法加载精听模型，将使用本机 Vosk 初稿。")
        elif name=="offline":self.stop(data)
        elif name=="route":self.show_route(data)
        elif name=="device":
            self.lines.clear();self.draw_rows();self.last_mode=None;self.running=""
            if data.get("dialogue") and self.speaker:
                self.speaker.warm(self.options.role,lambda note:self.push.emit(ticket,"voice_warm",note) if not self.closed else None)
            self.metrics(None,None,None);self.bar.setValue(0);self.activity.setText("已连接")
            self.link_button.setText(" 断开手机");badge(self.state,"蓝牙已连接","ok")
            self.viewer.reset("等待提问","点手机「语音交互」可直接说话，附画面时再开相机" if data.get("dialogue") else "在手机端打开相机，拍照提问或按住说话")
            voice="手机离线朗读" if data.get("tts") else ("电脑离线朗读 · 蓝牙回传" if data.get("replyAudio") else "文字回答")
            if data.get("voiceChoice"):
                voice="手机离线 / 电脑朗读可选" if data.get("replyAudio") else "手机离线朗读"
            if data.get("maxFrames")==10:
                video="、".join(name for bit,name in ((1,"H.264"),(2,"H.265")) if data.get("video",0)&bit)
                voice+="    ·    最多 10 帧"+(" · "+video if video else "")
            source="手机选择模型    /    " if data.get("手机选择模型") else ("在线 · "+self.api.model+"    /    " if self.api else "")
            self.note(source+f'{data["model"]}    ·    Android {data["android"]}    ·    '+voice+"    ·    可在手机端「实验」选择回放。")
        elif name=="clock":
            if data["交集有效"] and data["独立复核相容"]:
                self.note(f'对时第 {data["轮次"]} 轮 · 偏差区间半宽 {data["半宽微秒"]/1000:.2f} ms · 独立探针相容')
            else:self.note("对时样本不相容，本轮不换算跨设备时刻。")
        elif name=="power":
            self.note(f'第 {data["pair"]} 组  ·  '+("多帧问答" if data["load"] else "持续取景")+"  ·  "+(f'{data["平均瓦"]:.3f} W' if "平均瓦" in data else data["状态"]))
        elif name=="reply_audio":
            if data["手机已装载"]:
                self.note(("静音检测通过" if data["静音检测"] else "离线朗读")+f'    ·    {data["音色"]}    ·    手机已装载 {data["音频字节"]/32000:.2f} 秒音频')
            else:self.note("朗读未就绪，保留文字回答。")
        elif name=="compression":
            self.erase.stop()
            row,image=data
            i=row["序号"]
            self.running="";self.last_mode="compression"
            self.mode.setText("压缩对照    /    "+row["方法"])
            self.viewer.photo(image)
            self.viewer.tag=f'重建画面   /   {row["帧型"]}   /   {row["图像字节"]:,} B'
            self.question.setPlainText(f'第 {row["重复"]} 组   ·   {row["场景"]}    /    合成画面')
            self.answer.setPlainText(f'{row["帧型"]}    ·    {row["峰值信噪比"]} dB')
            self.detail.setText("压缩实验，不调用模型")
            self.levels.clear()
            self.metrics(row["传输至确认毫秒"],row["编码至确认毫秒"],row["图像字节"])
            self.numbers[0][0].setText("传输至确认")
            self.numbers[1][0].setText("编码至确认")
            self.bar.setRange(0,54);self.bar.setValue(i)
            self.activity.setText(f"压缩对照   {i} / 54")
            self.lines.append((str(row["请求"]),row["场景"],row["方法"],self.size(row["上行字节"]),
                               self.ms(row["传输至确认毫秒"]),"—","通过"))
            self.draw_rows()
            if i==54:self.note("54 帧已完成。点击「数据审计」查看体积、耗时和小目标误差。")
        elif name=="mixed_start":
            self.erase.stop()
            self.running=data["mode"];self.answer.clear();self.question.clear();self.levels.clear()
            self.mode.setText({"paired":"配对回放","transport":"调度对照","window":"窗口对照","voice":"语音提问"}[self.running]+"   /   "+data["policy"])
            pure=self.running in ("transport","window")
            self.viewer.reset("传输检测中" if pure else "正在接收","仅校验输入，不调用模型" if pure else "接收语音和对应画面")
            if pure:
                self.question.setPlainText("内置图像与标准录音")
                self.answer.setPlainText("仅测传输")
            self.detail.setText("正在接收");self.metrics(None,None,None)
        elif name=="partial":self.question.setPlainText(data)
        elif name=="level":self.levels.feed(data)
        elif name=="photo":
            self.erase.stop()
            if not self.running:self.mode.setText("拍照提问")
            jpeg,question=data
            if jpeg is None:self.viewer.reset("纯语音","此轮未附画面")
            else:self.viewer.photo(jpeg)
            self.question.setPlainText(question)
            self.answer.clear();self.detail.setText("正在推理");self.metrics(None,None,getattr(jpeg,"sent_size",len(jpeg)) if jpeg is not None else 0)
        elif name=="text":
            self.answer.insertPlainText(data);self.answer.ensureCursorVisible();self.detail.setText("生成中")
        elif name in ("result","mixed"):
            both=name=="mixed"
            # 被动断线时后台会先释放任务会话，保留最后一轮的中断状态直到 offline。
            self.uncertain_task=both and data.get("语音入口")=="task" and data.get("结果")=="中断"
            mode=data["模式"] if both else ("bulk" if data["类别"]=="数据" else "photo")
            title,limit={"transport":("调度对照",80),"window":("窗口对照",20),"paired":("配对回放",100),"voice":("语音提问",1),
                         "bulk":("蓝牙测速",20),"photo":("拍照提问",1)}[mode]
            if mode!=self.last_mode or self.steps>=limit:self.steps=0
            self.last_mode=mode;self.steps+=1
            self.bar.setRange(0,limit);self.bar.setValue(self.steps)
            self.activity.setText(f"{title}   {self.steps} / {limit}" if limit>1 else title)
            r=data.get("松手至确认毫秒" if both else "手机收齐确认毫秒")
            f=data.get("松手至首字毫秒" if both else "手机首字毫秒")
            n=int(data.get("图片字节" if both else "载荷字节",0));total=n+int(data.get("音频字节",0))
            self.metrics(r,f,n,both,mode=="bulk")
            state=data["结果"];self.detail.setText("已完成" if state=="通过" else state)
            if mode=="bulk":
                self.mode.setText("蓝牙测速");self.viewer.reset("蓝牙测速","仅发送程序生成的字节")
                self.question.setPlainText("不使用相机或麦克风")
                self.answer.setPlainText(f'{float(data.get("含确认有效速率kbps",0)):.0f} kb/s' if state=="通过" else "—")
            if state!="通过":
                self.answer.setPlainText(data.get("错误") or state);self.levels.clear()
            protocol={"A":"A  顺序","B":"B  先入先出","C":"C  语音优先","D":"D  限窗"}
            strategy=protocol.get(data.get("策略"),"—")
            if mode=="window":strategy=f'D  {int(data["窗口字节"])//1024} KiB'
            if "帧型" in data:
                strategy=(data["策略"]+" · " if both else "")+data["帧型"]
                self.detail.setText(data["压缩方式"]+" · "+data["帧型"])
            if data.get("语音入口"):
                title={"chat":"普通语音","jarvis":"贾维斯","task":"Codex 任务"}[data["语音入口"]]
                if state=="通过" and data.get("配音结果") in ("合成失败","超时","未安装","无可朗读正文"):
                    state="仅文字";self.detail.setText("配音 · "+data["配音结果"])
                elif data.get("配音结果")=="已传输":
                    self.detail.setText(f'{data["角色音色"]} · {data["正文句数"]} 句正文已传输')
            self.lines.append((str(data["请求" if both else "请求编号"]),title,strategy,
                               self.size(total),self.ms(r),self.ms(f),state))
            self.draw_rows();self.running=""
            if mode=="voice" and data.get("语音识别"):
                cost=data.get("精听毫秒","")
                self.mode.setText(f'{title}   /   {data["语音识别"]}'+(f'   ·   {self.ms(cost)}' if cost!="" else ""))
            if mode in ("photo","voice"):self.erase.start(120000)
            if mode=="transport" and self.steps==limit:self.viewer.reset("调度对照结束","详细记录已保存到电脑")
            if mode=="window" and self.steps==limit:
                self.viewer.reset("窗口对照结束","点击「数据审计」查看各档窗口数据")
                self.note("20 轮完成，可在「数据审计」中复算四种窗口的真机结果。")
            if state=="取消":self.last_mode=None
    @staticmethod
    def ms(t):
        return "—" if t in (None,"") or float(t)<0 else f"{float(t):.1f} ms"
    @staticmethod
    def size(n):return "—" if n is None else f"{int(n)/1024:.1f} KiB"
    def metrics(self,r,f,n,mixed=False,bulk=False):
        for (k,lab),(title,value) in zip(self.numbers,[
            ("松手至确认" if mixed else "收齐确认",self.ms(r)),
            ("松手至首字" if mixed else "首字到达",self.ms(f)),
            ("测试载荷" if bulk else "图像大小",self.size(n))]):
            k.setText(title);lab.setText(value)
    def closeEvent(self,event):
        self.closed=True;self.stop("已退出")
        if self.speaker:self.speaker.close()
        self.vision.close();event.accept()

def startup(desk,warmup):
    from .视觉接口 import ApiError,saved_api
    try:config=saved_api(ROOT)
    except ApiError as exc:
        desk.note(str(exc))
        return
    if config is not None:
        desk.set_model(config)
        # API 模式的「测速一次」会对外发送题图，不能由启动参数触发。
        return
    if warmup:
        from .模型 import LLAMA,QWEN,VISION
        if all(p.is_file() for p in (LLAMA,QWEN,VISION)):QTimer.singleShot(60,desk.prepare)
        else:desk.note("未安装本地权重，可先点「本地模型 · 设置」切换Codex，或直接测速。")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--cpu",action="store_true");p.add_argument("--warmup",action="store_true")
    p.add_argument("--connect");p.add_argument("--wait",action="store_true")
    p.add_argument("--seconds",type=int,default=120)
    args=p.parse_args()
    app=QApplication([sys.argv[0]]);app.setStyle("Fusion")
    desk=Desk(args.cpu);startup(desk,args.warmup);desk.showNormal()
    if args.connect:QTimer.singleShot(100,lambda:desk.connect_named(args.connect,args.seconds if args.wait else 0))
    sys.exit(app.exec())

if __name__=="__main__":main()
