"""
concepts.py —— 从"指一个东西"到"指一类东西"

之前：符号 -> 某个对象（o2 指那个会滚的）
现在：符号 -> 一组属性的合取（c3 指"金属做的球"）

系统不知道 c1/c2/c3 是什么意思，只能通过"拿一个对象去试，看成不成功"来学。
它要自己归纳出：
  c1 = 球（材质不限）
  c2 = 金属（形状不限）
  c3 = 金属 + 球（合取）

候选空间：shape ∈ {不限, 球, 方块} × material ∈ {不限, 金属, 木头} = 9 种合取。
每次成功/失败都会排除掉一批候选（版本空间学习，纯符号）。

两种取样方式：
  R 随机拿一个对象去试
  D 挑一个能把候选劈开的对象去试（对照实验）
"""
import itertools
import random

SHAPES = ["球", "方块"]
MATERIALS = ["金属", "木头"]


def make_objects():
    objs = []
    i = 0
    for s in SHAPES:
        for m in MATERIALS:
            for _ in range(2):
                objs.append({"id": f"o{i}", "shape": s, "material": m})
                i += 1
    return objs


TRUE = {
    "c1": lambda o: o["shape"] == "球",
    "c2": lambda o: o["material"] == "金属",
    "c3": lambda o: o["shape"] == "球" and o["material"] == "金属",
}


def cands():
    out = []
    for s in [None] + SHAPES:
        for m in [None] + MATERIALS:
            out.append((s, m))
    return out


def includes(c, o):
    s, m = c
    return (s is None or o["shape"] == s) and (m is None or o["material"] == m)


def splits(cs, o):
    inside = sum(1 for c in cs if includes(c, o))
    return 0 < inside < len(cs)


def learn(symbol, objs, strategy, rng, budget=40):
    cs = cands()
    probes = 0
    while probes < budget:
        # 所有候选对所有对象判断一致 -> 收敛
        if all(len({includes(c, o) for c in cs}) == 1 for o in objs):
            break
        if strategy == "random":
            o = rng.choice(objs)
        else:
            pool = [o for o in objs if splits(cs, o)] or objs
            o = rng.choice(pool)
        probes += 1
        ok = TRUE[symbol](o)
        cs = [c for c in cs if includes(c, o) == ok]
        if not cs:
            return None, probes, False
    # 用剩余候选对全部对象做判断（有多个候选时取第一个）
    ext = {o["id"] for o in objs if includes(cs[0], o)} if cs else set()
    return ext, probes, True


if __name__ == "__main__":
    objs = make_objects()
    print("=" * 78)
    print("对象（系统能看到形状和材质，但不知道符号指什么）")
    for o in objs:
        print(f"  {o['id']}: {o['shape']} {o['material']}")

    print("\n真实概念：")
    print("  c1 = 所有球      c2 = 所有金属      c3 = 金属球")

    for strat, label in [("random", "R 随机取样"), ("discrim", "D 挑能劈开候选的对象")]:
        trials = []
        exact = 0
        for seed in range(50):
            rng = random.Random(seed)
            ok_all = True
            t = 0
            for sym in ["c1", "c2", "c3"]:
                ext, p, ok = learn(sym, objs, strat, rng)
                t += p
                if not ok:
                    ok_all = False
                    break
                want = {o["id"] for o in objs if TRUE[sym](o)}
                if ext != want:
                    ok_all = False
            trials.append(t)
            exact += int(ok_all)
        print(f"\n  【{label}】")
        print(f"    平均探测次数：{sum(trials)/len(trials):.1f}")
        print(f"    三个概念全部学对：{exact}/50 = {exact/50:.0%}")

    print("\n" + "=" * 78)
    print("学到的概念能干什么：拿没见过的对象来判")
    rng = random.Random(0)
    objs = make_objects()
    learned = {}
    for sym in ["c1", "c2", "c3"]:
        ext, _, _ = learn(sym, objs, "discrim", rng)
        learned[sym] = ext
    new = [{"id": "n1", "shape": "球", "material": "金属"},
           {"id": "n2", "shape": "球", "material": "木头"},
           {"id": "n3", "shape": "方块", "material": "金属"},
           {"id": "n4", "shape": "方块", "material": "木头"}]
    print("  新对象（训练里没有）：")
    for o in new:
        hits = [s for s in learned if o["id"] in learned[s] or
                any(TRUE[s](x) for x in objs if x["shape"] == o["shape"]
                    and x["material"] == o["material"])]
        # 用属性泛化：判断这个属性组合是否属于学到的概念
        member = []
        for s in learned:
            # 学到的扩展里，找一个同属性组合的旧对象
            same = [x for x in objs if x["shape"] == o["shape"] and x["material"] == o["material"]]
            if same and same[0]["id"] in learned[s]:
                member.append(s)
        print(f"    {o['id']} {o['shape']} {o['material']} -> {member}")

    print("\n  它判的是'属性组合'，不是'这个 id'。")
    print("  这就是从'指一个东西'走到'指一类东西'。")

    print("\n" + "=" * 78)
    print("边界")
    print("  只支持'属性合取'，不支持否定（除了金属的球）、析取、层级。")
    print("  属性是它看得见的（形状/材质），真实概念还需要'看不见的属性'。")
