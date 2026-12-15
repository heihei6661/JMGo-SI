# -*- coding: utf-8 -*-
"""board_check.py —— 板端部署自检（树莓派 / Jetson / RK3588 等）。

查什么：
  ① 平台与 Python 版本
  ② 依赖：numpy / sherpa_onnx / sounddevice（可选 onnxruntime / cv2）
  ③ 语音模型：ASR / TTS 是否就位、体积
  ④ 音频设备：输出（扬声器）、输入（麦克风）
  ⑤ 资源：CPU 核数、内存、缓存盘剩余
  ⑥ 跑一句 TTS 合成（不出声），确认引擎能加载

用法：
  python3 tools/board_check.py
  python3 tools/board_check.py --say      # 顺便真的播一句（有声卡时）
"""
import argparse
import os
import platform
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "robot"))


def _mb(n):
    return f"{n/1024/1024:.0f} MB"


def _dir_size(p):
    total = 0
    for dp, _dn, fns in os.walk(p):
        for f in fns:
            try:
                total += os.path.getsize(os.path.join(dp, f))
            except OSError:
                pass
    return total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--say", action="store_true", help="真的播一句")
    a = ap.parse_args()

    rows = []
    def row(name, ok, detail):
        rows.append((name, ok, detail))
        print(f"{'PASS' if ok else 'FAIL'}  {name:<14} {detail}")

    print("== 板端自检 ==")
    row("平台", True, f"{platform.system()} {platform.machine()} / Python {sys.version.split()[0]}")

    # 依赖
    import importlib.util as u
    for mod, need in (("numpy", True), ("sherpa_onnx", True),
                      ("sounddevice", True), ("onnxruntime", False),
                      ("cv2", False)):
        has = u.find_spec(mod) is not None
        row(f"依赖 {mod}", has or not need,
            "已装" if has else ("缺（可选）" if not need else "缺（必须）"))

    # 语音模型
    try:
        import ear
        import speech
        ok = ear.available()
        size = _dir_size(ear.asr_dir()) if os.path.isdir(ear.asr_dir()) else 0
        row("ASR 模型", ok, f"{_mb(size)} @ {ear.asr_dir()}")
        ok2 = speech.sherpa_available()
        size2 = _dir_size(speech.tts_dir()) if os.path.isdir(speech.tts_dir()) else 0
        row("TTS 模型", ok2, f"{_mb(size2)} @ {speech.tts_dir()}")
    except Exception as e:
        row("语音模型", False, f"{type(e).__name__}: {e}")
        ok = ok2 = False

    # 音频设备
    out_n = in_n = 0
    try:
        import sounddevice as sd
        devs = sd.query_devices()
        out_n = sum(1 for d in devs if d.get("max_output_channels", 0) > 0)
        in_n = sum(1 for d in devs if d.get("max_input_channels", 0) > 0)
    except Exception:
        pass
    row("音频输出", out_n > 0, f"{out_n} 个设备（扬声器）")
    row("音频输入", in_n > 0, f"{in_n} 个设备（麦克风）")
    if shutil.which("aplay"):
        row("aplay", True, "可用（ALSA 已装）")
    else:
        row("aplay", True, "无（非 Linux 或未装 alsa-utils，非必须）")

    # 资源
    cpus = os.cpu_count() or 0
    row("CPU", cpus >= 2, f"{cpus} 核")
    try:
        import resource
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # macOS 是字节，Linux 是 KB
        mem = rss if platform.system() == "Darwin" else rss * 1024
        row("进程内存", True, f"{_mb(mem)}（当前进程峰值）")
    except Exception:
        row("进程内存", True, "不可读")
    free = shutil.disk_usage(os.path.expanduser("~")).free
    row("磁盘剩余", free > 500 * 1024 * 1024, _mb(free))

    # 引擎加载 + 可选试播
    if ok2:
        try:
            import speech
            import numpy as np
            samples, sr = speech._synth("板端自检", 1.0)
            row("TTS 合成", len(samples) > 0, f"{len(samples)} 采样 @ {sr}Hz")
            if a.say:
                import sounddevice as sd
                sd.play(samples, sr)
                sd.wait()
                print("（已播放一句）")
        except Exception as e:
            row("TTS 合成", False, f"{type(e).__name__}: {e}")
    else:
        row("TTS 合成", False, "模型缺失，先跑 tools/fetch_speech_models.py")

    bad = [r for r in rows if not r[1]]
    print(f"\n== 判定汇总：{len(rows)-len(bad)}/{len(rows)} ==")
    if bad:
        print("待解决：")
        for n, _ok, d in bad:
            print(f"  - {n}: {d}")
        print("\nFAIL")
        return 1
    print("READY：这台板子可以跑语音链路")
    return 0


if __name__ == "__main__":
    sys.exit(main())
