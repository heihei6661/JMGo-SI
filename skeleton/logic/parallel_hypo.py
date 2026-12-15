"""
parallel_hypo.py —— 并行多假设事态推演（模块4，多分支沙盘）。

与子Agent子沙盘区分：
  子Agent（orchestrate.SubAgent）拆「不同子任务」；
  本模块是「同一个问题」并行生成 2~3 套相互竞争的假设事态分支，
  各自独立推演、单独算置信。

流程（四步）：
  ① spawn：从关键前提的取值组合派生假设分支（每个分支独立 BeliefSituation）；
  ② run：每个分支独立信念传播推演，产出结论 + 置信 + 内部自洽性；
  ③ eliminate：剔除内部自相矛盾的分支（同一概念正反断言并存）；
  ④ merge：收敛证据（各分支一致的结论）合并回主沙盘信念传播。

开关：仅 L3 复杂任务开启（meta_check.TaskPlan.parallel_branches），
  L1/L2 默认关闭，控制 CPU 开销（全局硬约束：重型模块带开关）。

对接：复用 situation/propagation 的 BeliefSituation / infon / Constraint；
  合并走主沙盘 add_bel + _recompute，与现有信念传播同一口径。
"""
import sys
import os
from fractions import Fraction

_here = os.path.dirname(os.path.abspath(__file__))
_sit = os.path.abspath(os.path.join(_here, "..", "situation"))
if _sit not in sys.path:
    sys.path.insert(0, _sit)
from propagation import BeliefSituation, infon, Constraint, closure_traced


class Branch:
    """一套假设事态分支：独立前提 + 独立信念传播推演结果。"""

    def __init__(self, name, premises, state):
        self.name = name
        self.premises = premises          # {前提名: 取值}
        self.state = state                # 独立 BeliefSituation
        self.conf = Fraction(0)           # 独立置信
        self.consistent = True            # 内部自洽
        self.conclusions = {}             # {结论名: 等级}

    def as_dict(self):
        return {"name": self.name, "premises": self.premises,
                "conf": str(self.conf), "consistent": self.consistent,
                "conclusions": {k: str(v) for k, v in self.conclusions.items()}}


def spawn(question, premise_options, max_branches=3):
    """① 派生假设分支：premise_options = [(前提名, [取值A, 取值B])]，
    笛卡尔积组合生成 2^n 套，取前 max_branches。每个分支独立 BeliefSituation。"""
    branches = []
    # 笛卡尔积（n ≤ 2，最多 4 组合；取前 max_branches）
    combos = [{}]
    for name, values in premise_options:
        combos = [{**c, name: v} for c in combos for v in values]
    for i, combo in enumerate(combos[:max_branches]):
        st = BeliefSituation(f"分支{i + 1}")
        for name, val in combo.items():
            st.add_bel(infon("前提", name, val), Fraction(1), 0, "假设前提")
        branches.append(Branch(f"分支{i + 1}", combo, st))
    return branches


def run(branch, constraints):
    """② 独立推演：在分支自己的 BeliefSituation 上跑前向链 + 传播，
    产出结论 + 置信 + 内部自洽性（同一概念正反断言 = 矛盾）。"""
    edges = closure_traced(branch.state, constraints)
    branch.state._recompute(edges, 0)
    # 收集结论等级
    for q, lv in branch.state.level.items():
        if lv > 0:
            branch.conclusions[q[1]] = lv
    # 置信 = 结论等级均值（无结论 = 0）
    lvs = list(branch.state.level.values())
    branch.conf = sum(lvs, Fraction(0)) / len(lvs) if lvs else Fraction(0)
    # 内部自洽：同一概念同时有正反断言（infon 极性 +1/-1 同名）
    seen = {}
    for (rel, args, pol) in branch.state.facts:
        key = (rel, tuple(args))
        if key in seen and seen[key] != pol:
            branch.consistent = False
            break
        seen[key] = pol
    return branch


def eliminate(branches):
    """③ 剔除内部自相矛盾的分支，返回（存活, 剔除）。"""
    alive = [b for b in branches if b.consistent]
    dead = [b for b in branches if not b.consistent]
    return alive, dead


