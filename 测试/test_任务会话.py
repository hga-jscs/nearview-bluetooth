"""隔离验证任务的事件归属、原生权限、取消和失败路径，不启动在线模型。"""

import threading
import pytest
from 电脑端.任务会话 import TaskSession, TaskOptions, Decision, Interrupted, OnlineError
from 电脑端.语音交互 import public_progress, Dialogue, Options, Sentences


def event(method, **data):
    return {"method": method, "params": {"threadId": "thread", "turnId": "turn", **data}}


def item(action, key, kind="agentMessage", **fields):
    return event("item/" + action, item={"type": kind, "id": key, **fields})


def delta(key, value):
    return event("item/agentMessage/delta", itemId=key, delta=value)


def finish(status="completed"):
    return event("turn/completed", turn={"id": "turn", "status": status})


@pytest.fixture
def session(tmp_path):
    s = TaskSession(TaskOptions(tmp_path))
    s.thread_id = "thread"
    s.turn_id = "turn"
    s.start = lambda: None
    return s


def test_public_events(session):
    plan = event("turn/plan/updated", plan=[{"step": "阅读资料", "status": "inProgress"}])
    events = [
        event("item/agentMessage/delta", threadId="stale", itemId="x", delta="他人消息"),
        event("item/agentMessage/delta", turnId="stale", itemId="x", delta="上一轮"),
        event("item/reasoning/textDelta", delta="内部推理"),
        event("item/commandExecution/outputDelta", delta="日志"),
        plan,
        plan,
        item("started", "p", phase="commentary"),
        delta("p", "正在"),
        delta("p", "检查。还在"),
        delta("p", "处理。"),
        item("completed", "p", phase="commentary", text="正在检查。还在处理。"),
        item("started", "cmd", "commandExecution", command="原始命令"),
        item("completed", "cmd", "commandExecution", status="completed", exitCode=1, aggregatedOutput="日志"),
        item("started", "q", "webSearch"),
        item("completed", "q", "webSearch", status="completed"),
        item("started", "a", phase="final_answer"),
        delta("a", "结"),
        delta("a", "论"),
        item("completed", "a", phase="final_answer", text="结论。"),
        item("completed", "a", phase="final_answer", text="结论。"),
        delta("a", "重复"),
        finish(),
    ]
    output = []
    session._events(events, lambda k, v: output.append((k, v)), threading.Event())
    assert "".join(v for k, v in output if k == "text") == "结论。"
    assert [v for k, v in output if k == "progress"] == [
        "阅读资料",
        "正在检查。",
        "还在处理。",
        "正在进行命令执行",
        "命令执行未成功",
        "正在进行网页搜索",
        "网页搜索已完成",
    ]
    assert not any(w in str(output) for w in ("他人消息", "上一轮", "内部推理", "原始命令", "日志", "重复"))


def test_native_decisions(session):
    sent = []
    session._send = sent.append
    decisions = []
    progress = []

    def emit(name, v):
        if name == "decision":
            decisions.append(v)
            v.resolve([False, True, True, {"file": {"answers": ["第一份"]}}, None][len(decisions) - 1])
        else:
            progress.append(v)

    requests = [
        event("item/commandExecution/requestApproval", command="具体命令", cwd="工作目录"),
        event("item/fileChange/requestApproval", itemId="file", grantRoot="工作区"),
        event("item/permissions/requestApproval", permissions={"network": {"enabled": True}}),
        event("item/tool/requestUserInput", questions=[{"id": "file", "question": "要比较哪一份？"}]),
        event(
            "item/tool/requestUserInput", questions=[{"id": "pw", "question": "敏感提示", "isSecret": True}]
        ),
    ]
    for i, q in enumerate(requests):
        q["id"] = i
        session._decision(q, emit, threading.Event(), {"file": {"changes": [{"path": "文件名"}]}})
    assert [s["result"] for s in sent] == [
        {"decision": "decline"},
        {"decision": "accept"},
        {"permissions": {"network": {"enabled": True}}, "scope": "turn"},
        {"answers": {"file": {"answers": ["第一份"]}}},
        {"answers": {}},
    ]
    assert "具体命令" in decisions[0].detail and "文件名" in decisions[1].detail
    assert "要比较哪一份？" in str(progress) and "敏感提示" not in str(progress)
    assert "具体命令" not in str(progress) and "文件名" not in str(progress)


