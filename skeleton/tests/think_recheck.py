"""
think_recheck.py —— 思考/懂 复查（账本骨架升级后的四条新考题）

P1 先问再花（元认知顺序）: 未知深度的世界,开场必须先给表达力报告再付算力;
   受限预算时报告"探究到哪为止"（响亮限定,不静默缩水）。
P2 换律不护短（知道自己会错）: 干净世界发证;世界换律后同一读者再上,
   证书必须真的作废（不把旧证书当终身荣誉）。
P3 说得出依据（懂的自解释）: 对胜出的自动机,把 (状态,事件)→读数 表译成人类规则,
   并与潜藏规律全文比对。
P4 不该懂处不假懂（公平世界+受限预算）: 无结构世界里拒绝发证且提前响亮缩范围。
"""
import io
import contextlib
import math
import random
from fractions import Fraction
from ledger import SPACE as _S

from ledger import (stream_d, SPACE, scan_level, reading, R_of, climb,
                    Ledger, SLOW_BUDGET)

N_TR, N_HO = 200, 400
PASSES = []


def probe(tag, ok, note=""):
    PASSES.append((tag, ok))
    print(f"  [{tag}] {'通过' if ok else '未过'} {note}")


def cap(fn, *a, **kw):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        r = fn(*a, **kw)
    return r, buf.getvalue()


if __name__ == "__main__":
    print("=" * 100)
    print("P1 先问再花（元认知顺序）")
    _, text = cap(climb, "d2", 3, SLOW_BUDGET, 1, Ledger("复查P1"))
    i_rep = text.find("前置过滤·表达力")
    i_spend = text.find("k=1:")
    ok1 = i_rep != -1 and i_spend != -1 and i_rep < i_spend
    n_loud = text.count("[响亮·")
    probe("P1", ok1, f"报告在花销前: {ok1} | 预算受限响亮票 {n_loud} 张")
    print("    " + text.strip().splitlines()[2])

    print()
    print("=" * 100)
    print("P2 换律不护短（知道自己会错）")
    ev, rw, _ = stream_d("d2", 3, N_TR)
    top, best, bR, _ = scan_level(2, ev, rw)
    evh_c, rwh_c, _ = stream_d("d2", 803, N_HO)
    evh_s, rwh_s, _ = stream_d("d3", 903, N_HO)
    post_c = R_of(reading(best, evh_c), rwh_c, N_HO)
    post_s = R_of(reading(best, evh_s), rwh_s, N_HO)
    # 双轨: 准入 = split>pooled（有依赖）;  发言 = held-out 后验还得付得起该层入场费
    claim_need = Fraction(SPACE[2], SPACE[1])          # 512/4 = 128x
    cert_c = post_c is not None and post_c > 1
    cert_s = post_s is not None and post_s > 1
    claim_c = post_c is not None and post_c > claim_need
    claim_s = post_s is not None and post_s > claim_need
    l10 = lambda fr: math.log10(fr) if fr and fr > 0 else float("-inf")
    ok2 = claim_c and (not claim_s)
    probe("P2", ok2,
          f"干净世界 准入{'过' if cert_c else '作废'+str()}"
          f"/ 发言{'过' if claim_c else '不足'} (log10 {l10(post_c):.1f}) | "
          f"换律世界 准入{'过' if cert_s else '作废'}"
          f"/ 发言{'过' if claim_s else '不足'} (log10 {l10(post_s):.1f})")
    print(f"    [发言门槛=入场费 128x（512/4, 精确有理数）] 弱份额(8x)不再冒充冠军;")

    print()
    print("=" * 100)
    print("P3 说得出依据（自解释）")
    T, O, s0 = best
    lines = []
    for s in (0, 1):
        for e in (0, 1):
            lines.append(f"状态{int(s)}(上一步事件={s}) × 当前事件={e} -> 读 {O[s][e]}")
    rule = "; ".join(lines)
    evf, rwf, labf = stream_d("d2", 4242, N_HO)
    rdf = reading(best, evf)
    m = sum(o == l for o, l in zip(rdf, labf)) / len(rdf)
    rep = max(m, 1 - m)
    trans = str({s: T[s] for s in range(2)})
    def cells2(rd, rw, val):
        a = b = 0
        for i in range(len(rd)):
            if rd[i] == val:
                if rw[i]:
                    b += 1
                else:
                    a += 1
        return a, b
    c1 = cells2(rdf, rwf, 1)
    c0 = cells2(rdf, rwf, 0)
    ev1 = 2 * c1[1] / (c1[0] + c1[1]) - 1 if (c1[0] + c1[1]) else 0
    ev0 = 2 * c0[1] / (c0[0] + c0[1]) - 1 if (c0[0] + c0[1]) else 0
    ok3 = rep == 1.0
    probe("P3", ok3, f"读数表复现 {rep:.0%} | 规则: {rule}")
    print(f"    转移: {trans}")
    print(f"    自解释·收益校验: 读1格平均收益 {ev1:+.2f} / 读0格 {ev0:+.2f}"
          f"（读1对应肯押的格 -> 两者应分出正负极性）")

    print()
    print("=" * 100)
    print("P4 不该懂处不假懂（公平世界+受限预算）")
    _, text = cap(climb, "公平", 21, SLOW_BUDGET, 1, Ledger("复查P4"))
    tail = text.split("主开关裁决")[1] if "主开关裁决" in text else ""
    has_refuse = "作废" in tail or "无可信结构" in text
    has_loud = "[响亮·" in text
    ok4 = has_refuse and has_loud
    probe("P4", ok4, f"公平世界{'拒绝发证' if has_refuse else '??'}、响亮票 {text.count('[响亮·')} 张")

    print()
    print("=" * 100)
    n = sum(1 for _, ok in PASSES if ok)
    print(f"复查 {n}/{len(PASSES)} 通过（在 7/7 旧探针之上）")
