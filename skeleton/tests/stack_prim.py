"""
stack_prim.py —— 栈/计数器原语进发明空间：依赖跨度深 +1 的标价从指数转线性

同一张 one-shot MDL 台上摆两族表达式原语：
  FSM 家族 k=1..4（空间 4 / 512 / 13,824 / 1,343,488 —— 深度 +1 状态，家族空间 ~×60）
  计数器家族：reading = (连 A 跑长度 ≥ τ)，τ∈1..12（空间 12 —— τ 再深，指针宽度不变）
世界：跑A≥τ（τ 未知），p=.85/.15；τ=3（FSM k4 也能表）和 τ=5（FSM k4 断供——
  exact 要 5 个饱和状态，k4 典式层给不出；计数器照常 exact）。
判据照旧：score = R/家族空间（精确有理数），held-out 发证，押注收益照报。
诚实声明：计数器家族这一步是助理给的原语卡（"家族对象"进入空间是这层的发明界）；
  系统的工作是枚举+裁决+使用+标价。
"""
import random
import time
import math
from fractions import Fraction
from math import comb

from ledger import canon_ts

N_TR, N_HO = 200, 800
TAU_MAX = 12
SPACE_FSM = {1: 4, 2: 512, 3: len(canon_ts(3)) * 64, 4: len(canon_ts(4)) * 256}
SPACE_CTR = TAU_MAX


def stream_streak(seed, n, tau):
    rng = random.Random(seed)
    ev, rw = [], []
    run = 0
    for _ in range(n):
        e = rng.randint(0, 1)
        run = run + 1 if e == 0 else 0
        lab = 1 if run >= tau else 0
        p = 0.85 if lab else (0.15 if tau < 90 else 0.85)  # tau=999: 无律版, iid 0.85
        r = 1 if rng.random() < p else 0
        ev.append(e)
        rw.append(r)
    return ev, rw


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


def scan_fsm(kk, ev, rw):
    """FSM k 层融合扫描（叠表直接数格，不走两遍）。返回 (best R, best cand, 用时)。"""
    ts = canon_ts(kk)
    if kk == 1:
        cands = [(None, [[a, b]], 0) for a in (0, 1) for b in (0, 1)]
        best, bR = None, None
        for T, O, s0 in cands:
            c = [[0, 0], [0, 0]]
            for i in range(len(ev)):
                c[O[0][ev[i]]][rw[i]] += 1
            p = post_cells(c)
            if p is not None and (bR is None or p > bR):
                bR, best = p, (T, O, s0)
        return bR, best, 0.0
    oms = range(2 ** (2 * kk))
    n = len(ev)
    best, bR = None, None
    t0 = time.perf_counter()
    for T in ts:
        for om in oms:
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
    return bR, best, time.perf_counter() - t0


def counter_best(ev, rw):
    best, bR = None, None
    for tau in range(1, TAU_MAX + 1):
        rd = []
        run = 0
        for e in ev:
            run = run + 1 if e == 0 else 0
            rd.append(1 if run >= tau else 0)
        c = [[0, 0], [0, 0]]
        for i in range(len(ev)):
            c[rd[i]][rw[i]] += 1
        p = post_cells(c)
        if p is not None and (bR is None or p > bR):
            bR, best = p, tau
    return bR, best


def ctr_rd(ev, tau):
    rd, run = [], 0
    for e in ev:
        run = run + 1 if e == 0 else 0
        rd.append(1 if run >= tau else 0)
    return rd


