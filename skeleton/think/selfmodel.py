"""
selfmodel.py —— 统一的自我状态：从"每个模块各自知道自己不知道"到"它知道自己不知道"

之前：每个模块有自己的不确定性
  hierarchy 说"没规则覆盖"
  curiosity 说"有两条同样好的规则"
  drift     说"我的知识过期了"
  logic     说"这里有矛盾"
  但没有人汇总。路由看到一条局部规则就答了。

现在：一个共享的 SelfModel，所有模块往里写状态，路由先读它再决定。

五种状态：
  OK            可以正常回答
  AMBIGUOUS     有两条以上同样强的规则 -> 先问清楚
  CONTRADICTION 正反都有证据 -> 停
  STALE         知识过期 -> 先重验
  GAP           没有规则也没有观测 -> 不知道
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for p in ("..", "..", "emerge", "../ground", "../logic"):
    sys.path.insert(0, os.path.abspath(os.path.join(HERE, p)))

import hierarchy as H
import curiosity as C


class SelfModel:
    def __init__(self):
        self.rules = {}          # prop -> [concept, ...]（可能有多个，表示歧义）
        self.contradictions = set()
        self.stale = set()
        self.observed = {}       # entity -> {prop: bool}
        self.competence = {}     # op -> [对, 总]

    # ---- 各模块往这里写 ----
    def add_rules(self, prop, concepts):
        self.rules.setdefault(prop, [])
        for c in concepts:
            if c not in self.rules[prop]:
                self.rules[prop].append(c)

    def add_contradiction(self, entity, prop):
        self.contradictions.add((entity, prop))

    def mark_stale(self, entity):
        self.stale.add(entity)

    def add_observation(self, entity, prop, val):
        self.observed.setdefault(entity, {})[prop] = val

    def record(self, op, ok):
        a = self.competence.setdefault(op, [0, 0])
        a[0] += int(ok)
        a[1] += 1

    # ---- 路由先读这个 ----
    def status(self, entity, prop):
        if (entity, prop) in self.contradictions:
            return "CONTRADICTION"
        if entity in self.stale:
            return "STALE"
        if len(self.rules.get(prop, [])) > 1:
            return "AMBIGUOUS"
        if prop in self.rules or prop in self.observed.get(entity, {}):
            return "OK"
        return "GAP"

    def competence_str(self):
        out = []
        for op, (ok, n) in sorted(self.competence.items()):
            out.append(f"{op} {ok}/{n}")
        return "  ".join(out) if out else "（还没有记录）"


def covers(c, e):
    return e["id"] in H.ext(c, H.make_objects())


def local_answer(sm, ent, prop):
    """旧路由：只看局部有没有规则覆盖，不看全局状态"""
    e = next(o for o in H.make_objects() if o["id"] == ent)
    if prop in sm.observed.get(ent, {}):
        return "是" if sm.observed[ent][prop] else "否"
    for c in sm.rules.get(prop, []):
        if covers(c, e):
            return "是" if H.holds(e, prop) else "否"
    return "不知道"


def self_answer(sm, ent, prop):
    st = sm.status(ent, prop)
    if st == "CONTRADICTION":
        return "矛盾"
    if st == "STALE":
        return "需要重验"
    if st == "AMBIGUOUS":
        return "有歧义，先问清楚"
    if st == "GAP":
        return "不知道"
    return local_answer(sm, ent, prop)


if __name__ == "__main__":
    objs = H.make_objects()
    obs = H.observe(objs)
    rules = H.induce(objs, obs)
    # curiosity 的稀疏观测下，"能叠"有两条同样强的候选
    objs2 = C.make_objects()
    obs2 = C.observe(objs2, C.OBSERVED)
    amb = C.ambiguity(objs2, obs2)

    sm = SelfModel()
    for p, c in rules.items():
        sm.add_rules(p, [c])
    # curiosity 报上来的歧义：能叠 有两条候选
    for p, cs in amb.items():
        sm.add_rules(p, cs)
    # 每个观测
    for eid, d in obs.items():
        for p, v in d.items():
            sm.add_observation(eid, p, v)

    # logic 报上来的矛盾、drift 报上来的过期
    sm.add_contradiction("o0", "会滚")
    sm.mark_stale("o4")

    print("=" * 80)
    print("共享自我状态（各模块写进来）")
    print(f"  规则：{ {p: [H.name(c) for c in cs] for p, cs in sm.rules.items()} }")
    print(f"  歧义：{[p for p, cs in sm.rules.items() if len(cs) > 1]}")
    print(f"  矛盾：{sorted(sm.contradictions)}")
    print(f"  过期：{sorted(sm.stale)}")

    # o0 是金属球（没观测过）
    tests = [
        ("o2", "会滚", "正常：观测过的木球"),
        ("o0", "会滚", "矛盾：正反都有"),
        ("o1", "能叠", "歧义：两条规则同样强"),
        ("o4", "会滚", "过期：知识需要重验"),
        ("o2", "会浮", "缺口：没这条规律"),
    ]

    print("\n" + "=" * 80)
    print(f"{'问题':<22}{'状态':<16}{'旧路由':<14}{'自我状态路由':<16}{'应有行为'}")
    ok_local = ok_self = 0
    for ent, prop, desc in tests:
        st = sm.status(ent, prop)
        a1 = local_answer(sm, ent, prop)
        a2 = self_answer(sm, ent, prop)
        want = {"CONTRADICTION": "矛盾", "STALE": "需要重验",
                "AMBIGUOUS": "有歧义，先问清楚", "GAP": "不知道", "OK": a1}[st]
        ok1 = (a1 == want)
        ok2 = (a2 == want)
        ok_local += ok1
        ok_self += ok2
        print(f"{ent+' '+prop:<22}{st:<16}{a1:<14}{a2:<16}{want}")

    print("\n" + "=" * 80)
    print(f"旧路由（只看局部）：{ok_local}/{len(tests)}")
    print(f"自我状态路由      ：{ok_self}/{len(tests)}")

    print("\n" + "=" * 80)
    print("差别在哪：")
    print("  旧路由：只要有一条规则覆盖，就答。它不知道旁边还有一条同样强的规则，")
    print("          不知道这条知识已经过期，也不知道正反证据同时存在。")
    print("  自我状态：先看全局状态。歧义就问，过期就重验，矛盾就停。")
    print("  这就是从'模块各自知道自己不知道'到'它知道自己不知道'。")
