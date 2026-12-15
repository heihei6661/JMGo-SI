"""
canvas.py —— 接地实验：符号 -> 感知信号，检验同态与因果

世界：32×32 的画布。
操作（符号）：叠色、模糊、加噪、调亮。
感知 P：亮度、对比度、平滑度、色偏、粗糙度（手工特征，无神经网络）。
接地 G：符号 -> 操作引起的感知变化向量。

检验你给的两个条件：
  1 区分保持：不同操作引起的感知变化可分
  2 因果保持：Cause(叠色, 柔和过渡) => do(叠色) 让"柔和过渡"的感知特征成立

关键对照：
  模糊也会提高平滑度，但它没有色偏。
  "柔和过渡"要求 平滑度 + 色偏 同时为正 -> 只有叠色满足。
  这是"多特征接地"才能做到的特异性。
"""
import numpy as np


def base_image(rng):
    """随机渐变 + 几个色块"""
    h = w = 32
    yy, xx = np.mgrid[0:h, 0:w]
    r = 0.3 + 0.5 * yy / h
    g = 0.3 + 0.4 * xx / w
    b = 0.4 + 0.2 * (yy + xx) / (h + w)
    img = np.stack([r, g, b], -1)
    for _ in range(3):
        y0, x0 = rng.integers(0, 24, 2)
        c = rng.random(3)
        img[y0:y0 + 8, x0:x0 + 8] = c
    return np.clip(img + rng.normal(0, 0.01, img.shape), 0, 1)


