# -*- coding: utf-8 -*-
"""recover.py —— 失败恢复（P1）：失败码 → 重试 / 换技能 / 安全停 / 问人。

纪律：
  · 缺观测（NO_POSE/NO_OBJECT）重试没用——直接问人补观测；
  · 安全类（ESTOP/SAFETY）立即停，不进策略；
  · 可重试类最多重试 2 次，超过就换技能；没有替代就停下来问人；
  · 同一失败反复出现 → 标 CONTRADICTION（不是「运气不好」）；
  · 决策是纯函数：给同样的 (code, attempts, alternatives) 得同样的动作。
"""
from __future__ import annotations

import os
import sys
from typing import Any

MAX_RETRY = 2

FATAL = {"ESTOP", "SAFETY", "FALL"}
NEED_HUMAN = {"NO_POSE", "NO_OBJECT", "NOT_HOLDING", "NO_STATE"}
RETRYABLE = {"COLLISION", "TIMEOUT", "GRIPPER_EMPTY", "DROP",
             "MISMATCH", "OUT_OF_BOUNDS", "PATH_BLOCKED", "GRIPPER_STUCK",
             "IMBALANCE"}

_REASON = {
    "COLLISION": "路径上有障碍",
    "TIMEOUT": "动作块内到不了目标",
    "GRIPPER_EMPTY": "夹爪没夹到",
    "DROP": "搬运中掉了",
    "MISMATCH": "现场状态与期望不符",
    "OUT_OF_BOUNDS": "越出工作空间",
    "NO_POSE": "缺位姿观测",
    "NO_OBJECT": "场景里没找到目标",
    "NOT_HOLDING": "手上没有物体",
    "NO_STATE": "读不到现场状态",
    "ESTOP": "急停被触发",
    "SAFETY": "安全闸否决",
}


def decide(code: str, attempts: int = 0,
           alternatives: list[str] | None = None) -> dict[str, Any]:
    """返回 {action, reason, code, attempts, next_attempts, self_state}。"""
    code = (code or "").upper()
    attempts = int(attempts or 0)
    alts = list(alternatives or [])

    if code in FATAL:
        return {"action": "stop", "reason": _REASON.get(code, code), "code": code,
                "attempts": attempts, "next_attempts": attempts,
                "self_state": "CONTRADICTION"}

    if code in NEED_HUMAN:
        return {"action": "ask_human", "reason": _REASON.get(code, code) + "，重试无意义",
                "code": code, "attempts": attempts, "next_attempts": attempts,
                "self_state": "GAP"}

    if code in RETRYABLE and attempts < MAX_RETRY:
        return {"action": "retry", "reason": _REASON.get(code, code) + f"，第 {attempts + 1} 次重试",
                "code": code, "attempts": attempts, "next_attempts": attempts + 1,
                "self_state": "GAP"}

    if alts:
        return {"action": "switch", "reason": _REASON.get(code, code) + f"，换技能 {alts[0]}",
                "code": code, "attempts": attempts, "next_attempts": 0,
                "alternative": alts[0], "self_state": "GAP"}

    return {"action": "ask_human",
            "reason": _REASON.get(code, code) + "，重试与换技能都无效",
            "code": code, "attempts": attempts, "next_attempts": attempts,
            "self_state": "CONTRADICTION" if attempts >= MAX_RETRY else "GAP"}


if __name__ == "__main__":
    print("== 失败恢复：重试 / 换技能 / 停 / 问人 ==")
    ok = []

    d = decide("COLLISION", 0)
    ok.append(d["action"] == "retry" and d["next_attempts"] == 1)
    print(f"① 碰撞第 1 次 → {d['action']}（{d['reason']}）")

    d = decide("COLLISION", 2, alternatives=["detour"])
    ok.append(d["action"] == "switch" and d["alternative"] == "detour")
    print(f"② 碰撞超过重试上限 → {d['action']} {d.get('alternative')}")

    d = decide("ESTOP", 0, alternatives=["detour"])
    ok.append(d["action"] == "stop")
    print(f"③ 急停 → {d['action']}（安全类不进策略）")

    d = decide("NO_POSE", 0)
    ok.append(d["action"] == "ask_human")
    print(f"④ 缺位姿 → {d['action']}（重试无意义）")

    d = decide("COLLISION", 2)
    ok.append(d["action"] == "ask_human" and d["self_state"] == "CONTRADICTION")
    print(f"⑤ 反复失败且无替代 → {d['action']}，自我状态 {d['self_state']}")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
