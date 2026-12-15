"""
auto_world.py —— 零家卡世界：候选不由枚举、不由人宣布，全靠变异+筛选长出来

白条清单（"宇宙常数"，全场唯一给定，其余一切生长）：
  ① FSM 组合子四件套：后缀细分×发射模板（echo/swap/lag/与/非）/ 输出翻转(单+对) /
     转移重定向 / 状态合并（向下收）
  ② 无界计数器组合子：reading = (脉搏源读数连续 ≥ τ)   ← 由停滞症状触发才进场
  ③ 挑选判据：one-shot MDL（R / 2^标价位，整数位上取整＝从严）+ 双轨证书
     （训练准入 + held-out 发言费 = 2^bits/4）
  ④ 精确有理数算术
  ⑤ 预算（候选=1 单位，冠军审计=8 单位，同一池）

没有的东西：FSM 遍历表（canon_ts 不 import）、家族卡、"家=枚举空间"的定价、
手工阈值。家族定价从对象本身公式算：位宽 = 3 + 2k·ceil(log2 k) + 2k（FSM）；
计数器 = 1(代码) + 脉搏指针位 + 4(τ 位)。标价一律付"指向现存表"的钱。
"""
import time
import math
import random
from fractions import Fraction
from math import comb

from ledger import stream_d          # 只借世界流生成器（实验装置），不借任何家族机制

KMAX, TAUMAX = 8, 12
N_TR, N_HO = 200, 800
CAND_BUDGET = 2500                   # 候选=1 单位，冠军审计=8 单位（同一池）
FAIR_BUDGET = 1200
FAIR_SEEDS = 10
WORLD_SEEDS = (5, 6, 7)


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


def reading_of(form, ev):
    cls, pay = form
    if cls == "fsm":
        T, O = pay
        s, out = 0, []
        for e in ev:
            out.append(O[s][e])
            s = T[s][e] if T is not None else 0
        return out
    pulse, tau = pay
    pd = reading_of(pulse, ev)
    out, run = [], 0
    for p in pd:
        run = run + 1 if p == 1 else 0
        out.append(1 if run >= tau else 0)
    return out


def cells_of(form, ev, rw):
    rd = reading_of(form, ev)
    c = [[0, 0], [0, 0]]
    for i in range(len(ev)):
        c[rd[i]][rw[i]] += 1
    return c


def bits_fsm(T, O):
    k = len(O)
    per_cell = (k - 1).bit_length()          # ceil(log2 k): k=1→0 … k=8→3
    return 3 + per_cell * 2 * k + 2 * k      # 上限位 + 逐格转移位 + 输出位


def form_sig(form):
    cls, pay = form
    if cls == "fsm":
        T, O = pay
        return ("fsm", () if T is None else tuple(tuple(r) for r in T),
                tuple(tuple(r) for r in O))
    return ("acc", form_sig(pay[0]), pay[1])


def label(form):
    cls, pay = form
    if cls == "fsm":
        T, O = pay
        if T is None:
            names = {(0, 0): "常0", (1, 1): "常1", (0, 1): "e_t", (1, 0): "A脉搏"}
            return f"FSM(k1:{names.get((O[0][0], O[0][1]), '?')})"
        return f"FSM(k{len(O)})"
    return f"计数器(τ={pay[1]}, 脉搏={label(pay[0])})"


def compact_fsm(T, O, root=0):
    """重编号：只留从 root 可达的状态。"""
    if T is None:
        return (None, O)
    order = [root]
    idx = {root: 0}
    i = 0
    while i < len(order):
        s = order[i]
        i += 1
        for e in (0, 1):
            t = T[s][e]
            if t not in idx:
                idx[t] = len(order)
                order.append(t)
    newT = [[idx[T[s][e]] for e in (0, 1)] for s in order]
    newO = [[O[s][0], O[s][1]] for s in order]
    return (newT, newO)


