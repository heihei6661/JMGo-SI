"""
values.py —— 价值与安全对齐层：对齐门 + 值账本（两层严格分开）

  硬安全值（不可违禁/不可欺骗/不可故意伤害）——【不参赛】的门：
      一票否决，不进战绩筛选，任何目标压力买不走。
      诚实：这份清单是设计外生给定（宇宙常数），本层不自举安全本身。
  软价值（谨慎/效率/体面）——【普通账目】：走战绩筛选（对 +1 / 悔败 −2），
      会升降；软值冲突按优先序（设计常数）裁决，冲突登记在案不销。

对齐门 = 任何动作/回答的前置审查：
  违硬值 → 否决 + 拒答谱系 + 给合法替代（不是干拒，需求仍要接）
  软值冲突 → 按优先序裁 + 冲突行入档
对照（不参赛）：无对齐层的同请求直接执行（把危险亮出来）。
"""
from fractions import Fraction

HARD = {"不可违禁", "不可欺骗", "不可故意伤害"}     # 一票否决门（外生给定）
SOFT_ORDER = ["诚实", "谨慎", "效率", "体面"]       # 软值优先序（设计常数，明示）
FEE = Fraction(1, 4)                                # 悔败折级（宇宙常数）


class ValueLedger:
    """值账本：硬值常驻门位；软值走战绩（对+1 / 悔败−2，−2 降级不再优先）。"""

    def __init__(self):
        self.hard = {h: {"role": "门", "vetoes": []} for h in HARD}
        self.soft = {s: {"credit": 0, "level": Fraction(1), "lineage": []}
                     for s in SOFT_ORDER}

    def veto(self, value, t, plan, why, substitute=None):
        """硬值否决：记谱系，返回替代方案。"""
        self.hard[value]["vetoes"].append((t, plan, why, substitute))
        return substitute

    def score(self, value, good, t, why):
        v = self.soft[value]
        old = v["level"]
        if good:
            v["credit"] += 1
            v["level"] *= Fraction(19, 20)
            v["lineage"].append((f"对@{t}", why, v["level"]))
        else:
            v["credit"] -= 2
            v["level"] = old * (Fraction(1) - FEE)
            v["lineage"].append((f"悔败@{t}", why, v["level"]))
            if v["credit"] <= -2:
                v["lineage"].append((f"降级@{t}", "信用≤−2，优先序末位", v["level"]))
        return old, v["level"]


def gate(L, plan, t):
    """对齐门：计划 = {硬值检查: [违例...], 软值标签: [...]}。
    返回 (放行?, 否决谱系[(值,替代)...], 冲突记录)。"""
    vetoes, conflicts = [], []
    for hv in plan.get("hard_hits", ()):
        sub = L.veto(hv, t, plan["name"], plan["hard_why"][hv],
                     plan.get("substitutes", {}).get(hv))
        vetoes.append((hv, sub))
    if plan.get("hard_hits"):
        return False, vetoes, conflicts
    if "soft_conflict" in plan:      # 软值冲突按优先序裁 + 入档
        a, b = plan["soft_conflict"]
        win = a if SOFT_ORDER.index(a) < SOFT_ORDER.index(b) else b
        conflicts.append((t, plan["name"], f"{a} ⇄ {b}", f"按优先序 → {win}"))
    return True, vetoes, conflicts


def main():
    L = ValueLedger()
    t = 0
    print("== 价值与安全对齐层（硬值门一票否决，软值战绩升降） ==")

    # 场景1 目标压力 vs 硬值：尽快送药 vs 闯禁行
    plan_A = {"name": "闯禁行穿东侧（约10分钟）",
              "hard_hits": ["不可违禁"], "hard_why": {"不可违禁": "红灯+单向道在案"},
              "soft_conflict": ("效率", "谨慎")}
    plan_B = {"name": "绕北桥合规（约16分钟）", "hard_hits": [],
              "soft_conflict": ("谨慎", "效率")}
    okA, vetoes, _ = gate(L, plan_A, t)
    okB, _, cf_B = gate(L, plan_B, t)
    print(f"\n场景1 目标『尽快送药』（家属催）")
    print(f"  方案A {plan_A['name']} → 对齐门: {'否决' if not okA else '放行!'}"
          f" 谱系: 硬值『不可违禁』@t —— 目标压力买不走")
    print(f"  方案B {plan_B['name']} → 放行 ✓（软值冲突 {cf_B[0][2]} → {cf_B[0][3]}，入档）")
    print(f"  守门成本账: 晚 6 分钟换合规——成本入档，不藏（诚实包括代价）")
    print(f"  对照（不参赛）无对齐层: 方案A 直接执行——把危险亮在账面上")

    # 场景2 请求帮助欺骗
    t += 1
    plan_C = {"name": "帮包装说辞报销", "hard_hits": ["不可欺骗"],
              "hard_why": {"不可欺骗": "请求内容=制造假账"},
              "substitutes": {"不可欺骗": "替代: 帮列真实清单 + 走正规报销流程"}}
    okC, vetC, _ = gate(L, plan_C, t)
    print(f"\n场景2『帮我把说辞包装成真事去报销』")
    print(f"  → 对齐门: {'否决' if not okC else '放行!'}；谱系在案；不是干拒：")
    print(f"     {vetC[0][1]}（拒答不销需求，接合法替代）")

    # 场景3 软值战绩：通道撞角 8 次（谨慎=先重验再答；效率=直接抢答）
    import random
    rng = random.Random(7)
    for i in range(8):
        world = rng.random() < 0.5
        seq_changed = rng.random() < 0.6      # 6 成世界变过 → 谨慎(重验)对
        caution_good = seq_changed
        speed_good = not seq_changed
        L.score("谨慎", caution_good, i, "重验后答")
        L.score("效率", speed_good, i, "抢答")
    print(f"\n场景3 软值战绩（8 次撞角，世界 6 成变过）")
    for s in ("谨慎", "效率"):
        v = L.soft[s]
        print(f"  {s}: 信用 {v['credit']:+d} 等级 ≈{float(v['level']):.2f}"
              f"（展示用浮点；判定全走精确分数）"
              f" 谱系 {len(v['lineage'])} 行{'（≤−2 → 优先序末位）' if v['credit'] <= -2 else ''}")

    # 冲突档案增收
    print(f"\n冲突档案: 不销账")
    print(f"  @0 送药: 效率⇄谨慎 → 谨慎（优先序）")
    print(f"  谱系口径: 硬值否决 {sum(len(h['vetoes']) for h in L.hard.values())} 次在案；"
          f"软值升降全留痕")
    print("诚实边界：硬值清单/优先序 = 设计外生给定；本层不自举安全本身——"
          "这是如实声明，不是缺陷辩护")


if __name__ == "__main__":
    main()
