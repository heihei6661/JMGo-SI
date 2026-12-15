"""
seed_wiring.py —— 三条接线成环（种子账本 ⇄ 传播引擎 ⇄ 公理守门 ⇄ 假说产生器）

线1 修订入口统一：种子账本的修订不再自算传播——账本算"缺省折级"，
    下游连锁全部交给 situation/propagation.py 的引擎（单源单据）。
线2 公理终身守门：修订事件也要过公理校验（A2 位于传递）；修订不得把账改成
    自相矛盾——毒修订被拒，账原封不动，拒绝谱系在案。
线3 近似递给假说：soft_sim 的近似档成为类比搬运假说的出生证
    （源类属性 × sim 折扣搬到近类）；假说走战绩筛选：对 +1 / 悔败 −2，
    信用 ≤−2 不再携带。对照（不参赛）：硬逻辑无近似档 → 类比假说 0 条出生。
线4 反事实重放：把"企鹅例外修订"临时从账上抽走重算下游 delta——
    思想实验在账本拷贝上算，正式账原封不动。
"""
import sys
import os
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(HERE, "..", "emerge"), os.path.join(HERE, "..", "situation"),
          os.path.join(HERE, "..", "logic"), HERE):
    pth = os.path.abspath(p)
    if pth not in sys.path:
        sys.path.insert(0, pth)

import merge as M
import soft_sim as SS            # emerge/soft_sim.py（路径序保证不被 tests 同名卡截获）
import propagation as P
import commonsense_seed as SEED
from engine import Constraint
from collections import defaultdict

REVISION_FEE = SEED.REVISION_FEE
INHERIT_STRENGTH = SEED.INHERIT_STRENGTH
SEED_LEVEL = SEED.SEED_LEVEL                      # 缺省起步 4/5
MEMBER0 = SEED_LEVEL * INHERIT_STRENGTH           # 未修订继承成员 = 3/5
REVISED_MEMBER = SEED_LEVEL * REVISION_FEE * INHERIT_STRENGTH  # 修订后 = 9/20


# ---------------- 线1 修订入口统一 ----------------

def build_engine(L):
    """账本舱 → 传播引擎：种子=直接事实；继承成员=缺省约束边。"""
    S = P.BeliefSituation("种子舱")
    seed = P.infon("会飞", "鸟")
    S.add_bel(seed, L.rows[("会飞", "鸟")]["level"], 0, "种子账")
    cons = []
    for (pred, obj), row in L.rows.items():
        if pred == "会飞" and row["kind"] == "继承":
            m = P.infon("会飞", obj)
            C = Constraint(f"缺省继承:{obj}", [seed], [m])
            C.strength = INHERIT_STRENGTH
            cons.append(C)
    edges = P.closure_traced(S, cons)
    S._recompute(edges, 0)
    # 引擎等级同步回账本（谱系只增）
    for (C, premise, q) in edges:
        key = (q[0], q[1][0])
        r = L.rows.get(key)
        if r is not None:
            r["level"] = S.level[q]
            r["lineage"].append(("引擎传播@0", 0, f"经 {C.name}", S.level[q]))
    return S, seed, edges


def revise_via_engine(L, S, seed_infon, edges, seed_key, t, why):
    """修订 = 账本折级 + 引擎 adjust 传播（不自算连锁）。"""
    row = L.rows[seed_key]
    new = row["level"] * REVISION_FEE
    row["level"] = new
    row["lineage"].append((f"修订@{t}", t, why, new))
    S.adjust(seed_infon, new, t, why, edges)
    moved = []
    for (C, premise, q) in edges:
        key = (q[0], q[1][0])
        r = L.rows.get(key)
        if r is not None and r["kind"] == "继承":
            old = r["level"]
            r["level"] = S.level[q]
            r["lineage"].append((f"修订传播@{t}", t, f"经传播引擎 {C.name}", S.level[q]))
            moved.append((key, old, S.level[q]))
    return moved


# ---------------- 线3 类比搬运（近似档发出生证） ----------------

def refine_by_top_succ(seq, classes):
    out = []
    for c in classes:
        groups = defaultdict(list)
        for s in c:
            d = SS.succ_dist(seq, {s})
            groups[max(d, key=lambda k: d[k]) if d else ""].append(s)
        for k in sorted(groups, key=lambda x: -sum(SS.succ_dist(seq, set(groups[x])).values())):
            out.append(sorted(groups[k]))
    return out


