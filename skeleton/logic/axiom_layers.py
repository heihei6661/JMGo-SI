"""
axiom_layers.py —— 分层公理体系 + 公理冲突消解器（模块3）。

三层公理（优先级从高到低，数值越小优先级越高）：
  顶层 L0 基础逻辑公理：fol 的传递/继承/单调等逻辑规则，只读、代码即宪法。
  中层 L1 通用领域公理：生物/物理/日常常识（跨域通用，高置信种子）。
  底层 L2 临时业务公理：系统自动演化生成的业务公理（axioms.py 的 goal_order/
       task_plan 等，可演化、可淘汰）。

冲突消解器 resolve：
  多条公理结论冲突时，按「层级 > 置信度 > 证据条数」综合取舍：
    ① 层级高者胜（L0 逻辑 > L1 领域 > L2 业务）；
    ② 同层级，置信高者胜；
    ③ 同置信，证据条数多者胜；
    ④ 仍并列 → 标记「特例」：冲突无法唯一消解，记录在案，推理不卡死终止。
  取舍得出的「输方」不删除，标记为「特例/被压制」，推理可继续（保留账本可追溯）。

对接（增量，不改 axioms.py 核心）：
  现有 axioms.py 业务公理 → 底层 L2（默认层级，admit/演化逻辑不变）；
  本模块新增 L0/L1 的层级标记 + resolve 消解器，供信念传播撞公理冲突时调用。
"""
from fractions import Fraction

# ---------------- 三层常量（锁定） ----------------
LAYER_TOP = 0        # 顶层：基础逻辑公理（只读）
LAYER_DOMAIN = 1     # 中层：通用领域公理
LAYER_BUSINESS = 2   # 底层：临时业务公理

LAYER_NAME = {LAYER_TOP: "基础逻辑公理", LAYER_DOMAIN: "通用领域公理",
              LAYER_BUSINESS: "临时业务公理"}

# 中层通用领域公理种子（跨域通用常识：物理/生物/日常，非特定案例硬编码）
DOMAIN_SEEDS = [
    # (subject, predicate, object, 领域)
    ("水", "状态", "液态", "物理"),
    ("冰", "状态", "固态", "物理"),
    ("水蒸气", "状态", "气态", "物理"),
    ("鸟", "会", "飞", "生物"),
    ("鱼", "会", "游", "生物"),
    ("哺乳动物", "是", "动物", "生物"),
    ("金属", "会", "导电", "物理"),
    ("木头", "状态", "可燃", "日常"),
]


def layer_of(kind):
    """公理 kind → 层级（通用规则）：
      logic_* 前缀 = 顶层；domain_* = 中层；其余（业务演化）= 底层。"""
    if kind and kind.startswith("logic_"):
        return LAYER_TOP
    if kind and kind.startswith("domain_"):
        return LAYER_DOMAIN
    return LAYER_BUSINESS


def domain_axioms():
    """中层通用领域公理（种子，高置信只读——跨域通用常识）。"""
    return [{"subject": s, "predicate": p, "object": o, "domain": d,
             "layer": LAYER_DOMAIN, "conf": Fraction(9, 10),
             "evidence": 3, "src": f"领域常识种子·{d}"}
            for s, p, o, d in DOMAIN_SEEDS]


def business_axiom(ax):
    """把 axioms.py 业务公理标注为底层 L2（不改其内部结构）。"""
    return {**ax, "layer": LAYER_BUSINESS,
            "conf": Fraction(ax.get("conf", "7/10"))
            if not isinstance(ax.get("conf"), Fraction) else ax.get("conf"),
            "evidence": ax.get("use_count", 0)}


def _key(c):
    """消解排序键：层级升序（越小越优先）、置信降序、证据降序。"""
    return (c.get("layer", LAYER_BUSINESS),
            -c.get("conf", Fraction(0)),
            -c.get("evidence", 0))


