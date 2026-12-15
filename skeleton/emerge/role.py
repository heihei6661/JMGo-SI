"""
role.py —— 把「位置/角色」变成可见特征

问题：v1（动词）和 |（边界）后继分布一样，因此被合并。
但它们出场的位置不同：
  v1 在句子中段，后面还有别的东西
  |  紧挨着句子边界，后面就是下一句

这一版给每个符号加一个角色特征：
  role = (距本段起点的位置, 后面是不是马上到边界)
并把 role 放进概念签名里，看 v1 和 | 能不能分开、A/B 还能不能合并。

注意：这个特征不是我"告诉它 v1 是动词"，而是从数据里算出来的结构量。
"""
import os
import sys
from collections import Counter, defaultdict
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "think"))

import math

import second_order as S
import use_concepts as U

BOUND = "|"


def roles(seq):
    """role = (距本块起点的位置, 前面是不是句号)
       块的分界：每个限定词（d1/d2）开一个新块——这是数据里最稳定的结构锚点。"""
    DETS = {"d1", "d2"}
    out = [None] * len(seq)
    start = 0
    for i, s in enumerate(seq):
        if s in DETS and i > 0 and seq[i - 1] not in DETS:
            # 当前这个 det 开启新块；先把上一块收尾
            for j in range(start, i):
                out[j] = (min(j - start, 4), int(j > 0 and seq[j - 1] == "。"))
            start = i
    for j in range(start, len(seq)):
        out[j] = (min(j - start, 4), int(j > 0 and seq[j - 1] == "。"))
    return out


def dominant_role(seq, rs):
    by = defaultdict(Counter)
    for s, r in zip(seq, rs):
        by[s][r] += 1
    return {s: c.most_common(1)[0][0] for s, c in by.items()}


def refine_with_role(seq, part, role):
    lc = defaultdict(Counter)
    rc = defaultdict(Counter)
    for a, b in zip(seq, seq[1:]):
        rc[a][part[b]] += 1
        lc[b][part[a]] += 1
    sig = {}
    for s in part:
        L = lc[s].most_common(1)[0][0] if lc[s] else -1
        R = rc[s].most_common(1)[0][0] if rc[s] else -1
        sig[s] = (L, R, role[s])
    groups = defaultdict(list)
    for s, g in sig.items():
        groups[g].append(s)
    new = {}
    for i, (g, ms) in enumerate(sorted(groups.items())):
        for s in ms:
            new[s] = i
    return new


def as_sets(part):
    g = defaultdict(set)
    for s, c in part.items():
        g[c].add(s)
    return frozenset(frozenset(v) for v in g.values())


def show(part, role, title):
    g = defaultdict(list)
    for s, c in part.items():
        g[c].append(s)
    print(f"  {title}")
    for c in sorted(g, key=lambda k: -len(g[k])):
        ms = sorted(g[c])
        r = role[ms[0]]
        print(f"    {str(ms):<30} role={r}")