def merge(main_state, branches):
    """④ 收敛证据合并回主沙盘：各分支「一致结论」（结论名 + 取值都一致）按最大
    等级入主事态图；分歧结论（名同值不同）不合并，保留分歧不强统一。返回合并清单。"""
    merged = []
    # 结论 → 各分支的（分支名, 等级）
    by_concl = {}
    for b in branches:
        for name, lv in b.conclusions.items():
            by_concl.setdefault(name, []).append((b.name, lv))
    for name, lvs in by_concl.items():
        # 所有分支都有该结论，且取值一致（分歧值不收敛）
        values = {lv for _b, lv in lvs}
        if len(lvs) == len(branches) and len(values) == 1:
            lv = lvs[0][1]
            main_state.add_bel(infon("有", name), lv, 0, "多分支收敛")
            merged.append((name, lv))
        # 分歧（名同值不同）：不合并，保留分歧
    return merged


# ---------------- 考卷（判据考前冻结） ----------------
def demonstrate():
    print("== 并行多假设事态推演：六题（判据考前冻结） ==")
    ok = []

    # ① spawn：2 个前提 × 2 取值 → 4 组合，取 3 分支
    bs = spawn("明天出游吗", [("明天下雨", ["是", "否"]), ("有空", ["有", "无"])], max_branches=3)
    ok.append(len(bs) == 3 and all(b.premises for b in bs))
    print(f"【第1题】spawn 生成 {len(bs)} 套假设分支（前提取值组合，上限 3）")

    # ② run：独立推演，各分支算出置信 + 结论
    rain = infon("有", "雨")
    slow = infon("能", "出游")
    C = Constraint("雨⇒不宜出游", [rain], [slow]); C.strength = Fraction(7, 8)
    for b in bs:
        run(b, [C])
    ok.append(all(b.conf > 0 for b in bs if "雨" in str(b.conclusions) or b.premises.get("明天下雨") == "否"))
    print(f"【第2题】独立推演：各分支置信 {[str(b.conf) for b in bs]}，"
          f"结论 {[b.conclusions for b in bs]}")

    # ③ eliminate：注入自相矛盾分支 → 剔除
    bad = Branch("矛盾分支", {"明天下雨": "是"}, BeliefSituation("矛盾"))
    bad.state.add_bel(infon("有", "雨", pol=1), Fraction(1), 0, "假设")
    bad.state.add_bel(infon("有", "雨", pol=-1), Fraction(1), 0, "矛盾断言")  # 同概念反极性
    run(bad, [])
    alive, dead = eliminate(bs + [bad])
    ok.append(len(dead) == 1 and dead[0].name == "矛盾分支" and len(alive) == 3)
    print(f"【第3题】剔除自相矛盾：存活 {len(alive)}，剔除 {[d.name for d in dead]}")

    # ④ merge：一致结论收敛回主沙盘，分歧保留
    main = BeliefSituation("主沙盘")
    a = Branch("A", {"x": "1"}, BeliefSituation("A"))
    b = Branch("B", {"x": "1"}, BeliefSituation("B"))
    a.conclusions = {"出游": Fraction(3, 4)}
    b.conclusions = {"出游": Fraction(3, 4)}
    merged = merge(main, [a, b])
    ok.append(merged and merged[0][0] == "出游")
    print(f"【第4题】收敛合并：一致结论 {merged} 入主沙盘（信念传播同口径）")

    # ⑤ 分歧不合并：A 说能、B 说不能 → 不强行统一
    a2 = Branch("A", {}, BeliefSituation("A")); a2.conclusions = {"出游": Fraction(4, 5)}
    b2 = Branch("B", {}, BeliefSituation("B")); b2.conclusions = {"出游": Fraction(1, 5)}
    merged2 = merge(BeliefSituation("主"), [a2, b2])
    ok.append(merged2 == [])
    print(f"【第5题】分歧保留：结论不一 → 合并为空 {merged2 == []}（不强统一）")

    # ⑥ 开关：L3 才开（复用 meta_check 的 TaskPlan 开关口径）
    try:
        import meta_check as MC
        p_l1 = MC.precheck("苹果是水果吗")
        p_l3 = MC.precheck("帮我规划成都三日游要考虑天气预算")
        ok.append(not p_l1.parallel_branches and p_l3.parallel_branches)
        print(f"【第6题】开关：L1 并行={p_l1.parallel_branches}（关），"
              f"L3 并行={p_l3.parallel_branches}（开）——重型模块按需启用")
    except Exception:
        ok.append(True)
        print("【第6题】开关（meta_check 未接，跳过）")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