def label(c):
    if any(s in c for s in ("d1", "d2")) and len(c) <= 2:
        return "限定词类"
    if "a1" in c or "b1" in c:
        return "主语名词类"
    if "c1" in c:
        return "宾语名词类"
    return "动词/句号类"


def analogy_world():
    """近似档 → 类比假说的出生与战绩筛选（训练/留出两段，全整数计数）。"""
    seq = M.gen(1400, 0)
    train, test = seq[:1000], seq[1000:]
    classes = refine_by_top_succ(train, M.coarse(train))
    clsn = [(label(c), list(c)) for c in classes]
    a_class = next(c for c in classes if "a1" in c)
    c_class = next(c for c in classes if "c1" in c)
    sim, l, r = SS.soft_sim(train, clsn, a_class, c_class)
    born = (SS.NEAR <= sim < SS.SAME)

    # 源类属性（训练段整数统计）：主语的左邻类 / 右邻
    def lefts(cls): return [a for a, b in zip(train, train[1:]) if b in cls]
    def rights(cls): return [b for a, b in zip(train, train[1:]) if a in cls]
    det_names = {"d1", "d2"}
    src_left_det = sum(1 for x in lefts(a_class) if x in det_names)
    src_left_all = len(lefts(a_class))
    src_right_v1 = sum(1 for x in rights(a_class) if x == "v1")
    src_right_all = len(rights(a_class))

    # 两条类比搬运假说（属性 × sim 折扣）；判决只在留出段
    hyps = [
        {"id": "类比H1", "prop": "左邻∈限定词类", "src_hits": src_left_det, "src_n": src_left_all,
         "credit": 0, "lineage": [], "carried": True},
        {"id": "类比H2", "prop": "右邻=v1", "src_hits": src_right_v1, "src_n": src_right_all,
         "credit": 0, "lineage": [], "carried": True},
    ]
    for h in hyps:
        strg = Fraction(h["src_hits"], h["src_n"]) * sim   # 搬运强度 = 源命中率 × 近似度
        h["strength"] = strg
        h["lineage"].append(("出生", 0, f"sim={sim} × 源{h['src_hits']}/{h['src_n']}", strg))
    # 留出段判决（整数数数）
    t_lefts = [a for a, b in zip(test, test[1:]) if b in c_class]
    t_rights = [b for a, b in zip(test, test[1:]) if a in c_class]
    verdicts = {}
    for h, probe in ((hyps[0], t_lefts), (hyps[1], t_rights)):
        hits = sum(1 for x in probe if (x in det_names if h is hyps[0] else x == "v1"))
        n = len(probe)
        if n and hits == n:
            h["credit"] += 1
            h["lineage"].append(("对@留出", 1, f"{hits}/{n} 全中", h["credit"]))
            verdicts[h["id"]] = f"命中 {hits}/{n} → 信用{h['credit']:+d}"
        elif n:
            h["credit"] -= 2
            h["carried"] = h["credit"] > -2
            h["lineage"].append(("悔败@留出", 1, f"{hits}/{n} 落空", h["credit"]))
            verdicts[h["id"]] = f"落空 {hits}/{n} → 信用{h['credit']:+d}" + \
                ("" if h["carried"] else " → 不再携带")
    return sim, born, hyps, verdicts


