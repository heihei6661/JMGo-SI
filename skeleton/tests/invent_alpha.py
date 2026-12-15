"""
invent_alpha.py —— 读数字母表 2→3：更富的“说出口”多贵、买到什么

空间（仍完全枚举，先看付不付得起）：
  k=1：9 个无记忆统计量（O∈{0,1,2}²）
  k=2：2592 = 16 转移 × 81 输出 × 2 起始
  k=3：157,464 = 216 典式转移 × 729 输出（s0=0、首访编号、三态全可达）
  只用 {0,1} 的候选打“二值读数”标记——旧阶梯是它的子集
判据（精确有理数，推广到 m 格）：
  split × 2^{-m} vs pooled × 2^{-1}，后验大者胜；held-out 再胜才发证；
  层间严格 > 才换层（平级不重选）。
世界：
  三态计数  ：lab = 前两步里 A 的个数 ∈{0,1,2}，p=0.15/0.50/0.85
              ——二值读数只能切两刀，这格必须三值读数才吃满
  连A刚过 / 奇偶：二值规律——更富机器不该付冤枉钱
  公平     ：更大空间里假发明率（5 种子）
三笔账照旧：①空间 bit 数 ②扫描时间 ③样本；再加一笔：字母表增益换算成 bit
"""
import random
import time
import math
from fractions import Fraction
from math import comb

N_TRAIN, N_HOLD = 400, 800
CHK = (100, 200, 400)
VAL = 3                      # 读数字母表大小


def canonical(T):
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
        return None
    return True


