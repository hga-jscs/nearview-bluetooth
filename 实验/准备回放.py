"""生成预先固定的 JPEG/PCM 样本。两档图像使用同一张标靶的不同 JPEG 质量。"""
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
import hashlib,random,io,wave,os
import numpy as np
from .视觉测试 import ROOT, dump

ASSETS=ROOT.parent/"手机端/app/src/main/assets"
def audio(name,seconds=0):
    path=Path(__file__).parent/"标准录音"/(name+".wav")
    with wave.open(str(path)) as w:
        assert (w.getframerate(),w.getnchannels(),w.getsampwidth())==(16000,1,2)
        data=w.readframes(w.getnframes())
    x=np.frombuffer(data,"<i2")
    nonzero=np.flatnonzero(np.abs(x.astype('i4'))>120)
    data=x[max(0,nonzero[0]-640):nonzero[-1]+960].tobytes()
    if seconds and len(data)>seconds*32000:raise ValueError((name,len(data)))
    length=seconds*32000 if seconds else (len(data)+639)//640*640
    return data.ljust(length,b'\0')

def fixtures():
    ASSETS.mkdir(exist_ok=True,parents=True)
    for seconds,n in ((1,"short"),(3,"long")):
        (ASSETS/f"voice{seconds}.pcm").write_bytes(audio(n,seconds))
    rng=np.random.default_rng(125)
    raw=rng.integers(112,214,size=(800,600),dtype=np.uint8)
    im=Image.fromarray(raw).convert("RGB")
    d=ImageDraw.Draw(im)
    d.rounded_rectangle((100,160,500,640),28,fill="#f7f7f3")
    d.text((300,375),"7",font=ImageFont.truetype(str(Path(os.environ['WINDIR'])/'Fonts/arialbd.ttf'),355),anchor="mm",fill="#14201a")
    def jpeg(q):
        f=io.BytesIO()
        im.save(f,format="JPEG",quality=q,optimize=True)
        return f.getvalue()
    options=[jpeg(q) for q in range(5,100)]
    for target in [40,120]:
        b=min(options,key=lambda x:abs(len(x)-1024*target))
        assert abs(len(b)/1024-target)<3,(target,len(b))
        (ASSETS/f"size{target}.jpg").write_bytes(b)
        print("JPEG",target,len(b))
    for i in range(1,51):
        (ASSETS/f"q{i:02}.pcm").write_bytes(audio(f"{i:02}"))
        (ASSETS/f"q{i:02}.jpg").write_bytes((ROOT/"640"/f"{i:02}.jpg").read_bytes())
    # 每个条件内四策略随机交叉。顺序在采集前冻结，安卓与 Java 读取同一清单。
    rnd=random.Random(22142)
    blocks=[(rep,size,seconds) for rep in range(1,6) for size in (40,120) for seconds in (1,3)]
    rnd.shuffle(blocks)
    plan=[]
    for rep,size,seconds in blocks:
        for strategy in rnd.sample(list("ABCD"),4):
            plan.append(f"{strategy} size{size} voice{seconds} {rep} {size} {seconds}")
    (ASSETS/"transport.txt").write_text("\n".join(plan)+"\n","ascii")
    qa=[]
    for i in rnd.sample(range(1,51),50):
        for strategy in rnd.sample(["A","D"],2):
            qa.append(f"{strategy} q{i:02} q{i:02} 1 0 0")
    (ASSETS/"paired.txt").write_text("\n".join(qa)+"\n","ascii")
    dump(ROOT.parent/"实验/回放清单.csv",[{"文件":p.name,"字节":p.stat().st_size,"SHA256":hashlib.sha256(p.read_bytes()).hexdigest()} for p in sorted(ASSETS.iterdir()) if p.is_file()])
if __name__=="__main__":fixtures()
