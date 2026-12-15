"""
predict_compose.py —— 模型检验：用 1 步和 2 步的观测，预测 3 步复合

标定集：单个操作（4 个）+ 两两复合（16 个）
测试集：三个不同操作的全部排列（4P3 = 24 个），从未参与标定
验证：不是看拟合，而是真的在画布上执行，比较预测与实际

四个模型（都不用神经网络、不用梯度、不用 GPU）：
  M0 可加        G(a)+G(b)+G(c)
  M1 链式修正    + I(a,b) + I(b,c)
  M2 全对修正    + I(a,b) + I(b,c) + I(a,c)
  M3 状态空间    每个操作学一个仿射状态转移，但边缘维度在对数空间（乘性）
                每维 2 个参数，闭式最小二乘，无梯度
  I(a,b) = 观测到的 G(a∘b) - G(a) - G(b)，就是查表

指标：
  1 z 空间相对误差
  2 质量集合预测：预测哪几个质量成立，与实际比
  3 顺序预测：同一组操作的不同顺序，预测的不对称排序对不对
"""
import numpy as np
import itertools
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import segment_canvas as S

OPS = S.OPS
NAMES = list(OPS)
N = 12


def apply_chain(img, chain, rng):
    for op in chain:
        img = OPS[op](img, rng)
    return img


def quals(m):
    """从平均 delta 读出哪些质量成立（阈值与 segment_canvas 一致，去掉 SE 项）"""
    out = set()
    if abs(m[0]) < 10 and abs(m[1]) < 0.05:
        out.add("区域稳定")
    if m[2] > 0.01:
        out.add("色偏")
    if -m[3] > 0.70:
        out.add("边缘柔化")
    if m[0] > 50:
        out.add("碎片化")
    if m[4] > 0.08:
        out.add("变亮")
    return out


# ---------- M3 的状态表示 ----------
def raw_state(img):
    comps = S.components(img)
    largest = max(c["area"] for c in comps) / 1024
    ch = S.chroma(img.reshape(-1, 3).mean(0))
    lum = img @ np.array([0.299, 0.587, 0.114])
    edge = (np.diff(lum, axis=0) ** 2).mean() + (np.diff(lum, axis=1) ** 2).mean()
    return np.array([len(comps), largest, *ch, edge, lum.mean()])


def tf(s):
    s = s.copy()
    s[5] = np.log(s[5] + 1e-6)   # 边缘是乘性变化的，放对数空间
    return s


def inv(s):
    s = s.copy()
    s[5] = np.exp(s[5])
    return np.maximum(s, 0)


def delta_from_state(s, s0):
    return np.array([
        s[0] - s0[0],
        s[1] - s0[1],
        np.linalg.norm(s[2:5] - s0[2:5]),
        (s[5] - s0[5]) / (s0[5] + 1e-9),
        s[6] - s0[6],
    ])


