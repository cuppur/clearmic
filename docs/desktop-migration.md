# ClearMic 桌面架构迁移

## 当前结构

- 根目录「启动 ClearMic」打开 `desktop/local/` 中的新版应用。界面位于 `desktop/src/`，Rust 外壳位于 `desktop/src-tauri/`。
- `run_muter.py` 提供旧版启动和设备维护命令。`muter/legacy/` 收纳回归测试使用的 Tkinter 界面、DPI 和托盘代码。
- `muter/audio.py` 中的 `LiveAudio` 持有独立处理线程，通过 sounddevice/PortAudio 运行音频回调、采集和渲染，调用 VoxLock、ONNX Runtime、soxr 和 NumPy。设备枚举优先 WASAPI，虚拟线缆渲染依次尝试 WASAPI、DirectSound、MME。`realtime.py` 保有缓冲、传声门控、A/B 与时钟补偿。
- `pipeline.py`、`pvad.py`、`speaker_filter.py`、`voice.py` 管理不同处理策略和本人语音样本。`routing.py` 已通过 Windows Core Audio 管理真实端点与恢复，`startup.py` 管理当前用户启动项，`tray.py` 提供 Win32 托盘。
- Windows 离线安装包由 `desktop/installer/` 下的 PyInstaller 和 Inno Setup 配置生成。安装器携带 Python 音频引擎和模型、Microsoft 离线运行组件及 VB-CABLE。安装版和工作区应用使用同一个本机应用数据目录。

## 桌面框架比较

| 维度 | Tauri 2 + Vue 3 + TypeScript + Vite + Rust | PySide6 + Qt Quick/QML |
| --- | --- | --- |
| 开发复杂度 | 初期需维护 TypeScript、Rust、Python 和协议。现有 HTML 能转成 Vue 组件，可用 TS 约束显示与控制字段。 | Python 与现有项目相近，单独增加 QML 与 QObject 模型。继续做独立引擎时，同样要定义 IPC 和生命周期。 |
| 运行资源 | Windows 使用系统 WebView2，有独立渲染进程。再加 Python 引擎与模型后的内存、启动时间和 CPU 需要实测。 | Qt Quick 有场景图和 GPU 渲染。需要随应用分发所用 Qt/QML 库，独立 Python 引擎的资源开销仍在。 |
| UI 灵活性 | 可复用 CSS 主题、响应式布局、Canvas 与现有 Web 工具链。 | Qt Quick 可做现代动画和自定义控件，HTML/CSS 布局需改写成 QML。 |
| Python 模型集成 | 由 Rust 启动并监督 Python 子进程，复用已验证模型、路由及音频回调。 | PySide6 可直接调用 Python，采用独立音频引擎后，Qt 通过 QProcess 或等价 IPC 调用。 |
| Windows 系统功能 | Rust 适合承接窗口、托盘、进程监督和新 Win32 功能。现有 WASAPI、默认设备恢复、开机启动和驱动流程可以分批接管。 | Qt 可管理窗口、托盘和进程。WASAPI、驱动、启动项及恢复仍需调用原有 Win32/Python 层。 |
| 长期维护 | 跨语言边界需要回归合同与两条打包链，前端迭代可以独立于引擎。 | 语言栈较集中，QML/Qt 版本与插件也需要管理，迁移现有视觉的工作量更高。 |

首选 Tauri。PySide6 保留为备选，尤其在 WebView2 发行策略或三语言维护成本不合适时。资源结论以同一台 Windows 设备上的冷启动、空闲及会议实测为准。参考 [Tauri Windows 前置条件](https://v2.tauri.app/start/prerequisites/)、[Tauri Sidecar](https://v2.tauri.app/develop/sidecar/)、[Qt for Python](https://doc.qt.io/qtforpython-6/gettingstarted.html)、[Qt 部署工具](https://doc.qt.io/qtforpython-6/deployment/deployment-pyside6-deploy.html)及 [Microsoft WASAPI 文档](https://learn.microsoft.com/en-us/windows/win32/coreaudio/wasapi)。

## 迁移切片与 IPC

新版会议控制台使用实际设备枚举与 VB-CABLE，并提供会议降噪、原声直通、暂停、恢复与断开。耳机试听支持原声 A/B。两个入口共用现有四种处理模式和本机本人声音样本。样本管理、对比录音、输出缓冲、诊断导出及系统托盘均可在 Tauri 窗口使用。

输入、输出波形各显示 4 秒，每 25 ms 汇总一个真实峰值。输出轨道在音频渲染后采样，反映静音、欠载和实际播放内容。波形用带连续编号的峰值和独立绘图时钟平滑滚动，约 400 ms 的显示缓冲位于前端，音频链路与数值电平保持原有统计口径。双击调试构建会直接打开 GUI 窗口。

窗口右上角 × 收起到 Windows 通知区域。单击托盘图标恢复窗口，右键可控制会议传声、试听和处理模式。「高级」提供设备与高级设置、刷新音频设备和导出诊断。彻底退出使用托盘右键的「退出 ClearMic」。

「音频设备」和托盘右键的「登录启动」共享当前 Windows 用户的 ClearMic 启动项。仅开启登录启动时在托盘待命。另启用「登录后自动开启会议降噪」后，首次有可用设备时以人声隔离模式连接 CABLE Output。登录等待设备最长约 30 秒，样本或设备不可用时会打开窗口提示。新版与旧版共用一个注册项，使用「改由此版本启动」可切换该注册项指向。

`Vue → Tauri invoke → Rust → 私有 stdin/stdout → Python 音频进程`。控制请求由 Rust 串行化，协议有版本与请求号，超时或断连会回收子进程。退出时先关闭 stdin，让引擎静音、停止和关闭流。前端仅显示低频状态快照，忙碌且可见时约每 180 ms 更新。原始 PCM、声纹向量和文件内容留在引擎中。工作区构建从可执行文件所在目录向上定位项目，由项目的 `.venv` 提供 Python 运行时。

从仓库根目录构建，脚本会更新新版产物和根目录快捷方式：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/build_desktop.ps1
```

离线安装包由 `tools/build_installer.ps1` 构建，输出到 `dist/`。安装版从安装目录的 `engine/` 启动冻结后的音频引擎；工作区构建使用本地 Python 环境。

## 后续迁移顺序

1. 补齐驱动安装、默认设备恢复和设备掉线时的状态呈现。保留现有 PortAudio/WASAPI 与 VB-CABLE 回退路径。
2. 扩大对会议软件、蓝牙切换、设备热插拔、驱动升级和新系统安装的回归覆盖。

关键风险集中在会话互斥、异步停止/驱动恢复、HFP/A2DP 切换、用户配置兼容以及打包后的模型与 DLL 路径。功能对等后按现有版本重测端到端延迟、P95、欠载、CPU 和内存，再决定发布。
