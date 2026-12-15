"""
mind_assembly.py —— 系统级总装：信念账本 ⊕ selfmodel 五态 ⊕ 公理库 问-答全链

接的不是刺激版假件，是套件里的真件：
  belief_ledger   （情景/语义账本、差异化遗忘、重验付费、好奇接账）
  think/selfmodel （五态自我模型：OK/AMBIGUOUS/CONTRADICTION/STALE/GAP）
  常识公理面（A3 属性沿类继承——从账本情景层现学，不预置白条）

总装合同：
  ① 观察 → 账本情景层 + 自我模型 observed
  ② consolidation 出冠军 → 自我模型 rules[prop]=[冠军]（换主即替代）
  ③ 冠军撞反例 ×3 → 自我模型 CONTRADICTION（换主后解除）
  ④ 重验降级 → 发言权摘除 → 相关原子 selfmodel STALE（路由=先重验，不猜）
  ⑤ GAP → 交给好奇（封角自主撞角→异议→重选举，账本闭环）
  ⑥ 问-答双路对证：账本冠军（经验）⇄ 公理库（常识继承）——同向才合发，
     单向只报『可能』，分歧如实分开报（两条谱系都在案）
"""
import random
import sys
import os

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (".", os.path.join(HERE, "..", "think"), os.path.join(HERE, "..", "logic")):
    pth = os.path.abspath(p)
    if pth not in sys.path:
        sys.path.insert(0, pth)

import belief_ledger as BL
import selfmodel as SELF
import commonsense as CS
from fol import Atom, Const, Not, Imp, pp as fpp

EMAP = {e[0]: e for e in BL.ENTITIES}
ROMES = {"OK": "按语义冠军答", "AMBIGUOUS": "先问清再答",
         "CONTRADICTION": "停——重验/换主之前不答",
         "STALE": "先重验，付得起再答", "GAP": "交给好奇（缺口在案）"}


def refresh(P, sm, pp):
    ch = P.champ.get(pp)
    if ch is not None:
        sm.rules[pp] = [ch.id]
    else:
        sm.rules.pop(pp, None)


def reconcile(P, sm, pp):
    """换主后：被新冠军解释的矛盾解除；无人接班时矛盾继续挂账（期末可停答）。"""
    if P.champ.get(pp) is None:
        return
    for (ent, pr) in list(sm.contradictions):
        if pr == pp:
            sm.contradictions.discard((ent, pr))


def learn_from_ledger(P, t):
    """从账本情景层（≤t, 未指针化）现学类级规则，喂给公理 A3。"""
    live = [x for x in P.episodic if x[4] != "ptr" and x[0] <= t]
    out = []
    for kind, pos_idx in (("形状", 2), ("材料", 1)):
        vals = []
        for e in BL.ENTITIES:
            if e[pos_idx] not in vals:
                vals.append(e[pos_idx])
        for v in vals:
            got = [x for x in live if x[1][pos_idx] == v]
            if len(got) < 3:
                continue
            for pr in BL.PROPS:
                xs = [x for x in got if x[2] == pr]
                if len(xs) >= 3 and all(x[3] for x in xs):
                    out.append((pr, f"{kind}:{v}"))
    return out


def axiom_path_for(learned, negs, ent_name, pr):
    """公理路作答——完全凭快照（当时学到的类规则 + 当时在案的显式否定），不许事后翻账。"""
    e = EMAP[ent_name]
    kb = CS.fol.KB()
    for axx in CS.make_axiom_candidates():
        if axx.id == "A3":
            for (pp_, cls) in learned:
                kb.add(Imp(Atom("属于", CS.Var("x"), Const(cls)), Atom(pp_, CS.Var("x"))),
                       f"公理A3[{axx.name}] 从账本情景层现学 经{cls}")
    for cls in (f"形状:{e[2]}", f"材料:{e[1]}"):
        kb.add(Atom("属于", Const(ent_name), Const(cls)), "类属")
    if (ent_name, pr) in negs:
        kb.add(Not(Atom(pr, Const(ent_name))), "封角/指控观测否定在案")
    f = Atom(pr, Const(ent_name))
    pos, tr = kb.prove(f)
    neg, ntr = kb.prove_neg(f)
    if pos:
        return "真", f"证明链: {'；'.join(tr[:2])}"
    if neg:
        return "否", "显式否定在案"
    return "证不出", "无知——不猜"


