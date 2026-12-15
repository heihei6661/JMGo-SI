"""
svo_train.py —— 真正的标注训练：句子 -> 每个 token 的 S/P/O 标签

数据：
  模板生成，空格分词，标签是 token 级 S/P/O/NONE。
  训练名词 15 个；测试名词 5 个（训练时没见过）。

模型：
  决策树（纯符号，误分类误差准则，纯整数，无梯度）。
  特征不用“当前词是什么”（否则只是背词），只用结构线索：
    位置、句长、前一个词、后一个词、是否动词/功能词。

测试：
  A 同模板 + 新名词（词没见过，结构见过）
  B 新结构（和字并列，训练时没见过）
对照：
  位置启发式：第一个词=S，第二个=P，第三个=O
"""
import random
from collections import Counter

NOUNS = ["香蕉", "西瓜", "电脑", "书包", "杯子", "钥匙", "苹果", "梨",
         "桌子", "汽车", "工具", "蔬菜", "出租车", "地图", "手机",
         "雨伞", "眼镜", "帽子", "瓶子", "盒子"]
TRAIN_NOUNS = NOUNS[:15]
TEST_NOUNS = NOUNS[15:]

TEMPLATES = [
    ("{a} 是 {b}", ["S", "P", "O"], "是"),
    ("{a} 位于 {b} 上面", ["S", "P", "O", "NONE"], "位于"),
    ("{a} 不 在 {b} 上面", ["S", "NONE", "P", "O", "NONE"], "在"),
    ("所有 {a} 都 是 {b}", ["NONE", "S", "NONE", "P", "O"], "是"),
]
FUNC = {"不", "都", "所有", "上面", "和"}
VERBS = {"是", "位于", "在"}


def gen(n, nouns, rng):
    data = []
    for _ in range(n):
        t, labels, verb = TEMPLATES[rng.randrange(len(TEMPLATES))]
        a, b = rng.choice(nouns), rng.choice(nouns)
        toks = t.format(a=a, b=b).split()
        data.append((toks, labels, (a, verb, b)))
    return data


def feats(toks, i):
    return {
        "pos": "first" if i == 0 else ("last" if i == len(toks) - 1 else "mid"),
        "idx": str(i),
        "len": str(len(toks)),
        "is_verb": str(toks[i] in VERBS),
        "is_func": str(toks[i] in FUNC),
        "prev_func": str(i > 0 and toks[i - 1] in (FUNC | VERBS)),
        "next_func": str(i + 1 < len(toks) and toks[i + 1] in (FUNC | VERBS)),
    }


FEATURES = ["pos", "idx", "len", "is_verb", "is_func", "prev_func", "next_func"]


def majority(data):
    return Counter(l for _, l in data).most_common(1)[0][0]


def split_cost(data, f):
    """纯整数准则：按特征分组后，各组“非多数类”的个数之和"""
    groups = {}
    for x, l in data:
        groups.setdefault(x[f], []).append(l)
    cost = 0
    for g in groups.values():
        c = Counter(g)
        cost += len(g) - max(c.values())
    return cost


def id3(data, depth=0, max_depth=8):
    labels = [l for _, l in data]
    base_cost = len(data) - max(Counter(labels).values())
    if len(set(labels)) == 1 or depth >= max_depth or len(data) < 4:
        return majority(data)
    best_f, best_cost = None, len(data) + 1
    for f in FEATURES:
        cost = split_cost(data, f)
        if cost < best_cost:
            best_cost, best_f = cost, f
    if best_f is None or best_cost >= base_cost:
        return majority(data)
    groups = {}
    for x, l in data:
        groups.setdefault(x[best_f], []).append((x, l))
    return {"f": best_f, "fallback": majority(data),
            "kids": {v: id3(g, depth + 1, max_depth) for v, g in groups.items()}}


def predict(tree, x):
    if not isinstance(tree, dict):
        return tree
    v = x[tree["f"]]
    return predict(tree["kids"].get(v, tree["fallback"]), x)


def train(data):
    ex = [(feats(toks, i), labels[i]) for toks, labels, _ in data
          for i in range(min(len(toks), len(labels)))]
    return id3(ex)


def extract(toks, tree):
    roles = [predict(tree, feats(toks, i)) for i in range(len(toks))]
    s = next((toks[i] for i, r in enumerate(roles) if r == "S"), None)
    p = next((toks[i] for i, r in enumerate(roles) if r == "P"), None)
    o = next((toks[i] for i, r in enumerate(roles) if r == "O"), None)
    return (s, p, o)


def position_baseline(toks):
    return (toks[0] if toks else None,
            toks[1] if len(toks) > 1 else None,
            toks[2] if len(toks) > 2 else None)


def evaluate(test, model=None):
    ok = 0
    for toks, _, gold in test:
        pred = extract(toks, model) if model else position_baseline(toks)
        ok += int(pred == gold)
    return ok / len(test)


if __name__ == "__main__":
    rng = random.Random(0)
    test = gen(200, TEST_NOUNS, rng)

    print("=" * 84)
    print("标注训练：token 级 S/P/O，决策树（整数准则，无梯度）")
    print("=" * 84)
    print(f"{'训练句数':<10}{'同模板+新名词':>16}{'新结构（被字/把字）':>20}")
    for n in (10, 30, 80, 200, 600):
        train_data = gen(n, TRAIN_NOUNS, rng)
        tree = train(train_data)
        acc = evaluate(test, tree)

        # 新结构：被字句 / 把字句，语序和训练里的 SVO 不同
        struct = []
        for _ in range(100):
            a, b = rng.choice(TEST_NOUNS), rng.choice(TEST_NOUNS)
            if rng.random() < 0.5:
                struct.append((f"{b} 被 {a} 吃 了".split(), None, (a, "吃", b)))
            else:
                struct.append((f"{a} 把 {b} 吃 了".split(), None, (a, "吃", b)))
        sacc = evaluate(struct, tree)
        print(f"{n:<10}{acc:>16.0%}{sacc:>20.0%}")

    print("\n对照：位置启发式（第一个=S，第二个=P，第三个=O）")
    print(f"   同模板+新名词：{evaluate(test):.0%}")
    struct = []
    for _ in range(100):
        a, b = rng.choice(TEST_NOUNS), rng.choice(TEST_NOUNS)
        if rng.random() < 0.5:
            struct.append((f"{b} 被 {a} 吃 了".split(), None, (a, "吃", b)))
        else:
            struct.append((f"{a} 把 {b} 吃 了".split(), None, (a, "吃", b)))
    print(f"   新结构：{evaluate(struct):.0%}")

    print("\n" + "=" * 84)
    print("读法")
    print("  同模板+新名词：结构见过、词没见过，训练后能从 0 提到很高。")
    print("  新结构：训练里没有被字/把字的标注，模型没有可学的规则，提升为 0。")
    print("  标签只有 S/P/O，否定/量化/辖域不在标签里，模型学不到。")
    print("  训练准则：误分类误差（整数）；模型是离散树，推理无浮点。")
    print("  唯一出现除法的是准确率这个指标，不是模型参数。")
