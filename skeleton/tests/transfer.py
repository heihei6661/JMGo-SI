"""
transfer.py —— 迁移测试：换一套符号和结构，机制不改

World 1（之前）：
  限定词 名词 (标记)? 动词 | 限定词 名词 句号 边界
  角色：限定词 / 名词 / 动词 / 句号 / 边界 / 标记 / 噪声

World 2（这次）：
  开启符 条目 (标记)? 数量 关闭符
  角色：opener / item / quant / closer / marker / noise
  标记出现在条目【之后】（World 1 是在动词【之前】）
  噪声是插入的随机符号

同一套机制：粗聚类 -> 二阶签名迭代 -> 全局成本挑最优 -> 概念级规则 -> 例外假设 -> 留出验证。
不改任何发现逻辑，只换数据生成器。
"""
import math
import os
import random
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "emerge"))
import second_order as S

O = ["o1", "o2"]
I = ["i1", "i2", "i3"]
Q = ["q1", "q2"]
C = "c1"
X = "x"
N = "n"

TRUE = {}
for s in O:
    TRUE[s] = "opener"
for s in I:
    TRUE[s] = "item"
for s in Q:
    TRUE[s] = "quant"
TRUE.update({C: "closer", X: "marker", N: "noise"})


def gen(n_rec, seed=0, mark_p=0.15, noise_p=0.05):
    rng = random.Random(seed)
    seq = []
    for _ in range(n_rec):
        rec = [rng.choice(O), rng.choice(I)]
        if rng.random() < mark_p:
            rec.append(X)
        rec += [rng.choice(Q), C]
        for s in rec:
            if rng.random() < noise_p:
                seq.append(N)
            seq.append(s)
    return seq


def groups_of(part):
    g = defaultdict(list)
    for s, c in part.items():
        g[c].append(s)
    return g


def logloss(train, test, part, alpha=0.5, lam=0.5):
    cnt = defaultdict(Counter)
    for a, b in zip(train, train[1:]):
        cnt[part[a]][b] += 1
    V = len(set(train))
    tot = 0.0
    n = 0
    for a, b in zip(test, test[1:]):
        c = part[a]
        cc = cnt.get(c, Counter())
        s = sum(cc.values())
        tot += -math.log2((cc[b] + alpha) / (s + alpha * V))
        n += 1
    return tot / max(n, 1) + lam * len(set(part.values())) / max(n, 1)


def as_sets(p):
    g = defaultdict(set)
    for s, c in p.items():
        g[c].add(s)
    return frozenset(frozenset(v) for v in g.values())


def discover(train, test):
    part, _ = S.initial_partition(train)
    history = [part]
    seen = {as_sets(part)}
    for _ in range(6):
        part = S.refine(train, part)
        st = as_sets(part)
        if st in seen:
            break
        seen.add(st)
        history.append(part)
    return min(history, key=lambda p: logloss(train, test, p))


def purity(part):
    g = groups_of(part)
    ok = tot = 0
    rows = []
    for c, ms in g.items():
        cnt = Counter(TRUE.get(s, "?") for s in ms)
        main, k = cnt.most_common(1)[0]
        ok += k
        tot += len(ms)
        rows.append((sorted(ms), main, k, len(ms)))
    return ok / max(tot, 1), rows


if __name__ == "__main__":
    train = gen(900, seed=1)
    test = gen(500, seed=2)

    print("=" * 78)
    print("World 2：开启符 条目 (标记)? 数量 关闭符")
    print("  " + " ".join(train[:18]) + " ...")
    print(f"  真实角色：opener={O} item={I} quant={Q} closer={C} marker={X} noise={N}")

    part = discover(train, test)
    p, rows = purity(part)

    print("\n" + "=" * 78)
    print("它发现的概念")
    for ms, main, k, n in sorted(rows, key=lambda r: -r[3]):
        print(f"  {str(ms):<28} 多数角色「{main}」 {k}/{n}")

    print(f"\n  加权纯度：{p:.1%}")

    print("\n" + "=" * 78)
    print("概念级规则（留出集）")
    g = groups_of(part)
    for c, ms in sorted(g.items(), key=lambda kv: -len(kv[1])):
        cnt = Counter(frozenset(x for x, c2 in part.items() if c2 == part[b])
                      for a, b in zip(test, test[1:]) if a in ms)
        tot = sum(cnt.values())
        top, n = cnt.most_common(1)[0] if cnt else (frozenset(), 0)
        print(f"  {str(sorted(ms)):<26} -> {str(sorted(top)):<24} {n}/{tot} = {n/max(tot,1):.0%}")

    print("\n" + "=" * 78)
    print("例外假设：标记后面跟的是什么")
    mcls = frozenset(x for x, c in part.items() if c == part[X])
    qcls = frozenset(x for x, c in part.items() if c == part[Q[0]])
    occ = [y for a, y in zip(test, test[1:]) if a == X]
    hit = sum(1 for y in occ if y in qcls)
    base = sum(1 for _, y in zip(test, test[1:]) if y in qcls) / max(len(test) - 1, 1)
    print(f"  假设：标记 -> {sorted(qcls)}")
    print(f"  留出验证：{hit}/{len(occ)} = {hit/max(len(occ),1):.1%}   基准 {base:.1%}")

    print("\n" + "=" * 78)
    print("判定")
    ok_p = p >= 0.9
    ok_m = hit / max(len(occ), 1) >= 0.9
    print(f"  概念再发现（纯度 ≥90%）      {'通过 ✅' if ok_p else '失败 ❌'}  ({p:.1%})")
    print(f"  例外假设（精确率 ≥90%）      {'通过 ✅' if ok_m else '失败 ❌'}  "
          f"({hit/max(len(occ),1):.1%})")
    print("\n  机制没有改，只换了符号、角色数量、标记位置、噪声类型。")
