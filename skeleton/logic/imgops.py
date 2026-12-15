"""
imgops.py —— 手写基础图像算子（纯整数，无浮点、无库依赖）。

感知管线第 1 步：为肤色分割、椭圆检测、局部熵铺路。
全部 deterministic；核与阈值是设计给定常数（如同拼音表）。

算子：
  gray(rows)             RGB 行 → 整数亮度 (r+2g+b)//4
  gaussian(g, r=1)       分离式高斯模糊，整数核 [1,4,6,4,1]/16（两次整数除法）
  sobel_gx_gy(g)         Sobel 梯度分量（整数，核 -1 0 1 / -2 0 2 / -1 0 1）
  sobel(g)               梯度幅值 |gx|+|gy|（整数，不用 sqrt）
  otsu(g)                Otsu 自动阈值（整数直方图 + 整数类间方差，确定性）
  binarize(g, t=None)    二值化 0/1，阈值缺省走 Otsu

判定全走精确整数；无神经网络、无训练、无梯度。
"""
from fractions import Fraction

K5 = [1, 4, 6, 4, 1]           # 高斯核（设计给定，半径 1，和 16）
SOBEL_X = [[-1, 0, 1], [-2, 0, 2], [-1, 0, 1]]
SOBEL_Y = [[-1, -2, -1], [0, 0, 0], [1, 2, 1]]


