"""从正式 CSV 逐题查看原始 JPEG、模型作答和判分。只读取文件，不调用模型。"""
import csv,sys,os
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap,QPainter,QShortcut,QKeySequence
from PySide6.QtWidgets import QApplication,QMainWindow,QWidget,QStackedWidget,QSizePolicy
from .工作台 import ROOT,Devices,STYLE,BLUE,INK,GREEN,MUTED,stack,icon,button,label,card,badge
SOURCE=ROOT/"视觉测试"
WIDTHS=("320","640","960")

def load(name):
    with (SOURCE/name).open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))

class Snapshot(QWidget):
    def __init__(self):
        super().__init__()
        self.frame=QPixmap();self.setMinimumSize(130,126);self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("点击查看输入图的原始尺寸");self.full=False
    def change(self,path):
        self.path=path;self.frame=QPixmap(str(path));self.update()
    def mouseReleaseEvent(self,e):
        if e.button()==Qt.LeftButton:
            from PySide6.QtWidgets import QDialog,QScrollArea,QVBoxLayout,QLabel
            dlg=QDialog(self);dlg.setWindowTitle("输入图  ·  "+self.path.parent.name+" 像素")
            content=QLabel();content.setPixmap(self.frame);content.adjustSize()
            scroll=QScrollArea();scroll.setWidget(content);scroll.setAlignment(Qt.AlignCenter)
            layout=QVBoxLayout(dlg);layout.addWidget(scroll)
            dlg.resize(min(820,self.frame.width()+72),min(self.screen().availableGeometry().height()-94,self.frame.height()+72))
            dlg.exec()
    def paintEvent(self,e):
        p=QPainter(self);p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(),Qt.white)
        if not self.frame.isNull():
            ratio=self.devicePixelRatioF();v=self.frame.scaled(round(self.width()*ratio),round(self.height()*ratio),Qt.KeepAspectRatio,Qt.SmoothTransformation)
            v.setDevicePixelRatio(ratio)
            p.drawPixmap(round((self.width()-v.width()/ratio)/2),round((self.height()-v.height()/ratio)/2),v)
        p.end()