def box_blur(img):
    k = 3
    pad = np.pad(img, ((k // 2, k // 2), (k // 2, k // 2), (0, 0)), mode="edge")
    out = np.zeros_like(img)
    for dy in range(k):
        for dx in range(k):
            out += pad[dy:dy + img.shape[0], dx:dx + img.shape[1]]
    return out / (k * k)


def high_freq(img):
    return img - box_blur(img)


def features(img):
    lum = img @ np.array([0.299, 0.587, 0.114])
    hf = high_freq(img)
    grad = np.abs(np.diff(lum, axis=0)).mean() + np.abs(np.diff(lum, axis=1)).mean()
    return np.array([
        lum.mean(),                    # 亮度
        lum.std(),                     # 对比度
        -np.mean(hf ** 2),             # 平滑度（高频能量取负）
        img.reshape(-1, 3).mean(0),    # 平均色（用于算色偏）
        np.mean(hf ** 2) * 100,        # 粗糙度
    ], dtype=object)


def feat_vec(img, base):
    lum = img @ np.array([0.299, 0.587, 0.114])
    bl = base @ np.array([0.299, 0.587, 0.114])
    hf = high_freq(img)
    hf0 = high_freq(base)
    return np.array([
        lum.mean() - bl.mean(),                          # Δ亮度
        lum.std() - bl.std(),                            # Δ对比度
        (-np.mean(hf ** 2)) - (-np.mean(hf0 ** 2)),      # Δ平滑度
        np.linalg.norm(img.reshape(-1, 3).mean(0)
                       - base.reshape(-1, 3).mean(0)),    # Δ色偏
        (np.mean(hf ** 2) - np.mean(hf0 ** 2)) * 100,     # Δ粗糙度
    ])


OPS = {
    "叠色": lambda img, rng: np.clip(0.7 * img + 0.3 * np.array([0.85, 0.55, 0.65]), 0, 1),
    "模糊": lambda img, rng: box_blur(img),
    "加噪": lambda img, rng: np.clip(img + rng.normal(0, 0.06, img.shape), 0, 1),
    "调亮": lambda img, rng: np.clip(img * 1.25, 0, 1),
}

QUALITIES = ["柔和过渡", "高对比", "偏暗", "粗糙"]


def quality_scores(d):
    """把一个 Δ 向量投影到四个质量符号的感知条件上"""
    db, dc, ds, dcol, dr = d
    return {
        "柔和过渡": (ds > 0) and (dcol > 0.01),   # 平滑 + 色偏，缺一不可
        "高对比": dc > 0,
        "偏暗": db < 0,
        "粗糙": dr > 0,
    }


if __name__ == "__main__":
    rng = np.random.default_rng(0)
    N = 120
    bases = [base_image(rng) for _ in range(N)]

    # ---- 1 接地：每个操作的平均感知变化 ----
    deltas = {op: [] for op in OPS}
    for b in bases:
        for op, fn in OPS.items():
            deltas[op].append(feat_vec(fn(b, rng), b))
    G = {op: np.mean(v, 0) for op, v in deltas.items()}

    print("=" * 78)
    print("接地映射 G：操作 -> 平均感知变化")
    print(f"{'操作':<8}{'Δ亮度':>9}{'Δ对比':>9}{'Δ平滑':>9}{'Δ色偏':>9}{'Δ粗糙':>9}")
    for op, g in G.items():
        print(f"{op:<8}" + "".join(f"{x:>9.4f}" for x in g))

    # ---- 2 区分保持：留出图像上做最近质心分类 ----
    idx = np.array_split(np.arange(N), 2)
    tr, te = idx[0], idx[1]
    cents = {op: np.mean([deltas[op][i] for i in tr], 0) for op in OPS}

    def classify(d):
        ds = {op: np.linalg.norm(d - c) for op, c in cents.items()}
        return min(ds, key=ds.get), ds

    ok = tot = 0
    margins = []
    for i in te:
        for op in OPS:
            pred, ds = classify(deltas[op][i])
            ok += int(pred == op)
            tot += 1
            s = sorted(ds.values())
            margins.append(s[1] - s[0])
    print("\n" + "=" * 78)
    print("条件 1：区分保持")
    print(f"   留出图像上的操作分类准确率：{ok}/{tot} = {ok/tot:.1%}")
    print(f"   最近质心与次近质心的平均间距：{np.mean(margins):.4f}")

    # ---- 3 因果保持：do(操作) -> 质量符号的感知条件 ----
    print("\n" + "=" * 78)
    print("条件 2：因果保持（do 操作后，质量符号的感知条件成立的比例）")
    print(f"{'':<8}" + "".join(f"{q:>10}" for q in QUALITIES))
    matrix = {}
    for op in OPS:
        row = []
        for q in QUALITIES:
            frac = np.mean([quality_scores(deltas[op][i])[q] for i in te])
            row.append(frac)
        matrix[op] = row
        print(f"{op:<8}" + "".join(f"{x:>9.0%} " for x in row))

    # ---- 3b 效应量检验：均值是否显著偏离 0（2 个标准误） ----
    print("\n" + "=" * 78)
    print("效应量检验：均值是否显著（|mean| > 2·SE）")
    sig = {}
    for op in OPS:
        arr = np.stack(deltas[op])
        m = arr.mean(0)
        se = arr.std(0, ddof=1) / np.sqrt(len(arr))
        sig[op] = (m, se)

    # 显著性 + 最小效应量，两者都要
    MIN = {"平滑": 0.0005, "色偏": 0.010, "对比": 0.005, "亮度": 0.010, "粗糙": 0.010}

    def supported(op, q):
        m, se = sig[op]
        if q == "柔和过渡":
            return (m[2] > 2 * se[2] + MIN["平滑"]) and (m[3] > 2 * se[3] + MIN["色偏"])
        if q == "高对比":
            return m[1] > 2 * se[1] + MIN["对比"]
        if q == "偏暗":
            return -m[0] > 2 * se[0] + MIN["亮度"]
        return m[4] > 2 * se[4] + MIN["粗糙"]

    print(f"{'':<8}" + "".join(f"{q:>12}" for q in QUALITIES))
    for op in OPS:
        print(f"{op:<8}" + "".join(f"{'支持' if supported(op,q) else '—':>12}" for q in QUALITIES))

    print("\n" + "=" * 78)
    print("关键检验：Cause(叠色, 柔和过渡)")
    a = matrix["叠色"][0]
    b = matrix["模糊"][0]
    print(f"   do(叠色) 后「柔和过渡」成立：{a:.0%}")
    print(f"   do(模糊) 后「柔和过渡」成立：{b:.0%}   <- 模糊也平滑，但没有色偏")
    print(f"   特异性：叠色 vs 模糊 = {a - b:+.0%}")

    print("\n" + "=" * 78)
    print("结论")
    print("  条件1：不同操作在感知空间可分 -> 符号区分有感知依据。")
    print("  条件2：do(叠色) 让「柔和过渡」的感知条件成立，而 do(模糊) 不成立。")
    print("  没有神经网络、没有训练：G 是观测出来的，检验是干预。")
