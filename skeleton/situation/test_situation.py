"""
test_situation.py —— 事态层的断言测试（不是打印匹配）

每个断言失败会抛异常；全过才返回 0。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "ground")))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "emerge")))

import hierarchy as H
from engine import Situation, Constraint, infon, closure, resolve_pronoun
import bridge as B
import meta as M

checks = []


def check(name, cond):
    checks.append((name, bool(cond)))
    if not cond:
        print(f"  FAIL  {name}")


def test_engine():
    S1 = Situation("球房", [infon("salient", "球"), infon("weight", "球", "重")])
    S2 = Situation("箱房", [infon("salient", "箱子"), infon("weight", "箱子", "轻"),
                            infon("weight", "箱子", "重", pol=-1)])
    i1, _ = resolve_pronoun(S1, "weight", "重")
    i2, _ = resolve_pronoun(S2, "weight", "重")
    check("语境：球房 -> 球，判定 true", S1.support(i1) == "true")
    check("语境：箱房 -> 箱子，判定 false", S2.support(i2) == "false")
    check("语境：两个事态给出不同答案", S1.support(i1) != S2.support(i2))

    S = Situation("只有颜色", [infon("color", "球", "红")])
    S_neg = Situation("颜色+否定", [infon("color", "球", "红"),
                                    infon("weight", "球", "重", pol=-1)])
    check("部分性：颜色 true", S.support(infon("color", "球", "红")) == "true")
    check("部分性：重量未知", S.support(infon("weight", "球", "重")) == "unknown")
    check("部分性：没提轻也是未知", S.support(infon("weight", "球", "轻")) == "unknown")
    check("部分性：明确否定才是 false", S_neg.support(infon("weight", "球", "重")) == "false")

    C = Constraint("烟=>火", [infon("smoke", "区域")], [infon("fire", "区域")],
                   defeaters=[infon("wet", "区域")])
    dry = Situation("干燥", [infon("smoke", "区域")])
    wet = Situation("潮湿", [infon("smoke", "区域"), infon("wet", "区域")])
    closure(dry, [C]); closure(wet, [C])
    check("可阻断：干燥推出火", dry.support(infon("fire", "区域")) == "true")
    check("可阻断：潮湿阻断", wet.support(infon("fire", "区域")) == "unknown")


def test_bridge():
    objs = H.make_objects()
    obs = H.observe(objs)
    rules = H.induce(objs, obs)

    agree = total = 0
    for o in objs:
        S = B.build_object(o, obs)
        closure(S, B.property_constraints(rules, o["id"]))
        for prop in H.PROPS:
            if H.holds(o, prop):
                total += 1
                agree += int(S.support(infon("holds", o["id"], prop)) == "true")
    check(f"映射：{agree}/{total} 原为真的属性在事态层也成立", agree == total and total > 0)

    o0 = next(x for x in objs if x["id"] == "o0")
    S = B.build_object(o0, obs)
    closure(S, B.property_constraints(rules, "o0"))
    check("例外：普通金属球会滚", S.support(infon("holds", "o0", "会滚")) == "true")

    S_wet = B.build_object(o0, obs)
    S_wet.add(infon("wet", "o0"))
    cs = B.property_constraints(rules, "o0")
    for c in cs:
        if any(q[0] == "holds" and q[1][1] == "会滚" for q in c.conclusion):
            c.defeaters.append(infon("wet", "o0"))
    closure(S_wet, cs)
    check("例外：湿金属球不再推会滚", S_wet.support(infon("holds", "o0", "会滚")) == "unknown")
    check("例外：扁平规则仍然说会滚", H.holds(o0, "会滚") is True)

    mech = [
        Constraint("圆->点", [infon("shape", "x", "圆")], [infon("contact", "x", "点")]),
        Constraint("方->面", [infon("shape", "x", "方")], [infon("contact", "x", "面")]),
        Constraint("点->低", [infon("contact", "x", "点")], [infon("friction", "x", "低")]),
        Constraint("面->高", [infon("contact", "x", "面")], [infon("friction", "x", "高")]),
        Constraint("低->滚", [infon("friction", "x", "低")], [infon("rolls", "x")]),
        Constraint("高->不滚", [infon("friction", "x", "高")],
                   [infon("rolls", "x", pol=-1)]),
    ]
    sq = Situation("方块", [infon("shape", "x", "方")])
    closure(sq, mech)
    check("机制：方块不滚", sq.support(infon("rolls", "x")) == "false")
    rd = Situation("圆", [infon("shape", "x", "圆")])
    closure(rd, mech)
    check("机制：圆会滚", rd.support(infon("rolls", "x")) == "true")
    do = Situation("方块+do", [infon("shape", "x", "方"), infon("friction", "x", "低")])
    cs_do = [c for c in mech if not any(q[0] == "friction" for q in c.conclusion)]
    closure(do, cs_do)
    check("干预：方块 + do(摩擦=低) 会滚", do.support(infon("rolls", "x")) == "true")


def test_meta():
    S, _, _ = M.build_epistemic()
    cases = [("o2", "会滚", "answer"), ("o0", "会滚", "stop"),
             ("o1", "能叠", "ask"), ("o4", "会滚", "reverify"),
             ("o2", "会浮", "abstain")]
    for e, p, want in cases:
        act, _ = M.decide(S, e, p)
        check(f"元认知：{e} {p} -> {want}", act == want)
    check("自问：知道会滚", S.support(infon("knows", "会滚")) == "true")
    check("自问：o0 有矛盾", S.support(infon("contradicts", "o0", "会滚")) == "true")
    check("自问：o4 过期", S.support(infon("stale", "o4")) == "true")


if __name__ == "__main__":
    test_engine()
    test_bridge()
    test_meta()
    ok = sum(1 for _, v in checks if v)
    print("=" * 74)
    for name, v in checks:
        print(f"  {'PASS' if v else 'FAIL'}  {name}")
    print("=" * 74)
    print(f"通过 {ok}/{len(checks)}")
    sys.exit(0 if ok == len(checks) else 1)
