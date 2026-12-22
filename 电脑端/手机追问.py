"""当前任务轮的追问。手机只能回答非敏感表单，不能处理原生审批。"""
import json
import re
import threading

from .传输 import Kind as K

REPLIES = (K.FORM_ANSWER, K.DICTATE, K.DICTATE_END)


class PhoneForm:
    def __init__(self, emit, enhanced):
        self.emit = emit
        self.enhanced = enhanced
        self.token = 0
        self.decision = None
        self.audio = bytearray()
        self.working = False
        self.volume = 0

    def open(self, decision, clean):
        questions = decision.questions
        if (decision.kind != "Codex 追问" or self.decision or decision.ready.is_set()
                or not 1 <= len(questions) <= 4):
            return None
        fields = []
        ids = set()
        for question in questions:
            ident = question.get("id")
            options = question.get("options") or []
            if (not isinstance(ident, str) or not ident or ident in ids or question.get("isSecret")
                    or not isinstance(options, list) or len(options) > 8):
                return None
            ids.add(ident)
            prompt = question.get("question")
            choices = [x.get("label") for x in options if isinstance(x, dict)]
            if len(choices) != len(options):
                return None
            for line in [prompt, *choices]:
                if (not isinstance(line, str) or not line.strip() or len(line) > 400
                        or clean(line) != line or re.search(r"密码|密钥|验证码|口令|password|api.?key|secret|token", line, re.I)):
                    return None
            fields.append({"question": prompt, "options": choices})
        payload = json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode()
        if len(payload) > 4096:
            return None
        self.token += 1
        self.decision = decision
        return payload

    def active(self, token):
        return token == self.token and self.decision is not None and not self.decision.ready.is_set()

    def close(self):
        self.audio.clear()
        self.working = False
        self.decision = None

    def receive(self, kind, token, data):
        # 电脑可能已先作答。迟到的语音、草稿、重复确认均不进入下一道追问。
        if not self.active(token):
            return
        questions = self.decision.questions
        if kind == K.FORM_ANSWER:
            try:
                answers = json.loads(data.decode())
            except (ValueError, RecursionError):
                return
            if (isinstance(answers, list) and len(answers) == len(questions)
                    and all(type(a) is str and a.strip() and len(a) <= 400 for a in answers)):
                self.decision.resolve({q["id"]: {"answers": [a]} for q, a in zip(questions, answers)})
            return
        if self.working:
            return
        if kind == K.DICTATE:
            if not data or len(data) % 640 or len(self.audio) + len(data) > 750 * 640:
                raise ValueError("追问录音分包错误")
            self.audio.extend(data)
            self.volume += len(data)
        elif kind == K.DICTATE_END:
            if len(data) != 1 or data[0] >= len(questions):
                raise ValueError("追问字段无效")
            raw = bytes(self.audio)
            self.audio.clear()
            self.working = True
            threading.Thread(target=self._recognize, args=(token, data[0], raw),
                             name="追问草稿", daemon=True).start()

    def _recognize(self, token, index, raw):
        from .语音 import Speech
        draft = ""
        try:
            if len(raw) >= 8 * 640:
                speech = Speech(lambda _: None, enhanced=self.enhanced)
                for i in range(0, len(raw), 640):
                    speech.q.put_nowait(raw[i:i + 640])
                speech.q.put_nowait(None)
                draft = speech.finish().strip()[:400]
        except Exception:
            pass  # 留在原表单，可重新口述或直接填写。
        self.emit("draft", (token, index, draft))

    def draft(self, token, index, text):
        if self.active(token) and self.working:
            self.working = False
            return bytes([index]) + text.encode()
        return None
