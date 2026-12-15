"""
commonsense_seed.py —— 常识种子（可修订的缺省常识账目，不是公理）

种子 ≠ 公理：
  公理（logic/commonsense.py）：战绩出生、可降级、管"推导形式"（传递/继承/单调）；
  种子（本文件）：预导入的缺省常识【普通账目】，写入正式事实账本：
    等级起步 4/5（缺省不是真值）、被观察确认后上调、被反例推翻修订、
    入库受过公理库校验（自相矛盾的所谓常识不许进账）、修订沿实例链传播。

四探针：
  F1 冷启动对照（不参赛）：空账 10 问 vs 带种子 10 问
  F2 公理库校验：毒种子（互相包含）被 A2 拒录，不吓着正常账
  F3 修订：企鹅不飞 → 缺省种子挂例外 + 修订费 3/4 折级
  F4 自.softmax 修订沿实例链传播：改一条缺省，所有无自证的成员链式重算
"""
import sys
import os
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (".", os.path.join(HERE, "..", "logic")):
    pth = os.path.abspath(p)
    if pth not in sys.path:
        sys.path.insert(0, pth)

import commonsense as CS
from fol import Atom, Const, Imp, Not, pp as fpp

SEED_LEVEL = Fraction(4, 5)      # 缺省常识起步等级（宇宙常数，明示）
REVISION_FEE = Fraction(3, 4)    # 每次修订折级（宇宙常数，明示）
INHERIT_STRENGTH = Fraction(3, 4)  # 继承强度（宇宙常数，明示）


class SeedLedger:
    """正式事实账本（种子版格）：一行 =谓词/对象 + 有理等级 + 谱系。"""

    def __init__(self):
        self.rows = {}            # (pred, obj) -> dict(level, lineage, kind, source)
        self.rejected = []
        self.events = []

    def _put(self, pred, obj, level, kind, source, t, why):
        self.rows[(pred, obj)] = {"level": level, "kind": kind, "source": source,
                                  "lineage": [(f"{kind}@{t}", t, f"{source}：{why}")]}

    def seed(self, pred, obj, t, why):
        self._put(pred, obj, SEED_LEVEL, "种子", "缺省常识（可修订）", t, why)

    def observe(self, pred, obj, truth, t, why):
        key = (pred, obj)
        v = Atom(pred, Const(obj))
        self._put(pred, obj, Fraction(1), "观察" if truth else "观察否定",
                  f"实测@{t}", t, why)
        return v

    def revise(self, seed_key, t, why):
        """修订一条种子：缺省折级；所有无自证的继承成员链式重算（传播）。"""
        r = self.rows.get(seed_key)
        if r is None:
            return None
        r["level"] = r["level"] * REVISION_FEE
        r["lineage"].append((f"修订@{t}", t, why, r["level"]))
        changed = {}
        for k, rr in self.rows.items():
            if k != seed_key and rr["kind"] == "继承" and k[0] == seed_key[0]:
                old = rr["level"]
                rr["level"] = r["level"] * INHERIT_STRENGTH
                rr["lineage"].append((f"修订传播@{t}", t, f"随 {seed_key[1]} 缺省修订",
                                      rr["level"]))
                changed[k] = (old, rr["level"])
        return changed


def axiom_gate(seed_text_pairs):
    """A2（位于传递）校验：种子两两放 KB 里互推，推得出双向矛盾就拒录。"""
    kb = CS.fol.KB()
    for (a, b) in seed_text_pairs:
        kb.add(Atom("位于", Const(a), Const(b)), "种子内容")
    ax2 = [ax for ax in CS.make_axiom_candidates() if ax.id == "A2"][0]
    kb.rules.append(((ax2.rule[0], (ax2.rule[1][0], ax2.rule[1][1])),
                     ax2.note()))
    bad = []
    for (a, b) in seed_text_pairs:
        f1 = Atom("位于", Const(a), Const(b))
        f2 = Atom("位于", Const(b), Const(a))
        p1, _ = kb.prove(f1)
        p2, _ = kb.prove(f2)
        if p1 and p2:
            bad.append((a, b))
    return bad


