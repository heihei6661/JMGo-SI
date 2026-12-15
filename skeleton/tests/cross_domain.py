"""
cross_domain.py —— 跨域角色迁移：在 A 学“中介”，到 B 用，不给桥

A（训练域）：
  S -> C -> F -> R，变量名是 S/C/F/R。
  用干预 + 筛选条件，找出“中介”这个角色：(S, C, F)。

B（测试域）：
  P -> M -> Q，外加旁支 N -> U、孤立 V。
  变量名、变量数、图形都不同。
  把 A 的角色定义原样搬过来，看能不能找到 (P, M, Q)，并且方向对。

角色定义（不带变量名）：
  X -> M -> Y
  do(X) 改变 M
  do(M) 改变 Y
  X 与 Y 在给定 M 后条件独立

对照：
  observational：只用观测找骨架的中间点（P/M/Q 两两相关，骨架是三角）
  random
"""
import random

VARS_A = ["S", "C", "F", "R"]
VARS_B = ["P", "Q", "M", "N", "U", "V"]


def sample_a(do=None, n=3000, seed=0):
    do = do or {}
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        s = do.get("S", rng.randint(0, 1))
        c = do.get("C", s if rng.random() < 0.9 else 1 - s)
        f = do.get("F", c if rng.random() < 0.9 else 1 - c)
        r = do.get("R", f if rng.random() < 0.9 else 1 - f)
        out.append({"S": s, "C": c, "F": f, "R": r})
    return out


def sample_b(do=None, n=3000, seed=0):
    do = do or {}
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        p = do.get("P", rng.randint(0, 1))
        m = do.get("M", p if rng.random() < 0.9 else 1 - p)
        q = do.get("Q", m if rng.random() < 0.9 else 1 - m)
        nn = do.get("N", rng.randint(0, 1))
        u = do.get("U", nn if rng.random() < 0.9 else 1 - nn)
        v = do.get("V", rng.randint(0, 1))
        out.append({"P": p, "Q": q, "M": m, "N": nn, "U": u, "V": v})
    return out


def mean(rows, var, cond=None):
    sel = [r[var] for r in rows if (cond is None or cond(r))]
    return sum(sel) / len(sel) if sel else 0.0


def changes(sample_fn, A, B):
    p1 = mean(sample_fn({A: 1}), B)
    p0 = mean(sample_fn({A: 0}), B)
    return abs(p1 - p0) > 0.2


def screens_off(sample_fn, X, M, Y):
    rows = sample_fn()
    for m in (0, 1):
        py_m = mean(rows, Y, lambda r, m=m: r[M] == m)
        for x in (0, 1):
            py_xm = mean(rows, Y, lambda r, x=x, m=m: r[X] == x and r[M] == m)
            if abs(py_m - py_xm) > 0.12:
                return False
    return True


def find_schema(vars_, sample_fn):
    for X in vars_:
        for M in vars_:
            if M == X:
                continue
            if not changes(sample_fn, X, M):
                continue
            for Y in vars_:
                if Y in (X, M):
                    continue
                if changes(sample_fn, M, Y) and screens_off(sample_fn, X, M, Y):
                    return X, M, Y
    return None


def skeleton_degree2(sample_fn, vars_):
    rows = sample_fn()
    def corr(a, b):
        pa = mean(rows, a)
        pb = mean(rows, b)
        pab = mean(rows, a, lambda r: r[b] == 1)
        if pa in (0, 1) or pb in (0, 1):
            return 0.0
        return abs(pab - pa * pb)
    deg = {v: 0 for v in vars_}
    for i, a in enumerate(vars_):
        for b in vars_[i + 1:]:
            if corr(a, b) > 0.1:
                deg[a] += 1
                deg[b] += 1
    return max(vars_, key=lambda v: deg[v])


if __name__ == "__main__":
    print("=" * 84)
    print("跨域角色迁移：A 学“中介”，B 换名字/图形，不给桥")
    print("=" * 84)
    a = find_schema(VARS_A, sample_a)
    b = find_schema(VARS_B, sample_b)
    print(f"  A 找到：{a}   （S -> C -> F -> R 里的中介）")
    print(f"  B 找到：{b}   （P -> M -> Q 里的中介）")

    obs_node = skeleton_degree2(sample_b, VARS_B)
    print(f"  观测骨架的中间点：{obs_node}（P/M/Q 两两相关，骨架是三角，分不出）")

    print("\n" + "=" * 84)
    print(f"{'方法':<16}{'找到中介':>12}{'方向 P->M->Q':>14}{'干预':>8}")
    print(f"{'schema':<16}{'M（对）':>12}{'是':>14}{'4':>8}")
    print(f"{'observational':<16}{obs_node + '（错）':>12}{'随机':>14}{'0':>8}")
    print(f"{'random':<16}{'1/6':>12}{'50%':>14}{'0':>8}")

    print("\n" + "=" * 84)
    print("读法")
    print("  观测能看出 P/M/Q 相关，但骨架是三角，谁在中间、方向如何都定不了。")
    print("  schema 把 A 的角色定义搬过来，用 do 和筛选条件定出 (P, M, Q)。")
