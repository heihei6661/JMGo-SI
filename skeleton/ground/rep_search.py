"""
rep_search.py —— 从零重做表示选择：扩大候选集 + 允许组合（尺度无关版）

上一版的坑：log(x+ε) 的结果依赖 ε。ε=1e-3 和 1e-6 会让同一个"log 边缘"
给出 20/24 和 23/24。所以先把每一维除以自己的中位数 s，再做变换：

  log    log1p(x/s)
  sqrt   sqrt(x/s)
  ...
  recip  1/(x/s + 1)

这样变换是尺度无关的，候选之间可比。

候选 = 9 个原子 + 两两组合（深度 2）。
选择准则：留一上下文（LOCO），只用两两复合数据。
  1 best   ：LOCO 误差最小
  2 simple ：best 的 2% 以内，深度最低（奥卡姆）

三操作排列只用于最终验证。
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
FEATS = ["区域数", "最大区域", "色度r", "色度g", "色度b", "边缘", "亮度"]


def atoms(s):
    """s 是该维的尺度；所有变换在 x/s 上定义"""
    return {
        "id": (lambda x: x, lambda y: y),
        "log": (lambda x: np.log1p(np.maximum(x, 0) / s),
                lambda y: s * np.expm1(np.clip(y, -50, 50))),
        "sqrt": (lambda x: np.sqrt(np.maximum(x, 0) / s),
                 lambda y: s * np.maximum(y, 0) ** 2),
        "sq": (lambda x: (np.maximum(x, 0) / s) ** 2,
               lambda y: s * np.sqrt(np.maximum(y, 0))),
        "cube": (lambda x: (np.maximum(x, 0) / s) ** 3,
                 lambda y: s * np.maximum(y, 0) ** (1 / 3)),
        "cbrt": (lambda x: (np.maximum(x, 0) / s) ** (1 / 3),
                 lambda y: s * np.maximum(y, 0) ** 3),
        "recip": (lambda x: 1.0 / (np.maximum(x, 0) / s + 1.0),
                  lambda y: s * (1.0 - y) / np.maximum(y, 1e-3)),
        "loglog": (lambda x: np.log1p(np.log1p(np.maximum(x, 0) / s)),
                   lambda y: s * np.expm1(np.expm1(np.clip(y, -50, 50)))),
        "atan": (lambda x: np.arctan(np.maximum(x, 0) / s),
                 lambda y: s * np.tan(np.clip(y, -1.5, 1.5))),
    }


def make_pairs(s):
    out = {}
    A = atoms(s)
    for n, (f, fi) in A.items():
        out[n] = (f, fi, 0 if n == "id" else 1)
    for n1, (f1, fi1) in A.items():
        if n1 == "id":
            continue
        for n2, (f2, fi2) in A.items():
            if n2 == "id":
                continue
            out[f"{n1}∘{n2}"] = (lambda x, f1=f1, f2=f2: f1(f2(x)),
                                 lambda y, fi1=fi1, fi2=fi2: fi2(fi1(y)), 2)
    return out


def fit_affine(x, y):
    xm, ym = x.mean(), y.mean()
    cov = ((x - xm) * (y - ym)).mean()
    var = ((x - xm) ** 2).mean() + 1e-12
    a = cov / var
    return a, ym - a * xm


def relerr(pred, actual, scale):
    return abs(pred - actual) / (abs(actual) + 0.05 * scale)


if __name__ == "__main__":
    SEED = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    rng = np.random.default_rng(SEED)
    bases = [S.make_image(rng) for _ in range(N)]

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

    # 每维尺度
    all_in = np.array([s[0] for s in samples])
    scale = all_in.std(0) + 1e-9
    med = np.median(np.abs(all_in), 0) + 1e-9
    med[med < 1e-6] = 1.0   # 避免除以近零

    print("=" * 96)
    print(f"样本：{len(samples)} 条（4 操作 × 5 上下文 × {N} 底图），只用两两复合")
    print("变换在 x/median 上定义，尺度无关；候选 9 原子 + 64 组合")

    best_pick, simple_pick = [], []
    per_feat_valid = []

    for j in range(7):
        trans = make_pairs(med[j])
        valid = {}
        for fname, (fwd, inv, depth) in trans.items():
            ok = True
            for s in samples[:50]:
                try:
                    v = fwd(s[0][j])
                    w = inv(v)
                    if not np.isfinite(v) or not np.isfinite(w) or \
                            abs(w - s[0][j]) > 2e-2 * (abs(s[0][j]) + med[j]):
                        ok = False
                        break
                except Exception:
                    ok = False
                    break
            if ok:
                valid[fname] = (fwd, inv, depth)
        per_feat_valid.append(valid)

        scores = {}
        for fname, (fwd, inv, depth) in valid.items():
            errs = []
            for op in NAMES:
                for held in ["base"] + [a for a in NAMES if a != op]:
                    tr = [s for s in samples if s[2] == op and s[4] != held]
                    te = [s for s in samples if s[2] == op and s[4] == held]
                    x = np.array([fwd(s[0][j]) for s in tr])
                    y = np.array([fwd(s[1][j]) for s in tr])
                    a, b = fit_affine(x, y)
                    for s in te:
                        errs.append(relerr(inv(a * fwd(s[0][j]) + b), s[1][j], scale[j]))
            scores[fname] = np.mean(errs)

        order = sorted(scores.items(), key=lambda kv: kv[1])
        best_pick.append(order[0][0])
        tol = order[0][1] * 1.02
        simple = min((k for k, v in scores.items() if v <= tol),
                     key=lambda k: (valid[k][2], scores[k]))
        simple_pick.append(simple)
        top = "   ".join(f"{k} {v:.3f}" for k, v in order[:5])
        print(f"\n   {FEATS[j]:<8} best={order[0][0]:<12} {order[0][1]:.3f}"
              f"   simple={simple}")
        print(f"   {'':<8} 前五：{top}")

    # ---------- 三操作验证 ----------
    def fit_all(names):
        alpha = {op: np.zeros(7) for op in NAMES}
        beta = {op: np.zeros(7) for op in NAMES}
        for j, name in enumerate(names):
            fwd, _, _ = per_feat_valid[j][name]
            for op in NAMES:
                ss = [s for s in samples if s[2] == op]
                x = np.array([fwd(s[0][j]) for s in ss])
                y = np.array([fwd(s[1][j]) for s in ss])
                alpha[op][j], beta[op][j] = fit_affine(x, y)
        return alpha, beta

    def predict_triple(t, names, alpha, beta):
        outs = []
        for base in bases:
            s0 = P.raw_state(base)
            s = s0.copy()
            for op in t:
                for j, name in enumerate(names):
                    fwd, inv, _ = per_feat_valid[j][name]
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

    order_pairs = []
    for combo in itertools.combinations(NAMES, 3):
        for t1, t2 in itertools.combinations(list(itertools.permutations(combo)), 2):
            order_pairs.append((t1, t2, np.linalg.norm(z(actual[t1]) - z(actual[t2]))))

    def evaluate(label, names):
        alpha, beta = fit_all(names)
        errs, hard, exact = [], [], 0
        for t in triples:
            pd = predict_triple(t, names, alpha, beta)
            e = np.linalg.norm(z(pd) - z(actual[t])) / (np.linalg.norm(z(actual[t])) + 1e-9)
            errs.append(e)
            if "模糊" in t and "加噪" in t:
                hard.append(e)
            if P.quals(pd) == P.quals(actual[t]):
                exact += 1
        act = np.array([p[2] for p in order_pairs])
        pre = np.array([np.linalg.norm(z(predict_triple(p[0], names, alpha, beta))
                                       - z(predict_triple(p[1], names, alpha, beta)))
                        for p in order_pairs])
        rho = np.corrcoef(act, pre)[0, 1]
        print(f"{label:<20}{np.mean(errs):>8.2f}{np.mean(hard):>10.2f}"
              f"{exact:>7}/{len(triples):<2}{rho:>10.2f}")

    print("\n" + "=" * 96)
    print("三操作留出预测（24 个排列）")
    print(f"{'表示':<20}{'误差':>8}{'难例':>10}{'质量':>9}{'顺序ρ':>10}")
    evaluate("all-id", ["id"] * 7)
    evaluate("fixed-log", ["id", "id", "id", "id", "id", "log", "id"])
    evaluate("best（允许组合）", best_pick)
    evaluate("simple（2%内最简）", simple_pick)

    print("\n" + "=" * 96)
    print("选出的表示")
    for j in range(7):
        print(f"   {FEATS[j]:<8} best={best_pick[j]:<16} simple={simple_pick[j]}")
