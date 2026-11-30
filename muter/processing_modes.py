"""Model selection shared by the desktop controllers."""
import os

from .audio import Model

ISOLATION, STRONG, FULL_PRECISION = "人声隔离", "加强人声隔离", "人声隔离 · FP32"
FOCUS = "声纹复核（实验）"
MODE_DESCRIPTIONS = {
    ISOLATION: "用 VoxLock INT8 直接提取本人语音，适合日常会议。",
    FOCUS: "对提取结果核对声纹，最多额外衰减约 6 dB，增加约 160 ms 前视。",
    STRONG: "检测本人是否在讲话，停顿时最多额外衰减约 20 dB。增加约 160 ms 前视，轻声可能变轻。",
    FULL_PRECISION: "用 VoxLock FP32 提取本人语音，供同一段录音对比，通常更耗 CPU。",
}
MODE_IDS = {"int8": ISOLATION, "focus": FOCUS, "strong": STRONG, "fp32": FULL_PRECISION}


def model_for(mode, bases):
    if mode not in MODE_DESCRIPTIONS:
        raise ValueError("未知的声音处理模式。")
    precision = "fp32" if mode == FULL_PRECISION else "int8"
    if precision not in bases:
        bases[precision] = Model(precision, threads=min(4, os.cpu_count() or 1))
    base = bases[precision]
    if mode == STRONG:
        from .pipeline import GuardedModel
        return GuardedModel(base, smooth=True)
    if mode == FOCUS:
        from .speaker_filter import SpeakerFilterModel
        return SpeakerFilterModel(base)
    return base
