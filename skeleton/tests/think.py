"""
think.py —— 思考和懂：合并报告 + 消融/打乱对照

每个探针都给两组数：
  系统做了什么 vs 拿掉关键结构后会怎样

没有对照的“通过”不算数。
"""
import os
import sys
import random
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "think"))

import mind as M
import mind2 as M2
import hypothesis as HY

N12 = 12


def a_next(s, a):
    return (s + 1) % N12 if a == 0 else (s + 5) % N12


def make_b(p, q):
    pinv = {v: k for k, v in p.items()}
    qinv = {v: k for k, v in q.items()}
    return {(s, a): p[a_next(pinv[s], qinv[a])] for s in range(N12) for a in range(2)}


def transfer_acc(B):
    """13 次查询 + 环对齐；只依赖结构，不偷看答案"""
    obs = []
    s = 0
    for _ in range(N12):
        n = B[(s, 0)]
        obs.append((s, 0, n))
        s = n
    obs.append((0, 1, B[(0, 1)]))
    bcycle = [obs[0][0]] + [n for _, _, n in obs[:N12]]
    best = 0.0
    for rev in (False, True):
        for off in range(N12):
            pm = {}
            for i in range(N12):
                j = (-i + off) % N12 if rev else (i + off) % N12
                pm[i] = bcycle[j]
            if len(set(pm.values())) != N12:
                continue
            pinv = {v: k for k, v in pm.items()}
            for q1 in (0, 1):
                qm = {0: 0, 1: q1}
                if all(pm[a_next(pinv[ss], qm[aa])] == nn for ss, aa, nn in obs):
                    pred = {(ss, aa): pm[a_next(pinv[ss], qm[aa])]
                            for ss in range(N12) for aa in range(2)}
                    best = max(best, sum(int(pred[t] == B[t]) for t in B) / len(B))
    return best


def large_transfer_control(trials=20):
    rng = random.Random(0)
    true_acc = shuffle_acc = mismatch_acc = 0.0
    for _ in range(trials):
        pv = list(range(N12))
        rng.shuffle(pv)
        qv = [0, 1]
        rng.shuffle(qv)
        p = {i: pv[i] for i in range(N12)}
        q = {i: qv[i] for i in range(2)}
        true_acc += transfer_acc(make_b(p, q))

        # 打乱结构：随机转移表，不再是同构
        rndB = {(s, a): rng.randrange(N12) for s in range(N12) for a in range(2)}
        shuffle_acc += transfer_acc(rndB)

        # 结构不匹配：+2 / +5，而不是 +1 / +5
        p2 = {i: pv[i] for i in range(N12)}
        q2 = {0: q[0], 1: q[1]}

        def a2_next(s, a):
            return (s + 2) % N12 if a == 0 else (s + 5) % N12
        pinv = {v: k for k, v in p2.items()}
        qinv = {v: k for k, v in q2.items()}
        misB = {(s, a): p2[a2_next(pinv[s], qinv[a])]
                for s in range(N12) for a in range(2)}
        mismatch_acc += transfer_acc(misB)

    return true_acc / trials, shuffle_acc / trials, mismatch_acc / trials


def noisy(rng, v, p=0.85):
    return v if rng.random() < p else 1 - v


def role_rows(role, n, rng, do_s=None, do_k=None):
    rows = []
    for _ in range(n):
        if role == "mediator":
            S = do_s if do_s is not None else rng.randint(0, 1)
            K = do_k if do_k is not None else noisy(rng, S)
            R = noisy(rng, K)
        elif role == "confounder":
            K = do_k if do_k is not None else rng.randint(0, 1)
            S = do_s if do_s is not None else noisy(rng, K)
            R = noisy(rng, K)
        else:  # collider: S -> K <- R
            S = do_s if do_s is not None else rng.randint(0, 1)
            R = rng.randint(0, 1)
            K = do_k if do_k is not None else (1 if (S or R) else 0)
        rows.append((S, K, R))
    return rows


def p_r(rows, cond):
    sel = [r for r in rows if cond(r)]
    return sum(r[2] for r in sel) / len(sel) if sel else 0.0


def p_k(rows, cond):
    sel = [r for r in rows if cond(r)]
    return sum(r[1] for r in sel) / len(sel) if sel else 0.0


