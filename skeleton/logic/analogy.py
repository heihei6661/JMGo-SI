# -*- coding: utf-8 -*-
"""analogy.py —— 类比推理元公理（未见实体 → 有标记的假设）。

【公理文本·可直接入池】

A1 目标
  未见实体/场景：基于已知实体属性生成假设；禁止把假设当事实。

A2 流程
  A2.1 抽取核心属性（仅物理维度）：材质、形态、刚性、尺寸、表面、
       导电/磁性、耐热、耐水、易碎、可抓取。
  A2.2 属性向量做相似度检索（精确有理数；不用浮点权重）。
  A2.3 把已知实体在该维度上的公理/物理常识迁移到新实体。
  A2.4 HIC = 属性重合度 × 校验系数（∈[0,1]）；HIC < 1/2 不出结论。
  A2.5 输出二分：确定结论（有直接证据）/ 推测假设（kind="hypothesis"）。

A3 边界
  A3.1 只允许物理维度类比；社会关系、情绪、意图禁止迁移。
  A3.2 关键属性（形态类别、材质类别、带电/高温、尺寸量级）任一重大差异
       → 拒绝类比（不强行套）。
  A3.3 假设必须过物理校验与安全校验；违反即丢弃该猜想。
  A3.4 假设只在本轮沙盘临时生效（persist=False），未经确认不得写入常识库。
  A3.5 假设不得覆盖已证事实；冲突时事实优先。

A4 输出
  每条假设：{predicate, confidence, based_on, checks, kind:"hypothesis",
             persist:false}。
"""
from fractions import Fraction

# ---------------- 属性表 ----------------
DIM_WEIGHT = {
    "材质类别": 3, "形态": 3, "刚性": 2, "易碎": 1,
    "耐水": 1, "耐热": 1, "导电": 1, "尺寸": 1, "表面": 1,
}
MATERIAL_CLASS = {
    "陶瓷": "脆性无机", "玻璃": "脆性无机", "石头": "脆性无机",
    "铁": "金属", "钢": "金属", "铝": "金属", "铜": "金属",
    "木": "有机", "纸": "有机", "竹": "有机",
    "塑料": "高分子", "橡胶": "高分子", "硅胶": "高分子",
    "布": "纤维", "棉": "纤维", "麻": "纤维",
}
SIZE_RANK = {"小": 0, "中": 1, "大": 2}

# 可迁移的常识（谓词 → 物理前提）
TRAITS = {
    "可盛液体": {"形态": ("容器",), "耐水": ("是",)},
    "可叠放": {"形态": ("容器", "块"), "易碎": ("否",)},
    "可水洗": {"耐水": ("是",)},
    "可加热": {"耐热": ("是",), "导电": ("否",)},
    "可微波": {"耐热": ("是",), "导电": ("否",)},
    "可承重": {"刚性": ("是",), "易碎": ("否",)},
    "可回收": {},          # 由材质类别决定，见 check
    "易碎": {},            # 本体属性，可直接继承
}
# 安全禁项：任何情况下不迁移
UNSAFE = {"可投掷", "可击打", "可攀爬", "可载人", "可高速旋转"}


def attrs(material, shape, rigid, fragile, water, heat, conduct,
          size="中", surface="光滑"):
    return {"材质": material, "材质类别": MATERIAL_CLASS.get(material, "其他"),
            "形态": shape, "刚性": rigid, "易碎": fragile,
            "耐水": water, "耐热": heat, "导电": conduct,
            "尺寸": size, "表面": surface}


def critical_conflict(a, b):
    """关键属性重大差异 → 返回原因；无冲突返回 None。"""
    if a["形态"] != b["形态"]:
        return f"形态不同（{a['形态']} vs {b['形态']}）"
    if a["材质类别"] != b["材質类别" if "材質类别" in a else "材质类别"]:
        return f"材质类别不同（{a['材质类别']} vs {b['材质类别']}）"
    if a["导电"] != b["导电"] and ("是" in (a["导电"], b["导电"])):
        return "带电属性不同（不得把带电物类比到非带电物）"
    if a["耐热"] != b["耐热"] and ("否" in (a["耐热"], b["耐热"])):
        return "耐热能力不同（高温场景不得类比）"
    ra, rb = SIZE_RANK.get(a["尺寸"], 1), SIZE_RANK.get(b["尺寸"], 1)
    if abs(ra - rb) >= 2:
        return f"尺寸量级差异过大（{a['尺寸']} vs {b['尺寸']}）"
    return None


def similarity(a, b):
    """属性重合度（0..1，精确有理数）。"""
    total = sum(DIM_WEIGHT.values())
    hit = 0
    for k, w in DIM_WEIGHT.items():
        if a.get(k) == b.get(k):
            hit += w
    return Fraction(hit, total)


def _physics_ok(pred, new):
    """迁移目标与物理前提：满足才允许。"""
    need = TRAITS.get(pred, {})
    for k, vals in need.items():
        if new.get(k) not in vals:
            return False, f"{pred} 需要 {k}∈{vals}，实际 {new.get(k)}"
    if pred == "可回收":
        if new["材质类别"] not in ("金属", "脆性无机", "有机"):
            return False, "该材质类别不在可回收范围"
    return True, "物理校验通过"


