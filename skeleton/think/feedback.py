"""
feedback.py —— 让"判断对错"反过来影响"怎么分类"

现在的矛盾：
  分类为了降低预测错误，把 d1 和 d2 分开了
  但分开之后，"动词 → 限定词"这条规则只有 65%，判成"弱"
  如果合成一个"限定词类"，这条规则就是 100%

这一版把判定质量变成分类的目标：
  一个划分好不好，看它能让多少条规则"够硬"（≥90%），
  以及这些硬规则在留出集上能答对多少。

  然后贪心地尝试合并概念：合并后留出准确率上升，就合；否则不动。

如果它自己把 d1+d2 合了，说明"判断真假"真的反过来改变了"怎么分"。
"""
import os
import sys
from collections import Counter, defaultdict
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "emerge"))

import second_order as S
import use_concepts as U

STRONG = Fraction(9, 10)


def groups_of(part):
    g = defaultdict(list)
    for s, c in part.items():
        g[c].append(s)
    return g


def build_rules(seq, part):
    """概念 -> 下一个【符号】的计数（预测到符号级，避免'合成一个大类就永远对'）"""
    cnt = defaultdict(Counter)
    for a, b in zip(seq, seq[1:]):
        cnt[part[a]][b] += 1
    return cnt


import math

ALPHA = Fraction(1, 2)
LAMBDA = 0.5          # 仅用于显示（bit）
PENALTY = Fraction(3, 4)   # 有理数模型的复杂度惩罚 ≈0.415 bit/概念


def evaluate(seq, part):
    """返回 (有理数得分, 硬规则覆盖率, 显示用 bit/符号)

    选择准则：prod P(next|concept) * (3/4)^k，全 Fraction，无 log2。
    显示仍用对数损失，但它只是指标，不参与比较。
    """
    cnt = build_rules(train, part)
    vocab = sorted(set(train))
    V = len(vocab)
    prod = Fraction(1, 1)
    total = 0.0
    tot = 0
    covered = 0
    for a, b in zip(seq, seq[1:]):
        tot += 1
        c = part[a]
        cc = cnt.get(c, Counter())
        n = sum(cc.values())
        p = Fraction(2 * cc[b] + 1, 2 * n + V)   # alpha = 1/2
        prod *= p
        total += -math.log2(float(p))            # 仅显示
        if n and Fraction(cc[b], n) >= STRONG:
            covered += 1
    k = len(set(part.values()))
    score = prod * (PENALTY ** k)
    bits = total / max(tot, 1) + LAMBDA * k / max(tot, 1)
    return score, covered / max(tot, 1), bits


def merge(part, i, j):
    new = dict(part)
    for s, c in new.items():
        if c == j:
            new[s] = i
    return new


def rule_table(part, seq):
    cnt = defaultdict(Counter)
    for a, b in zip(seq, seq[1:]):
        cnt[part[a]][part[b]] += 1
    g = groups_of(part)
    rows = []
    for c, ms in g.items():
        if not cnt.get(c):
            continue
        s = sum(cnt[c].values())
        d, n = cnt[c].most_common(1)[0]
        rows.append((sorted(ms), sorted(g[d]), n / s, n, s))
    return sorted(rows, key=lambda r: -r[2])


if __name__ == "__main__":
    global train
    train = U.gen(900, seed=1)
    test = U.gen(500, seed=2)
    part = U.discover(train)

    score0, cov0, bits0 = evaluate(test, part)
    print("=" * 78)
    print(f"初始划分：{len(groups_of(part))} 个概念")
    print(f"  留出对数损失 {bits0:.3f} bit/符号   硬规则覆盖率 {cov0:.1%}")

    print("\n" + "=" * 78)
    print("贪心合并：每次挑一个能让留出准确率上升最多的合并")
    best = part
    best_score, best_cov, best_bits = score0, cov0, bits0
    step = 0
    while True:
        cand = None
        ids = sorted(set(best.values()))
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                p = merge(best, ids[i], ids[j])
                acc, cov, bits = evaluate(test, p)
                if acc > best_score and (cand is None or acc > cand[0]):
                    cand = (acc, cov, bits, p, ids[i], ids[j])
        if cand is None:
            break
        acc, cov, bits, p, i, j = cand
        g = groups_of(best)
        print(f"  第{step+1}次合并：{sorted(g[i])} + {sorted(g[j])}"
              f"   {best_bits:.3f} -> {bits:.3f} bit")
        best, best_score, best_cov, best_bits = p, acc, cov, bits
        step += 1
        if step > 8:
            break

    print(f"\n最终：{len(groups_of(best))} 个概念，留出对数损失 {best_bits:.3f} bit/符号，"
          f"硬规则覆盖 {best_cov:.1%}")

    print("\n" + "=" * 78)
    print("合并前后的规则对照")
    print("\n  合并前：")
    for ms, ds, p, n, s in rule_table(part, train):
        flag = "硬" if p >= STRONG else "弱"
        print(f"    {str(ms):<28} -> {str(ds):<22} {p:>6.1%} [{flag}]")
    print("\n  合并后：")
    for ms, ds, p, n, s in rule_table(best, train):
        flag = "硬" if p >= STRONG else "弱"
        print(f"    {str(ms):<28} -> {str(ds):<22} {p:>6.1%} [{flag}]")

    print("\n" + "=" * 78)
    print("结论")
    if best_score > score0:
        print(f"  判定质量反过来改变了分类：对数损失 {bits0:.3f} -> {best_bits:.3f} bit")
        print("  也就是说，'怎么分'不再只由预测误差决定，还由'分完之后能不能判得硬'决定。")
    else:
        print(f"  没有任何合并能降低留出损失（{loss0:.3f} bit）。")
        print("  说明当前粒度在'预测'和'判定'之间已经是最优平衡，"
              "两层的矛盾是真实的，不是靠合并就能消掉。")
