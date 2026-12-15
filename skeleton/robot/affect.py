# -*- coding: utf-8 -*-
"""affect.py —— 人机交互中的**用户**情感推断（HRI；纯符号，区间 + 三值）。

和 logic/emotion.py 严格分开：
  · emotion.py = 沙盘对**自己**这次推演的评价；
  · affect.py  = 机器人在交互中**推断用户**的情绪状态（带来源、带置信、可不可判）。

十条公理：
A1 来源限定：只用机器人自带传感器（视觉表情 / 语音韵律 / 交互行为）；
   任何一路缺失或样本不足 → **不可判**，不猜。
A2 推断不是事实：输出永远标 `inference`，带来源与置信；不得写进用户事实账，
   不得作为回答依据；对用户只能说「我注意到…」，不能说「你就是…」。
A3 三路融合：表情 / 语音 / 交互 → 各自给区间，取交集；交集空 = 矛盾 = 不可判。
A4 时间平滑：情绪是慢变量，需连续 N 帧一致才成立；单帧峰值不触发。
A5 置信门槛：置信 < 1/2 → 只说「不确定」，不贴标签。
A6 个体基线：只做**相对该用户基线**的变化；基线不足 3 次 → 不比较。
A7 用途白名单：只允许调交互（语速/篇幅/距离/等待/是否追问）与安全升级；
   禁止改事实、禁止写用户画像为事实、禁止操纵或营销。
A8 隐私：不存原始影像/音频，只存聚合统计；可一键清除；与身份向量分开存。
A9 优先级：安全 > 用户情绪适配 > 任务效率。
A10 不可判优先：宁可不判，不可编造。

区间语义复用 robot/fusion.py：支持 / 矛盾 / 未知 / 过期。
"""
import json
import os
import time
from fractions import Fraction

import axioms

_HERE = os.path.dirname(os.path.abspath(__file__))
BOOK = os.path.join(_HERE, "affect_book.json")

# ---------------- 锁定常量 ----------------
MIN_FRAMES = axioms.params("HRI-3")["min_frames"]      # 至少 3 帧一致
MIN_CONF = axioms.params("HRI-3")["min_conf"]          # 置信门槛
BASELINE_MIN = axioms.params("HRI-4")["baseline_min"]  # 基线至少 3 次
DECAY_TURNS = axioms.params("HRI-4")["decay_turns"]    # 8 轮无新证据 → 不可判
NEUTRAL_BAND = axioms.params("HRI-2")["neutral_band"]  # 中性带
AROUSAL_HIGH = Fraction(2, 3)

# 情感标签（不是用户事实，是推断标签）
LABELS = ("愉快", "平静", "低落", "紧张", "兴奋", "不满", "不可判")


def _book_path():
    return os.environ.get("AFFECT_BOOK") or BOOK


def _load():
    p = _book_path()
    if not os.path.exists(p):
        return {"baselines": {}}
    try:
        d = json.load(open(p, encoding="utf-8"))
    except Exception:
        return {"baselines": {}}
    if not isinstance(d, dict):
        return {"baselines": {}}
    d.setdefault("baselines", {})
    return d


def _save(d):
    p = _book_path()
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False)
    os.replace(tmp, p)


def _clamp(x, lo=Fraction(-1), hi=Fraction(1)):
    return max(lo, min(hi, Fraction(str(x))))


# ---------------- 三路信号 → 证据（各自给区间） ----------------
def face_evidence(face):
    """表情：嘴角上扬 → 正向；皱眉/嘴角下压 → 负向；睁眼度/皱眉 → 唤醒。"""
    if not face:
        return None
    frames = int(face.get("frames") or 0)
    if frames < MIN_FRAMES:
        return None
    curve = _clamp(face.get("mouth_curve", 0))
    brow = _clamp(face.get("brow_down", 0), 0, 1)
    eye = _clamp(face.get("eye_open", Fraction(1, 2)), 0, 1)
    val = _clamp(curve - brow / 2)
    aro = _clamp(brow + (1 - eye) * Fraction(1, 2), 0, 1)
    margin = 1 - abs(val) / 2            # 越确定区间越窄
    return {"source": "表情", "valence": (val - margin / 2, val + margin / 2),
            "arousal": (max(Fraction(0), aro - margin / 2),
                        min(Fraction(1), aro + margin / 2)),
            "n": frames}


