"""
mechanism.py —— 从"哪条规则覆盖了它"到"它是怎么发生的"

扁平规则：形状=圆 -> 会滚
机制链：  形状=圆 -> 接触=点 -> 摩擦=低 -> 会滚

区别不是好看，是**预测不同**：
  把一个方块强行改成"低摩擦"，它会滚吗？
    扁平规则：形状=方 -> 不会滚
    机制链：  摩擦=低 -> 会滚      （形状只是通过摩擦起作用）

世界（系统不知道结构）：
  S 形状（1=圆，0=方）
  C 接触（1=点接触，0=面接触）   <- 由 S 决定
  F 摩擦（1=低，0=高）           <- 由 C 决定
  R 会滚（1=会，0=不会）         <- 由 F 决定

要做三件事：
  1. 用干预找出谁影响谁（每个变量动手改一下）
  2. 排出链条（谁在最上游）
  3. 回答"为什么"和"如果干预中间变量会怎样"
"""
import random

VARS = ["S", "C", "F", "R"]
TRUE_CHAIN = [("S", "C"), ("C", "F"), ("F", "R")]


def bern(rng):
    return 1 if rng.random() < 0.5 else 0


def noisy(rng, v, p=0.92):
    return v if rng.random() < p else 1 - v


def gen(n, rng, do=None):
    d = dict(do) if do else {}
    out = []
    for _ in range(n):
        S = d.get("S", bern(rng))
        C = d.get("C", noisy(rng, S))
        F = d.get("F", noisy(rng, C))
        R = d.get("R", noisy(rng, F))
        out.append({"S": S, "C": C, "F": F, "R": R})
    return out


def effect(var, target, rng, n=4000):
    a = gen(n, rng, {var: 1})
    b = gen(n, rng, {var: 0})
    pa = sum(r[target] for r in a) / n
    pb = sum(r[target] for r in b) / n
    return abs(pa - pb)


def discover(rng, th=0.2):
    """对每个变量动手，看它能影响谁；影响得越多越在上游"""
    downstream = {v: set() for v in VARS}
    for v in VARS:
        for t in VARS:
            if t != v and effect(v, t, rng) > th:
                downstream[v].add(t)
    order = sorted(VARS, key=lambda v: (-len(downstream[v]), VARS.index(v)))
    chain = [(order[i], order[i + 1]) for i in range(len(order) - 1)]
    return downstream, order, chain


def why(chain, start, end):
    path = [start]
    cur = start
    while cur != end:
        nxt = next((b for a, b in chain if a == cur), None)
        if nxt is None:
            return None
        path.append(nxt)
        cur = nxt
    return path


if __name__ == "__main__":
    N = 20
    ok = 0
    for s in range(N):
        rng = random.Random(s)
        ds, order, chain = discover(rng)
        ok += int(set(chain) == set(TRUE_CHAIN))
    print("=" * 78)
    print("1) 用干预发现的影响关系")
    rng = random.Random(0)
    ds, order, chain = discover(rng)
    for v in VARS:
        print(f"  动 {v} -> 影响 {sorted(ds[v])}")
    print(f"\n  上游顺序：{' > '.join(order)}")
    print(f"  发现链条：{' -> '.join(f'{a}->{b}' for a, b in chain)}")
    print(f"  与真实链条一致：{ok}/{N} = {ok/N:.0%}")

    print("\n" + "=" * 78)
    print("2) 回答'为什么'")
    path = why(chain, "S", "R")
    state = {"S": "圆", "C": "点接触", "F": "低摩擦", "R": "会滚"}
    print(f"  为什么圆的东西会滚？")
    print("    " + " → ".join(f"{p}={state[p]}" for p in path))
    print("  扁平规则只能给：S=圆 -> R=会滚（没有中间）")

    print("\n" + "=" * 78)
    print("3) 关键对照：干预中间变量")
    print("  问：一个方块，但强行让它'低摩擦'，会滚吗？")
    # 扁平规则：S=0 -> R=0
    flat = 0
    # 机制：S=0 -> C=0；但 F 被强制为 1；R=F -> 1
    mech = 1
    # 真实世界：do(S=0, F=1) -> R 由 F 决定
    rng = random.Random(3)
    truth = sum(r["R"] for r in gen(4000, rng, {"S": 0, "F": 1})) / 4000
    print(f"    扁平规则：{flat}（形状=方 -> 不会滚）")
    print(f"    机制链  ：{mech}（摩擦=低 -> 会滚）")
    print(f"    真实世界：P(R=1 | do(S=0,F=1)) = {truth:.2f}")
    print("    -> 机制链对，扁平规则错。")

    print("\n" + "=" * 78)
    print("这就是'解释'和'复述规律'的区别：")
    print("  复述：它属于'会滚'这条规律。")
    print("  解释：形状决定接触，接触决定摩擦，摩擦决定滚。")
    print("  解释能预测干预，复述不能。")
