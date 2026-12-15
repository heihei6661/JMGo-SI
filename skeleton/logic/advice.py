# -*- coding: utf-8 -*-
"""advice.py —— 情感/人际建议（本地常识，不联网）。

适用：怎么哄人、怎么安慰、怎么道歉、生气/难过/紧张怎么办。
做法：先认出「对象情绪 + 场景」，再从情感常识里取应对/禁忌/表现，
      组装成 3 条可执行建议；**标明是常识建议，不是事实断言**。

边界：
  · 不做心理诊断，不替对方贴标签；
  · 不承诺“一定有用”；
  · 识别不出情感场景 → 返回 None，交给其他管线。
"""
import re

MOODS = {
    "低落": ("难过", "伤心", "失落", "沮丧", "不开心", "委屈", "低落", "哭了"),
    "不满": ("生气", "愤怒", "发火", "不爽", "不满", "闹脾气"),
    "紧张": ("紧张", "焦虑", "害怕", "担心", "不安", "压力大"),
    "疲惫": ("累", "疲惫", "没力气", "熬夜"),
}

# 情绪 → (先做什么, 不要做什么, 可以做什么)
TABLE = {
    "低落": ("先听她/他把话说完，别急着给建议",
             "别讲大道理，也别说“这有什么好难过的”",
             "复述你听到的感受，再问“你想让我陪着，还是一起想办法？”"),
    "不满": ("先承认对方的感受，别急着解释自己",
             "别反驳、别翻旧账、别用“但是”接话",
             "说清楚你准备怎么改，并给一个具体时间点"),
    "紧张": ("把话说慢、说具体，先给对方确定的信息",
             "别催、别说“别紧张就好了”",
             "把大任务拆成一步，先做最小的一件"),
    "疲惫": ("先让对方休息，别在这个时候谈难题",
             "别追问细节、别安排新任务",
             "帮对方挡掉一件小事，或者说“今天先到这儿”"),
}

SCENES = {
    "哄": "低落", "安慰": "低落", "难过": "低落", "伤心": "低落",
    "生气": "不满", "道歉": "不满", "歉": "不满", "吵架": "不满", "闹脾气": "不满",
    "紧张": "紧张", "焦虑": "紧张", "害怕": "紧张",
    "累": "疲惫", "疲惫": "疲惫",
}


def _mood_of(text):
    for mood, words in MOODS.items():
        if any(w in text for w in words):
            return mood
    for w, mood in SCENES.items():
        if w in text:
            return mood
    return None


def advise(text):
    """→ {"answer"} 或 None。"""
    t = str(text or "")
    if not t:
        return None
    mood = _mood_of(t)
    if not mood:
        return None
    intent = re.search(r"哄|安慰|道歉|怎么办|怎么|如何|该", t)
    if not intent and not (len(t) <= 12 and re.match(r"^[我他她]", t)):
        return None
    first, avoid, do = TABLE[mood]
    ans = (f"按常识给个建议（不是事实判断，也不保证一定有效）：\n"
           f"1) {first}。\n2) {avoid}。\n3) {do}。\n"
           "如果对方愿意说，就多听少评判；不愿意说，就先陪着，别逼问。")
    # 常识库条目只作为内部依据，不念给用户听（“常见表现：眉头紧锁”不是建议）
    evidence = []
    try:
        import cs_seed as CS
        for o in CS.official():
            if (o.get("category") == "情感"
                    and str(o.get("subject", "")).startswith(mood)):
                evidence.append(f"{o.get('subject')}·{o.get('predicate')}："
                                f"{o.get('object')}")
                if len(evidence) >= 2:
                    break
    except Exception:
        pass
    return {"answer": ans, "mood": mood, "evidence": evidence}


def demonstrate():
    print("== 情感建议：八题（判据考前冻结） ==")
    ok = []
    r1 = advise("怎么哄女孩子")
    ok.append(r1 and "先听" in r1["answer"] and "不是事实判断" in r1["answer"])
    print(f"① 怎么哄女孩子 → {r1['mood'] if r1 else None}｜{r1['answer'][:24] if r1 else ''}…")

    r2 = advise("朋友很难过怎么安慰")
    ok.append(r2 and r2["mood"] == "低落")
    print(f"② 安慰难过 → {r2['mood'] if r2 else None}")

    r3 = advise("她生气了怎么办")
    ok.append(r3 and r3["mood"] == "不满")
    print(f"③ 生气 → {r3['mood'] if r3 else None}")

    r4 = advise("怎么跟人道个歉")
    ok.append(r4 is not None)
    print(f"④ 道歉 → {r4['mood'] if r4 else None}")

    r5 = advise("我有点焦虑")
    ok.append(r5 and r5["mood"] == "紧张")
    print(f"⑤ 焦虑 → {r5['mood'] if r5 else None}")

    ok.append(advise("什么是过拟合") is None)
    ok.append(advise("今天天气怎么样") is None)
    print("⑥ 非情感问题 → None")

    ok.append(advise("怎么哄女孩子")["answer"] == advise("怎么哄女孩子")["answer"])
    print("⑦ 同输入同输出 → 稳定")

    ok.append(advise("") is None)
    print("⑧ 空输入 → None")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
