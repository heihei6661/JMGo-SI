"""
segment.py —— 连"词"都不给：从连续字符里自己切

之前：问句已经是 token 列表，我只去掉了"特征"的手工提取。
现在：输入是一串连续字符，没有空格、没有词表。
     它要先用 BPE/Re-Pair 把高频片段合并成"词"，再按上下文聚类，最后路由。

关键设计：测试用没见过的同义词，且**和训练词不共享任何字**。
  WHY: 为什么 / 缘何
  CF : 如果   / 倘若
  字符级路由靠"为/什/么"这些字，遇到"缘/何"就瞎；
  但 BPE 会把"缘何"切出来，聚类按上下文把它归到反事实/原因类。
"""
import random
from collections import Counter, defaultdict

ENT = ["甲", "乙", "丙", "丁"]
PROP = ["滚", "电", "叠"]
END = "吗"
SEP = "§"          # 不参与合并的边界
WHY = ["为什么", "缘何"]
IF = ["如果", "倘若"]


def make_q(kind, cue, e, p):
    if kind == "WHY":
        return e + cue + p + END
    if kind == "CF":
        return cue + e + p + END
    return e + p + END


def corpus(n=900, seed=0):
    rng = random.Random(seed)
    s = ""
    for _ in range(n):
        k = rng.choice(["WHY", "CF", "OTHER"])
        e, p = rng.choice(ENT), rng.choice(PROP)
        if k == "WHY":
            s += make_q("WHY", rng.choice(WHY), e, p) + SEP
        elif k == "CF":
            s += make_q("CF", rng.choice(IF), e, p) + SEP
        else:
            s += make_q("OTHER", None, e, p) + SEP
    return s


def learn_bpe(text, min_freq=25, max_rules=80):
    """把字符序列里最常见的相邻对反复合并；返回规则和符号->字符串"""
    seq = list(text)
    sym_str = {c: c for c in set(seq)}
    nxt = 0x4e00 + 30000          # 用一串不会和汉字冲突的整数当新符号
    rules = []
    while len(rules) < max_rules:
        c = Counter(p for p in zip(seq, seq[1:]) if SEP not in p)
        if not c:
            break
        (a, b), f = c.most_common(1)[0]
        if f < min_freq:
            break
        new = nxt
        nxt += 1
        rules.append((new, a, b))
        sym_str[new] = sym_str[a] + sym_str[b]
        out, i = [], 0
        while i < len(seq):
            if i + 1 < len(seq) and seq[i] == a and seq[i + 1] == b:
                out.append(new)
                i += 2
            else:
                out.append(seq[i])
                i += 1
        seq = out
    return rules, sym_str, seq


def encode(s, rules):
    seq = list(s)
    for new, a, b in rules:
        out, i = [], 0
        while i < len(seq):
            if i + 1 < len(seq) and seq[i] == a and seq[i + 1] == b:
                out.append(new)
                i += 2
            else:
                out.append(seq[i])
                i += 1
        seq = out
    return seq


def cluster(encoded, sym_str):
    left, right = defaultdict(set), defaultdict(set)
    for a, b in zip(encoded, encoded[1:]):
        right[a].add(b)
        left[b].add(a)
    groups = defaultdict(set)
    for s in set(encoded):
        if sym_str.get(s) == SEP:
            continue
        groups[(frozenset(left[s]), frozenset(right[s]))].add(s)
    cid = {}
    for i, (g, ms) in enumerate(sorted(groups.items(), key=lambda kv: -len(kv[1]))):
        for s in ms:
            cid[s] = i
    return cid, groups


from dt import id3, predict


if __name__ == "__main__":
    text = corpus(900, seed=1)
    rules, sym_str, enc = learn_bpe(text)

    print("=" * 78)
    print("从连续字符里自己合并出来的片段（按长度挑）")
    long = sorted({sym_str[s] for s in sym_str if len(sym_str[s]) >= 2},
                  key=lambda s: -len(s))[:12]
    print("  " + "  ".join(long))

    cid, groups = cluster(enc, sym_str)
    print("\n" + "=" * 78)
    print("按上下文聚出来的词类（只看片段，不看标签）")
    for i, (g, ms) in enumerate(sorted(groups.items(), key=lambda kv: -len(kv[1]))):
        strs = sorted({sym_str[m] for m in ms})
        short = [s for s in strs if len(s) <= 3]
        if short:
            print(f"  类{i}: {short[:8]}")

    # 标注数据：只见过 为什么 / 如果
    rng = random.Random(5)
    train, test = [], []
    for kind, cues, bucket in [("WHY", ["为什么"], train), ("CF", ["如果"], train),
                               ("OTHER", [None], train)]:
        for _ in range(12):
            q = make_q(kind, rng.choice(cues) if cues else None,
                       rng.choice(ENT), rng.choice(PROP))
            bucket.append((q, kind))
    for kind, cues, bucket in [("WHY", ["缘何"], test), ("CF", ["倘若"], test),
                               ("OTHER", [None], test)]:
        for _ in range(12):
            q = make_q(kind, rng.choice(cues) if cues else None,
                       rng.choice(ENT), rng.choice(PROP))
            bucket.append((q, kind))

    # 字符级基线
    char_vocab = sorted({ch for q, _ in train for ch in q})
    def char_feats(q):
        return {ch: (ch in q) for ch in char_vocab}

    def cluster_feats(q):
        seq = encode(q, rules)
        d = {f"c{i}": False for i in range(len(groups))}
        for tok in seq:
            c = cid.get(tok)
            if c is not None:
                d[f"c{c}"] = True
        return d

    for mode in ["CHAR", "BPE+CLUST"]:
        if mode == "CHAR":
            Xtr = [char_feats(q) for q, _ in train]
            Xte = [char_feats(q) for q, _ in test]
        else:
            Xtr = [cluster_feats(q) for q, _ in train]
            Xte = [cluster_feats(q) for q, _ in test]
        tree = id3(list(zip(Xtr, [y for _, y in train])), list(Xtr[0].keys()))
        ok = sum(1 for x, (_, y) in zip(Xte, test) if predict(tree, x) == y)
        print(f"\n  【{mode}】路由正确 {ok}/{len(test)} = {ok/len(test):.0%}")

    print("\n" + "=" * 78)
    print("这一步去掉了什么：")
    print("  没有词表、没有分词器。'词'是它从字符里合并出来的高频片段。")
    print("  测试用的'缘何/倘若'训练时一次都没见过，字符也不共享。")
    print("  字符级基线只能瞎猜；BPE 切出来的片段靠上下文归了类，路由就通了。")
