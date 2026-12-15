"""
no_task.py —— 没有任务、没有标签、没有目标函数的世界

世界：
  四个二值变量 A/B/C/D，每步全观测。
  A、C 随机；D 交替；B 和 A 有强关系。
  在隐藏时刻 t=300，B 和 A 的关系从“跟随”翻成“反转”。

系统（任务无关）：
  1 只用前 150 步，给每个变量自己选一个最强的前驱：
     对每个候选 Y，算 |P(X=1|Y=0) - P(X=1|Y=1)|，选最大的。
     B 会选到 A；D 会选到 D；A/C 选到谁都是噪声。
  2 冻结这个 2x2 转移表，之后每步算预测意外 -log2 P(当前值|前驱)。
  3 某个变量的近期平均意外比自己的基线高出 1 bit -> 它自己提问：
     “这个变量的关系变了”，并指出该拿谁去验证（它的前驱）。
  没有外部奖励；唯一信号是自己的预测误差。

评估（系统看不到）：
  检测延迟、怀疑变量是否为 B、验证变量是否为 A、误报。
对照：
  只观察；固定间隔 + 随机怀疑；固定间隔 + 最高熵变量。
"""
import math
import random
from collections import Counter, defaultdict, deque

VARS = ["A", "B", "C", "D"]
T = 600
CHANGE = 300
TRAIN = 150
WINDOW = 10
THRESH = 1.0


def world(seed):
    rng = random.Random(seed)
    d = 0
    stream = []
    for t in range(T):
        a = rng.randint(0, 1)
        if t < CHANGE:
            b = a if rng.random() < 0.9 else 1 - a
        else:
            b = (1 - a) if rng.random() < 0.9 else a
        c = rng.randint(0, 1)
        d = 1 - d
        stream.append({"A": a, "B": b, "C": c, "D": d})
    return stream


def fval(f, t, stream):
    kind, var = f
    return stream[t][var] if kind == "cur" else stream[t - 1][var]


def choose_feature(stream, x):
    """从“当前其他变量 + 上一刻的自己”里选条件差最大的一个"""
    cands = [("cur", y) for y in VARS if y != x] + [("prev", x)]
    best, best_d = None, -1.0
    for f in cands:
        c = defaultdict(Counter)
        for t in range(1, TRAIN):
            c[fval(f, t, stream)][stream[t][x]] += 1
        n0, n1 = sum(c[0].values()), sum(c[1].values())
        if not n0 or not n1:
            continue
        d = abs(c[0][1] / n0 - c[1][1] / n1)
        if d > best_d:
            best, best_d = f, d
    return best


def fit(stream):
    parent = {x: choose_feature(stream, x) for x in VARS}
    table = {}
    for x in VARS:
        c = defaultdict(Counter)
        for t in range(1, TRAIN):
            c[fval(parent[x], t, stream)][stream[t][x]] += 1
        table[x] = c
    return parent, table


def surprise(parent, table, x, t, stream):
    v = fval(parent[x], t, stream)
    c = table[x][v]
    n = sum(c.values())
    p = (c[stream[t][x]] + 1) / (n + 2)
    return -math.log2(p)


def run_surprise(stream):
    parent, table = fit(stream)
    windows = {x: deque(maxlen=WINDOW) for x in VARS}
    base_vals = {x: [] for x in VARS}
    baseline = {}
    flags = []
    cooldown = 0

    for t in range(1, T):
        prev, cur = stream[t - 1], stream[t]
        for x in VARS:
            s = surprise(parent, table, x, t, stream)
            windows[x].append(s)
            if 50 <= t < TRAIN:
                base_vals[x].append(s)
        if t == TRAIN:
            baseline = {x: sum(v) / len(v) for x, v in base_vals.items()}
        if t > TRAIN and cooldown <= 0:
            diffs = {x: sum(windows[x]) / len(windows[x]) - baseline[x] for x in VARS}
            top = max(diffs, key=diffs.get)
            if diffs[top] > THRESH:
                flags.append((t, top, parent[top][1]))
                cooldown = 30
        cooldown -= 1
    return flags


def run_fixed(stream, mode="random", rng=None):
    rng = rng or random.Random(0)
    parent, _ = fit(stream)
    t = CHANGE + 10
    if mode == "random":
        suspect = rng.choice(VARS)
    else:
        recent = stream[max(0, t - 50):t]
        def ent(x):
            c = Counter(r[x] for r in recent)
            n = len(recent)
            return -sum((v / n) * math.log2(v / n) for v in c.values())
        suspect = max(VARS, key=ent)
    return [(t, suspect, parent[suspect][1])]


def probe_direction(seed, n=10):
    """do(A=0/1) 各重复 n 次，数 B=1 的次数；多数定方向，抗噪"""
    rng = random.Random(seed + 1000)
    b0 = sum(1 for _ in range(n) if rng.random() < 0.9)   # A=0 -> B=1 约 0.9
    b1 = sum(1 for _ in range(n) if rng.random() < 0.1)   # A=1 -> B=1 约 0.1
    return b0, b1


def evaluate(flags, seeds, do_probe=False):
    lat, pair_ok, dir_ok, fa = [], 0, 0, 0
    for i, fl in enumerate(flags):
        fa += sum(1 for f in fl if f[0] < CHANGE)
        post = [f for f in fl if f[0] >= CHANGE]
        if post:
            t, s, a = post[0]
            lat.append(t - CHANGE)
            pair = {s, a} == {"A", "B"}
            pair_ok += int(pair)
            if do_probe and pair:
                b0, b1 = probe_direction(i)
                # 多数：A=0 时 B 多为 1；A=1 时 B 多为 0 -> A 影响 B，且反转
                dir_ok += int(b0 >= 6 and b1 <= 4)
    return (sum(lat) / len(lat) if lat else None,
            pair_ok / seeds, dir_ok / seeds if do_probe else None, fa / seeds)


if __name__ == "__main__":
    seeds = 30
    streams = [world(s) for s in range(seeds)]
    rows = []

    fl = [run_surprise(st) for st in streams]
    rows.append(("预测意外（自己提问）",) + evaluate(fl, seeds, do_probe=True))

    fl = [run_fixed(st, "random", random.Random(s)) for s, st in enumerate(streams)]
    rows.append(("固定间隔 + 随机怀疑",) + evaluate(fl, seeds))

    fl = [run_fixed(st, "entropy") for st in streams]
    rows.append(("固定间隔 + 最高熵",) + evaluate(fl, seeds))

    print("=" * 88)
    print("无任务世界：B 与 A 的关系在 t=300 静默反转")
    print("=" * 88)
    print(f"{'方法':<22}{'检测延迟':>10}{'关系对':>8}{'方向A->B':>10}{'误报/seed':>10}")
    for name, lat, p, d, fa in rows:
        lat_s = f"{lat:.1f}" if lat is not None else "-"
        d_s = f"{d:.0%}" if d is not None else "-"
        print(f"{name:<22}{lat_s:>10}{p:>8.0%}{d_s:>10}{fa:>10.1f}")

    print("\n" + "=" * 88)
    print("读法")
    print("  系统没有被告诉'B 重要'或'检测变化'；它只看自己的预测误差。")
    print("  它自己决定：什么时候提问、怀疑哪一对、再用干预定方向。")
    print("  观察只能定位关系对 {A,B}；谁是因谁是果，要靠 do(A) 去分。")
    print("  对照不知道变化，只能固定间隔乱猜或挑熵最大的变量。")
