"""不调用在线模型。Java 运行手机真实的收发器，替换识别器、模型和合成器。"""

import io, json, socket, subprocess, shutil, threading, time
from pathlib import Path
import pytest
from PIL import Image
from 电脑端.多帧传输 import restore_voice, restore_group, VOICE_GROUP, ITEM
from 电脑端.传输 import serve
from 电脑端.语音交互 import Dialogue, Options, Sentences, speakable, BUTLER, NORMAL
from 电脑端.识图 import AnswerChoices, Vision
from 电脑端 import 混合传输

ROOT = Path(__file__).resolve().parents[1]


def picture(times=(970000, 1150000, 1750000), release=2000000):
    fp = io.BytesIO()
    Image.new("RGB", (240, 320), (200, 20, 0)).save(fp, "JPEG")
    image = fp.getvalue()
    return VOICE_GROUP.pack(b"NVT1", 320, len(times), 0, 1000000, 1030000, release) + b"".join(
        ITEM.pack(t, len(image)) + image for t in times
    )


def test_variable_and_times():
    p = restore_voice(picture(), 1000000)
    assert len(p.originals) == len(p.frames) == 3 and p.origin == 1030000 and p.times[-1] > p.origin
    assert p.originals[-1] == bytes(p)
    assert len(restore_voice(picture((1300000,)), 1000000).frames) == 1
    with pytest.raises(ValueError):
        restore_group(picture())
    for x in [
        picture(()),
        picture((1, 2, 3, 4)),
        picture((900000, 950000)),
        picture((950000, 1100000, 1100000)),
        picture((1000000, 2000001)),
        picture()[:-1],
        picture() + b"x",
        picture(release=20000000),
    ]:
        with pytest.raises(ValueError):
            restore_voice(x, 1000000)
    with pytest.raises(ValueError):
        restore_voice(picture(), 1000001)


class Speech:
    def __init__(self, *a, **kw):
        import queue

        self.q = queue.Queue()

    def finish(self):
        return "请给我讲个故事。"


class Brain:
    api = None
    cpu = True

    def __init__(self):
        self.called = []

    def ask(self, p, question):
        if not hasattr(p, "frames"):
            self.called.append(("photo", question))
            yield "桌上有一本书。"
            return
        self.called.append(("picture", len(p.frames), question))
        yield "看到三张图。"

    def chat(self, question, style, funny=False):
        self.called.append(("chat", question, funny, style))
        yield "你好。"
        yield "今天气温不错。"


class Tasks:
    def __init__(self, clarify=False):
        self.turns = []
        self.clarify = clarify

    def start(self):
        pass

    def run(self, text, photo, fresh, emit, cancel):
        self.turns.append((text, photo, fresh))
        emit("plan", "› 查看文件\n· 汇总结果")
        emit("progress", "正在查看指定文件")
        emit("approval", "等待电脑端审批")
        if self.clarify:
            from 电脑端.任务会话 import Decision
            form = Decision("Codex 追问", "", [
                dict(id="internal-id", question="需要哪个版本？", options=[dict(label="测试版")])
            ])
            emit("question", "需要哪个版本？\n请在电脑上回答追问")
            emit("decision", form)
            assert form.ready.wait(4)
            assert form.value == {"internal-id": {"answers": ["测试版"]}}
        emit("text", "收到。")

    def interrupt(self):
        pass

    def close(self):
        pass


def test_role_overrides_are_local_and_bounded(tmp_path):
    from 电脑端.任务会话 import TaskOptions

    options = Options(tasks=TaskOptions(tmp_path), speed=0.85)
    live = Dialogue(options)
    assert live.preferences({}) is options
    assert live.preferences({"voicePrefs": {}}) == options
    alternate = live.preferences({"voicePrefs": {"role": "九条裟罗", "speed": 110}})
    assert alternate.role == "九条裟罗" and alternate.butler == options.butler and alternate.speed == 1.1
    assert alternate.tasks is options.tasks and live.options is options
    for bad in (None, [], {"role": "未安装"}, {"butler": 1}, {"speed": True},
                {"speed": 74}, {"speed": 136}, {"tasks": True}, {"search": True}):
        with pytest.raises(ValueError):
            live.preferences({"voicePrefs": bad})


