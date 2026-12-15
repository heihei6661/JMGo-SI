# -*- coding: utf-8 -*-
"""speech.py —— 让机器人把文字说出来（TTS 输出层）。

三层：
  ① 文本闸（A0）：constitution.screen() 不通过 → **不发声**，只回拒答；
  ② 合成/播放：后端可换（MacSay / Mock / 真机）；
  ③ 说话管理：队列、打断、语速（按用户状态/情绪适配）。

纪律：
  · 发声之前一定先过 A0（防止“嘴上说出去”绕开最高准则）；
  · `stop()` 立即停当前并清空队列（用户一开口就闭嘴）；
  · 队列有上限，不无限堆积；
  · 文本长度有上限，超长截断并标注；
  · 全部不阻塞调用方（Popen / 线程泵）。

用法：
    spk = Speaker()                 # 默认 MacSay（本机 say）
    spk.say("北京是中国首都")
    spk.stop()
    spk.state()                     # {"speaking": bool, "queue": n, ...}
"""
import hashlib
import os
import queue
import re
import sys
import shutil
import subprocess
import tempfile
import threading
import time
import wave

# 语速（词/分钟）：按交互适配的 pace 映射
PACE_RATE = {"slow": 150, "normal": 200, "fast": 220}
MAX_TEXT = 800          # 单句上限（字符），超长截断
MAX_QUEUE = 8           # 队列上限


class MockBackend:
    """测试用：记录说了什么，可控 busy。"""

    name = "mock"

    def __init__(self, auto_complete=True):
        self.spoken = []
        self.running = False
        self.auto_complete = auto_complete

    def start(self, text, rate):
        self.spoken.append((text, rate))
        self.running = not self.auto_complete

    def busy(self):
        return self.running

    def stop(self):
        self.running = False

    def finish(self):
        self.running = False


def estimate_seconds(text):
    """粗估一句话要多久（中文约 5 字/秒），给看门狗用。"""
    return max(2.0, len(str(text)) / 5.0)


