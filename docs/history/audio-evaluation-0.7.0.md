# ClearMic 0.7.0 消声评估

## 环境声

四段公开中英语音分别叠加合成风扇声、敲击声、两者混合的轻声办公场景，以及干净轻声，共 16 组。每组对同一输入直接调用交付版本的 GTCRN 和 DPDFNet2，在相同的本人讲话窗口和停顿窗口计分。DPDFNet2 的流式实现补偿了此模型 640 个采样点（40 ms）的启动填充，并在结束时补足尾音。试听和会议采用同一条处理链路。

下表是四段素材各自差值的中位数。讲话期用 SI-SDR 衡量相对干净语音的失真，数值增加表示改善。停顿期用输出 RMS 衡量剩余噪声，负值表示更安静。

| 场景 | 讲话期 SI-SDR 变化 | 停顿期输出电平变化 |
| --- | ---: | ---: |
| 风扇 | +2.12 dB | −6.88 dB |
| 敲击 | +1.48 dB | −4.36 dB |
| 风扇与敲击声中的轻声 | +3.39 dB | −14.62 dB |
| 干净轻声 | −15.70 dB | 输入停顿为数字静音 |

风扇与敲击声混合时，四段轻声的停顿残噪均下降，范围为 9.55–29.64 dB。讲话期 SI-SDR 变化范围为 −0.04 至 +4.76 dB，投影到目标语音的增益均改善 1.04–4.19 dB。单独敲击声的表现更依赖素材，其中一组讲话期 SI-SDR 下降 8.68 dB。干净轻声则在四组中全部受损，因此日常默认沿用 GTCRN。

## 旁人漏音

三组公开说话人素材（LibriSpeech 英语、AISHELL-3 两组普通话），各测试本人单独说话、旁人单独说话、等强和不等强叠说、轻声、带噪声叠说和短句重入七种场景。评分用语与注册用语分开。专注隔离复用本地声纹模型，每 160 ms 比较一次已提取的声音，同时检查与对应原声的波形相似程度。降低音量时有渐变，额外前视 160 ms，总延迟还包含分块、设备和缓冲时间。

只有旁人说话时，表中正值表示输出比输入更安静。旧声纹复核取自相同素材的历史评估，其余两列为本次实跑。

| 测试素材 | 日常人声隔离 | 旧声纹复核 | 专注隔离 |
| --- | ---: | ---: | ---: |
| 英语 | −0.67 dB | 2.16 dB | 12.10 dB |
| 普通话 SSB0016 | −0.64 dB | 5.34 dB | 17.08 dB |
| 普通话 SSB0246 | −0.67 dB | 4.52 dB | 17.38 dB |

在旁人先说、本人插入 320 ms 短句的 SSB0016 场景，本人短句增益由旧声纹复核的 −5.67 dB 改为 +0.13 dB，日常隔离为 +0.35 dB。但这项改善无法覆盖所有声音。少数本人活动窗口相对日常模式被额外压低最多约 18 dB。重叠讲话时，被前级分离器丢掉的字音无法由后续音量调整恢复。三组公开样本适用于复现和比较，真实会议效果仍取决于使用者、声源距离和房间混响。

## 复现

使用仓库内的公开评估素材及本地发布模型，从仓库根目录运行以下命令。测试和报告不读取本人声音样本。

```powershell
.venv/Scripts/python.exe tools/evaluate_environment.py
.venv/Scripts/python.exe tools/evaluate_speaker_filter.py --selective
.venv/Scripts/python.exe -m unittest discover -s tests
```

环境与人声完整指标分别位于 `artifacts/evaluation/environment-v070.json` 和 `artifacts/evaluation/selective-v070.json`，人声对比 WAV 位于 `artifacts/evaluation/selective-audio/`。

强力环境降噪使用 sherpa-onnx 官方发布的 16 kHz DPDFNet2 权重。[模型说明](https://k2-fsa.github.io/sherpa/onnx/speech-enhancement/dpdfnet.html) · [DPDFNet 上游](https://github.com/ceva-ip/DPDFNet)
