"""独立 Python 环境中的常驻 GPT-SoVITS V2 推理。通过匿名管道收句子，返回 16 kHz PCM。"""

import json, os, sys, struct, traceback, math
from pathlib import Path


class VoiceParameters:
    """V2 的旧配置对象，仅允许保存属性和读取键值。"""

    def keys(self):
        return vars(self).keys()

    def items(self):
        return vars(self).items()

    def __getitem__(self, key):
        return vars(self)[key]

    def __setitem__(self, key, value):
        vars(self)[key] = value

    def get(self, key, default=None):
        return vars(self).get(key, default)

    def __contains__(self, key):
        return key in vars(self)


def init():
    global TTS, TTS_Config, torch, np, resample_poly
    os.environ.update(
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        TORCH_FORCE_WEIGHTS_ONLY_LOAD="1",
        TOKENIZERS_PARALLELISM="false",
        PYTHONUTF8="1",
        LANGUAGE="zh_CN",
    )
    here = Path.cwd()
    sys.path[:0] = [str(here), str(here / "GPT_SoVITS")]
    import jieba, jieba.posseg

    sys.modules["jieba_fast"] = jieba
    sys.modules["jieba_fast.posseg"] = jieba.posseg
    import torch, numpy as np

    torch.serialization.add_safe_globals([(VoiceParameters, "utils.HParams")])
    torch.set_num_threads(min(6, os.cpu_count() or 2))
    from scipy.signal import resample_poly
    from GPT_SoVITS.TTS_infer_pack.TTS import TTS, TTS_Config


def paths(role):
    from 安装角色 import MODEL, MANIFEST, ROLES, valid

    if role not in ROLES:
        raise ValueError("未配置音色")
    files = {}
    for v in MANIFEST["files"]:
        if "/" + role + "/" in v["name"] or (not engine and v["name"].startswith("chinese-")):
            f = MODEL / v["name"]
            if not valid(f, v):
                raise ValueError("角色或底座资源缺失")
            if "/" + role + "/" in v["name"]:
                files[f.suffix] = str(f)
    return (
        dict(
            t2s_weights_path=files[".ckpt"],
            vits_weights_path=files[".pth"],
            bert_base_path=str(MODEL / "chinese-roberta-wwm-ext-large"),
            cnhuhbert_base_path=str(MODEL / "chinese-hubert-base"),
        ),
        files[".wav"],
    )


engine = None
active = None
reference = None


def synthesize(role, text, speed):
    global active, engine, reference
    if not text.strip() or len(text) > 120 or not 0.65 <= speed <= 1.6:
        raise ValueError("语音参数错误")
    if active != role:
        config, ref = paths(role)
        if not engine:
            device = (
                "cuda"
                if torch.cuda.is_available() and torch.cuda.mem_get_info()[0] > 2700 * 1024**2
                else "cpu"
            )
            config.update(device=device, is_half=device == "cuda", version="v2")
            os.environ["bert_path"] = config["bert_base_path"]
            engine = TTS(TTS_Config({"custom": config}))
        else:
            engine.init_t2s_weights(config["t2s_weights_path"])
            engine.init_vits_weights(config["vits_weights_path"])
        active = role
        reference = ref
    prompt = Path(reference).stem.removeprefix("平静-")
    args = dict(
        text=text,
        text_lang="all_zh",
        prompt_lang="all_zh",
        ref_audio_path=reference,
        prompt_text=prompt,
        text_split_method="cut0",
        speed_factor=speed,
        seed=733,
        parallel_infer=True,
        streaming_mode=False,
        return_fragment=False,
        fragment_interval=0.12,
        top_k=10,
        temperature=0.9,
    )
    # 短句可能出现整段静音或并行推理异常。首轮尚未写入管道，原音色可安全重试一次。
    try:
        return render(args)
    except (RuntimeError, ValueError, IndexError, AssertionError):
        pass
    return render(dict(args, parallel_infer=False, seed=734))


def render(args):
    parts = []
    for rate, a in engine.run(args):
        if np.ndim(a) != 1:
            raise ValueError("语音不是单声道")
        if not np.isfinite(a).all():
            raise ValueError("语音采样无效")
        data = a.astype(np.float32)
        if a.dtype.kind == "f":
            data *= 32767
        g = math.gcd(rate, 16000)
        if rate != 16000:
            data = resample_poly(data, 16000 // g, rate // g)
        parts.append(np.clip(np.rint(data), -32768, 32767).astype("<i2"))
    y = np.concatenate(parts)
    if not 1200 < len(y) <= 960000 or np.max(np.abs(y.astype(float))) < 32:
        raise ValueError("合成无有效声音")
    return y.tobytes()


if __name__ == "__main__":
    # 模型库可能输出输入文本。正常启用时丢弃这些诊断，二进制通道单独保留。
    channel = os.fdopen(os.dup(1), "wb", buffering=0)
    os.dup2(2, 1)
    init()
    for line in sys.stdin.buffer:
        try:
            job = json.loads(line)
            pcm = synthesize(job["role"], job["text"], job["speed"])
            channel.write(struct.pack(">I", len(pcm)) + pcm)
        except Exception:
            traceback.print_exc()
            channel.write(bytes(4))
            break
