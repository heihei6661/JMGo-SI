# -*- coding: utf-8 -*-
"""asr_ab.py —— 用你的真实麦克风对比两个识别模型（同一段音频，公平比较）。

用法：
  python3 tools/asr_ab.py            # 录 5 秒，两个模型各识别一次
  python3 tools/asr_ab.py 8          # 录 8 秒

说明：合成语音（TTS）是随机的，不适合做 A/B；真人麦克风才有意义。
"""
import os
import sys
import time
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "robot"))

import numpy as np  # noqa: E402

SR = 16000


def record(seconds=5.0):
    try:
        import sounddevice as sd
        print(f"请说话（{seconds:.0f} 秒）…")
        x = sd.rec(int(SR * seconds), samplerate=SR, channels=1,
                   dtype="float32")
        sd.wait()
        return np.asarray(x, dtype="float32").reshape(-1)
    except Exception as e:
        print(f"麦克风不可用：{type(e).__name__}: {e}")
        return None


def load(name):
    import sherpa_onnx
    cache = os.path.join(os.path.expanduser("~/Library/Caches"),
                         "robot-cognition", "sherpa")
    if name == "sensevoice":
        d = os.path.join(cache, "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17")
        model = os.path.join(d, "model.int8.onnx")
        if not os.path.exists(model):
            return None
        return sherpa_onnx.OfflineRecognizer.from_sense_voice(
            model=model, tokens=os.path.join(d, "tokens.txt"),
            num_threads=2, sample_rate=SR, feature_dim=80,
            decoding_method="greedy_search", language="zh", use_itn=True)
    d = os.path.join(cache, "sherpa-onnx-paraformer-zh-small-2024-03-09")
    model = os.path.join(d, "model.int8.onnx")
    if not os.path.exists(model):
        return None
    return sherpa_onnx.OfflineRecognizer.from_paraformer(
        paraformer=model, tokens=os.path.join(d, "tokens.txt"),
        num_threads=2, sample_rate=SR, feature_dim=80,
        decoding_method="greedy_search")


def decode(rec, x):
    st = rec.create_stream()
    st.accept_waveform(SR, x)
    rec.decode_stream(st)
    import re
    return re.sub(r"<\|[^|]*\|>", "", st.result.text or "").strip()


def main():
    secs = float(sys.argv[1]) if len(sys.argv) > 1 else 5.0
    x = record(secs)
    if x is None:
        return
    rms = float(np.sqrt(np.mean(x * x)))
    if rms < 2e-3:
        print("录到的基本是静音（检查麦克风权限），这次不算。")
        return
    out = {}
    for name in ("paraformer", "sensevoice"):
        rec = load(name)
        if rec is None:
            print(f"{name}: 模型不在，跳过")
            continue
        t = time.time()
        out[name] = (decode(rec, x), time.time() - t)
    print("\n=== 同一段录音 ===")
    for k, (txt, dt) in out.items():
        print(f"{k:12s} {dt:5.2f}s  {txt!r}")
    if len(out) == 2:
        sys.path.insert(0, os.path.join(ROOT, "robot"))
        try:
            import asr_fix
            print("\n经纠错层后（当前线上口径）：")
            print(f"  {asr_fix.fix(out['sensevoice'][0])!r}")
        except Exception:
            pass


if __name__ == "__main__":
    main()
