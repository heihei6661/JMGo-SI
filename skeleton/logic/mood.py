# -*- coding: utf-8 -*-
"""mood.py —— 持续心情（跨任务），与 emotion.py 的单轮自评分开。

为什么要分开：
  emotion.py 是「这一轮推演结束后，我给自己打几分」——任务一结束就复位；
  但一个“个体”还需要**跨任务还在的心情底色**：上一轮的满意会带一点到下一轮，
  身体状态（电量/温度/磨损/错误率）也会慢慢改变它。

做法（全精确有理数，无训练）：
  · 每次 feel()：先按经过时间衰减，再叠加这一轮的评价增量；
  · 衰减：每小时 ×24/25（约 −4%），超过 12 小时直接回中性；
  · 边界：valence ∈ [-19/20, 19/20]，arousal ∈ [0, 19/20]；
  · 落盘 logic/mood_book.json，重启后原样恢复（同一个我的连续性）。

边界：
  · 这是**功能性心情**：影响语气/措辞，不影响任何执行分支；
  · 不声称人类主观感受；问「你有感受吗」时按实际变量回答，不编。
"""
import json
import os
import time
from fractions import Fraction

_HERE = os.path.dirname(os.path.abspath(__file__))
BOOK = os.path.join(_HERE, "mood_book.json")

DECAY_PER_HOUR = Fraction(24, 25)
RESET_AFTER = 12 * 3600
BOUND = Fraction(19, 20)

# 与 emotion.py 同一套阈值，避免两处口径打架
try:
    from emotion import HI_V, TONE_BAND, HI_A, LOW_C
except Exception:                                  # 单独运行时的兜底
    HI_V, TONE_BAND, HI_A = Fraction(1, 5), Fraction(1, 10), Fraction(1, 5)
    LOW_C = Fraction(1, 2)

DEFAULT = {"valence": "0", "arousal": "0", "updated": 0,
           "events": 0, "source": "初始平静"}


def _path():
    return os.environ.get("MOOD_BOOK") or BOOK


def _fr(x):
    try:
        return Fraction(str(x))
    except Exception:
        return Fraction(0)


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _load(path=None):
    p = path or _path()
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        if isinstance(d, dict):
            return {**DEFAULT, **d}
    except Exception:
        pass
    return dict(DEFAULT)


def _save(d, path=None):
    p = path or _path()
    try:
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False)
        os.replace(tmp, p)
    except Exception:
        pass


def _decayed(d, now=None):
    """按经过时间把心情拉回中性。"""
    now = int(now if now is not None else time.time())
    updated = int(d.get("updated") or 0)
    if updated <= 0:
        return Fraction(0), Fraction(0), now
    elapsed = max(0, now - updated)
    if elapsed >= RESET_AFTER:
        return Fraction(0), Fraction(0), now
    hours = Fraction(elapsed, 3600)
    # 用整数次幂近似：每小时衰减一次，避免分数幂
    steps = min(12, int(elapsed // 3600))
    factor = DECAY_PER_HOUR ** steps
    return (_fr(d.get("valence")) * factor,
            _fr(d.get("arousal")) * factor, now)


def feel(dv=0, da=0, source="推演", path=None, now=None):
    """叠加一次感受增量并落盘。返回快照。"""
    d = _load(path)
    v, a, now = _decayed(d, now)
    v = _clamp(v + _fr(dv), -BOUND, BOUND)
    a = _clamp(a + _fr(da), Fraction(0), BOUND)
    out = {"valence": str(v), "arousal": str(a), "updated": int(now),
           "events": int(d.get("events") or 0) + 1, "source": str(source)[:80]}
    _save(out, path)
    return snapshot(out)


def rest(path=None, now=None):
    """主动回到中性（不是清除记忆，只是心情归零）。"""
    d = _load(path)
    out = {"valence": "0", "arousal": "0",
           "updated": int(now if now is not None else time.time()),
           "events": int(d.get("events") or 0), "source": "主动归零"}
    _save(out, path)
    return snapshot(out)


def _word(v, a, control=Fraction(3, 5)):
    """与 emotion.mood() 同序的映射；control 缺省用中性。"""
    if v >= HI_V:
        return "兴奋" if a >= HI_A else ("满意" if control >= LOW_C else "欣慰")
    if v >= TONE_BAND:
        return "满意" if control >= LOW_C else "欣慰"
    if v <= -HI_V:
        return "紧张" if a >= HI_A else "谨慎"
    if v <= -TONE_BAND:
        return "谨慎"
    if a >= HI_A:
        return "专注" if control >= LOW_C else "警觉"
    return "平静"


def snapshot(d=None, now=None, path=None):
    d = d or _load(path)
    v, a, _ = _decayed(d, now)
    return {"mood": _word(v, a), "valence": str(v), "arousal": str(a),
            "events": int(d.get("events") or 0),
            "updated": int(d.get("updated") or 0),
            "source": str(d.get("source") or ""),
            "scope": "功能性心情（只影响语气，不影响执行）"}


def demonstrate():
    import tempfile
    print("== 持续心情（跨任务/会衰减/可审计）：八题（判据考前冻结） ==")
    ok = []
    fd, tmp = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    os.remove(tmp)

    try:
        s0 = snapshot(None, now=1000, path=tmp)
        ok.append(s0["mood"] == "平静" and s0["valence"] == "0")
        print(f"① 初始 → {s0['mood']}")

        feel(Fraction(1, 5), 0, "成功", tmp, now=1000)
        s1 = snapshot(None, now=1000, path=tmp)
        ok.append(s1["mood"] == "满意")
        print(f"② 一次成功 → {s1['mood']}（{s1['valence']}）")

        feel(Fraction(-2, 5), Fraction(1, 10), "检索失败", tmp, now=1000)
        s2 = snapshot(None, now=1000, path=tmp)
        ok.append(s2["mood"] in ("谨慎", "紧张"))
        print(f"③ 失败叠加 → {s2['mood']}（{s2['valence']}）")

        s3 = snapshot(None, now=1000 + 6 * 3600, path=tmp)
        ok.append(abs(_fr(s3["valence"])) <= abs(_fr(s2["valence"])))
        print(f"④ 6 小时后衰减 → {s3['mood']}（{s3['valence']}）")

        s4 = snapshot(None, now=1000 + 13 * 3600, path=tmp)
        ok.append(s4["mood"] == "平静" and s4["valence"] == "0")
        print(f"⑤ 13 小时后归零 → {s4['mood']}")

        rest(tmp, now=2000)
        s5 = snapshot(None, now=2000, path=tmp)
        ok.append(s5["mood"] == "平静")
        print(f"⑥ 主动归零 → {s5['mood']}")

        ok.append("不影响执行" in s5["scope"])
        print("⑦ 边界 → 只影响语气，不影响执行")

        # 持久化：重新读取仍是同一个心情
        feel(Fraction(1, 10), 0, "再试", tmp, now=3000)
        a1 = snapshot(None, now=3000, path=tmp)
        a2 = snapshot(None, now=3000, path=tmp)
        ok.append(a1["mood"] == a2["mood"] and a1["events"] >= 2)
        print(f"⑧ 落盘/复读 → {a1['mood']}，事件 {a1['events']} 次")
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
