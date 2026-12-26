"""单次实验的同名底表、可投影图和离线摘要。"""
from html import escape
from statistics import median
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib import font_manager
from .队列统计 import MEASURES, WAIT, FIRST, GAP, TEXT, LOADS, CASES, METHODS

INK="#18354a"
DET="#48667b"
ACC="#008273"
RED="#bf572d"
GRAY="#e3ebee"
PAL=["#526c94","#cc652c","#8261ac",ACC]
TITLES=["松手至确认","电脑首包等待","轮内接收间隔 P95"]
NAME={"short":"短版","standard":"标准版","full":"含问答版","extra":"扩展版"}


def setup():
    fonts={f.name for f in font_manager.fontManager.ttflist}
    face=next((n for n in ["Microsoft YaHei","SimHei","Noto Sans CJK SC","Source Han Sans SC","SimSun"] if n in fonts),"sans-serif")
    plt.rcParams.update({"font.family":face,"axes.unicode_minus":False,"font.size":11,
        "axes.edgecolor":GRAY,"axes.labelcolor":DET,"axes.spines.right":False,"axes.spines.top":False,
        "axes.titlesize":13,"axes.titlepad":12,"text.color":INK,"xtick.color":DET,"ytick.color":DET,
        "figure.facecolor":"white","axes.facecolor":"white","axes.axisbelow":True})


def source(a):
    return "真机 RFCOMM" if a.base["来源"]=="真机 RFCOMM" else "本机回环 · 仅验证流程"


def layout(title,caption,rows=1,cols=1,h=6):
    fig,grid=plt.subplots(rows,cols,figsize=(13.6,h),squeeze=False)
    fig.subplots_adjust(left=.085,right=.966,top=1-1.28/h,bottom=.92/h,wspace=.32,hspace=.59)
    fig.text(.042,1-.46/h,title,fontsize=20,fontweight="bold",color=INK)
    fig.text(.043,1-.81/h,caption,fontsize=11,color=DET)
    for ax in grid.ravel():ax.grid(axis="y",color=GRAY,linewidth=.8)
    return fig,grid


def save(a,name,fig,caption):
    foot=source(a)
    if a.base["来源"]=="真机 RFCOMM":
        foot+=" · "+("模拟动态取景" if name=="图7 模拟取景" else ("角色静音检测" if name.startswith("图7") else "内置素材回放"))
    fig.text(.043,.26/fig.get_figheight(),caption,fontsize=10,color=DET)
    fig.text(.959,.26/fig.get_figheight(),foot,ha="right",fontsize=10,color=ACC)
    fig.savefig(a.folder/"figures"/(name+".png"),dpi=155)
    plt.close(fig)


def dot(ax,groups,ticks,title,unit="ms",color=ACC):
    for i,vals in enumerate(groups):
        if not vals:continue
        xs=[i+(j-(len(vals)-1)/2)*.35/max(1,len(vals)-1) for j in range(len(vals))]
        ax.scatter(xs,vals,s=26,alpha=.66,color=color,linewidths=0)
        y=median(vals)
        ax.plot([i-.27,i+.27],[y,y],color=INK,lw=2.2)
        ax.annotate(f"{y:.1f}" if abs(y)>=1 else f"{y:.3f}",(i,y),xytext=(0,9),textcoords="offset points",ha="center",fontsize=10,
                    bbox=dict(facecolor="white",edgecolor="none",alpha=.88,pad=.7))
    ax.set_xticks(range(len(ticks)),ticks)
    ax.set_title(title+"  /  "+unit)
    ax.set_xlim(-.55,len(ticks)-.45)
    ax.set_ylim(0,max(ax.get_ylim()[1]*1.2,.01))


def baseline(a,name,rows):
    ping={r["计划ID"]:r["本套往返中位毫秒"] for r in rows}
    fig,axes=layout("不同载荷下的等待和有效速率","每个点代表一套内的中位数，横线为各套中位数。速率分子只计业务载荷，分母含校验与回执。",1,2)
    sizes=[10,40,80,160]
    for i,(field,title,unit) in enumerate([("确认毫秒","收齐确认","ms"),("有效速率kbps","含确认有效速率","kbps")]):
        ax=axes[0,i]
        dot(ax,[[r[field] for r in rows if r["载荷KiB"]==k] for k in sizes],sizes,title,unit,[ACC,PAL[0]][i])
        ax.set_xlabel("载荷 / KiB")
    save(a,name,fig,"各套 PING 往返中位数（ms）  "+"  /  ".join(f"{k:.1f}" for k in ping.values()))


