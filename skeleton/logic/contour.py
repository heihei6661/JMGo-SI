"""
contour.py —— 闭合环形轮廓检测（纯符号，无训练、无神经网络）。

管线：
  Sobel 边缘 → Otsu 二值 → 边缘掩码
  从图像边界 flood-fill「外域」（非边缘且能从边界到达）
  非边缘且不在外域 = 被环围住的「洞」
  每个洞 = 一个闭合环；算面积、周长、圆度、重心、包围盒

圆度（设计给定口径）：circularity = 周长² / 面积；正圆 ≈ 4π ≈ 12.6，正方形 = 16，
  越拉长越大。环形判定：面积够大 + 宽高比近 1 + 圆度 ≤ 25。

判据全精确有理数；只报「这里有个闭合环」，不猜它是什么（命名留给上层）。
"""
import os
import sys
from fractions import Fraction

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import imgops

RING_ASPECT = (Fraction(3, 5), Fraction(5, 3))   # 洞宽高比近 1
RING_CIRC_MAX = 25                                # 圆度上限（设计给定）
MIN_AREA = 20                                     # 洞最小面积（去噪）


def _flood_outer(nonedge):
    """从边界 flood-fill 外域（非边缘且能从边界 4 连通到达）。返回 visited 布尔矩阵。"""
    h, w = len(nonedge), len(nonedge[0])
    seen = [[False] * w for _ in range(h)]
    stack = []
    for x in range(w):
        if nonedge[0][x]:
            stack.append((0, x))
        if nonedge[h - 1][x]:
            stack.append((h - 1, x))
    for y in range(h):
        if nonedge[y][0]:
            stack.append((y, 0))
        if nonedge[y][w - 1]:
            stack.append((y, w - 1))
    while stack:
        y, x = stack.pop()
        if seen[y][x]:
            continue
        seen[y][x] = True
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            yy, xx = y + dy, x + dx
            if 0 <= yy < h and 0 <= xx < w and nonedge[yy][xx] and not seen[yy][xx]:
                stack.append((yy, xx))
    return seen


def detect_rings(g):
    """灰度图 → 闭合环列表（每个环 = 一个被围住、且背景样的洞）。
    环属性：面积 N、周长 peri、圆度 circ、重心 cx/cy、包围盒。"""
    mag = imgops.sobel(g)
    edge = imgops.binarize(mag)                    # 1 = 边缘
    h, w = len(g), len(g[0])
    nonedge = [[1 - e for e in row] for row in edge]
    outer = _flood_outer(nonedge)
    enclosed = [[nonedge[y][x] and not outer[y][x] for x in range(w)]
                for y in range(h)]
    # 外域（背景）平均灰度——环洞应是背景样，实心块内部是物体样，据此区分
    out_vals = [g[y][x] for y in range(h) for x in range(w) if outer[y][x]]
    out_mean = Fraction(sum(out_vals), len(out_vals)) if out_vals else Fraction(0)
    holes = imgops.components(enclosed)
    rings = []
    for hole in holes:
        if hole["N"] < MIN_AREA:
            continue
        # 洞平均灰度
        hv = [g[y][x] for y in range(hole["y0"], hole["y1"] + 1)
              for x in range(hole["x0"], hole["x1"] + 1) if enclosed[y][x]]
        hole_mean = Fraction(sum(hv), len(hv)) if hv else Fraction(0)
        if abs(hole_mean - out_mean) > 40:         # 不是背景样 → 实心块内部，不算环
            continue
        # 周长 = 洞内与边缘相邻的边界像素数（4 连通口径）
        peri = 0
        for y in range(hole["y0"], hole["y1"] + 1):
            for x in range(hole["x0"], hole["x1"] + 1):
                if not enclosed[y][x]:
                    continue
                for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    yy, xx = y + dy, x + dx
                    if 0 <= yy < h and 0 <= xx < w and edge[yy][xx]:
                        peri += 1
                        break
        area = hole["N"]
        circ = Fraction(peri * peri, area)
        rings.append({"area": area, "peri": peri, "circ": circ,
                      "cx": hole["cx"], "cy": hole["cy"],
                      "x0": hole["x0"], "x1": hole["x1"],
                      "y0": hole["y0"], "y1": hole["y1"],
                      "aspect": hole["aspect"]})
    # 按「环性」排序：圆度越接近正圆越靠前
    rings.sort(key=lambda r: abs(r["circ"] - Fraction(126, 10)))
    return rings


