"""需要本地模型、精听、角色朗读和 JDK。仅使用合成录音及项目内的测试素材。"""

from pathlib import Path
import sys, subprocess, socket, time, tempfile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from 电脑端.识图 import Vision, AnswerChoices
from 电脑端.语音交互 import Dialogue, Options
from 电脑端.角色朗读 import Speaker
from 电脑端.传输 import serve
from 电脑端.精听 import transcribe

scratch = tempfile.TemporaryDirectory(prefix="nearview-voice-")
test = Path(scratch.name)
src = root / "手机端/app/src/main/java/campus/companion"
subprocess.run(
    [
        "javac",
        "-encoding",
        "UTF-8",
        "-d",
        str(test),
        *[str(src / (k + ".java")) for k in ("Link", "Mixed", "VoiceFrames")],
        str(root / "测试/VoiceCheck.java"),
    ],
    check=True,
)
speaker = Speaker()


def speak(role, text, speed):
    print("\n待朗读", role, repr(text), flush=True)
    try:
        return speaker(role, text, speed)
    except Exception:
        import traceback

        traceback.print_exc()
        raise


speak.warm = speaker.warm
vision = Vision(cpu="--cpu" in sys.argv)
choices = AnswerChoices(vision)
events = []


def display(name, body):
    if name == "voice_warm":
        print("角色预热", body, flush=True)
    if name == "reply_audio":
        print("静音检测" if body["静音检测"] else "拍照朗读",
              body["音色"], body["音频字节"], "字节", flush=True)
    if name in ("photo", "progress", "mixed"):
        print(
            name,
            (
                body[1]
                if name == "photo"
                else (
                    body
                    if name == "progress"
                    else (body["结果"], body["松手至首字毫秒"], body["松手至全文毫秒"])
                )
            ),
            flush=True,
        )
    if name == "mixed":
        events.append((body["结果"], body["配音结果"], body["语音入口"], body["角色音色"]))
        print("分段传输", events[-1], body["正文句数"], body["首句发出毫秒"], flush=True)
    if name == "text":
        print(body, end="", flush=True)


try:
    for name, text in [
        ("warm", "你好，今天过得怎么样？"),
        ("chat", "请问三加五等于几？只说结果。"),
        ("jarvis", "贾维斯，帮我争取一点时间。"),
    ]:
        t = time.perf_counter()
        data = speaker("九条裟罗", text, 1.0)
        print(
            name,
            "合成",
            round(time.perf_counter() - t, 2),
            "音频时长",
            len(data) / 32000,
            "识别",
            transcribe(data),
            flush=True,
        )
        (test / (name + ".pcm")).write_bytes(data)
    print("本地模型", vision.warmup(), flush=True)
    with socket.socket() as host:
        host.bind(("127.0.0.1", 0))
        host.settimeout(10)
        host.listen()
        command = [
            "java",
            "-Dfile.encoding=UTF-8",
            "-cp",
            str(test),
            "campus.companion.VoiceCheck",
            str(host.getsockname()[1]),
            str(root / "手机端/app/src/main/assets"),
            str(test),
        ]
        proc = subprocess.Popen(command, stdout=subprocess.PIPE)
        with host.accept()[0] as sock:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.settimeout(200)
            serve(
                sock,
                test,
                vision.ask,
                display,
                choices=choices,
                enhanced=True,
                dialogue=Dialogue(Options(role="九条裟罗"), speak),
            )
        print(proc.communicate(timeout=10)[0].decode("utf8"), flush=True)
        assert proc.returncode == 0
    assert events == [
        ("通过", "已传输", "chat", "九条裟罗"),
        ("通过", "已传输", "jarvis", "奥兹"),
        ("通过", "已传输", "chat", "九条裟罗"),
    ]
    print("本地语音回环通过")
finally:
    choices.close()
    vision.close()
    speaker.close()
    scratch.cleanup()
