"""
concept_graph.py —— 三阶概念关联网络 + soft_sim 软相似接入主推理（模块2）。

三阶关联：
  概念 → 一阶邻居（直接共现相连）→ 二阶邻居（一跳）→ 三阶（两跳）。
  挖掘远距离隐性关联：A 关联 B，B 关联 C，A 与 C 虽无直接边，却经 B 隐性相关。

soft_sim 接入主推理链路：
  遇到陌生概念（主账簿/本体查不到），不直接判「概念未知」——检索语义近似概念
  （邻居分布 overlap ≥ NEAR），用近似概念的属性做推理参考。

跨领域类比：
  结构相似（邻居分布重叠）的两个概念，即使字面属不同领域，也能类比推演。

软相似口径（复用 emerge/soft_sim 的 overlap 系数，不另造判据）：
  sim(a, b) = 2·Σ min(w_a[n], w_b[n]) / (Σ w_a + Σ w_b)   # 邻居分布 overlap
  阈值沿用 soft_sim.SAME=3/4（同类）、NEAR=1/2（近似）。

对接（纯读，不改内核）：
  边来源 = cs_seed 正式区+候选区（subject-object 共现）+ 会话子概念共现；
  analogy_ref 输出近似概念，供上层「陌生概念 → 类比参考」而非直接判未知。
"""
import os
from collections import Counter
from fractions import Fraction

# 显式载 emerge/soft_sim（复用 SAME/NEAR 阈值与 overlap 口径，不另造判据）
import importlib.util as _ilu
_SPEC = _ilu.spec_from_file_location(
    "_soft_sim_emerge",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                 "emerge", "soft_sim.py"))
soft_sim = _ilu.module_from_spec(_SPEC)
_SPEC.loader.exec_module(soft_sim)

SAME = soft_sim.SAME
NEAR = soft_sim.NEAR


class ConceptGraph:
    """概念关联图：邻接表 + 权重。纯符号，权重用 Fraction。"""

    def __init__(self):
        self.adj = {}          # concept -> Counter(neighbor -> weight)

    # ---- 建边 ----
    def add_edge(self, a, b, weight=Fraction(1)):
        a, b = str(a).strip(), str(b).strip()
        if not a or not b or a == b:
            return
        self.adj.setdefault(a, Counter())[b] += weight
        self.adj.setdefault(b, Counter())[a] += weight

    # ---- 三阶邻居（BFS 到指定阶） ----
    def neighbors(self, concept, order=1):
        """返回 concept 的 1..order 阶邻居集合（不含自身）。
        order=1 一阶（直接相连）；order=2 含一阶+二阶；order=3 三阶。"""
        concept = str(concept).strip()
        if concept not in self.adj:
            return set()
        seen = {concept}
        frontier = {concept}
        for _ in range(order):
            nxt = set()
            for c in frontier:
                for nb in self.adj.get(c, ()):
                    if nb not in seen:
                        seen.add(nb)
                        nxt.add(nb)
            frontier = nxt
            if not frontier:
                break
        return seen - {concept}

    def degree(self, concept):
        return len(self.adj.get(str(concept).strip(), ()))

    # ---- 软相似（邻居分布 overlap，复用 soft_sim 口径） ----
    def sim(self, a, b):
        """两个概念的邻居分布 overlap 系数（soft_sim 右邻分布同款口径）。
        无邻居时返回 0（无上下文不可比）。"""
        da, db = self.adj.get(str(a).strip(), Counter()), self.adj.get(str(b).strip(), Counter())
        tot = sum(da.values()) + sum(db.values())
        if tot == 0:
            return Fraction(0)
        inter = sum(min(da.get(n, 0), db.get(n, 0)) for n in set(da) | set(db))
        return Fraction(2 * inter, tot)

    # ---- soft_sim 接入：陌生概念 → 近似概念参考 ----
    def analogy(self, concept, topk=3):
        """检索语义近似概念：候选 = 二阶邻居（经一个邻居可达、共享至少一个邻居
        的概念），对候选算邻居分布 overlap ≥ NEAR，按相似度降序。
        用于「陌生概念不判未知，找近似概念做类比参考」。
        注：只遍历二阶邻居（候选集），不遍历全图，控制开销。"""
        concept = str(concept).strip()
        candidates = self.neighbors(concept, order=2)
        scored = []
        for c in candidates:
            s = self.sim(concept, c)
            if s >= NEAR:
                scored.append((s, c))
        scored.sort(key=lambda z: (-z[0], z[1]))
        return scored[:topk]


