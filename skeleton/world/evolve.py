"""
evolve.py —— 自己演化世界模型：固定接口，换世界，自己重建，必要时发明隐藏状态

固定接口（身体）：
  3 个二值通道（hidden 世界只暴露 1 个）
  4 个原始动作：toggle0, toggle1, toggle2, wait

系统不知道世界是什么。它按复杂度递增尝试状态表示：
  obs k=1       只看当前观测
  obs k=2/3     看最近 k 个观测
  obs_act k=2   看最近 k 个 (观测, 动作) 对
  parity        当前观测 + 每个动作执行次数的奇偶性   <- 自己发明的隐藏状态

选择：第一个测试准确率 >95% 的表示。
如果全都不行 -> 判定"不可预测"（不硬编模型）。

四个世界：
  counter  两个通道可控，一个无效
  swap     三个通道可控，规则不同
  hidden   真实状态 2 位，只观测 1 位；需要动作奇偶性才能马尔可夫
  random   观测与动作无关

另外：
  可控性表：每个动作让每个通道改变的概率
  交换世界：counter -> swap，只靠预测错误检测并重建
"""
import numpy as np

ACTIONS = ["toggle0", "toggle1", "toggle2", "wait"]


class World:
    def __init__(self, name, step_fn, obs_fn, init):
        self.name = name
        self.step_fn = step_fn
        self.obs_fn = obs_fn
        self.init = tuple(init)
        self.reset()

    def reset(self):
        self.state = self.init
        self.obs = self.obs_fn(self.state)

    def step(self, a):
        self.state = self.step_fn(self.state, a)
        self.obs = self.obs_fn(self.state)
        return self.obs


def counter():
    def step(s, a):
        s = list(s)
        if a == "toggle0":
            s[0] ^= 1
        elif a == "toggle1":
            s[1] ^= 1
        return tuple(s)
    return World("counter", step, lambda s: tuple(s), (0, 0, 0))


def swap():
    def step(s, a):
        s = list(s)
        if a == "toggle2":
            s[2] ^= 1
        elif a == "toggle1":
            s[1] ^= 1
        elif a == "toggle0":
            s[0] = s[1]
        return tuple(s)
    return World("swap", step, lambda s: tuple(s), (0, 0, 0))


def hidden():
    # 真实状态 (h, p)，只观测 h；toggle0 后 h' = h xor p, p' = 1-p
    def step(s, a):
        h, p = s
        if a == "toggle0":
            return (h ^ p, 1 - p)
        return (h, p)
    return World("hidden", step, lambda s: (s[0],), (0, 1))


def random_world(seed=0):
    rng = np.random.default_rng(seed)

    def step(s, a):
        return tuple(int(x) for x in rng.integers(0, 2, 3))
    return World("random", step, lambda s: tuple(s), (0, 0, 0))


class Agent:
    def __init__(self, kind, k, nch):
        self.kind = kind
        self.k = k
        self.nch = nch
        self.hist = []
        self.acts = []
        self.counts = {a: 0 for a in ACTIONS}
        self.model = {}
        self.visits = {}

    def reset_history(self):
        self.hist = []
        self.acts = []

    def state(self):
        if self.kind == "obs":
            h = self.hist[-self.k:]
            pad = [(-1,) * self.nch] * (self.k - len(h))
            return tuple(pad + h)
        if self.kind == "obs_act":
            pairs = list(zip(self.hist, self.acts))[-self.k:]
            pad = [((-1,) * self.nch, "None")] * (self.k - len(pairs))
            return tuple(pad + pairs)
        # parity：当前观测 + 每个动作次数的奇偶性
        cur = self.hist[-1] if self.hist else (-1,) * self.nch
        return (cur, tuple(self.counts[a] % 2 for a in ACTIONS))

    def choose(self, rng):
        s = self.state()
        unseen = [a for a in ACTIONS if (s, a) not in self.model]
        if unseen:
            return unseen[0]
        return min(ACTIONS, key=lambda a: self.visits.get((s, a), 0))

    def predict(self, a):
        vals = self.model.get((self.state(), a))
        if not vals:
            return None
        return max(set(vals), key=vals.count)

    def observe(self, a, obs, learn=True):
        s = self.state()
        if learn:
            self.model.setdefault((s, a), []).append(obs)
            self.visits[(s, a)] = self.visits.get((s, a), 0) + 1
        self.hist.append(obs)
        self.acts.append(a)
        self.counts[a] += 1
        if len(self.hist) > 12:
            self.hist = self.hist[-12:]
            self.acts = self.acts[-12:]

    def consistency(self):
        return np.mean([len(set(v)) == 1 for v in self.model.values()])

    def invalidate(self, a):
        s = self.state()
        self.model.pop((s, a), None)
        self.visits[(s, a)] = 0


def explore(agent, world, steps, rng):
    world.reset()
    agent.reset_history()
    for _ in range(steps):
        a = agent.choose(rng)
        obs = world.step(a)
        agent.observe(a, obs)


