"""
framing2.py —— 解决“本体静默过期”：陈旧度模型 + 相位跟踪

世界同 framing.py：swap / recolor 两种帧，观察上一红一蓝时完全等价，
帧每 K 步静默切换（也可以稳定不切，或随机切）。

系统：
  1 初始用短间隔 T=10 探，直到探到两次变化，估出 K
  2 之后在预测的切换点探一次；没变就往后找一步，变了就更新 K
  3 长时间没变化 -> 拉长 T（世界可能稳定），不浪费探测
  4 变化后 -> 重置 T=10，重新定位相位

对照：
  只观察、一次性探测、知道 K 的周期探测、随机探测。

指标：帧准确率、探测次数。
"""
import random
import statistics

STEPS = 400


class World:
    def __init__(self, mode="periodic", K=50, seed=0):
        self.rng = random.Random(seed)
        self.mode = mode
        self.K = K
        self.frame = "swap"
        self.pos = {"A": "L", "B": "R"}
        self.col = {"A": 0, "B": 1}
        self.tag_obj = None
        self.t = 0

    def obs(self):
        cL = self.col["A"] if self.pos["A"] == "L" else self.col["B"]
        cR = self.col["A"] if self.pos["A"] == "R" else self.col["B"]
        return (cL, cR, 0, 0)

    def tag(self):
        self.tag_obj = "A" if self.pos["A"] == "L" else "B"

    def switch(self):
        self.frame = "recolor" if self.frame == "swap" else "swap"

    def step(self):
        if self.frame == "swap":
            self.pos["A"], self.pos["B"] = self.pos["B"], self.pos["A"]
        else:
            self.col["A"] ^= 1
            self.col["B"] ^= 1
        self.t += 1
        if self.mode == "periodic" and self.K and self.t % self.K == 0:
            self.switch()
        elif self.mode == "random" and self.rng.random() < 1.0 / self.K:
            self.switch()

        cL = self.col["A"] if self.pos["A"] == "L" else self.col["B"]
        cR = self.col["A"] if self.pos["A"] == "R" else self.col["B"]
        tL = tR = 0
        if self.tag_obj is not None:
            tL = 1 if self.pos[self.tag_obj] == "L" else 0
            tR = 1 if self.pos[self.tag_obj] == "R" else 0
            self.tag_obj = None
        return (cL, cR, tL, tR)


def run(mode="periodic", K=50, policy="adaptive", seed=0):
    w = World(mode, K, seed)
    tags = 0
    correct = 0

    # 通用状态
    last_frame = None
    obs = w.obs()

    # 一次性策略
    probed_once = False

    # 周期策略
    T_fixed = K if mode == "periodic" and K else 50

    # 自适应策略
    T = 10
    next_probe = 0
    no_change = 0
    change_times = []
    K_est = None
    last_change = None
    search = 0
    phase_mode = True
    T_rand = 25

    for t in range(STEPS):
        do_tag = False
        if policy == "observe":
            do_tag = False
        elif policy == "oneshot":
            do_tag = (not probed_once and t == 0)
        elif policy == "periodic":
            do_tag = (t % T_fixed == 0)
        elif policy == "random":
            do_tag = (w.rng.random() < 0.05)
        elif policy == "adaptive":
            if not phase_mode:
                do_tag = (w.rng.random() < 0.05)   # 相位不可靠：伯努利探测
            else:
                do_tag = (t >= next_probe)

        if do_tag:
            w.tag()
            tags += 1
            nxt = w.step()
            moved = (nxt[2] == 0 and nxt[3] == 1)
            frame_now = "swap" if moved else "recolor"

            if policy == "adaptive":
                if last_frame is not None and frame_now != last_frame:
                    change_times.append(t)
                    last_change = t
                    if len(change_times) >= 2:
                        diffs = [change_times[i] - change_times[i - 1]
                                 for i in range(1, len(change_times))]
                        K_est = int(statistics.median(diffs))
                        if len(diffs) >= 3:
                            cv = statistics.pstdev(diffs) / (sum(diffs) / len(diffs))
                            phase_mode = (cv <= 0.4)     # 间隔规不规律
                    T = 10
                    no_change = 0
                    search = 0
                    if phase_mode and K_est:
                        next_probe = t + K_est          # 相位锁定：预测切换点
                    elif K_est:
                        T_rand = max(2, int(K_est / 4))  # 非周期：按平均间隔的 1/4 均匀探
                        next_probe = t + T_rand
                    else:
                        next_probe = t + T
                else:
                    no_change += 1
                    if phase_mode and K_est:
                        search += 1
                        if search <= 2:
                            next_probe = t + 1        # 只往后找两步
                        else:
                            phase_mode = False        # 相位连续失败，永久改用伯努利
                            search = 0
                            no_change = 0
                            T = 10
                            next_probe = t + T
                    elif not phase_mode and K_est:
                        next_probe = t + T_rand
                    else:
                        if no_change >= 10:
                            T = min(80, T * 2)
                            no_change = 0
                        next_probe = t + T
                last_frame = frame_now
            else:
                last_frame = frame_now
            probed_once = True
        else:
            nxt = w.step()

        est = last_frame if last_frame is not None else "swap"
        correct += int(est == w.frame)
        obs = nxt

    return correct / STEPS, tags


def run_avg(mode, K, policy, seeds=20):
    accs, tags = [], []
    for sd in range(seeds):
        a, t = run(mode, K, policy, seed=sd)
        accs.append(a)
        tags.append(t)
    return sum(accs) / len(accs), sum(tags) / len(tags)


if __name__ == "__main__":
    worlds = [
        ("periodic K=50", "periodic", 50),
        ("periodic K=20", "periodic", 20),
        ("stable", "stable", 0),
        ("random mean=50", "random", 50),
    ]
    for label, mode, K in worlds:
        print("=" * 78)
        print(label)
        print(f"{'策略':<12}{'帧准确率':>10}{'探测次数':>10}")
        for policy in ("observe", "oneshot", "periodic", "adaptive", "random"):
            acc, tags = run_avg(mode, K, policy, seeds=20)
            print(f"{policy:<12}{acc:>10.0%}{tags:>10.1f}")

    print("\n" + "=" * 78)
    print("读法")
    print("  observe：观察上两帧等价，永远 50%。")
    print("  oneshot：探一次，之后静默切换就不知道了。")
    print("  periodic：知道 K，每次切换探一次，准但作弊（K 是给的）。")
    print("  adaptive：自己估 K、跟相位、稳定时拉长间隔。")
    print("  random：探得不是时候，次数多、准确率低。")
