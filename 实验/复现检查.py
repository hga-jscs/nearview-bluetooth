"""只读取公开样例，用可选的本机模型做一次静音检查。"""
import argparse
import json
from statistics import mean, median
import shutil
import sys

from .核对结果 import ASSETS, ROOT, V, check, read, validate_visual, validate_assets
from 电脑端.视频解码 import support


def check_compression():
    folder = ROOT / "开发说明/第一轮结果"
    rows = read(folder / "多帧时间.csv")
    summary = read(folder / "多帧汇总.csv")
    check(len(rows) == len({r["请求"] for r in rows}) == 246, "首轮请求缺失或重复")
    check(all(sum(json.loads(r["各帧字节"])) + 20 + 12 * int(r["帧数"]) == int(r["总字节"])
              for r in rows), "多帧载荷与各帧大小不一致")
    check({s["方法"] for s in summary} == {"整图 JPEG", "背景复用", "自适应"}, "三种压缩对照不齐")
    for s in summary:
        group = [r for r in rows if r["压缩"] == s["方法"]]
        check(len(group) == int(s["次数"]) == 82, "压缩对照轮数不符")
        check(round(mean(int(r["总字节"]) for r in group), 1) == float(s["平均字节"]), "平均载荷不符")
        for col in ("收齐", "首字", "全文", "编码", "含准备首字"):
            value = median(float(r[col + "毫秒"]) for r in group)
            check(abs(value - float(s[col + "中位毫秒"])) < .00051, f"{col}时间不符")
    print("首轮多帧对照已按 246 条记录核对载荷和时间中位数。")


def check_local():
    from 电脑端.离线检查 import LocalOnly
    from 电脑端.识图 import Vision
    from 电脑端.语音 import warm_speech
    from 电脑端.精听 import transcribe
    from 电脑端.自然朗读 import generate
    from 电脑端.模型 import QWEN, VISION
    from 电脑端.安装视觉 import WEIGHTS, verify
    from 电脑端.安装语音 import NAME, DIGEST, MODEL, fingerprint
    LocalOnly().start()
    frozen = json.loads((V / "固定配置.json").read_text("utf8"))
    for path, size, digest in WEIGHTS:
        verify(path, size, digest)
        if digest != {QWEN: frozen["weights"], VISION: frozen["projection"]}[path]:
            raise ValueError("本地模型与原实验配置不一致")
    v = Vision()
    try:
        answer = "".join(v.ask((ASSETS / "q01.jpg").read_bytes(), "画面里有什么？")).strip()
        if not answer:
            raise RuntimeError("本地模型未返回文字")
        print(f"本地视觉已响应（{v.model.device}），使用第 1 题的合成图。")
    finally:
        v.close()
    if fingerprint(MODEL / NAME) != DIGEST:
        raise ValueError("Vosk 模型与固定版本不一致")
    warm_speech()
    if not transcribe((ASSETS / "q01.pcm").read_bytes()):
        raise RuntimeError("SenseVoice 未返回文字")
    if not generate("离线朗读已就绪。"):
        raise RuntimeError("MeloTTS 未生成音频")
    print("Vosk 已加载，SenseVoice 已转写合成提问，MeloTTS 已静音合成。")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--local", action="store_true", help="完整安装后，额外检查离线视觉和语音")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 11) or sys.maxsize <= 2**32:
        raise RuntimeError("需要 Python 3.11 x64")
    labels = validate_visual()
    assets = validate_assets()
    from .实验计划 import ACTIONS, schedule
    for tier,total in (("short",696),("standard",1740),("full",1840),("extra",65)):
        plus=tier=="extra"
        jobs=schedule(dict(tier=tier,minutes=0,voice=plus,role=plus),assets)
        check(sum(ACTIONS[j["模块"]][1] for j in jobs)==total,"无人值守实验排期不符")
    print("无人值守计划已核对短版、标准版、含问答版和两项扩展。")
    print(f"冻结题库 {len(labels)} 题，三档图像与逐题判分一致。已核对手机素材 {len(assets)} 份。")
    check_compression()
    if support() != 3:
        raise RuntimeError("电脑端视频解码器未齐，请重新运行安装开发环境.cmd")
    print("电脑端 H.264、H.265 解码器可用。手机编码能力需连接后确认。")
    if not shutil.which("javac"):
        print("未发现 javac，将跳过 Java 互操作测试。需要时安装 JDK 17 并将 bin 加入 PATH。")
    if args.local:
        check_local()


if __name__ == "__main__":
    main()
