"""现场语音专用。拍照、历史协议和复现实验不进入这条路径。"""

from dataclasses import dataclass, replace
import hashlib, queue, re, select, struct, threading, time
from .传输 import Kind as K, send, receive, clock_us
from .任务会话 import TaskSession, TaskOptions, Interrupted
from .在线问答 import OnlineError
from .多帧传输 import restore_voice
from .手机追问 import PhoneForm, REPLIES
from .识图 import Vision

NORMAL = "你是中文语音助手。直接回答用户口述的问题，不重复提问或指令。要求只说结果时仅输出结果。用简短自然的口语回答，不调用工具，不声称执行了现实操作。"
BUTLER = (
    "你是冷静的中文管家贾维斯。曲解主人话里的一个词，一本正经地宣布荒唐的虚构结果。"
    "只说一两句中文台词，把包袱留到句末。不要追问、解释或实际执行操作。"
)


@dataclass(frozen=True)
class Options:
    tasks: TaskOptions | None = None
    role: str = "派蒙"
    butler: str = "奥兹"
    speed: float = 1.0


class Dialogue:
    def __init__(self, options=Options(), voice=None):
        self.options = options
        self.voice = voice
        self.tasks = TaskSession(options.tasks) if options.tasks else None
        self.task_error = None

    def offer(self):
        if self.tasks:
            try:
                self.tasks.start()
            except Exception:
                self.tasks.close()
                self.task_error = "无法启动 Codex 任务服务，普通语音仍可使用"
                self.tasks = None
        return dict(
            dialogue=1,
            tasks=int(self.tasks is not None),
            segments=int(self.voice is not None),
            character=self.options.role,
            butler=self.options.butler,
            taskWrite=bool(self.tasks and self.options.tasks.writable),
            taskSearch=bool(self.tasks and self.options.tasks.search),
        )

    def close(self):
        if self.tasks:
            self.tasks.close()

    def preferences(self, meta):
        """每轮独立快照。只允许覆盖已安装的声音和播放速度，保留电脑端的任务配置。"""
        defaults = self.options
        if "voicePrefs" not in meta:
            return defaults
        from .角色朗读 import ROLES

        value = meta["voicePrefs"]
        if type(value) is not dict or set(value) - {"role", "butler", "speed"}:
            raise ValueError("角色选项无效")
        role = value.get("role", defaults.role)
        butler = value.get("butler", defaults.butler)
        if role not in ROLES or butler not in ROLES:
            raise ValueError("角色音色不可用")
        speed = value.get("speed", round(defaults.speed * 100))
        if type(speed) is not int or not 75 <= speed <= 135:
            raise ValueError("语速超出范围")
        return replace(defaults, role=role, butler=butler, speed=speed / 100)

    def validate(self, meta):
        if meta.get("mode") != "voice" or meta.get("entry") not in ("chat", "task", "jarvis"):
            raise ValueError("语音入口无效")
        if any(type(meta.get(k)) is not bool for k in ("picture", "read", "fresh")):
            raise ValueError("语音开关无效")
        if meta["entry"] == "task":
            if not self.tasks or meta.get("confirm") is not True:
                raise ValueError("未启用或未确认任务会话")
        elif meta["fresh"]:
            raise ValueError("仅任务入口可新建会话")

    def infer(self, meta, ask, question, photo, emit, cancel):
        # 模式取自手机。仅在语音入口检查句首称呼。
        if meta["entry"] == "task":
            emit("route", "Codex 任务")
            self.tasks.run(question, photo, meta["fresh"], emit, cancel)
            return
        # 不把相近人名或同音错字当成指令。识别不准时可使用手机手动开关。
        invocation = re.match(
            r"^\s*(?:贾维斯|jarvis(?![a-z0-9_]))[\s，,。！!：:、]*", question, re.I
        )
        funny = meta["entry"] == "jarvis" or invocation is not None
        if funny:
            emit("butler", True)
        target = getattr(ask, "__self__", None)
        if photo is None or funny:
            if not hasattr(target, "chat"):
                raise RuntimeError("此模型尚未支持纯语音")
            utterance = question[invocation.end() :] if invocation else question
            stream = target.chat(utterance or "贾维斯", BUTLER if funny else NORMAL, funny)
        elif isinstance(target, Vision) and target.api is not None:
            offsets = [round((x - photo.origin) / 1000) for x in photo.times]
            hint = (
                f"附图依次采于录音起点后 {offsets} 毫秒，负数表示按下前。只描述实际可见内容，不推测图间经过。"
            )
            stream = ask(photo, hint + question)
        else:
            stream = iter(ask(photo, question))
            if isinstance(target, Vision) and target.api is None:
                # 本地图像模型偶尔只给出空白或标点。等到首个有效字符再发，避免重试时重复播报。
                prefix = ""
                for value in stream:
                    if cancel.is_set():
                        return
                    prefix += value or ""
                    if re.search(r"\w", prefix):
                        emit("text", prefix)
                        break
                else:
                    if cancel.is_set():
                        return
                    stream = ask(photo, question)
        for value in stream:
            if cancel.is_set():
                return
            if value:
                emit("text", value)


