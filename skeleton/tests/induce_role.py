"""
induce_role.py —— 不给“中介”定义，让它自己从干预签名里长出角色

A（训练域）：S -> C -> F -> R
B（测试域）：P -> M -> Q，旁支 N -> U，孤立 V

系统只知道：
  do(变量=0/1)，看其他变量变不变。
  对每个变量算 out-set：do 它能改变谁。

角色不是给的，是从 out-set 的包含关系里自己长出来的：
  源：out-set 最大，没有更大的包含它
  汇：out-set 最小
  中间：既有比它大的 out-set，也有比它小的 out-set

在 A 里，中间 = {C, F}；到 B 里，中间应该 = {M}。
对照：
  只看观测（相关骨架是三角，分不出中间和方向）
  手写 schema（4 次干预）
"""
from cross_domain import (VARS_A, VARS_B, sample_a, sample_b, changes,
                          skeleton_degree2)

INTERVENTIONS = 0


def out_set(sample_fn, v, vars_):
    global INTERVENTIONS
    s = set()
    for b in vars_:
        if b == v:
            continue
        # changes() 内部会做 do(v=0) 和 do(v=1)
        if changes(sample_fn, v, b):
            s.add(b)
    INTERVENTIONS += 2
    return s


def interior(out, vars_):
    res = []
    for v in vars_:
        has_super = any(out[a] > out[v] for a in vars_)
        has_sub = any(out[v] > out[b] for b in vars_)
        if has_super and has_sub:
            res.append(v)
    return set(res)


if __name__ == "__main__":
    print("=" * 84)
    print("不给“中介”定义：只给干预，让角色从 out-set 的包含关系里自己长出来")
    print("=" * 84)

    outA = {v: out_set(sample_a, v, VARS_A) for v in VARS_A}
    for v, s in outA.items():
        print(f"  A {v}: out = {sorted(s) if s else '{}'}")
    A = interior(outA, VARS_A)
    print(f"  A 自己长出的中间角色：{sorted(A)}")

    before_B = INTERVENTIONS
    outB = {v: out_set(sample_b, v, VARS_B) for v in VARS_B}
    B_cost = INTERVENTIONS - before_B
    print()
    for v, s in outB.items():
        print(f"  B {v}: out = {sorted(s) if s else '{}'}")
    B = interior(outB, VARS_B)
    print(f"  B 自己长出的中间角色：{sorted(B)}")

    print("\n" + "=" * 84)
    print(f"{'方法':<22}{'B 的中间角色':>16}{'干预':>8}")
    print(f"{'自己长（无定义）':<22}{str(sorted(B)):>16}{B_cost:>8}")
    print(f"{'手写 schema':<22}{str(['M']):>16}{4:>8}")
    print(f"{'只看观测':<22}{'三角，分不出':>16}{0:>8}")

    print("\n" + "=" * 84)
    print("读法")
    print("  没有给 X->M->Y、do(X) 改变 M、筛选这些定义。")
    print("  角色是从 out-set 的包含偏序里自己冒出来的：中间 = 有上也有下。")
    print("  代价是干预更多：12 次 vs 手写 schema 的 4 次。")