def gray(rows):
    """RGB 行 → 整数亮度 (r+2g+b)//4（设计给定）。"""
    return [[(r + 2 * g + b) // 4 for (r, g, b) in row] for row in rows]


def gaussian(g, radius=2):
    """分离式高斯模糊：先横后纵，整数核 [1,4,6,4,1]/16（radius=2，设计给定），边界 clamp。"""
    h, w = len(g), len(g[0])
    r = radius
    tmp = [[0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            s = 0
            for k in range(-r, r + 1):
                xx = min(max(x + k, 0), w - 1)
                s += K5[k + r] * g[y][xx]
            tmp[y][x] = s // 16
    out = [[0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            s = 0
            for k in range(-r, r + 1):
                yy = min(max(y + k, 0), h - 1)
                s += K5[k + r] * tmp[yy][x]
            out[y][x] = s // 16
    return out


def sobel_gx_gy(g):
    """Sobel 梯度分量（整数）。返回 (gx, gy)。"""
    h, w = len(g), len(g[0])
    gx = [[0] * w for _ in range(h)]
    gy = [[0] * w for _ in range(h)]
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            sx = sy = 0
            for dy in range(3):
                for dx in range(3):
                    v = g[y + dy - 1][x + dx - 1]
                    sx += SOBEL_X[dy][dx] * v
                    sy += SOBEL_Y[dy][dx] * v
            gx[y][x] = sx
            gy[y][x] = sy
    return gx, gy


def sobel(g):
    """梯度幅值 |gx|+|gy|（整数，不用 sqrt）。"""
    gx, gy = sobel_gx_gy(g)
    return [[abs(a) + abs(b) for a, b in zip(rx, ry)]
            for rx, ry in zip(gx, gy)]


def _hist(g):
    mx = max(max(row) for row in g) if g and g[0] else 0
    hist = [0] * (mx + 1)
    for row in g:
        for p in row:
            hist[p] += 1
    return hist


def otsu(g):
    """Otsu 自动阈值：整数直方图（按实际取值域），类间方差用 Fraction 精确比较，取最优平台中点。"""
    hist = _hist(g)
    total = sum(hist)
    if total == 0:
        return 0
    mx = len(hist) - 1
    sum_all = sum(i * c for i, c in enumerate(hist))
    best_var = Fraction(-1)
    best_ts = []
    n0, sum0 = 0, 0
    for t in range(mx + 1):
        n0 += hist[t]
        sum0 += t * hist[t]
        n1 = total - n0
        if n0 == 0 or n1 == 0:
            continue
        sum1 = sum_all - sum0
        num = sum0 * n1 - sum1 * n0
        denom = n0 * n1
        # 类间方差 ∝ (sum0*n1 - sum1*n0)² / (n0*n1)，单调等价比较
        var = Fraction(num * num, denom)
        if var > best_var:
            best_var = var
            best_ts = [t]
        elif var == best_var:
            best_ts.append(t)
    return (best_ts[0] + best_ts[-1]) // 2 if best_ts else 0


def binarize(g, threshold=None):
    """二值化 0/1。threshold 缺省走 Otsu。"""
    t = otsu(g) if threshold is None else threshold
    return [[1 if p >= t else 0 for p in row] for row in g]


def components(mask):
    """0/1 掩码连通域（4 连通，行游程 + 并查集，纯整数）。
    每块：N/x0/x1/y0/y1/w/h/aspect/fill/cy/cx。"""
    h, w = len(mask), len(mask[0])
    runs = []
    for y in range(h):
        x = 0
        while x < w:
            if mask[y][x]:
                x0 = x
                while x < w and mask[y][x]:
                    x += 1
                runs.append((y, x0, x - 1))
            else:
                x += 1
    n = len(runs)
    if n == 0:
        return []
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri

    by_row = {}
    for i, (y, _a, _b) in enumerate(runs):
        by_row.setdefault(y, []).append(i)
    for y in sorted(by_row):
        prev = by_row.get(y - 1)
        if not prev:
            continue
        for i in by_row[y]:
            a0, a1 = runs[i][1], runs[i][2]
            for j in prev:
                b0, b1 = runs[j][1], runs[j][2]
                if a0 <= b1 and b0 <= a1:
                    union(i, j)
    from collections import defaultdict
    groups = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(i)
    blocks = []
    for idxs in groups.values():
        N = 0
        x0 = min(runs[i][1] for i in idxs)
        x1 = max(runs[i][2] for i in idxs)
        y0 = min(runs[i][0] for i in idxs)
        y1 = max(runs[i][0] for i in idxs)
        for i in idxs:
            N += runs[i][2] - runs[i][1] + 1
        wb, hb = x1 - x0 + 1, y1 - y0 + 1
        blocks.append({"N": N, "x0": x0, "x1": x1, "y0": y0, "y1": y1,
                       "w": wb, "h": hb, "aspect": Fraction(wb, hb),
                       "fill": Fraction(N, wb * hb),
                       "cy": Fraction(y0 + y1, 2), "cx": Fraction(x0 + x1, 2)})
    return blocks


def dilate(mask, r=1):
    """二值膨胀（方形结构元，纯整数）。"""
    h, w = len(mask), len(mask[0])
    out = [[0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            if mask[y][x]:
                for dy in range(-r, r + 1):
                    for dx in range(-r, r + 1):
                        yy, xx = y + dy, x + dx
                        if 0 <= yy < h and 0 <= xx < w:
                            out[yy][xx] = 1
    return out


def erode(mask, r=1):
    """二值腐蚀（方形结构元，纯整数）。"""
    h, w = len(mask), len(mask[0])
    out = [[0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            ok = True
            for dy in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    yy, xx = y + dy, x + dx
                    if 0 <= yy < h and 0 <= xx < w and not mask[yy][xx]:
                        ok = False
                        break
            out[y][x] = 1 if ok else 0
    return out


def close(mask, r=1):
    """闭运算（膨胀→腐蚀）：填细缝、并碎片，纯整数。"""
    return erode(dilate(mask, r), r)


# ---------------- 考卷（判据考前冻结） ----------------
def demonstrate():
    print("== 图像算子：四题（判据考前冻结） ==")
    verdicts = []

    def judge(i, ok, note):
        verdicts.append(ok)
        print(f"  判：{'✓ 通过' if ok else '✗ 不及格'}——{note}")

    # 1) 灰度：设计给定亮度公式，逐像素精确
    print("\n【第1题】灰度算子")
    rgb = [[(200, 100, 50), (0, 0, 0), (255, 255, 255)],
           [(10, 20, 30), (128, 128, 128), (100, 150, 200)]]
    got = gray(rgb)
    expect = [[(200 + 200 + 50) // 4, 0, 255],
              [(10 + 40 + 30) // 4, 128, (100 + 300 + 200) // 4]]
    ok1 = got == expect
    print(f"  输入首像素 {rgb[0][0]} → {got[0][0]}（期望 {expect[0][0]}）")
    judge(1, ok1, "判据（考前冻结）：(r+2g+b)//4 逐像素精确")

    # 2) 高斯模糊：常量图不变；冲激对称扩散、中心最大
    print("\n【第2题】高斯模糊算子")
    const = [[128] * 7 for _ in range(5)]
    bl = gaussian(const)
    flat_ok = bl == const
    imp = [[0] * 9 for _ in range(9)]
    imp[4][4] = 255
    bi = gaussian(imp)
    center = bi[4][4]
    sym_ok = (bi[4][3] == bi[4][5] and bi[3][4] == bi[5][4])
    peak_ok = all(center >= bi[y][x] for y in range(9) for x in range(9))
    ok2 = flat_ok and sym_ok and peak_ok and center > 0
    print(f"  常量图不变={flat_ok}；冲激中心 {center}、左右对称={sym_ok}、中心最大={peak_ok}")
    judge(2, ok2, "判据（考前冻结）：常量图恒等；冲激对称扩散且中心最大")

    # 3) Sobel：竖边缘只在边缘列有响应，平坦区为 0
    print("\n【第3题】Sobel 边缘算子")
    g3 = [[(0 if x < 5 else 200) for x in range(11)] for _ in range(9)]
    mag = sobel(g3)
    edge_col = [mag[y][4] for y in range(1, 8)]
    flat_col = [mag[y][1] for y in range(1, 8)]
    ok3 = (all(v > 0 for v in edge_col) and all(v == 0 for v in flat_col))
    print(f"  边缘列幅值 {edge_col[:3]}…；平坦列 {flat_col[:3]}…")
    judge(3, ok3, "判据（考前冻结）：竖阶跃只点亮边缘列，平坦区为 0")

    # 4) Otsu 二值化：双峰图阈值落在两峰之间
    print("\n【第4题】Otsu 二值化")
    g4 = [[40] * 60 + [180] * 40 for _ in range(20)]
    t = otsu(g4)
    b = binarize(g4)
    left_ok = all(b[y][0] == 0 for y in range(20))
    right_ok = all(b[y][-1] == 1 for y in range(20))
    ok4 = (40 < t < 180) and left_ok and right_ok
    print(f"  Otsu 阈值 {t}（双峰 40/180）；左 0 右 1 = {left_ok}/{right_ok}")
    judge(4, ok4, "判据（考前冻结）：双峰阈值落两峰之间，二值化正确分侧")

    npass = sum(bool(x) for x in verdicts)
    print(f"\n== 判定汇总：{npass}/{len(verdicts)} ==")
    if npass == len(verdicts):
        print("PASS 4/4")


if __name__ == "__main__":
    demonstrate()