_QUOTED = re.compile(
    r"(?:文件|文档|日志|命令|附件|代码|原文|全文)(?:的)?(?:完整)?(?:内容|正文|全文|输出|原文)"
    r"|(?:以下|如下|下面).{0,12}(?:原文|全文|正文|输出|内容)|(?:^|\n)\s*第\s*\d+\s*行"
    r"|(?:file contents?|command output|full text)\s*[:：]", re.I)


def public_progress(text, *, structured=False):
    """只显示公开短消息。过滤代码块、疑似密钥与长编码串。"""
    if not structured and len(text.strip().splitlines()) > 1:
        return "正在处理资料，内容请在电脑查看。"
    text = re.sub(r"(?s)" + chr(96) + r"{3}.*?(?:" + chr(96) + r"{3}|$)", "", text)
    text = re.sub(
        r"(?i)(?:sk-|gh[pousr]_|Bearer\s+)[a-z0-9_./+=-]{6,}|[a-zA-Z0-9_/-]{48,}", "〔已隐藏〕", text
    )
    text = re.sub(
        r"(?i)(?:password|api[_-]?key|access[_-]?token|密钥|密码)\s*[=:：]\s*[^\s，。；]+", "〔已隐藏〕", text
    )
    if _QUOTED.search(text):
        return "正在处理资料，内容请在电脑查看。"
    return text.strip()[:860]


def spoken_update(text, *, step=False):
    """只朗读短的执行状态。计划中的自由文本或不明来源片段仍可在屏幕查看。"""
    if (len(text)>54 or re.search(r"[\n\r<>={}\[\]“”「」‘’\"'：:\x60]|已隐藏|第\s*\d+\s*行", text)
            or _QUOTED.search(text) or len(re.findall("[。？！]", text))>1):
        return ""
    if re.fullmatch(r"(?:网页搜索|文件变更|命令执行|工具调用)(?:已完成|未成功)[。]?",text):
        return text
    if step and re.fullmatch(r"(?:阅读|检查|核对|整理|汇总|分析|对比|比较|生成|准备|搜索|测试|验证|查看|修复)[\u4e00-\u9fff]{1,18}。?", text):
        return "正在" + text
    if re.match(r"^(?:(?:我|助手)?(?:正在|正在进行|开始|已完成|已找到|在检查|在核对|在整理)|等待电脑端审批)",text):
        return text
    return ""