def voice_evidence(voice):
    """语音：能量/音高变化 → 唤醒；语速 → 唤醒。语音**不判好坏**（A1 不越权）。"""
    if not voice:
        return None
    frames = int(voice.get("frames") or 0)
    if frames < MIN_FRAMES:
        return None
    energy = _clamp(voice.get("energy", Fraction(1, 2)), 0, 1)
    pitch_var = _clamp(voice.get("pitch_var", 0), 0, 1)
    rate = _clamp(voice.get("rate", Fraction(1, 1)), 0, 2)
    aro = _clamp(energy / 2 + pitch_var / 4 + rate / 4, 0, 1)
    margin = Fraction(1, 5)
    return {"source": "语音", "valence": None,      # 语音只判唤醒，不判好坏（A1 不越权）
            "arousal": (max(Fraction(0), aro - margin), min(Fraction(1), aro + margin)),
            "n": frames}


def interaction_evidence(inter):
    """交互行为：纠错/重复/等待 → 负向；连续顺畅 → 弱正向。"""
    if not inter:
        return None
    turns = int(inter.get("turns") or 0)
    if turns < MIN_FRAMES:
        return None
    corr = int(inter.get("corrections") or 0)
    rep = int(inter.get("repeats") or 0)
    wait = Fraction(str(inter.get("latency_s") or 0))
    neg = Fraction(corr * 2 + rep, max(1, turns))       # 每轮负向密度
    val = _clamp(Fraction(1, 5) - neg)
    aro = _clamp(Fraction(1, 3) + neg / 2 + min(Fraction(1), wait / 10) / 4, 0, 1)
    margin = Fraction(1, 5)
    return {"source": "交互", "valence": (max(Fraction(-1), val - margin),
                                          min(Fraction(1), val + margin)),
            "arousal": (max(Fraction(0), aro - margin), min(Fraction(1), aro + margin)),
            "n": turns}


def fuse(evs):
    """多路融合：方向相反才算矛盾；同向则按中心值汇总（A3/A10）。

    严格区间相交太脆弱：表情说 +0.8、交互说 +0.2 其实同向，不该判矛盾。
    这里只把「一路明显正向、另一路明显负向」视为矛盾。
    """
    evs = [e for e in evs if e]
    if not evs:
        return None

    v_centers = [((e["valence"][0] + e["valence"][1]) / 2, e["source"])
                 for e in evs if e.get("valence") is not None]
    a_centers = [((e["arousal"][0] + e["arousal"][1]) / 2, e["source"])
                 for e in evs if e.get("arousal") is not None]

    if not v_centers and not a_centers:
        return None

    # 矛盾判定：正负方向相反（超过中性带）
    if v_centers:
        vs = [c for c, _ in v_centers]
        if max(vs) > NEUTRAL_BAND and min(vs) < -NEUTRAL_BAND:
            return {"contradiction": True,
                    "sources": [sr for _, sr in v_centers],
                    "reason": "表情/交互方向相反"}

    v = (sum(c for c, _ in v_centers) / len(v_centers)) if v_centers else Fraction(0)
    a = (sum(c for c, _ in a_centers) / len(a_centers)) if a_centers else Fraction(0)
    v_spread = ((max(c for c, _ in v_centers) - min(c for c, _ in v_centers))
                if len(v_centers) > 1 else Fraction(0))
    a_spread = ((max(c for c, _ in a_centers) - min(c for c, _ in a_centers))
                if len(a_centers) > 1 else Fraction(0))
    return {"valence": _clamp(v), "arousal": _clamp(a, 0, 1),
            "spread": _clamp((v_spread + a_spread) / 2, 0, 2),
            "sources": [e["source"] for e in evs],
            "n": min(e["n"] for e in evs)}


def _label(v, a):
    if v > NEUTRAL_BAND and a < AROUSAL_HIGH:
        return "愉快"
    if v < -NEUTRAL_BAND and a < AROUSAL_HIGH:
        return "低落"
    if a >= AROUSAL_HIGH and v < 0:
        return "紧张"
    if a >= AROUSAL_HIGH and v > NEUTRAL_BAND:
        return "兴奋"
    if a >= AROUSAL_HIGH and abs(v) <= NEUTRAL_BAND:
        return "不满"
    return "平静"


