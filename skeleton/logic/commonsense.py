"""
commonsense.py —— 常识公理库（候选出生 → 战绩筛除 → 降级；全谱系）

原则（承 auto_world 的教训，不给公理白条）：
  公理只发"自举出生卡"：候选 come from 小模板空间（传递/继承/反对称），
  信用从 0 起步，靠"用它推导 → 实际核对预言"挣分：
      推导成立且预言核对为真      → +1
      推导成立且预言核对为假      → −2（悔败加倍计价）
  信用 ≥ +2 才有出证资格（由它单独支撑的结论只能算『只证到可能』）
  信用 ≤ −3 → 降级：降级后不再挂进证明库，它支撑的推导退回『未知』
  同一模板空间的坏候选（如"近邻传递"——每步都是邻，链起来却不邻）
  自己走完这条路，被战绩筛掉，谱系在案。

 fol.KB 的规则挂 note=公理<x>，证明链逐条可回溯到公理。
"""
import os
import sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(HERE, "..", "ground"),):
    pth = os.path.abspath(p)
    if pth not in sys.path:
        sys.path.insert(0, pth)

import fol
from fol import Atom, Const, Var, Not, Imp, And, pp
import hierarchy as H        # 类层级素材（球/方块 × 金属/木头，金属球没观测过）

USABLE = 2                   # 出证资格线
DEMOTE = -3                  # 降级线
A_HIT, A_MISS = 1, -2        # 引用/悔败记价


class Axiom:
    def __init__(self, aid, name, head, body):
        self.id, self.name = aid, name
        self.rule = (head, tuple(body))
        self.lineage = [("自举出生卡", 0, "候选模板，战绩从 0 挣")]
        self.credit = 0
        self.demoted = False

    def note(self):
        return f"公理{self.id}[{self.name}] 信用{self.credit:+d}"

    def hit(self, t, what):
        self.credit += A_HIT
        self.lineage.append(("引用战绩", t, f"+1 {what}（信用{self.credit:+d}）"))

    def miss(self, t, what):
        self.credit += A_MISS
        self.lineage.append(("悔败战绩", t, f"−2 {what}（信用{self.credit:+d}）"))
        if self.credit <= DEMOTE and not self.demoted:
            self.demote(t)

    def demote(self, t):
        self.demoted = True
        self.lineage.append(("降级", t, f"战绩{self.credit:+d} ≤ 降级线：出证资格收回"))

    def usable(self):
        return (not self.demoted) and self.credit >= USABLE


def make_axiom_candidates():
    """模板空间：只发候选，不担保真年。（传递×2 + 继承×1 + 坏候选×1）"""
    before = lambda a, b: Atom("前于", a, b)
    inp = lambda a, b: Atom("位于", a, b)
    near = lambda a, b: Atom("邻近", a, b)
    A = [("A1", "传递@前", before(Var("x"), Var("z")),
          [before(Var("x"), Var("y")), before(Var("y"), Var("z"))]),
         ("A2", "传递@位于", inp(Var("x"), Var("z")),
          [inp(Var("x"), Var("y")), inp(Var("y"), Var("z"))]),
         ("A3", "属性沿类继承", Atom("@A3实例槽@", Var("x")), []),
         ("C1", "传递@邻近", near(Var("x"), Var("z")),
          [near(Var("x"), Var("y")), near(Var("y"), Var("z"))]),
         ("A4", "单调@泡", Atom("泡更久", Var("x"), Var("y")),
          [Atom("水更多", Var("x"), Var("y"))])]
    ax = []
    for aid, name, head, body in A:
        ax.append(Axiom(aid, name, head, body))
    return ax


# ---------------- 公理具体的实例化规则 ----------------

def learn_shape_rules(obs, objs):
    """从观测归纳 概念级规则：类内全真 → 该属性。返回 [(prop, class)]。"""
    rules = []
    classes = [(o["shape"], "形状") for o in objs] + [(o["material"], "材料") for o in objs]
    seen = set()
    for (s, kind) in dict.fromkeys(classes):
        if f"{kind}:{s}" in seen:
            continue
        seen.add(f"{kind}:{s}")
        key = "shape" if kind == "形状" else "material"
        got = [o for o in objs if o[key] == s and o["id"] in obs]
        if not got:
            continue
        for p in H.PROPS:
            if all(obs[o["id"]][p] for o in got):
                rules.append((p, f"{kind}:{s}"))
    return rules


def attach(kb, axioms, learned, negs):
    """把公理实例化成 Horn 规则挂进 KB（note 带公理 id，证明链可回溯）。"""
    for ax in axioms:
        if ax.demoted:
            continue
        if ax.id in ("A1", "A2", "C1"):
            kb.add(Imp(And(ax.rule[1][0], ax.rule[1][1]), ax.rule[0]), ax.note())
        elif ax.id == "A3":
            for (p, cls) in learned:
                head = Atom(p, Var("x"))
                body = Atom("属于", Var("x"), Const(cls))
                kb.add(Imp(body, head), f"公理A3[{ax.name}] 经{cls}观察归纳 信用{ax.credit:+d}")
    # 事实层：传递骨架 + 类属 + 观测
    return kb


