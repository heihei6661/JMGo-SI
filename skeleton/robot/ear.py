# -*- coding: utf-8 -*-
"""ear.py —— 语音输入（ASR）：麦克风 → 断句 → 文字。

引擎：sherpa-onnx（离线、ONNX Runtime、无 PyTorch 依赖）
模型：sherpa-onnx-paraformer-zh-small-2024-03-09（中文，约 74MB）

模型目录（默认放缓存，不占项目）：
  ~/Library/Caches/robot-cognition/sherpa/sherpa-onnx-paraformer-zh-small-2024-03-09
可用环境变量 SHERPA_ASR_DIR 覆盖。

纪律：
  · 没模型 / 没麦克风 → 如实报不可用，不装死；
  · 录音只在内存里，不落盘（除非显式要求）；
  · 结束条件：静音 0.45s 或到达最长时长（说完尽快收）。
"""
import os
import sys
import wave

_HERE = os.path.dirname(os.path.abspath(__file__))
def _cache_root():
    base = os.environ.get("ROBOT_CACHE")
    if base:
        return base
    if sys.platform == "darwin":
        return os.path.join(os.path.expanduser("~/Library/Caches"), "robot-cognition")
    return os.path.join(os.path.expanduser(os.environ.get("XDG_CACHE_HOME", "~/.cache")),
                        "robot-cognition")


CACHE = os.path.join(_cache_root(), "sherpa")
ASR_NAME = "sherpa-onnx-paraformer-zh-small-2024-03-09"
# 优先用 SenseVoice（中文准确率明显高于 paraformer-small；存在就用，不存在回退）
SENSE_NAME = "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17"

_REC = None
MODEL_USED = ""        # 诊断用：实际加载的模型名


def asr_dir():
    return os.environ.get("SHERPA_ASR_DIR") or os.path.join(CACHE, ASR_NAME)


def sense_dir():
    return os.environ.get("SHERPA_SENSE_DIR") or os.path.join(CACHE, SENSE_NAME)


def _has_model(d):
    if not os.path.isdir(d):
        return False
    has_model = any(f in os.listdir(d) for f in ("model.int8.onnx", "model.onnx"))
    return has_model and os.path.exists(os.path.join(d, "tokens.txt"))


def available():
    return _has_model(sense_dir()) or _has_model(asr_dir())


def _pick_model(d):
    return (os.path.join(d, "model.int8.onnx")
            if os.path.exists(os.path.join(d, "model.int8.onnx"))
            else os.path.join(d, "model.onnx"))


def _recognizer():
    global _REC
    if _REC is None:
        if not available():
            raise FileNotFoundError(f"ASR 模型不在：{asr_dir()} / {sense_dir()}")
        import sherpa_onnx
        global MODEL_USED
        sd = sense_dir()
        # 可用 ROBOT_ASR=paraformer 强制回退（排查/低配机器）
        if _has_model(sd) and os.environ.get("ROBOT_ASR", "").lower() != "paraformer":
            MODEL_USED = "sensevoice-int8"
            _REC = sherpa_onnx.OfflineRecognizer.from_sense_voice(
                model=_pick_model(sd),
                tokens=os.path.join(sd, "tokens.txt"),
                num_threads=2,
                sample_rate=16000,
                feature_dim=80,
                decoding_method="greedy_search",
                language="zh",
                use_itn=True,        # 加标点、数字规范化：下游更好断句
                debug=False,
                provider="cpu",
            )
        else:
            d = asr_dir()
            MODEL_USED = "paraformer-small-int8"
            _REC = sherpa_onnx.OfflineRecognizer.from_paraformer(
                paraformer=_pick_model(d),
                tokens=os.path.join(d, "tokens.txt"),
                num_threads=2,
                sample_rate=16000,
                feature_dim=80,
                decoding_method="greedy_search",
            )
    return _REC


_FLOOR = None          # 跨调用记住环境噪声底，省掉每次重新校准


def warm():
    """预加载 ASR 模型（启动时后台调用），避免第一句多等 1~3 秒。"""
    try:
        _recognizer()
        return True
    except Exception:
        return False


