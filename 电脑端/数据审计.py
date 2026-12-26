"""只读审计视图。优先在内存复算有原始日志的批次，公开样例明确标记。"""
from dataclasses import dataclass
from pathlib import Path
import os
import threading

from PySide6.QtCore import Qt,Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QDialog,QTableWidget,QTableWidgetItem,QHeaderView,
    QAbstractItemView,QButtonGroup,QProgressBar)
from .工作台 import button,card,label,stack,badge,Devices,BLUE,MUTED,GREEN,INK,STYLE
from .压缩实验 import verify,COUNT
from 实验.核对结果 import read,process,record_files

ROOT=Path(__file__).resolve().parents[1]
TITLES=("压缩","窗口","调度","配对")
METRICS={
    "多帧":("各组平均图像载荷","平均字节",1024,"KiB"),
    "对时":("对时偏移区间半宽 · 中位数","半宽中位毫秒",1,"ms"),
    "能耗":("连续问答期间整机平均功率","问答瓦",1,"W"),
    "朗读":("合成时间 · 中位数","合成中位毫秒",1,"ms"),
    "环境噪声":("原始录音与两种 0 dB 噪声 · 答题正确率","正确率%",1,"%"),
    "朗读对照":("各音色合成时间 · 中位数","合成中位毫秒",1,"ms"),
    "多帧理解":("首字时间 · 中位数","首字中位毫秒",1,"ms"),
    "关键帧对照":("500 ms 间隔 · 半秒事件覆盖率","半秒事件覆盖%",1,"%"),
    "图像处理":("640 px · 答题正确率","正确率%",1,"%"),
    "现场":("回答首字 · 中位数","首字中位毫秒",1,"ms"),
    "语音":("本机问答 · 答对数","答对",1,"题"),
    "压缩":("图像传输总量","图像总字节",1024,"KiB"),
    "窗口":("松手至收齐确认 · 中位数","确认中位毫秒",1,"ms"),
    "调度":("松手至收齐确认 · 各条件中位数","确认中位毫秒",1,"ms"),
    "配对":("松手至回答首字 · 中位数","首字中位毫秒",1,"ms")
}
NOTES={
    "多帧":"对照组按相同的采集时间戳匹配，预热不进汇总。拍照从开始发送计时，语音从松手计时。图中最多列出前四组。",
    "对时":"前八次测量取偏移区间交集，最后一次独立复核。留出中间轮复算插值残差，用于评价相邻轮次的一致性，无法据此确定绝对时钟精度。",
    "能耗":"仅估算手机电池端。每次增量用问答与持续取景的功率差乘问答时长，再除以完成次数。负值表示未检出增耗。",
    "朗读":"播放调用记录的是手机启动音频播放的时刻。静音检测只验证装载，未测扬声器起声。",
    "环境噪声":"固定 50 张题图，9 条合成提问，每类噪声取 3 个片段。下表列出全部强度。同图同转写复用模型回答。",
    "朗读对照":"合成在电脑内存完成。每种音色 4 类文本各 3 次，首轮样音保存在原始文件夹。复听转写仅供排查。",
    "多帧理解":"变化色卡分别追问第一和最后一帧。640 像素每种问法 4 题，960 像素每种问法仅 1 题。不含蓝牙时间。",
    "关键帧对照":"4 个合成场景，时间覆盖取 61 个事件结束时刻，表示帧中能否采到该事件。未测模型理解和真机延迟。",
    "图像处理":"在接收端对相同的题图处理，每种条件 50 题。用原始回答重新判分，不计蓝牙传输。",
    "现场":"语音从松手开始，拍照从手机发送开始。两种时间分别统计。验收不保存现场问答内容。",
    "语音":"本机文件对照，50 张题图共用 9 条不同的合成提问。精听耗时只计二次转写。",
    "压缩":"每种方式各 18 帧，含首次整图和场景切换。小目标误差为变化区域的平均绝对像素误差，越小越好。",
    "窗口":"同一份 120 KiB 图片和 1 秒音频，采用 D 策略，每档 5 轮。时间单位为毫秒。",
    "调度":"40 / 120 KiB 图片与 1 / 3 秒音频，每格重复 5 次。A 顺序，B 先入先出，C 语音优先，D 语音优先并限窗。",
    "配对":"50 道固定题，每题走 A、D 两种策略。首字计时截至手机收到第一段有效文字，不含扬声器起声。"
}


