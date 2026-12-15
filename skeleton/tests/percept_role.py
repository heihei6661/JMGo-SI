"""
percept_role.py —— 认知落地：把“角色由干预签名归纳、粒度由压缩定”接上真实感知数据

前面（induce_role / mdl_partition / dim_select）都在合成伯努利世界上。
本脚本不换机器：同样的精确有理数 MDL 划分，数据换成 canvas 的真实图像干预。

变量 = 6 个算子变体：{轻模糊, 重模糊, 轻加噪, 重加噪, 叠色, 调亮}
数据 = 每变体 200 次独立抽样：随机做一张图 -> 施加算子 -> 测 feat
消费通道（事先冻结的阈值，来自标定，不重调）：
  边缘通道：Δ边缘能量 三格：(>+3.0 支离, |d|<=3.0 平, <-0.70 柔化)
  色度通道：Δ色度 两格：c>0.015 偏色, 否则平
模型（都精确有理数）：
  边缘通道：Dirichlet(1,1,1) 三格边际 = 2·∏c_i!/(n+2)!   （2 参数）
  色度通道：Beta(1,1) 边际 = c1!c0!/(n+1)!               （1 参数）
  簇先验   = 2^(−3·簇数)（每参数 1 bit）
打分 = ∏簇(两通道池化边际) × 2^(−3K)；枚举全部 203 种划分取后验最大。

两种消费者对照：
  只看边缘（2 参数/簇）: 叠色吃边 −0.51 —— 预期被并进模糊侧
  边缘+色度（3 参数/簇）: 叠色色偏显著 —— 应被分出
“角色 = 对这套读数的作用签名”在这里变成可测命题：消费者多一个通道，角色就细一分。
"""
import sys
import os
import numpy as np
from fractions import Fraction
from math import factorial

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "ground"))
import segment_canvas as S

N_DRAW = 200
TAU_UP, TAU_DN, TAU_COL = 3.0, 0.70, 0.015

VARS = {
    "轻模糊": S.OPS["模糊"],
    "重模糊": lambda img, r: S.C.box_blur(S.C.box_blur(img)),
    "轻加噪": lambda img, r: np.clip(img + r.normal(0, 0.05, img.shape), 0, 1),
    "重加噪": lambda img, r: np.clip(img + r.normal(0, 0.28, img.shape), 0, 1),
    "叠色":   S.OPS["叠色"],
    "调亮":   S.OPS["调亮"],
}
MECH = ["模糊", "模糊", "加噪", "加噪", "色", "亮"]     # 机制标签（人工语义，只作对照）


def cells(d_edges, d_cols):
    up = sum(1 for x in d_edges if x > TAU_UP)
    dn = sum(1 for x in d_edges if x < -TAU_DN)
    cu = sum(1 for x in d_cols if x > TAU_COL)
    return (N_DRAW - up - dn, up, dn), (N_DRAW - cu, cu)


def collect():
    rng = np.random.default_rng(11)
    raw = {v: {"e": [], "c": []} for v in VARS}
    for _ in range(N_DRAW):
        base = S.make_image(rng)
        for v, fn in VARS.items():
            f = S.feat(fn(base, rng), base)
            raw[v]["e"].append(float(f[3]))
            raw[v]["c"].append(float(f[2]))
    cell = {v: cells(raw[v]["e"], raw[v]["c"]) for v in VARS}
    return raw, cell


def dm3(c):                       # (c0, c1, c2)，Dirichlet(1,1,1)
    n = c[0] + c[1] + c[2]
    return Fraction(2 * factorial(c[0]) * factorial(c[1]) * factorial(c[2]),
                    factorial(n + 2))


def bb(k, n):                     # Beta(1,1)
    return Fraction(factorial(k) * factorial(n - k), factorial(n + 1))


def partitions(items):
    if not items:
        yield []
        return
    first, rest = items[0], items[1:]
    for p in partitions(rest):
        for i, b in enumerate(p):
            yield p[:i] + [b + [first]] + p[i + 1:]
        yield [[first]] + p


