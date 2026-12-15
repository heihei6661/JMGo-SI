"""
dim_select.py —— “该看哪个维度”不该是送的：给两个正统生成模型，让 MDL 自己挑

数据：每变量每臂(do=1/do=0)一条二元流（下游读数），长 300。
菜单（两种描述方式，都对整条流有精确有理数边际似然，嵌套可比）：
  IID(只看水平)   ：流 = 独立抽 p。边际似然 = Beta(1,1) 下 k 的精确边际。
                    1 个参数/簇 -> 先验 2^(-K)
  全链(水平+纹理) ：流 = 两态马氏链 P(1|1)=a, P(1|0)=b。
                    转移四格 Dirichlet(1,1,1,1) 精确边际 = 6∏c_i!/(N'+3)!。
                    2 个参数/簇 -> 先验 2^(-2K)
  P(选菜单) = 1/2。取 (菜单,划分) 后验最大。

世界：
  水平世界：全 iid，(p1,p0)=(.9,.1)/(.9,.1)/(.1,.9)/(.6,.4) -> 3 簇
  节奏世界：水平全 .5，持续性不同(粘 .9/粘 .9/逆粘 -.8/iid) -> 3 簇
            IID 下分组全同——必须长出“纹理(a,b)”这个维度
  全同世界：全 iid(.8,.2)                                  -> 1 簇
  纹理世界ε：M1 iid(.9,.1)，M2 水平同 .9 但带持续 ε，M3 iid(.1,.9)，M4 iid(.6,.4)
            声明语义：下游只消费水平，纹理按语义无关。
            扫描 ε=0.15/0.35/0.65——看“无关”到什么时候还算“无关”。
"""
import random
from fractions import Fraction
from math import comb, factorial

N = 300


def stream(p, rng, n=N):
    return [1 if rng.random() < p else 0 for _ in range(n)]


def chain(p, w, rng, n=N):
    # 稳态 p 的两态链：P(1|1)=p+w(1-p), P(1|0)=p(1-w)
    p11, p10 = p + w * (1 - p), p * (1 - w)
    x = rng.randint(0, 1)
    s = []
    for _ in range(n):
        s.append(x)
        x = 1 if rng.random() < (p11 if x else p10) else 0
    return s


def stats(s):
    n00 = n01 = n10 = n11 = 0
    for i in range(len(s) - 1):
        a, b = s[i], s[i + 1]
        if a and b:
            n11 += 1
        elif a and not b:
            n10 += 1
        elif not a and b:
            n01 += 1
        else:
            n00 += 1
    return sum(s), (n00, n01, n10, n11)          # (k 全流, 转移四格)


def bb(k, n):
    return Fraction(1, (n + 1) * comb(n, k))


def row(k_on, k_off):
    # 独立 Beta(1,1) 行先验：∫ a^x (1-a)^y da = x! y! / (x+y+1)!
    return Fraction(factorial(k_on) * factorial(k_off),
                    factorial(k_on + k_off + 1))


def partitions(items):
    if not items:
        yield []
        return
    first, rest = items[0], items[1:]
    for p in partitions(rest):
        for i, b in enumerate(p):
            yield p[:i] + [b + [first]] + p[i + 1:]
        yield [[first]] + p


def best(score_cluster, prior_cluster, sigs):
    # score_cluster(block) -> Fraction；prior_cluster(K) -> Fraction
    names = sorted(sigs)
    bestpost, bestp = None, None
    for part in partitions(names):
        post = prior_cluster(len(part)) * Fraction(1, 2)
        for block in part:
            post *= score_cluster(block)
        if bestpost is None or post > bestpost:
            bestpost, bestp = post, part
    return bestp, bestpost


def norm(part):
    return sorted(sorted(g) for g in part)


def iid_score(block, sigs):
    p = Fraction(1)
    for key, n in ((0, N), (1, N)):          # 臂1的k、臂0的k
        cnt = sum(sigs[v][key] for v in block)
        p *= bb(cnt, n * len(block))
    return p


def chain_score(block, sigs):
    p = Fraction(1)
    for key in (2, 3):                        # 臂1、臂0的转移四格
        tot = [0, 0, 0, 0]
        for v in block:
            for i in range(4):
                tot[i] += sigs[v][key][i]
        # 转移四格 = (n00, n01, n10, n11)：按“从谁的行”独立积分
        p *= row(tot[3], tot[2]) * row(tot[1], tot[0])
    return p


