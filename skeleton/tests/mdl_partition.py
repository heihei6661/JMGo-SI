"""
mdl_partition.py —— 本体粒度由 MDL 一次定全：同时决定“哪几个合、哪几个分”

上一步（mdl_split.py）只判断一对变量分不合。
这一步把整个中间角色集交给它：

  每个中间变量 Mi 的签名 = (do(Mi=1) 下 Y=1 的次数 k1, do(Mi=0) 下 Y=1 的次数 k0)
  候选 = 这个集合的全部划分（5 个变量 52 种、4 个变量 15 种）
  每种划分打分（全部精确有理数，无浮点）：

    P(划分|数据) ∝ P(数据|划分) * P(划分)
    P(数据|划分) = ∏_簇 ∏_组 Beta(1,1) 边际似然 1/((n+1) C(n,k))
                  （同簇的成员把计数合并——模型假设“同一套效应分布”）
    P(划分)      = 2^(-2*簇数)   （每套参数 1 bit，每簇 2 套参数）

  取后验最大的划分。

对照：
  永远 1 簇：只在世界“全同”对
  永远各自一簇：只在世界“全异”对
  符号规则：按 (p1-p0) 的正负分组——正的都算一类，漏掉幅度差

世界（n=每 组400 个样本）：
  两同两异 : M1+.9/.1  M2+.9/.1  M3-.1/.9  M4+.6/.4  -> 真实 3 簇 {M1,M2},{M3},{M4}
  全同     : 全部 +.8/.2                                -> 真实 1 簇
  全异     : +.9/.1 .7/.3 .5/.5 -.3/.7 -.1/.9           -> 真实 5 簇
  弱差     : 全部 +.55/.45（独立采样，纯噪声差）        -> 真实 1 簇
"""
import random
from fractions import Fraction
from math import comb


def marg(k, n):
    return Fraction(1, (n + 1) * comb(n, k))


def partitions(items):
    if not items:
        yield []
        return
    first, rest = items[0], items[1:]
    for p in partitions(rest):
        for i, block in enumerate(p):
            yield p[:i] + [block + [first]] + p[i + 1:]
        yield [[first]] + p


def score(part, sigs, n):
    K = len(part)
    p = Fraction(1, 2 ** (2 * K))          # 每簇 2 套参数，每套 1 bit
    for block in part:
        k1 = sum(sigs[v][0] for v in block)
        k0 = sum(sigs[v][1] for v in block)
        p *= marg(k1, n * len(block)) * marg(k0, n * len(block))
    return p


def best_partition(sigs, n):
    names = sorted(sigs)
    best, bestp = None, None
    for part in partitions(names):
        s = score(part, sigs, n)
        if best is None or s > best:
            best, bestp = s, part
    return bestp


def sign_partition(sigs):
    out = {}
    for v, (k1, k0) in sigs.items():
        out.setdefault("+" if k1 > k0 else "-", []).append(v)
    return sorted(sorted(g) for g in out.values())


WORLDS = {
    "两同两异": ([(0.9, 0.1), (0.9, 0.1), (0.1, 0.9), (0.6, 0.4)],
               None, 400),          # 真实划分手工写在下面
    "全同":   ([(0.8, 0.2)] * 4, "one", 400),
    "全异":   ([(0.9, 0.1), (0.7, 0.3), (0.5, 0.5), (0.3, 0.7), (0.1, 0.9)],
               "many", 400),
    "弱差":   ([(0.55, 0.45)] * 3, "one", 400),
}


def truth_partition(names, kind):
    if kind == "one":
        return [names]
    if kind == "many":
        return [[v] for v in names]
    return [["M1", "M2"], ["M3"], ["M4"]]


def norm(part):
    return sorted(sorted(g) for g in part)


if __name__ == "__main__":
    seeds = 200
    print("=" * 96)
    print("本体粒度：MDL 枚举全部划分 vs 单簇 vs 各自一簇 vs 符号规则")
    print("=" * 96)
    print(f"{'世界':<10}{'MDL K':>8}{'MDL 恢复':>10}{'永远1簇':>10}"
          f"{'各自一簇':>10}{'符号规则':>10}{'簇数K真实':>10}")

    for name, (profs, kind, n) in WORLDS.items():
        names = [f"M{i+1}" for i in range(len(profs))]
        truth = norm(truth_partition(names, kind))
        k_true = len(truth)

        k_sum = rec = rec1 = recmax = recsg = 0
        for s in range(seeds):
            rng = random.Random(s)
            sigs = {}
            for v, (p1, p0) in zip(names, profs):
                k1 = sum(1 for _ in range(n) if rng.random() < p1)
                k0 = sum(1 for _ in range(n) if rng.random() < p0)
                sigs[v] = (k1, k0)

            part = best_partition(sigs, n)
            k_sum += len(part)
            rec += int(norm(part) == truth)
            rec1 += int(norm([names]) == truth)
            recmax += int(norm([[v] for v in names]) == truth)
            recsg += int(norm(sign_partition(sigs)) == truth)

        print(f"{name:<10}{k_sum/seeds:>8.2f}{rec/seeds:>10.0%}"
              f"{rec1/seeds:>10.0%}{recmax/seeds:>10.0%}"
              f"{recsg/seeds:>10.0%}{k_true:>10}")

    print("\n" + "=" * 96)
    print("读法")
    print("  MDL 不是对一对变量问“分不分”，而是对整个中间集问“哪种划分最能压缩”。")
    print("  两同两异：M1/M2 合并（同分布），M3 符号反、M4 幅度弱，各自一簇 -> 3 簇全对。")
    print("  弱差世界只有采样噪声：合并后 n 变大、更精确，分簇的参数惩罚不划算 -> 合。")
    print("  符号规则把 +.9 和 +.6 算成一类（漏幅度），在两同两异里必错。")
    print("  全部判定用精确有理数后验，没有阈值、没有浮点。")