def test_stale_request_and_interrupt(session):
    sent = []
    session._send = sent.append
    session.pending = Decision("命令", "测试")
    session.interrupt()
    session.interrupt()
    session.pending.resolve(True)
    assert session.pending.ready.is_set() and session.pending.value is None
    assert len(sent) == 1 and sent[0]["method"] == "turn/interrupt"
    assert sent[0]["params"] == {"threadId": "thread", "turnId": "turn"}
    bad = event("item/commandExecution/requestApproval", turnId="old")
    bad["id"] = 15
    with pytest.raises(Interrupted):
        session._events(
            [bad, finish("interrupted")], lambda *args: pytest.fail("不应收到过期审批"), threading.Event()
        )
    assert "error" in sent[-1] and sent[-1]["id"] == 15


def test_task_never_retried(session):
    calls = []

    def fail(method, params, cancel):
        calls.append((method, params))
        raise OnlineError("失去回执")

    session._call = fail
    session.turn_id = None
    with pytest.raises(OnlineError, match="失去回执"):
        session.run("帮我处理文件", None, False, print, threading.Event())
    with pytest.raises(OnlineError, match="核对结果"):
        session.run("继续", None, False, print, threading.Event())
    assert len(calls) == 1 and calls[0][0] == "turn/start"
    assert calls[0][1]["input"] == [{"type": "text", "text": "帮我处理文件"}]


@pytest.mark.parametrize(
    "field,value",
    [
        ("approvalPolicy", "never"),
        ("approvalsReviewer", "auto_review"),
        ("sandbox", {"type": "workspaceWrite"}),
        ("sandbox", {"type": "readOnly", "networkAccess": True}),
        ("cwd", "."),
    ],
)
def test_permissions_must_match(session, field, value):
    info = {
        "sandbox": {"type": "readOnly"},
        "approvalPolicy": "on-request",
        "cwd": str(session.options.folder),
        "thread": {"id": "new"},
        "approvalsReviewer": "user",
    }
    info[field] = value
    session._call = lambda *args: (info, [])
    with pytest.raises(OnlineError):
        session._new(threading.Event())


def test_hidden_content_and_synthesis_failure():
    mark = chr(96) * 3
    visible = public_progress(
        "我在处理。" + mark + "原始代码" + mark + " API_KEY=hidden-value 密码：保密内容"
    )
    assert "我在处理" in visible and all(x not in visible for x in ("原始代码", "hidden-value", "保密内容"))

    def unavailable(*args):
        raise RuntimeError("本地角色不可用")

    s = Sentences(Dialogue(Options(), unavailable), True)
    s.add("完整的第一句。")
    s.end()
    assert s.audio.get(timeout=2) == ("error", None)
    assert s.audio.get(timeout=2) is None
    s.mute()


def test_private_progress_across_deltas(session):
    output = []
    session._events([
        item("started", "log", phase="commentary"),
        delta("log", "以下为文件"),
        delta("log", "内容。\n"),
        delta("log", "这是不应转发的文本。"),
        item("completed", "log", phase="commentary"),
        item("completed", "reply", phase="final_answer", text="已核对。"),
        finish(),
    ], lambda k, v: output.append((k, v)), threading.Event())
    assert output == [("progress", "正在处理资料，内容请在电脑查看。"), ("text", "已核对。")]


def test_unlabelled_multiline_excerpt_and_structured_plan(session):
    excerpt = "第一项样例材料。\n第二项样例材料。"
    assert "样例材料" not in public_progress(excerpt)
    plan = "› 阅读材料\n· 整理结果"
    assert public_progress(plan, structured=True) == plan
    output = []
    session._events([
        item("started", "excerpt", phase="commentary"),
        delta("excerpt", "第一项样例材料。"),
        delta("excerpt", "\n"),
        delta("excerpt", "第二项样例材料。"),
        item("completed", "excerpt", phase="commentary", text=excerpt),
        item("completed", "result", phase="final_answer", text="结论一。\n结论二。"),
        finish(),
    ], lambda key, value: output.append((key, value)), threading.Event())
    assert output == [("progress", "正在处理资料，内容请在电脑查看。"), ("text", "结论一。\n结论二。")]