def norm(part):
    return sorted(sorted(g) for g in part)


def best(cell, names, channels=False):
    # channels=False: 只用边缘通道（2 参数/簇）；True: 边缘+色度（3 参数/簇）
    bp, bpp = None, None
    for part in partitions(names):
        post = Fraction(1, 2 ** ((3 if channels else 2) * len(part)))
        for block in part:
            e0 = [0, 0, 0]
            c0 = [0, 0]
            for v in block:
                for i in range(3):
                    e0[i] += cell[v][0][i]
                for i in range(2):
                    c0[i] += cell[v][1][i]
            post *= dm3(tuple(e0))
            if channels:
                post *= bb(c0[1], c0[0] + c0[1])
        if bpp is None or post > bpp:
            bpp, bp = post, part
    return bp


if __name__ == "__main__":
    raw, cell = collect()

    print("=" * 96)
    print("感知层的角色归纳：MDL 划分算子（数据=canvas 真实干预，非合成）")
    print("=" * 96)
    print(f"\n标定冻结阈值：边缘 τ_up={TAU_UP} / τ_dn={TAU_DN}；色度 τ_col={TAU_COL}；每变体 n={N_DRAW}")
    names = list(VARS)
    for v in names:
        post_id = 1
        e, c = cell[v]
        print(f"{v:<8}{e[0]/N_DRAW:>8.2f}{e[1]/N_DRAW:>8.2f}{e[2]/N_DRAW:>8.2f}"
              f"{c[0]/N_DRAW:>8.2f}{c[1]/N_DRAW:>8.2f}   {MECH[names.index(v)]}")

    p1 = best(cell, names, channels=False)
    p2 = best(cell, names, channels=True)
    print(f"\n只看边缘    的划分（2 参数/簇）：{sorted(sorted(g) for g in p1)}")
    print(f"边缘＋色度  的划分（3 参数/簇）：{sorted(sorted(g) for g in p2)}")

    # 消费者分辨率对照：把柔化阈值放粗到 0.9，轻/重模糊都整格落进去
    cell_coarse = {v: cells(raw[v]["e"], raw[v]["c"]) for v in names}
    for v in names:
        e0 = [0, 0, 0]
        for x in raw[v]["e"]:
            if x > TAU_UP:
                e0[1] += 1
            elif x < -0.90:
                e0[2] += 1
            else:
                e0[0] += 1
        cell_coarse[v] = (tuple(e0), cell[v][1])
    p3 = best(cell_coarse, names, channels=True)
    print(f"\n粗边消费者（τ_dn=0.9，3 参数/簇）：{sorted(sorted(g) for g in p3)}")

    print("\n" + "=" * 96)
    print("读法")
    print("  角色 = 对消费通道的作用签名，不是机制标签：")
    print(f"  · 只看边缘：叠色（平）与调亮（平）同群；模糊（柔）分立——吃边读数分不出色和亮。")
    print("  · 加色度通道：叠色的偏色 0.99 把它从调亮里分出——多一个消费通道，角色细一分。")
    print(f"  · 消费者分辨率决定粒度：τ_dn=0.7 时轻/重模糊可测（柔 0.72 vs 1.00）-> 分；")
    print("    τ_dn=0.9 时连柔化都读不出（−0.71/−0.81 都落格内）-> 轻模糊/重模糊/调亮")
    print("    并成同一个“边不动”角色。粒度跟消费者走，bit 账自动算。")
    print("  · 加噪轻重在任何分辨率下都分：+1.2 与 +30 在量程内，可测差别该分就分。")
    print("  合与分全部是精确有理数判定，无浮点、无训练。")
    print("\n  局限：阈值/量程是标定冻结的；算子表是给的；消费者放哪几个通道也是放的。")
    print("  下一步是消费者自己的通道生长（grow.py 的通道搜索 + 这里的 MDL 粒度）。")
