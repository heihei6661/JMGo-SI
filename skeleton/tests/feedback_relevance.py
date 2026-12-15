"""
feedback_relevance.py —— 从后果里学“什么重要”，而不是从结构里推

世界：
  六个二值变量；payoff 只看 X5：
    动作 A 赢当 X5=1；动作 B 赢当 X5=0
  结构上 X1/X2 是上游（X3_t = X1_{t-1}, X4_t = X2_{t-1}），
  但它们在 payoff 里完全没用——结构和相关性故意错位。

系统：
  初始先验偏向结构上游（X1/X2）。
  每轮只能测 1 个变量，然后选 A/B，最后只看到赢/输。
  假设空间：12 个假设 = (变量 v, 规则 r)，r 表示“v=1 时选 A 还是 B”。
  从赢/输更新假设权重；测量哪个变量由后验质量 + 探索决定。
  不告诉它 payoff 依赖 X5，也不告诉它规则。

对照：
  固定结构策略（一直测 X1/X2，不更新）
  随机测 + 随机选
  oracle（测 X5，知道规则）
"""
import random
from collections import defaultdict

from relevance import stream, out_degree, VARS

A, B = 0, 1


def hypothesis_space():
    return [(v, r) for v in VARS for r in (0, 1)]  # r=0: v=1 时选 A；r=1: v=1 时选 B


def pred_win(h, action, measured_v, val):
    """在假设 h 下，测到 measured_v=val 时选 action 的胜率"""
    v, r = h
    if v != measured_v:
        return 0.5                      # 没测到关键变量，边际 0.5
    if val == 1:
        return 0.9 if (action == A) == (r == 0) else 0.1
    return 0.9 if (action == B) == (r == 0) else 0.1


def sample_state(rng):
    return {v: rng.randint(0, 1) for v in VARS}


def true_win(state, action):
    # A 赢当 X5=1；B 赢当 X5=0
    return 1 if (action == A and state["X5"] == 1) or (action == B and state["X5"] == 0) else 0


def run_learner(seed, episodes=120, eps_measure=0.25, eps_action=0.1):
    rng = random.Random(seed)
    data = stream(seed, T=300)
    deg = out_degree(data)
    prior = {v: 0.2 + 0.3 * deg[v] for v in VARS}
    norm = sum(prior.values())
    w = {}
    for h in hypothesis_space():
        w[h] = prior[h[0]] / norm / 2.0    # 每个变量下两条规则各一半

    conv = None
    meas_x5 = 0
    win_hist = []
    for ep in range(episodes):
        mass = defaultdict(float)
        for h, ww in w.items():
            mass[h[0]] += ww
        eps_m = eps_measure if ep < 40 else 0.03
        eps_a = eps_action if ep < 40 else 0.02
        if rng.random() < eps_m:
            v = rng.choice(VARS)
        else:
            v = max(VARS, key=lambda x: mass[x])
        if ep < 30 and v == "X5":
            meas_x5 += 1

        state = sample_state(rng)
        val = state[v]

        expA = sum(ww * pred_win(h, A, v, val) for h, ww in w.items())
        expB = sum(ww * pred_win(h, B, v, val) for h, ww in w.items())
        if rng.random() < eps_a:
            a = rng.choice((A, B))
        else:
            a = A if expA >= expB else B

        win = true_win(state, a)
        win_hist.append(win)

        # 更新：测到的变量下，假设能预测则乘 1/0；没测到的乘 0.5
        new = {}
        for h, ww in w.items():
            if h[0] == v:
                p = 1.0 if (pred_win(h, a, v, val) >= 0.5) == bool(win) else 1e-6
            else:
                p = 0.5
            new[h] = max(ww * p, 1e-12)
        s = sum(new.values())
        w = {h: ww / s for h, ww in new.items()}

        if conv is None:
            mass_x5 = sum(ww for h, ww in w.items() if h[0] == "X5")
            if mass_x5 > 0.8:
                conv = ep + 1

    win_last = sum(win_hist[-30:]) / 30
    return conv, meas_x5 / 30, win_last


def run_fixed(seed, episodes=120):
    rng = random.Random(seed)
    data = stream(seed, T=300)
    deg = out_degree(data)
    v = max(VARS, key=lambda x: deg[x])
    wins = []
    for _ in range(episodes):
        state = sample_state(rng)
        a = A if state[v] == 1 else B
        wins.append(true_win(state, a))
    return None, 0.0, sum(wins[-30:]) / 30


def run_random(seed, episodes=120):
    rng = random.Random(seed)
    wins = []
    for _ in range(episodes):
        state = sample_state(rng)
        wins.append(true_win(state, rng.choice((A, B))))
    return None, 0.0, sum(wins[-30:]) / 30


def run_oracle(seed, episodes=120):
    rng = random.Random(seed)
    wins = []
    for _ in range(episodes):
        state = sample_state(rng)
        a = A if state["X5"] == 1 else B
        wins.append(true_win(state, a))
    return 0, 1.0, sum(wins[-30:]) / 30


if __name__ == "__main__":
    seeds = 60
    rows = {"从后果学（系统）": [], "固定结构（测X1/X2）": [], "随机": [], "oracle": []}
    for s in range(seeds):
        rows["从后果学（系统）"].append(run_learner(s))
        rows["固定结构（测X1/X2）"].append(run_fixed(s))
        rows["随机"].append(run_random(s))
        rows["oracle"].append(run_oracle(s))

    print("=" * 88)
    print("后果相关性：payoff 只依赖 X5，结构上游 X1/X2 完全没用")
    print("=" * 88)
    print(f"{'方法':<24}{'收敛轮次':>10}{'前30轮测X5':>12}{'末30轮胜率':>12}")
    for name, rs in rows.items():
        convs = [r[0] for r in rs if r[0] is not None]
        conv = sum(convs) / len(convs) if convs else None
        mx = sum(r[1] for r in rs) / len(rs)
        wl = sum(r[2] for r in rs) / len(rs)
        print(f"{name:<24}{(f'{conv:.1f}' if conv else '-'):>10}{mx:>12.0%}{wl:>12.0%}")

    print("\n" + "=" * 88)
    print("读法")
    print("  系统先验偏向 X1/X2；它们对 payoff 没用，输了之后后验应该转向 X5。")
    print("  不告诉它 payoff 依赖谁，也不告诉它规则；只给赢/输。")