def test_spoken_paths_and_steps():
    from 电脑端.语音交互 import speakable, spoken_update
    text = (r"保存在 D:\Draft Files\private one\sample.txt。"
            r"已保存到/tmp/secret folder/item.txt。"
            "网址example.org/test，https://news.example.net/q?a=1，www.abc.cn/abc。"
            "[说明](https://example.com/doc)已更新。")
    spoken = speakable(text)
    for fragment in ("Draft", "private", "sample", "secret", "folder", "txt", "example", "abc", "https"):
        assert fragment not in spoken
    assert "说明已更新" in spoken
    assert spoken_update("阅读资料", step=True) == "正在阅读资料"
    assert not spoken_update("阅读资料")
    assert not spoken_update("文件内容如下", step=True)
    assert not spoken_update("正在检查第 1 行", step=True)


def test_phone_reply_preserves_native_request(session):
    from 电脑端.手机追问 import PhoneForm
    from 电脑端.传输 import Kind as K
    import json

    sent = []
    session._send = sent.append
    form = PhoneForm(lambda *_: None, False)
    prompt = [{"id": "kind", "question": "保存什么格式？", "options": [{"label": "纯文本"}]},
              {"id": "name", "question": "文件叫什么？"}]
    request = dict(event("item/tool/requestUserInput", questions=prompt), id=507)

    def answer(key, decision):
        if key != "decision":
            return
        body = json.loads(form.open(decision, public_progress))
        assert body == [{"question": "保存什么格式？", "options": ["纯文本"]},
                        {"question": "文件叫什么？", "options": []}]
        for invalid in (b"invalid", b"true", b"{}", b"[]", b'["a"," "]', b'["a",1]', b'["a"]'):
            form.receive(K.FORM_ANSWER, form.token, invalid)
            assert not decision.ready.is_set()
        form.receive(K.FORM_ANSWER, form.token, '["纯文本","课堂练习"]'.encode())
        assert decision.ready.is_set()
        decision.resolve(None)

    session._decision(request, answer, threading.Event(), {})
    assert sent == [{"id": 507, "result": {"answers": {"kind": {"answers": ["纯文本"]},
                                                         "name": {"answers": ["课堂练习"]}}}}]


def test_phone_form_restrictions_and_races():
    from 电脑端.手机追问 import PhoneForm
    from 电脑端.传输 import Kind as K

    form = PhoneForm(lambda *_: None, False)
    item = dict(id="item", question="选择哪一项？")
    for kind, fields in (
        ("权限审批", [item]), ("命令审批", [item]),
        ("Codex 追问", [dict(item, isSecret=True)]),
        ("Codex 追问", [dict(item, question="请输入验证码")]),
        ("Codex 追问", [dict(item, options=[{"label": "密码"}])]),
        ("Codex 追问", [item, item]), ("Codex 追问", [dict(item, question="字"*401)]),
    ):
        blocked = Decision(kind, "", fields)
        assert form.open(blocked, public_progress) is None
        form.receive(K.FORM_ANSWER, form.token, b'["yes"]')
        assert not blocked.ready.is_set()
    pc = Decision("Codex 追问", "", [item])
    assert form.open(pc, public_progress)
    old = form.token
    form.receive(K.DICTATE, old, bytes(640))
    pc.resolve({"item": {"answers": ["电脑先答"]}})
    form.receive(K.FORM_ANSWER, old, b'["late"]')
    assert pc.value == {"item": {"answers": ["电脑先答"]}}
    form.close()
    assert not form.audio
    current = Decision("Codex 追问", "", [item])
    assert form.open(current, public_progress)
    form.receive(K.FORM_ANSWER, old, b'["old answer"]')
    form.receive(K.DICTATE, old, bytes(640))
    assert not current.ready.is_set() and not form.audio and form.draft(old, 0, "旧草稿") is None
    current.resolve(None)
    assert form.draft(form.token, 0, "取消后") is None


def test_cancel_before_dispatch(session):
    stopped = threading.Event()
    stopped.set()
    session.start = lambda: pytest.fail("已取消的输入不能启动新任务")
    with pytest.raises(Interrupted):
        session.run("测试", None, False, print, stopped)
    with pytest.raises(ValueError):
        session.run("  ", None, False, print, threading.Event())


def test_final_integrity(session):
    events = [
        item("started", "a", phase="final_answer"),
        delta("a", "已发文本"),
        item("completed", "a", phase="final_answer", text="替换文本"),
    ]
    with pytest.raises(OnlineError, match="不一致"):
        session._events(events, lambda *args: None, threading.Event())
    with pytest.raises(OnlineError):
        session._events([finish("failed")], lambda *args: None, threading.Event())
