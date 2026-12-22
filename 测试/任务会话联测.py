"""实际启动本机 Codex App Server，模型请求固定指向只返回测试事件的本地端口。"""

import sys, os, json, threading, tempfile, time, io
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from 电脑端.任务会话 import TaskSession, TaskOptions, executable, Interrupted

history = []
file_test = "--file" in sys.argv
stop_received = threading.Event()
turn_cancel = threading.Event()


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if not self.path.endswith("responses"):
            self.send_error(404)
            return
        data = self.rfile.read(int(self.headers["Content-Length"]))
        if self.headers.get("Content-Encoding") == "zstd":
            import zstandard

            data = zstandard.ZstdDecompressor().stream_reader(io.BytesIO(data)).read()
        obj = json.loads(data)
        history.append(obj)
        if len(history) == 1:
            registered = any(t.get("type") == "web_search" for t in obj.get("tools", []))
            print("网页搜索工具", registered, flush=True)
        n = len(history)
        print("本地请求", n, "图片", json.dumps(obj.get("input")).count("input_image"), flush=True)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()

        def event(name, **kwargs):
            msg = {"type": name, **kwargs}
            self.wfile.write(("event: " + name + "\ndata: " + json.dumps(msg) + "\n\n").encode())
            self.wfile.flush()

        res = dict(
            id="resp_" + str(n),
            status="in_progress",
            object="response",
            created_at=int(time.time()),
            output=[],
        )
        event("response.created", response=res)
        if not file_test and n == 4:
            turn_cancel.set()
            stop_received.wait(8)
            self.close_connection = True
            return
        if file_test and n == 1:
            args = json.dumps(
                dict(cmd="Set-Content -LiteralPath '联调.txt' -Value 'local-test' -Encoding utf8")
            )
            item = dict(
                type="function_call",
                name="exec_command",
                arguments=args,
                call_id="call_test",
                id="fc_1",
                status="completed",
            )
            event("response.output_item.added", output_index=0, item=item)
            event("response.output_item.done", output_index=0, item=item)
            res["output"].append(item)
        for i, phase in enumerate(() if file_test and n == 1 else ("commentary", "final_answer")):
            item = dict(
                type="message",
                id=f"msg_{n}_{i}",
                role="assistant",
                phase=phase,
                content=[],
                status="in_progress",
            )
            event("response.output_item.added", output_index=i, item=item)
            text = "正在检查测试材料。" if i == 0 else f"第{n}轮的公开答复。"
            for piece in (text[:3], text[3:]):
                event(
                    "response.output_text.delta",
                    item_id=item["id"],
                    output_index=i,
                    content_index=0,
                    delta=piece,
                )
            item.update(content=[dict(type="output_text", text=text, annotations=[])], status="completed")
            event("response.output_item.done", output_index=i, item=item)
            res["output"].append(item)
        res.update(status="completed", usage=dict(input_tokens=20, output_tokens=12, total_tokens=32))
        event("response.completed", response=res)
        self.close_connection = True


with (
    tempfile.TemporaryDirectory() as home,
    tempfile.TemporaryDirectory() as cwd,
    ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as srv,
):
    os.environ["CODEX_HOME"] = home
    args = [
        executable(),
        "app-server",
        "--stdio",
        "--disable",
        "multi_agent",
        "--disable",
        "apps",
        "--disable",
        "memories",
        "--disable",
        "image_generation",
    ]
    if file_test:
        args += ["-c", 'windows.sandbox="unelevated"', "-c", 'sandbox_mode="workspace-write"']
    for item in [
        'model_provider="test_local"',
        'model="gpt-5.4"',
        'web_search="disabled"',
        'model_providers.test_local.name="Offline integration test"',
        'model_providers.test_local.wire_api="responses"',
        f'model_providers.test_local.base_url="http://127.0.0.1:{srv.server_port}/v1"',
        "model_providers.test_local.requires_openai_auth=false",
        "model_providers.test_local.request_max_retries=0",
        "model_providers.test_local.stream_max_retries=0",
        "model_providers.test_local.stream_idle_timeout_ms=8000",
    ]:
        args += ["-c", item]
    session = TaskSession(TaskOptions(Path(cwd), writable=file_test, search=file_test), args)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    buff = io.BytesIO()
    Image.new("RGB", (240, 320), (50, 180, 30)).save(buff, "JPEG")
    frame = SimpleNamespace(originals=[buff.getvalue()], times=[1540000], origin=1500000)
    ids = []
    try:
        session.start()
        if file_test:
            timer = threading.Timer(150, session.closed.set)
            timer.daemon = True
            timer.start()

            def emit(k, v):
                if k == "decision":
                    print("需要授权，测试按拒绝处理")
                    v.resolve(False)
                else:
                    print(k, v)

            session.run("仅在本次临时测试目录中写入联调文本", None, False, emit, threading.Event())
            assert len(history) == 2
            assert any(t.get("type") == "web_search" for t in history[0]["tools"])
            assert (Path(cwd) / "联调.txt").read_text("utf-8-sig").strip() == "local-test"
            print("可写工作区文件实际写入通过")
            sys.exit(0)
        for i, (query, photo, fresh) in enumerate(
            [("本地联调测试一", None, False), ("继续测试", frame, False), ("新窗口", None, True)], 1
        ):
            output = []
            session.run(query, photo, fresh, lambda k, v: output.append((k, v)), threading.Event())
            print("事件", output, flush=True)
            ids.append(session.thread_id)
            assert "".join(v for k, v in output if k == "text") == f"第{i}轮的公开答复。"
            assert any(k == "progress" for k, v in output)
        assert ids[0] == ids[1] != ids[2] and len(history) == 3
        serial = [json.dumps(r["input"], ensure_ascii=False) for r in history]
        assert "本地联调测试一" in serial[1] and "本地联调测试一" not in serial[2]
        assert "input_image" in serial[1] and "40.0" in serial[1] and "input_image" not in serial[0]
        assert not any(t.get("type") == "web_search" for t in history[0]["tools"])
        try:
            session.run("中止演示", None, False, lambda k, v: None, turn_cancel)
            raise AssertionError("中止未生效")
        except Interrupted:
            assert session.interrupted and not session.history_lost and session.thread_id == ids[-1]
        finally:
            stop_received.set()
        assert len(history) == 4
        output = []
        session.run("确认中止后可继续", None, False, lambda k, v: output.append((k, v)), threading.Event())
        assert session.thread_id == ids[-1] and len(history) == 5
        assert "".join(v for k, v in output if k == "text") == "第5轮的公开答复。"
        print("连续追问、原图附件、新会话、关闭搜索、主动中止及中止后继续均通过。未使用在线模型。")
    finally:
        session.close()
        srv.shutdown()