class BluetoothComparison(QWidget):
    """仅读取审核通过的蓝牙配对逐题表，不在这里启动或改变实验。"""
    def __init__(self):
        super().__init__()
        self.rows={};self.path=None;self.group={}
        frames=stack(self,spacing=14)
        image,box=card((15,13,15,13),8);frames.addWidget(image,9)
        head=stack();box.addLayout(head);head.addWidget(label("640 px",18,INK,True));head.addStretch()
        self.bytes=label("",12,MUTED);head.addWidget(self.bytes)
        self.picture=Snapshot();box.addWidget(self.picture,1)
        self.delta=label("",15,BLUE,True);self.delta.setAlignment(Qt.AlignCenter);box.addWidget(self.delta)
        for policy,method in (("A","顺序传输"),("D","语音优先 · 限窗")):
            shell,col=card((16,14,16,14),8);frames.addWidget(shell,11)
            line=stack();col.addLayout(line)
            line.addWidget(label(policy+"   "+method,16,INK,True));line.addStretch()
            rate=label("",13,BLUE,True);line.addWidget(rate)
            col.addWidget(label("语音识别",12,MUTED))
            transcript=label("",15,INK);transcript.setWordWrap(True)
            transcript.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
            transcript.setTextInteractionFlags(Qt.TextSelectableByMouse)
            col.addWidget(transcript)
            col.addSpacing(2)
            line=stack();col.addLayout(line)
            line.addWidget(label("模型回答",12,MUTED));line.addStretch()
            verdict=label("");line.addWidget(verdict)
            answer=label("",20,INK,True);answer.setWordWrap(True)
            answer.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
            answer.setTextInteractionFlags(Qt.TextSelectableByMouse)
            col.addWidget(answer)
            col.addStretch()
            strip=QWidget();strip.setStyleSheet("QWidget#timings {background:#F2F6FE;border-radius:12px;}")
            strip.setObjectName("timings");col.addWidget(strip)
            metrics=stack(strip,True,5,(12,10,12,10));times={}
            for k in ("确认","首字","全文"):
                row=stack();metrics.addLayout(row)
                row.addWidget(label("松手至"+k,13,MUTED));row.addStretch()
                value=label("",17 if k=="首字" else 13,BLUE if k=="首字" else INK,True)
                row.addWidget(value);times[k]=value
            self.group[policy]=(rate,transcript,verdict,answer,times)

    def refresh(self,questions,folder=ROOT/"联测记录"):
        # 文件名以批次的起始时间开头。旧批次保留在各自的结果目录。
        expected={r["编号"]:(r["问题"],r["参考答案"]) for r in questions}
        self.path=None;self.rows={}
        for path in sorted(folder.rglob("*-配对逐题.csv"),key=lambda p:p.name,reverse=True):
            # 发布包或其他开发副本可含已签收的同名结果，不能跨项目归入当前记录。
            if any((parent/".git").exists() or (parent/"手机端").is_dir() and (parent/"电脑端").is_dir()
                   for parent in path.parents if parent!=folder and folder in parent.parents):continue
            try:
                summary=load(path.with_name(path.name.replace("配对逐题","配对汇总")))
                if len(summary)!=2 or {(r["链路"],r["策略"],r["题数"]) for r in summary}!={("蓝牙","A","50"),("蓝牙","D","50")}:continue
                data=load(path)
                if len(data)!=50 or {r["编号"]:(r["问题"],r["参考答案"]) for r in data}!=expected:continue
                if len({r[p+"请求"] for p in "AD" for r in data})!=100:continue
                for r in data:
                    for p in "AD":
                        for col in ("回放识别","回放回答","判定"):
                            if p+col not in r:raise KeyError(col)
                        for k in ("确认","首字","全文"):
                            t=r[p+"松手至"+k+"毫秒"]
                            if t:float(t)
                    if r["D减A松手至首字毫秒"]:float(r["D减A松手至首字毫秒"])
                self.rows={r["编号"]:r for r in data};self.path=path;break
            except (OSError,KeyError,ValueError,csv.Error):
                continue
        return self.path is not None

    def change(self,n,subset):
        if n not in self.rows:return
        r=self.rows[n]
        path=SOURCE/"640"/(n+".jpg")
        self.picture.change(path);self.bytes.setText(f"{path.stat().st_size:,} 字节")
        delta=r["D减A松手至首字毫秒"]
        if delta:
            delta=float(delta)
            msg=f"首字快 {abs(delta):.1f} ms"
            self.delta.setText(("D " if delta<0 else "A ")+msg if delta else "两组首字相同")
        else:self.delta.setText("缺少配对时间")
        for policy,(rate,transcript,verdict,answer,times) in self.group.items():
            correct=sum(self.rows[q["编号"]][policy+"判定"]=="答对" for q in subset)
            rate.setText(f"答对 {correct} / {len(subset)}")
            transcript.setText(r[policy+"回放识别"] or "无有效识别")
            answer.setText(r[policy+"回放回答"] or "未回答")
            state=r[policy+"判定"];badge(verdict,state,"ok" if state=="答对" else "idle" if state=="看不清" else "bad")
            for k,view in times.items():
                value=r[policy+"松手至"+k+"毫秒"]
                view.setText(f"{float(value):,.1f} ms" if value else "—")

