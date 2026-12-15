"""
curiosity.py —— 自己发现歧义，自己去找反例

上一轮那个"金属圆柱"是我加的。
这一轮让它自己：
  1. 归纳完发现：有两条规律同样成立（方块→能叠 / 金属→能叠）
  2. 意识到：不是数据不够多，是缺一个能区分它们的观察
  3. 主动挑一个"金属但不是方块"的对象去问
  4. 拿到答案后排除错误的那条

对照：
  A 主动提问（挑能分辨候选的对象）
  R 随机观察
指标：消除歧义需要问几次，最后规律对不对。
"""
import random

SHAPES = ["球", "方块", "圆柱"]
MATERIALS = ["金属", "木头"]
PROPS = ["会滚", "导电", "能叠"]


COUNTS = {("球", "木头"): 2, ("球", "金属"): 2,
          ("方块", "金属"): 2, ("方块", "木头"): 2,
          ("圆柱", "金属"): 2, ("圆柱", "木头"): 6}   # 木头圆柱很多，但不区分歧义


def make_objects():
    objs, i = [], 0
    for s in SHAPES:
        for m in MATERIALS:
            for _ in range(COUNTS[(s, m)]):
                objs.append({"id": f"o{i}", "shape": s, "material": m})
                i += 1
    return objs


def holds(o, p):
    return {"会滚": o["shape"] == "球",
            "导电": o["material"] == "金属",
            "能叠": o["shape"] == "方块"}[p]


def concepts():
    return [(s, m) for s in [None] + SHAPES for m in [None] + MATERIALS]


def ext(c, objs):
    s, m = c
    return {o["id"] for o in objs
            if (s is None or o["shape"] == s) and (m is None or o["material"] == m)}


def name(c):
    return (c[0] or "任意") + "+" + (c[1] or "任意")


# 初始观测：木球、金属方块、木头方块。金属球和所有圆柱都没看过。
OBSERVED = {"o2", "o3", "o4", "o5", "o6", "o7"}


def observe(objs, observed):
    return {o["id"]: {p: holds(o, p) for p in PROPS}
            for o in objs if o["id"] in observed}


def candidates(objs, obs, p):
    pos = {i for i, v in obs.items() if v[p]}
    neg = {i for i, v in obs.items() if not v[p]}
    out = []
    for c in concepts():
        e = ext(c, objs)
        if e & neg or not (e & pos):
            continue
        out.append(c)
    # 只保留极大（不被别的候选严格包含）
    maximal = [c for c in out
               if not any(ext(c, objs) < ext(d, objs) for d in out if d != c)]
    return maximal


def ambiguity(objs, obs):
    return {p: cs for p in PROPS if len(candidates(objs, obs, p)) > 1
            for cs in [candidates(objs, obs, p)]}


def discriminating(objs, obs, p, cs):
    """在未观测对象里，找归属在不同候选之间有分歧的"""
    unseen = [o for o in objs if o["id"] not in obs]
    out = []
    for o in unseen:
        inside = [c for c in cs if o["id"] in ext(c, objs)]
        if 0 < len(inside) < len(cs):
            out.append(o)
    return out


if __name__ == "__main__":
    objs = make_objects()
    print("=" * 78)
    print("初始观测：木球 / 金属方块 / 木头方块")
    print("未观测：金属球、所有圆柱")

    for strat, label in [("active", "A 主动提问"), ("random", "R 随机观察")]:
        queries = []
        ok_final = 0
        for seed in range(50):
            rng = random.Random(seed)
            obs = observe(objs, OBSERVED)
            q = 0
            while True:
                amb = ambiguity(objs, obs)
                if not amb:
                    break
                p, cs = next(iter(amb.items()))
                pool = discriminating(objs, obs, p, cs)
                if not pool:
                    break
                o = rng.choice(pool) if strat == "active" else \
                    rng.choice([x for x in objs if x["id"] not in obs])
                obs[o["id"]] = {pp: holds(o, pp) for pp in PROPS}
                q += 1
                if q > 20:
                    break
            queries.append(q)
            # 最终规律是否和真实扩展一致
            good = True
            for p in PROPS:
                cs = candidates(objs, obs, p)
                if not cs:
                    good = False
                    break
                best = max(cs, key=lambda c: len(ext(c, objs)))
                want = {o["id"] for o in objs if holds(o, p)}
                # 允许"更具体但正确"（不含反例）也算对
                if not (ext(best, objs) <= want):
                    good = False
            ok_final += int(good)
        print(f"\n  【{label}】")
        print(f"    消除歧义平均提问：{sum(queries)/len(queries):.2f} 次")
        print(f"    最终规律正确：{ok_final}/50 = {ok_final/50:.0%}")

    print("\n" + "=" * 78)
    print("它自己提出的问题长什么样：")
    obs = observe(objs, OBSERVED)
    for p, cs in ambiguity(objs, obs).items():
        pool = discriminating(objs, obs, p, cs)
        if pool:
            print(f"  「{p}」有歧义：可能挂在 {name(cs[0])}，也可能挂在 {name(cs[1])}")
            print(f"  能分辨的观察：{pool[0]['shape']} + {pool[0]['material']} 的对象")
            print(f"  问题是它自己从候选分歧里算出来的，不是我告诉它少了什么。")
