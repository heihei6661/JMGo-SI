"""
second_order.py —— 用「邻居的类」而不是「邻居本身」来定义概念

一阶签名：  A 的前面是 d1，B 的前面是 d2      -> 看起来不同（错）
二阶签名：  A 的前面是【限定词类】，B 也是      -> 相同（对）
            v1 的前面是【名词类】，| 的前面是【句号类】 -> 不同（对）

先有鸡还是先有蛋：
  要算"邻居属于哪一类"，得先有类；类又是靠比较签名来的。
解法：固定点迭代。先用粗聚类给一批初始类，再用它们互相描述，反复到不再变化。
"""
import math
import random
from collections import Counter, defaultdict

A = ["a1", "a2"]
B = ["b1", "b2"]
C = ["c1", "c2"]
VERB = ["v1"]
P, BOUND = "。", "|"
TRUE = {}
for s in A + B:
    TRUE[s] = "主语名词"
for s in C:
    TRUE[s] = "宾语名词"
TRUE.update({**{s: "限定词" for s in ["d1", "d2"]}, "v1": "动词",
             P: "句号", BOUND: "边界"})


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


def initial_partition(seq):
    """粗聚类：只按左邻居的具体符号分组"""
    left = defaultdict(set)
    for a, b in zip(seq, seq[1:]):
        left[b].add(a)
    groups = defaultdict(list)
    for s in sorted(set(seq)):
        groups[frozenset(left[s])].append(s)
    part = {}
    for i, (g, ms) in enumerate(sorted(groups.items(), key=lambda kv: -len(kv[1]))):
        for s in ms:
            part[s] = i
    return part, [sorted(v) for k, v in sorted(groups.items(), key=lambda kv: -len(kv[1]))]


def signatures(seq, part):
    """每个符号的签名 = (主要前驱类, 主要后继类)"""
    lc = defaultdict(Counter)
    rc = defaultdict(Counter)
    for a, b in zip(seq, seq[1:]):
        rc[a][part[b]] += 1
        lc[b][part[a]] += 1
    sig = {}
    for s in part:
        L = lc[s].most_common(1)[0][0] if lc[s] else -1
        R = rc[s].most_common(1)[0][0] if rc[s] else -1
        sig[s] = (L, R)
    return sig, lc, rc


def refine(seq, part):
    sig, _, _ = signatures(seq, part)
    groups = defaultdict(list)
    for s, g in sig.items():
        groups[g].append(s)
    new = {}
    for i, (g, ms) in enumerate(sorted(groups.items())):
        for s in ms:
            new[s] = i
    return new


def score(seq, part):
    """全局成本：每个类按'多数后继'预测的错误数 + 类数（模型大小）"""
    groups = defaultdict(list)
    for s, c in part.items():
        groups[c].append(s)
    errors = 0
    for ms in groups.values():
        cnt = Counter(b for a, b in zip(seq, seq[1:]) if a in ms)
        errors += sum(cnt.values()) - (max(cnt.values()) if cnt else 0)
    return errors + len(groups), errors, len(groups)


def as_sets(part):
    g = defaultdict(set)
    for s, c in part.items():
        g[c].add(s)
    return frozenset(frozenset(v) for v in g.values())


def show(part, title):
    groups = defaultdict(list)
    for s, c in part.items():
        groups[c].append(s)
    print(f"  {title}")
    for c in sorted(groups, key=lambda k: -len(groups[k])):
        ms = sorted(groups[c])
        roles = Counter(TRUE.get(s, "?") for s in ms)
        main = roles.most_common(1)[0]
        print(f"    类{c}: {str(ms):<28} 多数角色「{main[0]}」 {main[1]}/{len(ms)}")


if __name__ == "__main__":
    train = gen(700, seed=1)
    test = gen(500, seed=2)

    part, init_groups = initial_partition(train)
    print("=" * 76)
    print("初始（一阶：按左邻居的具体符号分组）")
    for i, g in enumerate(init_groups):
        print(f"  类{i}: {g}")

    print("\n" + "=" * 76)
    print("固定点迭代（用邻居的类重新签名）")
    seen = [as_sets(part)]
    history = [part]
    for it in range(1, 8):
        part = refine(train, part)
        s = as_sets(part)
        show(part, f"第 {it} 轮")
        if s in seen:
            print(f"\n  第 {it} 轮回到了之前出现过的划分 -> 出现循环")
            break
        seen.append(s)
        history.append(part)

    # 迭代会震荡：用全局成本在循环里挑最好的那个，而不是停在最后一个
    scored = [(score(train, p), i, p) for i, p in enumerate(history)]
    scored.sort(key=lambda x: x[0][0])
    best_cost, best_i, best_part = scored[0]
    print("\n" + "=" * 76)
    print("各轮全局成本（错误数 + 类数，越小越好）")
    for (cost, err, k), i, _ in scored:
        print(f"  第{i}轮：总 {cost:4d} = 错误 {err:4d} + 类 {k}")
    print(f"\n  选定第 {best_i} 轮（成本最低）")
    part = best_part

    print("\n" + "=" * 76)
    print("最终检查（关键的两条）")
    groups = defaultdict(list)
    for sym, c in part.items():
        groups[c].append(sym)
    def cls_of(s):
        return part[s]
    ab_same = cls_of("a1") == cls_of("b1") == cls_of("a2") == cls_of("b2")
    vp_diff = cls_of("v1") != cls_of(BOUND)
    print(f"  A 组和 B 组是同一个概念？      {'是 ✅' if ab_same else '否 ❌'}")
    print(f"  动词 v1 和边界 | 是不同概念？  {'是 ✅' if vp_diff else '否 ❌'}")

    print("\n" + "=" * 76)
    print("留出集上验证：每个概念的主要后继")
    for c, ms in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        cnt = Counter(b for a, b in zip(test, test[1:]) if a in ms)
        tot = sum(cnt.values())
        top, n = cnt.most_common(1)[0] if cnt else ("-", 0)
        print(f"  {str(sorted(ms)):<30} -> {top:<3} {n}/{tot} = {n/max(tot,1):.0%}")

    print("\n" + "=" * 76)
    print("它现在能说的话：")
    print("  'A 和 B 前面都是限定词类、后面都是动词类' -> 同一个概念")
    print("  'v1 前面是名词类，| 前面是句号类'         -> 不同概念")
    print("  这两句都只用到'类'，没有用到具体符号。")
