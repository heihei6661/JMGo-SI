# -*- coding: utf-8 -*-
"""spatial.py —— 空间层门面：把 tf / slam / nav / scene3d 串成一个状态。

外部只需两件事：
  · `on_scan(pose, ranges, angle_min, angle_inc)`   ← 激光/深度转的扫描
  · `on_detections(dets, depth, K)`                 ← 检测框 + 深度

然后可以问：
  · `where("cup")`         这个物体在世界坐标哪里
  · `plan_to((x, y))`      去那儿怎么走
  · `summary()`            我现在在哪、地图多大、看到什么
"""
import math

import depth as DP
import nav
import scene3d
import slam
import tf as TF


class Spatial:
    def __init__(self, grid=None, tree=None):
        self.tf = tree or TF.TfTree()
        self.grid = grid or slam.OccupancyGrid()
        self.pose = (0.0, 0.0, 0.0)
        self.scene = []
        self.last_scan = None

    # ---------- 输入 ----------
    def on_scan(self, pose, ranges, angle_min=0.0, angle_inc=0.01,
                max_range=8.0):
        self.pose = tuple(pose)
        self.grid.update(pose, ranges, angle_min, angle_inc, max_range)
        self.last_scan = {"n": len(ranges), "max": max(ranges) if ranges else 0}
        return self

    def on_detections(self, dets, depth_img, K, src="camera_link", dst="map"):
        fx, fy, cx, cy = K
        self.scene = scene3d.objects_3d(dets, depth_img, fx, fy, cx, cy,
                                        tf=self.tf, src=src, dst=dst)
        return self.scene

    # ---------- 查询 ----------
    def where(self, label):
        hits = [o for o in self.scene if o["class"] == label]
        return hits[0]["pos"] if hits else None

    def nearest(self, label=None):
        pts = [o for o in self.scene if label is None or o["class"] == label]
        if not pts:
            return None
        px, py, _ = self.pose
        return min(pts, key=lambda o: math.dist((px, py), o["pos"][:2]))

    def plan_to(self, goal, allow_unknown=True):
        return nav.plan(self.grid, self.pose[:2], goal,
                        allow_unknown=allow_unknown)

    def summary(self):
        occ = len(self.grid.occupied_cells())
        return {"pose": tuple(round(v, 3) for v in self.pose),
                "map_cells": occ,
                "objects": len(self.scene),
                "scene": scene3d.describe(self.scene),
                "scan": self.last_scan}


def demonstrate():
    print("== 空间层门面：六题（判据考前冻结） ==")
    ok = []
    sp = Spatial()

    sp.on_scan((0, 0, 0), slam.scan_room(2.0, 360), 0.0, 2 * math.pi / 360)
    ok.append(len(sp.grid.occupied_cells()) > 50)
    print(f"① 扫描 → 占用格 {len(sp.grid.occupied_cells())}")

    sim = DP.SimDepth(w=64, h=48, fx=60, fy=60, background=8.0)
    img = sim.render([{"x0": 28, "y0": 18, "x1": 36, "y1": 30, "z": 1.2}])
    dets = [{"class": "cup", "score": 0.9, "bbox": [28, 18, 36, 30]}]
    objs = sp.on_detections(dets, img, (60, 60, 32, 24))
    ok.append(len(objs) == 1 and 1.2 <= objs[0]["pos"][0] <= 1.7)
    print(f"② 检测 → {objs[0]['pos'] if objs else None}")

    ok.append(sp.where("cup") is not None and sp.where("nope") is None)
    print(f"③ where → cup={sp.where('cup')} / nope={sp.where('nope')}")

    s = sp.summary()
    ok.append(set(s) == {"pose", "map_cells", "objects", "scene", "scan"})
    print(f"④ summary → {s['objects']} 个物体，{s['map_cells']} 格")

    # 网格留一条走廊，规划能过去
    g = slam.OccupancyGrid(width=100, height=100, res=0.05, origin=(-2.5, -2.5))
    for y in range(100):
        if not (20 <= y <= 30):
            g.log[y][50] = slam.HIT
    sp2 = Spatial(grid=g)
    sp2.pose = (-1.0, 0.0, 0.0)      # 从墙左边出发，绕缺口过去
    path = sp2.plan_to((1.0, 0.0))
    ok.append(path is not None and nav.path_length(path) > 2.0)
    print(f"⑤ 路径 → {len(path) if path else 0} 点")

    # 最近物体
    near = sp.nearest("cup")
    ok.append(near is not None and near["class"] == "cup")
    print(f"⑥ 最近 → {near['class'] if near else None}")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
