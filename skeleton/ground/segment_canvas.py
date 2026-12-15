"""
segment_canvas.py —— 感知层：从像素自己切区域，再接地到操作

之前：操作和特征是我给的。
现在：
  1 分割：颜色量化 + 连通域，自己切出区域
  2 感知特征：区域数（含碎片）、最大区域占比、色度偏移、边缘能量、亮度
  3 接地：操作 -> 分割层面的变化
  4 检验：区分保持 + 因果保持（显著性 + 最小效应量 + 特异性）

关键对照：
  叠色  -> 色度变，区域数稳定
  模糊  -> 边缘能量大幅下降
  加噪  -> 区域数暴涨（碎片），最大区域塌缩
  调亮  -> 亮度上升，色度不变

三个修过的坑（都在代码注释里标了）：
  a 模糊在颜色边界产生中间色带 -> 区域数反而上升；所以碎片化要看"暴涨"而不是"上升"
  b 噪声把大区域打碎、小碎块被过滤 -> 旧版区域数反而下降；所以统计不过滤
  c 平均梯度对模糊不敏感（总变差近似守恒）-> 改用平方梯度能量
"""
import numpy as np
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import canvas as C


def make_image(rng):
    """平背景 + 3 个纯色方块"""
    img = np.ones((32, 32, 3)) * 0.5
    for _ in range(3):
        y0, x0 = rng.integers(0, 22, 2)
        img[y0:y0 + 10, x0:x0 + 10] = rng.random(3)
    return img


def components(img, levels=8, min_area=1):
    """颜色量化 + 4 连通域。min_area=1 表示统计全部，不过滤。"""
    q = (img * (levels - 1)).astype(int)
    H, W, _ = q.shape
    seen = np.zeros((H, W), bool)
    comps = []
    for y in range(H):
        for x in range(W):
            if seen[y, x]:
                continue
            color = q[y, x]
            stack = [(y, x)]
            seen[y, x] = True
            pix = []
            while stack:
                cy, cx = stack.pop()
                pix.append((cy, cx))
                for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    ny, nx = cy + dy, cx + dx
                    if 0 <= ny < H and 0 <= nx < W and not seen[ny, nx] \
                            and np.array_equal(q[ny, nx], color):
                        seen[ny, nx] = True
                        stack.append((ny, nx))
            if len(pix) >= min_area:
                ys = np.array([p[0] for p in pix])
                xs = np.array([p[1] for p in pix])
                comps.append(dict(area=len(pix), y0=ys.min(), y1=ys.max(),
                                  x0=xs.min(), x1=xs.max(),
                                  color=img[ys, xs].mean(0)))
    return comps


def chroma(rgb):
    s = rgb.sum() + 1e-9
    return rgb / s


def stats(img):
    comps = components(img)
    raw = len(comps)
    largest = max(c["area"] for c in comps) / (32 * 32) if comps else 0.0
    lum = img @ np.array([0.299, 0.587, 0.114])
    # 平方梯度能量：模糊会让它大幅下降（平均梯度不会）
    edge = (np.diff(lum, axis=0) ** 2).mean() + (np.diff(lum, axis=1) ** 2).mean()
    return dict(raw=raw, largest=largest, chroma=chroma(img.reshape(-1, 3).mean(0)),
                edge=edge, bright=lum.mean())


def feat(img, base):
    s, b = stats(img), stats(base)
    return np.array([
        s["raw"] - b["raw"],                      # Δ区域数（含全部碎块）
        s["largest"] - b["largest"],              # Δ最大区域占比
        np.linalg.norm(s["chroma"] - b["chroma"]),  # Δ色度（调亮不变，叠色变）
        (s["edge"] - b["edge"]) / (b["edge"] + 1e-9),  # 边缘能量相对变化
        s["bright"] - b["bright"],                # Δ亮度
    ])


OPS = {
    "叠色": lambda img, rng: np.clip(0.7 * img + 0.3 * np.array([0.85, 0.55, 0.65]), 0, 1),
    "模糊": lambda img, rng: C.box_blur(img),
    "加噪": lambda img, rng: np.clip(img + rng.normal(0, 0.10, img.shape), 0, 1),
    "调亮": lambda img, rng: np.clip(img * 1.3, 0, 1),
}

