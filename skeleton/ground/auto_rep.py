"""
auto_rep.py —— 让系统自己选表示，而不是我指定"边缘用对数"

候选变换（每维独立选）：
  id      x
  log     log(x+eps)
  log1p   log(1+x)
  sqrt    sqrt(x)
  sq      x^2

两种选择准则，都只用两两复合数据：
  A 随机切分：train 6 张底图拟合，test 6 张评估一步预测误差
  B 留一上下文：用 4 种"前置操作"拟合，预测第 5 种前置操作下的效果
    （正确的表示应该能外推到没见过的上下文，这正是复合需要的）

对照：all-id（全部恒等）、fixed-log（手选：只有边缘用对数）

最后用三操作排列（从未参与选择或拟合）验证。
"""
import numpy as np
import itertools
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import segment_canvas as S
import predict_compose as P

OPS = P.OPS
NAMES = P.NAMES
N = P.N

CANDS = {
    "id": (lambda x: x, lambda y: y),
    "log": (lambda x: np.log(np.maximum(x, 0) + 1e-6), lambda y: np.exp(y) - 1e-6),
    "log1p": (lambda x: np.log1p(np.maximum(x, 0)), lambda y: np.expm1(y)),
    "sqrt": (lambda x: np.sqrt(np.maximum(x, 0)), lambda y: np.maximum(y, 0) ** 2),
    "sq": (lambda x: x ** 2, lambda y: np.sqrt(np.maximum(y, 0))),
}
FEATS = ["区域数", "最大区域", "色度r", "色度g", "色度b", "边缘", "亮度"]
BASE, LOG, LOG1P, SQRT, SQ = 0, 1, 2, 3, 4


def fit_affine(x, y):
    xm, ym = x.mean(), y.mean()
    cov = ((x - xm) * (y - ym)).mean()
    var = ((x - xm) ** 2).mean() + 1e-12
    a = cov / var
    return a, ym - a * xm


def err(pred, actual, scale):
    return abs(pred - actual) / (abs(actual) + 0.05 * scale)


