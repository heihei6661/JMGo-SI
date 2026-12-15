"""
hypothesis.py —— 自主思考的最小原型：假设 → 预测 → 选实验 → 修正

和"学习/归纳"的区别：
  归纳：从数据里总结出一条规则（输出 ⊆ 输入）
  思考：提出一个输入里没有的解释，预测它会带来什么后果，
        再挑一个能分辨这些解释的观察去验证（输出 ⊄ 输入）

场景：
  旧知识：f1=1 的对象都是红色（历史上 75% 成立，所以一直被当成规则）
  意外：  观察到 f1=1, f2=0 的对象是蓝色   ← 现有规则解释不了
  系统不知道原因，于是自己列假设、自己决定去问什么。

假设（全部由特征组合生成，不是人指定的答案）：
  H0 观察错了 / 个例
  H1 f1=1 且 f2=0 -> 蓝
  H2 f1=1 且 f2=1 -> 蓝
  H3 f1=1 且 f3=1 -> 蓝
  ...
  Hk 任意两个条件的合取

选择观察：在所有还没看过的对象里，挑一个"能让最多假设产生分歧"的。
这就是"想"：不是去看更多，而是去看最能证伪自己的那一个。

对照：
  A 主动选择（按分歧度）
  B 随机观察
指标：需要问几次才能把假设收敛到真规则。
"""
import itertools
import random

FEATS = ["f1", "f2", "f3"]
VALUES = [0, 1]


def true_label(o):
    """隐藏真值：f1=1 且 f2=0 才是蓝色"""
    return "蓝" if (o["f1"] == 1 and o["f2"] == 0) else "红"


def all_objects():
    out = []
    for combo in itertools.product(VALUES, repeat=3):
        out.append(dict(zip(FEATS, combo)))
    return out


def all_hypotheses():
    """假设空间：f1=1 的前提下，例外条件是 0~2 个特征取值的合取"""
    conds = [(f, v) for f in FEATS for v in VALUES]
    hs = [("H0 个例/观察错误", ())]
    for r in (1, 2):
        for combo in itertools.combinations(conds, r):
            fs = [f for f, _ in combo]
            if len(set(fs)) != len(fs):
                continue                      # 同一个特征不能取两个值
            hs.append((" 且 ".join(f"{f}={v}" for f, v in combo), combo))
    return hs


def predict(h, o):
    name, cond = h
    if name.startswith("H0"):
        return "红" if o["f1"] == 1 else "红"
    if o["f1"] != 1:
        return "红"
    return "蓝" if all(o[f] == v for f, v in cond) else "红"


def discriminate(hs, unobserved):
    """挑一个对象：让存活假设对它的预测分歧最大（纯整数计分）"""
    best, best_score, best_split = None, -1, None
    for o in unobserved:
        preds = [predict(h, o) for h in hs]
        red, blue = preds.count("红"), preds.count("蓝")
        score = min(red, blue)            # 两边都有人押注，问它才最有信息量
        if score > best_score:
            best, best_score, best_split = o, score, (red, blue)
    return best, best_split


def run(mode="active", seed=0, max_q=20):
    rng = random.Random(seed)
    objs = all_objects()
    hs = all_hypotheses()
    trace = []

    # 意外观察：一个 f1=1,f2=0 的对象是蓝色
    surprise = {"f1": 1, "f2": 0, "f3": rng.choice(VALUES)}
    hs = [h for h in hs if predict(h, surprise) == true_label(surprise)]
    trace.append(f"意外：f1=1 f2={surprise['f2']} f3={surprise['f3']} 是蓝色，旧规则解释不了")
    trace.append(f"  排除后剩 {len(hs)} 个假设")

    asked = {tuple(sorted(surprise.items()))}
    unobserved = [o for o in objs if tuple(sorted(o.items())) not in asked]
    n = 0
    while n < max_q and unobserved:
        # 如果所有存活假设对所有对象的预测都一样，说明已经收敛
        if all(len({predict(h, o) for h in hs}) == 1 for o in unobserved):
            break
        if mode == "active":
            o, split = discriminate(hs, unobserved)
        else:
            o = rng.choice(unobserved)
            split = None
        lab = true_label(o)
        before = len(hs)
        hs = [h for h in hs if predict(h, o) == lab]
        n += 1
        if len(trace) < 12:
            tag = f"（红{'>'}蓝{split[1]}）" if split else ""
            trace.append(f"问：f1={o['f1']} f2={o['f2']} f3={o['f3']} ? -> {lab}"
                         f"  假设 {before}→{len(hs)} {tag}")
        unobserved.remove(o)

    survivors = [h[0] for h in hs]
    # 简化偏好：优先选条件最少的（奥卡姆）
    hs_sorted = sorted(hs, key=lambda h: len(h[1]))
    chosen = hs_sorted[0][0] if hs_sorted else "无"
    return dict(queries=n, survivors=survivors, chosen=chosen, trace=trace)


if __name__ == "__main__":
    print("=" * 74)
    print("自主思考：自己提出解释，自己决定问什么")
    print("=" * 74)
    r = run("active", seed=0)
    for t in r["trace"]:
        print("  " + t)
    print(f"\n  问了 {r['queries']} 次")
    print(f"  存活假设 {len(r['survivors'])} 个: {r['survivors'][:6]}")
    print(f"  选中最简解释：{r['chosen']}")

    print("\n" + "=" * 74)
    print("对照：主动选择 vs 随机观察（各 200 次，同一隐藏真值）")
    print("=" * 74)
    act, rnd = [], []
    act_ok, rnd_ok = 0, 0
    for s in range(200):
        a = run("active", seed=s)
        b = run("random", seed=s)
        act.append(a["queries"]); rnd.append(b["queries"])
        act_ok += int(a["chosen"] == "f2=0")
        rnd_ok += int(b["chosen"] == "f2=0")
    avg = lambda x: sum(x) / len(x)
    print(f"  主动选择：平均 {avg(act):.2f} 次，收敛到真解释 {act_ok/200:.1%}")
    print(f"  随机观察：平均 {avg(rnd):.2f} 次，收敛到真解释 {rnd_ok/200:.1%}")

    print("\n" + "=" * 74)
    print("同一批观察、两种用法的区别")
    print("=" * 74)
    print("  检索：已有一条规则 -> 找匹配的对象 -> 回答")
    print("  思考：没有能解释的规则 -> 提出候选规则 -> 设计一个能杀掉别的候选的观察")
    print("  前者的输出在输入里；后者的输出不在输入里。")