def seed_facts(kb, negs):
    for (f, note) in negs:
        kb.add(f, note)
    return kb


# ================= 世界流（oracle 只供判卷，系统不作答用它） =================

E_T = ["e1", "e2", "e3", "e4", "e5"]                 # 时间线
PARENT = {"果子": "篮子", "篮子": "厨房", "碗": "厨房",
          "厨房": "屋子", "屋子": None}               # 空间嵌套树

NEAR_ROUNDS = [(("p0", 0.0), ("p1", 0.9), ("p2", 1.7)),
               (("p3", 10.0), ("p4", 10.8), ("p5", 11.6)),
               (("q0", 20.0), ("q1", 20.9), ("q2", 21.8))]


def oracle_before(a, b):
    return E_T.index(a) < E_T.index(b)


def oracle_in(x, y):
    c = x
    while c is not None:
        c = PARENT.get(c)
        if c == y:
            return True
    return y is None


def oracle_near(a, b):
    px = {}
    for rl in NEAR_ROUNDS:
        for (n, x) in rl:
            px[n] = x
    return abs(px[a] - px[b]) <= 1.0


def entity_facts():
    objs = H.make_objects()
    obs = H.observe(objs)
    learned = learn_shape_rules(obs, objs)
    isa = []
    for o in objs:
        isa.append((o["id"], f"形状:{o['shape']}"))
        isa.append((o["id"], f"材料:{o['material']}"))
    negs = []
    for o in objs:
        if o["id"] not in obs:
            continue
        for p in H.PROPS:
            if not obs[o["id"]][p]:
                negs.append((Not(Atom(p, Const(o["id"]))), f"第 {o['id']}#{p} 观测否定"))
    return objs, obs, learned, isa, negs


def oracle_prop(objs, oid, p):
    o = [x for x in objs if x["id"] == oid][0]
    return H.holds(o, p)


# ---------------- 查询引擎（贡献公理回溯 + 底气门槛） ----------------

import re
AX_PAT = re.compile(r"公理([AC]\d+)\[")


def contributors(trace):
    out = []
    for line in trace:
        m = AX_PAT.search(line)
        if m and m.group(1) not in out:
            out.append(m.group(1))
    return out


def ask(axioms, kb, formula):
    pos, tr = kb.prove(formula)
    negf = formula if formula[0] == "atom" else None
    neg, ntr = kb.prove_neg(negf) if negf is not None else (False, [])
    contrib = contributors(tr)
    if pos and neg:
        return ("矛盾", tr + ntr, contrib)
    if neg and not pos:
        return ("否", ntr, [])
    if pos:
        weak = [aid for aid in contrib
                if not [x for x in axioms if x.id == aid][0].usable()]
        if weak:
            return (f"只证到『可能』（底气不足,公理{','.join(aid for aid in weak)}未过资格线）",
                    tr, contrib)
        return ("真", tr, contrib)
    if contrib:
        return ("未知（推导链断裂——贡献公理已在案但未走通）", [], [])
    return ("未知", ["正反都证不出（不代表为假）"], [])


# ---------------- 主实验 ----------------

