"""蓝牙联测控制台。连接和推理在工作线程，图片仅供本轮屏幕查看。"""
import argparse
import queue
from pathlib import Path
import socket
import threading
import tkinter as tk
from tkinter import ttk
import time
from PIL import ImageTk

from . import 蓝牙 as bluetooth
from .传输 import serve
from .识图 import decode, Vision

ROOT=Path(__file__).resolve().parents[1]
INK="#153539"
MUTED="#49656b"
BG="#f2f6f5"
TEAL="#006d64"
WHITE="#ffffff"


class Console:
    def __init__(self,root,cpu=False,devices=bluetooth.paired,connector=bluetooth.connect,folder=None):
        self.root=root
        self.folder=Path(folder) if folder else ROOT/"联测记录"
        self.devices=devices
        self.connector=connector
        self.vision=Vision(cpu)
        self.inbox=queue.Queue()
        self.peers=[]
        self.connection=None
        self.worker=None
        self.token=0
        self.closed=False
        self.photo=None
        self.count=0
        self.last_photo=0
        root.title("随身助手联测")
        root.configure(bg=BG)
        width=min(990,root.winfo_screenwidth()-48)
        height=min(702,root.winfo_screenheight()-82)
        root.geometry(f"{width}x{height}")
        root.minsize(min(width,762),min(560,height))
        font="Microsoft YaHei UI"
        style=ttk.Style(root)
        style.theme_use("clam")
        style.configure("TButton",font=(font,10),padding=(12,8),foreground=INK,background=WHITE,borderwidth=1)
        style.map("TButton",foreground=[("disabled","#849b97")],background=[("active","#deeeea")])
        style.configure("Main.TButton",background=TEAL,foreground=WHITE)
        style.map("Main.TButton",background=[("disabled","#9db4b0"),("active","#0b5c54")],foreground=[("disabled","#eef5f4")])
        style.configure("TCombobox",font=(font,10),padding=7,fieldbackground=WHITE)
        style.map("TCombobox",fieldbackground=[("readonly",WHITE)])
        root.option_add("*TCombobox*Listbox.font","{Microsoft YaHei UI} 10")
        def label(parent,text,size=10,fg=INK,bold=False,**options):
            return tk.Label(parent,text=text,fg=fg,bg=parent["bg"],anchor="w",
                font=(font,size,"bold" if bold else "normal"),justify="left",**options)
        title=tk.Frame(root,bg=BG)
        title.pack(fill="x",padx=22,pady=(14,6))
        label(title,"随身视觉助手",18,INK,True).pack(side="left")
        self.pc=label(title,"正在检查本机蓝牙",10,MUTED)
        self.pc.pack(side="right")
        controls=tk.Frame(root,bg=BG)
        controls.pack(fill="x",padx=22,pady=(6,4))
        self.box=ttk.Combobox(controls,state="readonly",font=(font,10))
        self.box.pack(side="left",fill="x",expand=True)
        self.scan=ttk.Button(controls,text="刷新配对",command=self.refresh)
        self.scan.pack(side="left",padx=8)
        self.start=ttk.Button(controls,text="连接手机",style="Main.TButton",command=self.start_or_stop)
        self.start.pack(side="left")
        self.box.bind("<<ComboboxSelected>>",lambda _e:self.start.configure(state="normal" if self.peers else "disabled"))
        self.message=label(root,"",10,TEAL,True,wraplength=width-60)
        self.message.pack(fill="x",padx=24,pady=(4,10))
        center=tk.Frame(root,bg=BG)
        center.pack(fill="both",expand=True,padx=22,pady=(0,10))
        center.columnconfigure(0,weight=42,uniform="c")
        center.columnconfigure(1,weight=58,uniform="c")
        center.rowconfigure(0,weight=1)
        left=tk.Frame(center,bg="#16353a")
        left.grid(row=0,column=0,sticky="nsew",padx=(0,6))
        label(left,"手机发来的画面",11,"#ccede7",True).pack(fill="x",padx=16,pady=10)
        self.preview=label(left,"发送一张照片后在这里查看",11,"#cae2df")
        self.preview.configure(anchor="center")
        self.preview.pack(fill="both",expand=True,padx=12,pady=(0,14))
        self.preview.bind("<Configure>",lambda _e:self.redraw())
        right=tk.Frame(center,bg=WHITE,padx=18,pady=14)
        right.grid(row=0,column=1,sticky="nsew",padx=(6,0))
        wrap=max(300,int(width*.54)-62)
        self.phone=label(right,"尚未连接手机",12,INK,True,wraplength=wrap)
        self.phone.pack(fill="x")
        self.prompt=label(right,"在手机上选择这台电脑，点击“等待电脑连接”。",10,MUTED,wraplength=wrap)
        self.prompt.pack(fill="x",pady=(5,8))
        self.reply=label(right,"",17,TEAL,True,wraplength=wrap)
        self.reply.pack(fill="x",pady=(0,5))
        self.metrics=label(right,"",10,INK,wraplength=wrap)
        self.metrics.pack(fill="x",pady=(0,6))
        label(right,"最近记录",11,INK,True).pack(fill="x",pady=(4,6))
        self.events=tk.Text(right,height=4,background="#f0f6f4",fg=INK,relief="flat",font=(font,10),
                            state="disabled",padx=9,pady=6,wrap="word")
        self.events.pack(fill="both",expand=True)
        foot=tk.Frame(root,bg=BG)
        foot.pack(fill="x",padx=22,pady=(0,14))
        self.warm=ttk.Button(foot,text="预热模型",command=self.warmup)
        self.warm.pack(side="left")
        ttk.Button(foot,text="打开数字卡",command=self.cards).pack(side="left",padx=8)
        ttk.Button(foot,text="清除画面",command=self.clear).pack(side="left")
        self.model=label(foot,"传输检测无需加载模型",9,MUTED)
        self.model.pack(side="right")
        root.protocol("WM_DELETE_WINDOW",self.quit)
        self.refresh()
        root.after(75,self.drain)

    def cards(self):
        from .数字卡片 import show
        card=getattr(self,"digit_card",None)
        if card is None or not card.window.winfo_exists():
            self.digit_card=show(self.root)
        else:
            card.window.deiconify()
            card.window.lift()
            card.window.focus_set()

    def refresh(self):
        self.peers=[]
        self.box.set("")
        self.start.configure(state="disabled")
        try:
            host,self.peers=self.devices()
            self.pc.configure(text=f"本机蓝牙    {host}")
            self.box.configure(values=[p.label() for p in self.peers])
            phones=[i for i,p in enumerate(self.peers) if p.is_phone or "redmi" in p.name.lower()]
            if len(phones)==1:
                self.box.current(phones[0])
                self.start.configure(state="normal")
                self.message.configure(text="确认选择了要测试的手机，并先在手机上开启等待。")
            else:
                self.box.set("请选择已配对的手机")
                self.message.configure(text="请先在系统蓝牙设置中配对手机，完成后点“刷新配对”。")
        except Exception as e:
            self.message.configure(text="检查蓝牙失败  "+str(e))

    def connect_named_phone(self,name,wait_seconds=0):
        matches=[i for i,peer in enumerate(self.peers) if peer.is_phone and peer.name==name]
        if self.worker is not None:
            return
        if len(matches)!=1:
            self.message.configure(text="没有找到唯一匹配的已配对手机，请手动选择。")
            return
        self.box.current(matches[0])
        self.start.configure(state="normal")
        self.start_or_stop(wait_seconds)

    def redraw(self):
        if self.photo is None:
            return
        img=self.photo.copy()
        img.thumbnail((max(2,self.preview.winfo_width()-5),max(2,self.preview.winfo_height()-5)))
        self.pic=ImageTk.PhotoImage(img,master=self.root)
        self.preview.configure(image=self.pic,text="")

    def clear(self):
        self.photo=None
        self.pic=None
        self.last_photo=0
        self.preview.configure(image="",text="发送一张照片后在这里查看")
        self.prompt.configure(text="")
        self.reply.configure(text="")

    def note(self,text):
        self.events.configure(state="normal")
        self.events.insert("end",time.strftime("%H:%M:%S")+"    "+text+"\n")
        if int(self.events.index("end-1c").split(".")[0])>110:
            self.events.delete("1.0","12.0")
        self.events.see("end")
        self.events.configure(state="disabled")

    def warmup(self):
        self.warm.configure(state="disabled")
        self.model.configure(text="正在预热…")
        def run():
            try:
                from PIL import Image
                from io import BytesIO
                raw=BytesIO()
                Image.new("RGB",(240,320),"white").save(raw,"JPEG")
                list(self.vision.ask(raw.getvalue(),"图片的背景是什么颜色？只答颜色。"))
                self.inbox.put((None,"warm",self.vision.model.device))
            except Exception as e:
                self.inbox.put((None,"model_error",str(e)))
        threading.Thread(target=run,daemon=True).start()

    def start_or_stop(self,wait_seconds=0):
        if self.worker is not None:
            self.stop()
            return
        selected=self.box.current()
        if selected<0 or selected>=len(self.peers):
            return
        peer=self.peers[selected]
        self.clear()
        self.count=0
        self.token+=1
        token=self.token
        self.start.configure(text="断开")
        self.box.configure(state="disabled")
        self.scan.configure(state="disabled")
        if wait_seconds:
            self.message.configure(text=f"请在{peer.name}上点击“等待电脑连接”。{wait_seconds} 秒内会自动重试，可点“断开”取消。")
        else:
            self.message.configure(text="正在通过经典蓝牙连接 "+peer.name)
        self.metrics.configure(text="")
        def post(event,content):
            if token==self.token and not self.closed:
                self.inbox.put((token,event,content))
        def run():
            try:
                deadline=time.monotonic()+wait_seconds
                while not self.closed and token==self.token:
                    try:
                        link=self.connector(peer)
                        break
                    except OSError as exc:
                        if getattr(exc,"winerror",None) not in (10049,10061,10108) or time.monotonic()>=deadline:
                            raise
                        time.sleep(min(5,max(0,deadline-time.monotonic())))
                else:
                    return
                with link as conn:
                    if self.closed or token!=self.token:
                        return
                    self.connection=conn
                    serve(conn,self.folder,self.vision.ask,post)
                post("offline","手机已断开，可以重新连接。")
            except Exception as e:
                if getattr(e,"winerror",None) in (10049,10061,10108):
                    post("offline","未找到手机端联测服务。请在手机应用点“等待电脑连接”，保持前台，然后重试。")
                else:
                    post("offline","连接结束。请核对配对、手机等待状态和蓝牙开关。"+str(e)[:128])
        self.worker=threading.Thread(target=run,daemon=True)
        self.worker.start()

    def stop(self,reason="连接已关闭"):
        self.token+=1
        self.worker=None
        conn=self.connection
        self.connection=None
        if conn:
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            conn.close()
        self.start.configure(text="连接手机")
        self.scan.configure(state="normal")
        self.box.configure(state="readonly")
        self.phone.configure(text="尚未连接手机")
        self.message.configure(text=reason)
        self.note(reason)
        self.clear()

    def drain(self):
        if self.closed:
            return
        while not self.inbox.empty():
            token,name,data=self.inbox.get()
            if token is not None and token!=self.token:
                continue
            if name=="device":
                identity=f'{data["model"]}   ·   Android {data["android"]}   ·   API {data["sdk"]}'
                self.message.configure(text="蓝牙已连接。在手机上点“传输检测”或“打开相机”。")
                self.phone.configure(text=identity)
                self.note(identity)
            elif name=="photo":
                try:
                    self.photo=decode(data[0])
                    self.redraw()
                except Exception:
                    self.clear()
                    self.note("无法解码图片")
                self.prompt.configure(text=data[1])
                self.reply.configure(text="")
                self.last_photo=time.monotonic()
                self.metrics.configure(text="照片已收齐，等待模型回答…")
            elif name=="text":
                self.reply.configure(text=self.reply.cget("text")+data)
                self.last_photo=time.monotonic()
            elif name=="warm":
                self.model.configure(text="模型已预热  ·  "+data)
            elif name=="model_error":
                self.model.configure(text="预热失败")
                self.note(data[:160])
                self.warm.configure(state="normal")
            elif name=="result":
                k=data["载荷字节"]/1024
                label=f'#{data["请求编号"]}   {k:g} KiB'
                if data["结果"]!="通过":
                    self.note(label+"  "+data["结果"])
                    continue
                ready=data["手机收齐确认毫秒"]
                if data["类别"]=="数据":
                    self.count+=1
                    label+=f'   {ready:.1f} ms   {data["含确认有效速率kbps"]:.0f} kbps'
                    self.metrics.configure(text=f'本连接累计校验通过 {self.count} 轮\n本轮往返 {data["手机往返毫秒"]:.1f} ms，收到确认 {ready:.1f} ms')
                else:
                    label+=f'   收齐 {ready:.1f} ms   首字 {data["手机首字毫秒"]:.0f} ms'
                    self.metrics.configure(text=label)
                    self.model.configure(text="已使用本地模型")
                self.note(label)
            elif name=="offline":
                self.stop(data)
            data=None
        if self.last_photo and time.monotonic()-self.last_photo>120:
            self.clear()
        self.root.after(75,self.drain)

    def quit(self):
        self.closed=True
        self.stop()
        self.root.withdraw()
        self.vision.close()
        self.root.destroy()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--cpu",action="store_true")
    parser.add_argument("--connect",help="启动时连接指定名称的已配对手机一次")
    parser.add_argument("--wait",action="store_true",help="指定手机尚未进入等待时，最多重试两分钟")
    parser.add_argument("--warmup",action="store_true",help="启动后预热视觉模型")
    args=parser.parse_args()
    window=tk.Tk()
    app=Console(window,args.cpu)
    if args.warmup:
        window.after(100,app.warmup)
    if args.connect:
        window.after(150,app.connect_named_phone,args.connect,120 if args.wait else 0)
    window.mainloop()