def ring_like(rings):
    """过滤出「环形」候选：面积/宽高比近1/圆度不超限。"""
    out = []
    for r in rings:
        if RING_ASPECT[0] <= r["aspect"] <= RING_ASPECT[1] and r["circ"] <= RING_CIRC_MAX:
            out.append(r)
    return out


# ---------------- 考卷（判据考前冻结） ----------------
def _ring_img(W, H, cx, cy, rad):
    """画一个细环（半径 rad，带厚 1~2 像素）。返回灰度图。"""
    g = [[10] * W for _ in range(H)]
    r_in2 = (rad - 1) ** 2
    r_out2 = (rad + 1) ** 2
    for y in range(H):
        for x in range(W):
            d2 = (x - cx) ** 2 + (y - cy) ** 2
            if r_in2 <= d2 <= r_out2:
                g[y][x] = 200
    return g


def demonstrate():
    print("== 闭合环形轮廓检测：三题（判据考前冻结） ==")
    verdicts = []

    def judge(i, ok, note):
        verdicts.append(ok)
        print(f"  判：{'✓ 通过' if ok else '✗ 不及格'}——{note}")

    # 1) 环形：应检出一个闭合环，圆度接近正圆
    print("\n【第1题】环形检测（细环）")
    g = _ring_img(40, 40, 20, 20, 8)
    rings = detect_rings(g)
    likes = ring_like(rings)
    print(f"  洞 {len(rings)} 个；环性候选 {len(likes)} 个")
    if likes:
        r = likes[0]
        print(f"  环：面积 {r['area']} 周长 {r['peri']} 圆度 {r['circ'].numerator}/{r['circ'].denominator} "
              f"重心 ({r['cx']},{r['cy']})")
    ok1 = len(likes) == 1 and 8 <= likes[0]["circ"] <= 25
    judge(1, ok1, "判据（考前冻结）：细环检出 1 个环，圆度落 8~25（近正圆）")

    # 2) 实心方块：无洞 → 0 环
    print("\n【第2题】实心方块无环")
    g2 = [[10] * 40 for _ in range(40)]
    for y in range(12, 28):
        for x in range(12, 28):
            g2[y][x] = 200
    rings2 = detect_rings(g2)
    print(f"  洞 {len(rings2)} 个")
    judge(2, len(rings2) == 0, "判据（考前冻结）：实心块没有闭合洞 → 0 环")

    # 3) 环在上、柱体在下：环的重心应高于柱体（给②层「环形上方柱体」的空间依据）
    print("\n【第3题】环上、柱下（杯口结构）")
    g3 = [[10] * 48 for _ in range(48)]
    # 环（杯口）
    for y in range(48):
        for x in range(48):
            d2 = (x - 24) ** 2 + (y - 14) ** 2
            if 24 <= d2 <= 36:          # 半径约 5.5
                g3[y][x] = 200
    # 柱体（下方实心）
    for y in range(24, 40):
        for x in range(16, 32):
            g3[y][x] = 200
    rings3 = ring_like(detect_rings(g3))
    ok3 = len(rings3) >= 1 and rings3[0]["cy"] < 24
    if rings3:
        print(f"  环重心 ({rings3[0]['cx']},{rings3[0]['cy']})，柱体区 y≥24")
    judge(3, ok3, "判据（考前冻结）：检出环，且环重心在柱体上方")

    npass = sum(bool(x) for x in verdicts)
    print(f"\n== 判定汇总：{npass}/{len(verdicts)} ==")
    if npass == len(verdicts):
        print("PASS 3/3")


if __name__ == "__main__":
    demonstrate()
