"""
soft_sim 概念软相似实验 —— 近似档立得住，合并账说了算

世界（沿用 merge.py 语法）：
  d1/d2 限定词 + 三名词组 a(主语) b(主语) c(宾语) + v1 / 。 / |
硬结论预期：
  a-类 ⇄ c-类: 左邻【类】签名同为限定词 → 相似；右邻分布不叠 → 近似档
                 合并账算出来不划算 → 不并，但"类比"有名分了
  a-类 ⇄ d-类 / c-类 ⇄ d-类: 异类
对照（不参赛）：硬逻辑二分把 a/c 判成"完全不同"——白白丢掉类比档。
"""
import sys
import os

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (".", os.path.join(HERE, "..", "emerge")):
    pth = os.path.abspath(p)
    if pth not in sys.path:
        sys.path.insert(0, pth)

import merge as M
import soft_sim as SS


def refine_by_top_succ(seq, classes):
    """类内按'每个成员的最常见后继'细分：主语(a/b→v1) 与 宾语(c→。)各归各格。"""
    out = []
    for c in classes:
        groups = {}
        for s in c:
            d = SS.succ_dist(seq, {s})
            groups.setdefault((max(d, key=lambda k: d[k]) if d else ""), []).append(s)
        for k in sorted(groups, key=lambda x: -sum(SS.succ_dist(seq, set(groups[x])).values())):
            out.append(sorted(groups[k]))
    return out


def main():
    seq = M.gen(600, 0)
    classes = refine_by_top_succ(seq, M.coarse(seq))

    def label(c):
        if any(s in c for s in ("d1", "d2")) and len(c) <= 2:
            return "限定词类"
        if "a1" in c or "b1" in c:
            return "主语名词类"
        if "c1" in c:
            return "宾语名词类"
        return "动词/句号类"
    cn = {tuple(c): label(c) for c in classes}
    print("== 类表（同一账本：粗分+算账拆分） ==")
    for c in classes:
        print(f"  {cn.get(tuple(c), '?')}: {sorted(c)}")
    print()
    a_class = next(c for c in classes if "a1" in c and "c1" not in c)
    c_class = next(c for c in classes if "c1" in c)
    d_class = next(c for c in classes if "d1" in c)
    print("== 软相似打分（精确有理；左右项各占一半） ==")
    clsn = [(cn.get(tuple(c), "?"), list(c)) for c in classes]
    b_class = next(c for c in classes if "b1" in c)
    pairs = [(a_class, b_class, "主语a ⇄ 主语b（二阶层面实为一格）"),
             (a_class, c_class, "主语 ⇄ 宾语"),
             (a_class, d_class, "主语 ⇄ 限定词"),
             (c_class, d_class, "宾语 ⇄ 限定词")]
    for (x, y, tag) in pairs:
        sim, l, r = SS.soft_sim(seq, clsn, x, y)
        print(f"  {tag}: sim={sim} (左邻类 {l}, 右邻重叠 {r}) → {SS.verdict(sim)}")
    print()
    print("== 合并账（近似≠该并） ==")
    err_sep, err_merged, saved, net = SS.merge_gain_report(seq, a_class, c_class)
    print(f"  分开预测错误 {err_sep} / 合并预测错误 {err_merged}"
          f"（多犯 {err_merged - err_sep}）/ 省下符号+规则 {saved}"
          f" → 净账 {net:+d} → {'值得并' if net > 0 else '不并——近似有名分，账不划算'}")
    bad = "合并判据不足（应不并）" if net <= 0 else "合并判据不足（应并）"
    print(f"  诚实核对: {bad == '合并判据不足（应不并）' and '近似档守住了：类比在案但不并 ✓' or '账算出了负号——查'}")
    print()
    print("== 对照（不参赛）：硬逻辑二分 ==")
    print("  原判据只有三态：完全同签名 / 不同 / 账本拆并。")
    print("  对 主语⇄宾语 会给『完全不同』——丢了'都是名词、同为限定词修饰'的类比名分;")
    print("  软相似把它记成『近似』，且不与合并账混判（类比归类比，划算归划算）。")


if __name__ == "__main__":
    main()
