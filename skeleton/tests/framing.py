"""
framing.py —— 测 framing：同一串观察，两种互斥的本体

世界：
  两个物体 A、B，一左一右，颜色一红一蓝。
  每一步按两种帧之一演化：
    swap   ：A、B 交换位置（颜色跟着物体走）
    recolor：位置不动，两个颜色同时翻转
  系统只看到“左边什么颜色、右边什么颜色”。

关键：
  当两边颜色不同，swap 和 recolor 对下一帧颜色的预测完全一样：
    swap   -> (右色, 左色)
    recolor-> (反左色, 反右色)
  一红一蓝时，两者给出同一个观察。光看颜色，永远分不出来。

唯一能分开的动作：
  给“当前在左边的物体”贴一个一次性标签，只保留一步。
    swap   -> 标签换到右边
    recolor-> 标签留在左边
  打完这一枪，帧就知道了；标签消失。帧切换后必须重新探。

指标：
  帧准确率、标签次数、观察上不可分辨的步数、切换后恢复步数。
对照：只观察、随机贴标签。
"""
import random

K = 50
STEPS = 400


class World:
    def __init__(self, frame, seed=0):
        self.rng = random.Random(seed)
        self.frame = frame
        self.pos = {"A": "L", "B": "R"}
        self.col = {"A": 0, "B": 1}
        self.tag_obj = None
        self.t = 0

    def obs(self):
        cL = self.col["A"] if self.pos["A"] == "L" else self.col["B"]
        cR = self.col["A"] if self.pos["A"] == "R" else self.col["B"]
        return (cL, cR, 0, 0)

    def tag(self):
        # 给当前在左边的物体贴标签
        self.tag_obj = "A" if self.pos["A"] == "L" else "B"

    def step(self):
        if self.frame == "swap":
            self.pos["A"], self.pos["B"] = self.pos["B"], self.pos["A"]
        else:
            self.col["A"] ^= 1
            self.col["B"] ^= 1
        self.t += 1
        if self.t % K == 0:
            self.frame = "recolor" if self.frame == "swap" else "swap"

        cL = self.col["A"] if self.pos["A"] == "L" else self.col["B"]
        cR = self.col["A"] if self.pos["A"] == "R" else self.col["B"]
        tL = tR = 0
        if self.tag_obj is not None:
            tL = 1 if self.pos[self.tag_obj] == "L" else 0
            tR = 1 if self.pos[self.tag_obj] == "R" else 0
            self.tag_obj = None
        return (cL, cR, tL, tR)


def predict(obs, frame):
    cL, cR, _, _ = obs
    if frame == "swap":
        return (cR, cL)
    return (1 - cL, 1 - cR)


def run(policy="active", seed=0, tag_p=0.05, T=25):
    w = World("swap", seed)
    obs = w.obs()
    belief = 0.5
    tags = 0
    correct = 0
    ambiguous = 0
    recoveries = []
    lost = 0
    last_probe = -10**9
    last_probed_frame = None
    T_adapt = 10
    probes = changes = 0

    for t in range(STEPS):
        ps = predict(obs, "swap")
        pr = predict(obs, "recolor")
        amb = (ps == pr)
        ambiguous += int(amb)

        do_tag = False
        if policy == "active":
            do_tag = amb and abs(belief - 0.5) < 0.25
        elif policy == "periodic":
            do_tag = (t % T == 0)
        elif policy == "adaptive":
            do_tag = (t - last_probe >= T_adapt)
        elif policy == "random":
            do_tag = w.rng.random() < tag_p

        if do_tag:
            w.tag()
            tags += 1
            pre_side = "L"   # 标签贴在“当前在左边”的物体上
            nxt = w.step()
            moved = (nxt[2] == 0 and nxt[3] == 1)   # 标签跑到右边
            belief = 0.99 if moved else 0.01
            if policy == "adaptive":
                frame_now = "swap" if moved else "recolor"
                probes += 1
                if last_probed_frame is not None and frame_now != last_probed_frame:
                    changes += 1
                last_probed_frame = frame_now
                last_probe = t
                if probes >= 4:
                    lam = changes / (probes * T_adapt)
                    if lam > 0:
                        T_adapt = max(5, min(100, int(0.5 / lam)))
                    else:
                        T_adapt = min(100, T_adapt * 2)
        else:
            nxt = w.step()
            if ps != pr:
                ls = 1.0 if nxt[:2] == ps else 0.0
                lr = 1.0 if nxt[:2] == pr else 0.0
                if ls + lr > 0:
                    b = belief * ls / (belief * ls + (1 - belief) * lr)
                    belief = min(0.99, max(0.01, b))
            # 两个预测都错 -> 帧切了，先验重置
            if nxt[:2] != ps and nxt[:2] != pr:
                belief = 0.5

        est = "swap" if belief >= 0.5 else "recolor"
        if est == w.frame:
            correct += 1
            if lost:
                recoveries.append(lost)
                lost = 0
        else:
            lost += 1
        obs = nxt

    avg_rec = sum(recoveries) / len(recoveries) if recoveries else 0
    return tags, correct / STEPS, ambiguous / STEPS, avg_rec


if __name__ == "__main__":
    print("=" * 88)
    print(f"framing：同一串颜色观察，两种本体（swap / recolor），每 {K} 步切一次")
    print("=" * 88)
    for policy, T in (("observe", 0), ("active", 0), ("periodic", 50),
                      ("periodic", 25), ("periodic", 10),
                      ("adaptive", 0), ("random", 0)):
        tags, acc, amb, rec = run(policy, seed=0, T=T)
        label = f"{policy}{T if T else ''}"
        print(f"{label:<12} 帧准确率 {acc:>6.0%}   标签 {tags:>3} 次   "
              f"不可分辨步数 {amb:>4.0%}   切换后恢复 {rec:.1f} 步")

    print("\n" + "=" * 88)
    print("读法")
    print("  只观察：颜色一红一蓝时两种帧预测完全一样，帧准确率卡在 50%。")
    print("  主动：只在不可分辨且不确定时贴标签；一枪之后帧确定。")
    print("  随机：标签贴得不是时候，次数多、准确率还不一定高。")