def evaluate(agent, world, steps, rng):
    world.reset()
    agent.reset_history()
    ok = tot = 0
    for _ in range(steps):
        a = ACTIONS[int(rng.integers(len(ACTIONS)))]
        pred = agent.predict(a)
        obs = world.step(a)
        ok += int(pred == obs)
        tot += 1
        agent.observe(a, obs, learn=False)
    return ok / tot


def controllability(world, steps, rng):
    world.reset()
    nch = len(world.obs)
    ch = {a: [0] * nch for a in ACTIONS}
    cnt = {a: 0 for a in ACTIONS}
    prev = world.obs
    for _ in range(steps):
        a = ACTIONS[int(rng.integers(len(ACTIONS)))]
        obs = world.step(a)
        for c in range(nch):
            if obs[c] != prev[c]:
                ch[a][c] += 1
        cnt[a] += 1
        prev = obs
    return {a: [ch[a][c] / cnt[a] for c in range(nch)] for a in ACTIONS}


REPS = [("obs", 1), ("obs", 2), ("obs", 3), ("obs_act", 2), ("parity", 1)]


def run_world(world_fn, steps=600, test=200, seed=0):
    rows = []
    for kind, k in REPS:
        rng = np.random.default_rng(seed)
        w = world_fn()
        ag = Agent(kind, k, len(w.obs))
        explore(ag, w, steps, rng)
        acc = evaluate(ag, w, test, rng)
        rows.append((f"{kind} k={k}", ag.consistency(), acc))
        if acc >= 0.95:
            return rows[-1][0], rows[-1][1], acc, rows
    best = max(rows, key=lambda r: r[2])
    return None, best[1], best[2], rows


def swap_test(seed=0):
    rng = np.random.default_rng(seed)
    ag = Agent("obs", 1, 3)
    w = counter()
    explore(ag, w, 600, rng)
    before = evaluate(ag, w, 100, rng)

    w = swap()
    ag.reset_history()
    first_err = None
    errs = 0
    window = []
    recovery = None
    for t in range(400):
        a = ag.choose(rng)
        pred = ag.predict(a)
        obs = w.step(a)
        hit = int(pred == obs)
        if pred is not None and pred != obs:
            errs += 1
            if first_err is None:
                first_err = t
            ag.invalidate(a)
        ag.observe(a, obs)
        window.append(hit)
        if recovery is None and t >= 50 and np.mean(window[-50:]) > 0.9:
            recovery = t
    after = evaluate(ag, w, 100, rng)
    return before, first_err, errs, recovery, after


if __name__ == "__main__":
    print("=" * 96)
    print("1) 同一固定接口，四个没见过的世界（表示按复杂度递增尝试）")
    print(f"{'世界':<10}{'选中的表示':<16}{'一致性':>9}{'测试准确率':>12}{'判定':<10}")
    for name, fn in [("counter", counter), ("swap", swap),
                     ("hidden", hidden), ("random", random_world)]:
        rep, cons, acc, rows = run_world(fn, seed=0)
        verdict = "可建模" if rep else "不可预测"
        print(f"{name:<10}{str(rep):<16}{cons:>9.2f}{acc:>12.2f}{verdict:<10}")
        if name == "hidden":
            for label, cc, aa in rows:
                print(f"   hidden {label:<14} 一致性 {cc:.2f}  准确率 {aa:.2f}")

    print("\n" + "=" * 96)
    print("2) 可控性：每个动作让每个通道改变的概率")
    rng = np.random.default_rng(1)
    for name, fn in [("counter", counter), ("swap", swap), ("random", random_world)]:
        w = fn()
        table = controllability(w, 500, rng)
        print(f"   {name}:")
        for a in ACTIONS:
            print(f"      {a:<10} " + "  ".join(f"{x:.2f}" for x in table[a]))

    print("\n" + "=" * 96)
    print("3) 交换世界：counter -> swap，不重新训练，只靠预测错误检测")
    before, first_err, errs, recovery, after = swap_test(seed=0)
    print(f"   交换前准确率：{before:.2f}")
    print(f"   首次预测错误：第 {first_err} 步")
    print(f"   被作废的模型条目：{errs}")
    print(f"   恢复（过去 50 步 >90%）：第 {recovery} 步")
    print(f"   恢复后准确率：{after:.2f}")

    print("\n" + "=" * 96)
    print("结论")
    print("  没有人给它建世界模型。")
    print("  counter/swap：用当前观测就够（obs k=1）。")
    print("  hidden：观测历史不够，它自己加'动作奇偶性'这个隐藏状态，才变成马尔可夫。")
    print("  random：所有表示都不行，它判定'不可预测'，不硬编。")
    print("  世界变了：预测错误 -> 作废 -> 重建。")
    print("  不变的只有接口（通道 + 原始动作）；变的是接口之上的状态表示和世界模型。")