def dual_answer(P, champ_snap, learn_snap, neg_snap, t, ent_name, pr):
    truth = BL.oracle(EMAP[ent_name], pr, 2)
    ch = champ_snap.get(t, {}).get(pr)
    led = (f"账本冠军 {ch[0]} 预测 {'True' if ent_name in ch[1] else 'False'}"
           if ch else "账本无冠军（不发言）")
    av, ad = axiom_path_for(learn_snap.get(t, []), neg_snap.get(t, set()),
                            ent_name, pr)
    print(f"  t{t} 问 {ent_name}·{pr}  实际: {truth}")
    print(f"    账本路: {led}")
    print(f"    公理路: {av}（{ad}）")
    ax_claim = {"真": True, "否": False}.get(av)
    led_claim = (ent_name in ch[1]) if ch else None
    if ax_claim is not None and led_claim is not None and ax_claim == led_claim:
        say = "『真』" if ax_claim else "『否』"
        print(f"    终裁: 双路同向 → 合发{say}（账本谱系 + 公理谱系都在案）")
    elif ax_claim is not None and led_claim is not None and ax_claim != led_claim:
        print(f"    终裁: 双路分歧 → 如实分开报（账本级『{('真' if led_claim else '否')}』 "
              f"vs 公理级『{('真' if ax_claim else '否')}』），分歧在案触发核查")
    elif ax_claim is not None and led_claim is None:
        print(f"    终裁: 单路（公理撑场）→ 报{('『真』' if ax_claim else '『否』')}"
              f"但标『公理级』——账本未补证")
    elif ax_claim is None and led_claim is not None:
        print(f"    终裁: 单路（账本撑场）→ 经验级{'真' if led_claim else '否'}判定在案，"
              f"公理未覆盖")
    else:
        print("    终裁: 双路都无主张 → 无知，不猜")


