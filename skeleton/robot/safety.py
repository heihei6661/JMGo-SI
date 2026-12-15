# -*- coding: utf-8 -*-
"""safety.py —— 硬件级安全闸（P0）：限速/限力/工作空间/急停/锁存。

和 `diffusion_policy.verify_trajectory` 的分工：
  · 轨迹闸校验「这条计划合不合理」（规划层）；
  · 本闸校验「这条指令准不准下发」（执行层）——任何层绕过规划也躲不过它。

纪律：
  · 超限不是降级，是**拒绝下发**；
  · 触发后**锁存**（latched），必须人工 reset，不许自动恢复；
  · 急停标志（robot/ESTOP）优先级最高；
  · 校验是纯函数；锁存状态在 SafetyGate 里。
"""
from __future__ import annotations

import math
import os
import sys
from typing import Any

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import ops

LIMITS: dict[str, Any] = {
    "max_speed": 1.0,                 # m/s
    "max_force": 80.0,                # N
    "max_step": 0.5,                  # 单条指令最大位移（m）
    "workspace": (0.0, 10.0, 0.0, 10.0),
    "max_latency": 0.5,               # 单条指令允许耗时（s）
}

_REASON = {
    "ESTOP": "急停中",
    "OVER_SPEED": "超过限速",
    "OVER_FORCE": "超过限力",
    "OUT_OF_BOUNDS": "目标越出工作空间",
    "OVER_STEP": "单步超过限幅",
    "NON_FINITE": "指令含非法数值",
    "STALE_STATE": "现场状态过期",
}


def _num(x: Any, default: float = 0.0) -> float:
    try:
        return float(x)
    except Exception:
        return default


def vet(cmd: dict[str, Any], state: dict[str, Any] | None = None,
        limits: dict[str, Any] | None = None) -> dict[str, Any]:
    """纯校验：返回 {ok, code, reason, latency}。"""
    lim = dict(LIMITS if limits is None else limits)
    state = state or {}
    if ops.stopped():
        return {"ok": False, "code": "ESTOP", "reason": _REASON["ESTOP"]}

    speed = _num(cmd.get("speed", 0))
    force = _num(cmd.get("force", 0))
    if speed > _num(lim["max_speed"]):
        return {"ok": False, "code": "OVER_SPEED",
                "reason": f"{_REASON['OVER_SPEED']}：{speed} > {lim['max_speed']}"}
    if force > _num(lim["max_force"]):
        return {"ok": False, "code": "OVER_FORCE",
                "reason": f"{_REASON['OVER_FORCE']}：{force} > {lim['max_force']}"}

    goal = cmd.get("params", {}).get("goal")
    if goal is not None:
        try:
            gx, gy = float(goal[0]), float(goal[1])
        except Exception:
            return {"ok": False, "code": "NON_FINITE", "reason": _REASON["NON_FINITE"]}
        if not (math.isfinite(gx) and math.isfinite(gy)):
            return {"ok": False, "code": "NON_FINITE", "reason": _REASON["NON_FINITE"]}
        x0, x1, y0, y1 = lim["workspace"]
        if not (x0 <= gx <= x1 and y0 <= gy <= y1):
            return {"ok": False, "code": "OUT_OF_BOUNDS",
                    "reason": f"{_REASON['OUT_OF_BOUNDS']}：({gx},{gy})"}

    if cmd.get("step") is not None and _num(cmd["step"]) > _num(lim["max_step"]):
        return {"ok": False, "code": "OVER_STEP",
                "reason": f"{_REASON['OVER_STEP']}：{cmd['step']} > {lim['max_step']}"}

    ts = state.get("ts")
    if ts is not None:
        import time
        if time.time() - _num(ts) > _num(lim.get("state_max_age", 2.0)):
            return {"ok": False, "code": "STALE_STATE", "reason": _REASON["STALE_STATE"]}

    return {"ok": True, "code": None, "reason": "通过"}


class SafetyGate:
    """锁存式安全闸：一次否决，之后所有指令都被拒，直到人工 reset。"""

    def __init__(self, limits: dict[str, Any] | None = None):
        self.limits = dict(LIMITS if limits is None else limits)
        self.latched: str | None = None
        self.history: list[dict[str, Any]] = []

    def check(self, cmd: dict[str, Any], state: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.latched:
            return {"ok": False, "code": self.latched,
                    "reason": f"已锁存（{_REASON.get(self.latched, self.latched)}），需人工复位"}
        v = vet(cmd, state, self.limits)
        if not v["ok"]:
            self.latched = v["code"]
            self.history.append(v)
        return v

    def reset(self, human: bool = False) -> bool:
        """只有人显式复位才解除；程序不许自己 reset。"""
        if human is not True:
            return False
        self.latched = None
        ops.release()
        return True


if __name__ == "__main__":
    print("== 硬件级安全：限速/限力/工作空间/锁存/人工复位 ==")
    import tempfile
    old = ops.ESTOP
    fd, tmp = tempfile.mkstemp(); os.close(fd); os.remove(tmp)
    ops.ESTOP = tmp
    ok = []
    try:
        ok.append(vet({"skill": "navigate", "params": {"goal": (1, 1)}, "speed": 0.3})["ok"])
        print("① 正常指令 → 通过")

        ok.append(vet({"skill": "navigate", "speed": 5}, {})["code"] == "OVER_SPEED")
        print("② 超速 → OVER_SPEED（拒绝下发）")

        ok.append(vet({"skill": "pick", "force": 300}, {})["code"] == "OVER_FORCE")
        print("③ 超力 → OVER_FORCE")

        ok.append(vet({"skill": "navigate", "params": {"goal": (99, 1)}}, {})["code"] == "OUT_OF_BOUNDS")
        print("④ 越界 → OUT_OF_BOUNDS")

        g = SafetyGate()
        g.check({"skill": "navigate", "speed": 9}, {})
        blocked = g.check({"skill": "navigate", "params": {"goal": (1, 1)}, "speed": 0.2}, {})
        ok.append(blocked["code"] == "OVER_SPEED" and "锁存" in blocked["reason"])
        print("⑤ 触发后锁存 → 后续正常指令也被拒")

        ok.append((not g.reset()) and g.latched == "OVER_SPEED")
        ok.append(g.reset(human=True) and g.latched is None)
        print("⑥ 只有人工复位能解除（程序自复位无效）")

        ops.engage("测试急停")
        ok.append(vet({"skill": "navigate"}, {})["code"] == "ESTOP")
        print("⑦ 急停 → 一律 ESTOP（优先级最高）")
    finally:
        ops.release()
        ops.ESTOP = old
        if os.path.exists(tmp):
            os.remove(tmp)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
