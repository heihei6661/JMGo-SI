# -*- coding: utf-8 -*-
"""blend.py —— 按人类创造的三个机制来做：结构类比 / 概念混合 / 生成后自评。

人类为什么能创造（可计算的简化版）：
  1. 结构类比（Gentner）：不看表面像不像，看**关系结构**是否同构。
     例：手机的「缺电→停」和人的「缺觉→注意力下降」，关系都是
     「缺关键输入 → 功能退化」，所以能互相解释。
  2. 概念混合（Fauconnier）：把两个概念空间并置，保留各自结构，
     产生**原来两边都没有的涌现结论**（不是简单相加）。
  3. 生成—评估：一次生成多个候选，按「连贯 / 新颖 / 不通」自评，挑一个。

实现：
  · 关系族（deprivation / accumulation / scarcity / transmission / feedback）
    从 generalize 的类公理里现查，对象只映射到类；
  · 跨类配对 = 新颖度；共享关系族 = 连贯度；矛盾特征 = 扣分；
  · 输出标明「这是类比/假设，不是事实」。

边界：这是结构层创造，不是人类那种带身体经验与情绪的创造；
      关系族是有限原语，但组合空间大；推不出就不造。
"""
import itertools
import random
import re
import time

# 对象 → 类（最小本体，不写句子）
_INV = {
    "手机": "device", "电脑": "device", "汽车": "vehicle", "无人机": "device",
    "电池": "device", "冰箱": "device",
    "人": "human", "猫": "animal", "鸟": "animal",
    "树": "plant", "花": "plant",
    "钱": "resource", "时间": "resource",
    "谣言": "info", "消息": "info",
    "团队": "social", "朋友圈": "social",
    "火": "natural", "水": "natural", "冰": "natural", "雨": "natural",
    "熬夜": "behavior", "拖延": "behavior", "学习": "behavior",
}

# 关系族：名字 → (需要的属性集合之一, 人话)
_FAMILIES = {
    "deprivation": (("stops_without_energy", "attention_down", "weak", "energy_down"),
                    "缺了关键输入，功能就会退化"),
    "accumulation": (("worn", "lifespan_down", "damaged", "spoiled"),
                     "持续使用/累积，损耗越来越大"),
    "scarcity": (("value_up",), "越稀缺越被争抢"),
    "transmission": (("distorted", "copyable"), "每传一手，就变一次形"),
    "feedback": (("memory_down", "errors_up"), "一环掉了，下一环跟着掉"),
}


def _traits(obj):
    """对象的「可能属性」：用全部条件探针去推，得到该类能走到的属性，
    而不是只跑无条件闭包（否则人的 attention_down 永远推不出来）。"""
    cls = _INV.get(obj)
    if not cls:
        return cls, set()
    try:
        import generalize as G
        conds = [n for n, _p in G._COND_CUES]
        props, _d, _o = G._closure(cls, conds)
        return cls, set(props)
    except Exception:
        return cls, set()


def _families_of(obj):
    """关系族 = 该类在「全部条件」下能推出的属性里，命中了哪些结构特征。"""
    _cls, tr = _traits(obj)
    out = []
    for name, (keys, desc) in _FAMILIES.items():
        if any(k in tr for k in keys):
            out.append((name, desc))
    return out


_GROUP = {
    "device": "machine", "vehicle": "machine", "artifact": "machine",
    "human": "living", "animal": "living", "plant": "living",
    "natural": "nature", "resource": "abstract", "info": "abstract",
    "social": "abstract", "behavior": "abstract", "emotion": "abstract",
    "place": "abstract", "food": "living", "process": "abstract",
}


def _cross(a, b):
    ca, _ = _traits(a)
    cb, _ = _traits(b)
    if ca == cb:
        return False
    # 跨「大类」才算新颖（机器/生物/自然/抽象），同类机器之间不算
    return _GROUP.get(ca, ca) != _GROUP.get(cb, cb)


