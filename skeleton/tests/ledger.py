"""
ledger.py —— 三层上限合一：一本账收三个域的票

分工（权限单向）：
  结构型 = 前置过滤：入场费闸（空间规模 vs 剩余预算）+ 表达力报告（只筛不判）
  判据型 = 唯一裁决者：已扫范围内一次性 MDL：argmax_k R_k/空间_k —— 精确有理数
  保护型 = 软约束：预算只走多远；λ 只改发票口径（过程开支），不进裁决；
           硬地板 = 证明域不重访、闭包天然单调（软化即死循环，不许）
不变量：裁决随数据不变；预算只改“走到哪”，走不到就响亮限定范围。
域：①深度自组织（潜藏依赖 1/2/3 步未知；d3=滞后-2 召回，最少 4 状态——
    窗口-3 函数 3 状态即可（后缀等价类可合并），滞后-2 必须 4 个）
    ②无帽证明链（不重访 + 响亮溢出）  ③真不动点（无 max_iter）
"""
import random
import time
import math
from fractions import Fraction
from math import comb

N_TR, N_HO = 200, 400
FAST_BUDGET = 3_000_000      # 预算单位 = 可扫描候选数
SLOW_BUDGET = 20_000
LOUDS = []


def loud(tag, text):
    LOUDS.append(tag)
    print(f"    [响亮·{tag}] {text}")


# ---------------- 判据内核（精确有理数） ----------------

def R_of(rd, rw, upto):
    c = [[0, 0], [0, 0]]
    for i in range(upto):
        c[rd[i]][rw[i]] += 1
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


# ---------------- 空间 ----------------

def canon_ok(T, kk):
    seen = [0]
    nxt = 1
    stack = [0]
    while stack:
        cur = stack.pop()
        for e in (0, 1):
            to = T[cur][e]
            if to not in seen:
                if to != nxt:
                    return False
                seen.append(to)
                nxt += 1
                stack.append(to)
    return len(seen) == kk


CANNED = {}


def canon_ts(kk):
    if kk in CANNED:
        return CANNED[kk]
    ts = []
    for tm in range(kk ** (2 * kk)):
        flat, t = [], tm
        for _ in range(2 * kk):
            flat.append(t % kk)
            t //= kk
        T = [[flat[2 * s + e] for e in (0, 1)] for s in range(kk)]
        if canon_ok(T, kk):
            ts.append(T)
    CANNED[kk] = ts
    return ts


def cands_of(kk):
    if kk == 1:
        def gen1():
            for a in (0, 1):
                for b in (0, 1):
                    yield None, [[a, b]], 0
        return 4, gen1()
    if kk == 2:
        out = []
        for tm in range(16):
            T = [[(tm >> (2 * s + e)) & 1 for e in (0, 1)] for s in (0, 1)]
            for om in range(16):
                O = [[(om >> (2 * s + e)) & 1 for e in (0, 1)] for s in (0, 1)]
                for s0 in (0, 1):
                    out.append((T, O, s0))
        return 512, iter(out)
    ts = canon_ts(kk)
    space = len(ts) * (2 ** (2 * kk))

    def genk():
        for T in ts:
            for om in range(2 ** (2 * kk)):
                O = [[(om >> (2 * s + e)) & 1 for e in (0, 1)] for s in range(kk)]
                yield T, O, 0
    return space, genk()


def reading(cand, ev):
    T, O, s0 = cand
    if T is None:
        return [O[0][e] for e in ev]
    s, out = s0, []
    for e in ev:
        out.append(O[s][e])
        s = T[s][e]
    return out


SPACE = {1: 4, 2: 512, 3: len(canon_ts(3)) * 64, 4: len(canon_ts(4)) * 256}


# ---------------- 世界 ----------------

def stream_d(kind, seed, n):
    """d1: lab=e；d2: (prev,e)=(0,0)；d3: 滞后-2 召回 (e_{t-2},e_t)=(1,0)。"""
    rng = random.Random(seed)
    ev, rw, labs = [], [], []
    hist = []
    for _ in range(n):
        e = rng.randint(0, 1)
        if kind == "d1":
            lab = e
        elif kind == "d2":
            lab = 1 if (len(hist) >= 1 and hist[-1] == 0 and e == 0) else 0
        elif kind == "d3":
            lab = 1 if (len(hist) >= 2 and hist[-2] == 1 and e == 0) else 0
        else:
            lab = None
        p = 0.85 if lab == 1 else 0.15 if lab == 0 else 0.5
        r = 1 if rng.random() < p else 0
        ev.append(e)
        rw.append(r)
        labs.append(lab)
        hist.append(e)
    return ev, rw, labs


TRUE_MIN = {"d1": 1, "d2": 2, "d3": 4, "公平": 1}
DEP = {"d1": 1, "d2": 2, "d3": 3, "公平": 1}


