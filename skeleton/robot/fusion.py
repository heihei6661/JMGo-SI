# -*- coding: utf-8 -*-
"""fusion.py —— 状态估计（P1）：传感器读数 → 区间 + 三值状态。

不上卡尔曼、不上浮点概率：机器人要的是「这一条能不能当前提」，
不是「后验均值 0.732」。做法是纯符号的区间融合：

  ① 每条读数带 (source, metric, lo, hi, ts)；
  ② 同一 metric 的多条读数取区间交集：交集非空 → 支持；
  ③ 交集为空 → 矛盾（把两边的区间都留下，不投票）；
  ④ 超过 max_age 的读数标过期，不参与融合（「未知(过期)」）；
  ⑤ 一条读数都没有 → 未知。

输出的条目可以直接喂 situation/engine 或 think/selfmodel：
  {"metric": "距离", "lo": "3/2", "hi": "2", "state": "支持", "sources": [...]}

边界（如实）：这是「区间一致性」，不是概率融合；传感器有系统偏差时，
需要先做标定（P0），本模块不替标定背锅。
"""
from __future__ import annotations

import json
import time
from fractions import Fraction
from typing import Any

ZERO = Fraction(0)


def _fr(x: Any) -> Fraction:
    if isinstance(x, Fraction):
        return x
    if isinstance(x, int):
        return Fraction(x)
    if isinstance(x, float):
        return Fraction(str(x))
    return Fraction(str(x))


def observe(source: str, metric: str, lo: Any, hi: Any = None,
            ts: float | None = None, unit: str = "") -> dict[str, Any]:
    """构造一条读数（lo=hi 时是点值）。"""
    lo_f = _fr(lo)
    hi_f = lo_f if hi is None else _fr(hi)
    if hi_f < lo_f:
        lo_f, hi_f = hi_f, lo_f
    return {"source": str(source), "metric": str(metric),
            "lo": lo_f, "hi": hi_f,
            "ts": time.time() if ts is None else float(ts),
            "unit": unit}


def fuse(observations: list[dict[str, Any]], now: float | None = None,
         max_age: float = 1.0) -> dict[str, dict[str, Any]]:
    """按 metric 融合；返回 {metric: {lo, hi, state, sources, stale}}。"""
    now = time.time() if now is None else float(now)
    by_metric: dict[str, list[dict[str, Any]]] = {}
    stale: dict[str, int] = {}
    for ob in observations or []:
        m = ob.get("metric")
        if not m:
            continue
        age = now - float(ob.get("ts", now))
        if age > max_age:
            stale[m] = stale.get(m, 0) + 1
            continue
        by_metric.setdefault(m, []).append(ob)

    out: dict[str, dict[str, Any]] = {}
    for metric in set(list(by_metric) + list(stale)):
        obs = by_metric.get(metric) or []
        if not obs:
            out[metric] = {"lo": None, "hi": None, "state": "未知(过期)",
                           "sources": [], "stale": stale.get(metric, 0)}
            continue
        lo = max(o["lo"] for o in obs)
        hi = min(o["hi"] for o in obs)
        sources = sorted({o["source"] for o in obs})
        if lo <= hi:
            state = "支持" if len(sources) > 1 else "支持(单源)"
        else:
            state = "矛盾"
        out[metric] = {"lo": lo, "hi": hi, "state": state,
                       "sources": sources, "stale": stale.get(metric, 0)}
    return out


def as_infons(fused: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """转成事态层能吃的四元（metric/interval/state/sources）。"""
    rows = []
    for metric, v in fused.items():
        rows.append({
            "metric": metric,
            "interval": [str(v["lo"]) if v["lo"] is not None else None,
                         str(v["hi"]) if v["hi"] is not None else None],
            "state": v["state"],
            "sources": v["sources"],
        })
    return rows


def check(fused: dict[str, dict[str, Any]], metric: str,
          lo: Any, hi: Any = None) -> str:
    """现场状态是否支持某个区间断言：支持/矛盾/未知。"""
    v = fused.get(metric)
    if not v or v["lo"] is None:
        return "未知"
    want_lo = _fr(lo)
    want_hi = want_lo if hi is None else _fr(hi)
    if want_hi < want_lo:
        want_lo, want_hi = want_hi, want_lo
    if v["lo"] <= want_hi and want_lo <= v["hi"]:
        return "支持"
    if v["state"] == "矛盾":
        return "矛盾"
    return "矛盾"


if __name__ == "__main__":
    print("== 状态估计：区间融合 + 三值（支持/矛盾/未知）==")
    now = 1000.0
    ok = []

    a = observe("laser", "距离", 1.2, 1.6, ts=now, unit="m")
    b = observe("depth", "距离", 1.4, 2.0, ts=now, unit="m")
    f = fuse([a, b], now=now)
    ok.append(f["距离"]["state"] == "支持" and str(f["距离"]["lo"]) == "7/5")
    print(f"① 两条区间重叠 → {f['距离']['state']}，交集 [{f['距离']['lo']}, {f['距离']['hi']}]")

    c = observe("force", "距离", 3.0, 3.5, ts=now)
    f2 = fuse([a, c], now=now)
    ok.append(f2["距离"]["state"] == "矛盾")
    print(f"② 两条区间不相交 → {f2['距离']['state']}（保留两侧，不投票）")

    old = observe("laser", "距离", 1.2, 1.6, ts=now - 5)
    f3 = fuse([old], now=now, max_age=1.0)
    ok.append(f3["距离"]["state"] == "未知(过期)")
    print(f"③ 读数过期 → {f3['距离']['state']}（不参与融合）")

    f4 = fuse([a], now=now)
    ok.append(f4["距离"]["state"] == "支持(单源)")
    print(f"④ 只有一条 → {f4['距离']['state']}（弱支持，标注单源）")

    ok.append(check(f, "距离", 1.5, 1.5) == "支持" and check(f, "距离", 3.0, 4.0) == "矛盾")
    print("⑤ 断言校验 → 1.5 在交集内=支持；3.0 在外=矛盾")

    inf = as_infons(f)
    ok.append(inf and "interval" in inf[0])
    print(f"⑥ 可转事态四元 → {inf[0]}")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