def timeline(a,name,rows):
    fig,axes=layout("提前传图后，第一包语音何时到达","第一套完整调度  ·  120 KiB  ·  1 秒语音  ·  重复 1。手机与电脑各自从零计时，横向位置不代表单向时延。",4,2,8.6)
    fig.subplots_adjust(left=.135,right=.953,hspace=.48,wspace=.28)
    for i,p in enumerate("ABCD"):
        sub=[r for r in rows if r["策略"]==p]
        if not sub:continue
        for j,side in enumerate(("手机","电脑")):
            ax=axes[i,j]
            data=[r for r in sub if r["原始端"]==side]
            for y,evt in enumerate(("PCM","IMG_CHUNK") if not j else ("AUDIO","DATA")):
                stamps=[r["相对毫秒"] for r in data if r["事件"]==evt]
                ax.vlines(stamps,y-.3,y+.3,color=ACC if not y else PAL[0],linewidth=.92)
            ax.set_yticks([0,1],["语音","图片"])
            ax.grid(False,axis="y")
            ax.set_ylim(-.65,1.95)
            ax.set_xlim(0,max(r["相对毫秒"] for r in rows if r["原始端"]==side)*1.04+.01)
            if not j:
                for r in data:
                    if r["事件"] in ("RELEASE","READY"):
                        ax.axvline(r["相对毫秒"],color=RED if r["事件"]=="RELEASE" else INK,ls="--",lw=1.6)
                ax.text(-.23,.49,p,fontsize=17,fontweight="bold",va="center",color=PAL[i],transform=ax.transAxes)
                note=f'松手前写图 {int(data[0]["松手前已写图字节"])/1024:.1f} KiB'
            else:
                note=f'首包 {data[0][FIRST]:.1f} ms'
            ax.text(.993,.845,note,ha="right",transform=ax.transAxes,fontsize=9,color=DET,
                    bbox=dict(facecolor="white",edgecolor="none",pad=.6))
            if i==0:ax.set_title(["手机发送  /  相对按下，ms","电脑接收  /  相对 BEGIN，ms"][j])
    save(a,name,fig,"竖线表示一包数据。橙色虚线标记松手，深色虚线标记收齐确认。图片写入套接字后仍可能排队。")


def schedule(a,name,rows):
    fig,axes=layout("四种调度的等待与语音连续性","A 说完发图     B 先到先发     C 语音优先     D 语音优先并限制图片在途量为 4 KiB。每个点代表一套，横线为各套中位数。",3,4,9)
    fig.subplots_adjust(left=.104,wspace=.33,hspace=.52)
    for j,(kb,sec) in enumerate(LOADS):
        for i,metric in enumerate(MEASURES):
            ax=axes[i,j]
            pts=[[r[metric] for r in rows if (r["设定KiB"],r["设定秒"],r["条件"])==(kb,sec,p)] for p in "ABCD"]
            dot(ax,pts,list("ABCD"),"","ms",PAL[[3,0,2][i]])
            ax.set_title(f"{kb} KiB  ·  {sec} 秒" if not i else "")
            if not j:ax.set_ylabel(TITLES[i]+" / ms",labelpad=9)
    save(a,name,fig,"各面板独立定标。首包包含采集和排队。间隔 P95 在每轮相邻包间计算，再取套内中位数。")