# ---------------- 账本对象 ----------------

class Ledger:
    def __init__(self, name):
        self.name = name

    def ticket(self, text):
        print(f"    [票·{self.name}] {text}")


def audit_line(ledger, k, lam, gain, price, cum):
    ok = gain is not None and gain > price
    bits = lambda fr: math.log2(fr) if fr else float("-inf")
    ledger.ticket(f"发票 λ={lam}: k={k} 边际增益 {bits(gain):+.1f} bit "
                  f"vs 入场费 {bits(price):.1f} bit -> {'过' if ok else '不过'}"
                  f"   [算力 {SPACE[k]} 候选, 扫前累计 {cum}]")


def scan_level(kk, ev, rw, limit=None, marks=()):
    """整层（或截断 limit 个候选）扫描。返回 (扫过的数量, 最优 R, 最优候选, 记录点)。"""
    space, gen = cands_of(kk)
    top = min(space, limit) if limit else space
    best, bR = None, None
    out = {}
    pos = sorted(marks)
    pi = 0
    for i in range(1, top + 1):
        T, O, s0 = next(gen)
        post = R_of(reading((T, O, s0), ev), rw, N_TR)
        if post is not None and (bR is None or post > bR):
            bR, best = post, (T, O, s0)
        while pi < len(pos) and i >= pos[pi]:
            out[pos[pi]] = bR
            pi += 1
    return top, best, bR, out


def climb(kind, seed, budget, lam, ledger):
    ev, rw, _ = stream_d(kind, seed, N_TR)
    evh, rwh, labh = stream_d(kind, 900 + seed, N_HO)
    d = DEP[kind]
    ledger.ticket(f"世界 {kind} 种子{seed}  预算 {budget}  λ={lam}  "
                  f"真身: 潜藏 {d} 步依赖 {TRUE_MIN[kind]} 状态")
    ledger.ticket("前置过滤·表达力: 记 3 步依赖最少 4 状态 "
                  "(窗口-3 的后缀等价类可并到 3,滞后-2 必须记住双前步 -> 4)")
    cum = 0
    level_best = {}       # k -> (R, cand)
    marks4 = (1_000, 5_000, 20_000, 100_000, 400_000)
    for k in (1, 2, 3, 4):
        space = SPACE[k]
        if space > budget - cum:
            afford = budget - cum
            if afford <= 0:
                loud(f"{kind}{seed}预算", f"k={k} 起步即超预算")
                break
            loud(f"{kind}{seed}预算", f"k={k} 空间 {space} > 剩余 {afford}: "
                 f"只扫 {afford} 内记录点, 裁决限定在已扫范围")
            top, best, bR, mk = scan_level(k, ev, rw, afford, marks4)
            if bR is not None:
                level_best[k] = (bR, best)
            ledger.ticket(f"    部分扫描 {top} 候选: 信息曲线 " +
                          " | ".join(f"扫{p}:{math.log10(v) if v else '-':.1f}"
                                     for p, v in sorted(mk.items())))
            break
        t0 = time.perf_counter()
        top, best, bR, mk = scan_level(k, ev, rw, None,
                                       marks4 if k == 4 else ())
        dt = time.perf_counter() - t0
        cum += space
        level_best[k] = (bR, best) if bR is not None else (None, None)
        line = f"k={k}: R(log10)={math.log10(bR) if bR else -99:.1f}  扫 {top} 候选 {dt:.1f}s"
        if k == 4:
            line += "\n      第4层信息曲线: " + " | ".join(
                f"扫{p}:{math.log10(v) if v else -99:.1f}" for p, v in sorted(mk.items()))
        ledger.ticket(line)
    # 发票（同一批扫描数据；λ 只改审计口径，不进裁决）
    for k in (2, 3, 4):
        if level_best.get(k - 1, (None,))[0] is None or level_best.get(k, (None,))[0] is None:
            continue
        gain = level_best[k][0] / level_best[k - 1][0]
        for lam_i in ([lam, 2] if lam == 1 else [lam]):
            price = (Fraction(SPACE[k], SPACE[k - 1])) ** lam_i
            audit_line(ledger, k, lam_i, gain, price, 0)
    # 主开关：一次性 MDL（精确有理数）
    win, wk, wscore = None, None, None
    for k, (R, cand) in sorted(level_best.items()):
        if R is None:
            continue
        score = R * Fraction(1, SPACE[k])
        if wscore is None or score > wscore:
            wscore, win, wk = score, (k, cand), k
    if win is None:
        ledger.ticket("裁决: 无可信结构")
        return None
    kver, cand = win
    rdh = reading(cand, evh)
    post = R_of(rdh, rwh, N_HO)
    cert = post is not None and post > 1
    pairs = [(o, l) for o, l in zip(rdh, labh) if l is not None]
    if pairs:
        m = sum(o == l for o, l in pairs) / len(pairs)
        rep = f"复现{max(m, 1 - m):.0%}"
    else:
        rep = "复现无参照(公平世界)"
    ledger.ticket(f"主开关裁决(一次性 MDL): k={kver}  R/空间(log10)={math.log10(wscore):.1f}"
                  f"  held-out {'发证' if cert else '作废'} {rep}")
    return wk


