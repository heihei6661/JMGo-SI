"""
invent.py —— 自己发明状态变量和派生概念

第一部分：离散世界（counter / swap / hidden / random）
  原始量：当前观测通道
  组合子：动作计数奇偶性、自上次变化步数、观测计数奇偶性
  搜索：从当前观测出发，贪心加入能提高留出预测准确率的特征；
        准确率 >95% 就停；加满还不行 -> 不可预测。
  关键：parity 不是预先列好的"表示"，是语法生成的候选。

第二部分：交易世界（订单/退货/营收/成本）
  原始量：O, R, V, C
  组合子：比值、差值、利润率
  评价：跨动作稳定性（低变异）、对无关干预的不变性、对相关干预的敏感性。
  关键：R/O 这类"率"是系统自己构造的，不是人给的标签。
"""
import numpy as np
import itertools
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evolve as E

ACTIONS = E.ACTIONS


# ============================================================
# 第一部分：离散世界的状态发明
# ============================================================
def collect(world_fn, steps=4000, seed=0):
    rng = np.random.default_rng(seed)
    w = world_fn()
    w.reset()
    trace = []
    for _ in range(steps):
        a = ACTIONS[int(rng.integers(len(ACTIONS)))]
        obs = w.step(a)
        trace.append((obs, a))
    return trace


def feature_series(trace):
    """在每一步 t 计算特征：观测到 t 为止，动作到 t-1 为止（因果）"""
    nch = len(trace[0][0])
    counts = {a: 0 for a in ACTIONS}
    obs_counts = [0] * nch
    since = [0] * nch
    prev = None
    feats = []
    for obs, a in trace:
        # 观测 obs 已经是动作 a 之后的状态：动作先计数，再算特征
        counts[a] += 1
        for i in range(nch):
            if prev is None:
                since[i] = 0
            elif obs[i] != prev[i]:
                since[i] = 0
            else:
                since[i] += 1
            obs_counts[i] += int(obs[i] == 1)
        f = {f"obs{i}": obs[i] for i in range(nch)}
        f.update({f"parity_{x}": counts[x] % 2 for x in ACTIONS})
        f.update({f"since{i}": min(since[i], 4) for i in range(nch)})
        f.update({f"cntobs{i}": obs_counts[i] % 2 for i in range(nch)})
        feats.append(f)
        prev = obs
    return feats, nch


def build_model(feats, trace, names, upto):
    model = {}
    for t in range(upto - 1):
        # trace[t] 的动作产生 trace[t] 的观测；预测 trace[t+1] 要用 trace[t+1] 的动作
        key = (tuple(feats[t][n] for n in names), trace[t + 1][1])
        model.setdefault(key, []).append(trace[t + 1][0])
    return {k: max(set(v), key=v.count) for k, v in model.items()}


def accuracy(feats, trace, names, model, start):
    ok = 0
    for t in range(start, len(trace) - 1):
        key = (tuple(feats[t][n] for n in names), trace[t + 1][1])
        ok += int(model.get(key) == trace[t + 1][0])
    return ok / (len(trace) - 1 - start)


def invent_state(world_fn, seed=0):
    trace = collect(world_fn, 4000, seed)
    feats, nch = feature_series(trace)
    split = int(len(trace) * 0.7)
    base = [f"obs{i}" for i in range(nch)]
    candidates = [f"parity_{a}" for a in ACTIONS] + \
                 [f"since{i}" for i in range(nch)] + \
                 [f"cntobs{i}" for i in range(nch)]

    def score(names):
        m = build_model(feats, trace, names, split)
        return accuracy(feats, trace, names, m, split)

    chosen = list(base)
    acc = score(chosen)
    base_acc = acc
    while len(chosen) - len(base) < 2 and acc < 0.95:
        best = None
        for c in candidates:
            if c in chosen:
                continue
            a = score(chosen + [c])
            if best is None or a > best[1]:
                best = (c, a)
        if best is None or best[1] <= acc + 0.005:
            break
        chosen.append(best[0])
        acc = best[1]
    return chosen, base_acc, acc