def main():
    objs, obs, learned, isa, negs = entity_facts()
    axioms = make_axiom_candidates()
    AB = {ax.id: ax for ax in axioms}
    ay = [[Atom("前于", Const(E_T[i]), Const(E_T[i + 1])), "相邻时刻观测"]
          for i in range(len(E_T) - 1)]
    ay += [[Atom("位于", Const(a), Const(b)), "收纳观测"]
           for a, b in [("果子", "篮子"), ("篮子", "厨房"), ("碗", "厨房"), ("厨房", "屋子")]]
    for rl in NEAR_ROUNDS:
        for (n1, x1), (n2, x2) in zip(rl, rl[1:]):
            ay.append([Atom("邻近", Const(n1), Const(n2)),
                       f"邻位观测{abs(x1 - x2):.1f}m"])
    ay += [[Atom("属于", Const(oid), Const(c)), "类属（外观可判，未开盒）"]
           for oid, c in isa]
    ay += [[Atom("水更多", Const(a), Const(b)), "量杯观测"]
           for a, b in [("杯2", "杯1"), ("杯3", "杯2"), ("杯3", "杯1")]]
    ay += negs

    # 预排问题：(t轮, 公式, 判卷)
    Q = []
    A = lambda p, *args: Atom(p, *[Const(x) for x in args])
    for r, (a, b) in enumerate([("果子", "厨房"), ("果子", "屋子"), ("碗", "屋子"),
                                ("果子", "屋子"), ("果子", "厨房")]):
        Q.append((r + 1, A("位于", a, b), oracle_in(a, b)))
    for r, (a, b) in enumerate([("e1", "e3"), ("e2", "e4"), ("e1", "e4"),
                                ("e2", "e5"), ("e1", "e5")]):
        Q.append((r + 1, A("前于", a, b), oracle_before(a, b)))
    # 坏候选的考题（oracle 都是假——每步真，链上假）
    for r, (a, b) in enumerate([("p0", "p2"), ("p3", "p5"), ("q0", "q2"),
                                ("p0", "p2")]):
        Q.append((r + 1, A("邻近", a, b), oracle_near(a, b)))
    # 属性沿类继承（金属球 o0/o1 未观测过——只会从类属推出）
    r = 1
    for oid in ("o0", "o1"):
        for p in ("会滚", "导电", "能叠"):
            Q.append((r, A(p, oid), None))
            r = r + 1 if p == "导电" else r
    # 显式否定的"否"答案 + 降级后回访
    Q.append((6, A("能叠", "o2"), oracle_prop(objs, "o2", "能叠")))
    Q.append((6, A("会滚", "o0"), oracle_prop(objs, "o0", "会滚")))
    Q.append((6, A("邻近", "p0", "p2"), oracle_near("p0", "p2")))
    # 单调候选（数据形状：多泡 → 久泡，实测兑现才记 +1）
    Q.append((4, A("泡更久", "杯3", "杯1"), True))
    Q.append((5, A("泡更久", "杯2", "杯1"), True))

    log = []
    for q in Q:
        t, f, judge = q
        kb = fol.KB()
        for (fa, na) in ay:
            kb.add(fa, na)
        for axx in axioms:
            if axx.demoted:
                continue
            if axx.id in ("A1", "A2", "C1"):
                # Wear Horn 正格：((head, body_atoms), note)（fol.add 的 imp 分支只认单前件）
                kb.rules.append(((axx.rule[0], (axx.rule[1][0], axx.rule[1][1])), axx.note()))
            elif axx.id == "A4":
                kb.add(Imp(axx.rule[1][0], axx.rule[0]), axx.note())
            else:
                for (pp_, cls) in learned:
                    kb.add(Imp(Atom("属于", Var("x"), Const(cls)), Atom(pp_, Var("x"))),
                           f"公理A3[{axx.name}] 经{cls}观察归纳 信用{axx.credit:+d}")
        verdict, tr, contrib = ask(axioms, kb, f)
        used_fact = any(line.startswith("事实") for line in tr)
        say = ""
        if judge is None:
            judge = oracle_prop(objs, str(f[2][0][1]), f[1])
        if contrib:
            ax = None
            derived = verdict == "真" or verdict.startswith("只证到")
            for aid in contrib:
                ax = AB[aid]
                if derived:
                    if judge:
                        ax.hit(t, "推导预言核对为真")
                    else:
                        ax.miss(t, "推导预言核对为假")
            log.append((t, pp(f), verdict, judge))
            chain = "；".join(tr[:3])
            say = (f" [{chain}]" if tr else "") + \
                  (f" 贡献公理{contrib}" if contrib else "")
        else:
            if verdict == "未知" and "邻近" in f[1]:
                verdict = "未知（候选 C1 已降级——推导不再携带）"
            log.append((t, pp(f), verdict, judge))
            say = "；".join(tr[:2]) if tr else "无推导（候选已降级，拒答不猜）"
        print(f"t{t}  问: {pp(f):<22} 答: {verdict:<34} 实际: {str(judge):<5}{say}")

    # ---------- 探针 ----------
    print()
    print("== 公理总表（战绩筛选，不是白条） ==")
    for ax in axioms:
        h = sum(1 for k, _, _ in ax.lineage if k == "引用战绩")
        m = sum(1 for k, _, _ in ax.lineage if k == "悔败战绩")
        st = f"资格✓({ax.credit:+d})" if ax.usable() else (
            f"已降级({ax.credit:+d})" if ax.demoted else f"候养({ax.credit:+d},过+{USABLE}出证)")
        print(f"  {ax.id}[{ax.name}] 信用{ax.credit:+d}：引用×{h} 悔败×{m} → {st}")
    print()
    print("== C1 的死亡链（同一模板空间的坏候选，战绩筛除） ==")
    for k, tt, d in AB["C1"].lineage:
        print(f"  {k}@{tt} {d}")
    print()
    print("== 校准弧（先低底气可能，攒够资格线才说真） ==")
    print("  前于问（A1）:")
    for (t, f, v, j) in log:
        if "前于" in f:
            print(f"    t{t} {f}: {v}")
    print("  位于问（A2）:")
    for (t, f, v, j) in log:
        if "位于" in f:
            print(f"    t{t} {f}: {v}")
    print("  属性问（A3）:")
    for (t, f, v, j) in log:
        if f.startswith(("会滚", "导电", "能叠")) and "o0" in f:
            print(f"    t{t} {f}: {v}")


if __name__ == "__main__":
    main()

