# -*- coding: utf-8 -*-
"""skills.py —— 技能层（P1）：任务拆解与轨迹之间的一层。

为什么需要它：
  task_axiom 给的是「定位→接近→准备→执行→校验→交付」；
  diffusion_policy 只认 start/goal/障碍。
  中间缺一层「技能」——每个技能有前置条件、参数、成功判据、失败码。
  认知层只认技能名与结果，不认关节；硬件只认技能参数，不认公理。

协议（执行层实现，本模块不含硬件）：
    adapter.execute(skill: str, params: dict) -> {"ok": bool, "code": str|None, "state": {...}}

技能表是设计给定（不是从语料学的）；新增技能 = 登记一行，不改认知层。
"""
from __future__ import annotations

import os
import sys
from typing import Any

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
for _p in (os.path.join(_ROOT, "logic"),):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# 技能登记表：前置上下文键 / 参数 / 成功判据 / 可能的失败码
SKILLS: dict[str, dict[str, Any]] = {
    "navigate": {
        "requires": ("pose",),
        "params": ("goal",),
        "success": "到点容差内（goal_tol）",
        "codes": ("NO_POSE", "COLLISION", "TIMEOUT", "OUT_OF_BOUNDS", "ESTOP"),
    },
    "prepare": {
        "requires": (),
        "params": (),
        "success": "夹爪清空、路径可用",
        "codes": ("GRIPPER_STUCK", "PATH_BLOCKED", "ESTOP"),
    },
    "pick": {
        "requires": ("at_target",),
        "params": ("object",),
        "success": "物体已在夹爪（held=object）",
        "codes": ("NO_OBJECT", "GRIPPER_EMPTY", "DROP", "ESTOP"),
    },
    "place": {
        "requires": ("held",),
        "params": ("destination",),
        "success": "物体脱离夹爪且位于目的地容差内",
        "codes": ("NOT_HOLDING", "DROP", "OUT_OF_BOUNDS", "ESTOP"),
    },
    "push": {
        "requires": ("pose",),
        "params": ("object", "goal"),
        "success": "物体位移达到预期",
        "codes": ("NO_OBJECT", "COLLISION", "TIMEOUT", "ESTOP"),
    },
    "verify": {
        "requires": (),
        "params": ("expect",),
        "success": "现场状态与期望一致",
        "codes": ("MISMATCH", "NO_STATE", "ESTOP"),
    },
    "deliver": {
        "requires": ("held", "pose"),
        "params": ("destination",),
        "success": "物体送到交付点",
        "codes": ("TIMEOUT", "COLLISION", "DROP", "ESTOP"),
    },
}

# task_axiom 的步骤 kind → 技能；act 再按动作细分
_KIND_SKILL = {
    "locate": "navigate",
    "approach": "navigate",
    "prepare": "prepare",
    "verify": "verify",
    "deliver": "deliver",
}
_ACT_SKILL = {
    "grasp": "pick",
    "pick": "pick",
    "place": "place",
    "bring": "place",
    "move": "place",
    "push": "push",
    "followup": "push",
}


def get(name: str) -> dict[str, Any]:
    if name not in SKILLS:
        raise KeyError(f"未登记的技能：{name}")
    return SKILLS[name]


def missing_context(skill: str, ctx: dict[str, Any]) -> list[str]:
    """前置条件缺哪些（缺了就不许下发，交给恢复层问人/补观测）。"""
    need = get(skill)["requires"]
    return [k for k in need if ctx.get(k) in (None, False)]


def plan_steps(plan: dict[str, Any], ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """把 task_axiom 的步骤映射成技能序列（确定性，不猜语义）。"""
    seq: list[dict[str, Any]] = []
    for st in plan.get("steps") or []:
        kind = st.get("kind")
        goal = st.get("goal") or {}
        if kind == "act":
            skill = _ACT_SKILL.get(goal.get("action"), "push")
            params = {"object": goal.get("object")}
            if goal.get("destination"):
                params["destination"] = goal["destination"]
        else:
            skill = _KIND_SKILL.get(kind)
            params = {}
            if skill == "navigate":
                params = {"goal": ctx.get("goal") or goal.get("object") or goal.get("place")}
            if skill == "verify":
                params = {"expect": ctx.get("expect") or goal.get("expect")}
        if not skill:
            continue
        seq.append({
            "skill": skill,
            "step": st,
            "params": params,
            "missing": missing_context(skill, dict(ctx, **params)),
            "status": "todo",
        })
    return seq


def success_of(skill: str, result: dict[str, Any]) -> bool:
    """技能成功判据（统一入口，执行层不许自报成功）。"""
    if not isinstance(result, dict):
        return False
    if result.get("ok") is not True:
        return False
    if skill == "navigate":
        return result.get("at_goal") is True
    if skill == "pick":
        return bool(result.get("held"))
    if skill == "place":
        return result.get("held") in (None, "") and result.get("at_destination") is True
    if skill == "verify":
        return result.get("matched") is True
    return True


def all_codes() -> set[str]:
    out = set()
    for v in SKILLS.values():
        out.update(v["codes"])
    return out


if __name__ == "__main__":
    print("== 技能层：任务步骤 → 技能序列（前置条件/参数/失败码）==")
    import task_axiom as TASK

    plan = TASK.decompose("把桌上的杯子拿过来", {"target_pose_known": True, "at_target": True})
    seq = plan_steps(plan, {"goal": [1, 1], "at_target": True})
    print("步骤 →", [(x["skill"], x["missing"]) for x in seq])

    ok = []
    ok.append([x["skill"] for x in seq] == ["pick", "verify", "deliver"])
    print("① 抓取任务 → pick / verify / deliver")

    ok.append(SKILLS["pick"]["codes"][0] == "NO_OBJECT")
    ok.append(missing_context("pick", {}) == ["at_target"])
    print("② 缺前置条件 → 不许下发（pick 需要 at_target）")

    ok.append(success_of("pick", {"ok": True, "held": "cup"}))
    ok.append(not success_of("pick", {"ok": True, "held": ""}))
    print("③ 成功判据统一 → 不是执行层自报 ok")

    import json
    json.dumps(seq, ensure_ascii=False)
    ok.append(True)
    print("④ 技能序列可 JSON 序列化")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
