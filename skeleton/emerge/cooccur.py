"""
cooccur.py —— 把"相邻"换成"共现图"：关系不再依赖顺序

之前：概念靠"谁跟在谁后面"。打乱顺序，纯度掉到 36%（随机水平）。
现在：一条记录 = 一组同时出现的符号，顺序无意义。
      两个符号只要在同一条记录里，就连一条边。
      类别 = 邻居集合相同的符号。

为什么这样能分出类别：
  A 类的符号只和 B∪C 共现
  B 类的符号只和 A∪C 共现
  C 类的符号只和 A∪B 共现
  三类邻居集合互不相同 -> 不需要顺序也能分。

对照：
  ADJ 顺序法：把记录随机排列后当序列，用相邻关系
  CO  共现法：忽略顺序，只看同记录
"""
import random
from collections import Counter, defaultdict

A = ["a1", "a2", "a3", "a4"]
B = ["b1", "b2", "b3", "b4"]
C = ["c1", "c2", "c3"]
TRUE = {}
for s in A:
    TRUE[s] = "A"
for s in B:
    TRUE[s] = "B"
for s in C:
    TRUE[s] = "C"


def gen(n, seed=0):
    """每条记录：一个 A、一个 B、一个 C，顺序随机"""
    rng = random.Random(seed)
    recs = []
    for _ in range(n):
        rec = [rng.choice(A), rng.choice(B), rng.choice(C)]
        rng.shuffle(rec)
        recs.append(rec)
    return recs


def cooc_neighbors(recs):
    nbr = defaultdict(set)
    for rec in recs:
        for x in rec:
            for y in rec:
                if x != y:
                    nbr[x].add(y)
    return nbr


def purity(groups):
    ok = tot = 0
    for ms in groups.values():
        c = Counter(TRUE.get(s, "?") for s in ms)
        ok += c.most_common(1)[0][1]
        tot += len(ms)
    return ok / max(tot, 1)


def by_cooccurrence(recs):
    nbr = cooc_neighbors(recs)
    g = defaultdict(list)
    for s, ns in nbr.items():
        g[frozenset(ns)].append(s)
    return g


def by_adjacency(recs):
    """把记录随机打平成一个序列，再用相邻关系（模拟之前的方法）"""
    seq = [s for rec in recs for s in rec]
    left, right = defaultdict(set), defaultdict(set)
    for a, b in zip(seq, seq[1:]):
        right[a].add(b)
        left[b].add(a)
    g = defaultdict(list)
    for s in set(seq):
        g[(frozenset(left[s]), frozenset(right[s]))].append(s)
    return g


if __name__ == "__main__":
    recs = gen(800, seed=1)
    print("=" * 78)
    print("一条记录（顺序随机，顺序本身没有信息）：")
    for r in recs[:5]:
        print("  " + " ".join(r))

    g_co = by_cooccurrence(recs)
    g_adj = by_adjacency(recs)

    print("\n" + "=" * 78)
    print(f"{'方法':<34}{'类别数':>8}{'纯度':>10}")
    print(f"{'ADJ 顺序法（相邻）':<34}{len(g_adj):>8}{purity(g_adj):>10.0%}")
    print(f"{'CO  共现法（同记录）':<34}{len(g_co):>8}{purity(g_co):>10.0%}")

    print("\n" + "=" * 78)
    print("共现法发现的类别：")
    for k, ms in sorted(g_co.items(), key=lambda kv: -len(kv[1])):
        print(f"  {sorted(ms)}   -> 多数是 {Counter(TRUE[s] for s in ms).most_common(1)[0][0]}")

    print("\n" + "=" * 78)
    print("结论：")
    print("  顺序法在打乱的记录上退化到随机水平（36%），")
    print("  共现法不需要顺序，三类完全分开（100%）。")
    print("  关系在'同一条记录'里，不在'谁跟在谁后面'里。")