def trends(a,name,rows):
    fig,axes=layout("限制图片在途量后，三项等待怎样变化","120 KiB  ·  1 秒语音。每套只保留同一重复、相同图片与录音的五对差值，取其中位数。负值表示 D 耗时更短。",1,3,5.8)
    for i,k in enumerate(MEASURES):
        ax=axes[0,i]
        y=[r[k] if r["完整"] else float("nan") for r in rows]
        ax.axhline(0,color=INK,ls="--",lw=1.1)
        ax.plot(range(len(rows)),y,color=ACC,marker="o",lw=1.8)
        valid=[v for v in y if v==v]
        for x,v in enumerate(y):
            if v!=v:continue
            if len(y)>5 and x not in (y.index(min(valid)),y.index(max(valid))):continue
            offset=-16 if len(y)>5 and v==min(valid) else 9
            ax.annotate(f"{v:+.1f}",(x,v),xytext=(0,offset),textcoords="offset points",ha="center",fontsize=9,
                        bbox=dict(facecolor="white",edgecolor="none",alpha=.94,pad=.7))
        ax.set_title(TITLES[i]+" / ms")
        ax.set_xticks(range(len(rows)),[r["计划ID"][1:3] for r in rows])
        ax.set_xlabel("实验组")
        ax.margins(.12,.22)
    save(a,name,fig,"D 减 A。所有重复来自同一条连接，不能视作独立连接。")


def window(a,name,rows):
    fig,axes=layout("允许多少图片数据同时在途","固定 120 KiB 图片、1 秒语音和策略 D。各点为套内中位数，横线为各套中位数。",1,2)
    sizes=(2,4,8,16)
    for i,k in enumerate(MEASURES[:2]):
        ax=axes[0,i]
        dot(ax,[[r[k] for r in rows if r["条件"]==n] for n in sizes],sizes,TITLES[i],color=PAL[3-i*3])
        ax.set_xlabel("窗口 / KiB")
    save(a,name,fig,"各档实测在途峰值（B）  "+"  /  ".join(str(max((r["峰值字节"] for r in rows if r["条件"]==n),default="缺")) for n in sizes))


def compression(a,name,rows):
    fig,axes=layout("节省上行字节，能否抵消编码开销","以同一输入的整图 JPEG 为基准。绿色表示节省字节或缩短等待。确认已经包含重建时间。",1,2,6.8)
    fig.subplots_adjust(left=.13,right=.946,wspace=.44)
    index={(r["场景"],r["方法"]):r for r in rows}
    colors=LinearSegmentedColormap.from_list("benefit",["#db7343","#f5f7f8","#008475"])
    for j,metric in enumerate(("上行节省百分比","编码至确认毫秒差")):
        ax=axes[0,j]
        z=[[index.get((s,m),{}).get(metric,float("nan")) for m in METHODS[1:]] for s in CASES]
        scale=max(.01,max(abs(r[metric]) for r in rows))
        ax.imshow(z,aspect="auto",cmap=colors if not j else colors.reversed(),vmin=-scale,vmax=scale)
        ax.set_xticks(range(2),METHODS[1:])
        ax.set_yticks(range(6),CASES)
        ax.set_title(["按总字节计算的上行节省率  /  %","逐对编码至确认差的中位数  /  ms"][j])
        ax.grid(False)
        for y,line in enumerate(z):
            for x,num in enumerate(line):
                ax.text(x,y,f"{num:+.2f}" if num==num else "缺",ha="center",va="center",fontsize=13,
                    color="white" if abs(num)>.67*scale else INK)
    parts=[]
    for m in METHODS[1:]:
        subset=[r for r in rows if r["方法"]==m]
        error=next((r["小目标误差"] for r in subset if r["场景"]=="细节变化"),"")
        parts.append(f'{m}回退整图 {sum(r["回退整图数"] for r in subset)} 帧，细节误差 {error}')
    save(a,name,fig,"     ".join(parts)+"。首帧不计回退。")


