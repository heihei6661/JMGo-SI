"""
truth.py —— 让自长出来的概念参与对错判断

之前是两套东西：
  emerge/  能从数据里长概念，但概念只是符号之间的关系
  logic/   能判断真假，但词表是手写的

这一版把中间那根线接上：
  概念（它自己发现的）  ->  规则（概念之间的关系）  ->  判定（支持/弱/未知/矛盾）

关键区别：
  精确逻辑只能回答"真/假"；但学出来的规则永远是"95% 真"。
  所以要能表达"可断言 / 只能算倾向 / 不能断言"这三种判定，
  而不是把 95% 硬说成 100%。
"""
import os
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "emerge"))

import second_order as S
import use_concepts as U

SUPPORT_TH = 0.90
WEAK_TH = 0.50


class ConceptKB:
    def __init__(self, seq):
        self.part = U.discover(seq)
        self.cnt = defaultdict(Counter)
        for a, b in zip(seq, seq[1:]):
            self.cnt[self.c(a)][self.c(b)] += 1

    def c(self, sym):
        return U.concept_of(self.part, sym)

    def label(self, C):
        return sorted(C)

    def rules(self, C):
        tot = sum(self.cnt[C].values())
        if not tot:
            return []
        return [(D, c, tot - c, c / tot) for D, c in self.cnt[C].most_common()]

    def judge(self, a, b):
        C, D = self.c(a), self.c(b)
        tot = sum(self.cnt[C].values())
        if not tot:
            return "未知", 0.0, 0, 0
        c = self.cnt[C].get(D, 0)
        p = c / tot
        # 同时有另一个后继概念也超过门槛 -> 冲突
        strong = [d for d, cc, _, pp in self.rules(C) if pp >= SUPPORT_TH]
        if len(strong) > 1:
            return "矛盾", p, c, tot - c
        if p >= SUPPORT_TH:
            return "支持", p, c, tot - c
        if p >= WEAK_TH:
            return "弱", p, c, tot - c
        return "未知", p, c, tot - c

    def why(self, a, b, max_examples=3):
        C, D = self.c(a), self.c(b)
        ex = [f"{x}->{y}" for x, y in zip([], [])]
        return self.cnt[C].get(D, 0), sum(self.cnt[C].values())


if __name__ == "__main__":
    train = U.gen(900, seed=1)
    test = U.gen(500, seed=2)
    kb = ConceptKB(train)

    print("=" * 78)
    print("概念表（它自己发现的）")
    groups = defaultdict(list)
    for s, c in kb.part.items():
        groups[c].append(s)
    for c, ms in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        print(f"  {sorted(ms)}")

    print("\n" + "=" * 78)
    print("概念级规则（用留出集复核）")
    print(f"{'概念':<26}{'主要后继':<26}{'支持':>6}{'反例':>6}{'精确率':>8}")
    for C in sorted({kb.c(s) for s in kb.part}, key=lambda c: -len(c)):
        rs = kb.rules(C)
        if not rs:
            continue
        D, c, contra, p = rs[0]
        print(f"{str(sorted(C)):<26}{str(sorted(D)):<26}{c:>6}{contra:>6}{p:>8.1%}")

    print("\n" + "=" * 78)
    print("判定（问：X 后面跟 Y 成立吗）")
    queries = [
        ("M", "v1", "标记 → 动词"),
        ("a1", "v1", "主语名词 → 动词"),
        ("d1", "a1", "限定词 → 主语名词"),
        ("v1", "d1", "动词 → 限定词"),
    ]
    for a, b, desc in queries:
        verdict, p, c, contra = kb.judge(a, b)
        print(f"\n  {desc}（{a} → {b}）")
        print(f"    判定：{verdict}   强度 {p:.1%}（{c} 支持 / {contra} 反例）")
        if verdict == "弱":
            print(f"    -> 不能断言。证据里有别的成分打断了它。")
        elif verdict == "支持":
            print(f"    -> 可以断言，但保留 {contra} 个反例。")

    print("\n" + "=" * 78)
    print("反例长什么样（M 的 5% 不是模型错了，是数据里真的有）")
    C = kb.c("M")
    D = kb.c("v1")
    bad = Counter()
    for a, b in zip(train, train[1:]):
        if a == "M" and b not in D:
            bad[b] += 1
    print(f"  M 后面不是动词的例子：{dict(bad)}")
    print("  -> 判定里写的是 '支持，但保留反例'，不是 '永远成立'。")

    print("\n" + "=" * 78)
    print("留出集复核")
    for a, b, desc in queries:
        C, D = kb.c(a), kb.c(b)
        occ = [y for x, y in zip(test, test[1:]) if x == a]
        hit = sum(1 for y in occ if y in D)
        print(f"  {desc:<18} 留出 {hit}/{len(occ)} = {hit/max(len(occ),1):.1%}")

    print("\n" + "=" * 78)
    print("这一步接上了什么：")
    print("  规则的词表 = 它自己发现的概念（不是手写谓词）")
    print("  判定的类型 = 支持 / 弱 / 未知 / 矛盾（不是硬真硬假）")
    print("  反例被保留，而不是被抹平 —— 这是'懂'和'背'的区别")
