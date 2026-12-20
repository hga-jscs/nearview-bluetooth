"""数字卡在本机判分。没有图片、话音、提问或模型回答的持久副本。"""
import random
import re
from statistics import median
import csv
from .混合传输 import save_csv


def verdict(text, target):
    value = re.sub(r"[\s。！!.,，、：:‘’“”*\"']", "", text)
    value = value.translate(str.maketrans("零一二三四五六七八九", "0123456789"))
    return "答对" if value == target else "未命中"


class Trial:
    def __init__(self, folder):
        self.path = folder/"现场逐轮.csv"
        self.targets = random.SystemRandom().sample("0123456789", 4)
        self.rows = []
        self.index = 0
        self.epoch = 0
        self.connected = self.reconnected = False
        self.answer = ""

    @property
    def active(self):
        return self.connected and (self.index < 3 or self.index == 3 and self.reconnected)

    def connect(self):
        if self.connected:
            return
        self.epoch += 1
        self.connected = True
        self.reconnected = self.index == 3
        self.answer = ""

    def disconnect(self):
        self.connected = False
        self.answer = ""
        if self.index < 3:
            self.index = 0

    def receive(self, name, data):
        if not self.active:
            return
        if name in ("photo", "mixed_start"):
            self.answer = ""
        elif name == "text":
            self.answer += data
        elif name in ("mixed", "result"):
            voice = name == "mixed"
            if (voice and data["模式"] != "voice") or (not voice and data["类别"] != "照片"):
                self.answer = ""
                return
            complete = data["结果"] == "通过"
            target = self.targets[self.index]
            row = {"卡片":self.index+1, "连接":self.epoch,
                   "批次":data["批次" if voice else "连接批次"],
                   "请求":data["请求" if voice else "请求编号"],
                   "方式":"语音" if voice else "拍照", "目标":target, "结果":data["结果"],
                   "判定":verdict(self.answer, target) if complete else "未评分",
                   "计时起点":"松手" if voice else "手机发送",
                   "首字毫秒":data.get("松手至首字毫秒" if voice else "手机首字毫秒",""),
                   "全文毫秒":data.get("松手至全文毫秒" if voice else "手机全文毫秒",""),
                   "图像字节":data.get("图片字节" if voice else "收到字节",0),
                   "音频字节":data.get("音频字节",0),
                   "压缩方式":data.get("压缩方式","整图 JPEG" if complete else ""),
                   "帧型":data.get("帧型","整图" if complete else ""),
                   "语音识别":data.get("语音识别",""),"精听毫秒":data.get("精听毫秒","")}
            self.answer = ""
            save_csv(self.path, row)
            self.rows.append(row)
            if complete:
                self.index += 1
            return row


def summarize(rows):
    groups = []
    for mode in ("语音", "拍照"):
        group = [r for r in rows if r["方式"] == mode]
        if not group:
            continue
        returned = [r for r in group if r["结果"] == "通过"]
        times = [float(r["首字毫秒"]) for r in returned]
        groups.append({"链路":"蓝牙", "方法":mode, "计时起点":group[0]["计时起点"],
                       "尝试":len(group), "完整返回":len(returned),
                       "答对":sum(r["判定"] == "答对" for r in returned),
                       "首字中位毫秒":round(median(times),3) if times else ""})
    return groups


def verify(rows):
    """按连接、次序、两种手机计时口径核对。重连后必须是新批次和独立帧。"""
    expected, previous, seen, targets = 1, None, set(), {}
    third = None
    started = set()
    batches = {}
    for row in rows:
        batch = row["批次"]
        identity = (batch, row["请求"])
        if identity in seen:
            raise ValueError("重复请求")
        seen.add(identity)
        changed = previous != batch
        if changed:
            if batch in batches or (batches and int(row["连接"]) <= max(batches.values())):
                raise ValueError("重复使用旧连接")
            batches[batch] = int(row["连接"])
        if batches[batch] != int(row["连接"]):
            raise ValueError("连接编号变化")
        if not re.fullmatch("[0-9]", str(row["目标"])):
            raise ValueError("目标应为一个数字")
        if changed and expected < 4:
            expected = 1
        if expected > 4 or int(row["卡片"]) != expected:
            raise ValueError("卡片顺序不符")
        if expected == 4 and batch == third:
            raise ValueError("最后一张必须重新连接")
        if row["结果"] not in ("通过","取消","失败","中断"):
            raise ValueError("未知现场结果")
        if row["结果"] != "通过":
            if row["判定"] != "未评分":
                raise ValueError("不能给中断或取消的请求判分")
            previous = batch
            continue
        if batch not in started and row["帧型"] != "整图":
            raise ValueError("新连接的第一张必须完整传输")
        if (row["方式"],row["计时起点"]) not in (("语音","松手"),("拍照","手机发送")):
            raise ValueError("计时口径不同")
        if not 0 <= float(row["首字毫秒"]) <= float(row["全文毫秒"]) <= 180000:
            raise ValueError("手机计时错误")
        if row["判定"] not in ("答对","未命中") or int(row["图像字节"]) <= 0:
            raise ValueError("结果不完整")
        started.add(batch)
        targets[expected] = row["目标"]
        if expected == 3:
            third = batch
        previous = batch
        expected += 1
    if len(set(targets.values())) != len(targets):
        raise ValueError("目标卡片重复")
    return expected == 5


def check_logs(folder, rows):
    """只打开同一目录下约定格式的记录。等待重连时多发的请求不进入在屏卡片判分。"""
    logs = {}
    for r in rows:
        batch = r["批次"]
        if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9]{6}", batch):
            raise ValueError("无效批次")
        voice = r["方式"] == "语音"
        path = folder / (batch + ("-混合.csv" if voice else ".csv"))
        if path not in logs:
            with path.open(encoding="utf-8-sig", newline="") as fp:
                records = list(csv.DictReader(fp))
            index = {x["请求" if voice else "请求编号"]:x for x in records}
            if len(index)!=len(records):
                raise ValueError("原始记录请求号重复")
            logs[path] = index
        raw = logs[path][str(r["请求"])]
        if voice:
            if raw["模式"] != "voice" or raw["链路"] != "蓝牙":
                raise ValueError("混入非现场语音")
            fields = {"批次":"批次", "图像字节":"图片字节", "首字毫秒":"松手至首字毫秒",
                      "全文毫秒":"松手至全文毫秒", "音频字节":"音频字节",
                      "语音识别":"语音识别", "精听毫秒":"精听毫秒"}
        else:
            if raw["类别"] != "照片" or r["方式"] != "拍照":
                raise ValueError("混入非现场照片")
            fields = {"批次":"连接批次", "图像字节":"收到字节",
                      "首字毫秒":"手机首字毫秒", "全文毫秒":"手机全文毫秒"}
        fields["结果"] = "结果"
        for name, source in fields.items():
            if str(r[name]) != raw.get(source,""):
                raise ValueError("与原始记录不符 · "+name)
