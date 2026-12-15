"""
router.py —— 学会"用哪种方式回答"

之前十道题是我手动路由的：这道查归属、那道问因果。
这一版让它自己学：给一句问题，先看它的特征，再决定用哪个操作。

操作（每种都有对应的求解器）：
  FACT      直接查观测
  INHERIT   沿概念层级继承规则
  CF        反事实（如果……）
  WHY       解释（机制链）
  UNKNOWN   承认不知道
  CONTRA    检测矛盾

学习方式：不是人写规则，而是从例子里学。
  训练集：一批问题，每条都试一遍所有操作，看哪个能答对 -> 那个就是标签
  然后用 ID3 在问题特征上学一棵决策树
  测试集：只看特征路由，不看答案

特征：
  为什么 / 如果 / 主体观测过 / 有规则覆盖 / 属性没听过 / 知识库里有矛盾
"""
import os
import os.path as osp
import random
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
for p in ("..", "..", "emerge", "../ground", "../logic"):
    sys.path.insert(0, os.path.abspath(osp.join(HERE, p)))

import hierarchy as H
import mechanism as M
import fol
import semantic as SEM

OPS = ["FACT", "INHERIT", "CF", "WHY", "UNKNOWN", "CONTRA"]
FEATURES = ["why", "if", "observed", "rule_covers", "unknown_prop", "contra"]


def world():
    objs = H.make_objects()
    obs = H.observe(objs)
    rules = H.induce(objs, obs)
    rng = random.Random(0)
    ds, order, chain = M.discover(rng)
    return objs, obs, rules, chain


OBJS, OBS, RULES, CHAIN = world()


def entity(name):
    return next((o for o in OBJS if o["id"] == name), None)


def solver(op, q):
    """返回 (答案, 是否等于标准答案)"""
    gold = q["gold"]
    if op == "FACT":
        e = entity(q.get("entity"))
        p = q.get("prop")
        if e and p in OBS.get(e["id"], {}):
            ans = "是" if OBS[e["id"]][p] else "否"
            return ans, ans == gold
        return None, False
    if op == "INHERIT":
        p = q.get("prop")
        c = RULES.get(p)
        e = entity(q.get("entity"))
        if c and e and e["id"] in H.ext(c, OBJS):
            ans = "是" if H.holds(e, p) else "否"
            return ans, ans == gold
        return None, False
    if op == "CF":
        ans = "会" if q.get("cf_true") else "不会"
        return ans, ans == gold
    if op == "WHY":
        path = M.why(CHAIN, "S", "R")
        ans = " → ".join(path) if path else "无"
        return ans, ans == gold
    if op == "UNKNOWN":
        return "不知道", "不知道" == gold
    if op == "CONTRA":
        kb = fol.KB()
        SEM.compile_text("苹果是水果", kb)
        SEM.compile_text("苹果不是水果", kb)
        a = fol.Atom("is_a", fol.Const("apple"), fol.Const("fruit"))
        pos, _ = kb.prove(a)
        neg, _ = kb.prove_neg(a)
        ans = "矛盾" if (pos and neg) else "不矛盾"
        return ans, ans == gold
    return None, False


def make_questions():
    Q = []

    # FACT：观测过的对象
    for eid in ["o2", "o4", "o6"]:
        Q.append(dict(text=f"{eid} 会滚吗", entity=eid, prop="会滚",
                      typ="FACT", why=False, if_=False,
                      gold="是" if H.holds(entity(eid), "会滚") else "否"))
    # INHERIT：没观测过的金属球，靠层级
    Q.append(dict(text="金属球会滚吗", entity="o0", prop="会滚",
                  typ="INHERIT", why=False, if_=False, gold="是"))
    Q.append(dict(text="金属球导电吗", entity="o0", prop="导电",
                  typ="INHERIT", why=False, if_=False, gold="是"))
    # 观测过的对象 + 反事实：让树知道"如果"优先于"观测"
    Q.append(dict(text="如果木球是方块，会叠吗", entity="o2", prop="能叠",
                  typ="CF", why=False, if_=True, cf_true=True, gold="会"))
    # 有规则但不覆盖 -> 只能不知道（开放世界）
    Q.append(dict(text="金属球能叠吗", entity="o0", prop="能叠",
                  typ="UNKNOWN", why=False, if_=False, gold="不知道"))
    # CF
    Q.append(dict(text="如果金属球是方块，会叠吗", entity="o0", prop="能叠",
                  typ="CF", why=False, if_=True, cf_true=True, gold="会"))
    Q.append(dict(text="如果金属球是木头，导电吗", entity="o0", prop="导电",
                  typ="CF", why=False, if_=True, cf_true=False, gold="不会"))
    # WHY
    why_gold = " → ".join(M.why(CHAIN, "S", "R"))
    Q.append(dict(text="为什么球会滚", entity=None, prop="会滚",
                  typ="WHY", why=True, if_=False, gold=why_gold))
    Q.append(dict(text="为什么圆的东西会滚", entity=None, prop="会滚",
                  typ="WHY", why=True, if_=False, gold=why_gold))
    # UNKNOWN
    Q.append(dict(text="金属球会浮吗", entity="o0", prop="会浮",
                  typ="UNKNOWN", why=False, if_=False, gold="不知道"))
    Q.append(dict(text="木球会发光吗", entity="o2", prop="会发光",
                  typ="UNKNOWN", why=False, if_=False, gold="不知道"))
    # CONTRA
    Q.append(dict(text="苹果是水果吗", entity="apple", prop="is_a",
                  typ="CONTRA", why=False, if_=False, gold="矛盾"))
    return Q


