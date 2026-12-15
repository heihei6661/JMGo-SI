# -*- coding: utf-8 -*-
"""gait.py —— 步态记忆与自我调整（人形）：按地形记参数，按结果调参数。

不是训练权重，是**可审计的参数演化**：
  · 每种地形（flat / uneven / narrow）各记一套：步长、步频、站距；
  · 成功：连续 3 次才小幅加码（步长 +1/50，步频 +1/20），有上限；
  · 失稳：立刻收步（-1/20）、加宽站距（+1/40），有下限；
  · 跌倒：回滚到上一次成功参数（last_good），不拿跌倒后的参数继续跑；
  · 全程落盘 gait_book.json，带历史（谁在什么时候改了什么），可人工清空。

边界（如实）：
  · 这是「保守爬山 + 回滚」，不是学习型步态生成器；不改 WBC 的关节力矩；
  · 地形要由感知层给（ctx["terrain"]），猜错了记错账——所以只记，不猜。
"""
from __future__ import annotations

import json
import os
import time
from fractions import Fraction
from typing import Any

_HERE = os.path.dirname(os.path.abspath(__file__))
BOOK = os.path.join(_HERE, "gait_book.json")

DEFAULT = {"step_len": Fraction(2, 5), "cadence": Fraction(3, 2),
           "stance": Fraction(3, 10)}
LIMITS = {"step_len": (Fraction(1, 5), Fraction(3, 5)),
          "cadence": (Fraction(1), Fraction(2)),
          "stance": (Fraction(3, 10), Fraction(9, 20))}
_STEP_UP = {"step_len": Fraction(1, 50), "cadence": Fraction(1, 20)}
_STEP_DOWN = {"step_len": Fraction(1, 20), "stance": Fraction(1, 40)}
_OK_STREAK = 3
_HISTORY = 40


def _fr(x: Any) -> Fraction:
    return x if isinstance(x, Fraction) else Fraction(str(x))


def _fmt(d: dict[str, Any]) -> dict[str, str]:
    return {k: f"{_fr(v).numerator}/{_fr(v).denominator}" for k, v in d.items()}


def _unfmt(d: dict[str, Any]) -> dict[str, Fraction]:
    return {k: _fr(v) for k, v in d.items()}


def _clamp(name: str, v: Fraction) -> Fraction:
    lo, hi = LIMITS[name]
    return max(lo, min(hi, v))


class GaitBook:
    def __init__(self, path: str | None = None):
        self.path = path or BOOK
        self.data = self._load()

    # ---- 落盘 ----
    def _load(self) -> dict[str, Any]:
        if not os.path.exists(self.path):
            return {"terrains": {}}
        try:
            with open(self.path, encoding="utf-8") as fh:
                d = json.load(fh)
        except Exception:
            return {"terrains": {}}
        d.setdefault("terrains", {})
        return d

    def _save(self) -> None:
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump(self.data, fh, ensure_ascii=False, indent=2)

    def _row(self, terrain: str) -> dict[str, Any]:
        return self.data["terrains"].setdefault(terrain, {
            "current": _fmt(DEFAULT), "last_good": _fmt(DEFAULT),
            "streak": 0, "ok": 0, "fail": 0, "history": []})

    # ---- 选参数 ----
    def choose(self, terrain: str = "flat") -> dict[str, Fraction]:
        return _unfmt(self._row(terrain or "flat")["current"])

    def last_good(self, terrain: str = "flat") -> dict[str, Fraction]:
        return _unfmt(self._row(terrain or "flat")["last_good"])

    # ---- 记结果 / 自我调整 ----
    def record(self, terrain: str, outcome: str, steps: int = 0,
               ts: float | None = None) -> dict[str, Any]:
        terrain = terrain or "flat"
        row = self._row(terrain)
        cur = _unfmt(row["current"])
        outcome = (outcome or "").lower()

        if outcome == "ok":
            row["ok"] += 1
            row["streak"] = int(row.get("streak", 0)) + 1
            row["last_good"] = _fmt(cur)          # 成功即记为可回滚点
            if row["streak"] >= _OK_STREAK:
                for k, inc in _STEP_UP.items():
                    cur[k] = _clamp(k, cur[k] + inc)
                row["streak"] = 0
        elif outcome == "imbalance":
            row["fail"] += 1
            row["streak"] = 0
            for k, dec in _STEP_DOWN.items():
                if k == "step_len":
                    cur[k] = _clamp(k, cur[k] - dec)
                else:
                    cur[k] = _clamp(k, cur[k] + dec)
        elif outcome == "fall":
            row["fail"] += 1
            row["streak"] = 0
            cur = _unfmt(row["last_good"])        # 跌倒回滚，不继续用坏参数
        else:
            return dict(cur)

        row["current"] = _fmt(cur)
        row["history"].append({"ts": time.time() if ts is None else float(ts),
                               "outcome": outcome, "steps": int(steps),
                               "params": dict(row["current"])})
        del row["history"][:-_HISTORY]
        self._save()
        return dict(cur)

    def stats(self) -> dict[str, Any]:
        return {t: {"ok": r["ok"], "fail": r["fail"],
                    "current": r["current"], "streak": r["streak"]}
                for t, r in self.data["terrains"].items()}

    def reset(self, terrain: str | None = None) -> None:
        if terrain is None:
            self.data = {"terrains": {}}
        else:
            self.data["terrains"].pop(terrain, None)
        self._save()


if __name__ == "__main__":
    print("== 步态记忆与自我调整：成功加码/失稳收步/跌倒回滚 ==")
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".json"); os.close(fd); os.remove(tmp)
    ok = []
    try:
        g = GaitBook(tmp)
        d = g.choose("flat")
        ok.append(d["step_len"] == Fraction(2, 5))
        print(f"① 默认平地步态 → 步长 {d['step_len']}，步频 {d['cadence']}")

        for _ in range(3):
            g.record("flat", "ok", steps=4)
        d = g.choose("flat")
        ok.append(d["step_len"] > Fraction(2, 5) and d["step_len"] <= LIMITS["step_len"][1])
        print(f"② 连续 3 次成功 → 步长升到 {d['step_len']}（有上限）")

        g.record("flat", "imbalance", steps=2)
        d = g.choose("flat")
        ok.append(d["step_len"] < Fraction(21, 50) and d["stance"] > Fraction(3, 10))
        print(f"③ 失稳 → 收步到 {d['step_len']}，站距 {d['stance']}")

        good = g.last_good("flat")
        g.record("flat", "fall", steps=1)
        d = g.choose("flat")
        ok.append(d == good)
        print(f"④ 跌倒 → 回滚到上次成功参数 {d['step_len']}")

        for _ in range(3):
            g.record("uneven", "ok", steps=3)
        ok.append(g.choose("uneven") != g.choose("narrow"))
        print("⑤ 地形分开记账 → uneven / narrow 互不影响")

        g2 = GaitBook(tmp)
        ok.append(g2.choose("flat") == g.choose("flat"))
        print("⑥ 重新加载 → 参数还在（跨进程记忆）")

        for _ in range(30):
            g.record("flat", "ok", steps=4)
        ok.append(g.choose("flat")["step_len"] <= LIMITS["step_len"][1])
        print(f"⑦ 连续成功 30 次 → 不越上限（{g.choose('flat')['step_len']}）")
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