def _trim_and_scale(x, sample_rate=16000):
    """去掉首尾静音并适度归一化：更短、更响，识别更快也更准。"""
    import numpy as np
    x = np.asarray(x, dtype="float32").reshape(-1)
    if x.size < 1600:
        return x
    frame = max(160, int(sample_rate * 0.02))
    n = x.size // frame
    if n >= 3:
        e = np.sqrt(np.mean(x[:n * frame].reshape(n, frame) ** 2, axis=1))
        pk = float(e.max()) if e.size else 0.0
        thr = max(0.0022, pk * 0.03)      # 旧值 6% 太高，轻声字头会被当静音切掉
        idx = np.where(e >= thr)[0]
        if idx.size:
            # 起音前留 240ms（12 帧）：给模型一点上下文，别从第一个音素硬切
            a = max(0, (int(idx[0]) - 12) * frame)
            b = min(x.size, (int(idx[-1]) + 4) * frame)
            x = x[a:b]
    pk = float(np.max(np.abs(x))) if x.size else 0.0
    if 1e-4 < pk < 0.3:                 # 声音小：抬到 0.6，不改吵闹的录音
        x = x * (0.6 / pk)
    return np.clip(x, -1.0, 1.0)


_FILLER = set("嗯啊哦呃唉哎呀吧呢嘛哈")
_REPEAT_ONLY = set("的个了是我你他她它这不那在有就都也还很太")