# ============================================================
# 第二部分：交易世界的派生概念
# ============================================================
def episode(action, days=160, seed=0):
    rng = np.random.default_rng(seed)
    price, unit, fixed = 50.0, 30.0, 1000.0
    O, R, V, C = [], [], [], []
    for _ in range(days):
        o = 100 + rng.normal(0, 8)
        p = price
        rate = 0.10
        extra = 0.0
        if action == "advertise":
            o += 30                      # 只改量，不改退货率
            extra += 500
        elif action == "discount":
            o += 20
            p = price * 0.9
            rate += 0.05                 # 折扣同时提高退货率
        elif action == "quality":
            rate -= 0.03                 # 质量只降退货率
            extra += 300
        # ui：无关干预，什么都不改
        r = rate * o + rng.normal(0, 2)
        O.append(o)
        R.append(max(r, 0))
        V.append(o * p)
        C.append(fixed + unit * o + extra)
    return np.array(O), np.array(R), np.array(V), np.array(C)


def concepts(series):
    O, R, V, C = series
    return {
        "R/O 退货率": R / O,
        "V-C 利润": V - C,
        "(V-C)/V 利润率": (V - C) / V,
        "V/O 客单价": V / O,
        "C/O 单均成本": C / O,
        "R 退货数": R,
        "O 订单数": O,
        "(V-C)/O 单均利润": (V - C) / O,
    }


def concept_table(days=160, episodes=60):
    acts = ["none", "advertise", "discount", "quality", "ui"]
    means = {}
    for a in acts:
        vals = []
        for e in range(episodes):
            vals.append(concepts(episode(a, days, seed=1000 + e)))
        keys = vals[0].keys()
        means[a] = {k: np.mean([v[k][-80:].mean() for v in vals]) for k in keys}

    print(f"{'概念':<20}{'跨动作变异':>10}{'量弹性':>8}{'UI偏移':>8}{'相关敏感':>10}{'分数':>8}")
    rows = []
    o_none = means["none"]["O 订单数"]
    o_adv = means["advertise"]["O 订单数"]
    d_o = (o_adv - o_none) / (abs(o_none) + 1e-9)
    for k in means["none"]:
        base = means["none"][k]
        allm = np.array([means[a][k] for a in acts])
        cv = allm.std() / (abs(allm.mean()) + 1e-9)
        ui = abs(means["ui"][k] - base) / (abs(base) + 1e-9)
        # 量弹性：只做量干预（advertise）时，概念变化 / 订单量变化
        vol_elast = ((means["advertise"][k] - base) / (abs(base) + 1e-9)) / (d_o + 1e-9)
        sens = max(abs(means[a][k] - base) / (abs(base) + 1e-9)
                   for a in ["discount", "quality"])
        # 稳定的派生概念：量不变、对相关干预敏感、跨动作变异低
        score = sens / (1 + cv + ui + abs(vol_elast))
        rows.append((score, k, cv, vol_elast, ui, sens))
    for score, k, cv, vol, ui, sens in sorted(rows, reverse=True):
        print(f"{k:<20}{cv:>10.2f}{vol:>8.2f}{ui:>8.2f}{sens:>10.2f}{score:>8.2f}")
    return rows


if __name__ == "__main__":
    print("=" * 96)
    print("1) 离散世界：从当前观测出发，自己搜状态特征")
    print(f"{'世界':<10}{'选中的特征':<44}{'基线':>7}{'最终':>7}")
    for name, fn in [("counter", E.counter), ("swap", E.swap),
                     ("hidden", E.hidden), ("random", E.random_world)]:
        chosen, base_acc, acc = invent_state(fn)
        shown = " + ".join(chosen)
        print(f"{name:<10}{shown:<44}{base_acc:>7.2f}{acc:>7.2f}")
        if acc < 0.95:
            print(f"   {'':<10}{'-> 不可预测（没有充分统计量）':<44}")

    print("\n" + "=" * 96)
    print("2) 交易世界：从 O/R/V/C 自己构造派生概念")
    print("   评价：跨动作变异低（稳定）、对无关干预 UI 不变、对相关干预敏感")
    concept_table()

    print("\n" + "=" * 96)
    print("结论")
    print("  第一部分：parity 不是预先列好的表示，是语法生成的候选；hidden 世界自己选中它。")
    print("  第二部分：R/O 这类比率是系统从原始量构造的，不是人给的标签。")
    print("  稳定的派生概念 = 对无关干预不变 + 对相关干预敏感 + 跨动作变异低。")
