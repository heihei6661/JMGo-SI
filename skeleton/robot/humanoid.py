# -*- coding: utf-8 -*-
"""humanoid.py —— 人形机体（P0 扩展）：重心/支撑面 + 步态 + 失稳/跌倒处理。

边界（如实）：
  · 本模块做**监督层**能做的事：重心投影、支撑多边形、迈步规划、失稳判定、
    跌倒后的安全动作（坐下/撑住/急停）；
  · **不做**全身力矩分配（WBC）——那要外部控制器。接口留在这里：
    `WbcBackend.step(target, duration)` / `brace()` / `sit()`；
  · 内置 `SimWbc` 是运动学替身，用来跑回归，不是真机平衡控制器。

坐标：2D 平面（x 前, y 左），质量 kg，长度 m，全部精确有理数。
"""
from __future__ import annotations

import os
import sys
from fractions import Fraction
from typing import Any, Protocol

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import affect
import behavior
import feedback
import gait
import ops

# 默认身体段：质量 kg + 相对基座的位置（x, y）
BODY = (
    {"name": "躯干", "m": 40, "p": (0, 0)},
    {"name": "头", "m": 5, "p": ("1/50", 0)},
    {"name": "左臂", "m": 4, "p": (0, "1/4")},
    {"name": "右臂", "m": 4, "p": (0, "-1/4")},
    {"name": "左腿", "m": 10, "p": (0, "1/10")},
    {"name": "右腿", "m": 10, "p": (0, "-1/10")},
)
# 支撑面：双脚外接矩形（y 方向宽 = 两脚间距 + 脚宽；x 方向长 = 脚长）
STANCE = {"x_half": Fraction(1, 8), "y_half": Fraction(3, 10)}


def _fr(x: Any) -> Fraction:
    return x if isinstance(x, Fraction) else Fraction(str(x))


def com_of(body=BODY) -> tuple[Fraction, Fraction]:
    """重心：Σ(m·p) / Σm（精确有理数）。"""
    total = sum(_fr(s["m"]) for s in body)
    cx = sum(_fr(s["m"]) * _fr(s["p"][0]) for s in body) / total
    cy = sum(_fr(s["m"]) * _fr(s["p"][1]) for s in body) / total
    return cx, cy


def margin_of(point, stance=None) -> Fraction:
    """重心到支撑面边界的最小距离；负数表示在支撑面外（会倒）。"""
    st = dict(STANCE if stance is None else stance)
    x, y = _fr(point[0]), _fr(point[1])
    xh, yh = _fr(st["x_half"]), _fr(st["y_half"])
    inside = min(xh - abs(x), yh - abs(y))
    if inside >= 0:
        return inside
    # 在界外：返回最接近边的负距离
    return -max(abs(x) - xh, abs(y) - yh)


def balanced(point, stance=None) -> bool:
    return margin_of(point, stance) >= 0


def lean(body=BODY, dx: Any = 0, dy: Any = 0) -> tuple[Fraction, Fraction]:
    """把整个人平移（模拟前倾/侧倾），用于失稳测试。"""
    moved = tuple(dict(s, p=(_fr(s["p"][0]) + _fr(dx), _fr(s["p"][1]) + _fr(dy)))
                  for s in body)
    return com_of(moved)