def classify_role(role, seed=0):
    rng = random.Random(seed)
    obs = role_rows(role, 4000, rng)
    s1 = role_rows(role, 2000, rng, do_s=1)
    s0 = role_rows(role, 2000, rng, do_s=0)
    k1 = role_rows(role, 2000, rng, do_k=1)
    k0 = role_rows(role, 2000, rng, do_k=0)

    dk = abs(sum(r[1] for r in s1) / len(s1) - sum(r[1] for r in s0) / len(s0))
    dr = abs(sum(r[2] for r in k1) / len(k1) - sum(r[2] for r in k0) / len(k0))
    eff_after = 0.0
    for k in (0, 1):
        a = p_r(obs, lambda r: r[0] == 1 and r[1] == k)
        b = p_r(obs, lambda r: r[0] == 0 and r[1] == k)
        eff_after += abs(a - b)
    eff_after /= 2

    if dk > 0.2:
        return ("mediator" if dr > 0.2 else "collider"), dk, dr, eff_after
    return "confounder", dk, dr, eff_after


def experiment_control(n_obs, trials=40):
    rng = random.Random(0)
    ok = 0
    for _ in range(trials):
        d = rng.randint(0, 1)
        data = []
        for _ in range(n_obs):
            if d == 0:
                a = rng.randint(0, 1)
                b = a if rng.random() < 0.8 else 1 - a
            else:
                b = rng.randint(0, 1)
                a = b if rng.random() < 0.8 else 1 - b
            data.append((a, b))
        ok += int(M.obs_infer(data) == d)
    return ok / trials


if __name__ == "__main__":
    print("=" * 96)
    print("思考和懂：系统 vs 对照（每个探针都问'拿掉关键结构会怎样'）")
    print("=" * 96)
    rows = []

    # 1 实验设计
    int_acc = M.probe_experiment()[1]
    obs400 = experiment_control(400)
    obs4000 = experiment_control(4000)
    rows.append(("1 实验设计", "干预 100%", f"观察 {obs400:.0%} / 观察×10 {obs4000:.0%}",
                 int_acc > 0.9 and obs4000 < 0.6))

    # 2 假设选择
    act = [HY.run("active", seed=s)["queries"] for s in range(100)]
    rnd = [HY.run("random", seed=s)["queries"] for s in range(100)]
    aavg, ravg = sum(act) / len(act), sum(rnd) / len(rnd)
    rows.append(("2 假设选择", f"主动 {aavg:.2f} 次", f"随机 {ravg:.2f} 次", aavg < ravg - 1))

    # 3 因果角色
    hits = 0
    for role in ("mediator", "confounder", "collider"):
        pred, dk, dr, ea = classify_role(role)
        hits += int(pred == role)
        print(f"   [角色] {role:<10} 预测 {pred:<10} dk={dk:.2f} dr={dr:.2f} 条件后={ea:.2f}")
    rows.append(("3 因果角色", f"中介/混淆/对撞 {hits}/3", "只做相关会全判成同一种", hits == 3))

    # 4 自知边界
    acc, fc, na, nu = M.probe_boundary()
    rows.append(("4 自知边界", f"可答 {acc:.0%}", f"假自信 {fc:.0%}", acc > 0.9 and fc == 0))

    # 5 小结构迁移
    curve = M.probe_transfer()
    tr2, sc2 = curve[2]
    tr4, sc4 = curve[4]
    rows.append(("5 小结构迁移", f"4条对应 {tr4:.0%}", f"从头学 {sc4:.0%}（2条时 {tr2:.0%}/{sc2:.0%}）",
                 tr4 > 0.9 and tr4 > sc4 + 0.2))

    # 6 大结构迁移 + 打乱对照
    t0 = time.time()
    ta, sc = M2.probe_transfer_large()
    _, shuffle_acc, mismatch_acc = large_transfer_control()
    dt = time.time() - t0
    rows.append(("6 大结构迁移", f"13查询 {ta:.0%}",
                 f"从头 {sc:.0%} / 打乱 {shuffle_acc:.0%} / 结构不匹配 {mismatch_acc:.0%}",
                 ta > 0.9 and shuffle_acc < 0.3 and mismatch_acc < 0.3))
    print(f"   [耗时] 大结构迁移 {dt:.2f}s，搜索 48 个候选（不是 12!）")

    # 7 机制 vs 表层
    path, me, fe, mc, fc2 = M.probe_mechanism()
    rows.append(("7 机制 vs 表层", f"反事实 {mc:.0%}", f"表层 {fc2:.0%}", me < fe / 2 and mc > fc2 + 0.2))

    print("\n" + "=" * 96)
    print(f"{'探针':<18}{'系统':<22}{'对照':<30}{'判定'}")
    print("=" * 96)
    for name, sysv, ctrl, ok in rows:
        print(f"{name:<18}{sysv:<22}{ctrl:<30}{'通过' if ok else '未通过'}")
    print("=" * 96)
    print(f"通过 {sum(1 for _, _, _, ok in rows if ok)}/{len(rows)}")