def speakable(text):
    text = re.sub(r"(?s)" + chr(96) + r"{3}.*?(?:" + chr(96) + r"{3}|$)", "", text)
    text = re.sub(chr(96) + "[^" + chr(96) + "]*" + chr(96), "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    # 路径可以有空格，终止于明确的句读或引号，避免只删除第一个单词。
    text = re.sub(r"""(?i)(?:(?<![a-z])[a-z]:[\\/]|\\\\|(?:^|[\s（(])(?:~|\.\.?)?/|(?<=[\u4e00-\u9fff])/(?=[\w.-]+/))[^，。；！？、\n\r\t"'”』」）)]*"""," ",text)
    text = re.sub(r"(?i)(?:https?://|www\.)[^，。；！？、\s]*|(?:/[^/\s]+){2,}|[#*_~>|]", " ", text)
    text = re.sub(r"(?i)(?<![a-z0-9_-])[a-z0-9_-]+(?:\.[a-z0-9_-]+)*\.(?:com|org|net|edu|gov|cn|io)(?![a-z0-9_-])(?:/[^\s，。；！？]*)?", " ", text)
    return " ".join(text.split())


class Sentences:
    """合成线程只排队，唯一的蓝牙写入方负责顺序与取消。"""

    def __init__(self, dialogue, enabled, options=None):
        self.dialogue = dialogue
        self.options = options if options is not None else dialogue.options
        self.role = self.options.role
        self.final = False
        self.closed = threading.Event()
        self.pending = queue.Queue()
        self.audio = queue.Queue(maxsize=4)
        self.fragment = ""
        self.seen = set()
        self.finished = not enabled
        self.enabled = enabled
        self.silenced = False
        self.code = False
        if enabled:
            threading.Thread(target=self._worker, daemon=True, name="分句合成").start()

    def _put(self, item):
        while not self.closed.is_set():
            try:
                self.audio.put(item, timeout=0.1)
                return
            except queue.Full:
                continue

    def _worker(self):
        try:
            while not self.closed.is_set():
                try:
                    item = self.pending.get(timeout=0.2)
                except queue.Empty:
                    continue
                if item is None:
                    break
                progress, text = item
                if self.final and progress:
                    continue
                pcm = self.dialogue.voice(self.role, text, self.options.speed)
                if not pcm or len(pcm) > 16000 * 2 * 60 or len(pcm) % 2:
                    raise ValueError("语音长度错误")
                if not progress or not self.final:
                    self._put((progress, pcm))
        except Exception:
            self._put(("error", None))
        finally:
            self._put(None)

    def enqueue(self, line, progress=False):
        if not self.enabled or self.closed.is_set():
            return
        if not progress:
            # 跳过可能跨增量到达的代码块和只供屏幕显示的长路径。
            chunks = line.split(chr(96) * 3)
            kept = []
            for i, s in enumerate(chunks):
                if i:
                    self.code = not self.code
                if not self.code:
                    kept.append(s)
            line = " ".join(kept)
        clean = speakable(line).strip()
        if not clean or not re.search(r"\w", clean):
            return
        if progress:
            clean = re.split("[。！？\n]", clean)[0][:54]
            if not clean or self.final or clean in self.seen or self.pending.qsize() > 1:
                return
            self.seen.add(clean)
        for i in range(0, len(clean), 90):
            self.pending.put((progress, clean[i : i + 90]))

    def add(self, text):
        self.final = True
        if not self.enabled:
            return
        self.fragment += text
        while m := re.search(r"[。？！；\n]|[!?](?=\s)|[.](?=\s)", self.fragment):
            self.enqueue(self.fragment[: m.end()])
            self.fragment = self.fragment[m.end() :]

    def end(self):
        if self.fragment:
            self.enqueue(self.fragment)
        self.fragment = ""
        self.pending.put(None)

    def mute(self):
        self.closed.set()
        self.silenced = True
        self.finished = True


def reply(conn, req, meta, dialogue, ask, speech, image, event, stopped, record, row, ready, start):
    """主线程串行写包。合成和推理均不能阻塞 CANCEL、进度与正文。"""
    out = queue.Queue()

    def emit(k, v):
        if stopped.is_set():
            if k == "decision":
                v.resolve(None)
            return
        out.put((k, v))

    def generate():
        try:
            photo = restore_voice(image, meta["start"]) if meta["picture"] else None
            if photo is not None and (photo.origin, photo.release) != (meta["origin"], meta["release"]):
                raise ValueError("语音与画面不属于同一录音区间")
            transcript = speech.finish()
            if stopped.is_set():
                return
            if not transcript.strip():
                raise ValueError("未听清问题，请重新说一次")
            emit("input", (transcript, photo, clock_us()))
            dialogue.infer(meta, ask, transcript, photo, emit, stopped)
            emit("end", None)
        except Interrupted:
            emit("error", "任务已中止，请核对已执行操作")
        except (OnlineError, ValueError) as exc:
            emit("error", str(exc)[:160])
        except Exception:
            emit("error", "本轮处理失败，请查看工作台并检查服务状态")

    options = dialogue.preferences(meta)
    form = PhoneForm(emit, getattr(speech, "enhanced", False)) if meta.get("phoneInput") and meta["entry"] == "task" else None
    talk = Sentences(dialogue, meta["read"] and dialogue.voice is not None, options)
    seq = 0
    count = 0
    serial = 0
    answer = ""
    active_step = ""
    problem = ""
    text_done = False
    packets = iter(())
    sending = False
    is_progress = False
    spoken = 0
    restored = None
    transcript = ""
    canceled = False
    until = time.monotonic() + (1260 if meta["entry"] == "task" else 155)

    def status(value, kind=K.PROGRESS):
        nonlocal seq
        event("progress", value)
        for pos in range(0, len(value), 900):
            send(conn, kind, req, seq, value[pos : pos + 900].encode())
            seq += 1

    def frames(flag, pcm, index):
        header = struct.pack("!BI", int(flag), len(pcm)) + hashlib.sha256(pcm).digest()
        yield K.SENTENCE, index, header
        for i in range(0, len(pcm), 2048):
            yield K.SOUND, i // 2048, pcm[i : i + 2048]
        yield K.SOUND_END, index, b""

    def clear_notice():
        nonlocal talk, sending, packets, serial, is_progress
        if talk.final or talk.finished:
            return
        talk.mute()
        talk = Sentences(dialogue, True, options)
        if sending:
            send(conn, K.DROP_SOUND, req, spoken)
        packets = iter(())
        serial = spoken
        sending = is_progress = False

    threading.Thread(target=generate, daemon=True, name="现场语音").start()
    try:
        send(conn, K.VOICE_PROFILE, req, data=(talk.options.role + "\n" + talk.options.butler).encode())
        if meta["read"] and not dialogue.voice:
            row["配音结果"] = "未安装"
            status("角色语音未就绪，本轮保留文字")
        while True:
            if select.select([conn], [], [], 0)[0]:
                k, r, i, b = receive(conn)
                if form and r == req and k in REPLIES:
                    form.receive(k, i, b)
                    continue
                if r != req or i or b or k not in (K.CANCEL, K.MUTE):
                    raise ValueError("语音控制消息无效")
                if k == K.CANCEL:
                    canceled = True
                    stopped.set()
                    if dialogue.tasks and meta["entry"] == "task":
                        dialogue.tasks.interrupt()
                    break
                talk.mute()
                row["配音结果"] = "已静音"
            if form and form.decision and form.decision.ready.is_set():
                clear_notice()
                send(conn, K.FORM_CLOSED, req, form.token)
                form.close()
            if not text_done and time.monotonic() > until:
                stopped.set()
                if dialogue.tasks and meta["entry"] == "task":
                    dialogue.tasks.interrupt()
                key, val = "error", "等待任务超时，请在电脑核对结果"
            elif text_done:
                key = None
            else:
                try:
                    key, val = out.get_nowait()
                except queue.Empty:
                    key = None
            if form and key == "question":
                # 等同一原生请求的结构化字段，避免重复提问或泄露敏感表单。
                continue
            if form and key == "decision" and val.kind == "Codex 追问":
                payload = form.open(val, public_progress)
                event("decision", val)
                clear_notice()
                if payload:
                    prompts = [q["question"] for q in val.questions]
                    status("\n".join(prompts), K.ALERT)
                    send(conn, K.ASK_FORM, req, form.token, payload)
                    talk.enqueue(prompts[0], True)
                else:
                    status("请在电脑上回答追问", K.ALERT)
                    talk.enqueue("请在电脑上回答追问", True)
                continue
            if key == "draft" and form:
                data = form.draft(*val)
                if data:
                    send(conn, K.FORM_DRAFT, req, form.token, data)
            elif key == "input":
                transcript, restored, when = val
                row["识别定稿毫秒"] = round((when - start) / 1000, 3)
                record("ASR_FINAL", stamp=when)
                event("photo", (restored, transcript))
                model_start = clock_us()
                record("MODEL_START", stamp=model_start)
            elif key == "butler":
                row["语音入口"] = "jarvis"
                talk.role = talk.options.butler
                status("贾维斯 · " + talk.role)
            elif key in ("progress", "plan", "question", "approval"):
                clean = public_progress(val, structured=key in ("plan", "question"))
                if key == "plan":
                    active_step = next((s[2:] for s in clean.splitlines() if s.startswith("› ")), "")
                urgent = key in ("question", "approval")
                if urgent:
                    clear_notice()
                if clean:
                    status(clean, K.ALERT if urgent else K.PLAN if key == "plan" else K.PROGRESS)
                    if key in ("progress", "approval"):
                        talk.enqueue(spoken_update(clean, step=clean == active_step), True)
                    elif key == "question":
                        talk.enqueue("请在电脑上回答追问", True)
            elif key in ("route", "decision"):
                event(key, val)
            elif key == "text" and val and (count or val.strip()):
                if not count:
                    row["模型首字毫秒"] = round((clock_us() - model_start) / 1000, 3)
                    record("FIRST_TEXT")
                for at in range(0, len(val), 900):
                    send(conn, K.TEXT, req, count, val[at : at + 900].encode())
                    count += 1
                answer += val
                event("text", val)
                talk.add(val)
            elif key in ("end", "error") and not text_done:
                if key == "error" or not count or not re.search(r"\w", answer):
                    problem = val or "未收到有效回答，请重新提问"
                    talk.mute()
                    if row["配音结果"] == "待处理":
                        row["配音结果"] = "正文失败"
                    send(conn, K.ERROR, req, data=problem.encode())
                send(conn, K.TEXT_END, req, count)
                record("TEXT_END", count)
                text_done = True
                talk.end()
                until = time.monotonic() + 120
            if key is not None:
                continue
            if talk.silenced or (is_progress and talk.final):
                if sending:
                    send(conn, K.DROP_SOUND, req, spoken)
                    sending = False
                packets = iter(())
                serial = spoken
                is_progress = False
            part = next(packets, None)
            if part:
                k, i, b = part
                send(conn, k, req, i, b)
                if k == K.SENTENCE:
                    sending = True
                if k == K.SOUND_END:
                    if not spoken:
                        row["首句发出毫秒"] = round((clock_us() - ready) / 1000, 3)
                    row["进度句数" if is_progress else "正文句数"] += 1
                    row["角色音色"] = talk.role
                    record("PROGRESS_AUDIO" if is_progress else "ANSWER_AUDIO", spoken)
                    spoken += 1
                    sending = False
                continue
            if not talk.finished:
                if text_done and time.monotonic() > until:
                    row["配音结果"] = "超时"
                    talk.mute()
                    status("语音等待超时，文字已保留")
                    continue
                try:
                    item = talk.audio.get_nowait()
                except queue.Empty:
                    item = False
                if item is None:
                    talk.finished = True
                elif item:
                    flag, pcm = item
                    if flag == "error":
                        row["配音结果"] = "合成失败"
                        status("角色合成不可用，已保留文字")
                        talk.mute()
                    elif not (flag and talk.final):
                        is_progress = flag
                        packets = frames(flag, pcm, serial)
                        serial += 1
                    continue
            if text_done and talk.finished:
                break
            select.select([conn], [], [], 0.015)
        if not canceled:
            send(conn, K.VOICE_END, req, spoken)
            if row["配音结果"] == "待处理":
                row["配音结果"] = "已传输" if row["正文句数"] else "无可朗读正文"
        return answer, problem, count, canceled, transcript, restored
    finally:
        talk.mute()
        stopped.set()
        if form:
            row["追问音频字节"] = form.volume
            if form.decision:
                form.decision.resolve(None)
            form.close()