QUAL = ["区域稳定", "色偏", "边缘柔化", "碎片化", "变亮"]


if __name__ == "__main__":
    rng = np.random.default_rng(1)
    N = 80
    bases = [make_image(rng) for _ in range(N)]

    # 分割基线
    counts = [stats(b)["raw"] for b in bases]
    print("=" * 84)
    print("1) 自己分割（颜色量化 + 连通域，不做任何过滤）")
    print(f"   基线区域数：均值 {np.mean(counts):.1f}，范围 {min(counts)}-{max(counts)}")
    b = bases[0]
    for i, c in enumerate(components(b)):
        if c["area"] >= 18:
            print(f"     区域{i}: 面积 {c['area']:>3}  颜色 {np.round(c['color'],2)}")

    deltas = {op: [] for op in OPS}
    for base in bases:
        for op, fn in OPS.items():
            deltas[op].append(feat(fn(base, rng), base))

    print("\n" + "=" * 84)
    print("2) 接地：操作 -> 分割层面的平均变化")
    print(f"{'操作':<8}{'Δ区域数':>11}{'Δ最大区':>11}{'Δ色度':>10}{'边缘能量%':>12}{'Δ亮度':>10}")
    for op in OPS:
        m = np.mean(deltas[op], 0)
        print(f"{op:<8}{m[0]:>11.2f}{m[1]:>11.3f}{m[2]:>10.4f}{m[3]:>11.1%}{m[4]:>10.4f}")

    # 条件 1：区分
    # 坑：原始欧氏距离被尺度大的维度主导（Δ区域数到 900，Δ色度只有 0.04）。
    # 先按训练集每一维的标准差做标准化，再做最近质心。这是预处理，不是训练。
    idx = np.array_split(np.arange(N), 2)
    tr, te = idx[0], idx[1]
    pool = np.stack([deltas[op][i] for op in OPS for i in tr])
    mu, sd = pool.mean(0), pool.std(0) + 1e-9

    def z(v):
        return (v - mu) / sd

    cents = {op: np.mean([z(deltas[op][i]) for i in tr], 0) for op in OPS}
    ok = tot = 0
    for i in te:
        for op in OPS:
            pred = min(cents, key=lambda k: np.linalg.norm(z(deltas[op][i]) - cents[k]))
            ok += int(pred == op)
            tot += 1
    print("\n" + "=" * 84)
    print("3) 条件 1：区分保持")
    print(f"   操作分类准确率：{ok}/{tot} = {ok/tot:.1%}")

    # 条件 2：因果（显著性 + 最小效应）
    print("\n" + "=" * 84)
    print("4) 条件 2：因果保持（显著性 + 最小效应量）")
    sig = {}
    for op in OPS:
        arr = np.stack(deltas[op])
        sig[op] = (arr.mean(0), arr.std(0, ddof=1) / np.sqrt(len(arr)))

    def supported(op, q):
        m, se = sig[op]
        if q == "区域稳定":
            return abs(m[0]) < 10 and abs(m[1]) < 0.05
        if q == "色偏":
            return m[2] > 2 * se[2] + 0.01
        if q == "边缘柔化":
            return -m[3] > 2 * se[3] + 0.70
        if q == "碎片化":
            return m[0] > 2 * se[0] + 50
        return m[4] > 2 * se[4] + 0.08

    print(f"{'':<8}" + "".join(f"{q:>12}" for q in QUAL))
    for op in OPS:
        print(f"{op:<8}" + "".join(f"{'支持' if supported(op,q) else '—':>12}" for q in QUAL))

    print("\n" + "=" * 84)
    print("关键对照（两两特异性）")
    print(f"   叠色 vs 调亮：色偏 {supported('叠色','色偏')} / {supported('调亮','色偏')}，"
          f"变亮 {supported('叠色','变亮')} / {supported('调亮','变亮')}")
    print(f"   叠色 vs 模糊：色偏 {supported('叠色','色偏')} / {supported('模糊','色偏')}，"
          f"柔化 {supported('叠色','边缘柔化')} / {supported('模糊','边缘柔化')}")
    print(f"   加噪 vs 模糊：碎片 {supported('加噪','碎片化')} / {supported('模糊','碎片化')}，"
          f"柔化 {supported('加噪','边缘柔化')} / {supported('模糊','边缘柔化')}")