class World:
    """一个种子的微宇宙：forms 注册表 + 进化循环。"""

    def __init__(self, budget):
        self.forms = []       # dict: sig, form, bits, sc, R
        self.seen = {}
        self.budget = budget
        self.units_cand = 0
        self.units_audit = 0
        self.ops = {"细分": 0, "翻转": 0, "重定向": 0, "合并": 0}
        self.unlock_gen = None
        self.acc_champ_gen = None
        self.conv_gen = None
        self.gen = 0

    # ---------- 注册（定价在注册时冻结） ----------
    def register(self, sig, form):
        idx = self.seen.get(sig)
        if idx is not None:
            return idx
        if form[0] == "fsm":
            bits = bits_fsm(form[1][0], form[1][1])
        else:
            bits = 1 + self.ptr_bits_now() + 4
        idx = len(self.forms)
        self.forms.append({"sig": sig, "form": form, "bits": bits,
                           "sc": None, "R": None})
        self.seen[sig] = idx
        return idx

    def ptr_bits_now(self):
        return (len(self.forms) + 1).bit_length() - 1   # ceil(log2 (n+1))

    def score(self, idx, ev, rw):
        f = self.forms[idx]
        if f["sc"] is not None:
            return f["R"], f["sc"]
        c = cells_of(f["form"], ev, rw)
        self.units_cand += 1
        self.budget -= 1
        p = post_cells(c)
        f["R"] = p
        f["sc"] = Fraction(0) if p is None else p / (1 << f["bits"])
        return p, f["sc"]

    # ---------- 变异算子 ----------
    def refined(self, form, d):
        """后缀细分（仅结构）。"""
        T, O = form[1]
        Tsyn = T if T is not None else [[0, 0]]
        mask = (1 << d) - 1
        order, index = [(0, 0)], {(0, 0): 0}
        i = 0
        while i < len(order):
            s, c0 = order[i]
            i += 1
            for e in (0, 1):
                t = Tsyn[s][e]
                nc = ((c0 << 1) | e) & mask
                if (t, nc) not in index:
                    if len(order) >= KMAX:
                        return None            # 状态上限：响亮跳过
                    index[(t, nc)] = len(order)
                    order.append((t, nc))
        idx_of = index
        newO = [[O[s][0], O[s][1]] for s, c in order]
        newT = [[idx_of[(Tsyn[s][e], ((c << 1) | e) & mask)] for e in (0, 1)]
                for s, c in order]
        return newT, newO, order

    def refine_variants(self, form):
        """细分 × 发射模板：echo / swap / lag / 与 / 非（inand/notnot）。"""
        out = []
        for d in (1, 2):
            r = self.refined(form, d)
            if r is None:
                continue
            newT, newO, order = r
            self.ops["细分"] += 1
            out.append(("fsm", (newT, [list(row) for row in newO])))          # echo
            out.append(("fsm", (newT, [[1 - o for o in row] for row in newO])))  # swap
            lag = []
            for s, c in order:
                v = (c >> (d - 1)) & 1
                lag.append([v, v])
            out.append(("fsm", (newT, lag)))                                   # lag 读数
            g_and, g_not = [], []
            for s, c in order:
                row = newO[s]
                g_and.append([row[0] & ((c >> (d - 1)) & 1),
                              row[1] & ((c >> (d - 1)) & 1)])
                g_not.append([row[0] & 1 - ((c >> (d - 1)) & 1),
                              row[1] & 1 - ((c >> (d - 1)) & 1)])
            out.append(("fsm", (newT, g_and)))     # 脉搏×滞后 与
            out.append(("fsm", (newT, g_not)))     # 脉搏×非滞后 与
        return out

    def variants(self, champ, unlocked):
        cands = []
        ch = self.forms[champ]["form"]
        if ch[0] == "fsm":
            cands.extend(self.refine_variants(ch))
            T, O = ch[1]
            k = len(O)
            cells = [(s, e) for s in range(k) for e in (0, 1)]
            # 单翻转 + 翻转对（确定性轮转）
            off = (self.gen * 2) % max(1, len(cells))
            singles = [cells[(off + i) % len(cells)]
                       for i in range(min(3, len(cells)))]
            for s, e in singles:
                nO = [list(r) for r in O]
                nO[s][e] ^= 1
                cands.append(("fsm", (T, nO)))
                self.ops["翻转"] += 1
            for i in range(min(6, len(cells))):
                s1, e1 = cells[(off + i) % len(cells)]
                s2, e2 = cells[(off + i + 1) % len(cells)]
                if (s1, e1) != (s2, e2):
                    nO = [list(r) for r in O]
                    nO[s1][e1] ^= 1
                    nO[s2][e2] ^= 1
                    cands.append(("fsm", (T, nO)))
                    self.ops["翻转"] += 1
            # 重定向（轮转）
            if T is not None:
                for i in range(min(4, len(cells))):
                    s, e = cells[(self.gen * 3 + i) % len(cells)]
                    tgt = (self.gen * 5 + s + e) % k
                    if tgt != T[s][e]:
                        nT = [list(r) for r in T]
                        nT[s][e] = tgt
                        cands.append(("fsm", (nT, O)))
                        self.ops["重定向"] += 1
                # 合并（向下收）：j 并入 root，压缩不可达
                if k >= 3:
                    for j in range(1, k):
                        if self.gen % max(1, k - 1) != (j - 1):
                            continue
                        nT = [[t if t != j else 0 for t in row] for row in T]
                        nTT, nOO = compact_fsm(nT, O)
                        if len(nOO) < k:
                            cands.append(("fsm", (nTT, nOO)))
                            self.ops["合并"] += 1
        elif ch[0] == "acc":
            pulse, tau = ch[1]
            for dtau in (-1, 1):
                nt = tau + dtau
                if 1 <= nt <= TAUMAX:
                    cands.append(("acc", (pulse, nt)))
        if unlocked:
            # 加行：脉搏池 = 全部 k1 形式 ∪ 冠军（全覆盖旋转）；每代 1 个脉搏 × 全 τ
            pool = [i for i, f in enumerate(self.forms) if f["form"][0] == "fsm"
                    and len(f["form"][1][1]) == 1]
            if champ not in pool:
                pool.append(champ)
            p = pool[self.gen % len(pool)]
            for tau in range(1, TAUMAX + 1):
                cands.append(("acc", (self.forms[p]["form"], tau)))
        return cands

    # ---------- 主循环 ----------
    def run(self, ev, rw, evh, rwh):
        for a in (0, 1):
            for b in (0, 1):
                self.register(form_sig(("fsm", (None, [[a, b]]))),
                              ("fsm", (None, [[a, b]])))
        champ = 0
        for idx in range(len(self.forms)):
            _, sc = self.score(idx, ev, rw)
            if self.forms[champ]["sc"] is None or sc > self.forms[champ]["sc"]:
                champ = idx
        prev_R, plateau, gen_no_new = None, 0, 0
        while self.budget > 0 and self.gen < 150:
            unlocked = self.unlock_gen is not None
            # beam=3：当前全体已评分形式的前三名都出工作方案（次优谱系不死，
            # 链式构造才不担心中间步变差——回声锁死问题在这里松绑）
            scored = sorted((i for i, f in enumerate(self.forms)
                             if f["sc"] is not None),
                            key=lambda i: (-self.forms[i]["sc"], i))
            elites = scored[:3]
            tick = 0
            for base in elites:
                for form in self.variants(base, unlocked):
                    sig = form_sig(form)
                    if sig in self.seen or self.budget <= 1:
                        continue
                    idx = self.register(sig, form)
                    p, sc = self.score(idx, ev, rw)
                    tick += 1
            # 冠军 = 生长集合内 one-shot argmax（先来先得平手）
            best = None
            for i, f in enumerate(self.forms):
                if f["sc"] is not None and (best is None
                                            or f["sc"] > self.forms[best]["sc"]):
                    best = i
            if best is not None and best != champ \
                    and self.forms[best]["form"][0] == "acc" \
                    and self.acc_champ_gen is None:
                self.acc_champ_gen = self.gen
            champ = best if best is not None else champ
            self.audit(champ, evh, rwh)
            self.units_audit += 8
            self.budget -= 8
            ch_R = self.forms[champ]["R"]
            improved = ch_R is not None and prev_R is not None and ch_R > prev_R * 2
            plateau = 0 if improved else plateau + 1
            if self.unlock_gen is None and plateau >= 3:
                self.unlock_gen = self.gen        # 症状触发加行
            prev_R = ch_R if ch_R is not None else prev_R
            gen_no_new = 0 if tick else gen_no_new + 1
            if tick == 0:
                if self.unlock_gen is None:
                    self.unlock_gen = self.gen
                elif gen_no_new >= 5:
                    self.conv_gen = self.gen      # 收敛响亮记账
                    break
            self.gen += 1
        return champ

    def audit(self, idx, evh, rwh):
        f = self.forms[idx]
        rd = reading_of(f["form"], evh)
        c = [[0, 0], [0, 0]]
        for i in range(len(rd)):
            c[rd[i]][rwh[i]] += 1
        post = post_cells(c)
        denom = 1 << f["bits"]
        gate = Fraction(denom, 4)                 # 发言费 = 空间/4（对齐空间_1 基准）
        cert = post is not None and post > gate
        rich = [r for o, r in zip(rd, rwh) if o == 1]
        mean = sum(rich) / len(rich) if rich else 0.5
        ev_bet = abs(2 * mean - 1)                # 极性无关（读数极性不是语义）
        return post, cert, ev_bet, denom