def main():
    random.seed(7)
    rng = random.Random(7)
    P = BL.Ledger()
    sm = SELF.SelfModel()
    born = {}
    status_snap, champ_snap = {}, {}
    learn_snap, neg_snap = {}, {}

    for t in range(1, BL.T_END + 1):
        if 180 <= t <= 191:                    # 好奇撞角（含异议→重选举闭环）
            k = (t - 180) // 4
            ent, pp_name = BL.CORNERS[k]
            truth = BL.oracle(ent, pp_name, 2)
            P.record(t, ent, pp_name, truth)
            sm.add_observation(ent[0], pp_name, truth)
            if (t - 180) % 4 == 3:
                outs4 = [x[3] for x in P.episodic[-4:]]
                rules = [r for r in P.semantic.get(pp_name, []) if r.active]
                good = [r for r in rules
                        if all(r.predicts(ent) == o for o in outs4)]
                if good:
                    good[0].lineage.append(
                        ("好奇确证" + ("(反)" if not outs4[0] else ""), t,
                         f"封角4连中{outs4}"))
                    P.curio.append((f"{ent[0]}×{pp_name}", "确证",
                                    f"→{good[0].id} 谱系+1"))
                else:
                    old_ch = P.champ.get(pp_name)
                    r_new = P.consolidate(pp_name, t)
                    if r_new is not None:
                        born[r_new.tag()] = t
                    P.elect(pp_name, t)
                    refresh(P, sm, pp_name)
                    reconcile(P, sm, pp_name)
                    ch = P.champ.get(pp_name)
                    if ch is not None and ch is not old_ch:
                        ch.lineage.append(("好奇改选", t, f"异议触发(封角{outs4})"))
                        P.curio.append((f"{ent[0]}×{pp_name}", "异议→重选举",
                                        f"→{ch.id} 接管（类别扩到含封角）"))
                    else:
                        if ch is not None:
                            ch.lineage.append(("好奇异议", t,
                                               f"封角与冠军预测冲突{outs4}(选举未换主)"))
                        P.curio.append((f"{ent[0]}×{pp_name}", "异议",
                                        "→冠军预测被反驳，异议挂账"))
            if t in (187,):                        # 时点封存（角块步不走常规快照段）
                champ_snap[t] = {pr: (c.id, list(c.cls)) for pr, c in P.champ.items()
                                 if c is not None and c.active}
                learn_snap[t] = learn_from_ledger(P, t)
                neg_snap[t] = {(x[1][0], x[2]) for x in P.episodic
                               if not x[3] and x[4] != "ptr" and x[0] <= t}
            continue
        e, p, ver = BL.sample(t, rng)
        truth = BL.oracle(e, p, ver)
        if ver >= 3 and rng.random() > BL.P_V3:
            truth = not truth
        P.record(t, e, p, truth)
        sm.add_observation(e[0], p, truth)
        idx = len(P.episodic) - 1
        r = P.champ.get(p)
        if r is not None:
            P.check_rule(r, t, e, truth, idx)
            if len(P.anomaly.get(r.id, [])) >= 3:
                sm.add_contradiction(e[0], p)
        if t % BL.CONSOL_EVERY == 0:
            for pp_name in BL.PROPS:
                r = P.consolidate(pp_name, t)
                if r is not None:
                    born[r.tag()] = t
                    P.elect(pp_name, t)
                    refresh(P, sm, pp_name)
                    reconcile(P, sm, pp_name)
        P.compact(t)
        # 中途快照（探针问的是当时的世界，不是期末残局）
        if t in (100, 168, 300):
            health = {}
            for pr in BL.PROPS:
                ch = P.champ.get(pr)
                if ch is not None and ch.active:
                    health[pr] = (ch.id, len(P.anomaly.get(ch.id, [])),
                                  any(k == "待重验指控" for k, _, _ in ch.lineage))
            status_snap[t] = {"status": [(ent, pr, sm.status(ent, pr)) for (ent, pr) in
                                         [("金属球", "会滚"), ("金属球", "导电"), ("金属球", "能叠"),
                                          ("石墨球", "导电"), ("石墨球", "会滚"), ("石头球", "会滚")]],
                              "contradictions": sorted(sm.contradictions),
                              "health": health}
        if t in (175, 193, 200):
            champ_snap[t] = {pr: (c.id, list(c.cls)) for pr, c in P.champ.items()
                             if c is not None and c.active}
            learn_snap[t] = learn_from_ledger(P, t)
            neg_snap[t] = {(x[1][0], x[2]) for x in P.episodic
                           if not x[3] and x[4] != "ptr" and x[0] <= t}
        if t == BL.T_V2 + 40:
            P.elect("导电", t)
            refresh(P, sm, "导电")
            reconcile(P, sm, "导电")
        if t in (BL.T_V3 + 45, 295):
            BL.reverify(P, t)
            for pp_name in BL.PROPS:
                P.elect(pp_name, t)
                refresh(P, sm, pp_name)
                if P.champ.get(pp_name) is None:      # 降级 → 相关原子 STALE
                    for sem in P.semantic.get(pp_name, []):
                        if not sem.active:
                            for atom in sem.cls:
                                sm.mark_stale(atom)
                else:
                    for atom in P.champ[pp_name].cls:
                        sm.stale.discard(atom)
                reconcile(P, sm, pp_name)

    # ---------------- 探针 ----------------
    n_rules = sum(len(v) for v in P.semantic.values())
    print("== A1 绑定体检 ==")
    print(f"  账本: 语义规则 {n_rules} 条 / 出生 {len(born)} 次 / 情景记账 {len(P.episodic)} 条")
    print(f"  自我模型: rules={'无（期末全降级）' if not sm.rules else {k: list(v) for k, v in sm.rules.items()}}")
    print(f"  矛盾在案 {len(sm.contradictions)} 处: {sorted(sm.contradictions)}")
    print(f"  stale 在案 {len(sm.stale)} 原子: {sorted(sm.stale)}")
    print(f"  观测缓存 {len(sm.observed)} 实体")
    print()

    print("== A2 五态路由（状态随账本演化，非静置） ==")
    for tt in (100, 168, 300):
        snap = status_snap[tt]
        for (ent, pr, st) in snap["status"]:
            print(f"  t{tt} {ent}·{pr}: {st:<14} → {ROMES.get(st, '?')}")
        if snap["contradictions"]:
            print(f"  t{tt} 矛盾在案: {snap['contradictions']} → 相关问题停答，换主后解除")
        for pr, (cid, n, pend) in sorted(snap["health"].items()):
            tag = f"指控×{pend}" if pend else (f"反例累计{n}" if n else "健康")
            print(f"  t{tt} 冠军健康度 {pr}: {cid} → {tag}")
        print()

    print("== A3 全链问-答（账本路 ⇄ 公理路 对证） ==")
    print("  （t187: 公理证不出——活的负例（木头球不导电）已把 形状:球 泛化拦下，")
    print("    账本经验先行；t193: 好奇一问补证后双路同向。陶瓷球×导电的判定全程")
    print("    只来自好奇主动撞角（采样封角从来不给），好奇账满篇在案。）")
    for (tq, ent, pr) in [(175, "金属球", "能叠"), (187, "陶瓷球", "导电"),
                          (193, "陶瓷球", "导电"), (200, "石墨球", "会滚"),
                          (200, "石墨球", "导电")]:
        dual_answer(P, champ_snap, learn_snap, neg_snap, tq, ent, pr)
    print()

    print("== A4 谱系问询（为什么信 / 谁击败过） ==")
    for rr in P.semantic.get("导电", []):
        lost = [x for x in rr.lineage if x[0] in ("落选让位", "重验未付", "待重验指控")]
        if lost:
            print(f"  导电 {rr.id}: " + "；".join(f"{k}@{tt}" for k, tt, _ in lost))
    chl = P.semantic.get("会滚", [])
    champ = P.champ.get("会滚") or (chl[-1] if chl else None)
    if champ is not None:
        n_ptr = sum(1 for k, _, _ in champ.lineage if k == "支撑指针化")
        note = ("期末无冠军（重验未付）；留档里最抗压的是 " if not P.champ.get("会滚")
                else "现行冠军 ")
        print(f"  为什么信'会滚'? {note}{champ.id}: " +
              "→".join(f"{k}@{tt}" for k, tt, _ in
                       sorted(champ.lineage, key=lambda z: z[1])[:4]) +
              f"；支撑指针化×{n_ptr}（指针化=旧账引用挂谱系，不存语料）")
    print()

    print("== A5 期末诚实审计（噪声期全员付不起 → 路由弃权=宁缺毋滥） ==")
    for ent, pr in [("金属球", "会滚"), ("石墨球", "导电"), ("金属球", "能叠")]:
        st = sm.status(ent, pr)
        print(f"  t300 {ent}·{pr}: {st} → {ROMES.get(st, '?')}")
    print(f"  好奇账: {[(c[0], c[1]) for c in P.curio]}")
    print(f"  期末冠军 {[p for p in BL.PROPS if P.champ.get(p)] or '无（全降级）'}；账不销，降规则留档")


if __name__ == "__main__":
    main()
