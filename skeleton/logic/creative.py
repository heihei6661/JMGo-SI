# -*- coding: utf-8 -*-
"""creative.py —— 从推理结果现造新东西（不是背素材表）。

关键区别：
    旧版：手写「水→越洗越脏」「铅笔→越用越矮」——换题材就得补表。
    现在：只维护「对象 → 类」这一层最小本体；属性用 generalize 的
          类公理现推，句子用结构语法现组。换对象/换题材不需要补句子。

四种创造结构（可扩展的"语法"，不是答案）：
    谜语：什么东西 {属性1}，还 {属性2}？          （矛盾/并列）
    冷笑话：我问 {对象}：你为什么 {属性1}？它说：{属性2}。
    类比：{A} 和 {B} 都 {共同属性}——所以…
    如果：如果 {对象} {条件}，会怎样？按 {类} 公理：{后果}。

诚实边界：
    · 这是「推理结果 + 语法」的组合创造，不是从虚无中生有；
    · 属性必须来自现有公理，推不出就不造（不编事实）；
    · 不好笑/不通就明说，可换一条。
"""
import random
import re
import time

# 最小本体：对象 → 类（只维护这一层；属性从类公理推）
_INV = {
    "手机": "device", "电脑": "device", "无人机": "device", "冰箱": "device",
    "台灯": "device", "电池": "device",
    "汽车": "vehicle", "地铁": "vehicle", "自行车": "vehicle",
    "桌子": "artifact", "锅": "artifact", "刀": "artifact", "伞": "artifact",
    "书": "artifact", "镜子": "artifact", "钥匙": "artifact",
    "猫": "animal", "狗": "animal", "鸟": "animal",
    "树": "plant", "花": "plant",
    "饭": "food", "面包": "food", "牛奶": "food",
    "雨": "natural", "雪": "natural", "云": "natural", "冰": "natural",
    "钱": "resource", "时间": "resource",
    "消息": "info", "谣言": "info", "照片": "info",
    "生气": "emotion", "焦虑": "emotion", "孤独": "emotion",
    "团队": "social", "朋友圈": "social",
    "学校": "place", "家": "place",
    "熬夜": "behavior", "拖延": "behavior",
}


# 只补「属性 → 人话」的语言映射（不是对象素材；换对象不用改）
_EXTRA = {
    "needs_energy": "离不开能源",
    "wearable": "会随使用变旧",
    "breakable": "会坏",
    "made_by_human": "是人做出来的",
    "has_function": "有固定用途",
    "weather_sensitive": "受天气影响",
    "needs_food": "得吃东西",
    "needs_sleep": "得睡觉",
    "attention_limited": "注意力有限",
    "emotional": "有情绪",
    "social_need": "需要和人打交道",
    "fallible": "会犯错",
    "needs_water": "得喝水",
    "needs_light": "得见光",
    "perishable": "会变质",
    "needs_storage": "要妥善存放",
    "physical_law": "受物理规律约束",
    "cyclic": "有周期",
    "finite": "有限",
    "copyable": "能复制",
    "distortable": "会失真",
    "decays": "会随时间淡",
    "affects_decision": "影响判断",
    "reciprocal": "讲互惠",
    "trust_builds": "靠一致行为积累信任",
    "bounded": "有边界",
    "has_rules": "有规则",
    "costs_time": "花时间",
    "costs_energy": "耗精力",
    "context_dependent": "看情境",
    "repeatable": "能重复",
}


def _facts(obj):
    """对象 → 现推的属性短语列表（来自类公理，不写死）。"""
    cls = _INV.get(obj)
    if not cls:
        return cls, []
    try:
        import generalize as G
        props, _d, order = G._closure(cls, ())
        out = []
        for p in list(G._inherited_base(cls)) + list(order):
            say = _EXTRA.get(p) or G._SAY.get(p)
            if say and say not in out:
                out.append(say)
        return cls, out[:6]
    except Exception:
        return cls, []


def _novel(key, now):
    try:
        import os
        import json
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "creative_state.json")
        try:
            with open(path, encoding="utf-8") as fh:
                st = json.load(fh)
        except Exception:
            st = {}
        if now - float(st.get(key, 0)) < 3600:
            return False
        st[key] = now
        # 只留最近 200 条
        if len(st) > 200:
            st = dict(sorted(st.items(), key=lambda x: -x[1])[:200])
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(st, fh)
        return True
    except Exception:
        return True


def _split(say):
    """把属性短语切成可放进题面的短句。"""
    s = str(say or "").strip()
    s = re.split(r"[；。，,]", s)[0]
    return s[:18]