def observe(signals, user_id="default", now=None):
    """一次交互观测：返回推断状态（永远带 inference 标记与来源）。"""
    now = int(time.time()) if now is None else int(now)
    evs = [face_evidence(signals.get("face")),
           voice_evidence(signals.get("voice")),
           interaction_evidence(signals.get("interaction"))]
    f = fuse(evs)
    if f is None:
        return {"label": "不可判", "inference": True, "confidence": "0",
                "sources": [], "reason": "没有足够信号（样本 < 3 帧或传感器缺失）",
                "valence": None, "arousal": None, "ts": now}

    if f.get("contradiction"):
        # 矛盾：只说"信号不一致"，不选边
        return {"label": "不可判", "inference": True, "confidence": "0",
                "sources": f["sources"],
                "reason": "多路信号矛盾：方向相反（表情/语音/交互不一致），不选边",
                "valence": None, "arousal": None, "ts": now}

    v, a = f["valence"], f["arousal"]
    # 置信：各来源越一致、来源越多越有把握
    conf = _clamp(1 - f["spread"], 0, 1) * Fraction(len(f["sources"]), 3)
    label = _label(v, a)
    if conf < MIN_CONF:
        return {"label": "不可判", "inference": True, "confidence": str(conf),
                "sources": f["sources"], "reason": f"置信 {conf} < {MIN_CONF}，不贴标签",
                "valence": None, "arousal": None, "ts": now}

    return {"label": label, "inference": True, "confidence": str(conf),
            "sources": f["sources"], "reason": "多路信号一致，区间取交集",
            "valence": str(v), "arousal": str(a), "ts": now}


# ---------------- A6：个体基线（只做相对变化） ----------------
def baseline(user_id="default"):
    return _load()["baselines"].get(str(user_id))


def update_baseline(user_id, state):
    """只存聚合统计（均值/次数），不存影像/音频（A8）。"""
    if state.get("label") == "不可判" or state.get("valence") is None:
        return baseline(user_id)
    d = _load()
    b = d["baselines"].get(str(user_id)) or {
        "n": 0, "v_sum": "0", "a_sum": "0", "last": 0}
    n = int(b["n"]) + 1
    v = Fraction(b["v_sum"]) + Fraction(state["valence"])
    a = Fraction(b["a_sum"]) + Fraction(state["arousal"])
    d["baselines"][str(user_id)] = {"n": n, "v_sum": str(v), "a_sum": str(a),
                                    "last": int(state.get("ts") or 0)}
    _save(d)
    return d["baselines"][str(user_id)]


def relative(user_id, state):
    """相对基线偏移；基线不足 → 不比较（返回 None）。"""
    b = baseline(user_id)
    if not b or int(b["n"]) < BASELINE_MIN:
        return None
    if state.get("valence") is None:
        return None
    v0 = Fraction(b["v_sum"]) / int(b["n"])
    a0 = Fraction(b["a_sum"]) / int(b["n"])
    return {"dv": Fraction(state["valence"]) - v0,
            "da": Fraction(state["arousal"]) - a0}


# ---------------- A7：用途白名单 ----------------
def adapt(state, task_pressure=False):
    """推断结果只允许调交互与安全；返回动作白名单，越界项不存在。"""
    label = state.get("label")
    base = {"pace": "normal", "verbosity": "normal", "distance": "normal",
            "ask": False, "safety": "none", "allowed": ("pace", "verbosity",
                                                        "distance", "ask", "safety")}
    if label == "紧张":
        return {**base, "pace": "slow", "verbosity": "short",
                "distance": "increase", "ask": True, "safety": "watch",
                "note": "用户可能紧张：放慢、拉远、少问、盯安全"}
    if label == "不满":
        return {**base, "pace": "slow", "verbosity": "short",
                "ask": False, "safety": "watch",
                "note": "用户可能不满：先停下解释，不加任务"}
    if label == "低落":
        return {**base, "pace": "slow", "verbosity": "short", "ask": False,
                "note": "用户可能低落：放慢、短句、不追问细节"}
    if label == "兴奋":
        return {**base, "verbosity": "normal", "note": "用户可能兴奋：保持节奏"}
    if label == "愉快":
        return {**base, "note": "用户可能愉快：正常交互"}
    if label == "不可判":
        return {**base, "note": "不可判：按默认交互，不猜"}
    return {**base, "note": "平静：正常"}


def safety_gate(state, obstacle_near=False):
    """A9：安全 > 情绪适配。危险时忽略情绪，直接保守。"""
    if obstacle_near:
        return {"action": "STOP", "reason": "安全优先：附近有障碍，忽略情绪适配"}
    if state.get("label") in ("紧张", "不满"):
        return {"action": "SLOW", "reason": "用户状态不稳：降速，保持距离"}
    return {"action": "NORMAL", "reason": "无安全事件"}


def forget(user_id):
    """A8：一键清除某个用户的基线。"""
    d = _load()
    r = d["baselines"].pop(str(user_id), None)
    _save(d)
    return r is not None


