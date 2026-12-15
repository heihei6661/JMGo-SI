# -*- coding: utf-8 -*-
"""depth.py —— 深度图 → 点云（针孔模型，纯几何）。

相机约定（ROS 光学坐标）：x 右、y 下、z 前。
输入：深度图（米）+ 内参 (fx, fy, cx, cy)。
输出：点 (x, y, z) 或 (x, y, z, d)。

不做：滤波、配准、表面重建 —— 那些交给下游或厂商 SDK。
"""
import math


def deproject(u, v, d, fx, fy, cx, cy):
    """像素 (u,v) + 深度 d → 相机坐标。"""
    if d is None or d <= 0 or fx <= 0 or fy <= 0:
        return None
    return ((u - cx) * d / fx, (v - cy) * d / fy, d)


def point_cloud(depth, fx, fy, cx, cy, stride=4, max_depth=10.0):
    """深度二维数组 → 点云（默认每 4 像素取一个，控制规模）。"""
    pts = []
    h = len(depth)
    for v in range(0, h, stride):
        row = depth[v]
        for u in range(0, len(row), stride):
            d = row[u]
            if d is None or d <= 0 or d > max_depth:
                continue
            p = deproject(u, v, d, fx, fy, cx, cy)
            if p:
                pts.append(p)
    return pts


def stats(cloud):
    if not cloud:
        return {"n": 0}
    xs = [p[0] for p in cloud]
    ys = [p[1] for p in cloud]
    zs = [p[2] for p in cloud]
    return {"n": len(cloud),
            "x": (min(xs), max(xs)), "y": (min(ys), max(ys)),
            "z": (min(zs), max(zs)),
            "z_mean": sum(zs) / len(zs)}


def nearest(cloud, k=1):
    return sorted(cloud, key=lambda p: p[2])[:k]


def box_center_depth(depth, box, default=None):
    """框内深度的中位数（忽略 0/None）——用于把检测框变成 3D 点。"""
    x0, y0, x1, y1 = [int(v) for v in box]
    vals = []
    for v in range(max(0, y0), min(len(depth), y1)):
        row = depth[v]
        for u in range(max(0, x0), min(len(row), x1)):
            d = row[u]
            if d and d > 0:
                vals.append(d)
    if not vals:
        return default
    vals.sort()
    return vals[len(vals) // 2]


class SimDepth:
    """测试/仿真用：给定几个 3D 盒子，渲染成一张深度图。"""

    def __init__(self, w=64, h=48, fx=60.0, fy=60.0, background=6.0):
        self.w, self.h = w, h
        self.fx, self.fy = fx, fy
        self.cx, self.cy = w / 2.0, h / 2.0
        self.background = background

    def render(self, boxes):
        """boxes: [{"x0","y0","x1","y1","z"}] → 深度图（list[list[float]]）"""
        img = [[self.background for _ in range(self.w)] for _ in range(self.h)]
        for b in boxes:
            for v in range(max(0, int(b["y0"])), min(self.h, int(b["y1"]))):
                for u in range(max(0, int(b["x0"])), min(self.w, int(b["x1"]))):
                    img[v][u] = float(b["z"])
        return img

    def cloud(self, boxes, stride=4):
        return point_cloud(self.render(boxes), self.fx, self.fy,
                           self.cx, self.cy, stride=stride)


def demonstrate():
    print("== 深度→点云：八题（判据考前冻结） ==")
    ok = []

    p = deproject(32, 24, 2.0, 60, 60, 32, 24)
    ok.append(p == (0.0, 0.0, 2.0))
    print(f"① 光心 → {p}")

    p2 = deproject(42, 24, 2.0, 60, 60, 32, 24)
    ok.append(abs(p2[0] - 10 / 60 * 2) < 1e-9)
    print(f"② 像素偏移 → {tuple(round(v,3) for v in p2)}")

    ok.append(deproject(32, 24, 0, 60, 60, 32, 24) is None)
    print("③ 深度 0 → None")

    sim = SimDepth(w=32, h=24)
    img = sim.render([{"x0": 10, "y0": 8, "x1": 20, "y1": 16, "z": 1.5}])
    ok.append(img[12][15] == 1.5 and img[0][0] == sim.background)
    print(f"④ 仿真深度 → 方块 {img[12][15]}，背景 {img[0][0]}")

    cloud = sim.cloud([{"x0": 10, "y0": 8, "x1": 20, "y1": 16, "z": 1.5}], stride=1)
    st = stats(cloud)
    ok.append(st["n"] > 40 and st["z"][0] == 1.5 and st["z"][1] == sim.background)
    print(f"⑤ 点云 → {st['n']} 点，z 范围 {st['z']}")

    ok.append(nearest(cloud, 1)[0][2] == 1.5)
    print(f"⑥ 最近点 → z={nearest(cloud,1)[0][2]}")

    d = box_center_depth(img, [10, 8, 20, 16])
    ok.append(abs(d - 1.5) < 1e-9)
    print(f"⑦ 框中心深度 → {d}")

    ok.append(stats([]) ["n"] == 0)
    print("⑧ 空点云 → n=0")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
