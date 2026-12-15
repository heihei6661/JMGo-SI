"""
registers.py —— 双登记簿 + 用它自己的词汇生成假设

一、结构发现分两本账（上一轮实验的结论：一个标量不够）
   主流簿：频次 × 信息量   -> 大体量、稳定的结构
   例外簿：信息量高 + 支持度低 -> 稀有但决定性的结构

二、类别由"显著邻居"决定（不是频次邻居）
   两个符号左右邻居集合相同，就归为一类；噪声因为和谁都不显著，自己成类。

三、假设生成（这一步是新的）
   系统在例外簿里看到：稀有符号 M 后面总跟着某个动词。
   它没有停在" M→动词2 "这种个案上，而是把右边换成它自己发现的类：
       假设：M 后面跟的是【动词类】
   然后拿留出语料去验证这个假设。

   关键：这条假设在数据里从未出现过。数据只给了 M→动词2 / M→动词3 / M→动词1。
   "M 标记动词类" 是它自己抽象出来的。

评价：
   精确率（M 后面确实是动词类吗）
   对比基准（不看 M 时，下一个是动词类的比例）
   覆盖（这条假设管多少种动词，个案假设管多少种）
"""
from collections import Counter, defaultdict
from fractions import Fraction

import predict as P

LIFT_TH = Fraction(3, 2)      # 显著关联门槛：1.5 倍
MIN_SUP = 5                   # 例外簿的最低支持度
MIN_SIG = 20                  # 类别签名只用主流关联（稀有例外不参与，否则会把类撕开）


def discover(seq):
    c1, c2, N = P.pair_stats(seq)
    # 只用"常见邻居"来定签名：稀有符号（1.3% 的标记）不参与，
    # 否则它会把同一个类撕成两半——这正是双登记簿原则在类别层的应用。
    keep = {s for s in c1 if c1[s] >= 0.02 * len(seq)}
    left, right = defaultdict(set), defaultdict(set)
    for (a, b), cnt in c2.items():
        if a in keep:
            left[b].add(a)
        if b in keep:
            right[a].add(b)
    sig = {s: (frozenset(left[s]), frozenset(right[s])) for s in c1}
    groups = defaultdict(list)
    for s, g in sig.items():
        groups[g].append(s)
    cls_of = {}
    for i, (g, ms) in enumerate(sorted(groups.items(), key=lambda kv: -len(kv[1]))):
        for s in ms:
            cls_of[s] = i
    return c1, c2, N, groups, cls_of


def registers(c1, c2, N):
    pairs = [(a, b) for (a, b), c in c2.items() if c >= MIN_SUP]
    mainstream = sorted(pairs, key=lambda ab: -c2[ab] * P.mi(ab[0], ab[1], c1, c2, N))[:12]
    # 例外：支持度低（稀有）但信息量高
    rare = [(a, b) for (a, b) in pairs if c2[(a, b)] < 60]
    exception = sorted(rare, key=lambda ab: -P.lift(ab[0], ab[1], c1, c2, N))[:8]
    return mainstream, exception


def evaluate_hypothesis(a, b, cls_of, test):
    """假设：a 后面跟的是 b 所在的类。在留出语料上验证。"""
    target_cls = cls_of[b]
    occ = [(x, y) for x, y in zip(test, test[1:]) if x == a]
    hit = sum(1 for x, y in occ if cls_of.get(y) == target_cls)
    base_occ = [y for x, y in zip(test, test[1:])]
    base = sum(1 for y in base_occ if cls_of.get(y) == target_cls) / max(len(base_occ), 1)
    return dict(
        support=len(occ),
        precision=hit / max(len(occ), 1),
        base=base,
        lift=1.0,
        exact=sum(1 for x, y in occ if y == b) / max(len(occ), 1),
    )


if __name__ == "__main__":
    train = P.corpus(400, seed=1)
    test = P.corpus(100, seed=2)
    c1, c2, N, groups, cls_of = discover(train)
    mainstream, exception = registers(c1, c2, N)

    print("=" * 74)
    print(f"自己发现的类别：{len(groups)} 个")
    for i, (g, ms) in enumerate(sorted(groups.items(), key=lambda kv: -len(kv[1]))):
        print(f"  类{i}: {[P.name(m) for m in sorted(ms)]}")

    print("\n" + "=" * 74)
    print("主流簿（频次 × 信息量）")
    for ab in mainstream[:8]:
        print(f"  {P.name(ab[0])} → {P.name(ab[1])}  出现 {c2[ab]:3d}  "
              f"信息量 {P.mi(*ab, c1, c2, N):+.2f}")

    print("\n" + "=" * 74)
    print("例外簿（信息量高 + 支持度低）")
    for ab in exception[:8]:
        print(f"  {P.name(ab[0])} → {P.name(ab[1])}  出现 {c2[ab]:3d}  "
              f"信息量 {P.mi(*ab, c1, c2, N):+.2f}")

    print("\n" + "=" * 74)
    print("从例外簿生成假设：不记个案，换成它自己发现的类")
    for ab in exception[:3]:
        a, b = ab
        if c1[a] > 60:            # 只看真正稀有的左侧符号
            continue
        r = evaluate_hypothesis(a, b, cls_of, test)
        print(f"\n  观察到：{P.name(a)} → {P.name(b)}   （支持 {c2[ab]}）")
        print(f"  假设：  {P.name(a)} 后面跟的是【类{cls_of[b]}】")
        print(f"  留出语料验证：出现 {r['support']} 次，"
              f"属于该类 {r['precision']:.1%}；不看 {P.name(a)} 的基准是 {r['base']:.1%}")
        print(f"  如果只记个案（下一个正好是 {P.name(b)}）：{r['exact']:.1%}")

    print("\n" + "=" * 74)
    print("它做了什么：")
    print("  数据只给了 'M→动词2'、'M→动词3'、'M→动词1' 三个个案。")
    print("  'M 标记动词类' 这条假设，数据里没有——是把它自己发现的类代进去得到的。")
    print("  然后它用留出语料验证，而不是直接相信。")