def footstep_count(distance: Any, step_len: Any = Fraction(2, 5)) -> int:
    d = abs(_fr(distance))
    s = _fr(step_len)
    if s <= 0:
        return 0
    n = int(d // s)
    return n if d % s == 0 else n + 1


class WbcBackend(Protocol):
    """外部全身控制器要实现的三个动作。"""
    def step(self, target: tuple[float, float], duration: float = 0.5) -> dict[str, Any]: ...
    def brace(self) -> dict[str, Any]: ...
    def sit(self) -> dict[str, Any]: ...
    def state(self) -> dict[str, Any]: ...


class SimWbc:
    """运动学替身：会走、会失稳、会跌倒（用于回归）。"""

    def __init__(self, pose=(0, 0), stable: bool = True, fall_at: int | None = None):
        self.pose = (_fr(pose[0]), _fr(pose[1]))
        self.stable = stable
        self.fall_at = fall_at
        self.steps = 0
        self.mode = "stand"

    def state(self) -> dict[str, Any]:
        c = com_of()
        return {"pose": [str(self.pose[0]), str(self.pose[1])],
                "com": [str(c[0]), str(c[1])],
                "stance": dict(STANCE), "mode": self.mode,
                "balanced": balanced(c), "steps": self.steps}

    def step(self, target, duration: float = 0.5, step: Any = None) -> dict[str, Any]:
        if not self.stable:
            return {"ok": False, "code": "IMBALANCE"}
        if self.fall_at is not None and self.steps >= self.fall_at:
            self.mode = "fallen"
            return {"ok": False, "code": "FALL"}
        tx, ty = _fr(target[0]), _fr(target[1])
        dx, dy = tx - self.pose[0], ty - self.pose[1]
        m = max(abs(dx), abs(dy))
        step = _fr(step) if step is not None else Fraction(2, 5)
        self.pose = (tx, ty) if m <= step else (
            self.pose[0] + dx * step / m, self.pose[1] + dy * step / m)
        self.steps += 1
        return {"ok": True, "pose": [str(self.pose[0]), str(self.pose[1])]}

    def brace(self) -> dict[str, Any]:
        self.mode = "brace"
        return {"ok": True, "mode": self.mode}

    def sit(self) -> dict[str, Any]:
        self.mode = "sit"
        return {"ok": True, "mode": self.mode}


class HumanoidAdapter:
    """把 WBC 后端包成标准适配器：state / execute / stop。"""

    kind = "humanoid"

    def __init__(self, wbc: WbcBackend | None = None, step_len: Any = None,
                 gait_book: gait.GaitBook | None = None, terrain: str = "flat"):
        self.wbc = wbc or SimWbc()
        self.gait = gait_book or gait.GaitBook()
        self.terrain = terrain or "flat"
        self.step_len = _fr(step_len) if step_len is not None else self.gait.choose(self.terrain)["step_len"]

    def state(self) -> dict[str, Any]:
        st = self.wbc.state()
        st["stopped"] = ops.stopped()
        st["gait"] = {k: str(v) for k, v in self.gait.choose(self.terrain).items()}
        st["terrain"] = self.terrain
        return st

    def _go(self, goal) -> dict[str, Any]:
        """直线分步走；每一步先判重心，再让 WBC 按当前步态走一步。"""
        goal = (_fr(goal[0]), _fr(goal[1]))
        step_len = self.gait.choose(self.terrain)["step_len"]
        steps = 0
        while steps < 200:
            st = self.wbc.state()
            c = st.get("com")
            if c is not None and not balanced((_fr(c[0]), _fr(c[1])), st.get("stance")):
                self.wbc.brace()
                return {"ok": False, "code": "IMBALANCE"}
            pose = st.get("pose") or ["0", "0"]
            dist = max(abs(goal[0] - _fr(pose[0])), abs(goal[1] - _fr(pose[1])))
            if dist <= step_len:
                break
            r = self.wbc.step(goal, step=step_len)
            if not r.get("ok"):
                return r
            steps += 1
        return {"ok": True, "at_goal": True, "steps": steps}

    def execute(self, skill: str, params: dict[str, Any]) -> dict[str, Any]:
        if ops.stopped():
            return {"ok": False, "code": "ESTOP"}
        if skill in ("navigate", "deliver"):
            r = self._go(params.get("goal") or (0, 0))
            outcome = ("ok" if r.get("ok") else
                       "fall" if r.get("code") == "FALL" else
                       "imbalance" if r.get("code") == "IMBALANCE" else None)
            if outcome:
                self.gait.record(self.terrain, outcome, steps=int(r.get("steps") or 0))
            if r.get("ok") and skill == "deliver":
                return {"ok": True, "at_goal": True, "steps": r.get("steps", 0)}
            return r
        if skill == "prepare":
            return {"ok": True}
        if skill == "react":
            # 动作反馈公理：堵转 / IMU / 视觉 / 碰撞 四类事件 → 统一裁决
            t = params.get("type")
            if t == "stall":
                r = feedback.on_stall(
                    params.get("joint") or "unknown",
                    params.get("direction") or "unknown",
                    context=params.get("context") or "unknown",
                    force=params.get("force"),
                    object_name=params.get("object"),
                    grasp_hic=params.get("grasp_hic"),
                    obstacle=params.get("obstacle"))
            elif t == "imu":
                r = feedback.on_imu(params.get("offset", 0))
            elif t == "vision":
                r = feedback.on_vision(params.get("delta") or (0, 0),
                                       reachable=params.get("reachable", True))
            elif t == "collision":
                r = feedback.on_collision(params.get("obstacle") or "未知障碍",
                                          params.get("joint") or "unknown")
            else:
                return {"ok": False, "code": "NO_STATE"}
            if r.get("stop_all"):
                self.wbc.brace()          # 安全中断：先稳住机身
            return {"ok": True, **r}
        if skill == "posture":
            # 拟人态行为公理：执行前过软限/自碰撞/重心/HIC 四道闸
            st = self.wbc.state()
            com = st.get("com")
            margin = (margin_of((_fr(com[0]), _fr(com[1])), st.get("stance"))
                      if com is not None else Fraction(1, 2))
            allow, why, pose = behavior.govern(
                params.get("posture") or "STAND",
                params.get("com_margin", margin),
                params.get("hic", Fraction(4, 5)),
                params.get("familiarity", 0),
                imu_ok=(st.get("mode") != "fallen"))
            if not allow:
                return {"ok": False, "code": "POSTURE_REJECTED", "reason": why}
            return {"ok": True, "posture": params.get("posture"),
                    "pose": {k: str(v) for k, v in pose.items() if k not in ("risk", "lying", "asym")},
                    "reason": why}
        if skill in ("pick", "place", "push"):
            st = self.wbc.state()
            if st.get("mode") == "fallen":
                return {"ok": False, "code": "FALL"}
            if skill == "pick":
                # 抓取协同：先转头识别（HIC 闸）→ 按高度弯/蹲 → 弯臂伸出 → 到位开合
                plan = behavior.plan_grasp(
                    params.get("height", Fraction(1, 2)),
                    params.get("hic", Fraction(4, 5)),
                    params.get("familiarity", 0),
                    params.get("familiar_object", False))
                if not plan.get("ok"):
                    return {"ok": False, "code": "LOW_HIC", "reason": plan.get("reason")}
                # 公理6：规划前查经验库，撞过的障碍提前规避
                pre = feedback.precheck(plan, joint="elbow")
                out = {"ok": True, "held": params.get("object") or "object",
                       "stance": plan["stance"],
                       "steps": [s["action"] for s in plan["steps"]]}
                if pre.get("adjust") != "none":
                    out["avoid"] = pre["reason"]
                    out["speed_factor"] = str(pre["speed_factor"])
                return out
            if skill == "place":
                return {"ok": True, "at_destination": True}
            return {"ok": True}
        if skill == "verify":
            return {"ok": True, "matched": True}
        return {"ok": False, "code": "NO_STATE"}

    def say(self, text, pace=None, user_state=None):
        """说话：按用户状态自动选语速；A0 在 speech 层会再拦一次。"""
        if not hasattr(self, "_speaker"):
            import speech
            self._speaker = speech.Speaker()
        if pace is None and user_state:
            try:
                pace = affect.adapt(user_state).get("pace", "normal")
            except Exception:
                pace = "normal"
        return self._speaker.say(text, pace=pace or "normal")

    def listen(self, **kw):
        """听一句（ASR）：返回 {"text", "seconds", ...}；没麦克风/模型会如实报错。"""
        import ear
        text, info = ear.listen(**kw)
        return {"text": text, **info}

    def hush(self):
        """打断说话（用户开口/急停时调用）。"""
        if hasattr(self, "_speaker"):
            return self._speaker.stop()
        return {"ok": True, "stopped": False}

    def perceive_user(self, signals, user_id="default"):
        """人机交互：推断用户状态（推断不是事实）→ 只调交互与安全。"""
        st = affect.observe(signals, user_id=user_id)
        affect.update_baseline(user_id, st)        # 只存聚合统计
        act = affect.adapt(st)
        gate = affect.safety_gate(
            st, obstacle_near=bool(signals.get("obstacle_near")))
        rel = affect.relative(user_id, st)
        return {"state": st, "adapt": act, "safety": gate,
                "relative": None if rel is None else {k: str(v) for k, v in rel.items()},
                "inference": True}

    def stop(self, reason: str = "") -> dict[str, Any]:
        try:
            self.wbc.sit()
        finally:
            ops.engage(reason or "humanoid.stop", by="adapter")
        return {"ok": True, "mode": "sit"}


def recover_code(code: str) -> str:
    """人形专属失败码归一：失稳可重试，跌倒直接停。"""
    c = (code or "").upper()
    if c == "FALL":
        return "ESTOP"
    return c


if __name__ == "__main__":
    print("== 人形：重心/支撑面/步态/失稳/跌倒 ==")
    ok = []

    c = com_of()
    ok.append(balanced(c))
    print(f"① 默认站姿重心 {c[0]},{c[1]} → 在支撑面内，margin={margin_of(c)}")

    c2 = lean(dx=1)
    ok.append(not balanced(c2))
    print(f"② 前倾 1m → 重心出界，margin={margin_of(c2)}（会倒）")

    ok.append(footstep_count(1) == 3 and footstep_count(Fraction(4, 5)) == 2)
    print("③ 步态规划 → 1m 需 3 步，0.8m 需 2 步")

    import tempfile
    fd, tmp_gait = tempfile.mkstemp(suffix=".json"); os.close(fd); os.remove(tmp_gait)
    gb = gait.GaitBook(tmp_gait)
    old = ops.ESTOP
    fd = os.path.join(_HERE, ".humanoid_estop_test")
    ops.ESTOP = fd
    try:
        a = HumanoidAdapter(gait_book=gb)
        r = a.execute("navigate", {"goal": (1, 0)})
        ok.append(r.get("ok") and a.state()["balanced"])
        ok.append(gb.stats().get("flat", {}).get("ok", 0) >= 1)
        print(f"④ 正常行走 1m → ok={r.get('ok')}，步数 {r.get('steps')}，步态已记账")

        a2 = HumanoidAdapter(SimWbc(stable=False), gait_book=gb)
        r2 = a2.execute("navigate", {"goal": (1, 0)})
        ok.append((not r2.get("ok")) and r2.get("code") == "IMBALANCE")
        ok.append(gb.stats().get("flat", {}).get("fail", 0) >= 1)
        print(f"⑤ 失稳 → {r2.get('code')}（步态收步已记账）")

        a3 = HumanoidAdapter(SimWbc(fall_at=2), gait_book=gb)
        r3 = a3.execute("navigate", {"goal": (5, 0)})
        ok.append((not r3.get("ok")) and r3.get("code") == "FALL")
        print(f"⑥ 跌倒 → {r3.get('code')}（直接转急停，不进重试）")

        a3.stop("跌倒测试")
        ok.append(ops.stopped() and a3.wbc.state()["mode"] == "sit")
        print("⑦ 停止 → 先坐下再置急停（不硬撑）")
    finally:
        ops.release()
        ops.ESTOP = old
        for _p in (fd, tmp_gait):
            if os.path.exists(_p):
                os.remove(_p)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