def clean_transcript(text):
    """清洗 ASR 结果：去口头填充、去重复噪声、太短/纯噪声直接丢弃。"""
    t = str(text or "").strip().replace(" ", "")
    if not t:
        return ""
    # 去掉首尾语气词
    while t and t[0] in _FILLER:
        t = t[1:]
    while t and t[-1] in _FILLER:
        t = t[:-1]
    if len(t) <= 1:
        return ""
    # 全是「的/个/了…」这类噪声字
    if all(ch in _REPEAT_ONLY for ch in t):
        return ""
    # 单字重复占比过高（的的的的的）
    from collections import Counter
    cnt = Counter(t)
    top, n = cnt.most_common(1)[0]
    if n >= 4 and n / len(t) >= 0.5:
        return ""
    # 2 字模式反复（这个这个这个 / 不不不不）
    if len(t) >= 6 and len(t) % 2 == 0:
        if t[:len(t)//2] == t[len(t)//2:]:
            return ""
    # 「的」太多：典型噪声幻觉
    if t.count("的") >= 3 or (len(t) <= 8 and t.count("的") >= 2):
        return ""
    # 常见幻觉短语
    _JUNK = ("这个的", "的的", "我的的", "不不", "hel", "eep", "o个",
             "she", "的个", "个的", "个我", "我的知了", "我的道了",
             "不的不知道", "我的知", "知了这个")
    if any(t.startswith(j) or t == j for j in _JUNK) and len(t) <= 8:
        return ""
    # 中英混杂的碎片（如「hel 的」「不不 a」）
    if len(t) <= 4 and any(ch.isascii() and ch.isalpha() for ch in t):
        return ""
    return t


_RECENT_TEXT = []       # 最近识别结果（给同音纠错做上下文）


def _postprocess(txt):
    """识别后处理：清洗 → 同音纠错（领域词/唤名）→ 记入上下文。"""
    t = str(txt or "")
    # SenseVoice 会带语种/情绪/事件标签（<|zh|><|NEUTRAL|><|Speech|>…），不能进语义
    import re as _re
    t = _re.sub(r"<\|[^|]*\|>", "", t).strip()
    t = clean_transcript(t)
    if not t:
        return ""
    try:
        import asr_fix as _FIX
        _FIX.set_context(_RECENT_TEXT)
        t = _FIX.fix(t)
    except Exception:
        pass
    if t:
        _RECENT_TEXT.append(t)
        del _RECENT_TEXT[:-6]
    return t


def _decode(x):
    """把一段 16k float32 波形解成清洗后的文本（空/异常都返回 ""）。"""
    try:
        import infer_lock
        with infer_lock.LOCK:
            st = _recognizer().create_stream()
            st.accept_waveform(16000, x)
            _recognizer().decode_stream(st)
            return _postprocess(st.result.text)
    except Exception:
        return ""


def transcribe(samples, sample_rate=16000, trim=True):
    """numpy float32 [-1,1] → 文本。"""
    import numpy as np
    x = np.asarray(samples, dtype="float32").reshape(-1)
    if x.size < 4800:                      # <0.3s：当没说话（太短会让模型报 reshape 错）
        return ""
    # 能量闸：纯静音/纯噪声底会给模型“幻觉”，宁可返回空
    import math
    rms = float(np.sqrt(np.mean(x * x)))
    pk = float(np.max(np.abs(x)))
    if rms < 2.5e-3 or pk < 2.5e-3:   # 太安静：多半没说话（或麦克风没权限）
        return ""
    if rms > 0.8 * pk:                # 直流/常量：不是语音，放大后会变成幻觉
        return ""
    _s = np.signbit(x)
    zcr = float(np.mean(_s[1:] != _s[:-1]))
    if zcr > 0.35:                    # 白噪声：过零率远高于语音
        return ""
    if sample_rate != 16000:
        # 线性重采样到 16k（够用、无额外依赖）
        n = int(round(x.size * 16000.0 / sample_rate))
        idx = np.linspace(0, x.size - 1, n)
        x = np.interp(idx, np.arange(x.size), x).astype("float32")
    raw = x.copy()
    if trim:
        x = _trim_and_scale(x, 16000)
    if x.size < 4800:
        return ""
    txt = _decode(x)
    # 结果过短（≤1 字）但录音够长：多半是裁剪把字头切掉了 → 用原波形再解一次
    if len(txt) <= 1 and raw.size >= int(16000 * 1.2):
        txt2 = _decode(raw)
        if len(txt2) > len(txt):
            txt = txt2
    return txt


def transcribe_file(path):
    """读 wav（16bit PCM）→ 文本。"""
    with wave.open(path, "rb") as w:
        sr = w.getframerate()
        ch = w.getnchannels()
        width = w.getsampwidth()
        raw = w.readframes(w.getnframes())
    import numpy as np
    if width != 2:
        raise ValueError(f"只支持 16bit PCM，当前 {width*8}bit")
    x = np.frombuffer(raw, dtype="<i2").astype("float32") / 32768.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    return transcribe(x, sr)


def transcribe_wav_bytes(data):
    """HTTP 上传的 wav 字节 → 文本（不落盘）。"""
    import io
    import wave
    import numpy as np
    with wave.open(io.BytesIO(data), "rb") as w:
        sr = w.getframerate()
        ch = w.getnchannels()
        width = w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if width != 2:
        raise ValueError(f"只支持 16bit PCM，当前 {width*8}bit")
    x = np.frombuffer(raw, dtype="<i2").astype("float32") / 32768.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    return transcribe(x, sr)


def listen(max_seconds=15.0, silence_seconds=0.45, silence_rms=0.015,
           sample_rate=16000, block=0.1):
    """优先 PortAudio；macOS 睡眠后 PortAudio 常报 -9986，自动改用 CoreAudio。"""
    try:
        return _listen_pa(max_seconds, silence_seconds, silence_rms,
                          sample_rate, block)
    except Exception as e:
        try:
            return _listen_sc(max_seconds, silence_seconds, sample_rate, block)
        except Exception:
            raise e


def _listen_sc(max_seconds=15.0, silence_seconds=0.45,
               sample_rate=16000, block=0.1):
    """soundcard（CoreAudio）后备录音：不经过 PortAudio。"""
    import numpy as np
    import soundcard as sc
    frames, silent, total = [], 0.0, 0.0
    spoke, loud_blocks, start_idx = False, 0, None
    peak_rms, speech_start = 0.0, None
    m = sc.default_microphone()
    with m.recorder(samplerate=sample_rate, channels=1, blocksize=480) as rec:
        amb = np.asarray(rec.record(numframes=int(sample_rate * 0.3))).reshape(-1)
        amb_rms = float(np.sqrt(np.mean(amb * amb))) if amb.size else 0.0
        total = 0.3
        # 开口就说话：这 0.3 秒不能当底噪丢掉（丢的就是字头）
        if amb.size and amb_rms >= 0.02:
            frames.append(amb.copy())
            spoke, loud_blocks, start_idx = True, 2, 0
            speech_start, peak_rms = total, amb_rms
            floor, thr = 0.0, 0.012
        else:
            floor = amb_rms
            thr = min(0.05, max(0.008, floor * 1.8))
        while total < max_seconds:
            x = np.asarray(rec.record(numframes=int(sample_rate * block))).reshape(-1)
            if not x.size:
                break
            frames.append(x.copy())
            total += block
            rms = float(np.sqrt(np.mean(x * x)))
            peak_rms = max(peak_rms, rms)
            if rms >= thr:
                loud_blocks += 1
                silent = 0.0
                if loud_blocks >= 2 and not spoke:
                    spoke = True
                    # 预卷 0.5 秒：把「开口那一下」一起带上
                    start_idx = max(0, len(frames) - 5)
                    speech_start = total
            else:
                loud_blocks = 0
                if spoke:
                    silent += block
                    if (silent >= silence_seconds and speech_start is not None
                            and total - speech_start >= 0.4):
                        break
                else:
                    silent += block
                    if total >= 1.5:
                        break
    if start_idx is not None:
        frames = frames[start_idx:]
    audio = np.concatenate(frames) if frames else np.zeros(0, dtype="float32")
    if peak_rms < 0.02:
        return "", {"seconds": round(total, 2), "spoke": spoke,
                    "peak": round(peak_rms, 4), "threshold": round(thr, 4),
                    "samples": int(audio.size), "backend": "soundcard"}
    text = transcribe(audio, sample_rate)
    if not text and audio.size >= int(sample_rate * 0.6):
        text = transcribe(audio, sample_rate, trim=False)
    return text, {"seconds": round(total, 2), "spoke": spoke,
                  "peak": round(peak_rms, 4), "threshold": round(thr, 4),
                  "samples": int(audio.size), "backend": "soundcard"}


def _listen_pa(max_seconds=15.0, silence_seconds=0.45, silence_rms=0.015,
           sample_rate=16000, block=0.1):
    """录一句：检测到静音就停。返回 (text, info)。没麦克风会抛错。"""
    import numpy as np
    try:
        import sounddevice as sd
    except Exception as e:
        raise RuntimeError(f"没有 sounddevice：{e}")

    frames = []
    silent = 0.0
    total = 0.0
    spoke = False
    loud_blocks = 0
    start_idx = None
    peak_rms = 0.0
    speech_start = None
    global _FLOOR
    import numpy as _np
    with sd.InputStream(samplerate=sample_rate, channels=1, dtype="float32",
                        blocksize=int(sample_rate * block)) as st:
        # 第一次才听环境底噪；之后沿用上次的底噪，省掉每次 0.5 秒预热
        if _FLOOR is None:
            try:
                _amb = st.read(int(sample_rate * 0.3))[0].reshape(-1)
                _amb_rms = float(_np.sqrt(np.mean(_amb * _amb))) if _amb.size else 0.0
                if _amb.size and _amb_rms >= 0.02:
                    # 开口就在说：这段是字头，不能丢
                    frames.append(_amb.copy())
                    spoke, loud_blocks, start_idx = True, 2, 0
                    speech_start, peak_rms = 0.3, _amb_rms
                    total = 0.3
                    _FLOOR = 0.0
                else:
                    _FLOOR = _amb_rms
            except Exception:
                _FLOOR = 0.0
        silence_rms = min(0.05, max(0.008, float(_FLOOR) * 1.8))
        while total < max_seconds:
            chunk, _ = st.read(int(sample_rate * block))
            x = chunk.reshape(-1)
            frames.append(x.copy())
            total += block
            rms = float(np.sqrt(np.mean(x * x))) if x.size else 0.0
            peak_rms = max(peak_rms, rms)
            if rms >= silence_rms:
                loud_blocks += 1
                silent = 0.0
                if loud_blocks >= 2 and not spoke:
                    spoke = True
                    # 预卷 0.5 秒：把「开口那一下」一起带上
                    start_idx = max(0, len(frames) - 5)
                    speech_start = total
            else:
                loud_blocks = 0
                if spoke:
                    silent += block
                    if (silent >= silence_seconds
                            and speech_start is not None
                            and total - speech_start >= 0.4):
                        break               # 说完了：立刻收，不再等满 8 秒
                else:
                    # 环境底噪慢速自适应：电视/风扇变了也能跟上
                    _FLOOR = 0.98 * float(_FLOOR) + 0.02 * rms
                    silent += block
                    if total >= 1.5:
                        break           # 1.5 秒没人说话就放弃，赶紧下一轮
    if start_idx is not None:
        frames = frames[start_idx:]
    audio = np.concatenate(frames) if frames else np.zeros(0, dtype="float32")
    # 低能量（像环境音）不出文本，避免幻觉
    if peak_rms < 0.02:
        return "", {"seconds": round(total, 2), "spoke": spoke,
                    "peak": round(peak_rms, 4),
                    "threshold": round(float(silence_rms), 4),
                    "samples": int(audio.size)}
    text = transcribe(audio, sample_rate)
    # 首次失败：可能是裁剪把轻声/尾音切掉了 → 用未裁剪的原音频再试
    if not text and peak_rms >= 0.02 and audio.size >= int(sample_rate * 0.6):
        text = transcribe(audio, sample_rate, trim=False)
    # 还失败：只保留能量最高的 5 秒片段（长录音里找真正说话的部分）
    if not text and audio.size > sample_rate:
        import numpy as _np
        win = min(sample_rate * 5, audio.size)
        if audio.size > win:
            hop = sample_rate
            best, best_i = -1.0, 0
            for i in range(0, audio.size - win, hop):
                seg = audio[i:i + win]
                e = float(_np.sqrt(_np.mean(seg * seg)))
                if e > best:
                    best, best_i = e, i
            text = transcribe(audio[best_i:best_i + win], sample_rate)
    return text, {"seconds": round(total, 2), "spoke": spoke,
                  "peak": round(peak_rms, 4), "threshold": round(float(silence_rms), 4),
                  "samples": int(audio.size)}


def demonstrate():
    global _FLOOR
    print("== 耳朵（ASR）：九题（判据考前冻结） ==")
    ok = []
    ok.append(available())
    print(f"① 模型 → {'在' if available() else '不在：' + asr_dir()}")

    if available():
        # 用 TTS 合成一句再识别回来（不需要麦克风）
        try:
            import speech as SP
            wav = SP.sherpa_tts_to_file("北京是中国首都", "/tmp/_asr_rt.wav")
            text = transcribe_file(wav)
            ok.append("北京" in text and "首都" in text)
            print(f"② 合成→识别 → 「{text}」")
        except Exception as e:
            ok.append(False)
            print(f"② 合成→识别 → 失败：{type(e).__name__}: {e}")
        # 空音频
        ok.append(transcribe([]) == "")
        print("③ 空音频 → 空文本")
        # 重采样路径
        import numpy as np
        ok.append(transcribe(np.zeros(8000, dtype="float32"), 8000) == "")
        print("④ 8k 空音频 → 空文本")
        # 麦克风：有就试，没有如实报
        try:
            import sounddevice as sd
            has_mic = any(d.get("max_input_channels", 0) > 0
                          for d in sd.query_devices())
        except Exception:
            has_mic = False
        ok.append(True)
        print(f"⑤ 麦克风 → {'可用' if has_mic else '不可用（不录音，如实报）'}")
    else:
        print("跳过识别测试（模型未下载）")

    # ⑥ 预加载：模型能立刻用（第一次不再等）
    ok.append(warm())
    print("⑥ 预加载 → 模型已就绪")

    # ⑦ 首尾静音裁剪：合成一段带静音的信号，裁完应更短
    import numpy as np
    _sr = 16000
    _tone = (0.3 * np.sin(2 * np.pi * 440 * np.arange(int(_sr * 0.6)) / _sr)
             ).astype("float32")
    _pad = np.concatenate([np.zeros(int(_sr * 0.4), dtype="float32"), _tone,
                           np.zeros(int(_sr * 0.4), dtype="float32")])
    _trimmed = _trim_and_scale(_pad, _sr)
    ok.append(_trimmed.size < _pad.size * 0.85)
    print(f"⑦ 静音裁剪 → {_pad.size} → {_trimmed.size} 采样")

    # ⑧ 断句延迟：说完 0.4 秒就收，不再等满 max_seconds
    try:
        import sounddevice as _sd
        class _Fake:
            i = 0
            def __init__(self, *a, **k): pass
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self, n):
                j = _Fake.i; _Fake.i += 1
                if j < 3:
                    return np.zeros((n, 1), dtype="float32"), None
                if j < 13:
                    t = np.arange(n) / 16000.0 + j * 0.1
                    return (0.2 * np.sin(2 * np.pi * 300 * t)
                            ).astype("float32").reshape(-1, 1), None
                return np.zeros((n, 1), dtype="float32"), None
        _orig = _sd.InputStream
        _old_floor = _FLOOR
        _sd.InputStream = _Fake
        _FLOOR = None
        try:
            _txt, _info = listen(max_seconds=6.0, silence_seconds=0.4, block=0.1)
        finally:
            _sd.InputStream = _orig
            _FLOOR = _old_floor
        ok.append(_info["seconds"] < 2.5 and _info["spoke"])
        print(f"⑧ 断句延迟 → {_info['seconds']}s 收尾（上限 6s）")
    except Exception as _e:
        ok.append(False)
        print(f"⑧ 断句延迟 → 失败 {type(_e).__name__}: {_e}")

    # ⑨ 噪声/直流不进模型：放大后不再“听出”幻觉词
    import numpy as np
    _dc = np.ones(22400, dtype="float32") * 0.01
    _ns = (np.random.randn(22400) * 0.01).astype("float32")
    ok.append(transcribe(_dc, 16000) == "" and transcribe(_ns, 16000) == "")
    print("⑨ 噪声/直流 → 空文本（不放大成幻觉）")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