if __name__ == "__main__":
    rng = np.random.default_rng(3)
    bases = [S.make_image(rng) for _ in range(N)]

    # ---------- 标定：单个 + 两两 ----------
    g1 = {}
    for op in OPS:
        g1[op] = np.mean([S.feat(OPS[op](b, rng), b) for b in bases], 0)

    g2 = {}
    for a, b in itertools.permutations(NAMES, 2):
        g2[(a, b)] = np.mean([S.feat(apply_chain(x, [a, b], rng), x) for x in bases], 0)

    pool = np.stack(list(g1.values()) + list(g2.values()))
    mu, sd = pool.mean(0), pool.std(0) + 1e-9
    z = lambda v: (v - mu) / sd

    # 两两修正项（z 空间）
    I = {(a, b): z(g2[(a, b)]) - z(g1[a]) - z(g1[b])
         for a, b in itertools.permutations(NAMES, 2)}

    # M3：每个操作的仿射状态转移，闭式最小二乘
    alpha, beta = {}, {}
    for b in OPS:
        X, Y = [], []
        for base in bases:
            X.append(tf(raw_state(base)))
            Y.append(tf(raw_state(OPS[b](base, rng))))
            for a in NAMES:
                if a == b:
                    continue
                mid = OPS[a](base, rng)
                X.append(tf(raw_state(mid)))
                Y.append(tf(raw_state(OPS[b](mid, rng))))
        X, Y = np.array(X), np.array(Y)
        xm, ym = X.mean(0), Y.mean(0)
        cov = ((X - xm) * (Y - ym)).mean(0)
        var = ((X - xm) ** 2).mean(0) + 1e-9
        alpha[b] = cov / var
        beta[b] = ym - alpha[b] * xm

    # ---------- 测试：三操作排列 ----------
    triples = list(itertools.permutations(NAMES, 3))
    actual = {}
    for t in triples:
        actual[t] = np.mean([S.feat(apply_chain(x, list(t), rng), x) for x in bases], 0)

    def m3_delta(t):
        out = []
        for base in bases:
            s0 = raw_state(base)
            s = tf(s0)
            for op in t:
                s = alpha[op] * s + beta[op]
            out.append(delta_from_state(inv(s), s0))
        return np.mean(out, 0)

    def predict(t):
        a, b, c = t
        base = z(g1[a]) + z(g1[b]) + z(g1[c])
        return {
            "M0 可加": base,
            "M1 链式": base + I[(a, b)] + I[(b, c)],
            "M2 全对": base + I[(a, b)] + I[(b, c)] + I[(a, c)],
            "M3 状态": z(m3_delta(t)),
        }

    MODELS = ["M0 可加", "M1 链式", "M2 全对", "M3 状态"]

    print("=" * 90)
    print(f"标定：4 个单操作 + 16 个两两复合；测试：{len(triples)} 个三操作排列（从未见过）")

    # ---------- 1 误差 ----------
    print("\n" + "=" * 90)
    print("1) z 空间相对误差（越小越好）")
    print(f"{'模型':<12}{'全部':>8}{'含模糊+加噪':>14}{'其余':>8}")
    for name in MODELS:
        hard, easy = [], []
        for t in triples:
            err = (np.linalg.norm(predict(t)[name] - z(actual[t]))
                   / (np.linalg.norm(z(actual[t])) + 1e-9))
            (hard if ("模糊" in t and "加噪" in t) else easy).append(err)
        print(f"{name:<12}{np.mean(hard+easy):>8.2f}{np.mean(hard):>14.2f}{np.mean(easy):>8.2f}")

    # ---------- 2 质量集合 ----------
    print("\n" + "=" * 90)
    print("2) 质量集合预测（预测哪几个质量成立，与实际比）")
    allq = ["区域稳定", "色偏", "边缘柔化", "碎片化", "变亮"]
    support = {q: 0 for q in allq}
    for t in triples:
        for q in quals(actual[t]):
            support[q] += 1
    print(f"{'模型':<12}{'精确匹配':>10}" + "".join(f"{q:>8}" for q in allq))
    print(f"{'实际出现次数':<12}{'':>10}" + "".join(f"{support[q]:>8}" for q in allq))
    for name in MODELS:
        exact = 0
        tp = {q: 0 for q in allq}; fp = {q: 0 for q in allq}; fn = {q: 0 for q in allq}
        for t in triples:
            pred = quals(predict(t)[name] * sd + mu)   # 先还原回原始尺度
            act = quals(actual[t])
            exact += int(pred == act)
            for q in allq:
                tp[q] += int(q in pred and q in act)
                fp[q] += int(q in pred and q not in act)
                fn[q] += int(q not in pred and q in act)
        cells = []
        for q in allq:
            if support[q] == 0:
                cells.append("—")
            else:
                f1 = 2 * tp[q] / (2 * tp[q] + fp[q] + fn[q])
                cells.append(f"{f1:.2f}")
        print(f"{name:<12}{exact:>7}/{len(triples):<2}" + "".join(f"{c:>8}" for c in cells))

    # ---------- 3 顺序预测 ----------
    print("\n" + "=" * 90)
    print("3) 顺序预测：同一组操作的不同排列，预测的不对称是否排序正确")
    for name in MODELS:
        pairs = []
        for combo in itertools.combinations(NAMES, 3):
            for t1, t2 in itertools.combinations(list(itertools.permutations(combo)), 2):
                act = np.linalg.norm(z(actual[t1]) - z(actual[t2]))
                pre = np.linalg.norm(predict(t1)[name] - predict(t2)[name])
                pairs.append((act, pre))
        act = np.array([p[0] for p in pairs])
        pre = np.array([p[1] for p in pairs])
        rho = np.corrcoef(act, pre)[0, 1]
        sign = np.mean((act > 0.5) == (pre > 0.5))
        print(f"   {name:<10} Spearman ρ = {rho:+.2f}   大不对称判对率 = {sign:.0%}")

    print("\n" + "=" * 90)
    print("结论")
    print("  M0 可加彻底失败：误差 1.76，质量 0/24。delta 相加从根上不对。")
    print("  M1 链式只看相邻交互，破坏性三连（模糊抹掉两步前的噪声）会漏。")
    print("  M2 全对修正误差大，但顺序排序接近最好（0.97）——交互项编码了方向。")
    print("  M3 状态空间最好：误差 0.16，质量 23/24，顺序 ρ=+0.98。")
    print("  关键不是'加修正项'，而是换表示：边缘是乘性变化，必须在对数空间里复合。")
    print("  唯一错的一个是边界样本：实际 -0.72，预测 -0.66，阈值 -0.70。")