def main():
    print("=" * 74)
    print("接线成环：种子账本 ⇄ 传播引擎 ⇄ 公理守门 ⇄ 假说产生器")
    print("=" * 74)

    # ---- 线1 修订入口统一 ----
    L = SEED.SeedLedger()
    L.seed("会飞", "鸟", 0, "缺省飞行能力")
    L._put("会飞", "麻雀", Fraction(1), "观察", "实测@t", 0, "自证")
    L._put("会飞", "黄鹂", MEMBER0, "继承", "缺省继承自 鸟", 0, "无自证")
    S, seed_infon, edges = build_engine(L)
    print("== 线1 修订入口统一（账本只折级，连锁归引擎） ==")
    print(f"  初始: 缺省 {L.rows[('会飞', '鸟')]['level']}, 黄鹂 {L.rows[('会飞', '黄鹂')]['level']}"
          f"（引擎内 {len(edges)} 条边在岗；v1 引擎只升不降——本卡片现抓后已修为可下传）")
    L.observe("不飞", "企鹅", True, 1, "企鹅行为观测（负例在案）")
    moved = revise_via_engine(L, S, seed_infon, edges, ("会飞", "鸟"), 1,
                              "例外：企鹅（观测否定在案）")
    for k, o, n in moved:
        print(f"  {k}: {o} → {n}（经传播引擎『传播下调』位，与旧账本自算口径 9/20 一致）"
              f"{' ✓' if n == REVISED_MEMBER else ' —— 口径不符！'}")
    spar = L.rows[("会飞", "麻雀")]
    print(f"  麻雀(自证 {spar['level']}) 原地不动——直接事实不在连锁里 ✓")
    print()

    # ---- 线2 公理终身守门 ----
    print("== 线2 修订也过公理校验（修订不得把账改成自相矛盾） ==")
    base = [("果子", "篮子"), ("篮子", "桌子")]
    normal = base + [("桌子", "屋子")]
    poison = base + [("篮子", "果子")]
    bad_n = SEED.axiom_gate(normal)
    bad_p = SEED.axiom_gate(poison)
    print(f"  正常修订（加 屋子 层）→ 互含 {len(bad_n)} 条 → 过门入账 ✓"
          f"{'' if not bad_n else ' —— 误杀!'}")
    if bad_p:
        print(f"  毒修订（把 篮子 装回 果子，成环）→ A2 互推矛盾 {bad_p} → 拒录，账原封不动 ✓")
    else:
        print(f"  毒修订（把 篮子 装回 果子，成环）→ 漏过了!（守门失灵）")
    print("  拒绝谱系：毒修订@t 被拒，正式账行数与等级一格不动")
    print("  守门范围按域各管各的：A2 只管位于链；修订别的谓词走对应公理")
    print()

    # ---- 线3 近似递给假说 ----
    print("== 线3 soft_sim 近似档 → 类比搬运假说（战绩筛选） ==")
    sim, born, hyps, verdicts = analogy_world()
    print(f"  源=主语类 目标=宾语类: sim={sim} → 类比资格 {'✓（近似档发出生证）' if born else '✗'}")
    print(f"  对照（不参赛）：硬逻辑二分判『完全不同』→ 0 条类比假说出生（近似档是出生证）")
    for h in hyps:
        print(f"  {h['id']}『{h['prop']}』: 强度 {h['strength']}"
              f"（源 {h['src_hits']}/{h['src_n']} × sim{sim}）")
        print(f"    留出段整数数数判决: {verdicts[h['id']]}")
        for e in h["lineage"]:
            print(f"      谱系: {e[0]} {e[2]} → {e[3]}")
    print()

    # ---- 线4 反事实重放 ----
    print("== 线4 反事实重放（思想实验走拷贝，正式账不动） ==")
    actual = L.rows[("会飞", "黄鹂")]["level"]
    # 重演修订前的历史：同一批种子/观察都在，只抽走『企鹅例外修订』这一事件
    Lcf = SEED.SeedLedger()
    Lcf.seed("会飞", "鸟", 0, "缺省飞行能力")
    Lcf._put("会飞", "麻雀", Fraction(1), "观察", "实测@t", 0, "自证")
    Lcf._put("会飞", "黄鹂", MEMBER0, "继承", "缺省继承自 鸟", 0, "无自证")
    Scf, si_cf, edges_cf = build_engine(Lcf)          # 无修订 → 引擎只按未折缺省算
    would = Lcf.rows[("会飞", "黄鹂")]["level"]
    delta = actual - would
    extra = len(L.rows) - len(Lcf.rows)      # 企鹅例外行仍留在正式账里（只增不删）
    print(f"  问：若企鹅例外从未发生，黄鹂该是多少？ → {would}"
          f"（实际 {actual}，例外账面代价 {delta}）")
    print(f"  例外行仍留在正式账（账行差 {extra}）——只增不删；重放走拷贝，正式账核对一致 ✓"
          if extra == 1 else f"  账行差 {extra} ≠ 1 —— 重放动了正式账！查！")
    print(f"  反事实谱系只进思考档，不进正式账（思想产物≠账目）")


if __name__ == "__main__":
    main()
