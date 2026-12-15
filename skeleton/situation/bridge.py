"""
bridge.py —— 把现有的概念、规则、机制映射到事态 + 约束

验证三件事：
  1 层级继承 -> 事态约束：所有原来能推出的，现在一样能推出（不丢能力）
  2 例外：扁平规则说"球会滚"，但"湿的球"不能滚；事态层能用阻断条件表达
  3 机制 + 干预：形状->接触->摩擦->滚；do(摩擦=低) 能覆盖上游
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "ground")))
import hierarchy as H
from engine import Situation, Constraint, infon, closure, neg


def build_object(o, observed):
    facts = [infon("in", o["id"], o["shape"]), infon("in", o["id"], o["material"])]
    if o["id"] in observed:
        for p, v in observed[o["id"]].items():
            facts.append(infon("holds", o["id"], p, pol=1 if v else -1))
    return Situation(o["id"], facts)


def rule_constraints(rule, oid):
    """把 hierarchy 的规则（概念 -> 属性）变成该对象的约束"""
    shape, material = rule
    prem = []
    if shape:
        prem.append(infon("in", oid, shape))
    if material:
        prem.append(infon("in", oid, material))
    return prem


def property_constraints(rules, oid):
    out = []
    for prop, rule in rules.items():
        prem = rule_constraints(rule, oid)
        out.append(Constraint(f"{H.name(rule)} -> {prop}", prem, [infon("holds", oid, prop)]))
    return out


if __name__ == "__main__":
    objs = H.make_objects()
    obs = H.observe(objs)
    rules = H.induce(objs, obs)

    print("=" * 78)
    print("1) 层级继承 -> 事态约束：原来能推的，现在一样能推")
    agree = total = 0
    for o in objs:
        S = build_object(o, obs)
        cs = property_constraints(rules, o["id"])
        closure(S, cs)
        for prop in H.PROPS:
            want = H.holds(o, prop)
            got = S.support(infon("holds", o["id"], prop))
            if want:
                total += 1
                agree += int(got == "true")
    print(f"   原来为真的属性：{agree}/{total} 在事态层也被推出 = {agree/max(total,1):.0%}")

    print("\n" + "=" * 78)
    print("2) 例外：扁平规则 vs 事态阻断")
    o = next(x for x in objs if x["id"] == "o0")   # 金属球：没观测过，只能靠规则推
    S = build_object(o, obs)
    cs = property_constraints(rules, o["id"])
    closure(S, cs)
    print(f"   普通金属球 会滚：{S.support(infon('holds','o0','会滚'))}   （扁平规则：{H.holds(o,'会滚')}）")

    S_wet = build_object(o, obs)
    S_wet.add(infon("wet", "o0"))
    cs_wet = property_constraints(rules, o["id"])
    for c in cs_wet:
        if any(q[0] == "holds" and q[1][1] == "会滚" for q in c.conclusion):
            c.defeaters.append(infon("wet", "o0"))
    closure(S_wet, cs_wet)
    print(f"   湿金属球 会滚：{S_wet.support(infon('holds','o0','会滚'))}   "
          f"（扁平规则仍然说：{H.holds(o,'会滚')}）")
    print("   扁平规则没有'阻断'这个概念；事态层有。")

    print("\n" + "=" * 78)
    print("3) 机制 + 干预：形状->接触->摩擦->滚")
    mech = [
        Constraint("圆->点", [infon("shape", "x", "圆")], [infon("contact", "x", "点")]),
        Constraint("方->面", [infon("shape", "x", "方")], [infon("contact", "x", "面")]),
        Constraint("点->低摩擦", [infon("contact", "x", "点")], [infon("friction", "x", "低")]),
        Constraint("面->高摩擦", [infon("contact", "x", "面")], [infon("friction", "x", "高")]),
        Constraint("低摩擦->滚", [infon("friction", "x", "低")], [infon("rolls", "x")]),
        Constraint("高摩擦->不滚", [infon("friction", "x", "高")],
                   [infon("rolls", "x", pol=-1)]),
    ]

    def run(name, facts, intervene_friction=None):
        S = Situation(name, facts)
        cs = [c for c in mech
              if not (intervene_friction is not None and
                      any(q[0] == "friction" for q in c.conclusion))]
        closure(S, cs)
        r = S.support(infon("rolls", "x"))
        print(f"   {name:<22} 滚：{r:<8} 接触={S.support(infon('contact','x','点'))} "
              f"摩擦={S.support(infon('friction','x','低'))}")
        return r

    run("方块，不干预", [infon("shape", "x", "方")])
    run("圆，不干预", [infon("shape", "x", "圆")])
    run("方块 + do(摩擦=低)", [infon("shape", "x", "方"), infon("friction", "x", "低")],
        intervene_friction=True)
    print("   干预 = 保留摩擦这个事实、切断指向摩擦的约束。")
