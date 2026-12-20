"""使用 Windows 已安装的中文语音。输入只经过标准输入，输出只进内存。"""
import base64
import os
from pathlib import Path
import subprocess

# SAPI 格式 18 是 16 kHz / 16 bit / 单声道。标志 16 强制按纯文本朗读。
# 不让答案进入命令行、脚本或语音标记，也不使用电脑扬声器。
_SCRIPT = r"""
$ErrorActionPreference='Stop'
$text=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd()))
$voice=New-Object -ComObject SAPI.SpVoice
$voices=$voice.GetVoices('Language=804','')
if($voices.Count -eq 0){exit 2}
$voice.Voice=$voices.Item(0)
$stream=New-Object -ComObject SAPI.SpMemoryStream
$stream.Format.Type=18
$voice.AllowAudioOutputFormatChangesOnNextSet=$false
$voice.AudioOutputStream=$stream
if($stream.Format.Type -ne 18){exit 3}
if(!$text){exit 0}
[void]$voice.Speak($text,16)
[byte[]]$pcm=$stream.GetData()
[Console]::OpenStandardOutput().Write($pcm,0,$pcm.Length)
"""
MAX_BYTES = 32000 * 30


def _run(text):
    if os.name != "nt":
        return None
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    try:
        result = subprocess.run(
            [str(shell), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT],
            input=base64.b64encode(text.encode("utf-8")), stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=10 if text else 5,
            creationflags=subprocess.CREATE_NO_WINDOW, check=True,
        )
        return result.stdout
    except (OSError, subprocess.SubprocessError):
        return None


def available():
    """握手只检查音色和内存输出，不合成任何内容。"""
    return _run("") == b""


def synthesize(answer):
    text = " ".join(answer.split())
    if not text or len(text) > 160:
        return b""
    pcm = _run(text)
    if not pcm or len(pcm) > MAX_BYTES or len(pcm) % 2 or not pcm.strip(b"\0"):
        return b""
    return pcm
