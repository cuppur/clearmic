# 0.5.0 人声漏音改进与验证

本轮针对旁人聊天、电视等人声干扰。日常人声隔离仍使用原有 VoxLock 提取链路；新增可选「声纹复核（实验）」，不改变启动默认模式。

## 最终实现

`SpeakerFilterModel` 对 VoxLock 已提取的输出做 ERes2Net 声纹一致性复核，复用安装包中的本地模型，不增加网络推理或下载依赖。使用 800 ms 滚动历史、160 ms 步长、160 ms 额外前视、12 ms 增益渐变。

新增阶段的增益下限固定为 0.50，即最多额外衰减约 6.02 dB。这限制的是复核阶段的额外影响，不保证上游提取器不会损失本人声音。160 ms 指额外前视；总延迟还包括提取、分块、设备与输出缓冲。

## 直接运行最终实现的 21 场景结果

素材包含英语与两组中文公开说话人，各自测试本人独说、旁人独说、等强叠说、旁人更响、本人轻声、噪声加说话人，以及「旁人先说 → 320 ms 本人插话 → 1.12 s 本人重入」。注册与评分片段不共享原始话语片段；这不代表与模型训练数据独立。全部测试没有打开麦克风或读取用户声音样本。

| 公开素材 | 日常隔离对纯旁人的抑制 | 声纹复核后的抑制 | 额外改善 |
| --- | ---: | ---: | ---: |
| English | -0.67 dB | 2.16 dB | 2.84 dB |
| SSB0016 | -0.64 dB | 5.34 dB | 5.98 dB |
| SSB0246 | -0.67 dB | 4.52 dB | 5.19 dB |

三组纯本人语音的全局目标增益相较基线变化分别约 -0.00001、-0.017、0.000 dB。但短句仍有代价：SSB0016 的 320 ms 本人插话由基线 +0.35 dB 变为 -5.67 dB，额外变轻约 6.02 dB。SSB0246 的同类短句在原提取器中已经严重损失，新阶段无法恢复它。后续较长的本人重新讲话与基线接近。

按 160 ms 本人活动窗口检查，新阶段最大额外衰减为 6.0206 dB；额外超过 9 dB 的时长为零。该检查防止全局平均值掩盖短句误伤，但不能将少量合成素材推广为真实房间或所有说话人的效果保证。

## 未采纳的方案

- 参考语音预热改善了部分干净首句，但英语噪声场景 SI-SDR 从 11.47 降至 6.02 dB，中文轻声场景从 15.10 降至 9.77 dB，未采纳为默认。
- 统一拉长 NomoPVAD 上下文或注册音频的改善不稳定，未将参数变化包装成确定升级。
- 深度声纹衰减能压低更多旁人声，却把一段中文短句额外压低约 30 dB，已排除；独立回归测试约束最终增益不得低于 0.50。

## 复现与证据

```powershell
.venv/Scripts/python.exe tools/evaluate_speaker_filter.py --output artifacts/evaluation/speaker-filter-conservative.json
.venv/Scripts/python.exe -m unittest discover -s tests
.venv/Scripts/python.exe run_muter.py --self-check artifacts/validation/v050-self-check.json
```

完整指标：`artifacts/evaluation/speaker-filter-conservative.json`。公开素材的原声、日常隔离与新模式 WAV：`artifacts/evaluation/speaker-filter-audio/<speaker>/<scene>/`。未采纳方案的报告也保留在 `artifacts/evaluation/`。

新增 11 项聚焦测试检查采样顺序、前视与短尾、数值异常、取消、重复 flush 和固定增益下限；真实模型额外验证了极短片段补齐后的有限输出。运行时间受到机器负载影响，RTF 与推理 P95 均不能解释为端到端设备延迟。
