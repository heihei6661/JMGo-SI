"""
merge.py —— 概念的另一半：合并（按完整后继分布算账）

上一次失败的原因：用"后继是不是动词类"这个二分类算错误，
于是"后继是名词"和"后继是句号"都算成 0 错误，结果什么都合。

这一版用完整的后继分布：
    一个类的错误 = 出现次数 - 最常出现的那个后继的次数
    也就是"用一条'类→最常见后继'的规则去预测，会错多少次"。

分裂和合并用同一本账：
    分裂：省下的错误 > 2（新符号+新规则）+ 噪声地板
    合并：多犯的错误 < 2（省下的符号+规则）- 噪声地板
"""
import math
import random
from collections import Counter, defaultdict

A = ["a1", "a2"]
B = ["b1", "b2"]
C = ["c1", "c2"]
VERB = ["v1", "v2"]
P, BOUND = "。", "|"


def gen(n, seed=0):
    rng = random.Random(seed)
    seq = []
    for _ in range(n):
        t = rng.random()
        if t < 0.4:
            seq += ["d1", rng.choice(A), "v1"]
        elif t < 0.7:
            seq += ["d2", rng.choice(B), "v1"]
        else:
            seq += ["d1", rng.choice(C), P, BOUND]
    return seq


def coarse(seq):
    left = defaultdict(set)
    for a, b in zip(seq, seq[1:]):
        left[b].add(a)
    g = defaultdict(list)
    for s in sorted(set(seq)):
        g[frozenset(left[s])].append(s)
    return sorted(g.values(), key=lambda x: -len(x))


def succ(seq, cls):
    c = Counter()
    for a, b in zip(seq, seq[1:]):
        if a in cls:
            c[b] += 1
    return c


def err(seq, cls):
    c = succ(seq, cls)
    return sum(c.values()) - (max(c.values()) if c else 0)


def n_occ(seq, cls):
    return sum(c for c in succ(seq, cls).values())


def split_class(seq, cls):
    groups = defaultdict(list)
    for s in cls:
        c = succ(seq, {s})
        if not c:
            continue
        groups[c.most_common(1)[0][0]].append(s)
    if len(groups) < 2:
        return [sorted(cls)], 0
    gs = [sorted(v) for v in groups.values()]
    gain = err(seq, cls) - sum(err(seq, g) for g in gs)
    floor = math.isqrt(max(n_occ(seq, cls), 1))
    if gain > 2 + floor:
        return gs, gain
    return [sorted(cls)], 0


def merge_ok(seq, X, Y):
    extra = err(seq, X + Y) - err(seq, X) - err(seq, Y)
    floor = math.isqrt(max(n_occ(seq, X + Y), 1))
    return (extra <= 2 + floor), extra, floor


def describe(seq, cls):
    c = succ(seq, cls)
    if not c:
        return "-", 0, 0
    top, cnt = c.most_common(1)[0]
    return top, cnt, sum(c.values())


if __name__ == "__main__":
    train = gen(600, seed=1)
    test = gen(600, seed=2)

    print("=" * 76)
    print("1) 粗聚类（只看左邻居）")
    cs = coarse(train)
    for i, g in enumerate(cs):
        print(f"  类{i}: {g}")

    print("\n" + "=" * 76)
    print("2) 分裂：上下文一样、行为不同 -> 拆")
    concepts = []
    for g in cs:
        gs, gain = split_class(train, g)
        if len(gs) > 1:
            print(f"  {g} 分裂（省 {gain} 次错误）-> {gs}")
        concepts += gs
    print(f"  当前概念数：{len(concepts)}")

    print("\n" + "=" * 76)
    print("3) 合并：行为一样、上下文不同 -> 合")
    changed = True
    while changed:
        changed = False
        for i in range(len(concepts)):
            for j in range(i + 1, len(concepts)):
                ok, extra, floor = merge_ok(train, concepts[i], concepts[j])
                if ok:
                    a, b = concepts[i], concepts[j]
                    print(f"  合并 {a} + {b}   多犯错误 {extra} ≤ 2+噪声({floor})")
                    concepts = [c for k, c in enumerate(concepts) if k not in (i, j)]
                    concepts.append(sorted(a + b))
                    changed = True
                    break
            if changed:
                break
    print(f"  当前概念数：{len(concepts)}")

    print("\n" + "=" * 76)
    print("4) 最终概念（训练集）")
    for c in concepts:
        top, cnt, tot = describe(train, c)
        print(f"  {str(c):<24} -> {top:<4} {cnt}/{tot} = {cnt/max(tot,1):.0%}")

    print("\n" + "=" * 76)
    print("5) 留出集验证")
    for c in concepts:
        top, cnt, tot = describe(test, c)
        print(f"  {str(c):<24} -> {top:<4} {cnt}/{tot} = {cnt/max(tot,1):.0%}")

    print("\n" + "=" * 76)
    print("它做完的两件事：")
    print("  分裂 {a,c}：上下文相同、行为不同 -> 造概念")
    print("  合并 {a}+{b}：行为相同、上下文不同 -> 消概念")
    print("  判据是同一本账：多犯的错误 vs 省下的符号和规则。")
