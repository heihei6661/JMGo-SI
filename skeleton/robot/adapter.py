# -*- coding: utf-8 -*-
"""adapter.py —— 硬件适配层（P0）：上层只认技能，下层只认指令。

一个适配器只做三件事：
    state()                       读现场状态（位姿/夹爪/急停/时间戳）
    execute(skill, params)        下发一个技能，返回结构化结果
    stop(reason)                  停机（安全路径，任何层都可调用）

实现：
  · SimAdapter      仿真（默认，离线可跑）
  · SerialAdapter   串口/JSON 行协议（pyserial 可选；没装就如实报不可用）
  · Ros2Adapter     ROS2（rclpy 可选；没装就如实报不可用）

纪律：适配器**不解释语义、不做恢复**；失败只回 code，由 robot/recover 决策。
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any, Protocol

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import ops
import sim


class AdapterUnavailable(RuntimeError):
    pass


class RobotAdapter(Protocol):
    def state(self) -> dict[str, Any]: ...
    def execute(self, skill: str, params: dict[str, Any]) -> dict[str, Any]: ...
    def stop(self, reason: str = "") -> dict[str, Any]: ...


class SimAdapter:
    """把 SimRobot 包成适配器（仿真/回归用）。"""

    kind = "sim"

    def __init__(self, robot: "sim.SimRobot | None" = None):
        self.robot = robot or sim.SimRobot()

    def state(self) -> dict[str, Any]:
        r = self.robot
        return {"pose": [str(r.pose[0]), str(r.pose[1])],
                "held": r.held, "steps": r.steps, "stopped": ops.stopped(),
                "ts": __import__("time").time()}

    def execute(self, skill: str, params: dict[str, Any]) -> dict[str, Any]:
        return self.robot.execute(skill, params)

    def stop(self, reason: str = "") -> dict[str, Any]:
        return ops.engage(reason or "adapter.stop", by="adapter")


class SerialAdapter:
    """串口 JSON 行协议：一行一条 {"cmd": "...", ...}，回一行 {"ok": ...}。

    协议是设计给定的最小约定；没装 pyserial 时构造就报 AdapterUnavailable，
    绝不假装能连。
    """

    kind = "serial"

    def __init__(self, port: str, baud: int = 115200, timeout: float = 0.2):
        try:
            import serial  # type: ignore
        except Exception as e:
            raise AdapterUnavailable(
                "未安装 pyserial：pip install pyserial（串口适配不可用，仿真仍可跑）") from e
        self.ser = serial.Serial(port, baud, timeout=timeout)

    def _rpc(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.ser.write((json.dumps(payload, ensure_ascii=False) + "\n").encode())
        line = self.ser.readline().decode("utf-8", "replace").strip()
        if not line:
            return {"ok": False, "code": "TIMEOUT"}
        try:
            return json.loads(line)
        except Exception:
            return {"ok": False, "code": "NO_STATE"}

    def state(self) -> dict[str, Any]:
        return self._rpc({"cmd": "state"})

    def execute(self, skill: str, params: dict[str, Any]) -> dict[str, Any]:
        return self._rpc({"cmd": "execute", "skill": skill, "params": params})

    def stop(self, reason: str = "") -> dict[str, Any]:
        try:
            return self._rpc({"cmd": "stop", "reason": reason})
        finally:
            ops.engage(reason or "serial.stop", by="adapter")


class Ros2Adapter:
    """ROS2 适配（可选）：把技能映射到话题/动作，不在这里做认知。"""

    kind = "ros2"

    def __init__(self, node: Any):
        try:
            import rclpy  # type: ignore  # noqa: F401
        except Exception as e:
            raise AdapterUnavailable(
                "未安装 rclpy：请先 source ROS2 环境（ROS2 适配不可用，仿真仍可跑）") from e
        self.node = node

    def state(self) -> dict[str, Any]:
        return {"ts": __import__("time").time(), "source": "ros2"}

    def execute(self, skill: str, params: dict[str, Any]) -> dict[str, Any]:
        return {"ok": False, "code": "NO_STATE",
                "note": "Ros2Adapter 是桥接骨架：在子类里把 skill 映射到 action/topic"}

    def stop(self, reason: str = "") -> dict[str, Any]:
        return ops.engage(reason or "ros2.stop", by="adapter")


def make(kind: str = "sim", **kw: Any) -> RobotAdapter:
    kind = (kind or "sim").lower()
    if kind == "sim":
        return SimAdapter(kw.get("robot"))
    if kind == "serial":
        return SerialAdapter(kw["port"], kw.get("baud", 115200))
    if kind == "ros2":
        return Ros2Adapter(kw.get("node"))
    raise AdapterUnavailable(f"未知适配器：{kind}")


if __name__ == "__main__":
    print("== 硬件适配层：技能 → 指令（仿真/串口/ROS2）==")
    ok = []

    a = make("sim")
    st = a.state()
    ok.append(st["pose"] == ["0", "0"])
    print(f"① 仿真适配器 → state={st['pose']}")

    r = a.execute("navigate", {"goal": (1, 0)})
    ok.append(r.get("ok") is True and a.state()["steps"] > 0)
    print(f"② 下发 navigate → ok={r.get('ok')}，步数 {a.state()['steps']}")

    r = a.execute("pick", {"object": "none"})
    ok.append(r.get("code") == "NO_OBJECT")
    print(f"③ 失败只回 code → {r.get('code')}")

    try:
        make("serial", port="/dev/null")
        ok.append(False)
    except AdapterUnavailable as e:
        ok.append("pyserial" in str(e))
    print("④ 串口未装 → 如实报不可用（不假装能连）")

    try:
        make("ros2", node=None)
        ok.append(False)
    except AdapterUnavailable as e:
        ok.append("rclpy" in str(e))
    print("⑤ ROS2 未装 → 如实报不可用")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
