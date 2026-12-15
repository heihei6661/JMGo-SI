# -*- coding: utf-8 -*-
"""frames.py —— 坐标系与标定（P0）：位姿、手眼、单位、工作空间。

机器人出错的一大来源不是“想错了”，是**坐标系用错了**：
相机系 / 基座系 / 工具系混用，毫米当米，角度当弧度。
本模块只做三件事：变换、校验、标定文件读写；不猜、不自动补偿。

约定：
  · 位姿 = {"x": 米, "y": 米, "theta": 弧度}（2D 平面，够覆盖底盘/桌面臂）；
  · 变换 compose(A, B) = 先 B 后 A（A 在父系，B 在子系）；
  · 标定文件是 JSON：base_from_camera / tool_from_camera / workspace；
  · 旋转用 math（浮点）——几何量允许浮点；**判定**（是否在工作空间）用容差比较。
"""
from __future__ import annotations

import json
import math
import os
from typing import Any

_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CALIB = os.path.join(_HERE, "calib.json")


def pose(x: float = 0.0, y: float = 0.0, theta: float = 0.0) -> dict[str, float]:
    return {"x": float(x), "y": float(y), "theta": float(theta)}


def mm_to_m(v: float) -> float:
    return float(v) / 1000.0


def deg_to_rad(v: float) -> float:
    return float(v) * math.pi / 180.0


def rad_to_deg(v: float) -> float:
    return float(v) * 180.0 / math.pi


def compose(a: dict[str, float], b: dict[str, float]) -> dict[str, float]:
    """a 在父系，b 在 a 系；返回 b 在父系的位姿。"""
    c, s = math.cos(a["theta"]), math.sin(a["theta"])
    return {
        "x": a["x"] + c * b["x"] - s * b["y"],
        "y": a["y"] + s * b["x"] + c * b["y"],
        "theta": a["theta"] + b["theta"],
    }


def inverse(a: dict[str, float]) -> dict[str, float]:
    c, s = math.cos(a["theta"]), math.sin(a["theta"])
    return {
        "x": -(c * a["x"] + s * a["y"]),
        "y": -(-s * a["x"] + c * a["y"]),
        "theta": -a["theta"],
    }


def apply(t: dict[str, float], p: tuple[float, float]) -> tuple[float, float]:
    """把子系坐标点 p 变换到父系。"""
    c, s = math.cos(t["theta"]), math.sin(t["theta"])
    return (t["x"] + c * p[0] - s * p[1],
            t["y"] + s * p[0] + c * p[1])


def hand_eye(camera_point: tuple[float, float],
             base_from_camera: dict[str, float]) -> tuple[float, float]:
    """相机系坐标 → 基座系（手眼标定的唯一入口）。"""
    return apply(base_from_camera, camera_point)


def in_workspace(p: tuple[float, float], bounds: tuple[float, float, float, float],
                 tol: float = 0.0) -> bool:
    x0, x1, y0, y1 = bounds
    return (x0 - tol) <= p[0] <= (x1 + tol) and (y0 - tol) <= p[1] <= (y1 + tol)


def close(a: tuple[float, float], b: tuple[float, float], tol: float = 1e-6) -> bool:
    return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol


def load_calib(path: str | None = None) -> dict[str, Any]:
    """读标定；缺关键项就报错（不许带着默认值上真机）。"""
    path = path or DEFAULT_CALIB
    if not os.path.exists(path):
        raise FileNotFoundError(f"标定文件不存在：{path}（真机接入前必须标定）")
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    for k in ("base_from_camera", "workspace", "units"):
        if k not in d:
            raise ValueError(f"标定缺项：{k}")
    for k in ("x", "y", "theta"):
        if k not in d["base_from_camera"]:
            raise ValueError(f"base_from_camera 缺 {k}")
    return d


def save_calib(d: dict[str, Any], path: str | None = None) -> str:
    path = path or DEFAULT_CALIB
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=2)
    return path


if __name__ == "__main__":
    print("== 坐标系与标定：变换/手眼/单位/工作空间 ==")
    ok = []

    ok.append(close(apply(pose(), (3, 4)), (3, 4)))
    print("① 单位变换 → (3,4) 不变")

    ok.append(close(apply(pose(2, 1), (3, 4)), (5, 5)))
    print("② 平移 → (5,5)")

    p90 = pose(theta=math.pi / 2)
    ok.append(close(apply(p90, (1, 0)), (0, 1), 1e-9))
    print("③ 旋转 90° → (1,0) 变 (0,1)")

    t = pose(2, 3, math.pi / 6)
    ok.append(close(apply(compose(t, inverse(t)), (5, 7)), (5, 7), 1e-9))
    print("④ compose 后 inverse → 回到原点（可逆）")

    he = hand_eye((1, 0), pose(2, 3, math.pi / 2))
    ok.append(close(he, (2, 4), 1e-9))
    print(f"⑤ 手眼：相机(1,0) → 基座 {tuple(round(v,3) for v in he)}")

    ok.append(in_workspace((1, 1), (0, 5, 0, 5)) and not in_workspace((6, 1), (0, 5, 0, 5)))
    print("⑥ 工作空间校验 → 界内 True / 界外 False")

    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".json"); os.close(fd)
    try:
        save_calib({"base_from_camera": {"x": 0, "y": 0, "theta": 0},
                    "workspace": [0, 5, 0, 5], "units": "m"}, tmp)
        ok.append(load_calib(tmp)["units"] == "m")
        print("⑦ 标定文件往返 → 缺项会报错，不默认放行")
    finally:
        os.remove(tmp)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