class Review(QMainWindow):
    def __init__(self):
        super().__init__();self.setWindowTitle("近景助手  ·  50 题视觉测试")
        self.setWindowIcon(icon("brand"));self.setStyleSheet(STYLE)
        self.setMinimumSize(855,573)
        size=self.screen().availableGeometry()
        self.resize(min(1100,size.width()-36),min(792,size.height()-58))
        self.results={(r["编号"],r["长边"]):r for r in load("逐题.csv")}
        self.questions=load("题库.csv")
        self.category="全部";self.filtered=[]
        page=QWidget();page.setObjectName("root");self.setCentralWidget(page)
        body=stack(page,True,13,(22,16,22,17))
        top=stack();body.addLayout(top);logo=label("");logo.setPixmap(icon("brand").pixmap(39,39))
        top.addWidget(logo);top.addWidget(label("视觉测试",22,INK,True))
        self.subtitle=label("50 张合成题图",13,MUTED);top.addWidget(self.subtitle);top.addStretch()
        self.tabs=[button("三档图像",lambda:self.switch(0)),button("蓝牙回放",lambda:self.switch(1))]
        for tab in self.tabs:top.addWidget(tab)
        top.addSpacing(5);top.addWidget(button(" 原始结果",self.open_folder,"","folder"))
        controls=stack(spacing=9);body.addLayout(controls)
        self.filters=[]
        for name in ("全部","颜色位置","编号文字","计数"):
            b=button(name,lambda checked=False,k=name:self.select(k));self.filters.append(b);controls.addWidget(b)
        controls.addStretch();self.prev=button("上一题",lambda:self.step(-1));controls.addWidget(self.prev)
        self.picker=Devices();self.picker.setAccessibleName("题号");self.picker.setMinimumWidth(128);self.picker.setFixedHeight(38)
        self.picker.currentIndexChanged.connect(self.change);controls.addWidget(self.picker)
        self.next=button("下一题",lambda:self.step(1));controls.addWidget(self.next)
        QShortcut(QKeySequence("Left"),self,activated=lambda:self.step(-1))
        QShortcut(QKeySequence("Right"),self,activated=lambda:self.step(1))
        lead,p=card((16,12,16,12));body.addWidget(lead);line=stack();p.addLayout(line)
        self.title=label("",17,INK,True);self.title.setWordWrap(True);line.addWidget(self.title,1)
        self.expected=label("",16,BLUE,True);line.addWidget(self.expected)
        self.pages=QStackedWidget();body.addWidget(self.pages,1)
        visual=QWidget();self.pages.addWidget(visual)
        frames=stack(visual,spacing=14);self.panels={}
        for side in WIDTHS:
            shell,p=card((16,13,16,13),8);frames.addWidget(shell,1);top=stack();p.addLayout(top)
            top.addWidget(label(side+" px",19,INK,True));top.addStretch()
            rate=label("",13,BLUE,True);top.addWidget(rate)
            photo=Snapshot();p.addWidget(photo,1)
            line=stack();p.addLayout(line);raw=label("",18,INK,True);raw.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
            line.addWidget(raw,1);result=label("");line.addWidget(result)
            timing=label("",13,MUTED);p.addWidget(timing)
            self.panels[side]=(photo,raw,result,timing,rate)
        self.paired=BluetoothComparison();self.pages.addWidget(self.paired)
        note=stack();body.addLayout(note);self.info=label("",12,MUTED);note.addWidget(self.info)
        note.addStretch();self.hint=label("",12,MUTED);note.addWidget(self.hint)
        self.select("全部");self.switch(0)
    def open_folder(self):
        folder=self.paired.path.parent if self.pages.currentIndex()==1 and self.paired.path else SOURCE
        os.startfile(str(folder))
    def switch(self,index):
        if index==1 and not self.paired.refresh(self.questions):
            self.hint.setText("暂无完整的蓝牙配对结果，实验完成后请先运行汇总实验。")
            return
        self.pages.setCurrentIndex(index)
        for i,b in enumerate(self.tabs):
            b.setObjectName("go" if i==index else "")
            b.style().unpolish(b);b.style().polish(b)
        if index==0:
            self.subtitle.setText("50 张合成题图   /   150 次推理")
            self.info.setText("Qwen3-VL 2B    ·    JPEG 质量 70    ·    固定文字问题")
            self.hint.setText("点击题图放大    /    方向键切题    /    首字耗时不含蓝牙")
        else:
            self.subtitle.setText("50 组配对   /   100 次回放")
            self.info.setText("真机蓝牙    ·    同图同录音    ·    D 窗口 4 KiB")
            self.hint.setText("文字首字计时    /    批次 "+self.paired.path.name.removesuffix("-配对逐题.csv"))
        self.change(self.picker.currentIndex())
    def step(self,n):
        k=self.picker.currentIndex()+n
        if 0<=k<self.picker.count():self.picker.setCurrentIndex(k)
    def select(self,category):
        for b in self.filters:
            b.setObjectName("go" if b.text()==category else "");b.style().unpolish(b);b.style().polish(b)
        self.category=category;self.filtered=[r for r in self.questions if category in ("全部",r["类别"])]
        self.picker.blockSignals(True);self.picker.clear()
        for r in self.filtered:self.picker.addItem(f'{r["编号"]}  ·  {r["任务"]}')
        self.picker.blockSignals(False)
        for side,(_,_,_,_,rate) in self.panels.items():
            n=sum(self.results.get((r["编号"],side),{}).get("判定")=="答对" for r in self.filtered)
            rate.setText(f"答对 {n} / {len(self.filtered)}")
        self.change(0)
    def change(self,k):
        if k<0:return
        target=self.filtered[k];n=target["编号"]
        self.prev.setEnabled(k>0);self.next.setEnabled(k+1<len(self.filtered))
        self.title.setText(target["问题"]);self.expected.setText("参考答案    "+target["参考答案"])
        if self.pages.currentIndex()==1:
            self.paired.change(n,self.filtered)
            return
        for side,(photo,raw,result,timing,rate) in self.panels.items():
            photo.change(SOURCE/side/(n+".jpg"))
            r=self.results.get((n,side),{});a=r.get("原始回答","") or "未回答"
            raw.setText(a);raw.setToolTip(a);status=r.get("判定","未运行")
            badge(result,status,"ok" if status=="答对" else "idle" if status=="看不清" else "bad")
            timing.setText(f'{int(r["字节"]):,} 字节     首字 {r["首字毫秒"] or "—"} ms' if r else "暂无数据")
if __name__=="__main__":
    app=QApplication([sys.argv[0]]);app.setStyle("Fusion");w=Review();w.show();sys.exit(app.exec())
