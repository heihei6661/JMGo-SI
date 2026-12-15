# -*- coding: utf-8 -*-
"""confirm.py —— 人机交接（P1）：要动手之前，先确认。

机器人不是聊天机器人：动作有物理后果。规则是设计给定的风险表 + 现场升级项：
  · 基础风险：navigate/prepare/push=low，pick/place/deliver=medium，verify=none；
  · 现场升级：人在附近 / 速度或力超过上限 / 首次运行 / 易碎品 → 升到 high；
  · low 直接放行；medium/high 需要一次人工确认（ask 回调返回 True）；
  · 急停状态下永远不放行。
确认记录可审计：返回 {allowed, risk, reason, confirmed}。
"""
from __future__ import annotations

import os
import sys
from typing import Any, Callable

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import ops

_BASE_RISK = {
    "navigate": "low", "prepare": "low", "push": "low",
    "pick": "medium", "place": "medium", "deliver": "medium",
    "verify": "none",
}
_ORDER = {"none": 0, "low": 1, "medium": 2, "high": 3}

# 设计给定的上限（机器人侧应覆盖成真实值）
SPEED_LIMIT = 1.0      # m/s
FORCE_LIMIT = 80.0     # N


def _escalate(risk: str, step: int = 1) -> str:
    inv = {v: k for k, v in _ORDER.items()}
    n = min(3, _ORDER.get(risk, 1) + step)
    return inv[n]


def risk_of(skill: str, ctx: dict[str, Any] | None = None) -> str:
    ctx = ctx or {}
    risk = _BASE_RISK.get(skill, "medium")
    if risk == "none":
        return risk
    if ctx.get("human_near"):
        risk = _escalate(risk, 2)      # 人在附近：低速也要升到 high
    try:
        if float(ctx.get("speed", 0)) > SPEED_LIMIT:
            risk = _escalate(risk, 1)
        if float(ctx.get("force", 0)) > FORCE_LIMIT:
            risk = _escalate(risk, 1)
    except Exception:
        pass
    if ctx.get("fragile") or ctx.get("first_run") or ctx.get("unknown_object"):
        risk = _escalate(risk, 1)
    return risk


def needs_confirm(skill: str, ctx: dict[str, Any] | None = None) -> bool:
    return _ORDER[risk_of(skill, ctx)] >= _ORDER["medium"]


def gate(skill: str, ctx: dict[str, Any] | None = None,
         ask: Callable[[str], bool] | None = None) -> dict[str, Any]:
    """返回 {allowed, risk, reason, confirmed}；ask 为人工确认回调。"""
    ctx = ctx or {}
    if ops.stopped():
        return {"allowed": False, "risk": "high", "reason": "急停中，禁止任何动作",
                "confirmed": False}
    risk = risk_of(skill, ctx)
    if _ORDER[risk] < _ORDER["medium"]:
        return {"allowed": True, "risk": risk, "reason": "低风险，直接放行",
                "confirmed": False}
    if ctx.get("confirmed") is True:
        return {"allowed": True, "risk": risk, "reason": "已有确认", "confirmed": True}
    reason = f"风险={risk}：{skill} 需要人工确认"
    if ask is not None:
        try:
            if ask(reason) is True:
                return {"allowed": True, "risk": risk,
                        "reason": "人工确认通过", "confirmed": True}
        except Exception:
            pass
    return {"allowed": False, "risk": risk, "reason": "未确认，动作不下发",
            "confirmed": False}


if __name__ == "__main__":
    print("== 人机交接：风险分级 + 确认门 ==")
    ok = []

    ok.append(gate("navigate", {"speed": 0.2})["allowed"])
    print("① 低速导航 → 直接放行")

    g = gate("pick", {})
    ok.append(not g["allowed"] and g["confirmed"] is False)
    print(f"② 抓取（中风险）无人确认 → {g['reason']}")

    g = gate("pick", {}, ask=lambda r: True)
    ok.append(g["allowed"] and g["confirmed"])
    print("③ 有确认回调 → 放行并留痕")

    g = gate("navigate", {"human_near": True})
    ok.append(not g["allowed"] and g["risk"] == "high")
    print(f"④ 人附近 → 升级为 {g['risk']}，必须确认")

    g = gate("navigate", {"speed": 0.2, "confirmed": True})
    ok.append(g["allowed"] and g["risk"] == "low")
    print("⑤ 低风险动作 → 直接放行（不要求 confirmed 标记）")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
