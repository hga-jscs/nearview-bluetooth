"""只从核对过的汇总和编号相符的原始点生成图，不补齐缺测。"""
import math
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import numpy as np
from matplotlib import pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.lines import Line2D
from .核对结果 import V,ROOT,read,run,median,collect,check

DARK="#142442";GRAY="#546989";BLUE="#3156D8";GREEN="#04866D"
PALETTE=("#596A87","#A76C25","#068975","#3257D6")
plt.rcParams.update({"font.sans-serif":["Microsoft YaHei","SimHei","DejaVu Sans"],
    "font.family":"sans-serif","axes.unicode_minus":False,"font.size":10,
    "axes.labelcolor":GRAY,"text.color":DARK,"xtick.color":GRAY,"ytick.color":GRAY,
    "axes.spines.top":False,"axes.spines.right":False,"axes.spines.left":False,
    "axes.edgecolor":"#CFDAED","xtick.major.size":0,"ytick.major.size":0})
def start(title,subtitle,n=2,ratio=None):
    fig,axes=plt.subplots(1,n,figsize=(12,5.3),gridspec_kw={"width_ratios":ratio} if ratio else {})
    fig.subplots_adjust(top=.73,bottom=.21,left=.07,right=.966,wspace=.27)
    fig.text(.053,.904,title,fontsize=18,weight="bold",color=DARK)
    fig.text(.054,.833,subtitle,color=GRAY,fontsize=10.5)
    for ax in axes:
        ax.grid(axis="y",linewidth=.8,color="#E5EBF4");ax.set_axisbelow(True)
        ax.tick_params(pad=7)
    return fig,axes
def finish(fig,path,caption):
    fig.text(.055,.05,caption,color=GRAY,fontsize=10)
    fig.savefig(path,dpi=165,facecolor="white")
    plt.close(fig)
def visual():
    all_rows=read(V/"汇总.csv")
    pack=[r for r in all_rows if r["类别"]=="全部"]
    fig,(left,right)=start("同一批 50 题，改变图像长边","固定问题与 JPEG 质量 70   /   20 题颜色或位置，20 题编号或短文字，10 题计数   /   Qwen3-VL 2B 本机推理")
    left.set_title("每题平均传输量与答对率",loc="left",pad=12,fontsize=12,weight="bold")
    x=[float(r["平均字节"])/1024 for r in pack];y=[int(r["答对"])*2 for r in pack]
    left.plot(x,y,lw=2,color=BLUE,marker='o',ms=8)
    for i,p in enumerate(pack):
        left.annotate(f'{p["长边"]} px    {y[i]}%',(x[i],y[i]),xytext=(0,12),textcoords="offset points",ha="center",color=BLUE,weight="bold")
    left.set(xticks=x,xticklabels=[f"{k:.1f} KiB" for k in x],xlim=(1,32),yticks=np.arange(0,101,20),ylim=(0,105))
    left.yaxis.set_major_formatter("{x:.0f}%")
    right.set_title("不同任务的答对率",loc="left",pad=12,fontsize=12,weight="bold")
    positions=np.arange(3)
    for ix,p in enumerate(pack):
        sub=[s for s in all_rows if s["类别"]!="全部" and s["长边"]==p["长边"]]
        heights=[100*int(t["答对"])/int(t["题数"]) for t in sub]
        bars=right.bar(positions+(ix-1)*.254,heights,width=.215,label=p["长边"]+" px",color=("#8295B5",BLUE,GREEN)[ix])
        right.bar_label(bars,labels=[f"{a:.0f}" for a in heights],fontsize=9,padding=3)
    right.set(xticks=positions,xticklabels=["颜色或位置","编号或短文字","计数"],ylim=(0,121))
    right.set_yticks([0,25,50,75,100]);right.yaxis.set_major_formatter("{x:.0f}%")
    right.legend(ncols=3,frameon=False,loc="upper right",bbox_to_anchor=(1.03,1.158),fontsize=9,handlelength=1,columnspacing=1)
    finish(fig,V/"传输量与正确率.png","每题使用同一张合成原图生成三个版本。横轴按 JPEG 文件字节计，不含音频、分帧头和确认消息。")
def matched(summary):
    details=read(summary.with_name(summary.name.replace("配对汇总","配对逐题")))
    info=read(summary);medium=info[0]["链路"]
    fig,(a,b)=start(medium+"   /   50 题语音回放的首字等待","同一题使用相同的 640 px 图片与录音   /   从发送端松手计至首个非空文字片段   /   单位为毫秒",ratio=[1,1.45])
    a.set_title("累计完成比例",loc="left",fontsize=12,pad=12,weight="bold")
    for i,p in enumerate("AD"):
        v=sorted(collect(details,p+"松手至首字毫秒"))
        a.step(v,100*np.arange(1,len(v)+1)/len(details),where='post',color=PALETTE[3*i],lw=2,label=p+(" 顺序" if p=="A" else " 限窗"))
    a.legend(loc="lower right",frameon=False);a.yaxis.set_major_formatter("{x:.0f}%")
    b.set_title("每题的首字时间差   D − A",loc="left",fontsize=12,pad=12,weight="bold")
    for row in details:
        v=row["D减A松手至首字毫秒"]
        if v!="":b.bar(int(row["编号"]),float(v),width=.8,color=GREEN if float(v)<0 else BLUE)
    b.axhline(0,lw=.9,color=GRAY);b.set_xticks([1,10,20,30,40,50]);b.set_xlim(0,51)
    msg="横轴为题号，负值表示 D 较快。"
    msg+=("本机回环用于验证输入和流程，不能估计蓝牙收益。" if medium=="本机回环" else "计时含语音识别和视觉推理，未计入扬声器播放。")
    finish(fig,summary.with_name(summary.name.replace("配对汇总.csv","首字等待.png")),msg)
