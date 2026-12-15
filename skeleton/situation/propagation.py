"""
propagation.py —— 信念传播：一条事态的置信变化沿约束网连锁更新

原来：入库那一刻单点检查冲突，之后各事态互不知情。
现在：每个 infon 有精确有理置信等级（[0,1]，判决只用有理数），
      沿"约束 = 因果/概念边"的依赖网：
        传入证据 → 直接事实等级变化 → 所有经由前提推出的结论
        等级 = max over 支撑约束 (强度 × min(前提等级))
        撤回到 0 且无别的支撑路 → 依赖事态随之撤回（谱系"随因撤回"）
      unknown 仍然不是 false：撤回的事态退回 unknown，不写否定。
"""
from fractions import Fraction

from engine import infon, Situation, Constraint


def closure_traced(S, constraints, max_iter=50):
    """前向链 + 依赖记账：(约束, 前提元组, 结论) 三元组沿闭包生长。"""
    edges = []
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
                    edges.append((C, tuple(C.premise), q))
                    changed = True
        if not changed:
            break
    return edges


class BeliefSituation(Situation):
    """最小引擎 + 有理置信等级 + 约束网传播。"""

    def __init__(self, name, facts=(), anchors=None):
        super().__init__(name, facts, anchors)
        self.level = {}
        self.evidence = {}      # 证据托底：adjust/add_bel 设过的事实不被网络抬动也降不穿
        self.lineage = {}
        for f in facts:
            self.level[f] = Fraction(1)

    def add_bel(self, i, level, t, why):
        """直接事实入库（带等级与谱系）。"""
        self.facts.add(i)
        self.level[i] = level
        self.evidence[i] = level
        self.lineage.setdefault(i, []).append(("入库", t, why, level))
        return self

    def adjust(self, i, lv, t, why, edges, among=()):
        """一条事态的置信变化 → 沿约束网连锁重算依赖事态。
        调用即证据：给该 infon 设证据托底（网络抬不动也降不穿它）。"""
        changed = []
        if i in self.level:
            changed.append((i, self.level[i], lv, "本体"))
        if lv == 0:
            self.facts.discard(i)        # 撤回不是否定：退回 unknown（部分性红利）
        self.level[i] = lv
        self.evidence[i] = lv
        self.lineage.setdefault(i, []).append(
            ("证据上调" if lv > Fraction(0) else "撤回", t, why, lv))
        self._recompute(edges, t)
        return changed

    def _recompute(self, edges, t, hops=0):
        """派生结论重算（可升可降）：
        网络候选 = max over 支撑边 (强度 × min(前提等级))；
        最终 = max(证据托底, 网络候选)。直接事实不重算。
        前提走弱则下游跟着下调——除非那点有直接证据托底。"""
        if hops > 20:
            return
        best = {}                         # q -> (网络候选, 约束)
        for (C, premise, q) in edges:
            if q in self.facts:
                continue                  # 直接事实盖过推导
            lv = min((self.level.get(p, Fraction(0)) for p in premise),
                     default=Fraction(0)) * self._strength(C)
            cur = best.get(q)
            if cur is None or lv > cur[0]:
                best[q] = (lv, C)
        changed = False
        for q, (lv, C) in best.items():
            final = max(self.evidence.get(q, Fraction(0)), lv)
            old = self.level.get(q, Fraction(0))
            if final > old:
                self.level[q] = final
                self.lineage.setdefault(q, []).append(
                    ("传播上调", t, f"经 {C.name}（强度{self._strength(C)}）", final))
                changed = True
            elif final < old:
                self.level[q] = final
                if final == 0:
                    self.derived.discard(q)
                    self.lineage.setdefault(q, []).append(
                        ("随因撤回", t, f"{C.name} 的前提链断了", Fraction(0)))
                else:
                    self.lineage.setdefault(q, []).append(
                        ("传播下调", t, f"前提走弱（经 {C.name}）", final))
                changed = True
        if changed:
            self._recompute(edges, t, hops + 1)

    def _strength(self, C):
        s = getattr(C, "strength", None)
        return s if isinstance(s, Fraction) else Fraction(7, 8)


# ---------------- 实验 ----------------

def show(S, infons, title):
    print(f"  {title}")
    for i in infons:
        lv = S.level.get(i, Fraction(0))
        hit = S.support(i)
        print(f"    {i[0]}{i[1]}: support={hit:<8} 等级={lv}")


