# -*- coding: utf-8 -*-
"""slam.py —— 2D 占据栅格建图（激光/深度扫描 → 地图），不依赖 ROS。

做法：每来一帧扫描，就沿每条射线打点：
  · 射线经过的格子 = 空闲（log-odds −1）
  · 射线末端     = 命中（log-odds +2）
  · 没扫到的格子 = 未知（0）

这是最朴素的 occupancy mapping（不含回环/位姿图优化）；
位姿从里程计或 tf 给，SLAM 的「定位」部分由外部（RTAB-Map/AMCL）负责。
"""
import math

RES = 0.05          # 米/格
HIT = 2
MISS = -1
OCC_TH = 2          # log-odds ≥ 2 判占用
FREE_TH = -1        # ≤ -1 判空闲


class OccupancyGrid:
    def __init__(self, width=240, height=240, res=RES, origin=(-6.0, -6.0)):
        self.w, self.h, self.res = int(width), int(height), float(res)
        self.ox, self.oy = float(origin[0]), float(origin[1])
        self.log = [[0] * self.w for _ in range(self.h)]

    # ---------- 坐标 ----------
    def to_cell(self, x, y):
        return (int((x - self.ox) / self.res), int((y - self.oy) / self.res))

    def to_world(self, cx, cy):
        return (self.ox + (cx + 0.5) * self.res, self.oy + (cy + 0.5) * self.res)

    def inside(self, cx, cy):
        return 0 <= cx < self.w and 0 <= cy < self.h

    # ---------- 状态 ----------
    def state(self, cx, cy):
        if not self.inside(cx, cy):
            return "out"
        v = self.log[cy][cx]
        return "occupied" if v >= OCC_TH else ("free" if v <= FREE_TH else "unknown")

    def free_ratio(self):
        free = sum(1 for row in self.log for v in row if v <= FREE_TH)
        return free / (self.w * self.h)

    # ---------- 更新 ----------
    def update(self, pose, ranges, angle_min=0.0, angle_inc=0.01,
               max_range=8.0):
        """pose=(x,y,theta)；ranges 是距离数组。"""
        px, py, th = pose
        cx, cy = self.to_cell(px, py)
        for i, r in enumerate(ranges):
            if r is None or r <= 0 or r > max_range:
                continue
            a = th + angle_min + i * angle_inc
            ex = px + r * math.cos(a)
            ey = py + r * math.sin(a)
            self._ray(cx, cy, *self.to_cell(ex, ey))
        return self

    def _ray(self, x0, y0, x1, y1):
        """Bresenham：中间格子标空闲，最后一格标命中。"""
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy
        x, y = x0, y0
        while True:
            if (x, y) != (x0, y0) and self.inside(x, y):
                if (x, y) == (x1, y1):
                    self.log[y][x] = min(9, self.log[y][x] + HIT)
                else:
                    self.log[y][x] = max(-9, self.log[y][x] + MISS)
            if x == x1 and y == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x += sx
            if e2 < dx:
                err += dx
                y += sy

    # ---------- 可视化 ----------
    def ascii(self, x0=None, y0=None, x1=None, y1=None):
        x0 = 0 if x0 is None else x0
        y0 = 0 if y0 is None else y0
        x1 = self.w if x1 is None else x1
        y1 = self.h if y1 is None else y1
        out = []
        for y in range(y0, y1):
            row = []
            for x in range(x0, x1):
                s = self.state(x, y)
                row.append("#" if s == "occupied" else ("." if s == "free" else " "))
            out.append("".join(row))
        return "\n".join(out)

    def occupied_cells(self):
        return [(x, y) for y in range(self.h) for x in range(self.w)
                if self.log[y][x] >= OCC_TH]


def scan_room(radius=2.0, n=360, noise=0.0):
    """仿真：一个半径 radius 的圆形房间，返回从中心看的一圈距离。"""
    return [radius + noise for _ in range(n)]


def demonstrate():
    print("== 2D 占据栅格：八题（判据考前冻结） ==")
    ok = []
    g = OccupancyGrid(width=120, height=120, res=0.05, origin=(-3, -3))

    c = g.to_cell(0, 0)
    ok.append(g.inside(*c) and abs(g.to_world(*c)[0]) < 0.05)
    print(f"① 坐标换算 → cell={c} world={tuple(round(v,3) for v in g.to_world(*c))}")

    # 一条正前方 1m 的射线
    g.update((0, 0, 0), [1.0], angle_min=0.0, angle_inc=0.0)
    hit = g.to_cell(1.0, 0.0)
    ok.append(g.state(*hit) == "occupied")
    print(f"② 命中 → {g.state(*hit)} @ {hit}")

    mid = g.to_cell(0.5, 0.0)
    ok.append(g.state(*mid) == "free")
    print(f"③ 射线中间 → {g.state(*mid)}")

    far = g.to_cell(0.0, 2.0)
    ok.append(g.state(*far) == "unknown")
    print(f"④ 没扫到 → {g.state(*far)}")

    # 一圈房间
    g2 = OccupancyGrid(width=160, height=160, res=0.05, origin=(-4, -4))
    g2.update((0, 0, 0), scan_room(2.0, 360), angle_min=0.0,
              angle_inc=2 * math.pi / 360)
    occ = g2.occupied_cells()
    ok.append(len(occ) > 50)
    print(f"⑤ 圆房间 → 占用格 {len(occ)} 个")

    ok.append(0 < g2.free_ratio() < 1)
    print(f"⑥ 空闲占比 → {g2.free_ratio():.3f}")

    # 超出量程的射线不画
    g3 = OccupancyGrid(width=40, height=40, res=0.05, origin=(-1, -1))
    g3.update((0, 0, 0), [99.0], angle_min=0, angle_inc=0, max_range=8.0)
    ok.append(g3.occupied_cells() == [])
    print("⑦ 超量程 → 不画")

    art = g2.ascii(30, 30, 130, 130)
    ok.append("#" in art and "." in art)
    print("⑧ ASCII → 有墙有空")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