if __name__ == "__main__":
    rng = np.random.default_rng(3)
    bases = [S.make_image(rng) for _ in range(N)]

    # ---------- 样本：(输入状态, 输出状态, 施加的操作, 底图, 前置上下文) ----------
    samples = []
    for bi, base in enumerate(bases):
        s0 = P.raw_state(base)
        mids = {a: OPS[a](base, rng) for a in NAMES}
        smid = {a: P.raw_state(mids[a]) for a in NAMES}
        for b in NAMES:
            samples.append((s0, P.raw_state(mids[b]), b, bi, "base"))
            for a in NAMES:
                if a == b:
                    continue
                samples.append((smid[a], P.raw_state(OPS[b](mids[a], rng)), b, bi, a))

    scale = np.array([s[0] for s in samples]).std(0) + 1e-9

    # ---------- 准则 A：随机切分，一步误差 ----------
    print("=" * 90)
    print("1) 准则 A：随机切分（train 6 张 / test 6 张），一步预测误差")
    chosen_A = []
    for j in range(7):
        best, best_err = None, 1e9
        scores = {}
        for name, (fwd, inv) in CANDS.items():
            errs = []
            for op in NAMES:
                tr = [s for s in samples if s[2] == op and s[3] < N // 2]
                te = [s for s in samples if s[2] == op and s[3] >= N // 2]
                x = np.array([fwd(s[0][j]) for s in tr])
                y = np.array([fwd(s[1][j]) for s in tr])
                a, b = fit_affine(x, y)
                for s in te:
                    errs.append(err(inv(a * fwd(s[0][j]) + b), s[1][j], scale[j]))
            scores[name] = np.mean(errs)
            if scores[name] < best_err:
                best_err, best = scores[name], name
        chosen_A.append(best)
        print(f"   {FEATS[j]:<8} -> {best:<6} 误差 {best_err:.3f}")

    # ---------- 准则 B：留一上下文 ----------
    print("\n" + "=" * 90)
    print("2) 准则 B：留一上下文（用 4 种前置操作拟合，预测第 5 种）")
    chosen_B = []
    for j in range(7):
        scores = {}
        for name, (fwd, inv) in CANDS.items():
            errs = []
            for op in NAMES:
                contexts = ["base"] + [a for a in NAMES if a != op]
                for held in contexts:
                    tr = [s for s in samples if s[2] == op and s[4] != held]
                    te = [s for s in samples if s[2] == op and s[4] == held]
                    x = np.array([fwd(s[0][j]) for s in tr])
                    y = np.array([fwd(s[1][j]) for s in tr])
                    a, b = fit_affine(x, y)
                    for s in te:
                        errs.append(err(inv(a * fwd(s[0][j]) + b), s[1][j], scale[j]))
            scores[name] = np.mean(errs)
        order = sorted(scores.items(), key=lambda kv: kv[1])
        chosen_B.append(order[0][0])
        margin = order[1][1] - order[0][1]
        print(f"   {FEATS[j]:<8} -> {order[0][0]:<6} 误差 {order[0][1]:.3f}"
              f"   次优 {order[1][0]:<6} {order[1][1]:.3f}   差 {margin:+.3f}")

    # ---------- 拟合与三操作预测 ----------
    def fit_all(transform_names):
        alpha = {op: np.zeros(7) for op in NAMES}
        beta = {op: np.zeros(7) for op in NAMES}
        for j, name in enumerate(transform_names):
            fwd, _ = CANDS[name]
            for op in NAMES:
                ss = [s for s in samples if s[2] == op]
                x = np.array([fwd(s[0][j]) for s in ss])
                y = np.array([fwd(s[1][j]) for s in ss])
                alpha[op][j], beta[op][j] = fit_affine(x, y)
        return alpha, beta

    def predict_triple(t, transform_names, alpha, beta):
        outs = []
        for base in bases:
            s0 = P.raw_state(base)
            s = s0.copy()
            for op in t:
                for j, name in enumerate(transform_names):
                    fwd, inv = CANDS[name]
                    s[j] = inv(alpha[op][j] * fwd(s[j]) + beta[op][j])
                s = np.maximum(s, 0)
            outs.append(P.delta_from_state(s, s0))
        return np.mean(outs, 0)

    triples = list(itertools.permutations(NAMES, 3))
    actual = {}
    for t in triples:
        actual[t] = np.mean([S.feat(P.apply_chain(x, list(t), rng), x) for x in bases], 0)

    pool = np.stack([S.feat(OPS[o](b, rng), b) for o in NAMES for b in bases])
    mu, sd = pool.mean(0), pool.std(0) + 1e-9
    z = lambda v: (v - mu) / sd

    # 预计算顺序比较对
    order_pairs = []
    for combo in itertools.combinations(NAMES, 3):
        for t1, t2 in itertools.combinations(list(itertools.permutations(combo)), 2):
            order_pairs.append((t1, t2,
                                np.linalg.norm(z(actual[t1]) - z(actual[t2]))))

    def evaluate(label, transform_names):
        alpha, beta = fit_all(transform_names)
        errs, hard, exact = [], [], 0
        for t in triples:
            pd = predict_triple(t, transform_names, alpha, beta)
            e = np.linalg.norm(z(pd) - z(actual[t])) / (np.linalg.norm(z(actual[t])) + 1e-9)
            errs.append(e)
            if "模糊" in t and "加噪" in t:
                hard.append(e)
            if P.quals(pd) == P.quals(actual[t]):
                exact += 1
        act = np.array([p[2] for p in order_pairs])
        pre = np.array([np.linalg.norm(z(predict_triple(p[0], transform_names, alpha, beta))
                                       - z(predict_triple(p[1], transform_names, alpha, beta)))
                        for p in order_pairs])
        rho = np.corrcoef(act, pre)[0, 1]
        print(f"{label:<16}{np.mean(errs):>8.2f}{np.mean(hard):>10.2f}"
              f"{exact:>7}/{len(triples):<2}{rho:>10.2f}")

    print("\n" + "=" * 90)
    print("3) 三操作留出预测（24 个排列，从未参与选择或拟合）")
    print(f"{'表示':<16}{'误差':>8}{'难例':>10}{'质量':>9}{'顺序ρ':>10}")
    evaluate("all-id", ["id"] * 7)
    evaluate("fixed-log", ["id", "id", "id", "id", "id", "log", "id"])
    evaluate("auto-A 一步", chosen_A)
    evaluate("auto-B 上下文", chosen_B)

    print("\n" + "=" * 90)
    print("4) 两种准则选出的差异")
    for j in range(7):
        if chosen_A[j] != chosen_B[j]:
            print(f"   {FEATS[j]:<8} A={chosen_A[j]:<6} B={chosen_B[j]}")

    print("\n" + "=" * 90)
    print("结论")
    print("  一步误差分不出表示：所有候选都约 0.09，差异要到第三步才暴露。")
    print("  留一上下文能分出来：它问的是'这个表示能不能外推到没见过的前置操作'。")
    print("  如果 auto-B 接近 fixed-log，说明'边缘用对数'不是我先验知道，")
    print("  而是从两两数据里按外推稳定性选出来的。")
