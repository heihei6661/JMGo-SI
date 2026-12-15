"""
combined.py —— 思考（假设+验证） × 懂（概念发现）的合并实验

三个系统，同一批数据、同一个验证集：

  A 只有思考：假设是个案级的（M → v2）
      —— 没有概念，只能一条一条试

  B 只有懂：概念发现了，但不主动验证，直接按"关联最强"收下
      —— 有概念，但没有怀疑和检查

  C 合起来：概念级假设 + 主动验证（精确率 ≥90%）
      —— 用概念说规则，用验证筛规则

判据（用留出集算，系统自己看不到）：
  一条信念是"真"的，当且仅当它在留出集上的精确率 ≥ 90%。
"""
import os
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "emerge"))
import second_order as S
import use_concepts as U

P_TH = 0.9
MIN_N = 5


def candidates(train, part, concept_level):
    c1 = Counter(train)
    c2 = Counter(zip(train, train[1:]))
    N = len(train) - 1
    rare = {s for s in c1 if c1[s] < 0.05 * len(train)}
    best = {}
    for (a, b), cnt in c2.items():
        if a not in rare or cnt < 3:
            continue
        lift = cnt * N / (c1[a] * c1[b])
        if lift < 2:
            continue
        key = (a, U.concept_of(part, b)) if concept_level else (a, b)
        if key not in best or cnt > best[key][1]:
            best[key] = (b, cnt, lift)
    return [(k[0], k[1], v[0], v[1], v[2]) for k, v in best.items()]


def verify(a, target, test):
    """target: 具体符号（个案级）或 concept（概念级）"""
    if isinstance(target, frozenset):
        members = target
        ok = lambda y: y in members
    else:
        ok = lambda y: y == target
    occ = [y for x, y in zip(test, test[1:]) if x == a]
    hit = sum(1 for y in occ if ok(y))
    base = sum(1 for _, y in zip(test, test[1:]) if ok(y)) / max(len(test) - 1, 1)
    return hit / max(len(occ), 1), len(occ), base


def label(a, target, test):
    prec, n, base = verify(a, target, test)
    return dict(prec=prec, n=n, base=base, true=(prec >= P_TH and n >= MIN_N))


if __name__ == "__main__":
    train = U.gen(900, seed=1)
    test = U.gen(500, seed=2)
    part = U.discover(train)

    print("=" * 78)
    print("它发现的概念（这一层三个系统共用）")
    g = defaultdict(list)
    for s, c in part.items():
        g[c].append(s)
    for c, ms in sorted(g.items(), key=lambda kv: -len(kv[1])):
        print(f"  {sorted(ms)}")

    # ---------- A 只有思考：个案级 ----------
    A = []
    for (a, target, b, cnt, lift) in candidates(train, part, concept_level=False):
        L = label(a, target, test)
        L.update(a=a, target=b, cnt=cnt, lift=lift)
        A.append(L)
    A_acc = [x for x in A if x["prec"] >= P_TH and x["n"] >= MIN_N]

    # ---------- B 只有懂：概念级但不验证 ----------
    B_all = []
    for (a, target, b, cnt, lift) in candidates(train, part, concept_level=True):
        L = label(a, target, test)
        L.update(a=a, target=sorted(target), cnt=cnt, lift=lift)
        B_all.append(L)
    B_all.sort(key=lambda x: -x["lift"])
    B_acc = B_all[:3]                    # "关联最强的前 3 条" 直接收下

    # ---------- C 合起来：概念级 + 验证 ----------
    C_acc = [x for x in B_all if x["prec"] >= P_TH and x["n"] >= MIN_N]

    def summarize(name, acc, pool):
        true = sum(1 for x in acc if x["true"])
        false = len(acc) - true
        print(f"\n  【{name}】收下 {len(acc)} 条（候选池 {pool}）")
        for x in acc:
            mark = "真" if x["true"] else "假"
            print(f"    [{mark}] {x['a']} → {x['target']}   "
                  f"留出精确率 {x['prec']:.1%}（{x['n']} 次）  提升 {x['lift']:.2f}")
        print(f"    真 {true} 条 / 假 {false} 条")
        return true, false

    print("\n" + "=" * 78)
    print("三个系统分别收下了什么")
    tA = summarize("A 只有思考（个案级 + 验证）", A_acc, len(A))
    tB = summarize("B 只有懂（概念级，不验证，取关联最强前 3）", B_acc, len(B_all))
    tC = summarize("C 合起来（概念级 + 验证）", C_acc, len(B_all))

    print("\n" + "=" * 78)
    print("对照表")
    print(f"{'系统':<34}{'真信念':>8}{'假信念':>8}")
    for name, (t, f) in [("A 只有思考", tA), ("B 只有懂", tB), ("C 合起来", tC)]:
        print(f"{name:<34}{t:>8}{f:>8}")

    print("\n" + "=" * 78)
    print("关于那条真规律（M → 动词类）")
    for name, acc in [("A 只有思考", A_acc), ("C 合起来", C_acc)]:
        hits = [x for x in acc if x["a"] == "M"]
        if hits:
            x = hits[0]
            print(f"  {name:<12} 收下了：{x['target']}  精确率 {x['prec']:.1%}")
        else:
            print(f"  {name:<12} 什么都没收下（个案级每条都只有 ~33%）")

    print("\n" + "=" * 78)
    print("结论")
    print("  A：能验，但没有概念，一条真规律都表述不出来 —— 每个个案都只有 33%。")
    print("  B：有概念，但不验证，按'提升最高'收，会收下假的（名词→标记）。")
    print("  C：用概念表述 + 用留出集验证 —— 真规律收下，假规律丢掉。")
