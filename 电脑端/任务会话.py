"""一个蓝牙连接独占一个 Codex App Server。标准流不进入日志或手机。"""

from dataclasses import dataclass, field
from pathlib import Path
import json, os, queue, re, subprocess, tempfile, threading, time
from .在线问答 import executable as system_executable, OnlineError
from .安装任务工具 import EXE


def executable():
    return str(EXE) if EXE.is_file() else system_executable()


@dataclass(frozen=True)
class TaskOptions:
    folder: Path
    writable: bool = False
    search: bool = False

    def __post_init__(self):
        directory = Path(self.folder).resolve(strict=True)
        if not directory.is_dir() or directory == directory.parent:
            raise ValueError("请选择任务工作目录")
        object.__setattr__(self, "folder", directory)


@dataclass
class Decision:
    kind: str
    detail: str
    questions: list = field(default_factory=list)
    ready: threading.Event = field(default_factory=threading.Event)
    value: object = None
    guard: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def resolve(self, value):
        with self.guard:
            if not self.ready.is_set():
                self.value = value
                self.ready.set()


class Interrupted(Exception):
    pass


class TaskSession:
    """同一会话顺序执行。断线、失去回执时不重交 turn/start。"""

    def __init__(self, options, command=None):
        self.options = options
        self.command = command
        self.process = None
        self.serial = 0
        self.thread_id = None
        self.turn_id = None
        self.closed = threading.Event()
        self.lock = threading.RLock()
        self.write_lock = threading.RLock()
        self.controls = threading.Lock()
        self.pending = None
        self.interrupted = False
        self.history_lost = False

    def _send(self, packet):
        buf = (json.dumps(packet, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
        with self.write_lock:
            if not self.process or self.process.poll() is not None:
                raise OnlineError("Codex 进程已退出")
            self.process.stdin.write(buf)
            self.process.stdin.flush()

    def _start(self, method, params):
        with self.write_lock:
            self.serial += 1
            self._send(dict(id=self.serial, method=method, params=params))
            return self.serial

    def _next(self, limit, cancel):
        while time.monotonic() < limit:
            if self.closed.is_set() or cancel.is_set():
                raise Interrupted()
            try:
                msg = self.inbox.get(timeout=0.1)
            except queue.Empty:
                continue
            if msg is None:
                raise OnlineError("Codex 连接中断，执行状态未知，请先核对工作目录")
            return msg
        raise OnlineError("Codex 等待超时，执行状态未知")

    def _call(self, method, params, cancel, wait=35):
        if cancel.is_set() or self.closed.is_set():
            raise Interrupted()
        ident = self._start(method, params)
        deadline = time.monotonic() + wait
        early = []
        while True:
            # 已提交的 turn 必须先取得编号才能精确中止，绝不补交。
            msg = self._next(deadline, self.closed if method == "turn/start" else cancel)
            if "method" in msg:
                if method == "turn/start":
                    early.append(msg)
                elif "id" in msg:
                    self._reject(msg)
                continue
            if msg.get("id") != ident:
                continue
            if "error" in msg:
                raise OnlineError("Codex 未接受 " + method + "，请检查本机版本、登录与权限")
            return msg.get("result") or {}, early

    def start(self):
        with self.lock:
            if self.closed.is_set():
                raise Interrupted()
            if self.process and self.process.poll() is None:
                return
            if self.process:
                self._dispose()
                if self.thread_id:
                    self.thread_id = None
                    self.history_lost = True
            command = self.command or [
                executable(),
                "app-server",
                "--stdio",
                "-c",
                'model_reasoning_effort="low"',
                "-c",
                'service_tier="priority"',
                "-c",
                'approval_policy="on-request"',
                "-c",
                'web_search="' + ("live" if self.options.search else "disabled") + '"',
                "-c",
                'sandbox_mode="' + ("workspace-write" if self.options.writable else "read-only") + '"',
                "--disable",
                "multi_agent",
                "--disable",
                "apps",
                "--disable",
                "memories",
                "--disable",
                "image_generation",
            ]
            # 独立客户端不能继承启动工作台的另一份 Codex 进程身份、工具管道和会话。
            env = {
                k: v
                for k, v in os.environ.items()
                if not k.upper().endswith(("_API_KEY", "_TOKEN"))
                and k.upper() != "OPENAI_BASE_URL"
                and (not k.upper().startswith("CODEX_") or k.upper() == "CODEX_HOME")
            }
            proc = subprocess.Popen(
                command,
                cwd=self.options.folder,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self.process = proc
            box = self.inbox = queue.Queue()

            def read():
                try:
                    for line in proc.stdout:
                        msg = json.loads(line)
                        if not isinstance(msg, dict):
                            break
                        # 原始推理、工具输出、协议日志不缓存也不转发。
                        if msg.get("method") in (
                            "item/reasoning/textDelta",
                            "item/reasoning/summaryTextDelta",
                            "item/commandExecution/outputDelta",
                            "item/fileChange/outputDelta",
                            "turn/diff/updated",
                        ):
                            continue
                        box.put(msg)
                except (OSError, ValueError):
                    pass
                finally:
                    box.put(None)

            threading.Thread(target=read, daemon=True, name="任务事件").start()
            try:
                self._call(
                    "initialize",
                    {
                        "clientInfo": {"name": "nearview", "title": "近景助手", "version": "0.9.3"},
                        "capabilities": {"experimentalApi": False},
                    },
                    self.closed,
                )
                self._send({"method": "initialized"})
            except Exception:
                self._dispose()
                raise

    def _new(self, cancel):
        root = self.options.folder
        mode = "workspace-write" if self.options.writable else "read-only"
        response, _ = self._call(
            "thread/start",
            {
                "cwd": str(root),
                "sandbox": mode,
                "ephemeral": True,
                "approvalPolicy": "on-request",
                "approvalsReviewer": "user",
                "config": {"web_search": "live" if self.options.search else "disabled"},
            },
            cancel,
        )
        policy = response.get("sandbox", {})
        expected = "workspaceWrite" if self.options.writable else "readOnly"
        if (
            policy.get("type") != expected
            or response.get("approvalPolicy") != "on-request"
            or policy.get("networkAccess", False)
            or policy.get("writableRoots", [])
            or Path(response.get("cwd", "")).resolve() != root
            or response.get("approvalsReviewer", "user") != "user"
        ):
            raise OnlineError("Codex 实际工作目录或权限与设置不符，未派发")
        self.thread_id = response["thread"]["id"]
        self.history_lost = False

    def interrupt(self):
        with self.controls:
            pending = self.pending
            if pending:
                pending.resolve(None)
            if self.thread_id and self.turn_id and not self.interrupted:
                self.interrupted = True
                try:
                    self._start("turn/interrupt", dict(threadId=self.thread_id, turnId=self.turn_id))
                except (OSError, OnlineError, ValueError):
                    pass

    def _confirm_interrupt(self):
        # 仅收到本轮的终止事件后允许沿用 thread；否则要求用户核对后新开。
        deadline = time.monotonic() + 3
        try:
            while not self.closed.is_set():
                msg = self._next(deadline, self.closed)
                if "id" in msg and "method" in msg:
                    self._reject(msg)
                params = msg.get("params") or {}
                turn = params.get("turn") or {}
                if (
                    msg.get("method") == "turn/completed"
                    and params.get("threadId") == self.thread_id
                    and turn.get("id") == self.turn_id
                ):
                    return turn.get("status") == "interrupted"
        except (Interrupted, OnlineError, OSError, ValueError):
            pass
        return False

    def _dispose(self):
        with self.write_lock:
            proc = self.process
            self.process = None
        if not proc:
            return
        if proc.stdin:
            try:
                proc.stdin.close()
            except OSError:
                pass
        try:
            proc.wait(timeout=1.5)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2)
        if proc.stdout:
            proc.stdout.close()

    def close(self):
        self.closed.set()
        self.interrupt()
        with self.lock:
            self._dispose()

    def _reject(self, msg):
        self._send({"id": msg["id"], "error": {"code": -32601, "message": "Unsupported request"}})

    def _decision(self, msg, emit, cancel, items):
        method = msg["method"]
        p = msg.get("params") or {}
        questions = []
        if method == "item/commandExecution/requestApproval":
            kind = "命令审批"
            detail = {
                k: p[k]
                for k in ("command", "cwd", "commandActions", "reason", "networkApprovalContext")
                if p.get(k)
            }
        elif method == "item/fileChange/requestApproval":
            kind = "文件变更审批"
            detail = {k: p.get(k) for k in ("reason", "grantRoot") if p.get(k)}
            detail["changes"] = items.get(p.get("itemId"), {}).get("changes", [])
        elif method == "item/permissions/requestApproval":
            kind = "权限审批"
            detail = {k: p.get(k) for k in ("cwd", "reason", "permissions")}
        elif method == "item/tool/requestUserInput":
            kind = "Codex 追问"
            questions = p.get("questions") or []
            detail = [q.get("question", "") for q in questions]
        else:
            self._reject(msg)
            return
        decision = self.pending = Decision(kind, json.dumps(detail, ensure_ascii=False, indent=2), questions)
        try:
            if questions:
                visible = [q["question"] for q in questions if not q.get("isSecret")]
                emit("question", "\n".join(visible + ["请在电脑上回答追问"]))
            else:
                emit("approval", "等待电脑端审批")
            emit("decision", decision)
            until = time.monotonic() + 300
            while not decision.ready.wait(0.12):
                if self.closed.is_set() or cancel.is_set() or time.monotonic() > until:
                    decision.resolve(None)
                    break
            value = decision.value
            if questions:
                result = {"answers": value if isinstance(value, dict) else {}}
            elif method == "item/permissions/requestApproval":
                result = {"permissions": p["permissions"] if value is True else {}, "scope": "turn"}
            else:
                result = {"decision": "accept" if value is True else "decline"}
            self._send(dict(id=msg["id"], result=result))
        finally:
            self.pending = None

    def run(self, text, photo, fresh, emit, cancel):
        if not text.strip():
            raise ValueError("转写为空，未派发任务")
        with self.lock, tempfile.TemporaryDirectory(prefix="nearview-turn-") as temp:
            if cancel.is_set() or self.closed.is_set():
                raise Interrupted()
            self.start()
            if self.history_lost and not fresh:
                raise OnlineError("上次会话意外结束，请先核对结果，再点新建会话")
            if fresh or not self.thread_id:
                self._new(cancel)
            inputs = [{"type": "text", "text": text}]
            if photo is not None:
                for i, (raw, stamp) in enumerate(zip(photo.originals, photo.times)):
                    path = Path(temp) / f"frame-{i+1}.jpg"
                    path.write_bytes(raw)
                    inputs.extend(
                        [
                            {
                                "type": "text",
                                "text": f"第 {i+1} 帧，距录音起点 {(stamp-photo.origin)/1000:.1f} 毫秒",
                            },
                            {"type": "localImage", "path": str(path)},
                        ]
                    )
            if cancel.is_set() or self.closed.is_set():
                raise Interrupted()
            self.interrupted = False
            self.confirmed_stop = False
            try:
                result, early = self._call(
                    "turn/start", {"threadId": self.thread_id, "input": inputs}, cancel
                )
                self.turn_id = result["turn"]["id"]
                self._events(early, emit, cancel)
            except Interrupted:
                if not self.confirmed_stop:
                    self.interrupt()
                if not self.confirmed_stop and not (self.turn_id and self._confirm_interrupt()):
                    self.history_lost = True
                    self._dispose()
                raise
            except Exception:
                self.interrupt()
                self.history_lost = True
                self._dispose()
                raise
            finally:
                self.turn_id = None

    def _events(self, early, emit, cancel):
        from collections import deque

        initial = deque(early)
        items = {}
        parts = {}
        phases = {}
        closed = set()
        final = False
        last_progress = ""
        unclassified = []
        reported = {}
        withheld = set()
        active_step = ""

        def progress(text):
            nonlocal last_progress
            if text and text != last_progress:
                emit("progress", text)
                last_progress = text

        def commentary(key, body, complete=False):
            # 多个增量可能分开发来“文件内容如下”和其后的正文，按整条消息停止转发。
            from .语音交互 import _QUOTED, public_progress, spoken_update
            if key in withheld:
                return
            if _QUOTED.search(body) or chr(96)*3 in body or len(body.strip().splitlines()) > 1:
                withheld.add(key)
                progress("正在处理资料，内容请在电脑查看。")
                return
            offset = reported.get(key, 0)
            pending = body[offset:]
            for part in re.finditer(r"[^。！？\n]*[。！？\n]", pending):
                line = part.group().strip()
                # 尚未收齐整条消息时只提前转发短状态，避免把无标题的多行摘录逐行送出。
                if not complete and not spoken_update(public_progress(line)):
                    break
                progress(line)
                reported[key] = offset + part.end()
            if complete:
                progress(body[reported.get(key, 0) :].strip())

        deadline = time.monotonic() + 1200
        while True:
            if cancel.is_set() or self.closed.is_set():
                raise Interrupted()
            msg = initial.popleft() if initial else self._next(deadline, cancel)
            p = msg.get("params") or {}
            method = msg.get("method")
            if not method:
                continue
            if (
                p.get("threadId") != self.thread_id
                or (p.get("turnId") or (p.get("turn") or {}).get("id")) != self.turn_id
            ):
                if "id" in msg:
                    self._reject(msg)
                continue
            if "id" in msg:
                self._decision(msg, emit, cancel, items)
            elif method == "turn/plan/updated":
                plan = p.get("plan", [])
                emit(
                    "plan",
                    "\n".join(
                        {"completed": "✓ ", "inProgress": "› "}.get(x.get("status"), "· ") + x["step"]
                        for x in plan
                    ),
                )
                step = next((x["step"] for x in plan if x.get("status") == "inProgress"), "")
                if step != active_step:
                    progress(step)
                active_step = step
            elif method == "item/agentMessage/delta":
                key = p["itemId"]
                if key in closed:
                    continue
                delta = p["delta"]
                if not delta:
                    continue
                parts[key] = parts.get(key, "") + delta
                if phases.get(key) == "final_answer":
                    if not parts[key][: -len(delta)] and final:
                        emit("text", "\n")
                    emit("text", delta)
                    final = True
                elif phases.get(key) in ("commentary", "partial_answer"):
                    commentary(key, parts[key])
            elif method in ("item/started", "item/completed"):
                item = p["item"]
                key = item["id"]
                kind = item["type"]
                done = method == "item/completed"
                if key in closed:
                    continue
                if done:
                    closed.add(key)
                if kind == "agentMessage":
                    phase = item.get("phase") or phases.get(key)
                    previous = phases.get(key)
                    phases[key] = phase
                    if not done:
                        continue
                    body = item.get("text") or parts.get(key, "")
                    if phase == "final_answer":
                        sent = parts.get(key, "") if previous == "final_answer" else ""
                        if not body.startswith(sent):
                            raise OnlineError("Codex 正文与完成事件不一致，请在电脑核对")
                        if not sent and final and body:
                            emit("text", "\n")
                        if body[len(sent) :]:
                            emit("text", body[len(sent) :])
                        final = final or bool(body)
                    elif phase in ("commentary", "partial_answer"):
                        commentary(key, body, True)
                    elif body:
                        unclassified.append(body)
                elif kind in ("fileChange", "webSearch", "commandExecution", "mcpToolCall"):
                    if kind == "fileChange":
                        items[key] = item
                    label = {
                        "fileChange": "文件变更",
                        "webSearch": "网页搜索",
                        "commandExecution": "命令执行",
                        "mcpToolCall": "工具调用",
                    }[kind]
                    if not done:
                        progress("正在进行" + label)
                    elif item.get("status") in ("completed", "success") and item.get("exitCode") in (None, 0):
                        progress(label + "已完成")
                    elif item.get("status") in ("failed", "declined") or item.get("exitCode") not in (
                        None,
                        0,
                    ):
                        progress(label + "未成功")
            elif method == "turn/completed":
                status = p["turn"]["status"]
                if status == "interrupted":
                    self.confirmed_stop = True
                    raise Interrupted()
                if status != "completed":
                    raise OnlineError("Codex 任务失败，请检查电脑端登录、网络及权限")
                if not final and unclassified:
                    emit("text", unclassified[-1])
                    final = True
                if not final:
                    raise OnlineError("本轮未返回可展示的答复，请核对任务状态")
                return
