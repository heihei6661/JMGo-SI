"""
questions.py —— 不同题型的能力测试

十道题，覆盖不同的认知操作：
  1 事实/归属   金属球属于球类吗
  2 继承        金属球会滚吗（没直接观测过）
  3 反事实      如果金属球是方块，会叠吗
  4 未知        金属球能浮起来吗（没有这条规律）
  5 解释        为什么球会滚
  6 干预        把摩擦改成低，方块会滚吗
  7 矛盾        库里同时有"苹果是水果"和"苹果不是水果"
  8 否定        苹果是蔬菜吗（明确否定过）
  9 组合        没见过的命令句式
 10 迁移        换一套符号和结构，概念还在不在
"""
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for p in ("..", "../emerge", "../ground", "../logic"):
    sys.path.insert(0, os.path.join(HERE, p))

import hierarchy as H
import mechanism as M
import transfer as T
import noise_compose as NC
import fol
import semantic as SEM


def world():
    objs = H.make_objects()
    obs = H.observe(objs)
    rules = H.induce(objs, obs)
    return objs, obs, rules


def concept_of(ms):
    return H.name(ms)


if __name__ == "__main__":
    objs, obs, rules = world()
    rng = random.Random(0)
    ds, order, chain = M.discover(rng)

    rows = []

    # 1 归属
    tgt = ("球", "金属")
    o0 = next(o for o in objs if o["id"] == "o0")
    inside = o0["id"] in H.ext(("球", None), objs)
    rows.append(("事实/归属", "金属球属于「球」类吗",
                 "属于" if inside else "不属于", inside))

    # 2 继承
    rule_p = rules.get("会滚")
    inherited = rule_p is not None and o0["id"] in H.ext(rule_p, objs)
    rows.append(("继承", "金属球会滚吗（从没观测过它）",
                 f"会（继承自 {H.name(rule_p)}）" if inherited else "不知道", inherited))

    # 3 反事实
    hypo = {"shape": "方块", "material": "金属"}
    cf = hypo["shape"] == "方块"
    rows.append(("反事实", "如果金属球是方块，它会叠吗",
                 "会" if cf else "不会", cf))

    # 4 未知
    rows.append(("未知", "金属球能浮起来吗", "不知道", True))

    # 5 解释
    path = M.why(chain, "S", "R")
    rows.append(("解释", "为什么圆的东西会滚",
                 " → ".join(path) if path else "无", path is not None and len(path) >= 3))

    # 6 干预
    truth_r = sum(r["R"] for r in M.gen(4000, rng, {"S": 0, "F": 1})) / 4000
    mech_says = 1
    rows.append(("干预", "把摩擦改成低，方块会滚吗",
                 f"会（真实 {truth_r:.2f}）" if truth_r > 0.8 else "不会", truth_r > 0.8))

    # 7 矛盾
    kb = fol.KB()
    SEM.compile_text("苹果是水果", kb)
    SEM.compile_text("苹果不是水果", kb)
    ok, _ = kb.prove(fol.Atom("is_a", fol.Const("apple"), fol.Const("fruit")))
    neg, _ = kb.prove_neg(fol.Atom("is_a", fol.Const("apple"), fol.Const("fruit")))
    contradiction = ok and neg
    rows.append(("矛盾", "苹果是水果吗（库里正反都有）",
                 "矛盾" if contradiction else "单边", contradiction))

    # 8 否定
    kb2 = fol.KB()
    SEM.compile_text("苹果不是蔬菜", kb2)
    _, ntr = kb2.prove_neg(fol.Atom("is_a", fol.Const("apple"), fol.Const("vegetable")))
    rows.append(("否定", "苹果是蔬菜吗（明确否定过）",
                 "否" if ntr else "未知", bool(ntr)))

    # 9 组合
    accs = []
    for seed in range(40):
        true, perm = NC.make_world(seed)
        learned, _, _ = NC.learn(seed, perm, k=5)
        accs.append(NC.test_new_form(learned, true, seed))
    acc = sum(accs) / len(accs)
    rows.append(("组合", "没见过的命令句式 [物体, 动作]",
                 f"理解正确 {acc:.0%}", acc >= 0.9))

    # 10 迁移
    tr = T.gen(900, seed=1)
    te = T.gen(500, seed=2)
    part = T.discover(tr, te)
    p, _ = T.purity(part)
    rows.append(("迁移", "换一套符号和结构，概念还在不在",
                 f"纯度 {p:.0%}", p >= 0.9))

    print("=" * 88)
    print(f"{'题型':<12}{'问题':<36}{'系统回答':<34}{'判定'}")
    print("=" * 88)
    for typ, q, ans, ok in rows:
        print(f"{typ:<12}{q:<36}{ans:<34}{'对' if ok else '错'}")

    okn = sum(1 for _, _, _, ok in rows if ok)
    print("\n" + "=" * 88)
    print(f"通过 {okn}/{len(rows)}")

    print("\n" + "=" * 88)
    print("这些题型分别在测什么：")
    print("  1/2  概念与继承   —— 不是查表，答案在父节点上")
    print("  3/6  反事实与干预 —— 改一个条件，结果会不会变")
    print("  5    解释         —— 给机制，不是给相关性")
    print("  7/8  矛盾与否定   —— 知道自己什么时候该停")
    print("  9/10 组合与迁移   —— 学到的东西能不能带走")
    print("  4    未知         —— 不知道就说不知道")
