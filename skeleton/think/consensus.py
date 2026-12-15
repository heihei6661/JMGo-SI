"""
consensus.py —— 用 Gini 和熵的“分歧”当信号：不一致就先补数据

不是加权平均，也不是二选一：
  Gini 和熵各自选一个最优分裂
  如果选的是同一个 -> 现在就能决定，切
  如果选的不是同一个 -> 说明样本还不足以让两个准则达成一致
                        -> 先补数据，再决定

实验：
  真实分布是一个三段的分段分布（0/1/2 三类，稀有类在右端）。
  对每个初始样本量 n0，比较：
    Gini 立刻选
    熵 立刻选
    分歧时补数据，直到一致
  指标：与真实最优分裂的“真实杂质”差距（regret），以及多用多少样本。
"""
import random
import math
from collections import Counter

THRESHOLDS = [i / 10 for i in range(1, 10)]
SEGS = [(0.0, 0.5, [0.9, 0.1, 0.0]),
        (0.5, 0.8, [0.1, 0.8, 0.1]),
        (0.8, 1.0, [0.1, 0.3, 0.6])]


def gen_one(rng):
    x = rng.random()
    for a, b, p in SEGS:
        if a <= x < b:
            u = rng.random()
            if u < p[0]:
                return x, 0
            if u < p[0] + p[1]:
                return x, 1
            return x, 2
    return x, 2


def gen(n, rng):
    return [gen_one(rng) for _ in range(n)]


def gini(c):
    n = sum(c.values())
    return 1 - sum((v / n) ** 2 for v in c.values()) if n else 0.0


def ent(c):
    n = sum(c.values())
    return -sum((v / n) * math.log2(v / n) for v in c.values() if v) if n else 0.0


def best_split(data, imp):
    n = len(data)
    parent = Counter(y for _, y in data)
    best, best_gain = None, -1.0
    for t in THRESHOLDS:
        L, R = Counter(), Counter()
        for x, y in data:
            (L if x < t else R)[y] += 1
        nl, nr = sum(L.values()), sum(R.values())
        if not nl or not nr:
            continue
        gain = imp(parent) - (nl / n) * imp(L) - (nr / n) * imp(R)
        if gain > best_gain:
            best, best_gain = t, gain
    return best, best_gain


def true_dist(lo, hi):
    w = [0.0, 0.0, 0.0]
    tot = 0.0
    for a, b, p in SEGS:
        l, r = max(lo, a), min(hi, b)
        if r > l:
            tot += r - l
            for i in range(3):
                w[i] += (r - l) * p[i]
    return [x / tot for x in w] if tot else [0.0, 0.0, 0.0]


def true_gini(p):
    return 1 - sum(x * x for x in p)


def regret(t):
    """真实分布下，阈值 t 的加权 Gini 与最优阈值的差"""
    def imp(t):
        L, R = true_dist(0, t), true_dist(t, 1)
        return t * true_gini(L) + (1 - t) * true_gini(R)
    oracle = min(imp(x) for x in THRESHOLDS)
    return imp(t) - oracle


def run_trial(rng, n0, max_n=500, step=20):
    pool = gen(max_n, rng)
    g, _ = best_split(pool[:n0], gini)
    e, _ = best_split(pool[:n0], ent)
    agree = (g == e)

    # 补数据直到一致
    n = n0
    while n < max_n:
        gg, _ = best_split(pool[:n], gini)
        ee, _ = best_split(pool[:n], ent)
        if gg == ee:
            break
        n += step
    final, _ = best_split(pool[:n], gini)

    return agree, regret(g), regret(e), regret(final), n - n0


if __name__ == "__main__":
    rng = random.Random(0)
    trials = 200
    print("=" * 88)
    print("分歧驱动：Gini 和熵选出不同分裂时，先补数据再决定")
    print("=" * 88)
    print(f"{'n0':>4}{'一致率':>9}{'Gini regret':>14}{'熵 regret':>12}"
          f"{'补数据后 regret':>18}{'多采样本':>10}")
    for n0 in (20, 50, 100, 200):
        agr = gr = er = fr = extra = 0.0
        for _ in range(trials):
            a, g, e, f, x = run_trial(rng, n0)
            agr += a
            gr += g
            er += e
            fr += f
            extra += x
        print(f"{n0:>4}{agr/trials:>8.0%}{gr/trials:>14.4f}{er/trials:>12.4f}"
              f"{fr/trials:>18.4f}{extra/trials:>10.1f}")

    print("\n" + "=" * 88)
    print("读法")
    print("  n0 小的时候，两个准则经常选不同分裂；补数据后一致率上升、regret 下降。")
    print("  这不是把两个准则加起来，而是把'它们分歧'当成'现在还不该决定'的信号。")