def test_choice_and_privacy():
    brain = Brain()
    service = Dialogue()
    service.tasks = Tasks()
    cancel = threading.Event()
    calls = []

    def emit(key, value):
        calls.append((key, value))

    args = dict(entry="task", mode="voice", picture=False, read=False, fresh=False)
    with pytest.raises(ValueError):
        service.validate(args)
    service.validate(dict(args, confirm=True))
    service.infer(args, None, "贾维斯，帮我创建文件。", None, emit, cancel)
    assert service.tasks.turns == [("贾维斯，帮我创建文件。", None, False)]
    service.infer(dict(args, entry="chat"), brain.ask, "贾维斯，帮我暖场。", None, emit, cancel)
    service.infer(dict(args, entry="chat"), brain.ask, "这是贾维斯吗？", None, emit, cancel)
    assert brain.called == [("chat", "帮我暖场。", True, BUTLER), ("chat", "这是贾维斯吗？", False, NORMAL)]
    assert len(service.tasks.turns) == 1
    for wrong in ("甲维斯", "叫维斯", "假维斯", "Jarvison", "Jarvis22"):
        service.infer(dict(args, entry="chat"), brain.ask, wrong, None, emit, cancel)
        assert brain.called[-1] == ("chat", wrong, False, NORMAL)
    service.infer(dict(args, entry="chat"), brain.ask, "Jarvis，讲个笑话。", None, emit, cancel)
    assert brain.called[-1] == ("chat", "讲个笑话。", True, BUTLER)
    assert "http" not in speakable("文档 https://example.com")
    assert "secret" not in speakable("位置 D:/secret/test.txt")
    assert "尾部" in speakable("句子末尾部")


@pytest.mark.parametrize("first, online, expected, attempts", [
    ([], False, "蓝色。", 2),
    ([" ", "。"], False, "蓝色。", 2),
    (["“", "蓝色", "”"], False, "“蓝色”", 1),
    ([], True, "", 1),
])
def test_voice_picture_retry(first, online, expected, attempts):
    photo = restore_voice(picture(), 1000000)
    calls, output = [], []

    class Camera(Vision):
        def ask(self, image, prompt):
            assert image is photo
            calls.append(prompt)
            yield from first if len(calls) == 1 else ["蓝色", "。"]

    vision = Camera()
    if online:
        vision.api = object()
    Dialogue().infer({"entry": "chat"}, vision.ask, "什么颜色", photo,
                     lambda kind, value: output.append(value), threading.Event())
    assert "".join(output) == expected and len(calls) == attempts
    if not online:
        assert calls == ["什么颜色"] * attempts


@pytest.mark.parametrize("failure", ["silent", "exception", "persistent"])
def test_role_retries_before_sending(monkeypatch, failure):
    import numpy as np
    from 电脑端 import 配音服务

    calls = []
    class Engine:
        def run(self, args):
            calls.append(args)
            if failure == "persistent" or (len(calls) == 1 and failure == "exception"):
                raise RuntimeError("推理失败")
            yield 16000, np.full(1600, 0 if len(calls) == 1 else 64, dtype=np.int16)

    monkeypatch.setattr(配音服务, "np", np, raising=False)
    monkeypatch.setattr(配音服务, "engine", Engine())
    monkeypatch.setattr(配音服务, "active", "派蒙")
    monkeypatch.setattr(配音服务, "reference", "平静-测试.wav")
    if failure == "persistent":
        with pytest.raises(RuntimeError):
            配音服务.synthesize("派蒙", "看不清。", 1.1)
    else:
        assert len(配音服务.synthesize("派蒙", "看不清。", 1.1)) == 3200
    assert len(calls) == 2 and calls[0]["parallel_infer"] and not calls[1]["parallel_infer"]
    assert all(c[k] == calls[0][k] for c in calls for k in ("ref_audio_path", "text", "speed_factor"))


def test_streaming_drops_progress():
    first = threading.Event()
    allow = threading.Event()

    def synth(role, text, rate):
        if text == "进度":
            first.set()
            allow.wait(2)
        return (b"Q" if text == "进度" else b"X") * 1600

    speech = Sentences(Dialogue(Options(), synth), True)
    try:
        speech.enqueue("进度", True)
        assert first.wait(2)
        speech.add("首句。")
        allow.set()
        assert speech.audio.get(timeout=2) == (False, b"X" * 1600)
        speech.end()
        assert speech.audio.get(timeout=2) is None
    finally:
        allow.set()
        speech.mute()


