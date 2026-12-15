"""
worth.py —— 值不值得细化：把"发现双峰就分裂"换成"算账"

现在的问题是：只要后继分布是双峰，它就分裂。但双峰可能只是噪声。
每造一个新概念，要付两笔成本：
  1. 一个新符号（要记住它）
  2. 一条新规则（要记住它跟什么）

所以判据不是"像不像双峰"，而是：

    总成本 = 预测错误次数 + 模型大小（规则数 + 新符号数）
    只有当"分裂后的总成本 < 分裂前" 才分裂

三个场景：
  A 真角色分裂  n1,n2 → 动词 100% / n3,n4 → 句号 100%
  B 纯噪声      所有名词 → 动词 90% / 句号 10%（和是哪个名词无关）
  C 弱差异      n1,n2 → 动词 70% / n3,n4 → 动词 30%（有差异但不干净）

系统只看自己数出来的频次，不看场景名字。
"""
import random
from collections import Counter, defaultdict

DET = ["d1", "d2"]
NOUNS = ["n1", "n2", "n3", "n4"]
VERB = ["v1", "v2"]
P = "。"


def make_seq(dist, chunks=400, seed=0):
    """dist: {名词: [(后继, 权重), ...]}"""
    rng = random.Random(seed)
    seq = []
    names = list(dist)
    for _ in range(chunks):
        n = rng.choice(names)
        succs, w = zip(*dist[n])
        s = rng.choices(succs, weights=w)[0]
        seq += [rng.choice(DET), n, s]
    return seq


def coarse_classes(seq):
    left = defaultdict(set)
    for a, b in zip(seq, seq[1:]):
        left[b].add(a)
    groups = defaultdict(list)
    for s in sorted(set(seq)):
        groups[frozenset(left[s])].append(s)
    return sorted(groups.values(), key=lambda g: -len(g))


def succ_counts(seq, s, target_set):
    tot = hit = 0
    for a, b in zip(seq, seq[1:]):
        if a != s:
            continue
        tot += 1
        hit += int(b in target_set)
    return hit, tot


def cost(seq, cls, target_set):
    """统一按二分类算：后继是否落在 target_set 里。
       预测规则 = 多数类；错误 = 少数类的次数。"""
    hit = tot = 0
    for s in cls:
        h, t = succ_counts(seq, s, target_set)
        hit += h
        tot += t
    errors = min(hit, tot - hit)          # 按多数类预测时的错误数
    return errors, tot


def decide(seq, cls, target_set, test_seq=None):
    """分裂：按每个成员的主要后继归类，再算账"""
    before_err, total = cost(seq, cls, target_set)
    before = before_err + 1                       # 1 条规则

    buckets = defaultdict(list)
    for s in cls:
        h, t = succ_counts(seq, s, target_set)
        if t == 0:
            continue
        buckets[h * 2 >= t].append(s)             # True=偏 target，False=偏另一边
    if len(buckets) < 2:
        tb = ta = None
        if test_seq is not None:
            e, _ = cost(test_seq, cls, target_set)
            tb = ta = e + 1
        return dict(split=False, train_split=False, test_split=False,
                    before=before, after=before, gain=0, groups=[cls],
                    before_err=before_err, after_err=before_err,
                    test_before=tb, test_after=ta)

    after_err = 0
    for flag, members in buckets.items():
        e, t = cost(seq, members, target_set)
        after_err += e
    k = len(buckets)
    after = after_err + k + (k - 1)               # k 条规则 + (k-1) 个新符号

    groups = [sorted(v) for v in buckets.values()]
    # 噪声地板：收益必须大于抽样波动（约 sqrt(N)），否则只是在拟合噪声
    import math
    floor = math.isqrt(max(total, 1))
    significant = (before - after) > floor
    train_split = after < before and significant
    test_before = test_after = None
    test_split = None
    if test_seq is not None:
        # 同样的分组，拿到留出集上再算一遍账：噪声带来的收益不会复现
        tb_err, _ = cost(test_seq, cls, target_set)
        test_before = tb_err + 1
        ta_err = sum(cost(test_seq, g, target_set)[0] for g in groups)
        test_after = ta_err + k + (k - 1)
        test_split = test_after < test_before
    final = train_split and (test_split if test_split is not None else True)
    return dict(split=final, train_split=train_split, test_split=test_split, floor=floor,
                before=before, after=after, gain=before - after, groups=groups,
                before_err=before_err, after_err=after_err,
                test_before=test_before, test_after=test_after)


if __name__ == "__main__":
    V = set(VERB)
    scenarios = {
        "A 真角色分裂": {n: [(random.choice(VERB), 1)] if n in ("n1", "n2")
                        else [(P, 1)] for n in NOUNS},
        "B 纯噪声": {n: [(random.choice(VERB), 9), (P, 1)] for n in NOUNS},
        "C 弱差异": {n: [(random.choice(VERB), 7), (P, 3)] if n in ("n1", "n2")
                    else [(random.choice(VERB), 3), (P, 7)] for n in NOUNS},
        "D 双峰但无结构": {n: [(random.choice(VERB), 1), (P, 1)] for n in NOUNS},
    }

    print("=" * 78)
    print(f"{'场景':<14}{'训练前':>8}{'训练后':>8}{'训练省':>7}"
          f"{'留出前':>9}{'留出后':>9}{'决定':>8}   分组")
    for name, dist in scenarios.items():
        seq = make_seq(dist, chunks=500, seed=3)
        tseq = make_seq(dist, chunks=500, seed=9)
        coarse = coarse_classes(seq)
        noun_cls = max(coarse, key=lambda g: sum(1 for s in g if s in NOUNS))
        d = decide(seq, noun_cls, V, test_seq=tseq)
        note = " -> ".join(str(g) for g in d["groups"])
        f = lambda x: f"{x:>9}" if x is not None else f"{'-':>9}"
        print(f"{name:<14}{d['before']:>8}{d['after']:>8}{d['gain']:>7}"
              f"{f(d['test_before'])}{f(d['test_after'])}"
              f"{'分裂' if d['split'] else '不分裂':>8}   {note}")

    print("\n" + "=" * 78)
    print("逐场景明细")
    for name, dist in scenarios.items():
        seq = make_seq(dist, chunks=500, seed=3)
        coarse = coarse_classes(seq)
        noun_cls = max(coarse, key=lambda g: sum(1 for s in g if s in NOUNS))
        d = decide(seq, noun_cls, V)
        print(f"\n  【{name}】")
        for s in noun_cls:
            h, t = succ_counts(seq, s, V)
            print(f"    {s}: 动词 {h}/{t} = {h/t:.0%}")
        print(f"    分裂前：错误 {d['before_err']} + 规则 1 = {d['before']}")
        print(f"    分裂后：错误 {d['after_err']} + 规则/符号 {d['after'] - d['after_err']}"
              f" = {d['after']}")
        print(f"    训练集：{d['before']} -> {d['after']}（{'省' if d['gain']>0 else '亏'}"
              f"{abs(d['gain'])}）")
        if d['test_before'] is not None:
            print(f"    留出集：{d['test_before']} -> {d['test_after']}"
                  f"（{'省' if d['test_after'] < d['test_before'] else '没复现'}）")
        print(f"    噪声地板：收益需 > {d['floor']}（抽样波动量级）")
        print(f"    最终：{'值得，分裂' if d['split'] else '不值得，保持原样'}")