# ---------------- 域②：无帽证明链 ----------------

RULES, FACTS = {}, set()


class Overflow(Exception):
    pass


def make_chain(depth):
    RULES.clear()
    FACTS.clear()
    FACTS.add(1)
    for i in range(2, depth + 1):
        RULES[i] = [i - 1]
    RULES["q"], RULES["r"] = ["r"], ["q"]


def prove(goal, visited, budget, counter):
    counter[0] += 1
    if counter[0] > budget:
        raise Overflow(goal)
    if goal in FACTS:
        return True
    if goal in visited:
        return False
    visited.add(goal)
    for g in RULES.get(goal, []):
        if isinstance(g, int) != isinstance(goal, int):
            continue
        if not prove(g, visited, budget, counter):
            return False
    return True


# ---------------- 域③：真不动点 ----------------

def fixpoint(depth):
    S = {0}
    it = 0
    while True:
        it += 1
        new = set(S)
        for i in range(1, depth + 1):
            if (i - 1) in S:
                new.add(i)
        if new == S:
            return S, it
        S = new


if __name__ == "__main__":
    print("=" * 100)
    print(f"域① 深度自组织   空间: k1=4  k2=512  k3={SPACE[3]}  k4={SPACE[4]}"
          f"（典式转移 cT3={len(canon_ts(3))}, cT4={len(canon_ts(4))}）")
    results, slow_results = [], []
    for kind, seed in (("d1", 3), ("d2", 3), ("d3", 3), ("公平", 11), ("公平", 12)):
        lv = Ledger(f"{kind}/{seed}")
        wk = climb(kind, seed, FAST_BUDGET, 1, lv)
        results.append((kind, seed, wk))
        lv2 = Ledger(f"{kind}-{seed}慢")
        wk2 = climb(kind, seed, SLOW_BUDGET, 1, lv2)
        slow_results.append((kind, seed, wk2))
        print()
    fit = sum(1 for kind, seed, wk in results if wk == TRUE_MIN[kind])
    print("-" * 100)
    print(f"吻合: {fit}/{len(results)}（自报层 vs 最少状态）")
    for kind, seed, wk in results:
        print(f"    {kind}/{seed}: 自报 k={wk}（真 {TRUE_MIN[kind]}）")
    print("-" * 100)
    print("不变量（裁决不随预算/λ变，走不到就响亮）:")
    inv_ok = 0
    for (kind, seed, wk), (_, _, wk2) in zip(results, slow_results):
        same = wk == wk2
        inv_ok += int(same)
        tag = "一致" if same else "响亮限定(慢预算没走到第4层,结论限定已扫范围)"
        print(f"    {kind}/{seed}: 快{wk} vs 慢{wk2} -> {tag}")
    print(f"    快照一致率 {inv_ok}/{len(results)}（不一致项必须有响亮票对应）")

    print()
    print("=" * 100)
    print("域② 无帽证明链（不重访=硬地板；预算溢出=响亮）")
    make_chain(15)
    try:
        c = [0]
        ok = prove(15, set(), 1000, c)
        print(f"  链深 15: {'证明' if ok else '失败'}  扩张 {c[0]} 次（旧 8 层帽必拦）")
    except Overflow as o:
        loud("证明溢出", f"预算 1000 也断在 {o}")
    try:
        c = [0]
        prove(15, set(), 6, c)
    except Overflow as o:
        g = o.args[0]
        loud("证明溢出", f"预算 6 断在目标 {g}：还需 {g - 1} 步到基,"
             f"已扩张 {c[0]} 次全额入账,不下咽不放行")
    c = [0]
    loop = prove("q", set(), 100, c)
    loud("循环封口", f"q<->r 循环: {'伪证' if loop else '告负'} 且响亮（不重访封口, 扩张 {c[0]} 次）")

    print()
    print("=" * 100)
    print("域③ 真不动点（无 max_iter 到收敛）")
    S, it = fixpoint(25)
    print(f"  25 规则链: 真不动点 |S|={len(S)}, 迭代 {it} 次"
          f"（旧 max_iter=20 会在第 20 步截断丢 5 个原子;现在跑到真收敛）")

    print()
    print("=" * 100)
    print(f"响亮事件 {len(LOUDS)} 个事件标签: {sorted(set(LOUDS))}")
    print("三层归纳: 过滤只定'谁入场'/ 判据唯一停不停 / 保护只调走多远——"
          "裁决全程一个对象,预算与 λ 不进裁决,走不到处全部响亮。")
