"""开发时制作手机内置拼接音库。仅用本机中文语音，播放器不参与。"""
from pathlib import Path
import os
import struct
import subprocess
import string
import numpy as np
from 电脑端.自然朗读 import FOLDER

TARGET=Path(__file__).resolve().parents[1]/"手机端/app/src/main/assets/mandarin.bin"
SCRIPT=r"""
$ErrorActionPreference='Stop'
$voice=New-Object -ComObject SAPI.SpVoice
$voices=$voice.GetVoices('Language=804','')
if(!$voices.Count){throw 'No offline Chinese voice'}
$voice.Voice=$voices.Item(0)
$voice.Rate=2
$out=[Console]::OpenStandardOutput()
foreach($number in [Console]::In.ReadToEnd().Split(',')){
    $stream=New-Object -ComObject SAPI.SpMemoryStream
    $stream.Format.Type=18
    $voice.AllowAudioOutputFormatChangesOnNextSet=$false
    $voice.AudioOutputStream=$stream
    [void]$voice.Speak([string][char][int]$number,16)
    [byte[]]$pcm=$stream.GetData()
    if($stream.Format.Type -ne 18){throw 'Unexpected PCM format'}
    $out.Write([BitConverter]::GetBytes($pcm.Length),0,4)
    $out.Write($pcm,0,$pcm.Length)
    [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($stream)
}
"""

def syllables():
    # 按带声调的读音合并同音字。优先用常见字，尽量避开孤立多音字。
    lex={}
    for line in (FOLDER/"lexicon.txt").read_text(encoding="utf8").splitlines():
        word,_,sound=line.partition(" ")
        if len(word)==1 and "一"<=word<="\u9fff" and sound:lex[word]=sound
    alphabet=string.ascii_uppercase
    lex.update({c:c for c in alphabet})
    preferred="零一二三四五六七八九十百千万亿点数字编号红黄绿蓝黑白灰紫橙棕色我看不清画面中是有的人书本手机电脑图像前后上下左右大小个这只张桌子摄像头杯水瓶门边没看到"
    groups={}
    for char in dict.fromkeys(preferred+"".join(sorted(lex,key=lambda c:(c not in alphabet and len(c.encode("gb2312",errors="ignore"))==0,ord(c))))):
        if char in lex:groups.setdefault(lex[char],[]).append(char)
    return list(groups.values())

def synthesize(chars):
    shell=Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    result=subprocess.run([str(shell),"-NoProfile","-NonInteractive","-Command",SCRIPT],
             input=",".join(str(ord(c)) for c in chars).encode("ascii"),stdout=subprocess.PIPE,
             creationflags=subprocess.CREATE_NO_WINDOW,check=True,timeout=240)
    data=result.stdout
    pos=0
    for char in chars:
        n=struct.unpack_from("<I",data,pos)[0];pos+=4
        x=np.frombuffer(data,"<i2",n//2,pos).astype(float);pos+=n
        if not len(x) or np.max(np.abs(x))<100:yield b"";continue
        x/=np.max(np.abs(x))
        active=np.flatnonzero(np.abs(x)>.015)
        x=x[max(0,active[0]-320):active[-1]+401]
        if not 900<len(x)<32000:yield b"";continue
        # 5 ms 淡入淡出，再用对数压扩将单声道样点存成 8 位。
        ramp=np.linspace(0,1,80);x[:80]*=ramp;x[-80:]*=ramp[::-1]
        packed=np.rint(np.sign(x)*np.log1p(255*np.abs(x))*(127/np.log(256)))
        yield packed.astype("i1").tobytes()
    if pos!=len(data):raise ValueError("音节数据不完整")

def main():
    groups=syllables()
    sounds=[b""]*len(groups)
    for choice in range(4):
        missing=[i for i,g in enumerate(groups) if not sounds[i] and len(g)>choice]
        if not missing:break
        for i,sound in zip(missing,synthesize([groups[i][choice] for i in missing])):
            sounds[i]=sound
    clips=[(g,s) for g,s in zip(groups,sounds) if s]
    chars={c for g,s in clips for c in g}
    if not set("零一二三四五六七八九十红黄绿蓝黑白我看不清文字数字回答手机离线语音已就绪").issubset(chars):
        raise ValueError("常用音节缺失")
    data=bytearray(struct.pack(">4sH",b"NVP1",len(clips)))
    for group,sound in clips:
        data.extend(struct.pack(">HH",len(group),len(sound)))
        data.extend("".join(group).encode("utf-16-be"));data.extend(sound)
    TARGET.write_bytes(data)
    print(len(clips),"音节",len(chars),"字符",len(data),"字节")
    print("缺失",["".join(g) for g,s in zip(groups,sounds) if not s][:20])

if __name__=="__main__":main()
