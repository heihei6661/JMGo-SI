"""
stats_deep.py —— 统计加固：深度自组织吻合率多种子（+Wilson 区间）+ 跨世界贬值分布

① ledger.py 的吻合 5/5 是单种子示意；这里给 d1×8、d2×8、公平×8（慢预算 20,000 候选，
   第4层只扫前缀）与 d3×3（全预算，第4层整层）共 27 种子的吻合率与区间。
② T3 型跨世界贬值 10 个目标种子：同一 2 状态读者，母世界 vs 滞后-2 世界
   的收益极性分布、发言费通过率（脆弱性频率）。
"""
import math
from fractions import Fraction
from math import comb

from ledger import stream_d, SPACE, canon_ts, SLOW_BUDGET, scan_level

N_TR, N_HO = 200, 400
FAST = 3_000_000


def post_cells(c):
    non = [v for v in (0, 1) if c[v][0] + c[v][1] > 0]
    if len(non) < 2:
        return None
    k0, n0 = c[0][1], c[0][0] + c[0][1]
    k1, n1 = c[1][1], c[1][0] + c[1][1]
    k, n = k0 + k1, n0 + n1
    split = (Fraction(1, 4) * Fraction(1, (n0 + 1) * comb(n0, k0)) *
             Fraction(1, (n1 + 1) * comb(n1, k1)))
    pooled = Fraction(1, 2) * Fraction(1, (n + 1) * comb(n, k))
    return split / pooled


def cellwalk(cand, ev, rw):
    """候选机读数+数格一遍（融合）。返回 c 或 None（k1 同构）。"""
    T, O, s0 = cand
    s = s0
    c = [[0, 0], [0, 0]]
    for i in range(len(ev)):
        o = O[s][ev[i]]
        s = T[s][ev[i]] if T is not None else 0
        c[o][rw[i]] += 1
    return c


def scan_fsm_f(kk, ev, rw, limit=None):
    """融合 FSM 扫描，返回 (best R, best cand)。kk=1 时无转移。"""
    n = len(ev)
    best, bR = None, None
    if kk == 1:
        for a in (0, 1):
            for b in (0, 1):
                p = post_cells(cellwalk((None, [[a, b]], 0), ev, rw))
                if p is not None and (bR is None or p > bR):
                    bR, best = p, (None, [[a, b]], 0)
        return bR, best
    ts = canon_ts(kk)
    space = len(ts) * (2 ** (2 * kk))
    top = min(space, limit) if limit else space
    cnt = 0
    for T in ts:
        for om in range(2 ** (2 * kk)):
            cnt += 1
            if cnt > top:
                return bR, best
            O = [[(om >> (2 * s + e)) & 1 for e in (0, 1)] for s in range(kk)]
            s = 0
            c00 = c01 = c10 = c11 = 0
            for i in range(n):
                e = ev[i]
                o = O[s][e]
                s = T[s][e]
                if o:
                    if rw[i]:
                        c11 += 1
                    else:
                        c10 += 1
                else:
                    if rw[i]:
                        c01 += 1
                    else:
                        c00 += 1
            p = post_cells([[c00, c01], [c10, c11]])
            if p is not None and (bR is None or p > bR):
                bR, best = p, (T, O, 0)
    return bR, best


def climb2(kind, seed, budget):
    """安静版爬层：返回 (自报层 k, 发证与否)。"""
    ev, rw, _ = stream_d(kind, seed, N_TR)
    evh, rwh, labh = stream_d(kind, 900 + seed, N_HO)
    cum = 0
    L = {}
    for k in (1, 2, 3, 4):
        sp = SPACE[k]
        if sp > budget - cum:
            afford = budget - cum
            if afford <= 0:
                break
            bR, bc = scan_fsm_f(k, ev, rw, afford)
            if bR is not None:
                L[k] = (bR, bc)
            break
        bR, bc = scan_fsm_f(k, ev, rw)
        cum += sp
        if bR is not None:
            L[k] = (bR, bc)
    win, wk, ws = None, None, None
    for k, (R, cand) in sorted(L.items()):
        sc = R * Fraction(1, SPACE[k])
        if ws is None or sc > ws:
            ws, win, wk = sc, (k, cand), k
    if win is None:
        return None, False
    kver, cand = win
    c = cellwalk(cand, evh, rwh)
    post = post_cells(c)
    return kver, post is not None and post > 1


