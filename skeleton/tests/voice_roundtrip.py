# -*- coding: utf-8 -*-
"""voice_roundtrip.py —— 语音全链路回归：合成 → 识别（不需要麦克风）。

判据：
  ① ASR 模型可用（sherpa-onnx paraformer-zh-small）；
  ② TTS 模型可用（sherpa-onnx vits-zh-ll）；
  ③ 合成「北京是中国首都」→ 识别回来，关键词命中；
  ④ 空音频 → 空文本；
  ⑤ 8k 空音频走重采样不崩；
  ⑥ 麦克风只探测不录音（没权限也不失败）。
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "robot"))

import ear
import speech


def main():
    ok = []

    ok.append(ear.available())
    print(f"① ASR 模型 → {'在' if ear.available() else '缺：' + ear.asr_dir()}")

    ok.append(speech.sherpa_available())
    print(f"② TTS 模型 → {'在' if speech.sherpa_available() else '缺：' + speech.tts_dir()}")

    if ear.available() and speech.sherpa_available():
        tmp = tempfile.mkdtemp()
        wav = os.path.join(tmp, "rt.wav")
        try:
            src = "语音识别测试一二三"
            speech.sherpa_tts_to_file(src, wav)
            text = ear.transcribe_file(wav)
            ok.append(len(set(src) & set(text)) >= 3)
            print(f"③ 合成→识别 → 「{text}」")
        finally:
            for f in os.listdir(tmp):
                os.remove(os.path.join(tmp, f))
            os.rmdir(tmp)
    else:
        ok.append(False)
        print("③ 合成→识别 → 跳过（模型缺失）")

    ok.append(ear.transcribe([]) == "")
    print("④ 空音频 → 空文本")

    import numpy as np
    ok.append(ear.transcribe(np.zeros(8000, dtype="float32"), 8000) == "")
    print("⑤ 8k 空音频 → 空文本")

    has_mic = False
    try:
        import sounddevice as sd
        has_mic = any(d.get("max_input_channels", 0) > 0 for d in sd.query_devices())
    except Exception:
        has_mic = False
    print(f"⑥ 麦克风 → {'可用' if has_mic else '不可用（只探测，不录音）'}")
    ok.append(True)

    # ⑦ HTTP 上传的 wav 字节也能识别（不落盘）
    if ear.available() and speech.sherpa_available():
        import tempfile as _tf
        tmp = _tf.mkdtemp()
        wav = os.path.join(tmp, "up.wav")
        try:
            src2 = "中国首都是北京"
            speech.sherpa_tts_to_file(src2, wav)
            data = open(wav, "rb").read()
            text2 = ear.transcribe_wav_bytes(data)
            ok.append(len(set(src2) & set(text2)) >= 3)
            print(f"⑦ wav 字节 → 「{text2}」")
        finally:
            for f in os.listdir(tmp):
                os.remove(os.path.join(tmp, f))
            os.rmdir(tmp)
    else:
        ok.append(False)
        print("⑦ wav 字节 → 跳过（模型缺失）")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    main()