@pytest.mark.skipif(not shutil.which("javac"), reason="需要 JDK")
def test_java_voice(tmp_path, monkeypatch):
    src = ROOT / "手机端/app/src/main/java/campus/companion"
    subprocess.run(
        [
            "javac",
            "-encoding",
            "UTF-8",
            "-d",
            str(tmp_path),
            *[str(src / (k + ".java")) for k in ("Link", "Mixed", "VoiceFrames")],
            str(ROOT / "测试/VoiceCheck.java"),
        ],
        check=True,
        timeout=60,
    )
    monkeypatch.setattr(混合传输, "Speech", Speech)
    from 电脑端 import 语音
    monkeypatch.setattr(语音, "Speech", Speech)
    brain = Brain()
    choices = AnswerChoices(brain)
    roles = []

    def synth(role, text, speed):
        roles.append((role, text, speed))
        time.sleep(0.015)
        return bytes(range(256)) * 30

    from 电脑端.任务会话 import TaskOptions

    live = Dialogue(Options(tasks=TaskOptions(tmp_path)), synth)
    warmed = []
    synth.warm = lambda role, notify: warmed.append(role)
    live.tasks = Tasks(clarify=True)
    events = []
    with socket.socket() as host:
        host.bind(("127.0.0.1", 0))
        host.listen(1)
        host.settimeout(15)
        proc = subprocess.Popen(
            [
                "java",
                "-Dfile.encoding=UTF-8",
                "-cp",
                str(tmp_path),
                "campus.companion.VoiceCheck",
                str(host.getsockname()[1]),
                str(ROOT / "手机端/app/src/main/assets"),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            with host.accept()[0] as sock:
                sock.settimeout(8)
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                serve(
                    sock,
                    tmp_path,
                    brain.ask,
                    lambda k, v: events.append((k, v)),
                    choices=choices,
                    dialogue=live,
                )
            stdout, stderr = proc.communicate(timeout=10)
            assert proc.returncode == 0, (stdout, stderr)
            assert len(live.tasks.turns) == 1
            assert warmed == ["九条裟罗", "戴因斯雷布"]
            assert roles[:2] == [(r, "角色朗读已就绪。", 1.10) for r in ("九条裟罗", "戴因斯雷布")]
            assert roles[2] == ("九条裟罗", "桌上有一本书。", 1.10)
            checks = [v for k, v in events if k == "reply_audio"]
            assert len(checks) == 3 and all(v["静音检测"] and v["手机已装载"] for v in checks[:2])
            assert not checks[-1]["静音检测"] and checks[-1]["手机已装载"]
            assert all(speed == 1.10 for role, _, speed in roles if role in ("九条裟罗", "戴因斯雷布"))
            assert sum(1 for b in brain.called if b[0] == "picture") == 1
            assert [c[1] for c in brain.called if c[0] == "picture"] == [3]
            rows = [v for k, v in events if k == "mixed"]
            assert [row["结果"] for row in rows] == ["通过"] * 4 + ["取消", "通过", "通过"]
            assert rows[0]["图片字节"] == 0 and rows[1]["图片字节"] > 0
            assert rows[2]["角色音色"] == "戴因斯雷布" and rows[3]["角色音色"] == "九条裟罗"
            assert rows[3]["追问音频字节"] == 13 * 640
            assert all(row["追问音频字节"] == 0 for i, row in enumerate(rows) if i != 3)
            assert rows[6]["角色音色"] == "派蒙" and live.options.role == "派蒙"
            assert rows[4]["配音结果"] == "取消" and rows[5]["配音结果"] == "已静音"
            assert rows[6]["正文句数"] == 2 and rows[6]["配音结果"] == "已传输"
            assert all("请给我讲个故事" not in p.read_text("utf-8-sig") for p in tmp_path.glob("*.jsonl"))
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


@pytest.mark.parametrize("control,installed", [(True, True), (True, False), (False, True)])
def test_role_probe_handshake_and_recovery(tmp_path, control, installed):
    from 电脑端.传输 import Kind, send, receive

    def unavailable(*args):
        raise RuntimeError("模拟显存不足")

    brain = Brain()
    live = Dialogue(voice=unavailable if installed else None)
    events = []
    left, right = socket.socketpair()
    with left, right:
        left.settimeout(4)
        right.settimeout(4)
        thread = threading.Thread(
            target=serve, args=(left, tmp_path, brain.ask, lambda k, v: events.append((k, v))),
            kwargs={"choices": AnswerChoices(brain), "dialogue": live}, daemon=True
        )
        thread.start()
        hello = dict(model="Java 回环", sdk=22, android="test", routeChoice=1, dialogue=1)
        if control:
            hello["voiceControl"] = 1
        send(right, Kind.HELLO, data=json.dumps(hello).encode())
        k, r, i, body = receive(right)
        profile = json.loads(body)
        assert k == Kind.READY and profile["dialogue"] == 1
        assert bool(profile.get("voiceControl")) == (control and installed)
        if control and installed:
            send(right, Kind.SPEAK, data=json.dumps(dict(butler=False, voicePrefs={})).encode())
            assert receive(right) == (Kind.READY, 0, 0, b"")
            assert receive(right) == (Kind.DONE, 0, 0, b"")
            send(right, Kind.AUDIO_LOADED)
        send(right, Kind.PING)
        assert receive(right) == (Kind.PONG, 0, 0, b"")
        right.shutdown(socket.SHUT_RDWR)
        thread.join(2)
        assert not thread.is_alive() and not brain.called
        if control and installed:
            results = [v for k, v in events if k == "reply_audio"]
            assert len(results) == 1 and not results[0]["手机已装载"]


@pytest.mark.parametrize("phone,computer", [(False, True), (True, False)])
def test_older_peer_only_negotiates_baseline(tmp_path, phone, computer):
    from 电脑端.传输 import send, receive, Kind

    brain = Brain()
    config = AnswerChoices(brain)
    errors = []

    def worker(conn):
        try:
            serve(conn, tmp_path, brain.ask, choices=config, dialogue=Dialogue() if computer else None)
        except Exception as e:
            errors.append(e)

    left, right = socket.socketpair()
    with left, right:
        left.settimeout(4)
        right.settimeout(4)
        thread = threading.Thread(target=worker, args=(left,), daemon=True)
        thread.start()
        hello = dict(model="旧版本协商", sdk=28, android="test", routeChoice=1)
        if phone:
            hello["dialogue"] = 1
        send(right, Kind.HELLO, data=json.dumps(hello).encode())
        k, r, i, body = receive(right)
        assert k == Kind.READY and "dialogue" not in json.loads(body)
        send(right, Kind.PING)
        assert receive(right) == (Kind.PONG, 0, 0, b"")
        right.shutdown(socket.SHUT_RDWR)
        thread.join(2)
        assert not thread.is_alive() and not errors


def test_failure_preserves_text_and_mute_interrupts_packet(monkeypatch):
    from 电脑端 import 语音交互 as voice
    from 电脑端.传输 import send, receive, clock_us, Kind as K

    brain = Brain()
    real_send = voice.send
    transmitted = threading.Event()

    def delay(conn, k, *args, **kw):
        real_send(conn, k, *args, **kw)
        if k == K.SENTENCE:
            transmitted.wait(2)

    monkeypatch.setattr(voice, "send", delay)

    def synth(role, line, speed):
        if fail:
            raise RuntimeError()
        return b"A" * 60000

    meta = dict(entry="chat", picture=False, read=True)
    a, b = socket.socketpair()
    with a, b:
        a.settimeout(6)
        b.settimeout(6)
        for req, fail in enumerate((True, False), 1):
            result = []
            row = {"配音结果": "待处理", "进度句数": 0, "正文句数": 0}

            def run():
                result.append(
                    voice.reply(
                        a,
                        req,
                        meta,
                        Dialogue(Options(), synth),
                        brain.ask,
                        Speech(),
                        b"",
                        lambda *x: None,
                        threading.Event(),
                        lambda *a, **kw: None,
                        row,
                        clock_us(),
                        clock_us(),
                    )
                )

            t = threading.Thread(target=run, daemon=True)
            t.start()
            kinds = []
            answer = ""
            while True:
                k, r, i, body = receive(b)
                kinds.append(k)
                assert r == req
                if k == K.TEXT:
                    answer += body.decode()
                if k == K.SENTENCE:
                    send(b, K.MUTE, req)
                    transmitted.set()
                if k == K.VOICE_END:
                    break
            t.join(2)
            assert result and not t.is_alive() and result[0][0] == answer == "你好。今天气温不错。"
            assert K.TEXT_END in kinds and K.SOUND_END not in kinds and K.ERROR not in kinds
            if fail:
                assert row["配音结果"] == "合成失败" and K.PROGRESS in kinds
            else:
                assert row["配音结果"] == "已静音" and K.DROP_SOUND in kinds


def test_cancel_pending_task():
    from 电脑端.传输 import send, receive, clock_us, Kind as K
    from 电脑端.语音交互 import reply

    class Waiting(Tasks):
        def __init__(self):
            self.interrupted = threading.Event()

        def run(self, text, photo, fresh, emit, cancel):
            emit("progress", "正在查阅")
            cancel.wait(3)
            emit("text", "迟到消息")

        def interrupt(self):
            self.interrupted.set()

    live = Dialogue()
    live.tasks = Waiting()
    a, b = socket.socketpair()
    result = []
    with a, b:
        a.settimeout(4)
        b.settimeout(4)
        meta = dict(entry="task", fresh=False, picture=False, read=False)

        def work():
            result.append(
                reply(
                    a,
                    55,
                    meta,
                    live,
                    None,
                    Speech(),
                    b"",
                    lambda *x: None,
                    threading.Event(),
                    lambda *a, **kw: None,
                    {},
                    clock_us(),
                    clock_us(),
                )
            )

        t = threading.Thread(target=work, daemon=True)
        t.start()
        assert receive(b)[0] == K.VOICE_PROFILE
        assert receive(b)[0] == K.PROGRESS
        send(b, K.CANCEL, 55)
        t.join(3)
        assert result[0][3] and not result[0][0] and live.tasks.interrupted.is_set()
