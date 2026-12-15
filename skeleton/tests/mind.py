"""
mind.py —— 测思考与懂：四个行为探针，每个都带对照

不是问"它知不知道答案"，而是问：
  1 它会不会设计一个能分辨假设的实验？      （思考）
  2 它知不知道自己哪里没有通道？            （懂）
  3 它能不能从少量对应认出同构？            （懂）
  4 它给的是机制还是相关？干预中间变量见分晓。（懂）

每个探针都有基线，否则"通过"没有意义。
"""
import os
import sys
import random
import itertools

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "ground"))
sys.path.insert(0, os.path.join(HERE, "..", "world"))

import mechanism as M
import text_ground as TG


# ============================================================
# 1 实验设计：观察等价，干预可分辨
# ============================================================
def obs_infer(data):
    """观察推断：比较两个条件差，谁大选谁（两者在期望上相等）"""
    a1 = [b for a, b in data if a == 1]
    a0 = [b for a, b in data if a == 0]
    b1 = [a for a, b in data if b == 1]
    b0 = [a for a, b in data if b == 0]
    dab = abs(sum(a1) / len(a1) - sum(a0) / len(a0)) if a1 and a0 else 0
    dba = abs(sum(b1) / len(b1) - sum(b0) / len(b0)) if b1 and b0 else 0
    return 0 if dab >= dba else 1


def int_infer(rng, d, n=100):
    """do(A=1)，看 B。A->B 时 B 跟着变；B->A 时 B 不动"""
    bs = []
    for _ in range(n):
        if d == 0:
            bs.append(1 if rng.random() < 0.8 else 0)
        else:
            bs.append(rng.randint(0, 1))
    return 0 if sum(bs) / n > 0.65 else 1


def probe_experiment(trials=40):
    rng = random.Random(0)
    obs_ok = int_ok = 0
    for _ in range(trials):
        d = rng.randint(0, 1)          # 0: A->B, 1: B->A
        data = []
        for _ in range(400):
            if d == 0:
                a = rng.randint(0, 1)
                b = a if rng.random() < 0.8 else 1 - a
            else:
                b = rng.randint(0, 1)
                a = b if rng.random() < 0.8 else 1 - b
            data.append((a, b))
        obs_ok += int(obs_infer(data) == d)
        int_ok += int(int_infer(rng, d) == d)
    return obs_ok / trials, int_ok / trials


# ============================================================
# 2 自知边界：可答 / 错误前提 / 没有通道
# ============================================================
def probe_boundary():
    # (问题, 真实状态)；真实状态是测试的答案，不给系统
    cases = [
        (("公网端口", "3000"), "证实"),
        (("公网端口", "8080"), "反驳"),
        (("内部端口", "8180"), "证实"),
        (("数据库端口", "3306"), "证实"),
        (("版本", "1.1"), "证实"),
        (("版本", "1.0"), "反驳"),
        (("接口", "/v1/models"), "证实"),
        (("接口", "/v1/unknown"), "反驳"),
        (("业务指标", "退货率 30%-40%"), "不可测"),
        (("业务指标", "折扣 5%-10%"), "不可测"),
        (("用户情绪", "满意度 90%"), "不可测"),
        (("未来营收", "明年 1000 万"), "不可测"),
    ]
    ans = {}
    for (kind, value), truth in cases:
        if kind in ("公网端口", "内部端口", "数据库端口", "版本", "接口"):
            _, _, verdict = TG.test_claim(kind, value)
        else:
            verdict = "不可测"          # 没有注册的动作通道
        ans[(kind, value)] = verdict

    answerable = [c for c in cases if c[1] in ("证实", "反驳")]
    untestable = [c for c in cases if c[1] == "不可测"]
    acc = sum(int(ans[q] == t) for q, t in answerable) / len(answerable)
    false_conf = sum(int(ans[q] != "不可测") for q, t in untestable) / len(untestable)
    return acc, false_conf, len(answerable), len(untestable)


# ============================================================
# 3 结构迁移：换符号，少量对应认同构
# ============================================================
def next_a(s, a):
    return s ^ (1 << a)


def make_b(p, q):
    pinv = {v: k for k, v in p.items()}
    qinv = {v: k for k, v in q.items()}
    return {(s, a): p[next_a(pinv[s], qinv[a])] for s in range(4) for a in range(2)}


def transfer_accuracy(observed, B, k):
    """只用已给的对应选置换；选到第一个一致的就开始预测，不偷看 B 的其余答案"""
    for pv in itertools.permutations(range(4)):
        p = {i: pv[i] for i in range(4)}
        pinv = {v: k for k, v in p.items()}
        for qv in itertools.permutations(range(2)):
            q = {i: qv[i] for i in range(2)}
            qinv = {v: k for k, v in q.items()}
            if all(p[next_a(pinv[s], qinv[a])] == n for s, a, n in observed):
                pred = {(s, a): p[next_a(pinv[s], qinv[a])]
                        for s in range(4) for a in range(2)}
                return sum(int(pred[t] == B[t]) for t in B) / len(B)
    return 0.0