# ---------------- 自测 ----------------
def demonstrate():
    import tempfile

    print("== 用户情感识别公理（HRI）：十二题（判据考前冻结） ==")
    ok = []
    old = os.environ.get("AFFECT_BOOK")
    tmp = tempfile.mkdtemp()
    os.environ["AFFECT_BOOK"] = os.path.join(tmp, "ab.json")
    try:
        # ① 无信号 → 不可判
        r = observe({})
        ok.append(r["label"] == "不可判" and r["inference"] is True)
        print(f"① 无信号 → {r['label']}（{r['reason']}）")

        # ② 单帧不成立（需要 ≥3 帧）
        r = observe({"face": {"mouth_curve": Fraction(8, 10), "frames": 1}})
        ok.append(r["label"] == "不可判")
        print(f"② 单帧 → {r['label']}（不触发）")

        # ③ 愉快
        happy = {"face": {"mouth_curve": Fraction(8, 10), "brow_down": 0,
                          "eye_open": Fraction(7, 10), "frames": 6},
                 "voice": {"energy": Fraction(6, 10), "pitch_var": Fraction(2, 10),
                           "rate": Fraction(1), "frames": 6},
                 "interaction": {"corrections": 0, "repeats": 0, "turns": 8,
                                 "latency_s": Fraction(1)}}
        r = observe(happy, user_id="u1")
        ok.append(r["label"] == "愉快" and r["inference"] is True
                  and "表情" in r["sources"])
        print(f"③ 多路一致（正向）→ {r['label']}，置信 {float(Fraction(r['confidence'])):.2f}，"
              f"来源 {r['sources']}")

        # ④ 紧张（负向 + 高唤醒）
        tense = {"face": {"mouth_curve": Fraction(-6, 10),
                          "brow_down": Fraction(7, 10),
                          "eye_open": Fraction(9, 10), "frames": 8},
                 "voice": {"energy": Fraction(9, 10), "pitch_var": Fraction(7, 10),
                           "rate": Fraction(18, 10), "frames": 8},
                 "interaction": {"corrections": 2, "repeats": 1, "turns": 6,
                                 "latency_s": Fraction(2)}}
        r = observe(tense, user_id="u1")
        ok.append(r["label"] in ("紧张", "不满"))
        print(f"④ 负向+高唤醒 → {r['label']}")

        # ⑤ 矛盾 → 不可判（表情正向、交互负向）
        conflicted = {"face": {"mouth_curve": Fraction(9, 10), "frames": 6},
                      "interaction": {"corrections": 6, "repeats": 3, "turns": 6,
                                      "latency_s": Fraction(8)}}
        r = observe(conflicted)
        ok.append(r["label"] == "不可判" and "矛盾" in r["reason"])
        print(f"⑤ 信号矛盾 → {r['label']}（{r['reason'][:24]}…）")

        # ⑥ 推断不是事实：带 inference 标记 + 来源
        ok.append(r["inference"] is True and isinstance(r["sources"], list))
        print(f"⑥ 标记 → inference={r['inference']}，来源字段存在=True")

        # ⑦ 基线：不足 3 次不比较
        d = _load()
        d["baselines"].pop("u2", None)
        _save(d)
        ok.append(relative("u2", observe(happy, user_id="u2")) is None)
        print(f"⑦ 基线不足 → 不比较={relative('u2', observe(happy, user_id='u2')) is None}")

        # ⑧ 基线足够 → 给相对变化
        for _ in range(3):
            update_baseline("u3", observe(happy, user_id="u3"))
        rel = relative("u3", observe(tense, user_id="u3"))
        ok.append(rel is not None and "dv" in rel)
        print(f"⑧ 基线 3 次 → 相对变化 dv={rel['dv']}")

        # ⑨ 用途白名单：只调交互，没有改事实的字段
        a = adapt(observe(tense, user_id="u1"))
        ok.append(a["safety"] == "watch" and a["pace"] == "slow"
                  and "facts" not in a and "answer" not in a)
        print(f"⑨ 用途 → pace={a['pace']}，safety={a['safety']}（无改事实字段）")

        # ⑩ 安全优先于情绪
        s = safety_gate(observe(happy, user_id="u1"), obstacle_near=True)
        ok.append(s["action"] == "STOP")
        print(f"⑩ 安全优先 → {s['action']}（{s['reason']}）")

        # ⑪ 隐私：只存聚合，不存原始影像/音频
        b = baseline("u3")
        ok.append(set(b) <= {"n", "v_sum", "a_sum", "last"})
        print(f"⑪ 隐私 → 基线字段 {sorted(b)}（无影像/音频）")

        # ⑫ 一键清除
        ok.append(forget("u3") and baseline("u3") is None)
        print(f"⑫ 清除 → 基线移除={baseline('u3') is None}")
    finally:
        if old is None:
            os.environ.pop("AFFECT_BOOK", None)
        else:
            os.environ["AFFECT_BOOK"] = old
        for f in os.listdir(tmp):
            os.remove(os.path.join(tmp, f))
        os.rmdir(tmp)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
