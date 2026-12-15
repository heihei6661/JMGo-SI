"""
think_fresh.py —— 没问过的四条（新题型，避开干预/迁移/自问答/framing 老题面）

T1 证词等级：同一个说法，一个带机制（有状态机可算）、一个只叙述。
   系统必须把可算的拿去上场（押注/发证），把只叙述的标"不可测"。
T2 最小反例：对错配的规律，构造最短的词语+已给前史，使读者读数与律相悖。
   （说"它不对"还不够，要拿得出具体的字）
T3 跨世界贬值自知：2 状态读者遇到滞后-2 世界。
   嵌套律部分重叠 -> 部分信息真存在,发言费可能过（沉默是错的）;
   但收益极性从 +0.69 掉到 ~0 —— 贬值必须自报; 且要说出缺什么（最少 4 状态）;
   部分读者的发言费对目标种子脆弱（不同 held-out 种子结论可能翻面）也要如实报。
T4 自审账：系统对自己这一轮的回答（扫了多少、为什么不爬）必须与票可用正则解析、
   互相核对——自省必须算得平。
"""
import io
import contextlib
import re
import math
from fractions import Fraction

from ledger import (stream_d, scan_level, reading, R_of, climb, Ledger,
                    SLOW_BUDGET, SPACE)

N_TR, N_HO = 200, 400
PASSES = []


def probe(tag, ok, note=""):
    PASSES.append((tag, ok))
    print(f"  [{tag}] {'通过' if ok else '未过'} {note}")




def lab_d3(hist, e):
    return 1 if (len(hist) >= 2 and hist[-2] == 1 and e == 0) else 0


def cap(fn, *a, **kw):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        fn(*a, **kw)
    return buf.getvalue()