def wilson(k, n):
    z = 1.96
    ph = k / n
    d = 1 + z * z / n
    c = (ph + z * z / (2 * n)) / d
    r = z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / d
    return c - r, c + r


if __name__ == "__main__":
    tot = 0
    Ntot = 0
    print("① 深度自组织吻合率（多种子；慢预算=第4层前缀扫描）")
    for kind, seeds, budget in (("d1", range(1, 9), SLOW_BUDGET),
                                ("d2", range(1, 9), SLOW_BUDGET),
                                ("公平", range(20, 28), SLOW_BUDGET),
                                ("d3", range(3, 6), FAST)):
        fits = certs = 0
        true_min = {"d1": 1, "d2": 2, "d3": 4, "公平": 1}[kind]
        for seed in seeds:
            k, cert = climb2(kind, seed, budget)
            fits += int(k == true_min)
            certs += int(bool(cert))
            if k != true_min:
                print(f"  [不符] {kind}/{seed}: 自报 {k}（真 {true_min}）")
        n = len(seeds)
        lo, hi = wilson(fits, n)
        tot += fits
        Ntot += n
        print(f"  {kind}: 吻合 {fits}/{n} (Wilson95% {lo:.0%}–{hi:.0%})"
              f"  发证 {certs}/{n}")
    lo, hi = wilson(tot, Ntot)
    print(f"  合计吻合 {tot}/{Ntot} (Wilson95% {lo:.0%}–{hi:.0%})")

    print()
    print("② 跨世界贬值 10 个目标种子（同一 2 状态读者）")
    ev, rw, _ = stream_d("d2", 3, N_TR)
    _, exact_d2, _, _ = scan_level(2, ev, rw)
    T, O, s0 = exact_d2
    evh_m, rwh_m, _ = stream_d("d2", 803, N_HO)
    evm = ev_t_list = None
    rd_m, s = [], s0
    for e in evh_m:
        rd_m.append(O[s][e])
        s = T[s][e]
    rich_m = [r for o, r in zip(rd_m, rwh_m) if o == 1]
    evM = 2 * sum(rich_m) / len(rich_m) - 1 if rich_m else 0.0
    drops, evts, claim_pass = [], [], 0
    claim_need = Fraction(SPACE[2], SPACE[1])
    for sd in range(901, 911):
        evh_t, rwh_t, _ = stream_d("d3", sd, N_HO)
        rd_t, s = [], s0
        for e in evh_t:
            rd_t.append(O[s][e])
            s = T[s][e]
        rich_t = [r for o, r in zip(rd_t, rwh_t) if o == 1]
        evT = 2 * sum(rich_t) / len(rich_t) - 1 if rich_t else 0.0
        drops.append(evM - evT)
        evts.append(evT)
        c = [[0, 0], [0, 0]]
        for i in range(len(rd_t)):
            c[rd_t[i]][rwh_t[i]] += 1
        post = post_cells(c)
        if post is not None and post > claim_need:
            claim_pass += 1
    print(f"  母世界收益 {evM:+.2f}/押；目标世界均值 "
          f"{sum(evts) / len(evts):+.2f}/押（范围 "
          f"{min(evts):+.2f}~{max(evts):+.2f}）")
    print(f"  贬值均值 {sum(drops) / len(drops):+.2f}/押（{len(drops)} 种子）")
    print(f"  发言费在目标世界通过 {claim_pass}/10 —— 部分读者证词的种子脆弱率 {claim_pass}/10")
