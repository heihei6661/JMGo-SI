# -*- coding: utf-8 -*-
"""
mastery.py —— 三层掌握度（表层 / 语义 / 直觉）。

定位：回答「懂到什么程度」，而不是「知不知道」。
  · 真假归 logic/truth.py（支持 / 弱 / 未知 / 矛盾）
  · 知不知道归 think/selfmodel.py（OK / GAP / AMBIGUOUS / ...）
  · 懂多深归本模块（0~3 层，序数）

三层判据（全是探针，不是自评）：
  表层：能认出——四个说法里挑出对的 / 能和相近概念区分
  语义：能解释——说清「为什么」，不是复述定义
  直觉：能应用——给一个没见过的场景能举例子 / 迁移

计分（零浮点，精确有理数）：
  每层记 (pass, fail)，层置信 = Laplace (pass+1)/(pass+fail+2)
  层通过 ⇔ 置信 > 1/2 ⇔ pass > fail
  掌握深度 = 从表层往上「连续」通过的层数（0..3）

为什么用序数不用加权总分：
  三层是先后关系（说不出为什么，就谈不上会应用），不是可交换的分项；
  20/30/50 之类权重是拍脑袋常数。深度 2 的含义永远是「会说不会用」，
  与权重无关，可被追问、可被反例推翻。

落盘：think/mastery_book.json（纯 JSON，只存整数计数）
"""
import json
import os
import tempfile
from fractions import Fraction

_HERE = os.path.dirname(os.path.abspath(__file__))
BOOK = os.path.join(_HERE, "mastery_book.json")

LAYERS = ("表层", "语义", "直觉")
_DEPTH_NAME = ("未入门", "表层", "语义", "直觉")

_PROBE = {
    "表层": "不用解释，只认一下：「{c}」是什么？四个说法里能挑出对的吗？它和相近概念差在哪？",
    "语义": "用你自己的话说清楚：「{c}」为什么是这样？不是复述定义，说因果。",
    "直觉": "给一个没见过的场景：「{c}」什么时候该用？举一个你自己的例子。",
}


def probe(concept, layer):
    """返回该层的探针问句（只问，不判）。"""
    if layer not in LAYERS:
        raise ValueError(f"未知层：{layer}")
    return _PROBE[layer].format(c=concept)


def _load():
    if not os.path.exists(BOOK):
        return {"items": {}}
    try:
        with open(BOOK, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:
        return {"items": {}}
    d.setdefault("items", {})
    return d


def _save(d):
    with open(BOOK, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, separators=(",", ":"))


def record(concept, layer, ok):
    """记一次探针结果：ok=True 过，False 没过。返回该层 (pass, fail)。"""
    c = (concept or "").strip()
    if not c:
        raise ValueError("缺少概念")
    if layer not in LAYERS:
        raise ValueError(f"未知层：{layer}")
    d = _load()
    row = d["items"].setdefault(c, {})
    st = row.setdefault(layer, [0, 0])
    st[0 if ok else 1] += 1
    _save(d)
    return tuple(st)


def _conf(p, f):
    return Fraction(p + 1, p + f + 2)          # Laplace 预测概率


def assess(concept):
    """返回掌握档案：每层计数/置信/是否通过 + 深度 + 下一步动作。"""
    c = (concept or "").strip()
    d = _load()
    row = d["items"].get(c, {})
    layers = {}
    for lyr in LAYERS:
        p, f = row.get(lyr, [0, 0])
        conf = _conf(p, f)
        layers[lyr] = {
            "pass": p, "fail": f,
            "conf": f"{conf.numerator}/{conf.denominator}",
            "tested": (p + f) > 0,
            "ok": conf > Fraction(1, 2),
        }
    depth = 0
    for lyr in LAYERS:                         # 先决关系：断一层就停
        if not layers[lyr]["tested"] or not layers[lyr]["ok"]:
            break
        depth += 1
    return {
        "concept": c,
        "layers": layers,
        "depth": depth,
        "level": _DEPTH_NAME[depth],
        "unmeasured": [l for l in LAYERS if not layers[l]["tested"]],
        "next": plan(c, depth, layers),
    }


def plan(concept, depth=None, layers=None):
    """按深度给下一步动作（不是打分，是动作）。"""
    if depth is None:
        a = assess(concept)
        return a["next"]
    if depth == 0:
        if layers and not layers["表层"]["tested"]:
            return f"先做表层探针：让它认出「{concept}」——{probe(concept, '表层')}"
        return f"回到定义：换一种说法重讲「{concept}」，再做一次表层探针"
    if depth == 1:
        return f"只记住了，不算会：追问「为什么」，做语义探针——{probe(concept, '语义')}"
    if depth == 2:
        return f"会说不会用：给一个没见过的场景，做直觉探针——{probe(concept, '直觉')}"
    return f"「{concept}」三层都过：换下一个概念，或做跨领域迁移"


def stats():
    d = _load()
    out = {"概念数": len(d["items"]), "分层计数": {}}
    for lyr in LAYERS:
        p = sum(v.get(lyr, [0, 0])[0] for v in d["items"].values())
        f = sum(v.get(lyr, [0, 0])[1] for v in d["items"].values())
        out["分层计数"][lyr] = (p, f)
    return out


if __name__ == "__main__":
    print("== 三层掌握度：探针计分 + 先决序数 + 下一步动作 ==")
    fd, tmp = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    os.remove(tmp)
    old = BOOK
    ok = []
    try:
        BOOK = tmp
        c = "监督学习"

        a0 = assess(c)
        ok.append(a0["depth"] == 0 and not a0["layers"]["表层"]["tested"])
        print(f"【第1题】没测过 → 深度 {a0['depth']}（{a0['level']}），下一步：{a0['next'][:24]}…")

        record(c, "表层", True)
        a1 = assess(c)
        ok.append(a1["depth"] == 1 and a1["level"] == "表层")
        print(f"【第2题】表层过 → 深度 {a1['depth']}（{a1['level']}），下一步：{a1['next'][:22]}…")

        record(c, "语义", True)
        a2 = assess(c)
        ok.append(a2["depth"] == 2 and "会说不会用" in a2["next"])
        print(f"【第3题】语义也过 → 深度 {a2['depth']}（{a2['level']}），下一步：{a2['next'][:22]}…")

        record(c, "直觉", True)
        a3 = assess(c)
        ok.append(a3["depth"] == 3 and "迁移" in a3["next"])
        print(f"【第4题】三层全过 → 深度 {a3['depth']}（{a3['level']}）")

        # 先决关系：表层没过，语义过了也不算深度
        record("交叉验证", "语义", True)
        a4 = assess("交叉验证")
        ok.append(a4["depth"] == 0 and a4["layers"]["语义"]["ok"])
        print(f"【第5题】表层未过、语义过 → 深度 {a4['depth']}（不越级）")

        # 重复探针：3 过 1 败 → 置信 4/6=2/3 通过；重载后一致
        for _ in range(3):
            record("重复探针", "表层", True)
        record("重复探针", "表层", False)
        a5 = assess("重复探针")
        ok.append(a5["layers"]["表层"]["conf"] == "2/3" and a5["depth"] == 1)
        print(f"【第6题】3 过 1 败 → 置信 {a5['layers']['表层']['conf']}，深度 {a5['depth']}")
    finally:
        BOOK = old
        if os.path.exists(tmp):
            os.remove(tmp)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
