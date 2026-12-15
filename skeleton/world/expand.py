"""
expand.py —— 改底层：接口自己扩张，但每一步都要过后果验证

两条底线：
  1 新动作/新通道只能由已有原语组合出来（不能凭空替换）
  2 必须带来新的可控性或可预测性，否则不接受
     （否则系统可以把传感器改成常数，让任何模型都"对"——接地就崩了）

第一部分：动作发明
  世界：保险箱。只有最近两个动作恰好是 (toggle_a, toggle_b) 才开锁。
  原始动作：toggle_a, toggle_b, wait —— 单个动作永远开不了。
  系统：搜长度 2/3 的动作序列，测每个序列从 20 个随机初态能否开锁。
        找到最短有效宏，加进动作集。
  验证：开锁率 0% -> 100%；反向序列 (toggle_b, toggle_a) 仍然 0%。

第二部分：传感器发明
  世界：隐藏位 z，两个有噪声的传感器 s1, s2。
        z=0 -> s1~N(0), s2~N(1)；z=1 -> 反过来。
        观测是带噪的 s1,s2 和结果 y=z。
  原始观测：把 s1,s2 二值化 —— 噪声让 y 预测不准。
  系统：搜候选通道（比较、求和、差值、单通道），选留出预测最好的。
        比较通道 1(s1>s2) 直接恢复 z。
  验证：预测准确率提升；无关通道（求和）不提升。
"""
import numpy as np
import itertools

PRIMS = ["toggle_a", "toggle_b", "wait"]


# ============================================================
# 第一部分：动作发明
# ============================================================
class Vault:
    def __init__(self):
        self.reset()

    def reset(self):
        self.a = 0
        self.b = 0
        self.L = 0
        self.last = None

    def step(self, action):
        if action == "toggle_a":
            self.a ^= 1
        elif action == "toggle_b":
            self.b ^= 1
        # 序列检测：上一个动作 toggle_a，当前动作 toggle_b
        if self.last == "toggle_a" and action == "toggle_b":
            self.L = 1
        self.last = action
        return (self.a, self.L)


def run_seq(seq, init_a, init_b):
    w = Vault()
    w.a, w.b = init_a, init_b
    for a in seq:
        w.step(a)
    return w.L


def success(seq, states):
    return np.mean([run_seq(seq, a, b) == 1 for a, b in states])


# ============================================================
# 第二部分：传感器发明
# ============================================================
def sensor_data(steps=4000, seed=0):
    rng = np.random.default_rng(seed)
    z = 0
    rows = []
    for _ in range(steps):
        action = "flip" if rng.random() < 0.5 else "wait"
        if action == "flip":
            z ^= 1
        # 共模噪声：两个传感器受同一个干扰，比较才能把它消掉
        e = rng.normal(0, 1.0)
        s1 = 2 * z + e
        s2 = 2 * (1 - z) + e
        rows.append((s1, s2, z, action))
    return rows


def b2(x):
    return 0 if x < 1.0 else 1


CHANNELS = {
    "none": lambda s1, s2: 0,
    "cmp s1>s2": lambda s1, s2: int(s1 > s2),
    "cmp s1+s2>1": lambda s1, s2: int(s1 + s2 > 1),
    "diff>0.5": lambda s1, s2: int(abs(s1 - s2) > 0.5),
    "s1 单独": lambda s1, s2: b2(s1),
    "s2 单独": lambda s1, s2: b2(s2),
}


def sensor_accuracy(rows, channel_fn, split=0.7):
    cut = int(len(rows) * split)
    model = {}
    for t in range(cut - 1):
        s1, s2, z, a = rows[t]
        _, _, z_next, a_next = rows[t + 1]
        key = ((b2(s1), b2(s2), channel_fn(s1, s2)), a_next)
        model.setdefault(key, []).append(z_next)
    model = {k: max(set(v), key=v.count) for k, v in model.items()}
    ok = 0
    for t in range(cut, len(rows) - 1):
        s1, s2, z, a = rows[t]
        _, _, z_next, a_next = rows[t + 1]
        key = ((b2(s1), b2(s2), channel_fn(s1, s2)), a_next)
        ok += int(model.get(key) == z_next)
    return ok / (len(rows) - 1 - cut)


if __name__ == "__main__":
    rng = np.random.default_rng(0)
    states = [(int(rng.integers(0, 2)), int(rng.integers(0, 2))) for _ in range(20)]

    print("=" * 94)
    print("1) 动作发明：单个动作永远开不了锁")
    for p in PRIMS:
        print(f"   原语 {p:<10} 开锁率 {success([p], states):.0%}")

    cands = [seq for n in (2, 3) for seq in itertools.product(PRIMS, repeat=n)]
    print(f"   搜索 {len(cands)} 个长度 2-3 的序列")
    found = None
    for seq in sorted(cands, key=len):
        s = success(seq, states)
        if s > 0.95:
            found = (seq, s)
            break
    print(f"   最短有效宏：{' -> '.join(found[0])}   开锁率 {found[1]:.0%}")
    print(f"   反向序列 {' -> '.join(reversed(found[0]))}   "
          f"开锁率 {success(list(reversed(found[0])), states):.0%}")

    print(f"   动作集：{PRIMS}  +  {[' -> '.join(found[0])]}")

    print("\n" + "=" * 94)
    print("2) 传感器发明：原始观测有噪声，自己造一个比较通道")
    rows = sensor_data()
    print(f"{'通道':<20}{'预测准确率':>12}")
    scores = {}
    for name, fn in CHANNELS.items():
        acc = sensor_accuracy(rows, fn)
        scores[name] = acc
        print(f"{name:<20}{acc:>12.3f}")
    best = max(scores, key=scores.get)
    print(f"   选中：{best}（{scores[best]:.3f}，原始 none {scores['none']:.3f}）")

    print("\n" + "=" * 94)
    print("结论")
    print("  动作集从 3 个原语扩张到 3 个原语 + 1 个宏；宏是搜出来的，不是给的。")
    print("  传感器从 (s1,s2) 扩张到 (s1,s2, 1(s1>s2))；比较通道是搜出来的。")
    print("  两者都过了后果验证：宏真的开锁；比较通道真的提高预测。")
    print("  反向宏、无关通道都不被接受——这就是'不能随便改底层'的约束。")
    print("  仍然固定的是元层：组合候选（长度 2-3 的序列、比较/求和）和验证判据。")