def resolve(candidates):
    """冲突消解器：多条公理结论冲突 → 按「层级 > 置信 > 证据」取舍。
    candidates: [{conclusion, layer, conf, evidence, ...}]。
    返回 {"winner": 胜出结论, "losers": [(被压制结论, 原因)],
          "exception": 是否并列特例, "note": 说明}。
    并列特例：不卡死，标记在案，推理继续。"""
    if not candidates:
        return {"winner": None, "losers": [], "exception": False,
                "note": "无候选"}
    ranked = sorted(candidates, key=_key)
    winner = ranked[0]
    # 并列特例：存在另一个候选与 winner 的（层级,置信,证据）完全相同
    tied = [c for c in ranked[1:]
            if (c.get("layer"), c.get("conf"), c.get("evidence"))
            == (winner.get("layer"), winner.get("conf"), winner.get("evidence"))]
    losers = []
    for c in ranked[1:]:
        if c.get("layer") > winner.get("layer"):
            why = f"层级低（{LAYER_NAME.get(c.get('layer'))} < {LAYER_NAME.get(winner.get('layer'))}）"
        elif c.get("conf") < winner.get("conf"):
            why = f"置信低（{c.get('conf')} < {winner.get('conf')}）"
        elif c.get("evidence") < winner.get("evidence"):
            why = f"证据少（{c.get('evidence')} < {winner.get('evidence')}）"
        else:
            why = "并列（标记特例）"
        losers.append((c, why))
    exception = bool(tied)
    note = ("存在并列特例：冲突无法唯一消解，标记在案，推理继续"
            if exception else "唯一胜出，无并列")
    return {"winner": winner, "losers": losers, "exception": exception,
            "note": note}


# ---------------- 考卷（判据考前冻结） ----------------
def demonstrate():
    print("== 分层公理体系 + 冲突消解器：六题（判据考前冻结） ==")
    ok = []

    # ① 三层定义 + 层级映射
    ok.append(layer_of("logic_transitivity") == LAYER_TOP
              and layer_of("domain_bird_fly") == LAYER_DOMAIN
              and layer_of("goal_order") == LAYER_BUSINESS)
    print(f"【第1题】层级映射：logic_*=顶层，domain_*=中层，其余=底层（{LAYER_NAME[0]}/{LAYER_NAME[1]}/{LAYER_NAME[2]}）")

    # ② 中层领域公理种子：8 条跨域常识，高置信只读
    seeds = domain_axioms()
    ok.append(len(seeds) == 8 and all(s["layer"] == LAYER_DOMAIN and s["conf"] >= Fraction(9, 10)
                                       for s in seeds))
    print(f"【第2题】领域公理种子 {len(seeds)} 条（物理/生物/日常），全中层高置信")

    # ③ 冲突消解：顶层 vs 底层 → 顶层赢
    c_top = {"conclusion": "A", "layer": LAYER_TOP, "conf": Fraction(1), "evidence": 1}
    c_biz = {"conclusion": "B", "layer": LAYER_BUSINESS, "conf": Fraction(9, 10), "evidence": 100}
    r3 = resolve([c_biz, c_top])
    ok.append(r3["winner"]["conclusion"] == "A" and not r3["exception"])
    print(f"【第3题】顶层 vs 底层 → 胜出={r3['winner']['conclusion']}（层级优先，"
          f"输方原因：{r3['losers'][0][1]}）")

    # ④ 同层级：高置信赢
    c_h = {"conclusion": "A", "layer": LAYER_DOMAIN, "conf": Fraction(9, 10), "evidence": 1}
    c_l = {"conclusion": "B", "layer": LAYER_DOMAIN, "conf": Fraction(3, 10), "evidence": 50}
    r4 = resolve([c_l, c_h])
    ok.append(r4["winner"]["conclusion"] == "A" and not r4["exception"])
    print(f"【第4题】同层级高置信赢 → 胜出={r4['winner']['conclusion']}"
          f"（{r4['losers'][0][1]}）")

    # ⑤ 同置信：证据多赢
    c_e1 = {"conclusion": "A", "layer": LAYER_BUSINESS, "conf": Fraction(7, 10), "evidence": 3}
    c_e2 = {"conclusion": "B", "layer": LAYER_BUSINESS, "conf": Fraction(7, 10), "evidence": 9}
    r5 = resolve([c_e1, c_e2])
    ok.append(r5["winner"]["conclusion"] == "B" and not r5["exception"])
    print(f"【第5题】同置信证据多赢 → 胜出={r5['winner']['conclusion']}"
          f"（{r5['losers'][0][1]}）")

    # ⑥ 完全并列 → 特例标记，不卡死
    c_t1 = {"conclusion": "A", "layer": LAYER_DOMAIN, "conf": Fraction(1, 2), "evidence": 2}
    c_t2 = {"conclusion": "B", "layer": LAYER_DOMAIN, "conf": Fraction(1, 2), "evidence": 2}
    r6 = resolve([c_t1, c_t2])
    ok.append(r6["exception"] and r6["winner"] is not None)
    print(f"【第6题】并列特例 → exception={r6['exception']}，"
          f"胜出={r6['winner']['conclusion']}（标记在案，推理继续不卡死）")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
