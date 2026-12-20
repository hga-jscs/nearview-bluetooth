# 近景助手 · 蓝牙视觉问答

用 Android 手机模拟第一视角摄像头，通过经典蓝牙 RFCOMM 向 Windows 电脑发送一张照片和文字或语音问题。电脑在本地运行 Qwen3-VL，或把图片和问题文字交给所选的视觉 API，回答分段返回手机。适合研究语音和图片共用窄带链路时的排队、传输与回答延迟。

[开发包（源码和 APK）](https://github.com/hga-jscs/nearview-bluetooth/releases/latest/download/nearview-development.zip) · [下载源码 ZIP](https://github.com/hga-jscs/nearview-bluetooth/archive/refs/heads/main.zip) · [安卓调试包](https://github.com/hga-jscs/nearview-bluetooth/releases/latest/download/nearview.apk) · [版本与校验值](https://github.com/hga-jscs/nearview-bluetooth/releases/latest)

## 电脑端 0.5.1

[语音对照、现场验收与复现](开发说明/语音对照/README.md) · [50 题逐题结果](开发说明/语音对照/语音逐题.csv)

- 手机继续使用 0.5。打开「现场验收.cmd」，连接手机后能连续拍摄三张大号数字卡，断开重连再拍第四张。可全程使用默认文字问题。验收只用本地模型，不改变网络设置。
- 「开始联测」默认用 Vosk。安装可选模型后，在连接前勾选「语音精听」，即可由 SenseVoice 在本机复核现场语音。配对回放仍使用 Vosk。50 题合成提问的本机问答从 20 题答对提高到 26 题，额外转写耗时中位数约 380 毫秒。
- 「数据审计」可查看现场记录、语音对照及各题结果。随附的合成样例无需手机、模型或密钥即可复核。

## 0.5 版新增的实验

[压缩方法、真机结果与适用范围](开发说明/压缩实验.md)  ·  [三种传输对照图](开发说明/压缩对照.png)  ·  [四档窗口对照图](开发说明/窗口对照.png)

- 手机「拍照提问」和「语音提问」下方新增「画面传输」。默认整图 JPEG。固定视角连续提问时可选「自适应」。首帧发整图，后续按内容复用背景、发送变化块或重新发整图。差分传输只在本地推理且两端都支持 0.5 时启用。取景缩略图为手机原图，电脑显示实际重建结果。
- 手机「实验」新增三种压缩的 54 帧对照和四档窗口的 20 轮对照。两项都不启动相机、麦克风或推理服务，无需 API 密钥。按住说话时，调度策略和在途窗口仍在「语音传输设置」里调整。
- 工作台顶部「数据审计」按批次展示图表及逐条记录。选择「重新核对」从现有文件复算，选择「原始文件」打开数据所在目录。「仅汇总」表示仓库示例不附原始事件，「未完成」不计入整套实验。压缩、窗口、调度和配对回放分别统计。只有完成整组后才运行「汇总实验.cmd」导出图表。

## 从这里开始

使用 Windows 10/11 x64，安装 Python 3.11 x64（包含 Tk）或 uv。想继续提交代码，建议直接克隆。仅想看界面和数据，可以下载 ZIP 并解压到可写目录。

```powershell
git clone --depth 1 https://github.com/hga-jscs/nearview-bluetooth.git
cd nearview-bluetooth
.\安装开发环境.cmd
```

安装脚本优先使用 uv，其次使用 py 或 python，在当前目录建立独立的 `.venv`。初次安装需联网下载 Python 依赖，默认不下载模型。双击相应入口即可继续。

| 目标 | 入口 | 还需要什么 |
|---|---|---|
| 逐题看图和比较 A、D 实测回答 | `查看视觉测试.cmd` | 无需手机、密钥或模型 |
| 开发电脑端界面、执行自动化测试 | `开始联测.cmd` 或下文测试命令 | 没有手机也可以打开工作台 |
| 拍照后用 API 问答 | 工作台的「本地模型 · 设置」 | 支持图片的 API 密钥和已配对手机 |
| 按住说话、语音回放 | 安装时运行 `.\安装开发环境.cmd -Speech` | 安装 Vosk，下载约 42 MiB 中文模型 |
| 完全离线的本地推理 | `.\安装开发环境.cmd -Local` | 另备本地视觉权重与 llama.cpp |
| 精听和语音对照 | `.\安装开发环境.cmd -Local -EnhancedSpeech` | 另下约 158 MiB 的精听模型，本地视觉权重另备 |
| 四张实拍和重连 | `现场验收.cmd` | 先配好本地视觉推理，拍照不需开启麦克风 |
| 真机测速、压缩、窗口与 80 轮调度对照 | 手机「实验」页 | 只需要电脑端和蓝牙，无需模型 |
| 核对自己的完整批次并生成图表 | `汇总实验.cmd` | 先等手机显示整组结束 |

### 视觉 API

1. 未连接手机时打开「本地模型 · 设置」，选择「视觉 API」。起步建议使用百炼北京地域的 [qwen3.5-flash](https://help.aliyun.com/zh/model-studio/qwen3-5-flash)，流式返回，并关闭此模型的深度思考。实际延迟需要在自己的网络上测量。
2. 在[百炼控制台获取对应地域的密钥](https://help.aliyun.com/zh/model-studio/get-api-key)，填到密码框。默认地址为 `https://dashscope.aliyuncs.com/compatible-mode/v1`。也可粘贴[业务空间的兼容地址](https://help.aliyun.com/zh/model-studio/qwen-vl-compatible-with-openai)。其他服务需支持 Chat Completions、图片 Data URL 和文字回答，地址可带或不带 `/chat/completions`。
3. 点击「应用设置」。这一步不会发送图片。可点击「测速一次」，发送内置合成题图，测得电脑发起请求到首字和全文的时间。每次点击会产生一次真实请求，可能计费，不含手机蓝牙传输和语音识别时间。
4. 连接手机后，顶部会标明当前推理方式。更换服务前先断开手机。工作台每次启动默认本地推理，密钥只在当前进程中使用。也可在启动前设置环境变量 `NEARVIEW_API_BASE`、`NEARVIEW_API_MODEL`、`NEARVIEW_API_KEY` 预填设置。不要把密钥写入代码、命令文件、截图或提交记录。

**数据边界**　API 模式下图片与问题文字会发给所选服务，音频只在电脑本地识别。服务商可能保留请求内容，勿拍摄敏感材料。使用远端服务需要 HTTPS，本机回环调试允许 HTTP。不会静默回退到其他服务。100 次 API 回放默认关闭，开启后手机 0.4 还会单独确认。正式分析应分开比较本地和 API 批次。

### 手机和电脑连接

1. 在安卓手机安装开发包 `手机端` 文件夹或 Releases 页的调试包。使用 API 时建议先升级至 0.5，旧版手机界面无法显示云端发送提示。手机最低 API 21，需支持经典蓝牙。先在系统里配对手机和电脑。手机不需要互联网或 USB 调试。
2. 手机打开「近景助手」，选择自己的电脑，点击「等待电脑连接」。电脑打开工作台，选对应手机，点击「连接手机」。保持手机应用在前台。
3. 选择「拍照提问」并打开相机。可在电脑打开「数字卡」作为测试目标。语音提问时按住录音，松开发送，上滑取消。手机进入后台会主动断开。
4. 自己编译的调试包和 Releases 包可能签名不同。请使用独立测试设备或一致的签名，不要向仓库提交签名文件。

### 本地视觉推理

`-Local` 安装本地推理依赖、Vosk 及中文语音模型。另需从 [Qwen 官方 GGUF 仓库](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF/tree/main) 下载下列两份权重，并从 [llama.cpp Releases](https://github.com/ggml-org/llama.cpp/releases) 解压 Windows x64 版及随附 DLL。语音模型来自 [Vosk 模型库](https://alphacephei.com/vosk/models)。默认目录如下，可用 `GLASSES_HOME` 改到本机其他位置。

```text
%LOCALAPPDATA%\离线眼镜实验\
  模型\Qwen3VL-2B-Instruct-Q4_K_M.gguf
  模型\mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf
  模型\vosk-model-small-cn-0.22\
  推理引擎\llama-server.exe
  推理引擎\（解压包随附的 DLL）
```

本机服务仅监听回环地址。启动时检测权重和引擎，存在时自动预热。显卡不可用可运行 `.\开始联测.cmd --cpu`。现场照片与录音默认不落盘。真实问答请勿在未同意的环境采集。

## 开发和验证

```powershell
# 桌面界面、协议、临时 HTTP 服务和 API 异常处理。无需真实密钥。
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider 测试
# 检查冻结题库、回放输入和自己的完整实验日志
.\.venv\Scripts\python.exe -B -m 实验.核对结果
# 安装 JDK 17+ 后，做 Java 与 Python 的四策略回环验证
.\.venv\Scripts\python.exe -B -m 实验.回环验证 transport 80 --cancel
# 用相同 Java 差分逻辑做 54 帧回环，再验证四档窗口和取消
.\.venv\Scripts\python.exe -B -m 实验.压缩回环
.\.venv\Scripts\python.exe -B -m 实验.回环验证 window 20 --cancel
# 手机端开发还需 Android SDK Platform 35 和 Build Tools 35.0.0
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\手机端\构建安装包.ps1 -AndroidHome "$env:LOCALAPPDATA\Android\Sdk"
```

Java 互操作测试需要 javac，没有 JDK 时该项会跳过。构建脚本也读取 `ANDROID_HOME` 和 `JAVA_HOME`。输出为 `手机端\近景助手.apk`，首次构建自动生成本机调试签名。Android 端为 Java 源码，采用脚本构建，无需 Gradle 同步。

| 改动方向 | 优先查看 |
|---|---|
| 桌面交互、模式切换、接口协议 | [工作台](电脑端/工作台.py)、[模型设置](电脑端/模型设置.py)、[视觉接口](电脑端/视觉接口.py)、[识图](电脑端/识图.py) |
| 手机取景、录音和实验入口 | [手机源码](手机端/app/src/main/java/campus/companion/) 中的 MainActivity、MobileLayout、CameraBuffer 和 Recorder |
| 画面压缩、重建和批次审计 | [手机编码](手机端/app/src/main/java/campus/companion/FrameEncoder.java)、[电脑重建](电脑端/画面重建.py)、[数据审计](电脑端/数据审计.py) |
| 发送调度和累计确认 | [Mixed.java](手机端/app/src/main/java/campus/companion/Mixed.java)、[混合传输](电脑端/混合传输.py) |
| 视觉测试和复算 | [实验脚本](实验/)、[题库](视觉测试/题库.csv)、[逐题记录](视觉测试/逐题.csv) |

`视觉测试` 保存 50 张合成原图及 320、640、960 三档 JPEG。手机素材已随源码提供，无需重做录音。仓库含合成测试素材的对照表，可在没有模型时查看。历史原始设备日志、个人文档、现场素材、模型和签名文件均未发布。公开样例不含原始事件日志。要独立重现链路数字，请在自己的设备上执行实验。

A 在语音结束后传图，B 先入先出，C 逐块优先发送语音，D 在 C 基础上将未确认图片限制为 4 KiB。收齐确认只反映传输阶段。首字从手机松手到收到第一段有效文字，不包含扬声器起声。手机与电脑独立计时。输出按 `联测记录`、`接口记录` 和 `本机检查` 隔离，后两者不会覆盖原始本地数据。

建议每人从 main 创建功能分支，通过 Pull Request 合并。公开仓库可直接克隆或 Fork，向原仓库直接推送需要协作者权限。