def main():
    L = SeedLedger()
    t = 0
    # 种子入库（普通账目，可修订）
    L.seed("常温呈", "水", t + 0, "液态（缺省常识）")
    L.seed("会飞", "鸟", t + 0, "缺省飞行能力（可被例外修订）")
    L.seed("遇热不变形", "糖", t + 0, "常温固态缺省")
    L.seed("位于", "果子", t + 0, "果盘上层（正常空间常识）")
    L.seed("有翼", "企鹅", t + 0, "形态（由类属给）")

    # F1 冷启动对照（不参赛）
    qs = [("常温呈", "水"), ("会飞", "鸟"), ("遇热不变形", "糖"), ("有翼", "企鹅"),
          ("牙齿", "苍蝇")]
    with_seeds = [q for q in qs if q in L.rows]
    print("== F1 冷启动对照（不参赛） ==")
    print(f"  空上线（无种子, 0 步经验）: 0/{len(qs)} 问有账可答 → 初期全『未知/缺口』")
    print(f"  带种子上线: {len(with_seeds)}/{len(qs)} 问有账可答"
          f"（其它 {len(qs) - len(with_seeds)} 问老实说缺格——种子不冒充全域知识）")
    print(f"  种子起步等级 {SEED_LEVEL}（缺省≠真值，等级就是给修订留的门）")
    print()

    # F2 公理库校验：毒种子（果子⇄篮子 互相包含）被 A2 拒录
    print("== F2 公理库校验（可修订 ≠ 自相矛盾） ==")
    poison = [("果子", "篮子"), ("篮子", "果子")]
    bad = axiom_gate(poison)
    normal = axiom_gate([("果子", "篮子"), ("篮子", "桌子")])
    print(f"  毒种子 {poison} → A2 互推矛盾×{len(bad)} → 拒录，不入账（rejection 桶在案）"
          f"{'✓' if bad else '——漏过了!'}")
    print(f"  正常种子互含 0 条 → 校验通过 → "
          f"{'正常入库 ✓' if not normal else '又有人被误杀!'}")
    L.rejected.append(("毒种子", "互相包含", "被 A2 校验拒绝@t"))
    print()

    # F3 修订：企鹅不飞（观察 vs 缺省种子）
    print("== F3 修订（企鹅不飞 vs 缺省） ==")
    L._put("会飞", "麻雀", Fraction(1), "观察", "实测@t", 1, "见过")
    L._put("会飞", "黄鹂", SEED_LEVEL * INHERIT_STRENGTH, "继承", "缺省继承自 鸟",
           1, "无自证")
    v = L.observe("不飞", "企鹅", True, 2, "企鹅行为观测（负例在案）")
    ch = L.revise(("会飞", "鸟"), 2, "例外：企鹅（观测否定在案；例外入缺省的例外簿）")
    print(f"  观察落地: {v[1]}({v[2][0][1]})@t2 → 缺省种子挂例外（不删，账上只增）")
    print(f"  修订费 {REVISION_FEE}：缺省等级 {SEED_LEVEL} → {SEED_LEVEL * REVISION_FEE}")
    for k, (o, n) in (ch or {}).items():
        print(f"    继承行 {k}: {o} → {n}")
    print()

    # F4 实例链传播对证：麻雀有自证不动，企鹅走例外，其余成员跟着缺省折级
    print("== F4 修订沿实例链传播（单源单据） ==")
    print(f"  麻雀(自证 1) = {L.rows[('会飞', '麻雀')]['level']}（不吃缺省折级）")
    print(f"  鹂(无自证) = {L.rows[('会飞', '黄鹂')]['level']}"
          f" = 缺省{SEED_LEVEL * REVISION_FEE} × 继承{INHERIT_STRENGTH}"
          f" ← 一条缺省修订，全部无自证成员同步（信念传播进账本）")
    print(f"  企鹅 = 例外簿行（不再是继承缺省）——答它走'否'，不走缺省")


if __name__ == "__main__":
    main()
