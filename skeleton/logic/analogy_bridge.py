# -*- coding: utf-8 -*-
"""analogy_bridge.py —— 把「类比元公理」接进回答链路：先自己想，再上网。

输入一句自然语言问题，尽量从**问题里的线索**抽出新实体的物理属性：
  材质词（陶瓷/玻璃/铁/木/纸/布/塑料…）
  形态后缀（杯/碗/盆/盒/瓶/桶/袋/绳/杆/板…）
  明确属性（防水/耐热/易碎…）

然后拿它和一组已知实体做类比（logic/analogy.py），
只输出**带 hypothesis 标记的推测**；线索不够就返回 None，交给联网。

边界：不猜社会/情绪/意图；关键属性冲突直接放弃（宁可不答）。
"""
import os
import re
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from analogy import attrs, analogize

MATERIAL_WORDS = (
    ("陶瓷", "陶瓷"), ("陶", "陶瓷"), ("瓷", "陶瓷"),
    ("玻璃", "玻璃"), ("不锈钢", "钢"), ("钢", "钢"), ("铁", "铁"),
    ("铝", "铝"), ("铜", "铜"), ("木", "木"), ("竹", "木"),
    ("纸", "纸"), ("布", "布"), ("棉", "布"), ("麻", "布"),
    ("塑料", "塑料"), ("橡胶", "橡胶"), ("硅胶", "橡胶"),
)
SHAPE_SUFFIX = {
    "杯": "容器", "碗": "容器", "盆": "容器", "盒": "容器", "瓶": "容器",
    "桶": "容器", "罐": "容器", "箱": "容器", "壶": "容器", "锅": "容器",
    "袋": "柔性", "布": "柔性", "绳": "柔性", "线": "柔性", "衣": "柔性",
    "杆": "杆", "棍": "杆", "棒": "杆", "管": "杆", "柱": "杆",
    "板": "薄片", "片": "薄片", "纸": "薄片", "膜": "薄片",
}
PRED_MAP = (
    ("装水", "可盛液体"), ("盛水", "可盛液体"), ("盛液体", "可盛液体"),
    ("水洗", "可水洗"), ("洗", "可水洗"),
    ("微波", "可微波"), ("加热", "可加热"), ("烧", "可加热"),
    ("叠", "可叠放"), ("摞", "可叠放"),
    ("承重", "可承重"), ("压", "可承重"),
    ("碎", "易碎"), ("摔", "易碎"),
)

# 已知实体库（attrs 由 analogy.attrs 构造）
KNOWN = [
    {"name": "玻璃杯", "attrs": attrs("玻璃", "容器", "是", "是", "是", "是", "否"),
     "traits": ["可盛液体", "可水洗", "易碎", "可微波"]},
    {"name": "陶瓷碗", "attrs": attrs("陶瓷", "容器", "是", "是", "是", "是", "否"),
     "traits": ["可盛液体", "可水洗", "易碎", "可微波"]},
    {"name": "不锈钢锅", "attrs": attrs("钢", "容器", "是", "否", "是", "是", "是"),
     "traits": ["可加热", "可盛液体", "可承重"]},
    {"name": "塑料盆", "attrs": attrs("塑料", "容器", "是", "否", "是", "否", "否"),
     "traits": ["可盛液体", "可水洗"]},
    {"name": "木盒", "attrs": attrs("木", "容器", "是", "否", "是", "是", "否"),
     "traits": ["可水洗", "可承重"]},
    {"name": "纸箱", "attrs": attrs("纸", "容器", "是", "否", "否", "是", "否"),
     "traits": ["可承重"]},
    {"name": "帆布袋", "attrs": attrs("布", "柔性", "否", "否", "是", "是", "否"),
     "traits": ["可水洗", "可盛液体"]},
    {"name": "钢管", "attrs": attrs("钢", "杆", "是", "否", "是", "是", "是"),
     "traits": ["可承重"]},
]


def _material(text):
    for w, m in MATERIAL_WORDS:
        if w in text:
            return m
    return None


def _shape(subject):
    for ch in reversed(subject):
        if ch in SHAPE_SUFFIX:
            return SHAPE_SUFFIX[ch]
    return None


def attrs_from_question(q, subject):
    mat = _material(subject) or _material(q)
    shape = _shape(subject)
    if not mat or not shape:
        return None
    rigid = "否" if shape == "柔性" else "是"
    fragile = "是" if mat in ("陶瓷", "玻璃") else "否"
    water = "否" if mat == "纸" else "是"
    heat = "否" if mat in ("塑料", "橡胶") else "是"
    conduct = "是" if mat in ("铁", "钢", "铝", "铜") else "否"
    if "防水" in q:
        water = "是"
    if "不耐热" in q:
        heat = "否"
    if "易碎" in q:
        fragile = "是"
    return attrs(mat, shape, rigid, fragile, water, heat, conduct)


def _predicate(q):
    for w, p in PRED_MAP:
        if w in q:
            return p
    return None


_ST = None


def _structure():
    """按文件路径加载逻辑层 structure，避免被 emerge/structure 同名顶掉。"""
    global _ST
    if _ST is None:
        import importlib.util as _ilu
        path = os.path.join(_HERE, "structure.py")
        spec = _ilu.spec_from_file_location("_logic_structure", path)
        mod = _ilu.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _ST = mod
    return _ST


def infer(q):
    """→ {"answer","hypotheses"} 或 None（线索不足/不成立）。"""
    try:
        subject = str(_structure().extract(q).get("subject") or "")
    except Exception:
        subject = ""
    if not subject:
        return None
    a = attrs_from_question(q, subject)
    if a is None:
        return None
    pred = _predicate(q)
    r = analogize({"name": subject, "attrs": a}, KNOWN)
    if not r["hypotheses"]:
        return None
    if pred:
        hits = [h for h in r["hypotheses"] if h["predicate"] == pred]
        if not hits:
            # 明确问的这条推不出来 → 不编，交给联网
            return None
        r["hypotheses"] = hits
    h = r["hypotheses"][0]
    conf = float(__import__("fractions").Fraction(h["confidence"]))
    ans = (f"没查到「{subject}」的直接资料。按材质和形状推测："
           f"{h['predicate']}（置信 {conf:.2f}，"
           f"依据「{h['based_on']}」；这是假设，不是事实）。"
           "要我上网核实吗？")
    return {"answer": ans, "hypotheses": r["hypotheses"]}


def demonstrate():
    print("== 类比接入：八题（判据考前冻结） ==")
    ok = []
    cases = [
        ("陶土花盆能装水吗", "可盛液体"),
        ("玻璃杯子能微波吗", "可微波"),
        ("纸盒能水洗吗", None),
        ("塑料盆能加热吗", None),
        ("钢管能承重吗", "可承重"),
        ("帆布袋能装水吗", None),   # 柔性容器：物理校验不通过，拒绝
    ]
    for q, want in cases:
        r = infer(q)
        pred = r["hypotheses"][0]["predicate"] if r else None
        ok.append(pred == want)
        print(f"  {q:<14} → {pred}（期望 {want}）")

    ok.append(infer("什么是过拟合") is None)
    ok.append(infer("今天天气怎么样") is None)
    print(f"  知识问题 → None={infer('什么是过拟合') is None}")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
