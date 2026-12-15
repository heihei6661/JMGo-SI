"""
structure.py —— 只给"压缩"一个驱动，让结构和类别自己长出来

没有任何手写词表、没有词性、没有语法规则、没有类别名单。
输入只是一串符号。

机制只有一条：**反复把最常见的相邻对合并成一个新符号**（Re-Pair 式压缩）。
  - 合并出来的是"短语"（结构）
  - 然后看每个符号的左右邻居集合，邻居相同的自动归成一类（类别）

它能发现什么，完全由数据里的重复模式决定。
我唯一给的，是"越短越好"这个偏好，不是任何内容。

实验：
  语料由隐藏模板生成：限定词 名词 动词 限定词 名词 句号
  系统不知道哪个是名词、哪个是动词、甚至不知道"词"是什么。
  看它能不能自己切出结构、自己分出类别。
"""
import itertools
import random
from collections import Counter, defaultdict

# ---------------- 隐藏世界（系统看不到这些名字） ----------------
DET = [0, 1]
NOUN = [2, 3, 4, 5, 6]
VERB = [7, 8, 9]
PERIOD = 10
BOUND = 11
VOCAB = {"限定词": DET, "名词": NOUN, "动词": VERB, "句号": [PERIOD], "边界": [BOUND]}
TRUE_CLASS = {}
for name, syms in VOCAB.items():
    for s in syms:
        TRUE_CLASS[s] = name


def corpus(n_sent=300, seed=0):
    rng = random.Random(seed)
    seq = []
    for _ in range(n_sent):
        seq += [rng.choice(DET), rng.choice(NOUN), rng.choice(VERB),
                rng.choice(DET), rng.choice(NOUN), PERIOD, BOUND]
    return seq


# ---------------- 唯一的机制：合并最常见的相邻对 ----------------
def repair(seq, max_rules=40, min_freq=8):
    seq = list(seq)
    rules = []
    nxt = max(seq) + 1
    while len(rules) < max_rules:
        c = Counter(zip(seq, seq[1:]))
        if not c:
            break
        (a, b), f = c.most_common(1)[0]
        if f < min_freq:
            break
        new = nxt
        nxt += 1
        rules.append((new, a, b, f))
        out, i = [], 0
        while i < len(seq):
            if i + 1 < len(seq) and seq[i] == a and seq[i + 1] == b:
                out.append(new)
                i += 2
            else:
                out.append(seq[i])
                i += 1
        seq = out
    return seq, rules


# ---------------- 类别：左右邻居集合相同 ----------------
def classes(seq):
    left, right = defaultdict(set), defaultdict(set)
    for i, s in enumerate(seq):
        if i > 0:
            left[s].add(seq[i - 1])
        if i + 1 < len(seq):
            right[s].add(seq[i + 1])
    sig = {s: (frozenset(left[s]), frozenset(right[s])) for s in left}
    groups = defaultdict(list)
    for s, g in sig.items():
        groups[g].append(s)
    return groups


def purity(groups, terminals):
    """自动分的类 vs 真实词性：每组取多数，算加权纯度"""
    ok = tot = 0
    for g, members in groups.items():
        ms = [m for m in members if m in terminals]
        if not ms:
            continue
        c = Counter(TRUE_CLASS.get(m, "?") for m in ms)
        ok += c.most_common(1)[0][1]
        tot += len(ms)
    return ok / max(tot, 1)


def name_of(s):
    if s in TRUE_CLASS:
        return f"{TRUE_CLASS[s]}{s - min(VOCAB[TRUE_CLASS[s]]) + 1}"
    return f"#{s}"


if __name__ == "__main__":
    seq0 = corpus()
    terminals = set(range(12))
    print("=" * 74)
    print("输入：一串符号，没有任何标注")
    print("  " + " ".join(name_of(s) for s in seq0[:24]) + " ...")
    print(f"  总长度 {len(seq0)}")

    seq, rules = repair(seq0)
    print("\n" + "=" * 74)
    print("压缩后自己发现的短语（前 12 条规则）")
    for (new, a, b, f) in rules[:12]:
        print(f"  {name_of(new)} = {name_of(a)} {name_of(b)}    出现 {f} 次")
    print(f"\n  长度 {len(seq0)} -> {len(seq)}   "
          f"压缩 {len(seq0)/max(len(seq),1):.2f} : 1   （规则 {len(rules)} 条）")

    print("\n" + "=" * 74)
    print("自己分出来的类别（左右邻居集合相同）")
    groups = classes(seq0)
    term_groups = {g: ms for g, ms in groups.items() if any(m in terminals for m in ms)}
    for i, (g, ms) in enumerate(sorted(term_groups.items(), key=lambda kv: -len(kv[1]))):
        names = [name_of(m) for m in sorted(ms)]
        c = Counter(TRUE_CLASS.get(m, "?") for m in ms)
        print(f"  类{i}: {names}   -> 多数是「{c.most_common(1)[0][0]}」")
    print(f"\n  与真实词性的加权纯度：{purity(groups, terminals):.1%}")

    print("\n" + "=" * 74)
    print("注意：")
    print("  我从没告诉它哪些是名词、哪些是动词，也没给词表。")
    print("  它只是不停地把最常见的相邻对粘起来，再看谁和谁出现在同样的上下文里。")
    print("  类别是压缩的副产品，不是我写进去的。")