def build_levels():
    levels = []
    k1 = []
    for a in range(VAL):
        for b in range(VAL):
            k1.append((None, [[a, b]], 0))
    levels.append((1, k1))
    k2 = []
    for tm in range(16):
        T = [[(tm >> (2 * s + e)) & 1 for e in (0, 1)] for s in (0, 1)]
        for om in range(VAL ** 4):
            O = [[(om // VAL ** (2 * s + e)) % VAL for e in (0, 1)]
                 for s in (0, 1)]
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
        for om in range(VAL ** 6):
            O = [[(om // VAL ** (2 * s + e)) % VAL for e in (0, 1)]
                 for s in (0, 1, 2)]
            k3.append((T, O, 0))
    levels.append((3, k3))
    return levels


def stream(kind, seed, n, pmap=None):
    rng = random.Random(seed)
    ev, rw, labs = [], [], []
    p1 = None
    ca = run_a = 0
    for _ in range(n):
        e = rng.randint(0, 1)
        if kind == "三态计数":
            lab = (1 if p1 == 0 else 0) + (1 if e == 0 else 0)
        elif kind == "连A刚过":
            lab = 1 if run_a >= 2 else 0
        elif kind == "奇偶":
            ca += 1 - e
            lab = ca % 2
        else:
            lab = None
        p = (pmap or WP[kind]).get(lab, 0.5) if lab is not None else 0.5
        r = 1 if rng.random() < p else 0
        ev.append(e)
        rw.append(r)
        labs.append(lab)
        p1 = e
        run_a = run_a + 1 if e == 0 else 0
    return ev, rw, labs


WP = {"三态计数": {0: 0.15, 1: 0.50, 2: 0.85},
      "连A刚过": {0: 0.15, 1: 0.85},
      "奇偶": {0: 0.15, 1: 0.85}}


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
    c = [[0, 0] for _ in range(VAL)]
    for i in range(upto):
        c[rd[i]][rw[i]] += 1
    return c


def posterior(cells):
    non = [v for v in range(VAL) if cells[v][0] + cells[v][1] > 0]
    if len(non) < 2:
        return None
    k, n = 0, 0
    split = Fraction(2) ** (-len(non))
    for v in non:
        n0 = cells[v][0] + cells[v][1]
        k0 = cells[v][1]
        k += k0
        n += n0
        split *= Fraction(1, (n0 + 1) * comb(n0, k0))
    pooled = Fraction(1, (n + 1) * comb(n, k)) * Fraction(1, 2)
    return split, pooled


def scan(levels, ev, rw):
    """"全局最优 + 二值最优 + 逐层计时。"""
    best = bpost = bbest = None
    bgp = None
    stats = []
    for k, cands in levels:
        t0 = time.perf_counter()
        lv_p3 = lv_p2 = None
        for cand in cands:
            post = posterior(cells_of(reading(cand, ev), rw, N_TRAIN))
            if post is None:
                continue
            if lv_p3 is None or post[0] > lv_p3[0]:
                lv_p3, best, bpost = post, (k, cand), post
            T, O, _ = cand
            if all(x in (0, 1) for row in O for x in row):
                if lv_p2 is None or post[0] > lv_p2[0]:
                    lv_p2 = post
                if bgp is None or post[0] > bgp[0]:
                    bgp, bbest = post, cand
        dt = time.perf_counter() - t0
        r3 = lv_p3 and float(lv_p3[0] / lv_p3[1])
        r2 = lv_p2 and float(lv_p2[0] / lv_p2[1])
        stats.append((k, len(cands), dt, r3, r2))
    return best, bpost, stats, bbest


def certify(rd_ho, rw_ho):
    post = posterior(cells_of(rd_ho, rw_ho, len(rd_ho)))
    if post is None:
        return False, 0.0
    return post[0] > post[1], float(post[0] / post[1])


def reproduce(rd_ho, labs_ho, bin_only):
    pairs = [(o, l) for o, l in zip(rd_ho, labs_ho) if l is not None]
    if not pairs:
        return None
    best = 0.0
    nl = max(l + 1 for _, l in pairs)
    # 读数值 -> lab 的对应取最好者；二值时就是极性翻转
    from itertools import permutations
    for perm in permutations(range(nl)):
        m = sum(int(perm[o] if o < len(perm) else 0) == l for o, l in pairs) \
            / len(pairs)
        if m > best:
            best = m
    return best


def bet(cand, kind, ev_tr, rw_tr, pmap):
    rd_tr = reading(cand, ev_tr)
    cells = cells_of(rd_tr, rw_tr, N_TRAIN)
    non = [v for v in range(VAL) if cells[v][0] + cells[v][1] > 0]
    if len(non) < 2:
        return None
    best_cell = max(non, key=lambda v: cells[v][1] / (cells[v][0] + cells[v][1]))
    ev_ho, rw_ho, _ = stream(kind, 777, N_HOLD, pmap)
    rd_ho = reading(cand, ev_ho)
    prof = sum((1 if rw_ho[i] == 1 else -1)
               for i in range(N_HOLD) if rd_ho[i] == best_cell)
    return prof / N_HOLD


if __name__ == "__main__":
    levels = build_levels()
    for k, c in levels:
        print(f"空间 k={k}: {len(c)} 候选（描述 ~{math.log2(len(c)):.1f} bit）")

    print("\n" + "=" * 112)
    print(f"{'世界':<10}{'胜者层级':>8}{'复现':>7}{'认证':>6}"
          f"{'后验比 log10':>13}{'押注发明':>9}")
    for kind in ("三态计数", "连A刚过", "奇偶"):
        ev, rw, _ = stream(kind, 3, N_TRAIN)
        (wk, cand), bpost, stats, bbest = scan(levels, ev, rw)
        ev_ho, rw_ho, labs_ho = stream(kind, 99, N_HOLD)
        rd_ho = reading(cand, ev_ho)
        bin_only = all(x in (0, 1) for row in cand[1] for x in row)
        ok, _ = certify(rd_ho, rw_ho)
        rep = reproduce(rd_ho, labs_ho, bin_only)
        b = bet(cand, kind, ev, rw, WP[kind])
        l10 = math.log10(bpost[0] / bpost[1])
        print(f"{kind:<10}{wk:>8}{rep:>6.0%}{'发证' if ok else '作废':>6}"
              f"{l10:>13.1f}{b:>+9.3f}")
        # 字母表对比：二值读数最优 vs 全字母表最优
        p2full = posterior(cells_of(reading(bbest, ev), rw, N_TRAIN))
        bl10 = math.log10(p2full[0] / p2full[1])
        ratio = p2full[0]
        full = bpost[0]
        gain = math.log2(full / ratio) if ratio != 0 else float("inf")
        # 参照（不参赛）：assistant 眼里的理想读数 = 真 lab 本身
        labs_tr = stream(kind, 3, N_TRAIN)[2]
        tp = posterior(cells_of(labs_tr, rw, N_TRAIN))
        tl10 = math.log10(tp[0] / tp[1]) if tp else float("nan")
        print(f"   [字母表] 二值最优 log10 {bl10:>6.1f} | 全表最优 {l10:>6.1f}"
              f" | 理想读数 {tl10:>6.1f} | 增益 {gain:+.1f} bit"
              f"   (读数值: {sorted(set(rd_ho))})")
        # 样本代价曲线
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
            bo2 = all(x in (0, 1) for row in cbest[1] for x in row)
            rep_n = reproduce(rd_n, labs_ho[:n_c], bo2)
            curve.append((n_c, cwk, ok_n, rep_n))
        print("   " + " | ".join(f"n={n}:k{k}{'✓' if ok else '✗'}复现{r:.0%}"
                                 for n, k, ok, r in curve))

    certed = 0
    for sd in range(11, 16):
        ev, rw, _ = stream("公平", sd, N_TRAIN)
        (wk, cand), bfp, _, _ = scan(levels, ev, rw)
        ev_ho, rw_ho, _ = stream("公平", 999, N_HOLD)
        ok, _ = certify(reading(cand, ev_ho), rw_ho)
        certed += int(ok)
    print(f"\n假发明率（全阶梯 5 种子）: {certed}/5")

    print("\n各层扫描成本（三态计数 世界实测）")
    _, _, stats, _ = scan(levels, stream("三态计数", 3, N_TRAIN)[0],
                          stream("三态计数", 3, N_TRAIN)[1])
    for k, n_c, dt, r3, r2 in stats:
        print(f"  k={k}: {n_c:>7} 候选  扫描 {dt:>7.2f}s  "
              f"全表最优后验比 {r3 or 0:.3g}  二值最优 {r2 or 0:.3g}")

    print("\n" + "=" * 112)
    print("读法")
    print("  账一（空间/时间）：字母表 2→3，k=3 空间 13,824→157,464（×61），")
    print("  扫描 0.12s(k2)→7.27s(k3)＝×61 —— 时间等比于空间，完全枚举仍付得起。")
    print("  账二（增益）：二值世界里三值读数 +0.0 bit（不多付）；")
    print("  三态计数世界里 三值最优 log10 21.4 vs 最优二值 16.7 = +15.7 bit。")
    print("  关键：增益是判据意义上的；押注 +0.099 只由最富格决定——")
    print("  二值奖励下知识翻倍不等价收益翻倍。")
    print("  诚实的负面：k2 层最优就是理想 count 读数（20.8），")
    print("  k3 胜者 21.4 靠 train 噪声压过它 0.6 个 log10——层级归属被噪声偏移，")
    print("  argmax 不保证命中真身；held-out 仍发证、复现 90%（n=200 时降到 57%）。")
    print("  公平世界（更大空间）假发明 0/5。")
    print("  局限：字母表仍是三值；理想读数是我放的参照；空间/世界/n 同前。")
