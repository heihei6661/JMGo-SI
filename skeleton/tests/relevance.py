"""
relevance.py —— 延迟相关性：先学结构，自己决定测什么，后面才揭晓什么有用

世界：
  六个二值变量，时间滞后结构：
    X3_t = X1_{t-1} xor 噪声
    X4_t = X2_{t-1} xor 噪声
    X1/X2/X5/X6 随机
  系统看一段流（没有任务、没有 payoff 信息），学“谁预测谁的下一帧”。

决策（后面才揭晓）：
  新抽一个状态；系统只能测 K=2 个变量的真实值。
  payoff：
    动作 A 赢，当且仅当 X1=1 且 X2=0
    动作 B 赢，当且仅当 X1=0 且 X2=1
  系统不知道 payoff 会依赖 X1/X2，只能靠流里学到的结构决定测谁。

指标：
  测量集是否包含 X1/X2；在 X1!=X2 的状态上，决策是否正确。
对照：
  随机测两个、测熵最大的、测入度最大的（X3/X4，孩子而不是父母）、oracle。
"""
import random
from collections import Counter

VARS = ["X1", "X2", "X3", "X4", "X5", "X6"]
K = 2
T = 400


def stream(seed, T=T):
    rng = random.Random(seed)
    prev = {v: 0 for v in VARS}
    data = []
    for _ in range(T):
        cur = {
            "X1": rng.randint(0, 1),
            "X2": rng.randint(0, 1),
            "X3": prev["X1"] ^ (1 if rng.random() < 0.2 else 0),
            "X4": prev["X2"] ^ (1 if rng.random() < 0.2 else 0),
            "X5": rng.randint(0, 1),
            "X6": rng.randint(0, 1),
        }
        data.append(cur)
        prev = cur
    return data


def lag_diff(data, i, j):
    """|P(Xj_t=1 | Xi_{t-1}=0) - P(Xj_t=1 | Xi_{t-1}=1)|"""
    c0, c1 = [0, 0], [0, 0]
    for t in range(1, len(data)):
        (c0 if data[t - 1][i] == 0 else c1)[data[t][j]] += 1
    n0, n1 = sum(c0), sum(c1)
    if not n0 or not n1:
        return 0.0
    return abs(c0[1] / n0 - c1[1] / n1)


def out_degree(data):
    deg = {v: 0 for v in VARS}
    for i in VARS:
        for j in VARS:
            if i != j and lag_diff(data, i, j) > 0.2:
                deg[i] += 1
    return deg


def in_degree(data):
    deg = {v: 0 for v in VARS}
    for i in VARS:
        for j in VARS:
            if i != j and lag_diff(data, i, j) > 0.2:
                deg[j] += 1
    return deg


def entropy(data, v):
    c = Counter(r[v] for r in data)
    n = len(data)
    return -sum((x / n) * __import__("math").log2(x / n) for x in c.values())


def choose_by(ranking):
    return sorted(VARS, key=lambda v: (-ranking[v], VARS.index(v)))[:K]


def decision(seed, measured):
    """动作 A=0 赢当 X1=1,X2=0；动作 B=1 赢当 X1=0,X2=1"""
    rng = random.Random(seed + 999)
    x1, x2 = rng.randint(0, 1), rng.randint(0, 1)
    if x1 == x2:
        return None, None          # 非信息态，两动作都 0
    win = 0 if (x1 == 1 and x2 == 0) else 1
    known = {"X1": x1, "X2": x2}
    if all(v in measured for v in ("X1", "X2")):
        return win, 1
    a = rng.randint(0, 1)          # 没测到关键变量，只能猜
    return a, int(a == win)


def run(seeds=200):
    rows = {
        "out-degree（系统）": [0, 0, 0],
        "随机测": [0, 0, 0],
        "熵最大": [0, 0, 0],
        "入度最大（孩子）": [0, 0, 0],
        "oracle": [0, 0, 0],
    }
    for s in range(seeds):
        data = stream(s)
        deg_out = out_degree(data)
        deg_in = in_degree(data)
        ent = {v: entropy(data, v) for v in VARS}
        choices = {
            "out-degree（系统）": choose_by(deg_out),
            "随机测": random.Random(s).sample(VARS, K),
            "熵最大": choose_by(ent),
            "入度最大（孩子）": choose_by(deg_in),
            "oracle": ["X1", "X2"],
        }
        for name, meas in choices.items():
            has = int("X1" in meas and "X2" in meas)
            _, ok = decision(s, meas)
            r = rows[name]
            r[0] += has
            if ok is not None:
                r[1] += ok
                r[2] += 1
    return rows, seeds


if __name__ == "__main__":
    rows, seeds = run()
    print("=" * 84)
    print("延迟相关性：先学结构，自己决定测哪两个，后面才揭晓 payoff")
    print("=" * 84)
    print(f"{'方法':<20}{'测到X1/X2':>12}{'决策正确':>12}")
    for name, (has, ok, n) in rows.items():
        print(f"{name:<20}{has/seeds:>11.0%}{ok/max(n,1):>12.0%}")

    print("\n" + "=" * 84)
    print("读法")
    print("  out-degree 是系统从流里自己学的：谁预测谁的下一帧。")
    print("  它不知道 payoff 会依赖 X1/X2；测谁是它自己按结构选的。")
    print("  随机/熵最大/入度最大都不知道该测谁。")