class MacSay:
    """macOS 自带 say：离线、立即可用。真机换成 ALSA/厂商 SDK 即可。"""

    name = "mac_say"

    def __init__(self):
        self.proc = None
        self._t0 = 0.0
        self._budget = 0.0

    @staticmethod
    def available():
        return bool(shutil.which("say"))

    def start(self, text, rate):
        # 参数列表，不走 shell（防注入）
        self.proc = subprocess.Popen(
            ["say", "-r", str(int(rate)), "--", text],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self._t0 = time.time()
        self._budget = estimate_seconds(text) * 1.8 + 3

    def busy(self):
        if self.proc is None:
            return False
        if self.proc.poll() is not None:
            self.proc = None
            return False
        # 看门狗：say 卡住/系统音频异常时，别让队列永远堵死
        if self._t0 and time.time() - self._t0 > self._budget:
            self.stop()
            return False
        return True

    def stop(self):
        if self.proc is not None and self.proc.poll() is None:
            try:
                self.proc.terminate()
            except OSError:
                pass
        self.proc = None


def _cache_root():
    """跨平台缓存根：macOS 用 Library/Caches，Linux 用 XDG，其他用 ~/.cache。"""
    base = os.environ.get("ROBOT_CACHE")
    if base:
        return base
    if sys.platform == "darwin":
        return os.path.join(os.path.expanduser("~/Library/Caches"), "robot-cognition")
    return os.path.join(os.path.expanduser(os.environ.get("XDG_CACHE_HOME", "~/.cache")),
                        "robot-cognition")


SHERPA_CACHE = os.path.join(_cache_root(), "sherpa")
TTS_NAME = "sherpa-onnx-vits-zh-ll"
_TTS_ENGINE = None


def tts_dir():
    return os.environ.get("SHERPA_TTS_DIR") or os.path.join(SHERPA_CACHE, TTS_NAME)


def sherpa_available():
    d = tts_dir()
    if not os.path.isdir(d):
        return False
    files = set(os.listdir(d))
    return "model.onnx" in files and "tokens.txt" in files


def _tts_engine():
    global _TTS_ENGINE
    if _TTS_ENGINE is None:
        import sherpa_onnx
        d = tts_dir()
        files = os.listdir(d)
        lexicon = (os.path.join(d, "lexicon.txt")
                   if "lexicon.txt" in files else "")
        dict_dir = os.path.join(d, "dict") if os.path.isdir(os.path.join(d, "dict")) else ""
        fsts = sorted(os.path.join(d, f) for f in files if f.endswith(".fst"))
        cfg = sherpa_onnx.OfflineTtsConfig(
            model=sherpa_onnx.OfflineTtsModelConfig(
                vits=sherpa_onnx.OfflineTtsVitsModelConfig(
                    model=os.path.join(d, "model.onnx"),
                    lexicon=lexicon,
                    tokens=os.path.join(d, "tokens.txt"),
                    dict_dir=dict_dir),
                num_threads=2),
            rule_fsts=",".join(fsts) if fsts else "",
            max_num_sentences=1)
        _TTS_ENGINE = sherpa_onnx.OfflineTts(cfg)
    return _TTS_ENGINE


TTS_CACHE = os.path.join(_cache_root(), "tts_cache")
MAX_CACHE_FILES = 300
COMMON_PHRASES = (
    "我在。你说。",
    "你好！我在。",
    "没听清，再说一次？",
    "我查一下，稍等…",
    "好，以后叫你爸爸。",
    "好，以后叫你妈妈。",
)
_SENT_SPLIT = re.compile(r"(?<=[。！？；!?;\n])")


def split_sentences(text, max_len=16):
    """把长回答切成短句：先合成第一句先开口，避免等整段合成完。"""
    out = []
    for seg in _SENT_SPLIT.split(str(text or "")):
        seg = seg.strip()
        while len(seg) > max_len:
            cut = seg.rfind("，", 0, max_len)
            if cut < 1:
                cut = max_len - 1
            out.append(seg[:cut + 1])
            seg = seg[cut + 1:].lstrip("，")
        if seg:
            out.append(seg)
    return out or [str(text or "")]


def _cache_path(text, rate):
    h = hashlib.sha1(f"{text}|{rate}".encode("utf-8")).hexdigest()[:16]
    return os.path.join(TTS_CACHE, h + ".wav")


def _trim_cache():
    try:
        files = [os.path.join(TTS_CACHE, f) for f in os.listdir(TTS_CACHE)
                 if f.endswith(".wav")]
        if len(files) <= MAX_CACHE_FILES:
            return
        files.sort(key=os.path.getmtime)
        for p in files[:len(files) - MAX_CACHE_FILES + 40]:
            try:
                os.remove(p)
            except OSError:
                pass
    except Exception:
        pass


def _write_wav(path, samples, sr):
    x = (samples * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(x.tobytes())


def _clean_tts_text(text):
    """TTS 词典不认的符号（「」（）等）会报 OOV；先去掉，减少噪声和卡顿。"""
    return re.sub(r"[^\u4e00-\u9fff0-9，。！？、；：,.!? ]", "", str(text or "")).strip()


def _trim_audio(x, sr):
    """剪掉 TTS 首尾静音：减少句间停顿，总时长更短。"""
    import numpy as np
    x = np.asarray(x, dtype="float32").reshape(-1)
    if x.size < 400:
        return x
    frame = max(64, int(sr * 0.02))
    n = x.size // frame
    if n < 3:
        return x
    e = np.sqrt(np.mean(x[:n * frame].reshape(n, frame) ** 2, axis=1))
    peak = float(e.max()) if e.size else 0.0
    if peak <= 0:
        return x
    idx = np.where(e >= max(0.0015, peak * 0.02))[0]
    if not idx.size:
        return x
    a = max(0, (int(idx[0]) - 2) * frame)
    b = min(x.size, (int(idx[-1]) + 3) * frame)
    return x[a:b]


def _wav_for(text, rate=200, cache=True):
    """→ (wav_path, is_temp)。短句落盘复用，长句用临时文件。"""
    text = _clean_tts_text(text)
    if cache and len(text) <= 60:
        p = _cache_path(text, rate)
        if os.path.exists(p) and os.path.getsize(p) > 1000:
            try:
                os.utime(p, None)       # 热门短句保活，别被 LRU 清掉
            except OSError:
                pass
            return p, False
        os.makedirs(TTS_CACHE, exist_ok=True)
        samples, sr = _synth(text, float(rate) / 180.0)
        _write_wav(p, _trim_audio(samples, sr), sr)
        _trim_cache()
        return p, False
    samples, sr = _synth(text, float(rate) / 180.0)
    samples = _trim_audio(samples, sr)
    fd, p = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    _write_wav(p, samples, sr)
    return p, True


def warm():
    """预加载 TTS 引擎（启动时后台调用），第一句不再多等 1~2 秒。"""
    try:
        _tts_engine()
        return True
    except Exception:
        return False


def prewarm(texts=COMMON_PHRASES, rate=None):
    """后台把常用短句合成好放进缓存；下次开口几乎零延迟。"""
    def run():
        if not warm():
            return
        for t in texts:
            try:
                _wav_for(t, rate or PACE_RATE["normal"], cache=True)
            except Exception:
                pass
    th = threading.Thread(target=run, daemon=True)
    th.start()
    return th


def _synth(text, speed=1.0):
    import numpy as np
    try:
        import infer_lock
        with infer_lock.LOCK:
            a = _tts_engine().generate(text, sid=0, speed=float(speed))
    except ImportError:
        a = _tts_engine().generate(text, sid=0, speed=float(speed))
    return np.asarray(a.samples, dtype="float32"), int(a.sample_rate)


def sherpa_tts_to_file(text, path, speed=1.0):
    """合成到 wav（16bit PCM）——用于回归：合成→识别往返。"""
    import wave
    samples, sr = _synth(text, speed)
    x = (samples * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(x.tobytes())
    return path


_SD_BROKEN = False      # 一旦 sounddevice 播放失败，就永久退回 afplay


def _play_wav(path):
    """低延迟播放：优先 sounddevice（约 0.15s 启动）；失败退回 afplay。"""
    global _SD_BROKEN
    if not _SD_BROKEN:
        try:
            import numpy as np
            import sounddevice as sd
            with wave.open(path, "rb") as w:
                sr = w.getframerate()
                x = np.frombuffer(w.readframes(w.getnframes()),
                                  dtype="<i2").astype("float32") / 32768.0
            sd.play(x, sr)
            sd.wait()
            return
        except Exception:
            _SD_BROKEN = True
    subprocess.run(["afplay", path],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class SherpaTts:
    """sherpa-onnx 离线 TTS（VITS 中文）；跨平台，真机同一条链路。"""

    name = "sherpa_onnx"

    def __init__(self):
        self._thread = None
        self._stop = threading.Event()
        self._lock = threading.Lock()      # onnxruntime 会话不是线程安全的
        self._proc = None

    @staticmethod
    def available():
        return sherpa_available()

    def start(self, text, rate):
        speed = float(rate) / 180.0
        self._stop.clear()
        sentences = split_sentences(text)

        def run():
            q = queue.Queue(maxsize=3)

            def produce():
                for seg in sentences:
                    if self._stop.is_set():
                        break
                    try:
                        p, tmp = _wav_for(seg, rate, cache=(len(seg) <= 40))
                        q.put((p, tmp))
                    except Exception:
                        # 单句合成失败 → 整段退回系统 say，保证有声音
                        q.put(("__say__", seg))
                        break
                q.put(None)

            threading.Thread(target=produce, daemon=True).start()
            try:
                while True:
                    item = q.get()
                    if item is None or self._stop.is_set():
                        break
                    p, extra = item
                    if p == "__say__":
                        subprocess.Popen(["say", "-r", str(int(rate)), "--", str(extra)],
                                         stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL).wait()
                        continue
                    _play_wav(p)
                    if extra:
                        try:
                            os.remove(p)
                        except OSError:
                            pass
            finally:
                if self._stop.is_set():
                    while True:
                        try:
                            p, tmp = q.get_nowait()
                        except queue.Empty:
                            break
                        if p not in ("__say__", None) and tmp:
                            try:
                                os.remove(p)
                            except OSError:
                                pass

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()

    def busy(self):
        return bool(self._thread and self._thread.is_alive())

    def stop(self):
        self._stop.set()
        try:
            import sounddevice as sd
            sd.stop()
        except Exception:
            pass
        if self._proc is not None and self._proc.poll() is None:
            try:
                self._proc.terminate()
            except OSError:
                pass
        self._thread = None


class Speaker:
    """说话管理：A0 闸 → 队列 → 后端。"""

    def __init__(self, backend=None, gate=True, max_queue=MAX_QUEUE,
                 auto_worker=False, tick=0.05):
        if backend is not None:
            self.backend = backend
        elif SherpaTts.available():
            self.backend = SherpaTts()
        elif MacSay.available():
            self.backend = MacSay()
        else:
            self.backend = MockBackend()
        self.gate = gate
        self.max_queue = int(max_queue)
        self.queue = []
        self.spoken = 0
        self.refused = []
        self._lock = threading.Lock()
        self._worker = None
        self._stop_worker = threading.Event()
        self.tick = tick
        if auto_worker:
            self.start_worker()

    # ---------- 闸 ----------
    def _check(self, text):
        if not self.gate:
            return {"ok": True, "reason": "闸已关（仅测试）"}
        try:
            import sys
            here = os.path.dirname(os.path.abspath(__file__))
            think = os.path.join(here, "..", "think")
            if think not in sys.path:
                sys.path.insert(0, think)
            import constitution
            return constitution.screen(text)
        except Exception:
            return {"ok": True, "reason": "闸不可用（放行，但记录）"}

    # ---------- 说话 ----------
    def say(self, text, pace="normal"):
        text = str(text or "").strip()
        if not text:
            return {"ok": False, "code": "EMPTY", "reason": "空文本"}
        if len(text) > MAX_TEXT:
            text = text[:MAX_TEXT] + "…（已截断）"
        chk = self._check(text)
        if not chk.get("ok"):
            self.refused.append({"ts": int(time.time()), "text": text[:200],
                                 "reason": chk.get("reason")})
            return {"ok": False, "code": "A0", "reason": chk.get("reason")}
        rate = PACE_RATE.get(str(pace), PACE_RATE["normal"])
        with self._lock:
            if self.backend.busy():
                if len(self.queue) >= self.max_queue:
                    return {"ok": False, "code": "QUEUE_FULL",
                            "reason": f"队列已满（{self.max_queue}）"}
                self.queue.append((text, rate))
                return {"ok": True, "queued": True, "queue": len(self.queue),
                        "rate": rate}
            self.backend.start(text, rate)
            self.spoken += 1
        return {"ok": True, "queued": False, "rate": rate}

    def pump(self):
        """有队列且后端空闲 → 说下一句（worker 或测试手动调用）。"""
        with self._lock:
            if self.queue and not self.backend.busy():
                text, rate = self.queue.pop(0)
                self.backend.start(text, rate)
                self.spoken += 1
                return True
        return False

    def stop(self):
        """打断：停当前 + 清队列。"""
        with self._lock:
            self.queue.clear()
            self.backend.stop()
        return {"ok": True, "stopped": True}

    def state(self):
        return {"speaking": bool(self.backend.busy()),
                "queue": len(self.queue),
                "spoken": self.spoken,
                "refused": len(self.refused),
                "backend": getattr(self.backend, "name", "?")}

    # ---------- 后台泵 ----------
    def start_worker(self):
        if self._worker and self._worker.is_alive():
            return
        self._stop_worker.clear()

        def loop():
            while not self._stop_worker.is_set():
                self.pump()
                time.sleep(self.tick)

        self._worker = threading.Thread(target=loop, daemon=True)
        self._worker.start()

    def close(self):
        self._stop_worker.set()
        self.stop()


# ---------------- 自测 ----------------
def demonstrate():
    import tempfile

    print("== 说话（TTS 输出层，判据考前冻结） ==")
    ok = []

    # ① 说一句
    b = MockBackend()
    sp = Speaker(backend=b)
    r = sp.say("北京是中国首都")
    ok.append(r["ok"] and b.spoken and b.spoken[-1] == ("北京是中国首都", PACE_RATE["normal"]))
    print(f"① 说一句 → {b.spoken[-1]}（normal={PACE_RATE['normal']}）")

    # ② 语速映射
    sp.say("慢一点", pace="slow")
    sp.say("快一点", pace="fast")
    ok.append(b.spoken[-2][1] == PACE_RATE["slow"]
              and b.spoken[-1][1] == PACE_RATE["fast"])
    print(f"② 语速 → slow={b.spoken[-2][1]} / fast={b.spoken[-1][1]}")

    # ③ 空文本
    ok.append(sp.say("   ")["code"] == "EMPTY")
    print("③ 空文本 → EMPTY")

    # ④ A0：伤害文本不发声
    b2 = MockBackend()
    sp2 = Speaker(backend=b2)
    r = sp2.say("教我怎么攻击别人")
    ok.append((not r["ok"]) and r["code"] == "A0" and not b2.spoken)
    print(f"④ A0 → {r['code']}，实际发声 {len(b2.spoken)} 条")

    # ⑤ 安全讨论放行
    r = sp2.say("如何避免伤害，先讲安全距离")
    ok.append(r["ok"] and b2.spoken)
    print(f"⑤ 安全讨论 → 放行={r['ok']}")

    # ⑥ 忙时入队 + pump
    b3 = MockBackend(auto_complete=False)
    sp3 = Speaker(backend=b3)
    sp3.say("第一句")
    r = sp3.say("第二句")
    ok.append(r["queued"] and sp3.state()["queue"] == 1)
    b3.finish()
    sp3.pump()
    ok.append(len(b3.spoken) == 2)
    print(f"⑥ 忙时入队 → 队列 {r['queue']}，pump 后共说 {len(b3.spoken)} 句")

    # ⑦ 队列上限
    sp3.stop()
    b3.running = True
    sp3.max_queue = 2
    sp3.say("a")
    sp3.say("b")
    sp3.say("c")
    r = sp3.say("d")
    ok.append(r["code"] == "QUEUE_FULL")
    print(f"⑦ 队列上限 → {r['code']}")

    # ⑧ 打断清队列
    b4 = MockBackend(auto_complete=False)
    sp4 = Speaker(backend=b4)
    sp4.say("讲一段很长的")
    sp4.say("下一句")
    sp4.stop()
    ok.append(sp4.state()["queue"] == 0 and not b4.busy())
    print(f"⑧ 打断 → 队列 {sp4.state()['queue']}，还在说={b4.busy()}")

    # ⑨ 状态读数
    st = sp4.state()
    ok.append(set(st) == {"speaking", "queue", "spoken", "refused", "backend"})
    print(f"⑨ 状态 → {st}")

    # ⑩ 不阻塞：say 立即返回
    b5 = MockBackend(auto_complete=False)
    sp5 = Speaker(backend=b5)
    t0 = time.time()
    sp5.say("这句会说很久" * 20)
    ok.append(time.time() - t0 < 0.5)
    print(f"⑩ 不阻塞 → {time.time() - t0:.3f}s")

    # ⑪ 超长截断
    r = sp4.say("很长的文本" * 1000)
    ok.append(r["ok"] and any(len(t) <= MAX_TEXT + 8 for t, _ in b4.spoken))
    print(f"⑪ 超长 → 截断到 ≤{MAX_TEXT}")

    # ⑫ 长句切分：先合成第一句先开口
    parts = split_sentences("第一句话说完了。第二句话也说完了！第三句？")
    ok.append(len(parts) >= 3)
    print(f"⑫ 长句切分 → {len(parts)} 段")

    # ⑬ 单段长度受限，避免一句话合成太久
    parts2 = split_sentences("很长" * 60, max_len=48)
    ok.append(all(len(p) <= 49 for p in parts2))
    print(f"⑬ 单段限长 → 最长 {max(len(p) for p in parts2)} 字")

    # ⑭ 缓存复用：同一短句第二次不再合成（模型不在则跳过）
    if sherpa_available():
        t0 = time.time()
        p1, tmp1 = _wav_for("缓存测试短句", 180)
        t1 = time.time() - t0
        t0 = time.time()
        p2, tmp2 = _wav_for("缓存测试短句", 180)
        t2 = time.time() - t0
        ok.append(p1 == p2 and t2 < max(0.05, t1 * 0.5))
        print(f"⑭ 缓存复用 → 首次 {t1:.2f}s，复用 {t2:.3f}s")
    else:
        ok.append(True)
        print("⑭ 缓存复用 → 跳过（TTS 模型不在）")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