def analogy(seed=None):
    """跨类结构类比：找两个不同类、共享同一关系族的对象。"""
    r = random.Random(seed if seed is not None else time.time_ns())
    objs = list(_INV)
    pairs = []
    for a, b in itertools.permutations(objs, 2):
        if not _cross(a, b):
            continue
        fa = dict(_families_of(a))
        fb = dict(_families_of(b))
        shared = set(fa) & set(fb)
        for fam in shared:
            pairs.append((a, b, fam, fa[fam]))
    if not pairs:
        return None
    r.shuffle(pairs)
    a, b, fam, desc = pairs[0]
    ca, cb = _INV[a], _INV[b]
    try:
        import generalize as G
        ca, cb = G._CLASS_ZH.get(ca, ca), G._CLASS_ZH.get(cb, cb)
    except Exception:
        pass
    text = (f"{a}和{b}不是同一类东西（一个{ca}，一个{cb}），但结构上像："
            f"都符合「{desc}」。所以拿其中一个的道理去理解另一个，常常能推对。"
            "这是类比，不是事实断言。")
    return {"kind": "analogy", "text": text, "score": 3, "family": fam,
            "a": a, "b": b}


def blend(seed=None):
    """概念混合：取两个不同类对象，保留各自结构，生成一个涌现结论。"""
    r = random.Random(seed if seed is not None else time.time_ns())
    objs = list(_INV)
    r.shuffle(objs)
    for a, b in itertools.permutations(objs, 2):
        if not _cross(a, b):
            continue
        ca, ta = _traits(a)
        cb, tb = _traits(b)
        fa = _families_of(a)
        fb = _families_of(b)
        if not fa or not fb:
            continue
        # 只混合有结构共性的两个概念，避免纯胡说
        if not (set(dict(fa)) & set(dict(fb))):
            continue
        fam = r.choice(list(set(dict(fa)) & set(dict(fb))))
        desc = dict(fa)[fam]
        try:
            import generalize as G
            ca_z, cb_z = G._CLASS_ZH.get(ca, ca), G._CLASS_ZH.get(cb, cb)
        except Exception:
            ca_z, cb_z = ca, cb
        text = (f"把「{a}」和「{b}」掺一起想：{a}是{ca_z}，{b}是{cb_z}，"
                f"两边都符合「{desc}」。混出来的新结论是——"
                f"如果给{a}加上{b}的关键约束，它会先在「{desc}」这一步出问题；"
                "反过来也成立。这是概念混合的假设，不是事实。")
        return {"kind": "blend", "text": text, "score": 2, "family": fam,
                "a": a, "b": b}
    return None


def _self_check(cand):
    """生成后自评：连贯（有共享结构）、新颖（跨类）、不绝对化。"""
    t = cand.get("text") or ""
    if not t:
        return False, "空"
    if re.search(r"一定|必然|百分百", t):
        return False, "绝对化"
    if "类比" not in t and "假设" not in t:
        return False, "未标性质"
    if not cand.get("family"):
        return False, "无共享结构"
    return True, ""


def create(seed=None, prefer=None):
    """生成多个候选 → 自评 → 选一个。模拟人类的生成-评估循环。"""
    cands = []
    for k in range(3):
        s = (seed or int(time.time_ns())) + k * 17
        if prefer == "blend":
            c = blend(s) or analogy(s)
        else:
            c = analogy(s) or blend(s)
        if c:
            ok, why = _self_check(c)
            if ok:
                cands.append(c)
    if not cands:
        return None
    # 新颖度：跨类已保证；优先类比（结构映射更稳）
    cands.sort(key=lambda c: (c["kind"] == "analogy", c["score"]), reverse=True)
    best = cands[0]
    best["candidates"] = len(cands)
    return best


def demonstrate():
    print("== 结构类比 / 概念混合 / 自评（判据考前冻结） ==")
    ok = []

    c = analogy(seed=1)
    ok.append(bool(c) and c["kind"] == "analogy" and "结构" in c["text"])
    print("① 跨类结构类比：", (c or {}).get("text", "")[:60])

    c2 = analogy(seed=1)
    ok.append(c2["a"] == c["a"] and c2["b"] == c["b"])   # 同 seed 复现
    print("② 同 seed 可复现（不是乱随机）")

    b = blend(seed=2)
    ok.append(bool(b) and b["kind"] == "blend" and "假设" in b["text"])
    print("③ 概念混合出涌现结论：", (b or {}).get("text", "")[:60])

    # 自评：绝对化/无结构被拒
    ok.append(not _self_check({"text": "这一定是真的", "family": "x", "kind": "analogy"})[0])
    ok.append(not _self_check({"text": "随便说说，像吧", "family": "", "kind": "blend"})[0])
    print("④ 自评拒绝绝对化/无共享结构的候选")

    # 跨类才配对
    ok.append(all(_cross(a, b) for a, b, *_ in
                  [(x["a"], x["b"]) for x in [c] if x]))
    print("⑤ 只在不同类之间做类比（同类不硬凑）")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
