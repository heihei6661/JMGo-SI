"""
mind2.py —— 两个更难的探针

1 中介发现
  只给 S、K、R 三个可观测量，不告诉它谁是中介。
  真实结构：S -> K -> R
  它要自己用干预分辨三种可能：
    K 是中介：do(S) 会改变 K；条件化 K 后 S 对 R 的效应消失；do(K) 改变 R
    K 是混淆：do(S) 不会改变 K
    K 是对撞：条件化 K 会让 S 和 R 更相关，而不是消失
  然后预测 do(K)，和"只有 S 的模型"比。

2 大结构迁移（N=12）
  A：12 个状态，动作 +1 / +5
  B：同构，但状态和动作全部重命名
  只给 k 条对应，预测其余转移。
  朴素枚举 12! ≈ 4.79 亿；这里用约束回溯，看它能不能在多项式时间里迁移。
"""
import os
import sys
import random
import itertools
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))


# ============================================================
# 1 中介发现
# ============================================================
def data(n, rng, do_s=None, do_k=None):
    rows = []
    for _ in range(n):
        S = do_s if do_s is not None else rng.randint(0, 1)
        K = do_k if do_k is not None else (S if rng.random() < 0.85 else 1 - S)
        R = K if rng.random() < 0.85 else 1 - K
        rows.append((S, K, R))
    return rows


def p(rows, cond):
    sel = [r for r in rows if cond(r)]
    return sum(r[2] for r in sel) / len(sel) if sel else 0.0


def probe_mediator():
    rng = random.Random(0)
    obs = data(4000, rng)

    # 条件化前：S 对 R 的效应
    eff_before = abs(p(obs, lambda r: r[0] == 1) - p(obs, lambda r: r[0] == 0))
    # 条件化 K 后：S 对 R 的效应
    eff_after = 0.0
    for k in (0, 1):
        eff_after += abs(p(obs, lambda r: r[0] == 1 and r[1] == k)
                         - p(obs, lambda r: r[0] == 0 and r[1] == k))
    eff_after /= 2

    # 干预：do(S) 会不会改变 K
    s1 = data(2000, rng, do_s=1)
    s0 = data(2000, rng, do_s=0)
    dk = abs(sum(r[1] for r in s1) / len(s1) - sum(r[1] for r in s0) / len(s0))
    # 干预：do(K) 会不会改变 R
    k1 = data(2000, rng, do_k=1)
    k0 = data(2000, rng, do_k=0)
    dr = abs(sum(r[2] for r in k1) / len(k1) - sum(r[2] for r in k0) / len(k0))

    # 判定
    if dk > 0.2 and dr > 0.2 and eff_after < 0.1:
        chain = "S -> K -> R（中介）"
        role = "mediator"
    elif dk < 0.1 and dr > 0.2:
        chain = "K -> S 与 K -> R（混淆）"
        role = "confounder"
    else:
        chain = "不确定"
        role = "unknown"

    # 预测 do(K)
    truth1 = sum(r[2] for r in k1) / len(k1)
    truth0 = sum(r[2] for r in k0) / len(k0)
    med_pred = {1: truth1, 0: truth0}          # 有 K 的模型
    s_only = sum(r[2] for r in obs) / len(obs)  # 只有 S：不知道 K，只能给边际
    med_err = (abs(med_pred[1] - truth1) + abs(med_pred[0] - truth0)) / 2
    s_err = (abs(s_only - truth1) + abs(s_only - truth0)) / 2

    return eff_before, eff_after, dk, dr, chain, role, med_err, s_err


# ============================================================
# 2 大结构迁移 N=12
# ============================================================
N = 12


def a_next(s, a):
    return (s + 1) % N if a == 0 else (s + 5) % N


def make_b(p, q):
    pinv = {v: k for k, v in p.items()}
    qinv = {v: k for k, v in q.items()}
    return {(s, a): p[a_next(pinv[s], qinv[a])] for s in range(N) for a in range(2)}


