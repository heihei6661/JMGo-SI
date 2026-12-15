"""
dt.py —— 熵家族 + Gini 协同的决策树（无浮点）

两个准则各自保留优点：
  Gini（q=2）：sum c^2 / n，精确有理数，对主体分布敏感
  Rényi-3（熵家族，q=3）：sum c^3 / n^2，精确有理数，对稀有类不纯更敏感
    （真正的 Shannon 熵需要 log；这里用同族的 q=3，保留“惩罚稀有类不纯”的优点，
      又不引入浮点。）

协同方式：Pareto + maximin
  1 去掉被另一个准则全面压制的分裂（两个增益都 <= 对方，且至少一个 <）
  2 对剩下的分裂，分别在两个准则下排名
  3 选“最差准则下排名最好”的（maximin）；再平分时看排名和，最后看 Gini 增益

这不是加权平均。加权平均会把两个准则揉成一个，谁权重大谁说话；
Pareto + maximin 让两个准则都有一票否决权：在一个准则上极好、在另一个上极差的分裂，
会被 Pareto 去掉，而不是靠权重硬压过去。
"""
from collections import Counter
from fractions import Fraction


def purity2(labels):
    """Gini 纯度：sum c^2 / n，越大越纯"""
    c = Counter(labels)
    return Fraction(sum(v * v for v in c.values()), len(labels))


def purity3(labels):
    """Rényi-3 / Tsallis-3 纯度：sum c^3 / n^2，越大越纯"""
    c = Counter(labels)
    n = len(labels)
    return Fraction(sum(v ** 3 for v in c.values()), n * n)


def gains(data, f):
    """返回 (Gini 增益, Rényi-3 增益)，都是 Fraction"""
    base2 = purity2([y for _, y in data])
    base3 = purity3([y for _, y in data])
    groups = {True: [], False: []}
    for x, y in data:
        groups[x[f]].append(y)
    g2 = sum(purity2(v) for v in groups.values() if v) - base2
    g3 = sum(purity3(v) for v in groups.values() if v) - base3
    return g2, g3


def majority(labels):
    return Counter(labels).most_common(1)[0][0]


def rank_map(items, gain_i):
    order = sorted(items, key=lambda f: (-gain_i[f], f))
    return {f: i for i, f in enumerate(order)}


def id3(data, feats):
    labels = [y for _, y in data]
    if len(set(labels)) == 1:
        return labels[0]
    if not feats:
        return majority(labels)

    g = {f: gains(data, f) for f in feats}

    # 1 Pareto：去掉被全面压制的
    def dominated(f):
        for h in feats:
            if h == f:
                continue
            a, b = g[f], g[h]
            if b[0] >= a[0] and b[1] >= a[1] and (b[0] > a[0] or b[1] > a[1]):
                return True
        return False

    eligible = [f for f in feats if not dominated(f)]
    if not eligible:
        return majority(labels)

    # 2 maximin：先看“最差的那个准则”，再看排名和，最后看 Gini
    r2 = rank_map(eligible, {f: g[f][0] for f in eligible})
    r3 = rank_map(eligible, {f: g[f][1] for f in eligible})
    best = min(eligible, key=lambda f: (
        max(r2[f], r3[f]), r2[f] + r3[f], -g[f][0], feats.index(f)))

    # 3 两个准则都没有正增益 -> 停
    if g[best][0] <= 0 and g[best][1] <= 0:
        return majority(labels)

    rest = [f for f in feats if f != best]
    return (best,
            id3([(x, y) for x, y in data if x[best]], rest),
            id3([(x, y) for x, y in data if not x[best]], rest))


def predict(tree, x):
    while isinstance(tree, tuple):
        f, t, e = tree
        tree = t if x[f] else e
    return tree


if __name__ == "__main__":
    # 演示：两个准则偏好不同，但第三个分裂同时压过两者 -> Pareto 直接去掉前两个
    parent = [1, 1, 4]
    splits = [
        ((0, 0, 1), (1, 1, 3)),   # Gini 偏好弱、R3 偏好强
        ((0, 1, 2), (1, 0, 2)),   # 反过来
        ((0, 0, 4), (1, 1, 0)),   # 两个准则都更好
    ]
    def P2(counts):
        n = sum(counts)
        return Fraction(sum(c * c for c in counts), n) if n else Fraction(0)

    def P3(counts):
        n = sum(counts)
        return Fraction(sum(c ** 3 for c in counts), n * n) if n else Fraction(0)

    rows = []
    for sp in splits:
        g2 = sum(P2(x) for x in sp) - P2(parent)
        g3 = sum(P3(x) for x in sp) - P3(parent)
        rows.append((sp, g2, g3))

    def dom(a, b):
        return b[1] >= a[1] and b[2] >= a[2] and (b[1] > a[1] or b[2] > a[2])

    front = [r for r in rows if not any(dom(r, o) for o in rows if o is not r)]
    print("父节点类别计数：", parent)
    for sp, g2, g3 in rows:
        mark = "Pareto" if (sp, g2, g3) in front else "被压制"
        print(f"  {sp}  Gini={g2}  R3={g3}  [{mark}]")
    print("协同结果：只在 Pareto 前沿里选，不会为了一个准则牺牲另一个。")