def optional(a,name,rows):
    if name.startswith("图6"):
        fig,axes=layout("收齐提前后，首字也会提前吗","同一道题内计算 D 减 A。左下方表示两项都缩短，右上方表示两项都变长。")
        ax=axes[0,0]
        for order,color in zip("AD",PAL[::3]):
            part=[r for r in rows if r["先行"]==order]
            ax.scatter([r[WAIT] for r in part],[r[TEXT] for r in part],label=f"{order} 先行 · {len(part)} 题",c=color,s=45,alpha=.83)
        ax.axhline(0,color=INK,ls="--",lw=1)
        ax.axvline(0,color=INK,ls="--",lw=1)
        ax.set_xlabel("确认差 / ms")
        ax.set_ylabel("首字差 / ms")
        ax.legend()
        overall=a.tables["配对先后顺序"][0]
        note="首字更快 {首字更快} 题，持平 {首字持平} 题，更慢 {首字更慢} 题。答对题数 A {A答对}，D {D答对}。".format(**overall)
    elif name=="图7 模拟取景":
        fig,axes=layout("模拟说话过程中改变画面","U 无图，J 静态，M 中间变化。每点对应一个请求，旁边标注实际发送帧数。")
        ax=axes[0,0]
        for k,color in zip("UJM",PAL):
            part=[r for r in rows if r["条件"]==k]
            for r in part:
                ax.annotate(str(r["实际帧数"]),(r["图片字节"]/1024,float(r[WAIT])),xytext=(5,2),textcoords="offset points",fontsize=8)
            ax.scatter([r["图片字节"]/1024 for r in part],[float(r[WAIT]) for r in part],label=k,s=39,c=color,alpha=.7)
        ax.set_xlabel("图片 / KiB")
        ax.set_ylabel("松手至确认 / ms")
        ax.legend()
        note="仅比较链路和等待。预编码画面与录音不覆盖摄像头曝光和麦克风采样。"
    else:
        fig,axes=layout("角色语音合成与下行","仅计正式静音检测。合成完成后还需要传输音频、手机装载并回传确认。",1,2)
        for i,k in enumerate(("合成毫秒","发送至手机装载确认毫秒")):
            ax=axes[0,i]
            ax.bar([r["计划ID"][1:] for r in rows],[r[k] for r in rows],color=[ACC,PAL[0]][i])
            ax.set_title(k[:-2]+" / ms")
            ax.set_xlabel("正式轮次")
        note=f"手机确认装载 {len(rows)} 次。预热 R00 单列，未测扬声器出声。"
    save(a,name,fig,note)


def table(rows,keys):
    if not rows:return ""
    def fmt(value):
        if isinstance(value,float):return f"{value:,.2f}"
        return escape(str(value))
    head="".join(f"<th>{escape(label)}</th>" for label in keys.values())
    body="".join("<tr>"+"".join(f"<td>{fmt(r.get(k,'—'))}</td>" for k in keys)+"</tr>" for r in rows)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


STYLE="""*{box-sizing:border-box}body{margin:0;background:#f2f6f8;color:#19364a;font:16px/1.7 'Microsoft YaHei',sans-serif}
main{max-width:1120px;margin:auto;padding:36px 20px}header,section{background:white;padding:26px 32px;border:1px solid #dde6eb;border-radius:14px;margin:0 0 20px}
header{background:#143448;color:white}b,a{color:#007665}header small{color:#95e0d2;letter-spacing:.08em}
h1,h2,h3,p{margin:0 0 .55em}h1{font-size:30px}h2{font-size:21px}h3{font-size:16px;margin-top:20px}small{color:#577186}
img{width:100%;height:auto}a{display:inline-block;text-decoration:none;margin:4px 18px 4px 0}
.scroll{overflow-x:auto;margin:14px 0}table{width:100%;border-collapse:collapse;white-space:nowrap;font-size:14px;font-variant-numeric:tabular-nums}
th,td{text-align:right;border-bottom:1px solid #dfe9ec;padding:8px}th{color:#415f73;background:#eff5f6;font-weight:500}
td:first-child,th:first-child{text-align:left}tbody tr:hover{background:#f6fafb}.warn{color:#9e4218}span{color:#ace8d7}
@media(max-width:700px){main{padding:8px}header,section{padding:15px}h1{font-size:23px}}
@media print{header,section{break-inside:avoid}body,header{background:white;color:#18354a}main{padding:0}}"""


