"""
predict.py —— 同样的数据，两种驱动：压缩（频次） vs 预测（信息量）

语料里故意埋了两样东西：
  F  高频噪声：随机插在任意位置，出现次数很多，但对"下一个是什么"毫无帮助
  M  稀有标记：只出现在动词前面，出现次数很少，但一出现就能大幅确定下一个符号

判据：
  压缩驱动会先抓住 F（因为频次高）
  预测驱动会先抓住 M 和 "限定词→名词" 这类（因为信息量大）

输出：
  1) 两种驱动各自排出的前 10 个结构
  2) 这些结构在留出语料上的"解释力"（能消掉多少不确定性）
"""
import math
import random
from collections import Counter
from fractions import Fraction

DET = [0, 1]
NOUN = [2, 3, 4, 5, 6]
VERB = [7, 8, 9]
PERIOD, BOUND = 10, 11
NOISE, MARK = 12, 13

TRUE = {}
for name, syms in [("限定词", DET), ("名词", NOUN), ("动词", VERB),
                   ("句号", [PERIOD]), ("边界", [BOUND]),
                   ("噪声", [NOISE]), ("标记", [MARK])]:
    for s in syms:
        TRUE[s] = name


def corpus(n_sent, seed, noise_p=0.18, mark_p=0.15):
    rng = random.Random(seed)
    seq = []
    for _ in range(n_sent):
        sent = [rng.choice(DET), rng.choice(NOUN), rng.choice(VERB),
                rng.choice(DET), rng.choice(NOUN), PERIOD, BOUND]
        if rng.random() < mark_p:
            sent.insert(2, MARK)                       # 标记紧贴动词之前
        # 随机插入噪声
        out = []
        for s in sent:
            if rng.random() < noise_p:
                out.append(NOISE)
            out.append(s)
        seq += out
    return seq


def pair_stats(seq):
    c1 = Counter(seq)
    c2 = Counter(zip(seq, seq[1:]))
    N = len(seq) - 1
    return c1, c2, N


def lift(a, b, c1, c2, N):
    """互信息强度的精确有理数形式：p(a,b)/(p(a)p(b))，全整数运算"""
    return Fraction(c2[(a, b)] * N, c1[a] * c1[b])


def mi(a, b, c1, c2, N):
    return math.log2(float(lift(a, b, c1, c2, N)))


def name(s):
    if s in TRUE:
        idx = s - min(x for x in TRUE if TRUE[x] == TRUE[s]) + 1
        return f"{TRUE[s]}{idx}"
    return f"#{s}"


def utility(S, seq, c1, c2, N):
    """这套结构在留出文本上能消掉多少不确定性（每个位置的比特数）"""
    tot = 0.0
    for pair in zip(seq, seq[1:]):
        if pair in S:
            tot += mi(pair[0], pair[1], c1, c2, N)
    return tot / max(len(seq) - 1, 1)


if __name__ == "__main__":
    train = corpus(400, seed=1)
    test = corpus(100, seed=2)
    c1, c2, N = pair_stats(train)
    pairs = [(a, b) for (a, b), c in c2.items() if c >= 5]

    by_freq = sorted(pairs, key=lambda ab: -c2[ab])[:10]
    by_info = sorted(pairs, key=lambda ab: -lift(ab[0], ab[1], c1, c2, N))[:10]
    # 频次 × 信息量：既要常见，也要真的有信息
    by_gain = sorted(pairs, key=lambda ab: -(c2[ab] * lift(ab[0], ab[1], c1, c2, N)))[:10]

    print("=" * 74)
    print("压缩驱动（频次最高）")
    for ab in by_freq:
        print(f"  {name(ab[0])} → {name(ab[1])}   出现 {c2[ab]:3d} 次   "
              f"信息量 {mi(*ab, c1, c2, N):+.2f} bit")
    Sf = set(by_freq)
    print(f"  这 10 个结构在留出文本上的解释力：{utility(Sf, test, c1, c2, N):.3f} bit/位置")

    print("\n" + "=" * 74)
    print("预测驱动（信息量最高，要求出现 ≥5 次）")
    for ab in by_info:
        print(f"  {name(ab[0])} → {name(ab[1])}   出现 {c2[ab]:3d} 次   "
              f"信息量 {mi(*ab, c1, c2, N):+.2f} bit")
    Si = set(by_info)
    print(f"  这 10 个结构在留出文本上的解释力：{utility(Si, test, c1, c2, N):.3f} bit/位置")

    print("\n" + "=" * 74)
    print("预测驱动·加权版（频次 × 提升度，无对数）")
    for ab in by_gain:
        print(f"  {name(ab[0])} → {name(ab[1])}   出现 {c2[ab]:3d} 次   "
              f"信息量 {mi(*ab, c1, c2, N):+.2f} bit   "
              f"贡献 {c2[ab]*mi(*ab, c1, c2, N):7.1f}")
    Sg = set(by_gain)
    print(f"  这 10 个结构在留出文本上的解释力：{utility(Sg, test, c1, c2, N):.3f} bit/位置")

    print("\n" + "=" * 74)
    print("三种排序的横向对比")
    print("=" * 74)
    print(f"{'排序':<22}{'含噪声':>8}{'含稀有标记':>12}{'单条平均强度':>14}{'总解释量':>12}")
    for tag, S in [("频次（压缩）", Sf), ("信息量（预测）", Si), ("频次×提升度", Sg)]:
        noise = sum(1 for ab in S if NOISE in ab)
        mark = "是" if any(MARK in ab for ab in S) else "否"
        avg = sum(mi(*ab, c1, c2, N) for ab in S) / len(S)
        print(f"{tag:<22}{noise:>5}/10{mark:>12}{avg:>13.2f}{utility(S, test, c1, c2, N):>12.3f}")

    print("\n" + "=" * 74)
    print("两个关键符号的处境")
    for s in (NOISE, MARK):
        print(f"  {name(s)}：出现 {c1[s]} 次", end="")
        best = max(((a, b) for (a, b) in pairs if a == s or b == s),
                   key=lambda ab: lift(ab[0], ab[1], c1, c2, N), default=None)
        if best:
            print(f"，最强关联 {name(best[0])}→{name(best[1])} 的信息量 "
                  f"{mi(*best, c1, c2, N):+.2f} bit")
        else:
            print("，没有任何稳定关联")

    print("\n" + "=" * 74)
    print("结论")
    print(f"  频次榜里有 {sum(1 for ab in by_freq if NOISE in ab)}/10 条是噪声；"
          f"信息量榜里有 {sum(1 for ab in by_info if NOISE in ab)}/10 条")
    print(f"  稀有标记 {name(MARK)}：出现 {c1[MARK]} 次（占 {c1[MARK]/len(train):.1%}），"
          f"{'进入' if MARK in [x for ab in by_info for x in ab] else '没有进入'}信息量榜")
    print("  频次告诉你'什么常见'，信息量告诉你'什么有用'。")
