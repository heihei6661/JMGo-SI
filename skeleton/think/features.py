"""
features.py —— 连"哪些词是线索"也自己学

之前：我手工提取特征（why / if / observed / rule_covers），再让 ID3 学路由。
现在：只给问句里的词本身，让它自己发现哪些词值得注意。

难点：训练时只见过
    为什么（解释）
    如果（反事实）
  测试时换成没见过的同义词
    为何 / 怎么会（解释）
    假如 / 要是（反事实）

两种特征：
  RAW   直接用词本身做特征 -> 没见过的词 = 没有任何特征，必挂
  CLUST 先用无标注语料把词按上下文聚类，再用"词类"做特征
        -> 没见过的词，只要上下文对，就能归到正确的类

指标：三分类路由（解释 / 反事实 / 其他）
"""
import random
from collections import Counter, defaultdict

WHY_CUES = ["为什么", "为何", "怎么会"]
IF_CUES = ["如果", "假如", "要是"]
ENTITIES = ["o0", "o1", "o2", "o3"]
PROPS = ["会滚", "导电", "能叠"]
END = "吗"
SEP = "|"


def make_question(kind, cue, ent, prop):
    if kind == "WHY":
        return [ent, cue, prop, END]
    if kind == "CF":
        return [cue, ent, prop, END]
    return [ent, prop, END]


def corpus(n=400, seed=0):
    """无标注语料：所有同义词都出现，用来聚类"""
    rng = random.Random(seed)
    seq = []
    for _ in range(n):
        k = rng.choice(["WHY", "CF", "OTHER"])
        ent = rng.choice(ENTITIES)
        prop = rng.choice(PROPS)
        if k == "WHY":
            q = make_question("WHY", rng.choice(WHY_CUES), ent, prop)
        elif k == "CF":
            q = make_question("CF", rng.choice(IF_CUES), ent, prop)
        else:
            q = make_question("OTHER", None, ent, prop)
        seq += q + [SEP]
    return seq


def clusters(seq):
    """按左右邻居集合聚类（和 emerge 里同一个思路）"""
    left, right = defaultdict(set), defaultdict(set)
    for a, b in zip(seq, seq[1:]):
        right[a].add(b)
        left[b].add(a)
    groups = defaultdict(set)
    for s in set(seq):
        groups[(frozenset(left[s]), frozenset(right[s]))].add(s)
    cid = {}
    for i, (g, ms) in enumerate(sorted(groups.items(), key=lambda kv: -len(kv[1]))):
        for s in ms:
            cid[s] = i
    return cid, groups


def q_features_raw(q, vocab):
    return {w: (w in q) for w in vocab}


def q_features_cluster(q, cid, all_clusters):
    feats = {f"c{i}": False for i in range(len(all_clusters))}
    for tok in q:
        c = cid.get(tok)
        if c is not None:
            feats[f"c{c}"] = True
    return feats


from dt import id3, predict


if __name__ == "__main__":
    seq = corpus(500, seed=1)
    cid, groups = clusters(seq)

    print("=" * 78)
    print("无标注语料里自己聚出来的词类（只看得见词，看不见标签）")
    for i, (g, ms) in enumerate(sorted(groups.items(), key=lambda kv: -len(kv[1]))):
        show = [m for m in sorted(ms) if m != SEP]
        if show:
            print(f"  类{i}: {show}")

    # 训练：只见过 为什么 / 如果
    rng = random.Random(7)
    train = []
    for kind, cues in [("WHY", ["为什么"]), ("CF", ["如果"]), ("OTHER", [None])]:
        for _ in range(12):
            ent = rng.choice(ENTITIES)
            prop = rng.choice(PROPS)
            cue = rng.choice(cues)
            q = make_question(kind if cue else "OTHER", cue, ent, prop)
            train.append((q, "WHY" if kind == "WHY" else ("CF" if kind == "CF" else "OTHER")))

    # 测试：换成没见过的同义词
    test = []
    for kind, cues in [("WHY", ["为何", "怎么会"]), ("CF", ["假如", "要是"]), ("OTHER", [None])]:
        for _ in range(10):
            ent = rng.choice(ENTITIES)
            prop = rng.choice(PROPS)
            cue = rng.choice(cues)
            q = make_question(kind if cue else "OTHER", cue, ent, prop)
            test.append((q, "WHY" if kind == "WHY" else ("CF" if kind == "CF" else "OTHER")))

    vocab = sorted({w for q, _ in train for w in q})
    print("\n" + "=" * 78)
    print(f"训练词表（没见过 为何/怎么会/假如/要是）：{vocab}")

    for mode in ["RAW", "CLUST"]:
        if mode == "RAW":
            Xtr = [q_features_raw(q, vocab) for q, _ in train]
            Xte = [q_features_raw(q, vocab) for q, _ in test]
        else:
            allc = range(len(groups))
            Xtr = [q_features_cluster(q, cid, allc) for q, _ in train]
            Xte = [q_features_cluster(q, cid, allc) for q, _ in test]
        tree = id3(list(zip(Xtr, [y for _, y in train])), list(Xtr[0].keys()))
        ok = sum(1 for x, (_, y) in zip(Xte, test) if predict(tree, x) == y)
        print(f"\n  【{mode}】路由正确 {ok}/{len(test)} = {ok/len(test):.0%}")

    print("\n" + "=" * 78)
    print("读法：")
    print("  RAW 把'为什么/如果'当成两个孤立特征，没见过的同义词一个都不匹配 -> 只能猜'其他'。")
    print("  CLUST 用无标注语料先把同义词聚成一类，测试词虽然没见过，但上下文对，")
    print("        于是落到正确的类上，路由照样成立。")
    print("  这就是'特征本身也学出来'的价值：迁移靠的是词类，不是词形。")