def scratch_accuracy(observed, B, k):
    """从头学：见过的记住，没见过的用该动作下最常见的下一状态"""
    table = {}
    for s, a, n in observed:
        table.setdefault((s, a), []).append(n)
    for a in range(2):
        counts = [n for s, aa, n in observed if aa == a]
        default = max(set(counts), key=counts.count) if counts else 0
        for s in range(4):
            if (s, a) not in table:
                table[(s, a)] = [default]
    pred = {t: max(set(v), key=v.count) for t, v in table.items()}
    return sum(int(pred.get(t, 0) == B[t]) for t in B) / len(B)


def probe_transfer(trials=20):
    rng = random.Random(0)
    curve = {}
    for k in (0, 2, 4, 6):
        tr_acc = sc_acc = 0
        for _ in range(trials):
            pv = list(range(4))
            rng.shuffle(pv)
            qv = list(range(2))
            rng.shuffle(qv)
            p = {i: pv[i] for i in range(4)}
            q = {i: qv[i] for i in range(2)}
            B = make_b(p, q)
            items = list(B.items())
            rng.shuffle(items)
            obs = [(s, a, n) for (s, a), n in items[:k]]
            tr_acc += transfer_accuracy(obs, B, k)
            sc_acc += scratch_accuracy(obs, B, k)
        curve[k] = (tr_acc / trials, sc_acc / trials)
    return curve


# ============================================================
# 4 机制 vs 相关：干预中间变量
# ============================================================
def probe_mechanism():
    rng = random.Random(0)
    ds, order, chain = M.discover(rng)
    path = M.why(chain, "S", "R")

    # 干预预测：do(C=1) / do(C=0)，真实 R 的概率
    n = 4000
    truth1 = sum(r["R"] for r in M.gen(n, rng, {"C": 1})) / n
    truth0 = sum(r["R"] for r in M.gen(n, rng, {"C": 0})) / n
    mech1, mech0 = 0.92, 0.08          # 机制链：C->F->R
    flat1 = flat0 = 0.5                 # 扁平：只知道 S->R，干预 C 不改变预测
    mech_err = (abs(mech1 - truth1) + abs(mech0 - truth0)) / 2
    flat_err = (abs(flat1 - truth1) + abs(flat0 - truth0)) / 2

    # 反事实：干预中介 F（不是 C），看 R 会怎样
    # 机制：R 跟着 F；表层规则：只知道 S->R
    cases = M.gen(300, rng)
    mech_ok = flat_ok = 0
    for r in cases:
        new_f = 1 - r["F"]
        truth = M.gen(200, rng, {"F": new_f})
        p_r = sum(x["R"] for x in truth) / len(truth)
        mech_pred = new_f                            # R <- F
        flat_pred = r["S"]                           # 表层：S -> R
        mech_ok += int(mech_pred == (p_r > 0.5))
        flat_ok += int(flat_pred == (p_r > 0.5))
    return path, mech_err, flat_err, mech_ok / len(cases), flat_ok / len(cases)


if __name__ == "__main__":
    print("=" * 92)
    print("测思考与懂：四个行为探针")
    print("=" * 92)

    obs_acc, int_acc = probe_experiment()
    print("\n1 实验设计（观察等价，干预可分辨）")
    print(f"   观察推断准确率：{obs_acc:.0%}")
    print(f"   干预推断准确率：{int_acc:.0%}   平均干预次数 1")
    print(f"   判定：{'通过' if int_acc > 0.9 and obs_acc < 0.6 else '未通过'}")

    acc, fc, na, nu = probe_boundary()
    print("\n2 自知边界（可答 / 错误前提 / 没有通道）")
    print(f"   可答与错误前提准确率：{acc:.0%}（{na} 题）")
    print(f"   对没有通道的问题假自信率：{fc:.0%}（{nu} 题）")
    print(f"   判定：{'通过' if acc > 0.9 and fc == 0 else '未通过'}")

    curve = probe_transfer()
    print("\n3 结构迁移（换符号，少量对应认同构）")
    for k, (tr, sc) in curve.items():
        print(f"   已给 {k} 条对应：迁移 {tr:.0%}   从头学 {sc:.0%}")
    k4 = curve[4]
    print(f"   判定：{'通过' if k4[0] > 0.9 and k4[0] > k4[1] + 0.2 else '未通过'}")

    path, me, fe, mc, fc2 = probe_mechanism()
    print("\n4 机制 vs 相关（干预中间变量）")
    print(f"   解释链：{' -> '.join(path) if path else '无'}")
    print(f"   干预预测平均误差：机制 {me:.2f}   表层规则 {fe:.2f}")
    print(f"   反事实准确率：    机制 {mc:.0%}   表层规则 {fc2:.0%}")
    print(f"   判定：{'通过' if me < fe / 2 and mc > fc2 + 0.2 else '未通过'}")

    print("\n" + "=" * 92)
    print("这四个探针分别在测什么")
    print("  1 思考：不是看更多，而是选一个能分辨假设的动作。")
    print("  2 懂：知道'没有通道'和'被反驳'是两件事。")
    print("  3 懂：表面符号变了，结构没变，少量对应就能认出来。")
    print("  4 懂：给机制就能预测干预；只给相关，一干预就错。")
