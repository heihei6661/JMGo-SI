"""
soft_sim.py —— 概念软相似：在"完全相同 / 完全不同 / 分裂"之外补「近似」档

原来硬逻辑：两个概念要么签名完全一样（同格），要么不同（异类），
分裂/合并只有账本说了算，中间地带（相似但不等同）没有名字。

现在给概念加精确有理距离（有理数判定，无浮点门槛）：
  sim(x, y) = (左邻【类】签名重叠 + 右邻分布重叠) / 2
    左邻类重叠：左右邻居各自属于哪个类（二阶签名思想），类集重合即 1；
    右邻分布重叠：overlap 系数 2·Σmin / (Σx+Σy)。

三档判据（宇宙常数，明示）：
  sim ≥ 3/4  → 同类（早该同格）
  1/2 ≤ sim < 3/4 → 近似（类比在案；是否合并另算账，见 merge.err）
  sim < 1/2 → 异类
"""
from fractions import Fraction
from collections import Counter

SAME = Fraction(3, 4)      # 同类线（宇宙常数）
NEAR = Fraction(1, 2)      # 近似线（宇宙常数）


def succ_dist(seq, cls):
    c = Counter()
    for a, b in zip(seq, seq[1:]):
        if a in cls:
            c[b] += 1
    return c


def right_overlap(seq, cx, cy):
    dx, dy = succ_dist(seq, cx), succ_dist(seq, cy)
    tot = sum(dx.values()) + sum(dy.values())
    if tot == 0:
        return Fraction(0)
    inter = sum(min(dx.get(s, 0), dy.get(s, 0)) for s in set(dx) | set(dy))
    return Fraction(2 * inter, tot)


def left_class_overlap(seq, classes, cx, cy):
    """左邻居各自属于哪个类（二阶签名），类集合的重叠系数。"""
    def left_class_sets(c):
        out = set()
        for a, b in zip(seq, seq[1:]):
            if b in c:
                for (name, cc) in classes:
                    if a in cc:
                        out.add(name)
                        break
        return out
    sx, sy = left_class_sets(cx), left_class_sets(cy)
    if not sx and not sy:
        return Fraction(1)     # 两个都直进气（无左邻）→ 二阶签名同等
    if not sx or not sy:
        return Fraction(0)
    return Fraction(2 * len(sx & sy), len(sx) + len(sy))


def soft_sim(seq, classes, cx, cy):
    """软相似打分：精确有理数（有理/2）。返回 (总相似度, 左邻项, 右邻项)。"""
    l = left_class_overlap(seq, classes, cx, cy)
    r = right_overlap(seq, cx, cy)
    return ((l + r) / 2, l, r)


def verdict(sim):
    if sim >= SAME:
        return "同类（早该同格）"
    if sim >= NEAR:
        return "近似（类比在案，合不合另算账）"
    return "异类"


def merge_gain_report(seq, cx, cy):
    """合并账：多犯多少错误 ≥ 省下的符号+规则（2 符号+1 规则），划算才并。"""
    err_sep = 0
    for c in (cx, cy):
        d = succ_dist(seq, c)
        err_sep += sum(d.values()) - (max(d.values()) if d else 0)
    d = succ_dist(seq, set(cx) | set(cy))
    err_merged = sum(d.values()) - (max(d.values()) if d else 0)
    saved = 2 + 1           # 少记 2 个符号 + 少一条规则
    net = saved - (err_merged - err_sep)
    return err_sep, err_merged, saved, net   # net>0 才值得并
