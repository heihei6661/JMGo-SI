"""
invent_states.py —— 状态上限 1→2→3：多步依赖的发明贵不贵

空间（完全枚举，同一套判据，统一成阶梯）：
  k=1：4 个无记忆统计量
  k=2：512 个两状态自动机（同 invent_stat.py）
  k=3：三状态自动机，s0=0、可达状态按首访顺序编号（去掉行为等价副本）、
       且三个状态全部可达（连 2 状态都不需要的机器归到下层，不重复计分）
判据（精确有理数，跨层可比）：二值读数把流分两半，
  各格 Beta(1,1)×2^(-2) vs 合并×2^(-1)，后验大者胜；held-out 再胜才发证。
  层间严格 > 才换层；平级不重选（结构简省者优先）。
世界：
  连A刚过   ：lab = “截至上一步的 A 连跑长度 ≥2”。窗函（只看上一步×当前）
             一律 2 状态可算（状态存上一事件、读出查 (s,e) 表）——
             这个世界必须区分 {连跑0, 连跑1, 连跑≥2}：当下 lab 相同、
             未来 lab 不同，2 个状态分不开，至少需要 3 状态。
  连A刚过-弱：同规律 p=0.62/0.38 —— 量样本成本
  奇偶/交替：2 状态已够 —— 更富机器不得分也不能赢
  公平     ：无规律 —— 全阶梯假发明率（10 种子）
三笔账逐层实测：①候选空间 bit 数 ②扫描时间 ③样本（checkpoint 100/200/400）
"""
import random
import time
import math
from fractions import Fraction
from math import comb

N_TRAIN, N_HOLD = 400, 800
CHK = (100, 200, 400)


def stream(kind, seed, n, pr=None, pp=None):
    rng = random.Random(seed)
    ev, rw, labs = [], [], []
    p1 = None
    ca = 0
    run_a = 0
    for _ in range(n):
        e = rng.randint(0, 1)
        if kind in ("连A刚过", "连A刚过-弱"):
            lab = 1 if run_a >= 2 else 0     # 截至 t-1 的 A 连跑
            p = (pr or 0.85) if lab else (pp or 0.15)
        elif kind == "奇偶":
            ca += 1 - e
            lab = ca % 2
            p = (pr or 0.85) if lab else (pp or 0.15)
        elif kind == "交替":
            lab = 1 if (p1 is not None and e != p1) else 0
            p = 0.85 if (lab and p1 is not None) else (0.15 if p1 is not None else 0.5)
        else:
            lab, p = None, 0.5
        r = 1 if rng.random() < p else 0
        ev.append(e)
        rw.append(r)
        labs.append(lab)
        p1 = e
        run_a = run_a + 1 if e == 0 else 0
    return ev, rw, labs


def canonical(T):
    """返回可达状态首访是否升序编号且 3 个全可达；否则 None。"""
    seen = [0]
    nxt = 1
    stack = [0]
    while stack:
        cur = stack.pop()
        for e in (0, 1):
            to = T[cur][e]
            if to not in seen:
                if to != nxt:
                    return None
                seen.append(to)
                nxt += 1
                stack.append(to)
    if len(seen) < 3:
        return None            # 用不满 3 个状态 -> 属于下层，归下层算
    return True


def build_levels():
    levels = []
    k1 = [(None, [[(om >> 0) & 1, (om >> 1) & 1]], 0) for om in range(4)]
    levels.append((1, k1))
    k2 = []
    for tm in range(16):
        T = [[(tm >> (2 * s + e)) & 1 for e in (0, 1)] for s in (0, 1)]
        for om in range(16):
            O = [[(om >> (2 * s + e)) & 1 for e in (0, 1)] for s in (0, 1)]
            for s0 in (0, 1):
                k2.append((T, O, s0))
    levels.append((2, k2))
    k3 = []
    for tm in range(3 ** 6):
        flat, t = [], tm
        for _ in range(6):
            flat.append(t % 3)
            t //= 3
        T = [[flat[2 * s + e] for e in (0, 1)] for s in (0, 1, 2)]
        if canonical(T) is None:
            continue
        for om in range(2 ** 6):
            O = [[(om >> (2 * s + e)) & 1 for e in (0, 1)] for s in (0, 1, 2)]
            k3.append((T, O, 0))
    levels.append((3, k3))
    return levels


