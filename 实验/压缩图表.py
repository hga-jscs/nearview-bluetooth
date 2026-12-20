"""按完整批次绘图。真机链路、桌面回环和离线编码分开存放。"""
from statistics import median
import numpy as np
from .核对结果 import read
from 电脑端.压缩实验 import CASES,METHODS

COLORS=("#607492","#168780","#3054CD")


def compression(path):
    from .绘制结果 import start,finish
    table=read(path)
    raw=path.with_name(path.name.replace("压缩汇总","压缩逐帧"))
    if not raw.is_file():return
    rows=read(raw)
    if len(table)!=3 or len(rows)!=54:return
    fig,(a,b)=start(table[0]["链路"]+"   /   画面压缩与重建确认",
        "固定 480 × 640 画面，JPEG 质量 70   /   每种方法 6 个场景 × 3 组，含首次整图与切换场景   /   不调用模型",
        ratio=[1,1.6])
    a.set_title("18 帧累计图像载荷（KiB）",loc="left",fontsize=12,weight="bold",pad=14)
    totals=[int(r["图像总字节"])/1024 for r in table]
    bars=a.bar(np.arange(3),totals,width=.61,color=COLORS)
    a.bar_label(bars,labels=[f"{v:.1f}" for v in totals],padding=4,fontsize=11)
    a.set_xticks(np.arange(3),["整图 JPEG","背景复用","自适应"]);a.set_ylim(0,max(totals)*1.2)
    b.set_title("开始编码至收到重建确认（毫秒）",loc="left",fontsize=12,weight="bold",pad=14)
    pts=np.arange(6)
    for i,method in enumerate(METHODS):
        for j,case in enumerate(CASES):
            v=[float(r["编码至确认毫秒"]) for r in rows if r["场景"]==case and r["方法"]==method]
            p=j+(i-1)*.245
            b.scatter(p+np.linspace(-.04,.04,3),v,s=16,color=COLORS[i],alpha=.55,label=method if not j else None)
            b.plot([p-.093,p+.093],[median(v)]*2,lw=2.4,color=COLORS[i])
    b.set_xticks(pts,["首帧","静止","小目标","分散变化","平移","切换"])
    b.set_ylim(bottom=0);b.legend(ncols=3,frameon=False,fontsize=9,handlelength=1,columnspacing=1,
              loc="lower right",bbox_to_anchor=(1.02,1.09))
    caption="点为逐帧实测，短横线为 3 次中位数。"
    caption+=("回环用于协议验证，时间不代表蓝牙。" if table[0]["链路"]=="本机回环" else "计时包含编码、摘要、传输、解码和回程，未计入后续的质量评估。")
    finish(fig,path.with_name(path.name.replace("压缩汇总.csv","压缩对照.png")),caption)


def window(path):
    from .绘制结果 import start,finish
    stats=read(path)
    raw=path.with_name(path.name.replace("窗口汇总","窗口逐轮"))
    if not raw.is_file():return
    rows=read(raw)
    if len(stats)!=4 or len(rows)!=20:return
    fig,axes=start(stats[0]["链路"]+"   /   调整图片在途窗口",
        "固定 D 调度，约 120 KiB 图片和 1 秒音频   /   每档 5 轮，轮换起始档位   /   单位为毫秒")
    for ax,key,name in zip(axes,["松手至确认毫秒","接收间隔P95毫秒"],["松手至收齐确认","单轮语音接收间隔 P95"]):
        ax.set_title(name,loc="left",fontsize=12,weight="bold",pad=14)
        for j,size in enumerate((2,4,8,16)):
            v=[float(r[key]) for r in rows if r["结果"]=="通过" and int(r["窗口字节"])==size*1024]
            if not v:continue
            ax.scatter(j+np.linspace(-.12,.12,len(v)),v,s=25,color=COLORS[2],alpha=.58)
            ax.plot([j-.21,j+.21],[median(v)]*2,lw=2.5,color=COLORS[1])
            ax.annotate(f"{median(v):.2f}",(j,max(v)),xytext=(0,8),textcoords="offset points",ha="center",fontsize=10)
        ax.set_xticks(range(4),["2 KiB","4 KiB","8 KiB","16 KiB"])
        ax.set_xlim(-.5,3.5);ax.set_ylim(0,max(.1,ax.get_ylim()[1]*1.16))
    caption="点为每一轮，绿色短横线及数字表示中位数。"
    caption+=("本机回环不用于估算蓝牙收益。" if stats[0]["链路"]=="本机回环" else "每档仅 5 轮，不能据此确定其他设备或环境的最佳窗口。")
    finish(fig,path.with_name(path.name.replace("窗口汇总.csv","窗口对照.png")),caption)


def natural(path):
    from .绘制结果 import start,finish
    rows=read(path)
    fig,(a,b)=start("公开序列   /   不同运动条件下的压缩代价",
        "3 个视频，各取 3 段 × 12 帧   /   每种方案使用相同的 108 帧   /   离线编码，不经过蓝牙",ratio=[1.5,1])
    names=(*METHODS,"H.264","H.265")
    colors=(*COLORS,"#C08235","#8962C3")
    a.set_title("每段平均编码体积（KiB）",loc="left",fontsize=12,weight="bold",pad=14)
    b.set_title("全组平均画质（PSNR，dB）",loc="left",fontsize=12,weight="bold",pad=14)
    for i,name in enumerate(names):
        group=[r for r in rows if r["方法"]==name]
        v=[int(r["图像总字节"])/3072 for r in group[:3]]
        a.bar(np.arange(3)+(i-2)*.165,v,.151,color=colors[i],label=name)
    a.set_xticks(range(3),["Foreman","Hall Monitor","Mobile"])
    a.legend(ncols=5,loc="upper center",bbox_to_anchor=(.5,-.095),frameon=False,fontsize=9,handlelength=1,columnspacing=1)
    bars=b.barh(range(5),[float(r["平均峰值信噪比"]) for r in rows if r["序列"]=="全部"],height=.6,color=colors)
    b.bar_label(bars,fmt="%.2f",padding=4,fontsize=10)
    b.set_yticks(range(5),names);b.invert_yaxis();b.set_xlim(0,44)
    finish(fig,path.with_name("公开序列对照.png"),"JPEG 质量 70，H.264 采用 CRF 23，H.265 采用 CRF 28。编码参数固定，未做等画质匹配。")