def make(text="", seed=None):
    """按请求挑一种结构，现造一条。返回 (kind, 文本)。"""
    t = str(text or "")
    r = random.Random(seed if seed is not None else time.time_ns())
    objs = [o for o in _INV if len(_facts(o)[1]) >= 2]
    if not objs:
        return "none", "我现在推不出可用的属性，不硬造。"

    # 人类式创造：结构类比 / 概念混合（优先于共享表面属性）
    if re.search(r"比方|类比|比喻|像什么", t):
        try:
            import blend as _B
            c = _B.analogy()
            if c:
                return "analogy", c["text"]
        except Exception:
            pass
    if re.search(r"发明|新点子|没听过|创意|创造", t):
        try:
            import blend as _B
            c = _B.create(prefer="blend")
            if c:
                return "blend", c["text"]
        except Exception:
            pass

    if re.search(r"笑话|段子|逗", t):
        kind = "joke"
    elif re.search(r"谜语|猜|谜", t):
        kind = "riddle"
    elif re.search(r"比喻|类比|像什么|打个比方", t):
        kind = "analogy"
    elif re.search(r"如果|假设|万一", t):
        kind = "whatif"
    else:
        kind = r.choice(("riddle", "joke", "analogy", "whatif"))

    if kind == "analogy":
        # 找两个不同类、共享一个属性的对象
        pairs = []
        for a in objs:
            ca, fa = _facts(a)
            for b in objs:
                cb, fb = _facts(b)
                if ca == cb or a >= b:
                    continue
                shared = [x for x in fa if x in fb]
                if shared:
                    pairs.append((a, b, shared[0]))
        if pairs:
            r.shuffle(pairs)
            for a, b, shared in pairs[:10]:
                key = f"ana:{a}:{b}:{shared}"
                if _novel(key, time.time()):
                    return "analogy", (f"{a}和{b}有个共同点：都{_split(shared)}。"
                                       f"所以拿一个的道理去理解另一个，通常也成立。")
            a, b, shared = pairs[0]
            return "analogy", f"{a}和{b}都{_split(shared)}——一个的道理能套到另一个上。"

    if kind == "whatif":
        obj = r.choice(objs)
        cls, facts = _facts(obj)
        cond = r.choice(("没电了", "用久了", "进水了", "一直超负荷", "缺维护"))
        try:
            import generalize as G
            q = f"如果{obj}{cond}会怎样"
            res = G.answer(q)
            if res:
                return "whatif", f"我自己推一个：{obj}{cond}会怎样？{res['answer']}"
        except Exception:
            pass
        try:
            import generalize as G
            zh = G._CLASS_ZH.get(cls, cls)
        except Exception:
            zh = cls
        return "whatif", (f"我自己推一个：{obj}如果{cond}，按「{zh}」的公理，"
                          f"先受影响的是「{_split(facts[0])}」。")

    # 笑话只用「有后果」的属性，避免“你为什么是人做出来的”这种尬句
    joke_objs = [o for o in objs
                 if len([f for f in _facts(o)[1]
                         if re.search(r"会|就|先|越|受|得|必须", f)]) >= 2]
    if kind == "joke" and joke_objs:
        obj = r.choice(joke_objs)
        facts = [f for f in _facts(obj)[1]
                 if re.search(r"会|就|先|越|受|得|必须", f)]
    else:
        obj = r.choice(objs)
        facts = _facts(obj)[1]
    cls = _INV.get(obj)
    if len(facts) < 2:
        return "none", "推不出第二个属性，换一个对象。"
    a, b = _split(facts[0]), _split(facts[1])
    if kind == "joke":
        key = f"joke:{obj}:{a}"
        tmpl = r.choice((
            "我编个冷笑话：我问{obj}，你为什么{a}？它说：我还有个毛病——{b}。",
            "我问{obj}：{a}不累吗？它说：还行，就是{b}。",
            "冷知识：{obj}{a}；更冷的是，它{b}。",
        ))
        return "joke", tmpl.format(obj=obj, a=a, b=b)
    key = f"rid:{obj}:{a}:{b}"
    return "riddle", f"考你一个：什么东西{a}，还{b}？（答案：{obj}）"


def demonstrate():
    print("== 从推理现造（判据考前冻结） ==")
    ok = []

    # 属性来自推理层，不是手写表
    cls, facts = _facts("手机")
    ok.append(cls == "device" and len(facts) >= 1)
    print("① 对象只映射到类，属性现推：手机→", facts[:2])

    kind, s = make("给我讲个笑话", seed=1)
    ok.append(kind == "joke" and ("我问" in s or "冷知识" in s))
    print("② 笑话由属性组合：", s[:52])

    kind, s = make("出个谜语", seed=2)
    ok.append(kind == "riddle" and "什么东西" in s)
    print("③ 谜语由两个属性拼：", s[:52])

    kind, s = make("打个比方", seed=3)
    ok.append(kind == "analogy" and "共同点" in s or "都" in s)
    print("④ 类比：找跨类共同属性：", s[:52])

    kind, s = make("如果会怎样", seed=4)
    ok.append(kind == "whatif")
    print("⑤ 假设推演：", s[:52])

    # 换对象不需要补素材：任何映射到类的对象都能造
    ok.append(_facts("冰箱")[0] == "device" and len(_facts("冰箱")[1]) >= 1)
    print("⑥ 换对象（冰箱）不补表，属性同样现推")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