def main():
    CAUSAL = Fraction(7, 8)          # 机制强度（世界参数，明示的宇宙常数）

    smoke = infon("有", "烟")
    fire = infon("有", "火")
    heat = infon("有", "热源")
    risk = infon("灼", "边布")
    C1 = Constraint("烟⇒火", [smoke], [fire]); C1.strength = CAUSAL
    C2 = Constraint("火⇒热源", [fire], [heat]); C2.strength = CAUSAL
    C3 = Constraint("热源⇒布有灼风险", [heat], [risk]); C3.strength = CAUSAL

    # F1 链式传播（精确有理分档）
    S = BeliefSituation("巡查")
    S.add_bel(smoke, Fraction(9, 10), 0, "嗅觉证据")
    edges = closure_traced(S, [C1, C2, C3])
    S._recompute(edges, 1)
    chain = [smoke, fire, heat, risk]
    show(S, chain, "F1 传入证据沿因果链传播（等级 = 强度×min 前提）:")
    for q in (fire, heat, risk):
        for e in S.lineage.get(q, [])[-1:]:
            print(f"      谱系: {e[0]}@{e[1]} {e[2]} → {e[3]}")

    # F2 直接证据加强 → 下游连锁重算
    S2 = BeliefSituation("巡查2")
    S2.add_bel(smoke, Fraction(9, 10), 0, "嗅觉证据")
    edges2 = closure_traced(S2, [C1, C2, C3])
    S2._recompute(edges2, 1)
    S2.adjust(fire, Fraction(11, 12), 2, "火光目击（直接事实盖过推导）", edges2)
    show(S2, [fire, heat], "F2 目击把 火 提到 11/12 → 下游连锁:")
    print(f"      热源 新等级 = 11/12 × 7/8 = {Fraction(11,12) * CAUSAL}")

    # F3 撤回级联（烟是唯一支撑路 → 全链随因撤回）
    S3 = BeliefSituation("巡查3")
    S3.add_bel(smoke, Fraction(9, 10), 0, "嗅觉证据")
    edges3 = closure_traced(S3, [C1, C2, C3])
    S3._recompute(edges3, 1)
    S3.adjust(smoke, Fraction(0), 3, "到现场核实：没有烟（撤回，不是断言假）", edges3)
    show(S3, chain, "F3 源头撤回 → 依赖事态随因撤回（退回 unknown，不写否定）:")
    print(f"      火的谱系尾部: {S3.lineage.get(fire, [])[-1:]}")
    print(f"      布 = 吗? {S3.support(risk)}（unknown，不是 false —— 部分性红利）")
    bad = [e for e in S3.lineage.get(risk, []) if e[0] == "随因撤回"]
    print(f"      风险随因撤回在案 {len(bad)} 处")

    # F4 对照（不参赛）：没有传播的引擎，撤回后等级烂在原地
    SS = BeliefSituation("无传播对照")
    SS.add_bel(smoke, Fraction(9, 10), 0, "嗅觉证据")
    SS.derived.update({fire, heat, risk})
    SS.level.update({fire: Fraction(11, 12), heat: Fraction(11, 12),
                     risk: Fraction(11, 12)})
    SS.adjust(smoke, Fraction(0), 4, "撤回（无传播引擎只是单点改）", [])
    print("  F4 对照（不参赛）无传播引擎撤回后:")
    print(f"    火 support={SS.support(fire)} 等级={SS.level.get(fire)}"
          f" ← 陈旧等级亮着——这正是传播要消灭的隐形绿灯")

    # F5 概念边的阻断（企鹅 有翼 也推不出 会飞——缺省被事态阻断）
    wing = infon("有", "企鹅有翼")
    fly = infon("会", "企鹅飞")
    nofly = infon("不", "企鹅飞")
    C4 = Constraint("有翼⇒会飞（缺省）", [wing], [fly], defeaters=[nofly])
    C4.strength = Fraction(3, 4)
    S4 = BeliefSituation("概念网")
    S4.add_bel(wing, Fraction(1), 5, "形态观测")
    S4.add_bel(nofly, Fraction(4, 5), 5, "企鹅行为观测（缺省反例在案）")
    closure_traced(S4, [C4])
    print(f"  F5 概念边+阻断: 企鹅有翼 support={S4.support(wing)}, "
          f"企鹅飞 support={S4.support(fly)}（阻断条件成立 → 不污染等级）")


if __name__ == "__main__":
    main()