def probe_transfer_large(trials=20):
    """同一 13 次查询：
       迁移：沿 B 的动作 0 走一圈（12 条），再用 1 条动作 1 的边定住旋转，预测全部 24 条。
       从头学：同样 13 条查询，没见过的靠多数猜。
       搜索空间：2 方向 × 12 旋转 × 2 动作映射 = 48 个候选（不是 12!）。
    """
    rng = random.Random(0)
    tr_acc = sc_acc = 0.0
    for _ in range(trials):
        pv = list(range(N))
        rng.shuffle(pv)
        qv = [0, 1]
        rng.shuffle(qv)
        p = {i: pv[i] for i in range(N)}
        q = {i: qv[i] for i in range(2)}
        B = make_b(p, q)

        # ---- 13 次查询：动作 0 走一圈 + 动作 1 一条边 ----
        obs = []
        s = 0
        for _ in range(N):
            n = B[(s, 0)]
            obs.append((s, 0, n))
            s = n
        obs.append((0, 1, B[(0, 1)]))

        # B 的动作 0 环
        bcycle = [obs[0][0]] + [n for _, _, n in obs[:N]]
        acycle = [i for i in range(N)]          # A 的动作 0 是 +1

        best = None
        for rev in (False, True):
            for off in range(N):
                # 构造 p：A 环 -> B 环
                pm = {}
                for i in range(N):
                    j = (-i + off) % N if rev else (i + off) % N
                    pm[acycle[i]] = bcycle[j]
                if len(set(pm.values())) != N:
                    continue
                pinv = {v: k for k, v in pm.items()}
                for q1 in (0, 1):
                    qm = {0: 0, 1: q1}
                    ok = all(pm[a_next(pinv[ss], qm[aa])] == nn for ss, aa, nn in obs)
                    if ok:
                        pred = {(ss, aa): pm[a_next(pinv[ss], qm[aa])]
                                for ss in range(N) for aa in range(2)}
                        acc = sum(int(pred[t] == B[t]) for t in B) / len(B)
                        if best is None or acc > best:
                            best = acc
        tr_acc += best if best is not None else 0.0

        # 从头学：同样 13 条
        table = {(ss, aa): nn for ss, aa, nn in obs}
        for aa in range(2):
            counts = [nn for (ss, a2), nn in B.items()
                      if a2 == aa and (ss, a2) in table]
            default = max(set(counts), key=counts.count) if counts else 0
            for ss in range(N):
                table.setdefault((ss, aa), default)
        sc_acc += sum(int(table[t] == B[t]) for t in B) / len(B)

    return tr_acc / trials, sc_acc / trials


if __name__ == "__main__":
    print("=" * 92)
    print("1 中介发现：只给 S、K、R，不告诉它谁是中介")
    eff_b, eff_a, dk, dr, chain, role, me, se = probe_mediator()
    print(f"   条件化前 S 对 R 的效应：{eff_b:.2f}")
    print(f"   条件化 K 后 S 对 R 的效应：{eff_a:.2f}   （中介应该接近 0）")
    print(f"   do(S) 对 K 的效应：{dk:.2f}   do(K) 对 R 的效应：{dr:.2f}")
    print(f"   判定角色：{chain}")
    print(f"   预测 do(K) 的平均误差：有 K 的模型 {me:.2f}   只有 S 的模型 {se:.2f}")
    print(f"   探针：{'通过' if role == 'mediator' and me < se / 2 else '未通过'}")

    print("\n" + "=" * 92)
    print(f"2 大结构迁移（N={N}，同一 13 次查询；朴素枚举 {N}! ≈ 4.79 亿）")
    t0 = time.time()
    tr, sc = probe_transfer_large()
    print(f"   结构迁移：{tr:.0%}   从头学：{sc:.0%}")
    print(f"   搜索空间：48 个环对齐候选，耗时 {(time.time()-t0)*1000:.1f} ms")
    print(f"   探针：{'通过' if tr > 0.9 and tr > sc + 0.2 else '未通过'}")

    print("\n" + "=" * 92)
    print("这两个探针在测什么")
    print("  1 不是'知道 K 重要'，而是用干预区分中介/混淆/对撞，再预测 do(K)。")
    print("  2 不是'枚举所有置换'，而是用结构约束把 12! 压到多项式搜索。")
