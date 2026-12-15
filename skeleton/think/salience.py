"""
salience.py —— 实验：不给它问题，让它自己决定「先想哪一个」

场景：
  图里有 6 个未解决的矛盾（每个类别都观察到过反例，但旧规则还写着"全是红"）。
  它不工作的时候要自己挑一个去查。挑哪个？

显著性（完全从自己的状态算，不需要人告诉它答案）：
      优先级 = 这个类别被问过的次数 × 它还有没有未解决的矛盾
  被问得越多、且还带着矛盾的，越值得先查。

对照五组：
  S 显著性（自己的使用频次）
  R 随机
  F 先进先出（发现顺序）
  O 真实收益（作弊上界，用来量 S 离最优有多远）
  W 反向（最没用的先查，下界）

指标：每查一个矛盾，整体答题准确率涨多少。
      这才是"注意力"的价值：同样的调查预算，答对更多。
"""
import random

N_CATS = 8
N_OBJ_PER_CAT = 60
EXC_RATE = 0.40          # 有矛盾的类别里，40% 的对象是反例
N_QUERIES = 400


def build(seed=0):
    rng = random.Random(seed)
    cats = [f"C{i}" for i in range(N_CATS)]
    anomalous = set(rng.sample(cats, 6))          # 6 个类别有矛盾，2 个没有
    objs = []
    for c in cats:
        for j in range(N_OBJ_PER_CAT):
            exc = (c in anomalous) and (rng.random() < EXC_RATE)
            objs.append({"cat": c, "exc": exc, "color": "蓝" if exc else "红"})
    # 查询分布：偏斜（有些类别天天被问，有些几乎没人问）
    weights = [1 / (i + 1) for i in range(N_CATS)]
    rng.shuffle(weights)
    workload = []
    for _ in range(N_QUERIES):
        c = rng.choices(cats, weights=weights)[0]
        pool = [o for o in objs if o["cat"] == c]
        workload.append(rng.choice(pool))
    return cats, sorted(anomalous), objs, workload


def accuracy(workload, resolved):
    """未解决的类别一律按旧规则答"红"；解决了的答真值"""
    ok = 0
    for o in workload:
        pred = o["color"] if o["cat"] in resolved else "红"
        ok += int(pred == o["color"])
    return ok / len(workload)


def gain_of(cat, workload):
    return sum(1 for o in workload if o["cat"] == cat and o["exc"])


def run(strategy, seed=0):
    cats, anomalous, objs, workload = build(seed)
    counts = {c: sum(1 for o in workload if o["cat"] == c) for c in cats}
    todo = list(anomalous)
    resolved = set()
    fifo = list(anomalous)
    curve = [accuracy(workload, resolved)]
    picks = []

    while todo:
        if strategy == "S":
            pick = max(todo, key=lambda c: counts[c])
        elif strategy == "R":
            pick = random.Random(seed * 100 + len(todo)).choice(todo)
        elif strategy == "F":
            pick = fifo[len(anomalous) - len(todo)]
        elif strategy == "O":
            pick = max(todo, key=lambda c: gain_of(c, workload))
        else:  # W
            pick = min(todo, key=lambda c: gain_of(c, workload))
        todo.remove(pick)
        resolved.add(pick)
        picks.append(pick)
        curve.append(accuracy(workload, resolved))
    return curve, picks, counts


if __name__ == "__main__":
    names = {"S": "显著性（自己数被问次数）", "R": "随机",
             "F": "先进先出", "O": "真实收益（作弊上界）", "W": "反向（下界）"}
    print("=" * 76)
    print("每查一个矛盾后的答题准确率（6 个矛盾，初始 0 个已解决）")
    print("=" * 76)
    hdr = "调查次数  " + "".join(f"{b:>7}" for b in range(7))
    print(hdr)
    curves = {}
    for k in ["O", "S", "R", "F", "W"]:
        cur, _, _ = run(k, seed=1)
        curves[k] = cur
        print(f"{names[k]:<22}" + "".join(f"{v:>7.1%}" for v in cur))

    print("\n" + "=" * 76)
    print("100 次试验平均：达到最终准确率 90% 需要查几次")
    print("=" * 76)
    for k in ["O", "S", "R", "F", "W"]:
        need = []
        for s in range(100):
            cur, _, _ = run(k, seed=s)
            target = cur[-1] * 0.9
            n = next(i for i, v in enumerate(cur) if v >= target)
            need.append(n)
        print(f"  {names[k]:<22} 平均 {sum(need)/len(need):.2f} 次")

    print("\n" + "=" * 76)
    print("一次具体的'想法'轨迹（S 策略，seed=1）")
    print("=" * 76)
    cur, picks, counts = run("S", seed=1)
    for i, (c, acc) in enumerate(zip(picks, cur[1:]), 1):
        print(f"  第{i}次：先查 {c}（被问 {counts[c]} 次，且它有未解决的矛盾）"
              f" -> 准确率 {cur[i-1]:.1%} → {acc:.1%}")

    print("\n" + "=" * 76)
    print("显著性完全来自自己的状态：")
    print("  被问次数 —— 它答过的题里数出来的")
    print("  未解决   —— 它自己的矛盾表里查到的")
    print("  没有任何外部信号告诉它'先查哪个'。")
