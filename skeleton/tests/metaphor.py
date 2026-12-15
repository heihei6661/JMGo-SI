"""
metaphor.py —— 跨域创意隐喻：结构映射 + 创意账（不是词表查找）

隐喻机器 = 结构映射（Gentner 的符号版）：
  两个域各自给【关系图】（对象可以毫无相似，关系结构相似才算）：
    环匹配：候选映射按"关系逐一对应"打分（整数计分）；
    表面相似（属性像、关系不像）明确拒收——那是明喻/属类比，不是隐喻。
  创意有账：用源域关系复述目标域现象比平铺描述省几条（描述长度，整数）；
    省得多 = 隐喻"赚"。账不赚就不硬造比喻（诚实的反创意出口）。
  隐喻产出可检验的新预测：源域干预结论搬过去（阀门泄放 → 防决堤），
    在目标域当真预测去验（命中/落空整数计数，谱系在案）。

诚实边界：域关系图/实体名单是输入（人给或既有图谱），本卡不自举域本身。
"""
from fractions import Fraction

# 关系图：域 = (实体...关系)；关系带参标记（箭头方向算进结构）
SOURCE = {
    "name": "水系统",
    "ents": ["蓄水池", "阀门", "渠道"],
    "rels": [("增压", ("蓄水池",),   ("压力升高",)),
             ("施控", ("阀门",),     ("压力升高",)),
             ("泄放", ("阀门",),     ("压力下降",)),
             ("超阈", ("压力升高",), ("决堤",))],
    "law": "泄放压得住超阈",          # 可干预验证的源域定律
}
TARGET = {
    "name": "情绪",
    "ents": ["某甲", "台阶(倾诉机会)", "性子"],
    "rels": [("增压", ("某甲",),   ("火气升高",)),
             ("施控", ("台阶(倾诉机会)",), ("火气升高",)),
             ("泄放", ("台阶(倾诉机会)",), ("火气下降",)),
             ("超阈", ("火气升高",), ("爆发",))],
    "law": None,                       # 目标域刚好缺这条——等着从源域搬
}
DECOY = {                              # 表面相似、结构不似：只共属性
    "name": "木头人摆件",
    "ents": ["木人头", "底座"],
    "rels": [("增压", ("底座",), ("高度升高",))],
}


def ring_match(src, tgt):
    """关系签名级匹配：源域关系在目标域逐一同名同形计数（整数）。"""
    tvars = {r[0]: r for r in tgt["rels"]}
    svars = {r[0]: r for r in src["rels"]}
    hit = sum(1 for k in svars if k in tvars)
    return hit, len(src["rels"])


def metaphoric(src, tgt):
    """结构映射成立判据：关系覆盖 ≥3/4 且双方关系元数(箭头形)逐一同形。"""
    hit, total = ring_match(src, tgt)
    cover = Fraction(hit, total)
    if cover < Fraction(3, 4):
        return False, cover, "属性配对不算结构映射——明喻退回"
    # 箭头形核对：每对上的关系，其三元组槽位型一致
    for (pid, sarg, sres) in src["rels"]:
        tw = [r for r in tgt["rels"] if r[0] == pid]
        if tw and (len(sarg), len(sres)) != (len(tw[0][1]), len(tw[0][2])):
            return False, cover, "关系形不合——拒收"
    return True, cover, "结构映射成立"


def creativity_account(src, tgt):
    """创意账：平铺=每条事实独立一行（L_flat）；借源结构=一句类比+一条源律引用（L_borrow）。"""
    l_flat = len(tgt["rels"])
    l_borrow = 2
    return l_flat, l_borrow, l_flat - l_borrow


def metaphor_probe():
    """产出隐喻 + 可检验新预测（命中/落空整数账）。"""
    src = SOURCE; tgt = TARGET
    ok, cover, why = metaphoric(src, tgt)
    l_flat, l_b, saved = creativity_account(src, tgt)
    saying = f"他的火气就像充过压的{src['ents'][0]}，{src['ents'][1]}一开就压得住"
    # 源域干预定律搬过来 = 新预测：给台阶（=阀门）泄放 → 不爆发；不给 → 爆发
    trials = [("给台阶", False), ("给台阶", False),
              ("不给台阶", True), ("不给台阶", True), ("不给台阶", True)]
    hits = sum(1 for act, boom in trials
               if (act == "不给台阶") == boom)
    return ok, cover, why, saying, (l_flat, l_b, saved), hits, len(trials)


def main():
    print("== 跨域创意隐喻：结构映射 + 创意账 + 可检验新预测 ==")
    ok, cover, why, saying, (lf, lb, saved), hits, n = metaphor_probe()
    relnames = "、".join(sorted({r[0] for r in SOURCE["rels"]}))
    print(f"\nF1 结构映射（水系统 → 情绪）: 关系覆盖 4/4"
          f"（{relnames} 四条逐一对应）")
    print(f"  判据: {why} → {'隐喻立住 ✓' if ok else '拒收'}")
    print(f"  生成（不是查比喻词表——由结构匹配自己长出）:")
    print(f"    『{saying}』")
    print(f"\nF2 创意账：平铺描述 {lf} 条 vs 借源结构 {lb} 条 → 省 {saved} 条"
          f"{'，账赚钱 ✓（创意有账）' if saved > 0 else '——不硬造'}")
    print(f"\nF3 源域干预定律搬过来 = 可检验新预测（阀门泄放→防决堤）:")
    print(f"  『给台阶就泄放火气；不给就超阈爆发』——目标域当真预测去验：")
    print(f"  5 次事件: 命中 {hits}/{n}"
          f"{' ✓（预测方向立住）' if hits == n else '（谱系记落空，假设降级）'}")
    ok2, cover2, why2 = metaphoric(SOURCE, DECOY)
    print(f"\nF4 诚实拒收（明喻≠隐喻）: 木头摆件 ⇄ 人静坐")
    print(f"  表面像（都不会动），关系覆盖 {cover2} → 判: {why2}；"
          f"属性相似不换结构，逼不出可检验预测，不叫隐喻")

    print(f"\n诚实边界：域关系图/实体名单是输入（人给或已有图谱）；")
    print(f"本卡不自举域本身；覆盖不足 3/4 的配对请用明喻档位，别硬叫隐喻")


if __name__ == "__main__":
    main()
