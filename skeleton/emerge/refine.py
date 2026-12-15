"""
refine.py —— 让它在"规律不成立"的地方，自己造子类

之前遇到 "名词 → 动词类" 只有 50% 命中，处理方式是丢掉这条假设。
但 50% 不是"没有规律"，是"这个类太粗"：名词里其实混了两种角色。

这一版给它一个动作：**当一个类的后继出现分裂时，不要丢掉假设，先造子类。**
  名词（一个粗类）后继：约 50% 动词、50% 句号
  -> 不是规律不成立
  -> 是"名词"这个类混了主语名词和宾语名词
  -> 按后继分裂成两个子类
  -> 两条规则各自 100%

语料（真实结构，系统看不到）：
  限定词 [名词A] 动词 限定词 [名词B] 句号
  名词A = {n1,n2}，名词B = {n3,n4}
  两类名词的"左邻居"完全一样（都是限定词），所以粗聚类必然把它们合成一类。
  只有在后继上才能分开——这正是细化的入口。
"""
from collections import Counter, defaultdict

DET = ["d1", "d2"]
NA = ["n1", "n2"]        # 主语位
NB = ["n3", "n4"]        # 宾语位
VERB = ["v1", "v2"]
PERIOD, BOUND = "。", "|"
SYMS = DET + NA + NB + VERB + [PERIOD, BOUND]
TRUE = {**{s: "限定词" for s in DET}, **{s: "名词A" for s in NA},
        **{s: "名词B" for s in NB}, **{s: "动词" for s in VERB},
        PERIOD: "句号", BOUND: "边界"}


def corpus(n, seed=0):
    import random
    rng = random.Random(seed)
    seq = []
    for _ in range(n):
        seq += [rng.choice(DET), rng.choice(NA), rng.choice(VERB),
                rng.choice(DET), rng.choice(NB), PERIOD, BOUND]
    return seq


def coarse_classes(seq):
    """只用左邻居聚类：名词A 和 名词B 的左邻居都是限定词，必然被合并"""
    left = defaultdict(set)
    for a, b in zip(seq, seq[1:]):
        left[b].add(a)
    groups = defaultdict(list)
    for s in sorted(set(seq)):
        groups[frozenset(left[s])].append(s)
    return sorted(groups.values(), key=lambda g: -len(g))


def succ(seq, s):
    return Counter(b for a, b in zip(seq, seq[1:]) if a == s)


def bimodal(dist):
    tot = sum(dist.values())
    if not tot:
        return False
    parts = [v / tot for v in dist.values() if v / tot > 0.2]
    return len(parts) >= 2 and max(parts) < 0.85


def refine(cls, seq, coarse):
    """按「后继落在哪个粗类」来分裂"""
    idx = {s: i for i, c in enumerate(coarse) for s in c}
    buckets = defaultdict(list)
    for s in cls:
        d = succ(seq, s)
        if not d:
            continue
        votes = Counter()
        for x, c in d.items():
            votes[idx.get(x, -1)] += c
        buckets[votes.most_common(1)[0][0]].append(s)
    return [sorted(v) for v in buckets.values() if v]


def precision(cls, seq, target):
    tot = hit = 0
    for s in cls:
        for a, b in zip(seq, seq[1:]):
            if a != s:
                continue
            tot += 1
            hit += int(b in target)
    return hit / max(tot, 1)


if __name__ == "__main__":
    train = corpus(500, seed=1)
    test = corpus(300, seed=2)
    coarse = coarse_classes(train)

    print("=" * 74)
    print("粗聚类（只看左邻居）")
    for i, g in enumerate(coarse):
        print(f"  类{i}: {g}")

    noun_cls = max(coarse, key=lambda g: sum(1 for s in g if s in NA + NB))
    print(f"\n  名词类（粗）：{noun_cls}")
    verb_cls = next(g for g in coarse if any(s in VERB for s in g))
    print(f"  动词类（粗）：{verb_cls}")

    print("\n" + "=" * 74)
    print("发现异常：这个粗类的后继分成两簇")
    for s in noun_cls:
        d = succ(train, s)
        tot = sum(d.values())
        desc = ", ".join(f"{x}:{c/tot:.0%}" for x, c in d.most_common())
        print(f"  {s} 后面 -> {desc}")
    print(f"  是否双峰：{bimodal(succ(train, noun_cls[0]))}")

    print("\n  结论：不是'名词→动词'不成立，是'名词'这个类太粗。")

    print("\n" + "=" * 74)
    print("自己造子类（按后继落在哪个粗类分裂）")
    subs = refine(noun_cls, train, coarse)
    for i, g in enumerate(subs):
        main = succ(train, g[0]).most_common(1)[0][0]
        main_cls = next(c for c in coarse if main in c)
        print(f"  子类{i}: {g}   主要后继类 {main_cls}   "
              f"纯度 {precision(g, train, main_cls):.1%}")

    print("\n" + "=" * 74)
    print("细化前后的规则（留出集验证）")
    before = precision(noun_cls, test, verb_cls)
    print(f"  细化前：名词类 → 动词类      {before:.1%}   -> 只能丢掉")
    for i, g in enumerate(subs):
        main = succ(train, g[0]).most_common(1)[0][0]
        main_cls = next(c for c in coarse if main in c)
        p = precision(g, test, main_cls)
        print(f"  细化后：子类{i} → {main}所在类   {p:.1%}   -> 可以收下")

    print("\n" + "=" * 74)
    print("它自己造的子类 vs 真实角色")
    for i, g in enumerate(subs):
        roles = Counter(TRUE[s] for s in g)
        print(f"  子类{i}: {g}   -> 真实角色 {dict(roles)}")
    print("\n  真实的两个角色是 {n1,n2} 和 {n3,n4}。")
    print("  它没被告知这两个角色，只是发现'这个类的行为分裂了'，就自己分了。")
