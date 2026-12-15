# -*- coding: utf-8 -*-
"""nav.py —— 栅格路径规划（A*），给底盘一个能绕障的走法。

输入：slam.OccupancyGrid + 起点/终点（世界坐标，米）
输出：世界坐标路径点；不可达返回 None。
规则：占用格不可走；未知格默认不可走（allow_unknown=True 才放行）。
"""
import heapq
import math

SQRT2 = math.sqrt(2.0)
NEIGHBORS = ((1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
             (1, 1, SQRT2), (1, -1, SQRT2), (-1, 1, SQRT2), (-1, -1, SQRT2))


def _blocked(grid, cx, cy, allow_unknown):
    if not grid.inside(cx, cy):
        return True
    s = grid.state(cx, cy)
    if s == "occupied":
        return True
    if s == "unknown":
        return not allow_unknown
    return False


def plan(grid, start, goal, allow_unknown=False, max_expand=200000):
    """A* → [世界坐标点]；不可达/被堵 → None。"""
    sx, sy = grid.to_cell(*start)
    gx, gy = grid.to_cell(*goal)
    if (sx, sy) == (gx, gy):          # 同一点：直接返回，不看占用
        return [start]
    if _blocked(grid, gx, gy, allow_unknown):
        return None

    def h(x, y):
        dx, dy = abs(x - gx), abs(y - gy)
        return (dx + dy) + (SQRT2 - 2) * min(dx, dy)

    openq = [(h(sx, sy), 0.0, (sx, sy))]
    came = {}
    gscore = {(sx, sy): 0.0}
    seen = set()
    expanded = 0
    while openq:
        _f, g, cur = heapq.heappop(openq)
        if cur in seen:
            continue
        seen.add(cur)
        expanded += 1
        if expanded > max_expand:
            return None
        if cur == (gx, gy):
            path = [cur]
            while path[-1] in came:
                path.append(came[path[-1]])
            path.reverse()
            return _simplify([grid.to_world(*c) for c in path])
        cx, cy = cur
        for dx, dy, c in NEIGHBORS:
            nx, ny = cx + dx, cy + dy
            if _blocked(grid, nx, ny, allow_unknown):
                continue
            ng = g + c
            if ng < gscore.get((nx, ny), 1e18):
                gscore[(nx, ny)] = ng
                came[(nx, ny)] = cur
                heapq.heappush(openq, (ng + h(nx, ny), ng, (nx, ny)))
    return None


def _simplify(points):
    """去掉共线的中间点（只留拐点），让路径更好走。"""
    if len(points) <= 2:
        return points
    out = [points[0]]
    for i in range(1, len(points) - 1):
        ax, ay = out[-1]
        bx, by = points[i]
        cx, cy = points[i + 1]
        cross = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
        if abs(cross) > 1e-12:
            out.append(points[i])
    out.append(points[-1])
    return out


def path_length(path):
    if not path or len(path) < 2:
        return 0.0
    return sum(math.dist(path[i], path[i + 1]) for i in range(len(path) - 1))


def demonstrate():
    import slam

    print("== 栅格路径规划：八题（判据考前冻结） ==")
    ok = []

    g = slam.OccupancyGrid(width=100, height=100, res=0.05, origin=(-2.5, -2.5))
    p = plan(g, (-1.0, 0.0), (1.0, 0.0), allow_unknown=True)
    ok.append(p is not None and len(p) >= 2
              and path_length(p) >= 1.99)
    print(f"① 空地直线 → {len(p) if p else 0} 点，长度 {path_length(p):.2f}")

    # 一堵墙，中间留缺口
    for y in range(0, 100):
        if not (20 <= y <= 30):
            g.log[y][50] = slam.HIT
    p2 = plan(g, (-1.0, 0.0), (1.0, 0.0), allow_unknown=True)
    ok.append(p2 is not None and path_length(p2) > 2.0)
    print(f"② 绕墙 → 长度 {path_length(p2):.2f}" if p2 else "② 绕墙 → 失败")

    # 封死
    for y in range(0, 100):
        g.log[y][50] = slam.HIT
    p3 = plan(g, (-1.0, 0.0), (1.0, 0.0), allow_unknown=True)
    ok.append(p3 is None)
    print(f"③ 封死 → {p3}")

    # 起终点相同
    p4 = plan(g, (0.0, 0.0), (0.0, 0.0))
    ok.append(p4 == [(0.0, 0.0)])
    print(f"④ 同点 → {p4}")

    # 终点在墙里
    for y in range(100):          # 先清掉上一题封死的墙
        if g.log[y][50] >= slam.HIT:
            g.log[y][50] = 0
    p5 = plan(g, (-1.0, 0.0), (0.0, 0.0), allow_unknown=True)
    ok.append(p5 is not None)
    g.log[50][50] = slam.HIT
    p6 = plan(g, (-1.0, 0.0), (0.0, 0.0), allow_unknown=True)
    ok.append(p6 is None)
    print(f"⑤ 终点被占 → {p6}")

    # 路径不穿墙
    g2 = slam.OccupancyGrid(width=100, height=100, res=0.05, origin=(-2.5, -2.5))
    for y in range(0, 100):
        if not (40 <= y <= 60):
            g2.log[y][50] = slam.HIT
    p7 = plan(g2, (-1.0, 0.0), (1.0, 0.0), allow_unknown=True)
    cell_states = [g2.state(*g2.to_cell(*pt)) for pt in p7] if p7 else []
    ok.append(p7 is not None and all(s != "occupied" for s in cell_states))
    print(f"⑥ 不穿墙 → {all(s != 'occupied' for s in cell_states)}")

    # 未知格：默认不走，允许才走
    g3 = slam.OccupancyGrid(width=60, height=60, res=0.05, origin=(-1.5, -1.5))
    ok.append(plan(g3, (-1.0, 0.0), (1.0, 0.0)) is None
              and plan(g3, (-1.0, 0.0), (1.0, 0.0), allow_unknown=True) is not None)
    print("⑦ 未知格 → 默认不走 / 允许才走")

    ok.append(p is not None and path_length(p) + 1e-9 >= math.dist((-1.0, 0.0), (1.0, 0.0)))
    print("⑧ 路径不短于直线距离")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