def contrasts(rows,window=False):
    """显示同条件逐对相减的分布和缺失，不从图上的两条中位线作差。"""
    output=[]
    for row in rows:
        if row["指标"]!=WAIT or row["对照"]=="4−4 KiB":continue
        if not window and row["对照"]!="D−A" and (row["设定KiB"],row["设定秒"])!=(120,1):continue
        selected={r["指标"]:r for r in rows if all(r[k]==row[k] for k in ("设定KiB","设定秒","对照"))}
        output.append(dict(图片=row["设定KiB"],语音=row["设定秒"],配对=row["对照"],套数=row["有效数量"],
            缺对=row["缺对数"],**{m:selected[m].get("中位数","—") for m in MEASURES}))
    output.sort(key=lambda r:(r["图片"],r["语音"],int(r["配对"].split("−")[0]) if window else r["配对"]))
    return table(output,{"图片":"图片 / KiB","语音":"语音 / 秒","配对":"配对","套数":"完整套数","缺对":"缺对",
                         WAIT:"确认差 / ms",FIRST:"首包差 / ms",GAP:"间隔 P95 差 / ms"})


def page(a):
    tier=NAME[a.run["配置"]["tier"]]
    n=a.total
    stamp=a.run["开始时刻"].replace("T"," ")[:19]
    elapsed=round(n["实际秒"])
    title=f"近景助手 · {tier}实验"
    html=['<!DOCTYPE html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{title}</title><style>{STYLE}</style><main>",
        f'<header><small>{source(a)}　/　{stamp} 开始</small><h1>{title}</h1>',
        f'<p>完成 <span>{n["完整套数"]} / {n["计划套数"]}</span> 套　通过 <span>{n["通过"]} / {n["计划条数"]}</span> 次　用时 {elapsed//60} 分 {elapsed%60} 秒</p>',
        f'<small>运行 {a.base["运行ID"]}　·　连接 {a.batch}　·　{escape(a.run["状态"])}</small></header>']
    if a.base["来源"]!="真机 RFCOMM":
        html.append('<section class="warn">本机 TCP 回环仅验证程序和分析流程。主线可能加速播放，问答和装载可能使用固定响应。请勿用于评价蓝牙、推理或手机音频性能。</section>')
    html.append("<section><h2>采集与核验</h2>")
    if a.issues:
        html.append(f'<p class="warn">发现 {len(a.issues)} 项异常，解释前请查看<a href="derived/核验异常.csv">核验异常</a>。</p>')
    html.append(table(a.tables["表1 样本与时间成本"],dict(项目="模块",计划条数="计划",已发起="发起",通过="通过",失败="失败",取消="取消",
        中断="中断",待查="待查",未启动="未启动",完整套数="完整套",实际秒="用时 / 秒")))
    html.append(f'<p>启动后记录到 {n["开始后人工介入次数"]} 次人工介入，核验异常 {len(a.issues)} 项。合计用时包含套间切换。</p>')
    if a.sync:
        html.append("<p>本连接对时共 {总轮数} 轮，{有效轮数} 轮通过独立复核。有效轮次的半宽中位数为 {半宽中位毫秒} ms。所有时差在同一设备上计算。</p>".format(**a.sync))
    html.append('<a href="derived/表1 样本与时间成本.csv">表 1　样本与时间成本</a><a href="derived/表2 稳定性.csv">表 2　稳定性</a></section>')
    rows=a.tables["调度跨套差"]
    focus=[r for r in rows if (r["对照"],r["设定KiB"],r["设定秒"])==("D−A",120,1) and r.get("完整套数")]
    if focus:
        html.append("<section><h2>120 KiB 图片和 1 秒语音同时发送时，用户少等了多久？</h2>")
        if a.base["来源"]=="真机 RFCOMM" and not a.issues:
            def change(value):
                return f'{"少等" if value<0 else "多等"} {abs(value):.1f} ms' if value else "等待时间相同"
            x,y,z=[r["中位数"] for r in focus]
            html.append(f'<p>与说完才发图的 A 相比，D 让语音优先发送，并把未确认的图片限制在 4 KiB。手机松手后<b>{change(x)}</b>，电脑收到第一包语音前<b>{change(y)}</b>。后续语音包的间隔 P95 变化了 {z:+.1f} ms。</p>')
        html.append("<p>每套按相同素材和重复号配成五对。先算每一对的 D 减 A，再取套内中位数，最后比较各套。负值表示 D 等待更短。所有时间单位为毫秒。</p>")
        html.append(table(focus,dict(指标="同一套内的差值",中位数="中位数",下四分位="下四分位",上四分位="上四分位",
             改善套数="改善套数",完整套数="完整套数",前半程="前半程",后半程="后半程")))
        html.append('<small>语音间隔 P95 由每一轮相邻音频包的时间差计算。重复来自同一连接，结论仅适用于本次设备、素材与链路条件。</small></section>')
    for name in a.figures:
        html.append(f'<section><img src="figures/{name}.png" alt="{name}"><a href="derived/{name}.csv">{name} · 底表</a><a href="figures/{name}.png">查看原图</a>')
        if name=="图3 调度取舍":
            html.append("<h3>调度差值</h3><p>B 减 A 看提前传图，C 减 B 看语音优先，D 减 C 看 4 KiB 窗口的影响。D 减 A 同时包含三项改变。</p>")
            html.append(contrasts(rows))
            html.append('<a href="derived/调度逐对差.csv">每对原始差值</a><a href="derived/调度跨套差.csv">全部调度条件</a>')
        if name=="图4 窗口":
            html.append("<h3>与同套 4 KiB 窗口配对比较</h3><p>限窗越紧，一次允许排队的图片越少。比较确认与语音首包时，两列都越低越好。这里单独运行四档窗口，与调度中的 D 分开统计。</p>")
            html.append(contrasts(a.tables["窗口跨套差"],True))
            html.append('<a href="derived/窗口逐对差.csv">逐轮窗口差值</a>')
        if name=="图5 压缩":
            detail={r["方法"]:r for r in a.figures[name] if r["场景"]=="细节变化"}
            if len(detail)==2 and a.base["来源"]=="真机 RFCOMM" and not a.issues:
                html.append("<h3>画面里只有一个小目标变化时</h3>")
                html.append(table([dict(方法="整图 JPEG",上行节省百分比=0,编码至确认毫秒差=0,
                    小目标误差=detail["自适应"]["整图小目标误差"],有效数量=detail["自适应"]["有效数量"]),*detail.values()],
                    dict(方法="方法",有效数量="帧数",上行节省百分比="上行节省 / %",编码至确认毫秒差="编码至确认差 / ms",小目标误差="小目标误差")))
            html.append("<p>负的上行节省率表示数据增加。编码至确认差为负，说明省下的时间抵消了编码开销。小目标误差表示 6 × 4 像素细节区域的平均绝对通道误差，越小越好。回退到整图仍计入比较。</p>")
            html.append('<a href="derived/压缩逐对差.csv">编码、传输、重建与图像质量</a>')
        if name=="图6 配对问答":
            html.append(table(a.tables["配对先后顺序"],{"先行":"先行","有效数量":"配对题数","A答对":"A 答对","D答对":"D 答对",
                WAIT:"确认差 / ms",TEXT:"首字差 / ms","首字更快":"D 首字更快","首字持平":"持平","首字更慢":"更慢"}))
            html.append("<small>50 题共用 9 种录音。答错的完整请求也计入时延，传输失败及缺对另列。</small>")
        if name=="图7 模拟取景":
            html.append('<a href="derived/取景逐对差.csv">同一录音的 J 减 U、M 减 J</a>')
        if name.startswith("图7补充"):
            html.append('<a href="derived/角色静音逐轮.csv">全部检测，含预热与装载结果</a>')
        html.append("</section>")
    html.append('<section><h2>复核入口</h2><a href="derived/">全部分析表</a><a href="raw/">原始记录</a><a href="原始摘要.json">原始文件摘要</a><p><small>按计划 ID、请求号和原始文件复核。角色检测用原文件行号。原始目录含设备信息，仅在本机保留。</small></p></section></main></html>')
    tmp=a.folder/"实验摘要.html.tmp"
    tmp.write_text("\n".join(html),encoding="utf8")
    tmp.replace(a.folder/"实验摘要.html")


def report(a):
    setup()
    (a.folder/"figures").mkdir(exist_ok=True)
    plotters={"图1":baseline,"图2":timeline,"图3":schedule,"图3补充":trends,"图4":window,"图5":compression}
    for name,rows in a.figures.items():
        plotters.get(name.split()[0],optional)(a,name,rows)
    page(a)
