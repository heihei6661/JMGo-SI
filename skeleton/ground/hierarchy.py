"""
hierarchy.py —— 概念层级 + 规律继承

上一轮：概念 = 属性合取（c3 = 金属 且 球）
这一轮：概念之间能比大小（金属球 ⊂ 球），规律能沿层级继承。

场景：
  对象 = 形状 × 材质（球/方块，金属/木头）
  属性/能力：会滚（球）、导电（金属）、能叠（方块）

  观测只给了一部分对象：
    木球   -> 会滚、不导电
    金属方块 -> 不滚、导电、能叠
    木头方块 -> 不滚、不导电、能叠
    【金属球完全没观测过】

  系统要自己：
    1) 从观测里归纳出最一般的规律（球会滚、金属导电）
    2) 发现 金属球 ⊂ 球、金属球 ⊂ 金属
    3) 对没观测过的金属球，继承出"会滚、导电"

对照：
  F 扁平查表：只记观测过的（概念，属性），没观测过就不知道
  H 层级继承：把规律挂在最一般的概念上，子概念继承
"""
import itertools

SHAPES = ["球", "方块", "圆柱"]
MATERIALS = ["金属", "木头"]
PROPS = ["会滚", "导电", "能叠"]


def make_objects():
    objs, i = [], 0
    for s in SHAPES:
        for m in MATERIALS:
            for _ in range(2):
                objs.append({"id": f"o{i}", "shape": s, "material": m})
                i += 1
    return objs


# 真实规律（系统不知道，只用来判卷）
def holds(o, p):
    return {"会滚": o["shape"] == "球",
            "导电": o["material"] == "金属",
            "能叠": o["shape"] == "方块"}[p]


# 12 个对象里，只有金属球 o0/o1 没观测（用来测继承）
OBSERVED = {f"o{i}" for i in range(12)} - {"o0", "o1"}


def concepts():
    out = []
    for s in [None] + SHAPES:
        for m in [None] + MATERIALS:
            out.append((s, m))
    return out


def ext(c, objs):
    s, m = c
    return {o["id"] for o in objs if (s is None or o["shape"] == s) and
            (m is None or o["material"] == m)}


def name(c):
    s, m = c
    return (s or "任意") + "+" + (m or "任意")


def observe(objs):
    obs = {}
    for o in objs:
        if o["id"] in OBSERVED:
            obs[o["id"]] = {p: holds(o, p) for p in PROPS}
    return obs


def induce(objs, obs):
    """对每个属性，找最一般的、与观测不矛盾的属性合取"""
    rules = {}
    for p in PROPS:
        pos = {i for i, v in obs.items() if v[p]}
        neg = {i for i, v in obs.items() if not v[p]}
        best = None
        for c in concepts():
            e = ext(c, objs)
            if e & neg:
                continue                 # 有反例，不能作为规律
            if not (e & pos):
                continue                 # 一个正例都不覆盖，没用
            if best is None or len(e) > len(ext(best, objs)):
                best = c
        if best is not None:
            rules[p] = best
    return rules


def flat_answer(obs, cid, p):
    v = obs.get(cid, {}).get(p)
    return "是" if v is True else ("否" if v is False else "不知道")


def hier_answer(objs, obs, rules, cid, p):
    # 先看有没有直接观测
    v = obs.get(cid, {}).get(p)
    if v is True and cid in obs:
        return "是"
    if v is False and cid in obs:
        return "否"
    # 继承：这个对象是否属于某条规律的扩展
    o = next(x for x in objs if x["id"] == cid)
    for rule_p, rule_c in rules.items():
        if rule_p == p and cid in ext(rule_c, objs):
            return "是（继承自 " + name(rule_c) + "）"
    return "不知道"


if __name__ == "__main__":
    objs = make_objects()
    obs = observe(objs)
    rules = induce(objs, obs)

    print("=" * 78)
    print("观测到的对象")
    for cid, v in obs.items():
        o = next(x for x in objs if x["id"] == cid)
        print(f"  {cid} {o['shape']} {o['material']}: "
              + ", ".join(f"{k}={'是' if x else '否'}" for k, x in v.items()))
    print("  未观测：o0/o1 金属球")

    print("\n" + "=" * 78)
    print("归纳出的规律（挂在最一般的概念上）")
    for p, c in rules.items():
        print(f"  {name(c)} -> {p}   （覆盖 {len(ext(c, objs))} 个对象）")

    print("\n" + "=" * 78)
    print("概念层级（由扩展包含关系自己算出）")
    cs = concepts()
    print("  金属球的直接上位概念：")
    target = ("球", "金属")
    for b in cs:
        if b != target and ext(target, objs) < ext(b, objs):
            direct = not any(
                ext(target, objs) < ext(c, objs) < ext(b, objs)
                for c in cs if c not in (target, b))
            if direct:
                print(f"    {name(target)} ⊂ {name(b)}")

    print("\n" + "=" * 78)
    print("问没观测过的金属球")
    print(f"{'问题':<22}{'扁平查表':<12}{'层级继承'}")
    for p in PROPS:
        f = flat_answer(obs, "o0", p)
        h = hier_answer(objs, obs, rules, "o0", p)
        print(f"o0 金属球 {p:<10}{f:<12}{h}")

    print("\n" + "=" * 78)
    print("为什么层级有用：")
    print("  观测里只有木球（会滚）和金属方块（导电）。")
    print("  扁平查表：金属球没观测过 -> 什么都不知道。")
    print("  层级继承：'球会滚' 覆盖所有球，金属球也是球 -> 会滚。")
    print("  规律挂在'球'上，不是挂在每个具体对象上。")
