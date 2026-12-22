"""可选视觉 API。配置由桌面端持有，手机无须安装服务商 SDK 或保管密钥。"""
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit
import base64
import io
import json
import os
import re
import threading
import time

import requests
from PIL import Image
from .模型 import instruction

BAILIAN_BASE = "https://dashscope.aliyuncs.com/compatible-mode/v1"
BAILIAN_MODEL = "qwen3.5-flash"


class ApiError(ValueError):
    """消息可以安全展示。不要传入远端响应正文、请求内容或令牌。"""


class ApiLimitError(ApiError):
    """输出被截断。单独记录异常类型，以区别于网络故障。"""


def _unprotect(blob):
    """用当前 Windows 用户的 DPAPI 解密。明文不经过命令行或临时文件。"""
    import ctypes as ct
    class Blob(ct.Structure):
        _fields_=[("size",ct.c_uint32),("data",ct.c_void_p)]
    buf=ct.create_string_buffer(blob)
    source=Blob(len(blob),ct.addressof(buf))
    result=Blob()
    if not ct.windll.crypt32.CryptUnprotectData(ct.byref(source),None,None,None,None,1,ct.byref(result)):
        raise ApiError("无法读取本机的视觉接口配置")
    try:
        return ct.string_at(result.data,result.size)
    finally:
        ct.memset(result.data,0,result.size)
        ct.windll.kernel32.LocalFree(ct.c_void_p(result.data))


def saved_api(workspace):
    """只在保存该配置的项目里启用，显式设置的环境变量优先。"""
    home=os.getenv("LOCALAPPDATA")
    if os.name!="nt" or not home or os.getenv("NEARVIEW_API_KEY"):return None
    path=Path(home)/"离线眼镜实验"/"视觉接口.dat"
    try:
        if not path.is_file():return None
        if not 0<path.stat().st_size<=32768:raise ValueError
        item=json.loads(_unprotect(path.read_bytes()))
        if not all(isinstance(item[k],str) for k in ("workspace","base","model","key")):raise ValueError
        if Path(item["workspace"])!=Path(workspace).resolve():return None
        return ApiConfig(item["base"],item["model"],item["key"])
    except (OSError,ValueError,KeyError,TypeError):
        raise ApiError("本机视觉接口配置读取失败，已使用本地模型。") from None


@dataclass(frozen=True)
class ApiConfig:
    base: str
    model: str
    key: str = field(repr=False)
    allow_batch: bool = False

    def __post_init__(self):
        base=self.base.strip().rstrip("/")
        key=self.key.strip()
        model=self.model.strip()
        if base.endswith("/chat/completions"):
            base=base[:-len("/chat/completions")].rstrip("/")
        try:
            url=urlsplit(base)
            port=url.port
        except ValueError:
            raise ApiError("服务地址或端口无效") from None
        loopback=url.hostname in ("localhost","127.0.0.1","::1")
        if url.scheme!="https" and not (loopback and url.scheme=="http"):
            raise ApiError("远程服务只接受 HTTPS 地址，HTTP 仅适用于本机回环")
        if (not url.hostname or url.username is not None or url.password is not None
                or url.query or url.fragment or port==0 or not re.fullmatch(r"[a-zA-Z0-9:/_.\[\]-]+",base)
                or ".." in url.path or len(base)>384):
            raise ApiError("请填完整的服务根地址，去掉密钥、查询参数和占位符")
        if not re.fullmatch(r"[A-Za-z0-9][a-zA-Z0-9_./:+-]{0,127}", model) or model.startswith("sk-"):
            raise ApiError("请填写有效的视觉模型名")
        if (not key and not loopback) or (key and not re.fullmatch(r"[!-~]{1,4096}",key)):
            raise ApiError("请输入 API 密钥，不需要 Bearer 前缀")
        if len(key)>=8 and (key in base or key in model):
            raise ApiError("密钥只能放在专用输入框")
        object.__setattr__(self,"base",base)
        object.__setattr__(self,"model",model)
        object.__setattr__(self,"key",key)

    @property
    def endpoint(self):
        return self.base+"/chat/completions"

    @property
    def is_bailian(self):
        host=urlsplit(self.base).hostname
        return host in ("dashscope.aliyuncs.com","dashscope-intl.aliyuncs.com") or host.endswith(".maas.aliyuncs.com")

    @classmethod
    def from_env(cls,allow_batch=False):
        return cls(os.environ.get("NEARVIEW_API_BASE",BAILIAN_BASE),
                   os.environ.get("NEARVIEW_API_MODEL",BAILIAN_MODEL),
                   os.environ.get("NEARVIEW_API_KEY",""),allow_batch)


def _http_error(code):
    if code in (401,403):return "鉴权失败，请核对密钥、地域和模型权限"
    if code==429:return "服务限流或额度不足，请检查控制台"
    if code==404:return "服务地址或模型不存在"
    if code in (400,413,415,422):return "请检查模型是否支持图片和 Chat Completions 格式"
    if 300<=code<400:return "拒绝重定向，请直接填写最终地址"
    if code>=500:return "服务商暂时不可用"
    return "服务请求失败"


