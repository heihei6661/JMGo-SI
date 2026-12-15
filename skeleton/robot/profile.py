# -*- coding: utf-8 -*-
"""profile.py —— 机体画像（P0）：同一套认知层，三种身体。

定位：认知层（世界模型/元认知/恢复/安全）是共用的；
身体差异只体现在三张表：**能做什么技能、有什么传感器、边界在哪**。

三种画像：
  · base      移动底盘：能走，不能抓；安全重点是速度/人距/急停；
  · arm       机械臂：能抓放，不能走；安全重点是关节限位/力矩/工作空间；
  · humanoid  人形：能走能抓，但**还差全身平衡/重心控制**——本框架只做到
              决策/安全/恢复，底层全身控制要外部控制器实现（adapter 后面挂）。

纪律：画像不是宣传语——`supports()` 只认登记过的技能；缺的如实报缺。
"""
from __future__ import annotations

from typing import Any

PROFILES: dict[str, dict[str, Any]] = {
    "base": {
        "name": "移动底盘",
        "dof": 3,
        "capabilities": ("wheels", "camera", "imu"),
        "skills": ("navigate", "prepare", "verify", "deliver"),
        "sensors": ("lidar", "odom", "imu"),
        "limits": {"max_speed": 1.0, "max_force": 0.0,
                   "workspace": (0.0, 50.0, 0.0, 50.0), "max_latency": 0.5},
        "ready": True,
        "missing": (),
    },
    "arm": {
        "name": "机械臂",
        "capabilities": ("arms", "gripper", "camera"),
        "dof": 6,
        "skills": ("prepare", "pick", "place", "push", "verify"),
        "sensors": ("rgbd", "force_torque"),
        "limits": {"max_speed": 0.5, "max_force": 80.0,
                   "workspace": (0.0, 1.0, -0.3, 0.3), "max_latency": 0.2},
        "ready": True,
        "missing": (),
    },
    "humanoid": {
        "name": "人形",
        "dof": 24,
        "capabilities": ("legs", "arms", "head", "gripper", "imu", "camera", "mic"),
        "skills": ("navigate", "prepare", "pick", "place", "push", "verify",
                   "deliver", "posture"),
        "sensors": ("rgbd", "imu", "force_torque", "joint_encoders"),
        "limits": {"max_speed": 1.2, "max_force": 120.0,
                   "workspace": (0.0, 20.0, 0.0, 20.0), "max_latency": 0.1},
        "ready": True,
        "missing": (),
        "external": ("WBC 后端（仿真已内置 SimWbc）",),
    },
}


def get(name: str) -> dict[str, Any]:
    if name not in PROFILES:
        raise KeyError(f"未知机体：{name}")
    return PROFILES[name]


def supports(profile: str | dict[str, Any], skill: str) -> bool:
    p = get(profile) if isinstance(profile, str) else profile
    return skill in p.get("skills", ())


def validate(profile: str | dict[str, Any]) -> list[str]:
    """画像自检：缺 limits/workspace/技能表 → 不许上真机。"""
    p = get(profile) if isinstance(profile, str) else profile
    errs = []
    for k in ("skills", "sensors", "limits", "ready"):
        if k not in p:
            errs.append(f"缺 {k}")
    lim = p.get("limits") or {}
    for k in ("max_speed", "max_force", "workspace", "max_latency"):
        if k not in lim:
            errs.append(f"limits 缺 {k}")
    if not isinstance(lim.get("workspace"), (list, tuple)) or len(lim.get("workspace") or []) != 4:
        errs.append("workspace 必须是 (x0,x1,y0,y1)")
    if p.get("ready") is not True and not p.get("missing"):
        errs.append("未就绪但没写缺什么")
    return errs


def limits_of(profile: str | dict[str, Any]) -> dict[str, Any]:
    p = get(profile) if isinstance(profile, str) else profile
    return dict(p.get("limits") or {})


def describe(profile: str | dict[str, Any]) -> str:
    p = get(profile) if isinstance(profile, str) else profile
    state = "可上真机" if p.get("ready") else ("未就绪：缺 " + "、".join(p.get("missing") or []))
    if p.get("external"):
        state += "（真机需接：" + "、".join(p["external"]) + "）"
    return (f"{p['name']} · {p['dof']} DoF · 技能 {', '.join(p['skills'])}\n"
            f"  传感器 {', '.join(p['sensors'])}\n"
            f"  边界 {p['limits']['workspace']} · 限速 {p['limits']['max_speed']} m/s"
            f" · 限力 {p['limits']['max_force']} N\n"
            f"  {state}")


if __name__ == "__main__":
    print("== 机体画像：移动底盘 / 机械臂 / 人形 ==")
    ok = []

    ok.append(supports("base", "navigate") and not supports("base", "pick"))
    print("① 底盘 → 能走不能抓")

    ok.append(supports("arm", "pick") and not supports("arm", "navigate"))
    print("② 机械臂 → 能抓不能走")

    ok.append(supports("humanoid", "navigate") and supports("humanoid", "pick"))
    print("③ 人形 → 能走能抓")

    ok.append(PROFILES["humanoid"]["ready"] is True
              and any("WBC" in x for x in PROFILES["humanoid"].get("external", ())))
    print("④ 人形 → 框架就绪（真机需接 WBC 后端；仿真已内置 SimWbc）")

    ok.append(validate("base") == [] and validate("arm") == [])
    print("⑤ 画像自检 → 底盘/机械臂通过")

    bad = dict(PROFILES["arm"])
    bad["limits"] = {"max_speed": 0.5}
    ok.append(bool(validate(bad)))
    print(f"⑥ 缺边界 → 不许上真机：{validate(bad)[0]}")

    print("\n" + describe("base"))
    print(describe("humanoid"))

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
