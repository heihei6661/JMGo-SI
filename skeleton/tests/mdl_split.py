"""
mdl_split.py —— 角色粒度由 MDL 决定，不由“符号是否相同”硬判

候选：
  一个角色：M1/M2 共享一套效应分布（2 个参数）
  两个角色：M1/M2 各有一套（4 个参数）

比较精确有理数后验：
  P(data|model) = ∏ 1/((n+1) C(n,k))     （Beta(1,1) 边际似然）
  P(model)      = 2^(-参数个数)           （每个参数 1 bit 的惩罚）
  分，当且仅当 P(two)*P(model_two) > P(one)*P(model_one)

四个世界：
  opposite_strong      ：符号相反，差异大        -> 应该分
  same_identical       ：符号相同，分布一样      -> 应该合
  same_diff_magnitude  ：符号相同，幅度差很大    -> 符号规则会漏，MDL 应该分
  opposite_weak        ：符号相反，差异很小      -> 符号规则会过度分裂，MDL 应该合
"""
import random
from fractions import Fraction
from math import comb

WORLDS = {
    "opposite_strong":     (0.90, 0.10, 0.10, 0.90, 800),
    "same_identical":      (0.80, 0.20, 0.80, 0.20, 800),
    "same_diff_magnitude": (0.90, 0.10, 0.60, 0.40, 800),
    "opposite_weak":       (0.52, 0.48, 0.48, 0.52, 300),
}


def sample_group(p1, p0, n, rng):
    y1 = sum(1 for _ in range(n) if rng.random() < p1)
    y0 = sum(1 for _ in range(n) if rng.random() < p0)
    return y1, y0


def marg(k, n):
    return Fraction(1, (n + 1) * comb(n, k))


def posterior(seed, spec):
    p1a, p0a, p1b, p0b, n = spec
    rng = random.Random(seed)
    a1, a0 = sample_group(p1a, p0a, n, rng)
    b1, b0 = sample_group(p1b, p0b, n, rng)

    # 一个模型：两个 M 的 do=1 / do=0 各自合并
    one = marg(a1 + b1, 2 * n) * marg(a0 + b0, 2 * n) * Fraction(1, 4)   # 2 参数
    # 两个模型：四个组各自一套
    two = (marg(a1, n) * marg(a0, n) * marg(b1, n) * marg(b0, n)
           * Fraction(1, 16))                                            # 4 参数
    return one, two


def sign_split(seed, spec):
    p1a, p0a, p1b, p0b, n = spec
    rng = random.Random(seed)
    a1, a0 = sample_group(p1a, p0a, n, rng)
    b1, b0 = sample_group(p1b, p0b, n, rng)
    da = a1 / n - a0 / n
    db = b1 / n - b0 / n
    return da * db < 0


if __name__ == "__main__":
    seeds = 200
    print("=" * 92)
    print("角色粒度：MDL vs 符号规则")
    print("=" * 92)
    print(f"{'世界':<24}{'MDL 分':>9}{'符号分':>9}{'永远合':>9}{'真实需要':>10}")
    truth = {
        "opposite_strong": "分",
        "same_identical": "合",
        "same_diff_magnitude": "分",
        "opposite_weak": "合",
    }
    for name, spec in WORLDS.items():
        mdl = sign = 0
        for s in range(seeds):
            one, two = posterior(s, spec)
            mdl += int(two > one)
            sign += int(sign_split(s, spec))
        print(f"{name:<24}{mdl/seeds:>8.0%}{sign/seeds:>9.0%}{0:>9.0%}{truth[name]:>10}")

    print("\n" + "=" * 92)
    print("读法")
    print("  符号规则只看方向：反向就分，同向就合——不管差多大、样本多少。")
    print("  MDL 看‘分’能不能压缩：差异大才分，差异小/参数不值得就不分。")
    print("  same_diff_magnitude：同向但幅度差很大 -> 符号漏掉，MDL 分。")
    print("  opposite_weak：反向但差异很小 -> 符号过度分裂，MDL 合。")