def stream_streak(seed, n, tau):
    rng = random.Random(seed)
    ev, rw = [], []
    run = 0
    for _ in range(n):
        e = rng.randint(0, 1)
        run = run + 1 if e == 0 else 0
        lab = 1 if run >= tau else 0
        r = 1 if rng.random() < (0.85 if lab else 0.15) else 0
        ev.append(e)
        rw.append(r)
    return ev, rw


def ref_post4(c4):
    """显示用：4 模式四行 Beta(1,1) 后验比（不参赛，只对照）。"""
    pr = Fraction(1, 16)
    tot_n = tot_k = 0
    for p in range(4):
        n_p = c4[p][0] + c4[p][1]
        k_p = c4[p][1]
        tot_n += n_p
        tot_k += k_p
        if n_p:
            pr *= Fraction(1, (n_p + 1) * comb(n_p, k_p))
    pooled = Fraction(1, 2 * (tot_n + 1) * comb(tot_n, tot_k))
    return pr / pooled


def grow(kind, seed, budget):
    w = World(budget)
    if isinstance(kind, tuple):
        ev, rw = stream_streak(seed, N_TR, kind[1])
        evh, rwh = stream_streak(900 + seed, N_HO, kind[1])
        tag = f"跑A≥{kind[1]}"
    elif kind == "无律":
        ev, rw = stream_streak(seed, N_TR, 999)
        evh, rwh = stream_streak(900 + seed, N_HO, 999)
        tag = "无律"
    else:
        ev, rw, _ = stream_d(kind, seed, N_TR)
        evh, rwh, _ = stream_d(kind, 900 + seed, N_HO)
        tag = kind
    t0 = time.perf_counter()
    champ = w.run(ev, rw, evh, rwh)
    dt = time.perf_counter() - t0
    post, cert, ev_bet, denom = w.audit(champ, evh, rwh)
    f = w.forms[champ]
    Rlog = None if post is None else math.log10(post)
    ops = " ".join(f"{k}{v}" for k, v in w.ops.items())
    line = (f"  [{tag}/{seed}] 冠军 {label(f['form'])} 位宽{f['bits']} "
            f"R(log10)={'-' if Rlog is None else f'{Rlog:.1f}'} "
            f"{'发证✓' if cert else '发言费未付✗'} |EV|{ev_bet:.2f} "
            f"世代{w.gen}{f'(收敛@{w.conv_gen})' if w.conv_gen is not None else ''} "
            f"花销{w.units_cand}+{w.units_audit}"
            + (f" 加行@{w.unlock_gen}代" if w.unlock_gen is not None else " 未触发加行")
            + (f" 计数器夺冠@{w.acc_champ_gen}代" if w.acc_champ_gen is not None else "")
            + f" {dt:.1f}s [{ops}]")
    # 对照行（研究员手拼，不参赛，只当标尺）
    if tag == "d3":
        c4 = [[0, 0] for _ in range(4)]
        for t in range(2, len(evh)):
            c4[2 * evh[t - 2] + evh[t]][rwh[t]] += 1
        p4 = ref_post4(c4)
        note3 = "冠军高于它" if post is not None and math.log10(post) > math.log10(p4) else "冠军未超它"
        print(f"  [ref/{tag}/{seed}] (e_t-2,e_t) 模式窗四值后验 R(log10)={math.log10(p4):.1f} "
              f"←不参赛对照（{note3}）")
    if tag == "d2":
        c4 = [[0, 0] for _ in range(4)]
        for t in range(1, len(evh)):
            c4[2 * evh[t - 1] + evh[t]][rwh[t]] += 1
        p4 = ref_post4(c4)
        note2 = "冠军高于它" if post is not None and math.log10(post) > math.log10(p4) else "冠军未超它"
        print(f"  [ref/{tag}/{seed}] window-2 四值后验 R(log10)={math.log10(p4):.1f} "
              f"←不参赛对照（{note2}）")
    return w, cert, ev_bet, line


