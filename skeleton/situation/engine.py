"""
engine.py —— 最小事态语义引擎

三个原语：
  事态 situation：一组 infon，只描述一部分事实
  infon：(关系, 参数, 极性)
  约束 constraint：前提类型 => 结论类型，可带阻断条件（defeasible）

三值支持：
  true    事态里明确有
  false   事态里明确有它的反面
  unknown 两者都没有（不是假，是没信息）

三个断言：
  1 语境：同一句"它很重"，在球和箱子两个事态下，答案不同
  2 部分性：只说了颜色的事态，问重量是 unknown，不是 false
  3 可阻断约束：烟=>火；但"湿的烟"能阻断
"""
from collections import defaultdict


# ---------------- 原语 ----------------
def infon(rel, *args, pol=1):
    return (rel, tuple(args), pol)


def neg(i):
    return (i[0], i[1], -i[2])


class Situation:
    def __init__(self, name, facts=(), anchors=None):
        self.name = name
        self.facts = set(facts)
        self.derived = set()
        self.anchors = anchors or {}

    def add(self, *infons):
        for i in infons:
            self.facts.add(i)
        return self

    def support(self, i):
        if i in self.facts or i in self.derived:
            return "true"
        if neg(i) in self.facts or neg(i) in self.derived:
            return "false"
        return "unknown"

    def salient(self):
        for (rel, args, pol) in self.facts:
            if rel == "salient" and pol == 1:
                return args[0]
        return None


class Constraint:
    def __init__(self, name, premise, conclusion, defeaters=()):
        self.name = name
        self.premise = list(premise)
        self.conclusion = list(conclusion)
        self.defeaters = list(defeaters)


def closure(S, constraints, max_iter=20):
    """前向链：前提全部支持且没有阻断条件成立，就推出结论"""
    added = []
    for _ in range(max_iter):
        changed = False
        for C in constraints:
            if not all(S.support(p) == "true" for p in C.premise):
                continue
            if any(S.support(d) == "true" for d in C.defeaters):
                continue
            for q in C.conclusion:
                if S.support(q) != "true":
                    S.derived.add(q)
                    added.append((C.name, q))
                    changed = True
        if not changed:
            break
    return added


def resolve_pronoun(S, predicate, value):
    """把'它'锚到当前事态的显著对象上"""
    e = S.salient()
    if e is None:
        return None, "无法锚定：当前事态没有显著对象"
    return infon(predicate, e, value), f"它 -> {e}"


# ---------------- 断言 ----------------
def assert_context():
    # 球：显著、重
    S1 = Situation("球房", [
        infon("salient", "球"),
        infon("color", "球", "红"),
        infon("weight", "球", "重"),
    ])
    # 箱子：显著、轻，并且明确"不重"
    S2 = Situation("箱房", [
        infon("salient", "箱子"),
        infon("color", "箱子", "蓝"),
        infon("weight", "箱子", "轻"),
        infon("weight", "箱子", "重", pol=-1),
    ])

    out = []
    for S in (S1, S2):
        i, note = resolve_pronoun(S, "weight", "重")
        out.append((S.name, note, S.support(i)))
    return out


def assert_partiality():
    S = Situation("只看到颜色", [
        infon("salient", "球"),
        infon("color", "球", "红"),
    ])
    S_neg = Situation("颜色 + 明确不重", [
        infon("salient", "球"),
        infon("color", "球", "红"),
        infon("weight", "球", "重", pol=-1),
    ])
    return [
        ("颜色=红", S.support(infon("color", "球", "红"))),
        ("重量=重（事态没提）", S.support(infon("weight", "球", "重"))),
        ("重量=轻（事态没提）", S.support(infon("weight", "球", "轻"))),
        ("重量=重（事态明确否定）", S_neg.support(infon("weight", "球", "重"))),
    ]


def assert_defeasible():
    C = Constraint(
        "烟意味着火",
        premise=[infon("smoke", "区域")],
        conclusion=[infon("fire", "区域")],
        defeaters=[infon("wet", "区域")],
    )
    S_dry = Situation("干燥", [infon("smoke", "区域"), infon("dry", "区域")])
    S_wet = Situation("潮湿", [infon("smoke", "区域"), infon("wet", "区域")])

    a1 = closure(S_dry, [C])
    a2 = closure(S_wet, [C])
    return [
        ("干燥：烟", S_dry.support(infon("fire", "区域")), a1),
        ("潮湿：烟", S_wet.support(infon("fire", "区域")), a2),
    ]


if __name__ == "__main__":
    print("=" * 78)
    print("断言 1：语境 —— 同一句「它很重」")
    for name, note, verdict in assert_context():
        print(f"  {name:<6} {note:<14} 判定：{verdict}")

    print("\n" + "=" * 78)
    print("断言 2：部分性 —— 事态只说了颜色")
    for label, verdict in assert_partiality():
        print(f"  问 {label:<22} -> {verdict}")

    print("\n" + "=" * 78)
    print("断言 3：可阻断约束 —— 烟 => 火")
    for name, verdict, added in assert_defeasible():
        print(f"  {name:<8} 火：{verdict:<8} 推出的：{added if added else '无'}")

    print("\n" + "=" * 78)
    ok1 = len({v for _, _, v in assert_context()}) == 2
    ok2 = [v for _, v in assert_partiality()] == ["true", "unknown", "unknown", "false"]
    d = assert_defeasible()
    ok3 = d[0][1] == "true" and d[1][1] == "unknown"
    print(f"  断言1 同一句话在两种事态下答案不同：{'通过' if ok1 else '失败'}")
    print(f"  断言2 缺失事实是 unknown 而不是 false：{'通过' if ok2 else '失败'}")
    print(f"  断言3 约束能推出、也能被阻断：{'通过' if ok3 else '失败'}")
    print(f"\n  三项全部通过：{'是' if (ok1 and ok2 and ok3) else '否'}")