def reading(cand, ev):
    T, O, s0 = cand
    if T is None:
        return [O[0][e] for e in ev]
    s, out = s0, []
    for e in ev:
        out.append(O[s][e])
        s = T[s][e]
    return out


def cells_of(rd, rw, upto):
    c = [[0, 0], [0, 0]]
    for i in range(upto):
        c[rd[i]][rw[i]] += 1
    return c


def posterior(cells):
    non = [v for v in (0, 1) if cells[v][0] + cells[v][1] > 0]
    if len(non) < 2:
        return None
    k0, n0 = cells[0][1], cells[0][0] + cells[0][1]
    k1, n1 = cells[1][1], cells[1][0] + cells[1][1]
    k, n = k0 + k1, n0 + n1
    split = (Fraction(1, (n0 + 1) * comb(n0, k0)) *
             Fraction(1, (n1 + 1) * comb(n1, k1)) * Fraction(1, 4))
    pooled = Fraction(1, (n + 1) * comb(n, k)) * Fraction(1, 2)
    return split, pooled


def scan(levels, ev, rw):
    stats = []
    best, bpost = None, None
    for k, cands in levels:
        t0 = time.perf_counter()
        lv_bp, lv_post = None, None
        for cand in cands:
            post = posterior(cells_of(reading(cand, ev), rw, N_TRAIN))
            if post is None:
                continue
            if lv_post is None or post[0] > lv_post[0]:
                lv_post, lv_bp = post, cand
        dt = time.perf_counter() - t0
        stats.append((k, len(cands), dt, lv_post and lv_post[0] / lv_post[1]))
        if lv_post and (bpost is None or lv_post[0] > bpost[0]):
            bpost, best = lv_post, (k, lv_bp)
    return best, bpost, stats


def certify(rd_ho, rw_ho):
    post = posterior(cells_of(rd_ho, rw_ho, len(rd_ho)))
    if post is None:
        return False, 0.0
    return post[0] > post[1], float(post[0] / post[1])


def reproduce(rd_ho, labs_ho):
    pairs = [(o, l) for o, l in zip(rd_ho, labs_ho) if l is not None]
    if not pairs:
        return None
    m = sum(o == l for o, l in pairs) / len(pairs)
    return max(m, 1 - m)


WP = {"连A刚过": (None, None), "连A刚过-弱": (0.62, 0.38),
      "奇偶": (None, None), "交替": (None, None)}


def bet(cand, kind, ev_tr, rw_tr):
    rd_tr = reading(cand, ev_tr)
    cells = cells_of(rd_tr, rw_tr, N_TRAIN)
    non = [v for v in (0, 1) if cells[v][0] + cells[v][1] > 0]
    if len(non) < 2:
        return None
    best_cell = max(non, key=lambda v: cells[v][1] / (cells[v][0] + cells[v][1]))
    pr, pp = WP[kind]
    ev_ho, rw_ho, _ = stream(kind, 777, N_HOLD, pr, pp)
    rd_ho = reading(cand, ev_ho)
    prof = sum((1 if rw_ho[i] == 1 else -1)
               for i in range(N_HOLD) if rd_ho[i] == best_cell)
    prof_a = sum(2 * r - 1 for r in rw_ho)
    rng = random.Random(2024)
    masks = [1 if rng.random() < 0.5 else 0 for _ in range(N_HOLD)]
    prof_r = sum((1 if rw_ho[i] == 1 else -1) * m
                 for i, m in enumerate(masks))
    return prof / N_HOLD, prof_a / N_HOLD, prof_r / N_HOLD, best_cell


