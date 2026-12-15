# -*- coding: utf-8 -*-
"""sim.py —— 仿真评测（P2）：2D 占位机器人，跑通「技能→确认→执行→恢复→遥测」。

它不是真机，也不替代 ROS/Gazebo；它的作用是：
  · 把 P1 的技能/恢复/确认/状态估计串成闭环；
  · 给 P2 一个可复跑的**场景回归**（成功/碰撞/超时/急停/未确认）；
  · 失败路径比「跑通了」更有价值——碰撞/超时/急停都必须有确定结果。

坐标用精确有理数（Fraction），距离比较用平方，不做开方。
真机接入时只替换 `SimRobot.execute`，上层（确认/恢复/遥测）不用改。
"""
from __future__ import annotations

import json
import os
import sys
from fractions import Fraction
from typing import Any, Callable

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
for _p in (_HERE, os.path.join(_ROOT, "logic")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import confirm
import ops
import recover
import skills
import telemetry


def _fr(x: Any) -> Fraction:
    return x if isinstance(x, Fraction) else Fraction(str(x))


class SimRobot:
    """2D 点机器人：位姿、障碍、物体；执行技能返回结构化结果。"""

    def __init__(self, pose=(0, 0), obstacles=None, objects=None,
                 step=Fraction(1, 2), max_steps: int = 40,
                 bounds=(0, 10, 0, 10), goal_tol=Fraction(1, 2),
                 clearance=Fraction(1, 2)):
        self.pose = (_fr(pose[0]), _fr(pose[1]))
        self.obstacles = list(obstacles or [])
        self.objects = dict(objects or {})
        self.step = _fr(step)
        self.max_steps = int(max_steps)
        self.bounds = tuple(_fr(b) for b in bounds)
        self.goal_tol = _fr(goal_tol)
        self.clearance = _fr(clearance)
        self.held: str | None = None
        self.steps = 0

    # ---- 几何 ----
    def _dist2(self, a, b) -> Fraction:
        return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2

    def _hit(self) -> bool:
        for ob in self.obstacles:
            r = _fr(ob.get("r", 0)) + self.clearance
            if self._dist2(self.pose, (_fr(ob["x"]), _fr(ob["y"]))) < r * r:
                return True
        return False

    def _in_bounds(self) -> bool:
        x0, x1, y0, y1 = self.bounds
        return x0 <= self.pose[0] <= x1 and y0 <= self.pose[1] <= y1

    def _move_to(self, goal) -> dict[str, Any]:
        goal = (_fr(goal[0]), _fr(goal[1]))
        for _ in range(self.max_steps):
            if self._dist2(self.pose, goal) <= self.goal_tol ** 2:
                return {"ok": True, "at_goal": True}
            dx = goal[0] - self.pose[0]
            dy = goal[1] - self.pose[1]
            m = max(abs(dx), abs(dy))
            if m <= self.step:
                self.pose = goal
            else:
                self.pose = (self.pose[0] + dx * self.step / m,
                             self.pose[1] + dy * self.step / m)
            self.steps += 1
            if not self._in_bounds():
                return {"ok": False, "code": "OUT_OF_BOUNDS"}
            if self._hit():
                return {"ok": False, "code": "COLLISION"}
        if self._dist2(self.pose, goal) <= self.goal_tol ** 2:
            return {"ok": True, "at_goal": True}
        return {"ok": False, "code": "TIMEOUT"}

    # ---- 技能执行（真机只需替换这一个方法）----
    def execute(self, skill: str, params: dict[str, Any]) -> dict[str, Any]:
        if ops.stopped():
            return {"ok": False, "code": "ESTOP"}
        if skill == "navigate" or skill == "deliver":
            r = self._move_to(params.get("goal") or (0, 0))
            if r.get("ok") and skill == "deliver":
                self.held = None
            return r
        if skill == "prepare":
            return {"ok": True}
        if skill == "pick":
            obj = params.get("object")
            pos = self.objects.get(obj)
            if pos is None:
                return {"ok": False, "code": "NO_OBJECT"}
            if self._dist2(self.pose, (_fr(pos[0]), _fr(pos[1]))) > (self.goal_tol * 2) ** 2:
                return {"ok": False, "code": "NO_OBJECT"}
            self.held = obj
            return {"ok": True, "held": obj}
        if skill == "place":
            if not self.held:
                return {"ok": False, "code": "NOT_HOLDING"}
            dest = params.get("destination")
            if dest:
                r = self._move_to(dest)
                if not r.get("ok"):
                    return r
            self.held = None
            return {"ok": True, "at_destination": True}
        if skill == "push":
            return self._move_to(params.get("goal") or (0, 0))
        if skill == "verify":
            return {"ok": True, "matched": True}
        return {"ok": False, "code": "NO_STATE"}


def run_scenario(name: str, robot: SimRobot, plan: list[dict[str, Any]],
                 ctx: dict[str, Any] | None = None,
                 ask: Callable[[str], bool] | None = None,
                 alternatives: dict[str, list[str]] | None = None) -> dict[str, Any]:
    """执行一条技能序列：确认 → 执行 → 失败恢复；全程写遥测。"""
    ctx = dict(ctx or {})
    alternatives = alternatives or {}
    recovered = 0
    results = []
    for item in plan:
        skill = item["skill"]
        params = dict(item.get("params") or {})
        gate = confirm.gate(skill, dict(ctx, **params), ask=ask)
        if not gate["allowed"]:
            code = "ESTOP" if ops.stopped() else "NEED_CONFIRM"
            telemetry.record(name, skill, False, code=code, steps=robot.steps,
                             recovered=recovered)
            return {"name": name, "ok": False, "code": code,
                    "steps": robot.steps, "recovered": recovered,
                    "skills": results, "reason": gate["reason"]}
        attempts = 0
        while True:
            res = robot.execute(skill, params)
            if skills.success_of(skill, res):
                telemetry.record(name, skill, True, steps=robot.steps,
                                 recovered=recovered)
                results.append({"skill": skill, "ok": True})
                break
            code = res.get("code") or "NO_STATE"
            d = recover.decide(code, attempts, alternatives.get(skill))
            if d["action"] == "retry":
                attempts = d["next_attempts"]
                recovered += 1
                continue
            if d["action"] == "switch":
                telemetry.record(name, skill, False, code=code, steps=robot.steps,
                                 recovered=recovered)
                skill = d["alternative"]
                attempts = 0
                recovered += 1
                continue
            telemetry.record(name, skill, False, code=code, steps=robot.steps,
                             recovered=recovered)
            return {"name": name, "ok": False, "code": code,
                    "steps": robot.steps, "recovered": recovered,
                    "skills": results, "reason": d["reason"],
                    "self_state": d["self_state"]}
    return {"name": name, "ok": True, "code": None, "steps": robot.steps,
            "recovered": recovered, "skills": results}


def run_suite(ask: Callable[[str], bool] | None = None) -> dict[str, Any]:
    """四个场景：happy / collision / timeout / estop（+ 未确认）。"""
    ask = ask or (lambda _r: True)
    out = []

    # ① 正常：走到物体 → 抓 → 送到终点 → 放
    r1 = SimRobot(objects={"cup": (2, 0)})
    out.append(run_scenario("happy", r1, [
        {"skill": "navigate", "params": {"goal": (2, 0)}},
        {"skill": "pick", "params": {"object": "cup"}},
        {"skill": "navigate", "params": {"goal": (6, 4)}},
        {"skill": "place", "params": {"destination": (6, 4)}},
    ], ctx={"at_target": True, "held": "cup"}, ask=ask))

    # ② 碰撞：障碍正好在直线上
    r2 = SimRobot(obstacles=[{"x": 2, "y": 0, "r": 1}])
    out.append(run_scenario("collision", r2, [
        {"skill": "navigate", "params": {"goal": (5, 0)}},
    ], ask=ask))

    # ③ 超时：目标远、步数少
    r3 = SimRobot(max_steps=2)
    out.append(run_scenario("timeout", r3, [
        {"skill": "navigate", "params": {"goal": (9, 9)}},
    ], ask=ask))

    # ④ 急停：置标志后任何动作都被拒
    old = ops.ESTOP
    fd = os.path.join(_HERE, ".sim_estop_test")
    ops.ESTOP = fd
    try:
        ops.engage("回归测试", by="sim")
        r4 = SimRobot()
        out.append(run_scenario("estop", r4, [
            {"skill": "navigate", "params": {"goal": (1, 1)}},
        ], ask=ask))
    finally:
        ops.release()
        ops.ESTOP = old
        if os.path.exists(fd):
            os.remove(fd)

    # ⑤ 未确认：中风险动作，ask 拒绝
    r5 = SimRobot()
    out.append(run_scenario("need_confirm", r5, [
        {"skill": "pick", "params": {"object": "cup"}},
    ], ctx={"at_target": True}, ask=lambda _r: False))

    ok_n = sum(1 for x in out if x["ok"])
    return {"scenarios": out, "runs": len(out), "success": ok_n,
            "success_rate": f"{ok_n}/{len(out)}",
            "collisions": sum(1 for x in out if x["code"] == "COLLISION"),
            "recovered": sum(int(x["recovered"]) for x in out)}


if __name__ == "__main__":
    print("== 仿真评测：技能→确认→执行→恢复→遥测 ==")
    import tempfile
    old_log = telemetry.LOG
    fd, tmp = tempfile.mkstemp(); os.close(fd); os.remove(tmp)
    telemetry.LOG = tmp
    ok = []
    try:
        r = run_suite()
        by = {x["name"]: x for x in r["scenarios"]}
        ok.append(by["happy"]["ok"])
        print(f"① happy → ok={by['happy']['ok']}，{by['happy']['steps']} 步")
        ok.append((not by["collision"]["ok"]) and by["collision"]["code"] == "COLLISION"
                  and by["collision"]["recovered"] >= 1)
        print(f"② collision → {by['collision']['code']}，恢复 {by['collision']['recovered']} 次")
        ok.append((not by["timeout"]["ok"]) and by["timeout"]["code"] == "TIMEOUT")
        print(f"③ timeout → {by['timeout']['code']}")
        ok.append((not by["estop"]["ok"]) and by["estop"]["code"] == "ESTOP")
        print(f"④ estop → {by['estop']['code']}（0 步，动作没下发）")
        ok.append((not by["need_confirm"]["ok"]) and by["need_confirm"]["code"] == "NEED_CONFIRM")
        print(f"⑤ need_confirm → {by['need_confirm']['code']}")
        st = telemetry.stats()
        ok.append(st["runs"] >= 6 and st["success"] >= 1)
        print(f"⑥ 遥测 → {st['runs']} 次执行，成功率 {st['success_rate']}")
        json.dumps(r, ensure_ascii=False)
        ok.append(True)
        print("⑦ 结果可 JSON 序列化")
    finally:
        telemetry.LOG = old_log
        if os.path.exists(tmp):
            os.remove(tmp)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