def run(name, mk, truth, rows):
    seeds = 100
    k_sum = rec_m = rec_a = rec_b = 0
    pick = {}
    for s in range(seeds):
        sigs = mk(s)
        posts = {}
        for label, (sc, pr) in (("IID", (lambda b: iid_score(b, sigs),
                                         lambda K: Fraction(1, 2 ** K))),
                                ("全链", (lambda b: chain_score(b, sigs),
                                          lambda K: Fraction(1, 2 ** (2 * K))))):
            part, post = best(sc, pr, sigs)
            posts[label] = (part, post)
        chosen = max(posts, key=lambda lb: posts[lb][1])
        part = posts[chosen][0]
        pick[chosen] = pick.get(chosen, 0) + 1
        k_sum += len(part)
        rec_m += int(norm(part) == truth)
        rec_a += int(norm(posts["IID"][0]) == truth)
        rec_b += int(norm(posts["全链"][0]) == truth)
    top = max(pick, key=pick.get)
    rows.append((name, f"{top}×{pick[top]}", k_sum / seeds,
                 rec_m / seeds, rec_a / seeds, rec_b / seeds, len(truth)))


def make_sigs(specs, rng):
    out = {}
    for i, (p1, p0, w) in enumerate(specs):
        s1 = stream(p1, rng) if w == 0 else chain(p1, w, rng)
        s0 = stream(p0, rng) if w == 0 else chain(p0, w, rng)
        k1, tr1 = stats(s1)
        k0, tr0 = stats(s0)
        out[f"M{i+1}"] = (k1, k0, tr1, tr0)
    return out


T3 = norm([["M1", "M2"], ["M3"], ["M4"]])

if __name__ == "__main__":
    rows = []
    print("=" * 104)
    print("表示维自己挑：MDL 在 {IID(只看水平), 全链(水平+纹理)} 菜单里选")
    print("=" * 104)

    run("水平世界   (全 iid)",
        lambda s: make_sigs([(0.9, 0.1, 0), (0.9, 0.1, 0),
                             (0.1, 0.9, 0), (0.6, 0.4, 0)],
                            random.Random(s)), T3, rows)
    run("节奏世界   (水平全.5)",
        lambda s: make_sigs([(0.5, 0.5, 0.9), (0.5, 0.5, 0.9),
                             (0.5, 0.5, -0.8), (0.5, 0.5, 0)],
                            random.Random(s + 999)), T3, rows)
    run("全同世界   (全 iid .8)",
        lambda s: make_sigs([(0.8, 0.2, 0)] * 4, random.Random(s + 42)),
        norm([["M1", "M2", "M3", "M4"]]), rows)
    for e in (0.15, 0.25, 0.35, 0.65):
        run(f"纹理ε={e}  (翻转率.18→{0.18*(1-e):.3f})",
            lambda s, e=e: make_sigs([(0.9, 0.1, 0), (0.9, 0.1, e),
                                      (0.1, 0.9, 0), (0.6, 0.4, 0)],
                                     random.Random(s + 7)), T3, rows)

    print(f"\n{'世界':<34}{'MDL 选':<14}{'K':>7}{'MDL恢复':>9}"
          f"{'固定IID':>9}{'固定全链':>9}{'真实K':>6}")
    for name, top, k, rm, ra, rb, kt in rows:
        print(f"{name:<34}{top:<14}{k:>7.2f}{rm:>9.0%}{ra:>9.0%}"
              f"{rb:>9.0%}{kt:>6}")

    print("\n" + "=" * 104)
    print("读法")
    print("  节奏世界：水平下四个变量完全一样，只有长出‘纹理(a,b)’才能分对；")
    print("  水平世界则相反：全 iid 下多要一个维度只多花 bit。没有固定描述通吃，")
    print("  MDL 按‘哪种描述最能压缩’自动换——维度的取舍本身是学到的。")
    print("  纹理世界的张力：声明说纹理无关，但纹理差异的似然增益一旦超过 bit 惩罚，")
    print("  它就分——‘无关’以可测性为准，不是声明说了算。")
    print("  菜单自身仍是给的：真正的发明是长出菜单里没有的新描述方式。")
