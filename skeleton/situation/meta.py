"""
meta.py —— 元认知 = 关于自己知识状态的事态

之前：selfmodel.py 用一个 Python 函数 status() 判断五种状态。
现在：把"我知道什么"本身写成一个事态，把"该怎么办"写成约束。
      和世界推理用同一个引擎。

事态里的 infon：
  knows(prop)              有这个属性的规则
  observed(实体, prop)     直接观测过
  ambiguous(prop)          两条以上同样强的规则
  contradicts(实体, prop)  正反都有
  stale(实体)              知识过期
  gap(实体, prop)          既没规则也没观测
  can_answer(实体, prop)   可以正常回答

约束（政策）按优先级：
  矛盾 -> 停
  过期 -> 重验（被矛盾阻断）
  歧义 -> 问   （被矛盾、过期阻断）
  缺口 -> 弃权（被前三条阻断）
  其余 -> 答   （被前四条阻断）
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "ground")))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "emerge")))

import hierarchy as H
import curiosity as C
from engine import Situation, Constraint, infon, closure


def build_epistemic():
    objs = H.make_objects()
    obs = H.observe(objs)
    rules = H.induce(objs, obs)
    objs2 = C.make_objects()
    obs2 = C.observe(objs2, C.OBSERVED)
    amb = C.ambiguity(objs2, obs2)

    S = Situation("我知道什么")
    for prop in H.PROPS:
        if prop in rules:
            S.add(infon("knows", prop))
    for prop, cs in amb.items():
        S.add(infon("ambiguous", prop))
    for eid, d in obs.items():
        for prop in d:
            S.add(infon("observed", eid, prop))
    # 外部报上来的矛盾/过期
    S.add(infon("contradicts", "o0", "会滚"))
    S.add(infon("stale", "o4"))
    return S, rules, obs


def policy(e, p, known, observed, ambiguous, contradicts, stale, gap):
    cs = []
    stop = infon("action", e, p, "stop")
    reverify = infon("action", e, p, "reverify")
    ask = infon("action", e, p, "ask")
    abstain = infon("action", e, p, "abstain")
    answer = infon("action", e, p, "answer")

    if contradicts:
        cs.append(Constraint("矛盾->停", [infon("contradicts", e, p)], [stop]))
    if stale:
        cs.append(Constraint("过期->重验", [infon("stale", e)], [reverify],
                             defeaters=[infon("contradicts", e, p)]))
    if ambiguous:
        cs.append(Constraint("歧义->问", [infon("ambiguous", p)], [ask],
                             defeaters=[infon("contradicts", e, p), infon("stale", e)]))
    if gap:
        cs.append(Constraint("缺口->弃权", [infon("gap", e, p)], [abstain],
                             defeaters=[infon("contradicts", e, p), infon("stale", e),
                                        infon("ambiguous", p)]))
    if known or observed:
        cs.append(Constraint("可答->答", [infon("can_answer", e, p)], [answer],
                             defeaters=[infon("contradicts", e, p), infon("stale", e),
                                        infon("ambiguous", p), infon("gap", e, p)]))
    return cs


def decide(S, e, p):
    known = S.support(infon("knows", p)) == "true"
    observed = S.support(infon("observed", e, p)) == "true"
    ambiguous = S.support(infon("ambiguous", p)) == "true"
    contradicts = S.support(infon("contradicts", e, p)) == "true"
    stale = S.support(infon("stale", e)) == "true"
    gap = not known and not observed

    local = Situation("查询", list(S.facts))
    if known or observed:
        local.add(infon("can_answer", e, p))
    if gap:
        local.add(infon("gap", e, p))
    closure(local, policy(e, p, known, observed, ambiguous, contradicts, stale, gap))

    actions = []
    for (rel, args, pol) in local.derived:
        if rel == "action" and pol == 1:
            actions.append(args[2])
    return (actions[0] if actions else "answer"), dict(
        known=known, observed=observed, ambiguous=ambiguous,
        contradicts=contradicts, stale=stale, gap=gap)


if __name__ == "__main__":
    S, rules, obs = build_epistemic()

    print("=" * 80)
    print("元认知事态（关于自己知道什么）")
    print(f"  知道规则的属性：{sorted(p for p in H.PROPS if S.support(infon('knows',p))=='true')}")
    print(f"  有歧义的属性  ：{[p for p in H.PROPS if S.support(infon('ambiguous',p))=='true']}")
    print(f"  矛盾          ：{sorted({a for (r,a,p) in S.facts if r=='contradicts'})}")
    print(f"  过期          ：{sorted({a[0] for (r,a,p) in S.facts if r=='stale'})}")

    tests = [
        ("o2", "会滚", "answer"),
        ("o0", "会滚", "stop"),
        ("o1", "能叠", "ask"),
        ("o4", "会滚", "reverify"),
        ("o2", "会浮", "abstain"),
    ]
    print("\n" + "=" * 80)
    print(f"{'问题':<14}{'状态':<40}{'推出动作':<12}{'应有'}")
    ok = 0
    for e, p, want in tests:
        act, st = decide(S, e, p)
        flags = [k for k, v in st.items() if v]
        ok += int(act == want)
        print(f"{e+' '+p:<14}{','.join(flags):<40}{act:<12}{want}")
    print(f"\n  动作正确 {ok}/{len(tests)}")

    print("\n" + "=" * 80)
    print("自问自答：用同一个引擎回答关于自己知识的问题")
    qs = [
        ("我知道 '会滚' 这条规则吗", infon("knows", "会滚")),
        ("o0 的会滚有矛盾吗", infon("contradicts", "o0", "会滚")),
        ("o4 的知识过期了吗", infon("stale", "o4")),
        ("'能叠' 有歧义吗", infon("ambiguous", "能叠")),
    ]
    for text, i in qs:
        print(f"  {text:<26} -> {S.support(i)}")

    print("\n" + "=" * 80)
    print("这一步做了什么：")
    print("  元认知不再是一个 status() 函数，而是'关于自己知识状态的事态'。")
    print("  '该怎么办'不再写在 if-else 里，而是事态上的约束。")
    print("  和世界推理共用同一个引擎：事态、infon、约束、三值支持、阻断。")