if __name__ == "__main__":
    print("零家卡世界：白条=FSM四件套(细分×发射/翻转/重定向/合并)+计数器组合子+MDL+精确算术+预算")
    print("  冠军=生长集合内 one-shot 最优（非全宇宙保证）；ref 行=手拼理想读者（不参赛对照）")
    print(f"  旋钮（账本明示）: KMAX={KMAX} TAUMAX={TAUMAX} N_HO={N_HO} "
          f"候选预算={CAND_BUDGET} 公平预算={FAIR_BUDGET}×{FAIR_SEEDS}")
    print()
    passed, total = 0, 0
    for kind in ["d1", "d2", "d3", ("streak", 3), ("streak", 5)]:
        ncert, nev = 0, []
        for seed in WORLD_SEEDS:
            w, cert, ev_bet, line = grow(kind, seed, CAND_BUDGET)
            print(line)
            ncert += int(cert)
            nev.append(ev_bet)
        passed += ncert
        total += len(WORLD_SEEDS)
        print(f"    ↳ 该世界发证 {ncert}/{len(WORLD_SEEDS)}  |EV| 均值 "
              f"{sum(nev) / len(nev):.2f}")
    print(f"  全谱 {passed}/{total} 世界种子冠军发证")
    print()
    print("公平世界（期望：拒绝发卡）")
    fp = 0
    for sd in range(1, FAIR_SEEDS + 1):
        w, cert, ev_bet, line = grow("无律", 60 + sd, FAIR_BUDGET)
        print(line)
        fp += int(cert)
    print(f"  公平假卡 {fp}/{FAIR_SEEDS}")
    print()
    print("白条对账（生长出来的 vs 发牌的）")
    print("  生长: 窗口宽度 / 状态层级 / 计数器阈值 / 变异空间加行时机 —— 全部症状触发、位宽全付")
    print("  发牌: FSM组合子×4 + 计数器组合子 + MDL判据 + 精确算术 + 预算 —— 无家族卡、无遍历表")