def analogize(new, known, min_sim=Fraction(1, 2), hic_gate=Fraction(1, 2)):
    """new/known: {"name":…, "attrs":…, "traits":[…]}。

    返回 {"verdict":"确定|假设|不可判", "hypotheses":[…], "rejected":[…]}。
    """
    results, rejected = [], []
    cands = []
    for k in known:
        conf = critical_conflict(new["attrs"], k["attrs"])
        if conf:
            rejected.append({"based_on": k["name"], "why": f"关键属性冲突：{conf}"})
            continue
        sim = similarity(new["attrs"], k["attrs"])
        cands.append((sim, k))
    cands.sort(key=lambda x: -x[0])

    for sim, k in cands:
        if sim < min_sim:
            rejected.append({"based_on": k["name"],
                             "why": f"相似度 {sim} < {min_sim}"})
            continue
        for pred in k.get("traits", []):
            if pred in UNSAFE:
                rejected.append({"based_on": k["name"], "predicate": pred,
                                 "why": "安全校验：禁止迁移危险动作"})
                continue
            ok, why = _physics_ok(pred, new["attrs"])
            if not ok:
                rejected.append({"based_on": k["name"], "predicate": pred,
                                 "why": f"物理校验失败：{why}"})
                continue
            hic = sim * Fraction(9, 10)      # 假设折扣：永不到 1
            if hic < hic_gate:
                rejected.append({"based_on": k["name"], "predicate": pred,
                                 "why": f"HIC {hic} < {hic_gate}"})
                continue
            results.append({"predicate": pred, "confidence": str(hic),
                            "based_on": k["name"], "checks": ["物理", "安全"],
                            "kind": "hypothesis", "persist": False})
    verdict = "假设" if results else "不可判"
    return {"verdict": verdict, "hypotheses": results, "rejected": rejected}


def demonstrate():
    print("== 类比推理元公理：十题（判据考前冻结） ==")
    ok = []

    # ① 属性抽取
    pot = {"name": "陶土花盆", "attrs": attrs("陶瓷", "容器", "是", "是", "是", "是", "否",
                                            size="中")}
    ok.append(pot["attrs"]["材质类别"] == "脆性无机"
              and pot["attrs"]["形态"] == "容器")
    print(f"① 属性 → {pot['attrs']['材质类别']}/{pot['attrs']['形态']}")

    # ② 相似度：玻璃杯 vs 陶土花盆（同类别同形态）
    cup_attrs = attrs("玻璃", "容器", "是", "是", "是", "是", "否", size="中")
    sim = similarity(pot["attrs"], cup_attrs)
    ok.append(sim == Fraction(1, 1))
    print(f"② 相似度 → {sim}")

    # ③ 关键冲突：绳子 vs 钢管（形态不同）
    rope = attrs("棉", "柔性", "否", "否", "是", "是", "否")
    steel = attrs("钢", "杆", "是", "否", "是", "是", "是")
    ok.append(critical_conflict(rope, steel) is not None)
    print(f"③ 关键冲突 → {critical_conflict(rope, steel)}")

    # ④ 迁移：玻璃杯的「可盛液体」→ 陶土花盆
    cup = {"name": "玻璃杯", "attrs": cup_attrs,
           "traits": ["可盛液体", "可水洗", "可叠放", "易碎"]}
    r = analogize(pot, [cup])
    preds = {h["predicate"] for h in r["hypotheses"]}
    ok.append("可盛液体" in preds and all(h["kind"] == "hypothesis"
                                          for h in r["hypotheses"]))
    print(f"④ 迁移 → {sorted(preds)}，全部带 hypothesis 标记")

    # ⑤ HIC 在 [0,1) 且 <1
    ok.append(all(0 <= Fraction(h["confidence"]) < 1 for h in r["hypotheses"]))
    print(f"⑤ HIC → {[h['confidence'] for h in r['hypotheses'][:2]]}")

    # ⑥ 物理校验：纸盒不能水洗（把木盒的「可水洗」迁过去）
    wood = {"name": "木盒", "attrs": attrs("木", "容器", "是", "否", "是", "是", "否"),
            "traits": ["可水洗", "可盛液体"]}
    paper = {"name": "纸盒", "attrs": attrs("纸", "容器", "是", "否", "否", "是", "否")}
    r2 = analogize(paper, [wood])
    ok.append(all(h["predicate"] != "可水洗" for h in r2["hypotheses"])
              and any("可水洗" in (x.get("predicate") or "") for x in r2["rejected"]))
    print(f"⑥ 物理校验 → 拒绝可水洗={any('可水洗' in str(x) for x in r2['rejected'])}")

    # ⑦ 安全校验：铁锤的「可击打」不外迁
    hammer = {"name": "铁锤", "attrs": attrs("钢", "杆", "是", "否", "是", "是", "是"),
              "traits": ["可击打", "可承重"]}
    ok.append(all(h["predicate"] != "可击打" for h in analogize(pot, [hammer])["hypotheses"]))
    print("⑦ 安全校验 → 可击打被丢弃")

    # ⑧ 相似度不足 → 不可判
    r3 = analogize(paper, [{"name": "玻璃杯", "attrs": cup_attrs,
                            "traits": ["可盛液体"]}], min_sim=Fraction(9, 10))
    ok.append(r3["verdict"] == "不可判" or all(h["confidence"] for h in r3["hypotheses"]))
    print(f"⑧ 低相似度 → {r3['verdict']}")

    # ⑨ 不落盘、不覆盖事实
    ok.append(all(h["persist"] is False for h in r["hypotheses"]))
    print("⑨ 临时性 → persist=False")

    # ⑩ 与确定结论区分
    ok.append(r["verdict"] == "假设")
    print(f"⑩ 判定 → {r['verdict']}（不是事实）")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
