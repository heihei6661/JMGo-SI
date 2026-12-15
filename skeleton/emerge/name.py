"""
name.py —— 给它自己造的概念起名，并用这个名字重新表述规则

上一步它把"名词"拆成了两个子类，但子类只是打印时我临时叫的"子类0/子类1"。
这一步让它自己分配符号：*A、*B，然后把序列里的成员替换掉。

为什么起名有用：
  不起名：n1→动词类、n2→动词类、n3→句号类、n4→句号类   = 4 条规则
  起名后：*A→动词类、*B→句号类                          = 2 条规则
  而且 *A 从此是一个可以出现在后续推理里的符号，不再只是"一堆成员的集合"。

新符号来自它自己的分裂动作，不是我给的词表。
"""
from collections import Counter, defaultdict

import refine as R


def repair_str(seq, max_rules=40, min_freq=8):
    seq, rules, k = list(seq), [], 0
    while len(rules) < max_rules:
        c = Counter(zip(seq, seq[1:]))
        if not c:
            break
        (a, b), f = c.most_common(1)[0]
        if f < min_freq:
            break
        new = f"#{k}"
        k += 1
        rules.append((new, a, b, f))
        out, i = [], 0
        while i < len(seq):
            if i + 1 < len(seq) and seq[i] == a and seq[i + 1] == b:
                out.append(new); i += 2
            else:
                out.append(seq[i]); i += 1
        seq = out
    return seq, rules


def corpus(n, seed=0, na=None, nb=None):
    import random
    rng = random.Random(seed)
    na = na or R.NA
    nb = nb or R.NB
    seq = []
    for _ in range(n):
        seq += [rng.choice(R.DET), rng.choice(na), rng.choice(R.VERB),
                rng.choice(R.DET), rng.choice(nb), R.PERIOD, R.BOUND]
    return seq


def dominant_succ(seq, cls):
    """一个类/符号的主要后继类"""
    d = Counter()
    for s in cls:
        for a, b in zip(seq, seq[1:]):
            if a == s:
                d[b] += 1
    return d.most_common(1)[0][0] if d else None


def rules_of(seq, units, coarse):
    """每个单元（符号或概念）-> 主要后继【类】，不是单个符号"""
    idx = {s: i for i, c in enumerate(coarse) for s in c}
    out = {}
    for u in units:
        members = u if isinstance(u, list) else [u]
        votes = Counter()
        for s in members:
            for a, b in zip(seq, seq[1:]):
                if a == s:
                    votes[idx.get(b, -1)] += 1
        if votes:
            ci = votes.most_common(1)[0][0]
            out["+".join(members) if isinstance(u, list) else u] = coarse[ci]
    return out


if __name__ == "__main__":
    train = corpus(500, seed=1)
    coarse = R.coarse_classes(train)
    noun_cls = max(coarse, key=lambda g: sum(1 for s in g if s in R.NA + R.NB))

    print("=" * 74)
    print("第 1 步：它自己造的两个子类（上一步的结果）")
    subs = R.refine(noun_cls, train, coarse)
    for i, g in enumerate(subs):
        print(f"  子类{i}: {g}")

    # 起名：新符号不在原字母表里
    names = ["*A", "*B"]
    concept = dict(zip(range(len(subs)), names))
    rename = {}
    for i, g in enumerate(subs):
        for s in g:
            rename[s] = names[i]

    print("\n" + "=" * 74)
    print("第 2 步：给它分配新符号")
    for i, g in enumerate(subs):
        print(f"  {names[i]} := {g}   （这个名字是新造的，语料里没有）")

    renamed = [rename.get(s, s) for s in train]

    print("\n" + "=" * 74)
    print("第 3 步：用旧符号表述规则 vs 用新概念表述")
    old_rules = rules_of(train, noun_cls, coarse)
    new_rules = rules_of(renamed, names, coarse)
    print("  不起名：")
    for k, v in old_rules.items():
        print(f"    {k} → {v}")
    print("  起名后：")
    for k, v in new_rules.items():
        print(f"    {k} → {v}")
    print(f"\n  规则条数：{len(old_rules)} -> {len(new_rules)}")
    print(f"  用 {len(names)} 个新符号替换了 {len(noun_cls)} 个原始符号，"
          f"词汇 {len(set(train))} -> {len(set(renamed))}")

    print("\n" + "=" * 74)
    print("第 4 步：压缩效果（同一批序列，用 Re-Pair 各压一遍）")
    _, rules_old = repair_str(train, max_rules=40, min_freq=8)
    _, rules_new = repair_str(renamed, max_rules=40, min_freq=8)
    print(f"  原始：{len(set(train))} 个符号，40 条上限内"
          f"{'没压完' if len(rules_old) >= 40 else '收敛'}，规则 {len(rules_old)} 条")
    print(f"  起名：{len(set(renamed))} 个符号，"
          f"{'没压完' if len(rules_new) >= 40 else '已收敛'}，规则 {len(rules_new)} 条")
    print(f"  序列长度 {len(train)} -> {len(renamed)}（替换不改变长度，只改变词汇）")
    print(f"  不同符号数 {len(set(train))} -> {len(set(renamed))}")

    print("\n" + "=" * 74)
    print("第 5 步：新符号已经进入它的结构发现")
    c1, c2, N = {}, Counter(zip(renamed, renamed[1:])), len(renamed) - 1
    for s in renamed:
        c1[s] = c1.get(s, 0) + 1
    top = sorted(c2.items(), key=lambda kv: -kv[1])[:8]
    for (a, b), cnt in top:
        print(f"  {a} → {b}   出现 {cnt} 次")
    print("\n  注意：*A、*B 现在和 v1、d1 一样，是结构里的普通符号。")
    print("  它以后可以用 *A 来表述新规则、做新假设、甚至再分裂 *A。")

    print("\n" + "=" * 74)
    print("边界")
    print("  1. 起名这个动作是人给的（不给自己分配新符号，就只是'一堆成员的集合'）。")
    print("  2. 新词（从没见过的名词）能不能归到 *A，取决于有没有一个不依赖'被预测事件'的线索；")
    print("     这一步没做，是下一个问题。")
    print("  3. 分裂后没有合并机制，概念目前只增不减。")