def _piece(packet):
    if not isinstance(packet,dict) or packet.get("error"):
        raise ApiError("接口未能完成请求，请检查模型和权限")
    choices=packet.get("choices") or []
    if not choices:return "",False
    first=choices[0]
    if not isinstance(first,dict):raise ApiError("视觉接口返回格式不匹配")
    reason=first.get("finish_reason")
    if reason=="length":raise ApiLimitError("回答达到长度上限，请换个简短问法")
    if reason=="content_filter":raise ApiError("服务未提供此内容的回答")
    if reason in ("tool_calls","error"):raise ApiError("未收到完整文字回答")
    msg=first.get("delta") or first.get("message") or {}
    if not isinstance(msg,dict):raise ApiError("接口不支持此回答格式")
    content=msg.get("content") or ""
    if isinstance(content,list):
        content="".join(part["text"] for part in content if isinstance(part,dict)
                        and part.get("type")=="text" and isinstance(part.get("text"),str))
    if not isinstance(content,str):raise ApiError("接口未返回文字")
    return content,reason=="stop"


def _read(response,deadline):
    """兼容 Chat Completions 流和普通 JSON。截断的流不能算成功。"""
    if response.status_code!=200:
        raise ApiError(f"API {response.status_code} · {_http_error(response.status_code)}")
    response.encoding="utf-8"
    kind=response.headers.get("Content-Type","").lower()
    if "json" in kind:
        buf=bytearray()
        for chunk in response.iter_content(chunk_size=4096):
            buf.extend(chunk)
            if len(buf)>512*1024 or time.monotonic()>deadline:raise ApiError("API 响应超限")
        text,_=_piece(json.loads(buf))
        if text:yield text
        return
    ended=False
    size=0
    for content in response.iter_lines(chunk_size=1,decode_unicode=True):
        size+=len(content)+1
        if size>512*1024 or time.monotonic()>deadline:raise ApiError("API 响应超限")
        if not content.startswith("data:"):continue
        data=content[5:].strip()
        if data=="[DONE]":ended=True;break
        if not data:continue
        text,stop=_piece(json.loads(data))
        if text:yield text
        if stop:ended=True;break
    if not ended:raise ApiError("流式响应中断，请核对服务是否支持 Chat Completions")


class ApiModel:
    def __init__(self,config):
        self.config=config
        self.device=config.model
        self.http=requests.Session()
        self.http.trust_env=False
        self.lock=threading.Lock()

    def close(self):
        self.http.close()

    def ask(self,image,question,times=()):
        if not question.strip():raise ApiError("问题不能为空")
        images=[image] if isinstance(image,Image.Image) else list(image)
        if not 1<=len(images)<=10 or (times and len(times)!=len(images)):
            raise ApiError("图片或采集时刻数量不符")
        # 只发送重新编码的像素和相对于末帧的时间，不发设备标识和麦克风录音。
        parts=[]
        for item in images:
            rgb=item.convert("RGB")
            rgb.thumbnail((960,960),Image.Resampling.LANCZOS)
            rgb.info.clear()
            data=io.BytesIO()
            rgb.save(data,"JPEG",quality=90)
            url="data:image/jpeg;base64,"+base64.b64encode(data.getvalue()).decode("ascii")
            parts.append({"type":"image_url","image_url":{"url":url}})
        prefix=""
        if len(images)>1:
            prefix="画面按采集先后排列，最后一张为当前画面。"
            if times:prefix+=f"各帧相对末帧的毫秒数为{[round((t-times[-1])/1000) for t in times]}。"
        parts.append({"type":"text","text":prefix+question})
        payload={"model":self.config.model,"stream":True,"max_tokens":96,"temperature":0,
            "messages":[{"role":"system","content":instruction(question)},
                        {"role":"user","content":parts}]}
        yield from self._stream(payload)

    def chat(self,text,style,funny=False):
        yield from self._stream({"model":self.config.model,"stream":True,"max_tokens":100 if funny else 240,
            "temperature":.82 if funny else .42,"messages":[{"role":"system","content":style},{"role":"user","content":text}]})

    def _stream(self,payload):
        if self.config.is_bailian and self.config.model.startswith(("qwen3.5-","qwen3.6-","qwen3-vl-plus")):
            payload["enable_thinking"]=False
        if self.config.model.lower().startswith(("deepseek-v4","deepseek-flash")):
            # 不同网关分别识别这两个开关。为多帧辨物留足生成空间，仍只要求一句话。
            payload.update(thinking={"type":"disabled"},reasoning_effort="none",max_tokens=1536)
        headers={"Accept":"text/event-stream, application/json"}
        if self.config.key:headers["Authorization"]="Bearer "+self.config.key
        try:
            total=0;pending=""
            with self.lock,self.http.post(self.config.endpoint,json=payload,headers=headers,
                    stream=True,timeout=(6,35),allow_redirects=False) as response:
                for part in _read(response,time.monotonic()+75):
                    if not total and not part.strip():continue
                    total+=len(part)
                    if total>4096:raise ApiError("回答过长，请缩短问题")
                    # 红米最多读 256 包（含结束包）。短答逐字回传，长答合并小片段。
                    pending+=part
                    if total<=96 or len(pending)>=32:
                        for start in range(0,len(pending),512):yield pending[start:start+512]
                        pending=""
            if pending:yield pending
            if not total:raise ApiError("接口没有返回有效文字，请检查模型和思考模式")
        except ApiError:raise
        except requests.Timeout:raise ApiError("API 超时，请检查网络或服务地址") from None
        except requests.RequestException:raise ApiError("API 无法连接或响应中途断开") from None
        except (ValueError,KeyError,TypeError,UnicodeError,IndexError):
            raise ApiError("无法解析 API 返回的内容") from None