def transport(summary):
    stats=read(summary);medium=stats[0]["链路"]
    raw_path=summary.with_name(summary.name.replace("调度汇总.csv","调度逐轮.csv"))
    if not raw_path.is_file():
        print("缺少逐轮数据，跳过调度绘图",summary.name)
        return
    raw=read(raw_path)
    if len(raw)!=80:
        print("混有中断或多次回放，未合并绘图",summary.name);return
    conditions=[("40","1"),("40","3"),("120","1"),("120","3")]
    fig,axes=start(medium+"   /   80 轮图像与语音调度对照","每个条件重复 5 次，散点表示单轮，短横线表示中位数   /   单位为毫秒")
    for ax,key,name in zip(axes,["松手至确认毫秒","语音间隔P95毫秒"],["松手至电脑收齐确认","电脑端语音包到达间隔 P95"]):
        ax.set_title(name,loc="left",pad=13,fontsize=12,weight="bold")
        for i,(kb,sec) in enumerate(conditions):
            for j,p in enumerate("ABCD"):
                group=[r for r in raw if r["策略"]==p and (r["设定KiB"],r["设定秒"])==(kb,sec) and r["结果"]=="通过"]
                values=collect(group,key)
                if not values:continue
                x=i+(j-1.5)*.20
                ax.scatter(x+np.linspace(-.051,.051,len(values)),values,alpha=.67,s=18,color=PALETTE[j])
                ax.plot([x-.067,x+.067],[median(values)]*2,color=PALETTE[j],lw=2.8)
        ax.set_xticks(range(4),[f"{kb} KiB\n{sec} 秒" for kb,sec in conditions])
        ax.set_ylim(bottom=0);ax.set_xlim(-.5,3.5)
    fig.legend(handles=[Line2D([],[],lw=2.8,color=c,label=n) for c,n in zip(PALETTE,("A 顺序","B 先入先出","C 语音优先","D 语音优先且限窗"))],
        ncols=4,bbox_to_anchor=(.975,.965),loc="upper right",frameon=False,handlelength=1.35,columnspacing=1.15)
    note="D 的图片窗口为 4 KiB。语音包标称 20 ms，右图的 P95 在每轮内计算。"
    note+="该图不代表蓝牙表现。" if medium=="本机回环" else "每格仅 5 轮，不估计跨轮尾部时延。"
    finish(fig,summary.with_name(summary.name.replace("调度汇总.csv","调度对照.png")),note)
    if medium!="蓝牙":return
    fig,(left,right)=start("蓝牙传输   /   第一个语音包等了多久","左图按手机时钟计算，右图按电脑时钟计算。每组显示 5 轮中位数，标注单位为毫秒。")
    for ax,field,title in [(left,"首包排队中位毫秒","手机录好首包至开始写入"),(right,"电脑首包等待中位毫秒","电脑接到请求至收到首个语音包")]:
        ax.set_title(title,loc="left",pad=11,fontsize=12,weight="bold")
        for j,p in enumerate("ABCD"):
            values=[float(s[field]) if s[field]!="" else np.nan for s in stats if s["策略"]==p]
            bars=ax.bar(np.arange(4)+(j-1.5)*.206,values,width=.185,color=PALETTE[j])
            ax.bar_label(bars,labels=[("<1" if v<1 else f"{v:.0f}") if np.isfinite(v) else "" for v in values],fontsize=8,padding=3)
        ax.set_xticks(range(4),[f"{kb} KiB\n{sec} 秒" for kb,sec in conditions])
        ax.set_ylim(0,max(1,max(collect(stats,field),default=0)*1.17));ax.set_xlim(-.53,3.53)
    fig.legend(handles=[Line2D([],[],lw=3,color=c,label=n) for c,n in zip(PALETTE,("A 顺序","B 先入先出","C 语音优先","D 语音优先且限窗"))],
        ncols=4,bbox_to_anchor=(.975,.965),loc="upper right",frameon=False,handlelength=1.35,columnspacing=1.15)
    finish(fig,summary.with_name(summary.name.replace("调度汇总.csv","语音首包.png")),"相邻音频包的间隔不含第一个包到来前的等待。电脑端从收到 BEGIN 开始，包含第一帧标称 20 ms 的采集时间及链路影响。")
if __name__=="__main__":
    from .压缩图表 import compression,window,natural
    run();visual()
    for d in (ROOT/"本机检查",ROOT/"联测记录",ROOT/"接口记录"):
        for p in d.rglob("*配对汇总.csv"):matched(p)
        for p in d.rglob("*调度汇总.csv"):transport(p)
        for p in d.rglob("*压缩汇总.csv"):compression(p)
        for p in d.rglob("*窗口汇总.csv"):window(p)
        for p in d.rglob("公开序列汇总.csv"):natural(p)