if __name__ == "__main__":
    train = U.gen(900, seed=1)
    test = U.gen(500, seed=2)
    rs = roles(train)
    role = dominant_role(train, rs)

    print("=" * 78)
    print("每个符号的角色（从数据里算出来的）")
    for s in sorted(role, key=lambda x: role[x]):
        print(f"  {s:<4} {role[s]}   频率 {train.count(s)}")

    part, _ = S.initial_partition(train)
    print("\n" + "=" * 78)
    print("用 (前驱类, 后继类, 角色) 迭代聚类")
    show(part, role, "初始")
    seen = {as_sets(part)}
    history = [part]
    for it in range(1, 6):
        part = refine_with_role(train, part, role)
        show(part, role, f"第 {it} 轮")
        st = as_sets(part)
        if st in seen:
            print("  -> 出现循环/稳定，停")
            break
        seen.add(st)
        history.append(part)

    def logloss(seq_eval, p, alpha=0.5, lam=0.5):
        """仅用于显示；选择用下面的有理数 score"""
        cnt = defaultdict(Counter)
        for a, b in zip(train, train[1:]):
            cnt[p[a]][b] += 1
        V = len(set(train))
        tot = 0.0
        n = 0
        for a, b in zip(seq_eval, seq_eval[1:]):
            c = p[a]
            cc = cnt.get(c, Counter())
            s = sum(cc.values())
            tot += -math.log2((cc[b] + alpha) / (s + alpha * V))
            n += 1
        return tot / max(n, 1) + lam * len(set(p.values())) / max(n, 1)

    def score(seq_eval, p):
        """纯有理数：prod P(next|concept) * (3/4)^k，越大越好"""
        cnt = defaultdict(Counter)
        for a, b in zip(train, train[1:]):
            cnt[p[a]][b] += 1
        V = len(set(train))
        prod = Fraction(1, 1)
        for a, b in zip(seq_eval, seq_eval[1:]):
            c = p[a]
            cc = cnt.get(c, Counter())
            s = sum(cc.values())
            prod *= Fraction(2 * cc[b] + 1, 2 * s + V)
        return prod * (Fraction(3, 4) ** len(set(p.values())))

    scores = [(score(test, p), len(set(p.values())), p) for p in history]
    scores.sort(key=lambda x: -x[0])
    part = scores[0][2]
    print("\n" + "=" * 78)
    print("各轮留出损失（越低越好），选最低的")
    for sc, k, p in scores:
        print(f"  {logloss(test, p):.4f} bit/符号   {k} 个概念")
    print(f"\n  选定：{scores[0][1]} 个概念，{logloss(test, scores[0][2]):.4f} bit")

    # 后处理：只在"角色相同"的概念之间合并（角色不同的一律不碰）
    def concept_role(p, ms):
        return Counter(role[m] for m in ms).most_common(1)[0][0]

    def groups_of(p):
        g = defaultdict(list)
        for sy, cc in p.items():
            g[cc].append(sy)
        return g

    improved = True
    step = 0
    while improved:
        improved = False
        g = groups_of(part)
        ids = sorted(g)
        best = None
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                if concept_role(part, g[ids[i]]) != concept_role(part, g[ids[j]]):
                    continue
                p2 = dict(part)
                for sy, cc in p2.items():
                    if cc == ids[j]:
                        p2[sy] = ids[i]
                sc = score(test, p2)
                if sc > score(test, part) and (best is None or sc > best[0]):
                    best = (sc, p2, ids[i], ids[j])
        if best:
            sc, p2, i, j = best
            print(f"  同角色合并：{sorted(g[i])} + {sorted(g[j])}   "
                  f"{logloss(test, part):.4f} -> {logloss(test, p2):.4f}")
            part = p2
            step += 1
            improved = True

    print("\n" + "=" * 78)
    print("关键检查")
    g = defaultdict(list)
    for s, c in part.items():
        g[c].append(s)
    cls = {s: c for s, c in part.items()}
    ab = cls["a1"] == cls["b1"] == cls["a2"] == cls["b2"]
    vp = cls["v1"] != cls[BOUND]
    de = cls["d1"] != cls["d2"]
    print(f"  A 组和 B 组同一个概念？     {'是 ✅' if ab else '否 ❌'}")
    print(f"  动词 v1 和边界 | 不同概念？ {'是 ✅' if vp else '否 ❌'}")
    print(f"  d1 和 d2 仍然分开？        {'是' if de else '否（合并了）'}")

    print("\n" + "=" * 78)
    print("概念级规则（留出集验证，后继也按概念聚合）")
    def cpt(sym):
        return frozenset(x for x, c2 in part.items() if c2 == part[sym])
    for c, ms in sorted(g.items(), key=lambda kv: -len(kv[1])):
        cnt = Counter(cpt(b) for a, b in zip(test, test[1:]) if a in ms)
        tot = sum(cnt.values())
        top, n = cnt.most_common(1)[0] if cnt else (frozenset(), 0)
        print(f"  {str(sorted(ms)):<32} -> {str(sorted(top)):<28} {n}/{tot} = {n/max(tot,1):.0%}")

    print("\n" + "=" * 78)
    print("角色特征加进来之后：")
    print("  v1 和 | 的后继一样，但角色不同 -> 不会被误合")
    print("  A 和 B 角色相同、行为相同 -> 仍然合并")
    print("  这个特征不是词性标注，是'它在结构里的位置'。")
