"""
use_concepts.py —— 用它自己发现的概念来提假设

前面两套东西第一次接起来：
  emerge/second_order.py  发现概念（用邻居的类描述类）
  think/idle.py           例外簿 -> 抽象 -> 验证

这一版不是"用我给的类"，而是：
  1. 它先自己发现概念（主语名词、宾语名词、动词、限定词、标记、噪声……）
  2. 再从例外簿里挑稀有结构
  3. 把个案里的具体符号换成【它自己发现的那个概念】
  4. 留出集验证

语料里埋了一个稀有标记 M，只出现在动词前。
数据只会给出 M→v1、M→v2、M→v3 三个个案。
如果它真用概念，应该得到 "M → 动词类"，并在留出集上 100%，
而不是三个各 33% 的个案。
"""
import os
import random
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "emerge"))
import second_order as S

A = ["a1", "a2"]
B = ["b1", "b2"]
C = ["c1", "c2"]
V = ["v1", "v2", "v3"]
DETS = ["d1", "d2"]
P, BOUND = "。", "|"
MARK, F = "M", "F"

TRUE = {}
for s in A + B:
    TRUE[s] = "主语名词"
for s in C:
    TRUE[s] = "宾语名词"
for s in V:
    TRUE[s] = "动词"
for s in DETS:
    TRUE[s] = "限定词"
TRUE.update({P: "句号", BOUND: "边界", MARK: "标记", F: "噪声"})


def gen(n, seed=0, mark_p=0.12, noise_p=0.06):
    rng = random.Random(seed)
    seq = []
    for _ in range(n):
        t = rng.random()
        if t < 0.35:
            chunk = ["d1", rng.choice(A)]
            if rng.random() < mark_p:
                chunk.append(MARK)
            chunk.append(rng.choice(V))
        elif t < 0.65:
            chunk = ["d2", rng.choice(B)]
            if rng.random() < mark_p:
                chunk.append(MARK)
            chunk.append(rng.choice(V))
        else:
            chunk = ["d1", rng.choice(C), P, BOUND]
        for s in chunk:
            if rng.random() < noise_p:
                seq.append(F)
            seq.append(s)
    return seq


def discover(seq):
    part, _ = S.initial_partition(seq)
    history = [part]
    seen = [S.as_sets(part)]
    for _ in range(6):
        part = S.refine(seq, part)
        sig = S.as_sets(part)
        if sig in seen:
            break
        seen.append(sig)
        history.append(part)
    best = min(history, key=lambda p: S.score(seq, p)[0])
    return best


def concept_of(part, s):
    return frozenset(x for x, c in part.items() if c == part[s])


def groups(part):
    g = defaultdict(list)
    for s, c in part.items():
        g[c].append(s)
    return g


if __name__ == "__main__":
    train = gen(900, seed=1)
    test = gen(500, seed=2)

    print("=" * 78)
    print("第 1 步：它自己发现的概念（二阶签名 + 全局成本）")
    part = discover(train)
    gs = groups(part)
    for c, ms in sorted(gs.items(), key=lambda kv: -len(kv[1])):
        ms = sorted(ms)
        roles = Counter(TRUE.get(s, "?") for s in ms)
        main = roles.most_common(1)[0]
        print(f"  {str(ms):<32} 多数角色「{main[0]}」 {main[1]}/{len(ms)}")

    print("\n" + "=" * 78)
    print("第 2 步：例外簿（稀有 + 强关联）")
    c1 = Counter(train)
    c2 = Counter(zip(train, train[1:]))
    N = len(train) - 1
    rare = {s for s in c1 if c1[s] < 0.05 * len(train)}
    print(f"  稀有符号：{sorted(rare)}")

    cands = {}
    for (a, b), cnt in c2.items():
        if a not in rare or cnt < 3:
            continue
        lift = cnt * N / (c1[a] * c1[b])
        if lift < 2:
            continue
        key = (a, part[b])
        if key not in cands or cnt > cands[key][1]:
            cands[key] = (b, cnt, lift)

    print(f"  候选 {len(cands)} 条，按支持度排序：")
    for (a, cl), (b, cnt, lift) in sorted(cands.items(), key=lambda kv: -kv[1][1]):
        print(f"    {a} → 概念{list(concept_of(part, b))}（个案 {b}）"
              f"  支持 {cnt}  提升 {lift:.2f}")

    print("\n" + "=" * 78)
    print("第 3 步：抽象 + 留出集验证（精确率 ≥90% 才接受）")
    acc, rej = [], []
    for (a, cl), (b, cnt, lift) in sorted(cands.items(), key=lambda kv: -kv[1][1]):
        members = concept_of(part, b)
        occ = [y for x, y in zip(test, test[1:]) if x == a]
        hit = sum(1 for y in occ if y in members)
        prec = hit / max(len(occ), 1)
        base = sum(1 for _, y in zip(test, test[1:]) if y in members) / max(len(test) - 1, 1)
        exact = sum(1 for y in occ if y == b) / max(len(occ), 1)
        rec = dict(a=a, b=b, members=sorted(members), n=len(occ), prec=prec,
                   base=base, exact=exact, cnt=cnt)
        (acc if (prec >= 0.9 and len(occ) >= 5) else rej).append(rec)

    print(f"\n  接受 {len(acc)} 条：")
    for r in acc:
        print(f"    {r['a']} → {r['members']}   "
              f"{r['prec']:.1%}（{r['n']} 次）基准 {r['base']:.1%}")
        print(f"      个案规则 {r['a']} → {r['b']} 只有 {r['exact']:.1%}")
    print(f"\n  拒绝 {len(rej)} 条（精确率不够，可能被别的成分打断了）：")
    for r in rej:
        print(f"    {r['a']} → {r['members']}   {r['prec']:.1%}（{r['n']} 次）")

    print("\n" + "=" * 78)
    print("它用到了什么：")
    print("  假设里没有一个具体符号被写死：")
    print("  'M → 动词类' 里的'动词类'，是它自己从数据里发现、并用来描述别的概念的那一组。")
    print("  数据只给了 M→v1、M→v2、M→v3 三个个案；类级假设是它自己抽象出来的。")
