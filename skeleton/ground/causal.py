"""
causal.py —— 从"观察到 X 伴随 Y"升级到"干预 X，Y 变不变"

观察数据只能告诉你相关；要判断因果，必须动手改一个变量，看另一个变不变。

四个结构（X/Y/Z 都是 0/1）：
  chain        X -> Y
  confounder   Z -> X, Z -> Y       （X 和 Y 相关，但没有因果关系）
  collider     X -> Z <- Y          （X 和 Y 独立，但都影响 Z）
  mediator     X -> M -> Y          （X 通过 M 影响 Y）

两种估计：
  OBS  P(Y=1 | X=1) - P(Y=1 | X=0)     —— 只看
  DO   P(Y=1 | do(X=1)) - P(Y=1 | do(X=0)) —— 动手

判据：效应 > 0.2 就认为有一条边。
"""
import random
from collections import Counter

NAMES = ["chain", "confounder", "collider", "mediator"]
VARS = {
    "chain": ["X", "Y"],
    "confounder": ["Z", "X", "Y"],
    "collider": ["X", "Y", "Z"],
    "mediator": ["X", "M", "Y"],
}
TRUE_EDGES = {
    "chain": {("X", "Y")},
    "confounder": {("Z", "X"), ("Z", "Y")},
    "collider": {("X", "Z"), ("Y", "Z")},
    "mediator": {("X", "M"), ("M", "Y"), ("X", "Y")},   # X->Y 是总效应
}


def bern(rng, p=0.5):
    return 1 if rng.random() < p else 0


def noisy(rng, v, p=0.85):
    return v if rng.random() < p else 1 - v


def gen(name, n, rng, do=None):
    d = dict(do) if do else {}
    out = []
    for _ in range(n):
        if name == "chain":
            X = d.get("X", bern(rng))
            Y = d.get("Y", noisy(rng, X, 0.9))
            out.append({"X": X, "Y": Y})
        elif name == "confounder":
            Z = d.get("Z", bern(rng))
            X = d.get("X", noisy(rng, Z, 0.85))
            Y = d.get("Y", noisy(rng, Z, 0.85))
            out.append({"Z": Z, "X": X, "Y": Y})
        elif name == "collider":
            X = d.get("X", bern(rng))
            Y = d.get("Y", bern(rng))
            Z = d.get("Z", int(X == 1 and Y == 1))
            out.append({"X": X, "Y": Y, "Z": Z})
        elif name == "mediator":
            X = d.get("X", bern(rng))
            M = d.get("M", noisy(rng, X, 0.9))
            Y = d.get("Y", noisy(rng, M, 0.9))
            out.append({"X": X, "M": M, "Y": Y})
    return out


def p_y_given(data, x, xv, y):
    sub = [r for r in data if r[x] == xv]
    if not sub:
        return 0.0
    return sum(r[y] for r in sub) / len(sub)


def p_y(data, y):
    return sum(r[y] for r in data) / max(len(data), 1)


def obs_effect(name, x, y, rng, n=6000):
    data = gen(name, n, rng)
    return abs(p_y_given(data, x, 1, y) - p_y_given(data, x, 0, y))


def do_effect(name, x, y, rng, n=6000):
    a = gen(name, n, rng, do={x: 1})
    b = gen(name, n, rng, do={x: 0})
    return abs(p_y(a, y) - p_y(b, y))


def infer(name, method, rng, th=0.2):
    edges = set()
    for x in VARS[name]:
        for y in VARS[name]:
            if x == y:
                continue
            e = obs_effect(name, x, y, rng) if method == "OBS" else \
                do_effect(name, x, y, rng)
            if e > th:
                edges.add((x, y))
    return edges


def score(pred, truth):
    tp = len(pred & truth)
    fp = len(pred - truth)
    fn = len(truth - pred)
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return p, r, tp, fp, fn


if __name__ == "__main__":
    N = 20
    print("=" * 80)
    print(f"每个结构跑 {N} 次，效应阈值 0.2")
    print("=" * 80)

    for method, label in [("OBS", "OBS 只看（P(Y|X)）"), ("DO", "DO  干预（P(Y|do X)）")]:
        print(f"\n【{label}】")
        P = R = 0.0
        for name in NAMES:
            ps, rs = [], []
            for s in range(N):
                rng = random.Random(s)
                pred = infer(name, method, rng)
                p, r, tp, fp, fn = score(pred, TRUE_EDGES[name])
                ps.append(p); rs.append(r)
            P += sum(ps) / len(ps)
            R += sum(rs) / len(rs)
            print(f"  {name:<12} 精确率 {sum(ps)/len(ps):.0%}  召回率 {sum(rs)/len(rs):.0%}")
        print(f"  平均          精确率 {P/len(NAMES):.0%}  召回率 {R/len(NAMES):.0%}")

    print("\n" + "=" * 80)
    print("关键对照：confounder（Z 同时导致 X 和 Y）")
    rng = random.Random(0)
    print(f"  观察 P(Y|X):        {obs_effect('confounder', 'X', 'Y', rng):.2f}  -> 看起来 X 影响 Y")
    print(f"  干预 P(Y|do X):     {do_effect('confounder', 'X', 'Y', rng):.2f}  -> 动手改 X，Y 没变")
    print("  只看的系统会在这里画一条假边；动手的系统不会。")

    print("\n" + "=" * 80)
    print("这就是从'相关'到'因果'的全部区别：")
    print("  观察问：X 出现时 Y 是不是更常见？")
    print("  干预问：我改 X，Y 会不会跟着变？")
    print("  前者受共同原因干扰，后者不会。")