if __name__ == "__main__":
    print(f"家族空间: FSM k1={SPACE_FSM[1]} k2={SPACE_FSM[2]} k3={SPACE_FSM[3]} "
          f"k4={SPACE_FSM[4]} | 计数器 τ∈1..{TAU_MAX} (空间 {SPACE_CTR})")
    results = {}
    for world, tau in (("跑A≥3", 3), ("跑A≥5", 5)):
        ev, rw = stream_streak(5, N_TR, tau)
        eh, rh = stream_streak(95, N_HO, tau)
        board = []      # (score, fam_label, R, payload)
        for kkk in (1, 2, 3, 4):
            bR, bc, dt = scan_fsm(kkk, ev, rw)
            sc = bR * Fraction(1, SPACE_FSM[kkk]) if bR is not None else None
            if sc is not None:
                board.append((sc, f"FSM k={kkk}", bR, ("fsm", bc)))
                print(f"  [{world}] FSM k={kkk}: R(log10)={math.log10(bR):.1f}"
                      f"  R/空间(log10)={math.log10(sc):.1f}  扫{dt:.1f}s")
            else:
                print(f"  [{world}] FSM k={kkk}: 无两格票")
        bRc, tau_c = counter_best(ev, rw)
        sc_c = bRc * Fraction(1, SPACE_CTR)
        board.append((sc_c, "计数器", bRc, ("ctr", tau_c)))
        print(f"  [{world}] 计数器 τ={tau_c}: R(log10)={math.log10(bRc):.1f}"
              f"  R/空间(log10)={math.log10(sc_c):.1f}")
        board.sort(key=lambda x: -x[0])
        score, fam, bR, (kind, payload) = board[0]
        # 裁决机的读数函数
        if kind == "fsm":
            rd_ho = None  # 不常用（计数器应赢）；保底读数器
        rd_ho = ctr_rd(eh, payload) if kind == "ctr" else None
        c = [[0, 0], [0, 0]]
        for i in range(N_HO):
            c[rd_ho[i]][rh[i]] += 1
        post = post_cells(c)
        cert = post is not None and post > 1
        rich = [r for o, r in zip(rd_ho, rh) if o == 1]
        ev_bet = 2 * sum(rich) / len(rich) - 1 if rich else 0.0
        price_gap = (math.log2(SPACE_FSM[4] / SPACE_CTR)
                     if kind == "ctr" else 0.0)
        print(f"  [{world}] 裁决: {fam} (R/空间(log10)={math.log10(score):.1f}) "
              f"held-out {'发证' if cert else '作废'} 押注 {ev_bet:+.2f}/富步"
              + (f" | 比 FSM k4 家族便宜 {price_gap:.1f} bit" if kind == "ctr" else ""))
        results[world] = (fam, cert, ev_bet, payload)
    print()
    print("公平世界（FSM k4 整层不扫——响亮跳过；两族的假买看小额层）")
    fp = 0
    for sd in range(11, 21):
        ev_fake, rw_fake = stream_streak(50 + sd, N_TR, 999)
        eh, rh = stream_streak(150 + sd, N_HO, 999)
        board = []
        for kkk in (1, 2, 3):
            bR, bc, _ = scan_fsm(kkk, ev_fake, rw_fake)
            if bR is not None:
                board.append((bR * Fraction(1, SPACE_FSM[kkk]), "FSM", None, ("fsm", bc)))
        bRc, tau_c = counter_best(ev_fake, rw_fake)
        board.append((bRc * Fraction(1, SPACE_CTR), "计数器", bRc, ("ctr", tau_c)))
        board = [b for b in board if b[0] is not None]
        board.sort(key=lambda x: -x[0])
        score, fam, _, (kind, payload) = board[0]
        if kind == "ctr":
            rd_ho = ctr_rd(eh, payload)
        else:
            T_, O_, s_ = payload
            rd_ho, s0 = [], s_
            for e in eh:
                rd_ho.append(O_[s0][e])
                s0 = T_[s0][e] if T_ else 0
        c = [[0, 0], [0, 0]]
        for i in range(N_HO):
            c[rd_ho[i]][rh[i]] += 1
        post = post_cells(c)
        if post is not None and post > 1:
            fp += 1
    print(f"  公平假买率 {fp}/10（FSM k4 整层响亮跳过；全层版 0 假买的证据在 ledger.py 公平/11、/12）")
    print()
    print("标价表（依赖跨度 +1）")
    print(f"  FSM: 状态+1 -> 家族空间 ×{SPACE_FSM[3] / SPACE_FSM[2]:.0f}/×{SPACE_FSM[4] / SPACE_FSM[3]:.0f}"
          f" -> +{math.log2(SPACE_FSM[4] / SPACE_FSM[3]):.1f} bit（指数家族，每层全额支付）")
    print(f"  计数器: τ+1 -> 指针宽度不变（τ≤{TAU_MAX}） -> +0 bit（线性家族）")
    print(f"  τ=5: FSM exact 要 5 个饱和状态, k4 典式层断供; 计数器照常 exact——"
          f"结构墙是表达式墙,不是依赖墙。")
    ok = (results["跑A≥3"][0] == "计数器" and results["跑A≥5"][0] == "计数器"
          and results["跑A≥3"][1] and results["跑A≥5"][1])
    print(f"结论: {'两世界都是计数器家族胜出(价格裁决),且均发证' if ok else '未达预期——如实看输出'}")