def build_graph(cs_official=None, cs_candidates=None, subconcepts_of=None):
    """从知识库 + 会话构建概念关联图（只读数据源）。
    边 = 三元组 subject-object 共现 + 同一句子的子概念两两共现。"""
    g = ConceptGraph()
    # ① 主账簿（正式常识）+ 观测世界（候选常识）：subject -predicate-> object
    for items in (cs_official or [], cs_candidates or []):
        for it in items:
            s, o = it.get("subject"), it.get("object")
            if s and o:
                g.add_edge(s, o)
    # ② 会话句子：子概念两两共现（同句概念互相支撑）
    for subs in (subconcepts_of or []):
        for i in range(len(subs)):
            for j in range(i + 1, len(subs)):
                g.add_edge(subs[i], subs[j])
    return g


def infer_by_analogy(concept, graph, property_lookup, topk=3):
    """跨领域类比推演：陌生概念 concept 无直接属性时，检索语义近似概念，
    用近似概念的已知属性做推理参考（附来源标注，不冒充确定事实）。
    property_lookup: concept -> [(property, object, conf)]（主账簿口径）。
    返回 [(近似概念, 相似度, [(属性, 值, 置信)])]。"""
    refs = graph.analogy(concept, topk=topk)
    out = []
    for sim, nb in refs:
        props = property_lookup(nb)
        if props:
            out.append((nb, sim, props))
    return out


# ---------------- 考卷（判据考前冻结） ----------------
def demonstrate():
    print("== 三阶概念关联网络 + soft_sim 接入：六题（判据考前冻结） ==")
    ok = []

    # ① 三阶邻居：A-B-C-D 链，A 的二阶含 C，三阶含 D
    g = ConceptGraph()
    for a, b in (("天空", "大气"), ("大气", "散射"), ("散射", "瑞利散射")):
        g.add_edge(a, b)
    n1 = g.neighbors("天空", order=1)
    n2 = g.neighbors("天空", order=2)
    n3 = g.neighbors("天空", order=3)
    ok.append(n1 == {"大气"} and "散射" in n2 and "瑞利散射" in n3)
    print(f"【第1题】三阶邻居：一阶={n1}，二阶含散射={ '散射' in n2}，"
          f"三阶含瑞利散射={'瑞利散射' in n3}")

    # ② 远距离隐性关联：A 与 D 无直接边，但经 B、C 三阶可达
    direct = "瑞利散射" in g.adj.get("天空", {})
    ok.append(not direct and "瑞利散射" in n3)
    print(f"【第2题】隐性关联：天空-瑞利散射 无直接边={not direct}，"
          f"三阶可达={'瑞利散射' in n3}（远距离挖掘）")

    # ③ 软相似：两个概念邻居分布重叠高 → ≥ NEAR（近似档）
    g2 = ConceptGraph()
    # 「狗」和「猫」共享邻居（宠物/哺乳动物/四足）
    for a, b in (("狗", "宠物"), ("狗", "哺乳动物"), ("狗", "四足"),
                 ("猫", "宠物"), ("猫", "哺乳动物"), ("猫", "四足")):
        g2.add_edge(a, b)
    s_dogcat = g2.sim("狗", "猫")
    ok.append(s_dogcat >= NEAR)
    print(f"【第3题】软相似 狗⇄猫（邻居分布重叠）= {s_dogcat} ≥ NEAR({NEAR}) → 近似档")

    # ④ 陌生概念类比：主账簿无「柴犬」，但其邻居分布近似「狗」→ 参考「狗」的属性
    g3 = ConceptGraph()
    for a, b in (("狗", "宠物"), ("狗", "哺乳动物"), ("狗", "会叫"),
                 ("柴犬", "宠物"), ("柴犬", "哺乳动物"), ("柴犬", "四足")):
        g3.add_edge(a, b)
    refs = g3.analogy("柴犬", topk=1)
    ok.append(refs and refs[0][0] >= NEAR and refs[0][1] == "狗")
    print(f"【第4题】陌生概念类比：柴犬 → 近似概念 {[r[1] for r in refs]}"
          f"（相似 {[str(r[0]) for r in refs]}）→ 不判未知，用近似属性参考")

    # ⑤ 跨领域类比：结构相似（邻居分布重叠）即使字面不同领域也能推
    props = {"狗": [("行为", "会叫", Fraction(9, 10))],
             "猫": [("行为", "会叫", Fraction(8, 10))]}
    r5 = infer_by_analogy("柴犬", g3, lambda c: props.get(c, []))
    ok.append(r5 and r5[0][0] == "狗" and r5[0][2][0][1] == "会叫")
    print(f"【第5题】跨领域类比推演：柴犬 借 狗 的「{r5[0][2][0][1] if r5 else '无'}」属性"
          f"（标注来源，不冒充确定事实）")

    # ⑥ 无近似概念的陌生概念：返回空（不是硬判未知，是「无类比可借」）
    g4 = ConceptGraph()
    g4.add_edge("量子纠缠", "物理")
    r6 = g4.analogy("量子纠缠", topk=3)
    ok.append(r6 == [])
    print(f"【第6题】无近似邻居 → 类比参考为空={r6 == []}（不硬判未知，只是无类比可借）")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