@dataclass
class Batch:
    name:str
    kind:str
    path:Path
    summary:list
    details:list
    state:str
    note:str

    @property
    def title(self):
        location=self.summary[0]["链路"] if self.summary else self.path.parent.name
        return f"{self.kind}    /    {location}    /    {self.name}"


def collect_batches(root):
    batches=[]
    labels={r["编号"]:r for r in read(ROOT/"视觉测试/题库.csv")}
    assets={r["文件"]:r for r in read(ROOT/"实验/回放清单.csv")}
    for folder in (root/"联测记录",root/"接口记录",root/"本机检查"):
        if not folder.exists():continue
        for path in folder.glob("现场验收-*/现场逐轮.csv"):
            from .现场记录 import check_logs,summarize,verify as verify_field
            key=path.parent.name.removeprefix("现场验收-")
            rows=[]
            try:
                rows=read(path)
                complete=verify_field(rows)
                check_logs(path.parent,rows)
                batches.append(Batch(key,"现场",path,summarize(rows),rows,"四轮完成" if complete else "未完成",
                    "已与原表核对批次、字节和手机计时。判分只保留结果，无法回看现场照片或回答。"))
            except (ValueError,KeyError,IndexError,TypeError,OSError) as exc:
                batches.append(Batch(key,"现场",path,[],rows,"需检查",str(exc)))
        for path in sorted(record_files(folder,"*-压缩逐帧.csv")):
            name=path.name.removesuffix("-压缩逐帧.csv")
            rows=[]
            try:
                rows=read(path)
                if len(rows)<COUNT:
                    batches.append(Batch(name,"压缩",path,[],rows,"未完成",f"已收到 {len(rows)} / 54 帧，不计入完整对照。"))
                    continue
                summary=verify(rows)
                existing=path.with_name(name+"-压缩汇总.csv")
                if existing.exists() and read(existing)!=[{k:str(v) for k,v in r.items()} for r in summary]:
                    raise ValueError("保存的汇总与逐帧复算结果不一致")
                batches.append(Batch(name,"压缩",path,summary,rows,"逐帧复核","已核对输入摘要、序列、引用与计时，按逐帧数据复算。"))
            except (ValueError,KeyError,IndexError,TypeError,OSError,ArithmeticError) as exc:
                batches.append(Batch(name,"压缩",path,[],rows,"需检查",str(exc)))
        for path in sorted(record_files(folder,"*-混合.csv")):
            name=path.name.removesuffix("-混合.csv")
            computed={}
            try:
                rows=read(path)
                if not any(r["模式"] in ("paired","transport","window") for r in rows):continue
                process(path,labels,assets,lambda p,rs:computed.update({p:rs}))
                for kind in TITLES[1:]:
                    found=False
                    for item,summary in computed.items():
                        if not item.name.endswith(kind+"汇总.csv"):continue
                        found=True
                        key=item.name.removesuffix("-"+kind+"汇总.csv")
                        detail=item.with_name(key+"-"+kind+("逐题" if kind=="配对" else "逐轮")+".csv")
                        state="双端复核"
                        note="已按请求编号核对两端事件、分片字节、发送顺序和计时。"
                        for output in (item,detail):
                            if output.exists() and read(output)!=[{k:str(v) for k,v in r.items()} for r in computed[output]]:
                                state="需检查";note="现有表格与原始日志不一致，以下显示复算值。"
                        batches.append(Batch(key,kind,path,summary,computed[detail],state,note))
                    mode={"窗口":"window","调度":"transport","配对":"paired"}[kind]
                    partial=[r for r in rows if r["模式"]==mode]
                    if partial and not found:
                        batches.append(Batch(name,kind,path,[],partial,"未完成","未找到完整实验组，保留逐轮记录。"))
            except (ValueError,KeyError,IndexError,TypeError,OSError,ArithmeticError) as exc:
                batches.append(Batch(name,"日志",path,[],[],"需检查","批次仍在写入或校验失败。"+str(exc)[:120]))
        for kind in TITLES:
            for path in record_files(folder,"*-"+kind+"汇总.csv"):
                key=path.name.removesuffix("-"+kind+"汇总.csv")
                if kind=="压缩":
                    if path.with_name(key+"-压缩逐帧.csv").exists():continue
                elif path.with_name(key.split("-第")[0]+"-混合.csv").exists():continue
                detail=path.with_name(key+"-"+kind+("逐题" if kind=="配对" else "逐轮")+".csv")
                try:
                    summary=read(path)
                    if summary and "链路" in summary[0]:
                        batches.append(Batch(key,kind,path,summary,read(detail) if detail.exists() else [],
                            "仅汇总","未附两端事件日志，以下表格仅供查阅。"))
                except (ValueError,OSError):continue
    from 实验.语音对照 import verify as verify_speech
    folders=list((root/"本机检查").glob("语音对照-*/语音汇总.csv"))
    sample=root/"开发说明/语音对照/语音汇总.csv"
    if not folders and sample.exists():folders.append(sample)
    for path in folders:
        key="随附样例" if path==sample else path.parent.name.removeprefix("语音对照-")
        try:
            table,rows=verify_speech(path.parent,labels,assets)
            batches.append(Batch(key,"语音",path,table,rows,"逐题复核",
                "未走蓝牙。已按录音摘要去重，复算转写差异和两组回答判分。"))
        except (ValueError,KeyError,IndexError,TypeError,OSError,ArithmeticError) as exc:
            batches.append(Batch(key,"语音",path,[],[],"需检查",str(exc)))
    from .实测复核 import collect
    batches.extend(collect(root,Batch))
    return sorted(batches,key=lambda b:(b.path.is_relative_to(root/"联测记录") or b.path.is_relative_to(root/"在线记录"),b.name,bool(b.summary)),reverse=True)