if __name__ == "__main__":
    levels = build_levels()
    for k, c in levels:
        print(f"空间 k={k}: {len(c)} 候选（描述 {len(c).bit_length()} bit）")
    print("\n" + "=" * 112)
    print(f"{'世界':<10}{'胜者层级':>8}{'复现':>7}{'认证':>6}"
          f"{'后验比 log10':>13}{'押注发明':>9}{'永远':>7}{'随机':>7}")
    for kind in ("连A刚过", "连A刚过-弱", "奇偶", "交替"):
        ev, rw, _ = stream(kind, 3, N_TRAIN)
        (wk, cand), bpost, stats = scan(levels, ev, rw)
        pr, pp = WP[kind]
        ev_ho, rw_ho, labs_ho = stream(kind, 99, N_HOLD, pr, pp)
        rd_ho = reading(cand, ev_ho)
        ok, _ = certify(rd_ho, rw_ho)
        rep = reproduce(rd_ho, labs_ho)
        b = bet(cand, kind, ev, rw)
        l10 = math.log10(bpost[0] / bpost[1])
        print(f"{kind:<10}{wk:>8}{rep:>6.0%}{'发证' if ok else '作废':>6}"
              f"{l10:>13.1f}{b[0]:>+9.3f}{b[1]:>+7.3f}{b[2]:>+7.3f}")

        curve = []
        for n_c in CHK:
            cbest, cpost, cwk = None, None, None
            for k, cands in levels:
                lv_bp, lv_post = None, None
                for cand2 in cands:
                    post = posterior(cells_of(reading(cand2, ev), rw, n_c))
                    if post and (lv_post is None or post[0] > lv_post[0]):
                        lv_post, lv_bp = post, cand2
                if lv_post and (cpost is None or lv_post[0] > cpost[0]):
                    cpost, cbest, cwk = lv_post, lv_bp, k
            rd_n = reading(cbest, ev_ho[:n_c])
            ok_n, _ = certify(rd_n, rw_ho[:n_c])
            rep_n = reproduce(rd_n, labs_ho[:n_c])
            curve.append((n_c, cwk, ok_n, rep_n))
        print("   " + " | ".join(f"n={n}:k{k}{'✓' if ok else '✗'}复现{r:.0%}"
                                 for n, k, ok, r in curve))

    certed = 0
    for sd in range(11, 21):
        ev, rw, _ = stream("公平", sd, N_TRAIN)
        (wk, cand), _, _ = scan(levels, ev, rw)
        ev_ho, rw_ho, _ = stream("公平", 999, N_HOLD)
        ok, _ = certify(reading(cand, ev_ho), rw_ho)
        certed += int(ok)
        print(f"   [公平 种子{sd}] 胜者 k={wk}  held-out {'发证' if ok else '作废'}")
    print(f"假发明率（全阶梯 10 种子）: {certed}/10")

    print("\n各层扫描成本（连A刚过 世界实测）")
    for k, n_c, dt, lq in scan(levels, stream("连A刚过", 3, N_TRAIN)[0],
                               stream("连A刚过", 3, N_TRAIN)[1])[2]:
        print(f"  k={k}: {n_c:>6} 候选  扫描 {dt*1000:>8.1f} ms  "
              f"层内最优后验比 {lq if lq else 0:.3g}")

    print("\n" + "=" * 112)
    print("读法")
    print("  账分三笔：候选空间按 bit 级膨胀（1→2→3 状态 ≈ ×128/层），")
    print("  扫描时间跟着乘，但样本代价强信号下几乎不动（n=100 即发证）——")
    print("  发明的贵是‘一次付清’的结构成本，不是使用成本；")
    print("  弱信号世界给出样本变贵的那条轴。")
    print("  2 状态已够（奇偶/交替）的世界里，3 状态机器赢不了——")
    print("  更富机器必须真有新结构（连A刚过）才胜出；公平世界照旧不发明。")
    print("  局限：emit 二值；典式化去掉等价副本；空间/世界/n 仍是我放的。")
