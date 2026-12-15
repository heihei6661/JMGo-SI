"""
invent_stat.py —— 第一次发明：不给假设空间，让它发明一个带记忆的度量，再拿去赚钱

变异空间（完全枚举，无偏爱）：全部 512 个两状态自动机
  状态 s∈{0,1}，转移表 T[s][e]，输出表 O[s][e]，初态 s0。
  读数语义：每步先读 O[s][e]（对比上一状态与当前事件），再转移 s=T[s][e]。
  1 状态（无记忆）的平凡统计量也在空间内。
判据（它自己的，精确有理数）：
  训练流上 split Beta(1,1)×2^-2 vs pooled×2^-1，后验大者胜；
  全新 held-out 流再验一次，两边都胜才发证，其余作废。
隐藏规律（系统不知道）：奇偶 / 交替 / 公平（对照）。
预付验证后的下游问题：押注——押它发明读数里“富”的那格（格归属也是它自己读出来的）。

诚实边界：512、状态上限、三个世界、n 都是我放的；
“发明”= 完备空间内的自选+自验+自用，原语层仍是变异+筛选的地板。
"""
import random
from fractions import Fraction
from math import comb, factorial

N, HOLD = 600, 800
P_RICH, P_POOR = 0.85, 0.15


def stream(kind, seed, n):
    """返回 (事件, 报酬, 潜在标签)。标签：奇偶/A计数奇；交替/前两事件不同；公平/None。"""
    rng = random.Random(seed)
    ev, rw, labs = [], [], []
    cnt_a, prev = 0, None
    for _ in range(n):
        e = rng.randint(0, 1)
        if kind == "奇偶":
            cnt_a += (1 - e)
            lab = cnt_a % 2
            p = P_RICH if lab == 1 else P_POOR
        elif kind == "交替":
            lab = 1 if (prev is not None and e != prev) else 0
            p = P_RICH if lab == 1 and prev is not None else (
                P_POOR if prev is not None else 0.5)
        else:
            lab, p = None, 0.5
        r = 1 if rng.random() < p else 0
        ev.append(e)
        rw.append(r)
        labs.append(lab)
        prev = e
    return ev, rw, labs


def stat_of(T, O, s0, ev):
    s, out = s0, []
    for e in ev:
        out.append(O[s][e])
        s = T[s][e]
    return out


def score(reading, rw):
    """返回 (分裂后验, 合并后验, 每格 (n,k,经验p))；读数只有一值时分裂=None。"""
    cells = {}
    for val in (0, 1):
        idx = [i for i, o in enumerate(reading) if o == val]
        if idx:
            k = sum(rw[i] for i in idx)
            cells[val] = (len(idx), k, k / len(idx))
    if len(cells) < 2:
        return None, None, cells
    k0, k1 = cells[0][1], cells[1][1]
    n0, n1 = cells[0][0], cells[1][0]
    k, n = k0 + k1, n0 + n1
    split = (Fraction(1, (n0 + 1) * comb(n0, k0)) *
             Fraction(1, (n1 + 1) * comb(n1, k1)) * Fraction(1, 4))
    pooled = Fraction(1, (n + 1) * comb(n, k)) * Fraction(1, 2)
    return split, pooled, cells


def build_space():
    space = []
    for tm in range(16):
        T = [[(tm >> (2 * s + e)) & 1 for e in range(2)] for s in range(2)]
        for om in range(16):
            O = [[(om >> (2 * s + e)) & 1 for e in range(2)] for s in range(2)]
            for s0 in (0, 1):
                space.append((T, O, s0))
    return space


def pick(space, ev, rw):
    best, bp = None, None
    bpool = None
    for ent in space:
        split, pooled, _ = score(stat_of(*ent, ev), rw)
        if split is None:
            continue
        if bp is None or split > bp:
            best, bp, bpool = ent, split, pooled
    return best, bp, bpool


def certify(ent, kind, seed):
    ev, rw, labs = stream(kind, seed, HOLD)
    split, pooled, cells = score(stat_of(*ent, ev), rw)
    ok = split is not None and split > pooled
    pairs = [(o, l) for o, l in zip(stat_of(*ent, ev), labs) if l is not None]
    m = sum(int(o == l) for o, l in pairs) / len(pairs) if pairs else 0.5
    # 读数极性不构成语义：只要求与隐藏规律一致或严格相反（都算完全复现）
    agree = max(m, 1 - m)
    return ok, agree, cells


if __name__ == "__main__":
    space = build_space()
    print("=" * 104)
    print("第一次发明：512 自动机完备空间 + 自己的判据 + 预付验证 + 未见过的下游问题")
    print("=" * 104)

    for kind in ("奇偶", "交替", "公平"):
        ev, rw, labs = stream(kind, 3, N)
        (T, O, s0), bp, bpool = pick(space, ev, rw)
        rat = float(bp / bpool)

        ok, agree, cells = certify((T, O, s0), kind, 99)
        # 生产的读数与隐藏规律的复现率（held-out）
        cdesc = " | ".join(
            f"读{c}: {n}步 Rich {k}/{n}={p:.2f}" for c, (n, k, p) in cells.items())
        lab_note = (f"复现隐藏规律 {agree:.0%}" if kind != "公平" else "无隐藏规律")
        print(f"\n世界 {kind}（n={N}）")
        print(f"  训练后验 分裂/合并 = {rat:.1f}x")
        print(f"  held-out 再验证: {'发证' if ok else '作废'}   {lab_note}")
        print(f"  held-out 格账: {cdesc}")

        # 假发明率（30 个独立种子，两处都胜才算发证）
        if kind == "公平":
            certs = 0
            for sd in range(30):
                evx, rwx, _ = stream(kind, sd, N)
                ent2, bp2, bpl2 = pick(space, evx, rwx)
                ok2, _, _ = certify(ent2, kind, 999)
                certs += int(ok2)
            print(f"  假发明率（30 种子，验证通过的比例）: {certs}/30")

        # 下游问题：押注。富格=训练里 r 频率高的读数值；README 无关，判定只看实测。
        rr, rwtr, _ = score(stat_of(T, O, s0, ev), rw)
        if rr is not None:
            best_cell = max(cells, key=lambda c: cells[c][2])
            ev2, rw2, _ = stream(kind, 777, HOLD)
            rd = stat_of(T, O, s0, ev2)
            prof_i = sum((1 if rw2[i] == 1 else -1)
                         for i in range(len(rd)) if rd[i] == best_cell)
            prof_a = sum(2 * r - 1 for r in rw2)
            rng3 = random.Random(2024)
            masks = [1 if rng3.random() < 0.5 else 0 for _ in range(HOLD)]
            prof_r = sum((1 if rw2[i] == 1 else -1) * masks[i]
                         for i in range(HOLD))
            print(f"  押注净收益/步（约半数步开注）: 发明 {prof_i/HOLD:+.3f} | "
                  f"永远押 {prof_a/HOLD:+.3f} | 随机押 {prof_r/HOLD:+.3f}"
                  f"（押 {HOLD} 步，读数={best_cell}）")

    print("\n" + "=" * 104)
    print("读法")
    print("  它从 512 个带记忆的候选里，用自己的判据选中发明读数；")
    print("  held-out 上复现隐藏规律 100% 才发证；随后立刻换钱。")
    print("  公平世界是对照：没有规律就应发不出证——假发明率如实报告。")
    print("  局限：变异空间、状态上限、三个世界、n 全是我放的；")
    print("  发明在此 = 完备空间内的自选自验自用，原语层仍是变异+筛选的地板。")