class Audit(QDialog):
    loaded=Signal(object)
    def __init__(self,parent,root):
        super().__init__(parent)
        self.setWindowTitle("近景助手  ·  数据审计")
        self.resize(974,673);self.setMinimumSize(760,525)
        self.root=Path(root);self.batches=[];self.busy=False
        self.setStyleSheet(STYLE+"""
            QDialog {background:#F2F5FB;}
            QTableWidget {background:white;alternate-background-color:#F6F8FC;border:none;
                font-size:13px;selection-background-color:#E0E9FF;selection-color:#19347D;}
            QHeaderView::section {border:0;background:#EEF3FC;color:#43597E;padding:8px;font-weight:600;}
            QPushButton:checked {background:#304FE0;color:white;border-color:#304FE0;}
        """)
        outer=stack(self,True,12,(21,19,21,19))
        top=stack();outer.addLayout(top)
        top.addWidget(label("数据审计",23,INK,True))
        self.state=label("");top.addWidget(self.state);top.addStretch()
        self.queue=button("无人值守结果",self.queue_results,"light");top.addWidget(self.queue)
        self.queue.setToolTip("打开最新一次真机实验摘要，若仍在运行则打开其记录目录")
        self.open=button(" 原始文件",self.reveal,"","folder");top.addWidget(self.open)
        self.reload=button(" 重新核对",self.refresh,"light","refresh");top.addWidget(self.reload)
        self.picker=Devices();self.picker.setMinimumHeight(41)
        self.picker.setAccessibleName("选择实验批次");self.picker.currentIndexChanged.connect(self.render)
        outer.addWidget(self.picker)
        panel,summary=card((18,12,18,12),8);outer.addWidget(panel)
        self.caption=label("",14,INK,True);summary.addWidget(self.caption)
        self.bars=[]
        for i in range(4):
            line=stack(spacing=12);summary.addLayout(line)
            title=label("",13,INK,True);title.setFixedWidth(144)
            bar=QProgressBar();bar.setRange(0,1000);bar.setTextVisible(False);bar.setFixedHeight(9)
            bar.setStyleSheet("QProgressBar::chunk {background:"+[BLUE,"#4392C6",GREEN,"#9467D3"][i]+";border-radius:4px;}")
            value=label("",13,INK,True);value.setAlignment(Qt.AlignRight);value.setFixedWidth(120)
            line.addWidget(title);line.addWidget(bar,1);line.addWidget(value)
            self.bars.append((title,bar,value))
        self.note=label("",13,MUTED);self.note.setWordWrap(True);summary.addWidget(self.note)
        box,body=card((14,11,14,11),9);outer.addWidget(box,1)
        menu=stack();body.addLayout(menu)
        self.tabs=QButtonGroup(self)
        for i,text in enumerate(("汇总","逐条记录")):
            b=button(text,lambda checked=False:self.fill())
            b.setCheckable(True);menu.addWidget(b);self.tabs.addButton(b,i)
        self.tabs.button(0).setChecked(True)
        menu.addStretch()
        self.count=label("",13,MUTED);menu.addWidget(self.count)
        self.grid=QTableWidget()
        self.grid.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.grid.setShowGrid(False);self.grid.setAlternatingRowColors(True)
        self.grid.verticalHeader().hide()
        self.grid.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.grid.horizontalHeader().setMinimumSectionSize(78)
        self.grid.verticalHeader().setDefaultSectionSize(33)
        body.addWidget(self.grid,1)
        self.footer=label("",12,MUTED);self.footer.setWordWrap(True);outer.addWidget(self.footer)
        self.loaded.connect(self.accept_results,Qt.QueuedConnection)

    def refresh(self):
        if self.busy:return
        self.busy=True;self.reload.setEnabled(False)
        badge(self.state,"正在复算","wait")
        previous=self.picker.currentText()
        def work():
            try:result=collect_batches(self.root)
            except Exception as e:result=str(e)[:130]
            try:self.loaded.emit((previous,result))
            except RuntimeError:pass
        threading.Thread(target=work,daemon=True).start()

    def accept_results(self,data):
        previous,result=data
        self.busy=False;self.reload.setEnabled(True)
        self.batches=result if isinstance(result,list) else []
        self.picker.blockSignals(True);self.picker.clear()
        self.picker.addItems([b.title for b in self.batches])
        idx=self.picker.findText(previous)
        if idx>=0:self.picker.setCurrentIndex(idx)
        self.picker.blockSignals(False)
        self.render()
        if isinstance(result,str):
            self.note.setText(result);badge(self.state,"需检查","bad")

    def current(self):
        i=self.picker.currentIndex()
        return self.batches[i] if 0<=i<len(self.batches) else None

    def render(self,*args):
        batch=self.current()
        self.open.setEnabled(bool(batch))
        for line in self.bars:
            for widget in line:widget.hide()
        if not batch:
            self.caption.setText("暂无实验批次");self.note.setText("请先在手机端的实验页完成一组对照。")
            badge(self.state,"等待数据","idle");self.footer.clear()
        else:
            badge(self.state,batch.state,"bad" if batch.state=="需检查" else "ok" if "复核" in batch.state or batch.state=="四轮完成" else "idle")
            self.note.setText(NOTES.get(batch.kind,"") if batch.summary else batch.note)
            self.footer.setText(batch.note if batch.summary else batch.path.name)
            self.caption.setText(batch.kind+"记录")
            if batch.summary:
                title,key,scale,unit=METRICS[batch.kind]
                data=batch.summary
                if batch.kind=="环境噪声":data=[r for r in data if r["信噪比dB"] in ("无","0")]
                if batch.kind=="关键帧对照":data=[r for r in data if r["间隔毫秒"]==500]
                if batch.kind=="图像处理":data=[r for r in data if str(r["长边"])=="640"]
                if batch.kind=="调度":
                    data=[r for r in data if str(r["设定KiB"])=="120" and str(r["语音秒"])=="1"]
                    title="松手至收齐确认 · 120 KiB / 1 秒 · 中位数"
                self.caption.setText(title+"    /    "+batch.summary[0]["链路"])
                try:
                    values=[float(r[key])/scale if r.get(key,"")!="" else None for r in data]
                    if any(v is not None and not 0<=v<1e12 for v in values):raise ValueError()
                except (ValueError,TypeError):
                    values=[]
                    badge(self.state,"需检查","bad")
                    self.note.setText("指标格式异常，请检查原始表格。")
                high=100 if unit=="%" else 50 if batch.kind=="语音" else max([v for v in values if v is not None]+[.001])
                for widgets,r,value in zip(self.bars,data,values):
                    tag,bar,num=widgets
                    tag.setText(str(r.get("方法") or r.get("策略") or (str(r.get("窗口KiB"))+" KiB")))
                    bar.setValue(round(1000*(value or 0)/high))
                    num.setText((f"{value:.0f} / 50 题" if unit=="题" else f"{value:,.2f} {unit}") if value is not None else "—")
                    for widget in widgets:widget.show()
        self.tabs.button(0).setEnabled(bool(batch and batch.summary))
        self.tabs.button(1).setEnabled(bool(batch and batch.details))
        self.tabs.button(0 if not batch or batch.summary else 1).setChecked(True)
        self.fill()

    def fill(self):
        batch=self.current()
        rows=(batch.summary if self.tabs.checkedId()==0 else batch.details) if batch else []
        self.grid.clear();self.grid.setRowCount(len(rows))
        self.count.setText(f"{len(rows)} 条    ·    横向滚动查看更多")
        fields=[k for k in dict.fromkeys(k for row in rows for k in row) if k not in ("链路","批次","机型")]
        if batch and batch.kind=="语音":
            priority=("方法","答对","读错","看不清","不同录音","逐字一致","字错率百分比","精听中位毫秒",
                      "编号","类别","参考答案","Vosk回答","SenseVoice回答","Vosk判定","SenseVoice判定","问题","Vosk","SenseVoice")
            fields=[k for k in priority if k in fields]+[k for k in fields if k not in priority]
        self.grid.setColumnCount(len(fields));self.grid.setHorizontalHeaderLabels(fields)
        for i,row in enumerate(rows):
            for j,key in enumerate(fields):
                text=str(row.get(key,""))
                cell=QTableWidgetItem(text or "—");cell.setToolTip(text)
                cell.setTextAlignment(Qt.AlignCenter)
                if text in ("通过","答对"):cell.setForeground(QColor(GREEN))
                if text in ("失败","读错","中断"):cell.setForeground(QColor("#B04526"))
                self.grid.setItem(i,j,cell)
        self.grid.scrollToTop();self.grid.horizontalScrollBar().setValue(0)

    def reveal(self):
        batch=self.current()
        if batch:os.startfile(str(batch.path.parent))

    def queue_results(self):
        from .实验队列 import output_root
        root=output_root(True)
        latest=max((p.parent for p in root.glob("*-*-*/检查点.json")),default=None)
        if latest is None:
            self.state.setText("暂无真机队列记录")
            return
        page=latest/"实验摘要.html"
        os.startfile(str(page if page.is_file() else latest))
