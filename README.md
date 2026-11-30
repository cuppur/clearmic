# ClearMic

![ClearMic](muter/assets/muter.png)

ClearMic 是 Windows x64 会议麦克风工具。它用本人声音样本从麦克风输入中提取你的语音，以减少旁人讲话、电视人声和环境噪声。会议处理与实时试听都在本机运行，实时音频不保存。

## 安装 ClearMic

在 Windows 10（2004 或更新版）或 Windows 11 的 x64 电脑上运行 `dist/ClearMic-Setup-0.8.0-x64.exe`。安装包含新版界面、独立音频引擎、四种模式所需模型，以及 WebView2、Visual C++ 和 VB-CABLE 的离线组件。安装程序会按目标电脑的情况安装缺少的组件。若 Windows 提示重启以完成驱动安装，重启后从开始菜单打开 ClearMic。

## 使用会议麦克风

1. 首次使用时，录入或导入一段只有你讲话的录音，在「声音处理」中选择模式。日常会议可用默认的「人声隔离」。
2. 戴上耳机，点「开启实时试听」，用「原声」和「处理后」比较。切换时处理器持续运行，实时试听不保存音频。
3. 点「开启会议降噪」。在飞书里只需设置一次，麦克风选 `CABLE Output (VB-Audio Virtual Cable)`，扬声器选实体耳机。用 ClearMic 的「关闭降噪 · 传原声」和「开启降噪」切换声音，也可以点「暂停传声」静音。三种状态共用一个虚拟麦克风，Windows 默认麦克风维持原设置。
4. 在「对比录音」可主动录制或导入一段 WAV。本机会保存原声与处理结果。切换处理模式后，可以用同一段原声重新处理，比较讲话、停顿和插话。
5. 关闭主窗口会收起到 Windows 通知区域。单击托盘图标恢复窗口，右键可控制会议、试听、传声或退出。停止当前会话后即可切换处理模式。

「音频设备 → 登录启动」和托盘右键菜单提供登录启动与自动会议降噪两个选项。仅开启登录启动时应用在托盘待命。自动会议降噪需要声音样本、实体麦克风和 VB-CABLE。启动项仅应用于当前 Windows 用户。

关闭窗口后托盘会继续传声。彻底退出 ClearMic 或选择「断开会议麦克风」会停止给虚拟麦克风送声。

## 处理模式

四种模式均需本人声音样本，均由 VoxLock 从麦克风输入提取目标说话人的声音。

| 模式 | 技术与用途 |
| --- | --- |
| 人声隔离 | VoxLock INT8，使用量化模型在 CPU 上做流式语音提取，适合日常会议。 |
| 声纹复核（实验） | VoxLock INT8 + ERes2NetV2。对提取后的声音计算声纹向量，并和本人样本做余弦相似度比较。相似度较低时额外衰减最多约 6 dB。 |
| 加强人声隔离 | VoxLock INT8 + NomoPVAD。用原始麦克风音频估计本人讲话的概率，按概率平滑调低提取后的音量，额外衰减最多约 20 dB。 |
| 人声隔离 · FP32 | VoxLock 的 32 位浮点版本，直接提取语音，通常更耗 CPU。可用同一段录音与 INT8 比较。 |

声纹复核和加强人声隔离均额外前视约 160 ms。两种方式都可能压低轻声或短插话，重叠讲话时的分离主要由 VoxLock 完成。[0.7.0 历史评估](docs/history/audio-evaluation-0.7.0.md)

「性能诊断」显示推理耗时、缓冲和欠载。输入、输出表头显示音频电平，单位为 dBFS。日志与主动保存的对比录音位于 `%LOCALAPPDATA%\MuterPrototype`，诊断包仅包含设备信息和日志。

## 从源码构建

构建需要 Windows x64、Python 3.13、Node.js、Rust MSVC 及 Visual Studio C++ 构建工具。离线安装包还需要 Inno Setup、PyInstaller、工作区根目录的 `models/`，以及 `vendor/vbcable/` 和 `vendor/vbcable.zip`。

```powershell
py -3.13 -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
.venv/Scripts/python.exe -m pip install pyinstaller==6.22.3
.venv/Scripts/python.exe -m unittest discover -s tests
powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/build_installer.ps1
```

构建脚本会在构建机上下载并验证 Microsoft 离线组件的签名，然后生成 `dist/` 中的单一安装文件。在本机调试时，可运行 `tools/build_desktop.ps1` 更新 `desktop/local/` 和根目录的「启动 ClearMic」快捷方式，或在 `desktop/` 下运行 `npm.cmd run tauri dev`。系统集成和 IPC 说明见 [桌面架构迁移](docs/desktop-migration.md)。

VB-CABLE 是 VB-Audio 的 Donationware，欢迎支持其开发。第三方组件按各自许可提供，详情见 [第三方声明](THIRD_PARTY_NOTICES.md) 和 [VB-Audio 许可](https://vb-audio.com/Services/licensing.htm)。

## 工作区目录

| 位置 | 用途 |
| --- | --- |
| `desktop/src/`、`desktop/src-tauri/` | 新版 Vue 界面与 Rust 桌面外壳。 |
| `muter/` | 共用音频引擎、ONNX 模型编排与 Windows 音频设备管理，`engine_ipc.py` 接收新版桌面控制。 |
| `desktop/installer/` | 独立音频引擎构建和新版离线安装配置。 |
| `dist/`、`desktop/local/` | 可转交的离线安装包和本机快捷方式的运行文件。 |
| `muter/legacy/` | 旧版兼容源码和回归测试所用的界面实现。 |
| `tools/`、`tests/` | 构建、设备验证、模型评估和回归测试。 |
| `docs/`、`docs/history/` | 现行架构说明和历史音频评估。 |
| `models/`、`vendor/`、`.venv/`、`artifacts/` | 本地模型、驱动、Python 环境和验证素材。 |