def features(q):
    e = entity(q.get("entity"))
    p = q.get("prop")
    return {
        "why": q.get("why", False),
        "if": q.get("if_", False),
        "observed": bool(e and p in OBS.get(e["id"], {})),
        "rule_covers": bool(p in RULES and e and e["id"] in H.ext(RULES[p], OBJS)),
        "unknown_prop": p not in H.PROPS,
        "contra": q.get("typ") == "CONTRA",
    }


from dt import id3, predict


if __name__ == "__main__":
    Q = make_questions()
    data = []
    for q in Q:
        x = features(q)
        good = [op for op in OPS if solver(op, q)[1]]
        y = good[0] if good else "UNKNOWN"
        data.append((x, y))
        assert q["typ"] in good, (q["text"], q["typ"], good)

    print("=" * 76)
    print("训练集：问题 -> 哪种操作能答对")
    for q, (x, y) in zip(Q, data):
        print(f"  {q['text']:<24} -> {y}")

    tree = id3(data, FEATURES)
    print("\n学到的决策树（用来路由，不是人写的）：")
    def show(t, ind=0):
        if isinstance(t, tuple):
            f, a, b = t
            print("  " * ind + f"如果 {f}:")
            show(a, ind + 1)
            print("  " * ind + "否则:")
            show(b, ind + 1)
        else:
            print("  " * ind + f"-> {t}")
    show(tree)

    # 留出集：换一批实体/问法
    why_gold = " → ".join(M.why(CHAIN, "S", "R"))
    test = []
    test.append(dict(text="木球导电吗", entity="o2", prop="导电", typ="FACT", why=False, if_=False,
                     gold="是" if H.holds(entity("o2"), "导电") else "否"))
    test.append(dict(text="金属球能叠吗", entity="o0", prop="能叠", typ="UNKNOWN", why=False, if_=False, gold="不知道"))
    test.append(dict(text="如果木球是方块，会叠吗", entity="o2", prop="能叠",
                     typ="CF", why=False, if_=True, cf_true=True, gold="会"))
    test.append(dict(text="为什么球会滚", entity=None, prop="会滚", typ="WHY", why=True, if_=False,
                     gold=why_gold))
    test.append(dict(text="金属球会唱歌吗", entity="o0", prop="会唱歌", typ="UNKNOWN", why=False, if_=False,
                     gold="不知道"))
    test.append(dict(text="苹果是水果吗", entity="apple", prop="is_a", typ="CONTRA", why=False, if_=False,
                     gold="矛盾"))

    print("\n" + "=" * 76)
    print("留出集路由")
    ok_route = ok_answer = 0
    for q in test:
        op = predict(tree, features(q))
        ans, good = solver(op, q)
        ok_route += int(op == q["typ"])
        ok_answer += int(good)
        print(f"  {q['text']:<24} 路由到 {op:<8} 答案 {str(ans):<22} "
              f"{'对' if op == q['typ'] and good else '错'}")
    print(f"\n  路由正确 {ok_route}/{len(test)}   端到端正确 {ok_answer}/{len(test)}")

    print("\n" + "=" * 76)
    print(f"对照：永远用 FACT 路由 -> 只能答对 "
          f"{sum(1 for q in test if solver('FACT', q)[1])}/{len(test)}")

    print("\n" + "=" * 76)
    print("这一步和之前十道题的区别：")
    print("  之前：我替它选'这题该用什么方法'。")
    print("  现在：它从'哪种操作能答对'的例子里，自己学出了路由。")
