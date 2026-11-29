# ClearMic

![ClearMic](muter/assets/muter.png)

ClearMic 是 Windows x64 会议麦克风工具。它用本人声音样本从麦克风输入中提取你的语音，以减少旁人讲话、电视人声和环境噪声。会议处理与实时试听都在本机运行，实时音频不保存。

## 安装和使用

从 [GitHub Releases](https://github.com/cuppur/clearmic/releases/latest) 下载并运行最新的 Windows 安装程序。ClearMic 的安装程序名为 `ClearMic-Setup-*-x64.exe`，早期版本以 Muter 发布。安装包包含运行环境、模型和 VB-Audio 提供的原版基础 VB-CABLE。Windows 可能在安装驱动时要求管理员授权或重启。

在 Windows 10/11 x64 上，下载安装包后可离线安装，无需额外下载模型、运行库或虚拟声卡。初次安装内置虚拟声卡后需重启 Windows。安装程序会检查播放端 CABLE Input 和录制端 CABLE Output，并尝试打开虚拟输出。受公司策略管理的电脑需要允许安装和使用该驱动。

1. 首次使用时，录入或导入一段只有你讲话的录音，在「声音处理」中选择模式。日常会议可用默认的「人声隔离」。
2. 戴上耳机，点「开启实时试听」，用「原声」和「处理后」比较。切换时处理器持续运行，实时试听不保存音频。
3. 点「开启会议降噪」。在飞书里只需设置一次，麦克风选 `CABLE Output (VB-Audio Virtual Cable)`，扬声器选实体耳机。用 ClearMic 的「关闭降噪 · 传原声」和「开启降噪」切换声音，也可以点「暂停传声」静音。三种状态共用一个虚拟麦克风，Windows 默认麦克风维持原设置。
4. 在「设备与设置 → 对比录音」可主动录制 12 秒或导入一段 WAV。本机会保存原声与处理结果。切换处理模式后，可以用同一段原声重新处理，比较讲话、停顿和插话。
5. 关闭主窗口会收起到 Windows 通知区域。单击托盘图标恢复窗口，右键可控制会议、试听、传声或退出。停止当前会话后即可切换处理模式。

「设备与设置 → 设备」提供登录 Windows 时启动 ClearMic 和登录后自动开启会议降噪两个选项，初次安装时均关闭。自动会议降噪需要已录入本人声音并接好麦克风。启动项仅应用于当前 Windows 用户。

关闭窗口后托盘会继续传声。彻底退出 ClearMic 或选择「断开会议麦克风」会停止给虚拟麦克风送声。

## 处理模式

四种模式均需本人声音样本，均由 VoxLock 从麦克风输入提取目标说话人的声音。

| 模式 | 技术与用途 |
| --- | --- |
| 人声隔离 | VoxLock INT8，使用量化模型在 CPU 上做流式语音提取，适合日常会议。 |
| 声纹复核（实验） | VoxLock INT8 + ERes2NetV2。对提取后的声音计算声纹向量，并和本人样本做余弦相似度比较。相似度较低时额外衰减最多约 6 dB。 |
| 加强人声隔离 | VoxLock INT8 + NomoPVAD。用原始麦克风音频估计本人讲话的概率，按概率平滑调低提取后的音量，额外衰减最多约 20 dB。 |
| 人声隔离 · FP32 | VoxLock 的 32 位浮点版本，直接提取语音，通常更耗 CPU。可用同一段录音与 INT8 比较。 |

声纹复核和加强人声隔离均额外前视约 160 ms。两种方式都可能压低轻声或短插话，重叠讲话时的分离主要由 VoxLock 完成。[0.7.0 历史评估](docs/audio-evaluation-0.7.0.md)

「性能诊断」显示推理耗时、缓冲和欠载。输入、输出表头显示音频电平，单位为 dBFS。日志与主动保存的对比录音位于 `%LOCALAPPDATA%\MuterPrototype`，诊断包仅包含设备信息和日志。

## 从源码构建

使用 Windows x64、Python 3.13 与 Inno Setup。先安装发布版取得相同版本的模型与驱动资源。将安装目录下的 `models` 复制到仓库根目录，并把 `components/vbcable` 和 `components/vbcable.zip` 复制到仓库的 `vendor` 目录。

```powershell
py -3.13 -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
.venv/Scripts/python.exe -m pip install pyinstaller==6.22.3
.venv/Scripts/python.exe -m unittest discover -s tests
.venv/Scripts/python.exe tools/build_windows.py
ISCC.exe installer/ClearMic.iss
```

`tools/build_windows.py` 生成应用目录，Inno Setup 生成单文件安装 EXE。运行源码可使用 `.venv/Scripts/python.exe run_muter.py`。验证用的公开语音素材与生成报告归放在本机 `artifacts` 目录。

VB-CABLE 是 VB-Audio 的 Donationware，欢迎支持其开发。第三方组件按各自许可提供，详情见 [第三方声明](THIRD_PARTY_NOTICES.md) 和 [VB-Audio 许可](https://vb-audio.com/Services/licensing.htm)。

## 工作区目录

- `muter/` 存放桌面应用、音频处理和界面资源。
- `tests/` 存放自动化测试，`tools/` 存放构建和评估脚本。
- `installer/` 存放 Windows 安装配置，`docs/` 存放界面设计说明和历史评估。
- `models/`、`vendor/` 和 `.venv/` 存放本地模型、驱动与运行环境。
- `build/`、`dist/` 和 `artifacts/` 存放构建中间文件、发行产物与评估资料。