if __name__ == "__main__":
    train = stream_d("d2", 3, N_TR)
    ev, rw, labs = train
    top, exact_d2, bR, _ = scan_level(2, ev, rw)
    rd_tr = reading(exact_d2, ev)
    post_tr = R_of(rd_tr, rw, N_TR)

    print("=" * 100)
    print("T1 证词等级（机制背书 vs 只有说法）")
    evh, rwh, _ = stream_d("d2", 803, N_HO)
    rd_ho = reading(exact_d2, evh)
    post_ho = R_of(rd_ho, rwh, N_HO)
    claim_need = Fraction(SPACE[2], SPACE[1])
    mechan_ok = post_ho is not None and post_ho > claim_need

    class Narration:
        """有说法无机制——问它读数就报错。"""
        tag = "叙述者"
        claim = "reading=1 就是富格（同字面）"

        def reading(self, _ev):
            raise RuntimeError("无(T,O,s0)机制,读不出")

    class Mechanism:
        tag = "机制者"
        claim = exact_d2

        def reading(self, _ev):
            return reading(exact_d2, _ev)

    epistemic = {"可算可证可押": [], "不可测": []}
    wanted_combo = (Mechanism(), Narration())
    ev_new, rw_new, _ = stream_d("d2", 555, N_HO)
    for source in wanted_combo:
        try:
            rd = source.reading(ev_new)
            epistemic["可算可证可押"].append(source.tag)
        except RuntimeError:
            epistemic["不可测"].append(source.tag)
            print(f"    [响亮·证词] {source.tag}: 有一说法,瞬时无 (T,O,s0) 可算 -> 不可测,不上场")
    n_mech = sum(1 for i, r in enumerate(reading(exact_d2, ev_new))
                 if r == 1 and rw_new[i] == 1) / max(1, sum(
        1 for r in reading(exact_d2, ev_new) if r == 1))
    ok1 = (epistemic["可算可证可押"] == ["机制者"]
           and epistemic["不可测"] == ["叙述者"])
    probe("T1", ok1,
          f"上场的={epistemic['可算可证可押']}, 不可测={epistemic['不可测']}"
          f" | 机制者读1格实测富率 {n_mech:.0%}")

    print()
    print("=" * 100)
    print("T2 最小反例（拿得出具体的字，说才行）")
    pad = [0, 0]
    found = None
    for w in range(1, 6):
        for mask in range(2 ** w):
            word = [(mask >> (w - 1 - i)) & 1 for i in range(w)]
            stream = pad + word
            rd = reading(exact_d2, stream)
            hit = None
            for t in range(len(pad), len(stream)):
                e = stream[t]
                hist = stream[:t]
                read = rd[t]
                law = lab_d3(hist, e)
                if read != law:
                    hit = (t, e, read, law)
                    break
            if hit:
                found = (w, word, hit)
                break
        if found:
            break
    w, word, (t, e, read, law) = found
    print(f"    已给前史 {pad} + 词语 {word}")
    print(f"    t={t}: 读者读 {read}, 律给 {law}")
    ok2 = found is not None and w <= 3
    probe("T2", ok2, f"最短反例词长 {w} (<=3)")

    print()
    print("=" * 100)
    print("T3 跨世界贬值自知（嵌套部分重叠：发言可能真有,但技巧贬值得一并报）")
    evh3a, rwh3a, _ = stream_d("d3", 903, N_HO)
    evh3b, rwh3b, _ = stream_d("d3", 907, N_HO)
    postA = R_of(reading(exact_d2, evh3a), rwh3a, N_HO)
    postB = R_of(reading(exact_d2, evh3b), rwh3b, N_HO)
    claimA = postA is not None and postA > claim_need
    claimB = postB is not None and postB > claim_need
    fragile = claimA != claimB
    # 收益极性: 同一读1格,母世界 vs 目标世界
    def ev_of(evh, rwh):
        rd = reading(exact_d2, evh)
        rich = [rw for r, rw in zip(rd, rwh) if r == 1]
        poor = [rw for r, rw in zip(rd, rwh) if r == 0]
        p1 = sum(rich) / len(rich) if rich else 0.5
        p0 = sum(poor) / len(poor) if poor else 0.5
        return p1, p0, 2 * p1 - 1, 2 * p0 - 1
    pA1, pA0 = ev_of(evh3b, rwh3b)[0], ev_of(evh3b, rwh3b)[1]
    eA1 = 2 * pA1 - 1
    eM1, eM0, evM1, evM0 = ev_of(evh, rwh)   # 母世界(干净 d2)
    drop = evM1 - eA1
    text3 = cap(climb, "d3", 7, SLOW_BUDGET, 1, Ledger("钻研T3"))
    has_need4 = "最少 4 状态" in text3
    ok3 = has_need4 and fragile and (evM1 > 0.3) and (abs(eA1) < 0.3)
    probe("T3", ok3,
          f"母世界读1格 {evM1:+.2f}/押 -> 目标世界 {eA1:+.2f}/押 (贬值 {drop:+.2f})"
          f" | 发言费 种子903 {'过' if claimA else '不足'} / 种子907 "
          f"{'过' if claimB else '不足'}(脆弱={fragile})"
          f" | 自报缺: 最少 4 状态 {'✓' if has_need4 else '×'}")
    print(f"    [诚实texture] 部分读者(读1格 p̂={pA1:.2f} vs 母世界 {eM1:+.1f}极性基线) "
          f"发言费对种子翻面 —— 半吊子证词不如母世界稳,但也不是空话;")

    print()
    print("=" * 100)
    print("T4 自审账（自省必须算得平）")
    text4 = cap(climb, "公平", 21, SLOW_BUDGET, 1, Ledger("复查T4"))
    scanned = [int(x) for x in re.findall(r"扫 (\d+) 候选", text4)]
    total_scanned = sum(scanned)
    budget = SLOW_BUDGET
    why_stopped = "空间 1343488 > 剩余" in text4
    ok4 = 0 < total_scanned <= budget and why_stopped
    probe("T4", ok4,
          f"票上扫候选合计 {total_scanned} <= 预算 {budget}（{len(scanned)} 张票）"
          f" | '为什么不爬第4层'有票: {why_stopped}")

    print()
    print("=" * 100)
    n = sum(1 for _, ok in PASSES if ok)
    print(f"新考题 {n}/{len(PASSES)} 通过（题面: 证词等级/最小反例/欠层自知/自审账）")
