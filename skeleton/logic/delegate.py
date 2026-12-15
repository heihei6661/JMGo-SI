# -*- coding: utf-8 -*-
"""delegate.py —— 委派理解：谁要谁做什么（角色 + 动作类别 + 对象）。

为什么需要：
    之前靠「卫生/打扫/出门」这类名词清单识别任务，换一个说法就漏——
    这是打地鼠。这里改成解析结构：
      施事：你/帮我/给我/替我 → 机器人；我/我们 → 用户自己
      动作：从动词归类（物理动手 / 观察 / 定时 / 查信息 / 决策 / 陪伴）
      对象：动作后面的名词短语（不枚举）
    然后按「能力类别」回答：
      物理动手 → 没有执行器，直说 + 给替代（提醒/清单/核对）
      观察     → 没有眼睛，只能定时问/提醒
      定时     → 建任务（交给 autonomy）
      查信息   → 返回 None，交正常回答/联网
      决策     → 给条件框架
      陪伴     → 接住情绪

动作类别是有限闭类（动词就那几类），对象是开放的——所以换名词不需要改代码。
"""
import re

# 动作类别：闭类（有限），不是某个具体任务
_VERB = (
    ("physical", r"打扫|扫地|拖地|收拾|整理|擦|洗|做|煮|做饭|浇|买|拿|搬|修|关|开|倒|"
                 r"扔|晾|收|铺|刷|装|拆|换|喂|遛|接|送"),
    ("sensing", r"看|盯着?|看着|听|检查|观察|留意|注意|守着|盯着点"),
    ("scheduling", r"提醒|叫我|安排|计划|规划|定时|监督|催"),
    ("informing", r"查|搜|问|解释|讲|教|说明|翻译|算|比较|推荐"),
    ("decision", r"选|决定|建议|评估|判断|该不该|要不要"),
    ("social", r"陪|聊|安慰|鼓励|哄|听我说"),
)

_DELEG = re.compile(r"你|帮我|给我|替我|请你|麻烦你|您")


def _class_of(t):
    for cls, pat in _VERB:
        m = re.search(pat, t)
        if m:
            return cls, m.group(0)
    return None, None


def _object_of(t, verb):
    """动作后面的对象（粗切，不枚举名词）。"""
    if not verb:
        return ""
    i = t.find(verb)
    tail = t[i + len(verb):] if i >= 0 else ""
    tail = re.sub(r"^(一下|一遍|这些|那些|这个|那个|点|把|了|的)+", "", tail)
    tail = re.split(r"[，,。；;！!？?]", tail)[0].strip()
    if not tail:
        m = re.search(r"把([^，,。；;！!？?]{1,20})" + re.escape(verb), t)
        if m:
            tail = m.group(1)
    return tail[:24]


def parse(text):
    t = str(text or "").strip()
    cls, verb = _class_of(t)
    actor = "robot" if _DELEG.search(t) else "user"
    return {"actor": actor, "cls": cls, "verb": verb,
            "obj": _object_of(t, verb), "text": t}


_PLAN_OBJ = re.compile(r"计划|方案|规划|安排|决定|表|清单|预算|路线|策略|步骤")


def is_request(text):
    """这句话是不是「要机器人做某事」？"""
    p = parse(text)
    if p["actor"] != "robot" or p["cls"] not in (
            "physical", "sensing", "scheduling"):
        return False
    # 「做计划/做方案/做安排」不是动手类，别抢任务规划
    if p["cls"] == "physical" and _PLAN_OBJ.search(p["obj"] or ""):
        return False
    return True


def capability_reply(p):
    """按能力类别给回答/计划；返回 (reply, kind)。"""
    cls, verb, obj = p["cls"], p["verb"] or "", p["obj"] or ""
    thing = obj or "这件事"
    if cls == "physical":
        return ("这个属于动手类，我先说实话：我没有手、没有轮子，进不了你家，也"
                f"做不了「{verb}{thing}」。我能做的是：把它拆成清单、按你定的时间提醒、"
                "回来跟你核对；实际动手要你或叫人来。你给我一个时间点，我到点提醒。",
                "physical")
    if cls == "sensing":
        return (f"「{verb}{thing}」我盯不了：我没有眼睛看你现实里做没做。"
                "我能做的是定时问一句/提醒你，别当成我在替你看。要的话我给个检查点。",
                "sensing")
    if cls == "scheduling":
        return None, "scheduling"      # 交给 autonomy 建任务
    return None, cls or ""


def demonstrate():
    print("== 委派理解（角色/动作类别/对象） ==")
    ok = []

    p = parse("你把家里边的卫生这些收拾一下")
    ok.append(p["actor"] == "robot" and p["cls"] == "physical")
    print("① 家务：角色=机器人，类别=动手")

    p = parse("你帮我查下明天限号")
    ok.append(p["cls"] == "informing" and not is_request("你帮我查下明天限号"))
    print("② 查信息：不是动手任务，交正常回答")

    p = parse("你盯着锅别糊了")
    ok.append(is_request("你盯着锅别糊了") and p["cls"] == "sensing")
    print("③ 观察类：能认，但回答要承认没有眼睛")

    p = parse("你把阳台的花浇一下")
    ok.append(p["cls"] == "physical" and p["obj"])
    print("④ 未见对象（花/阳台）：靠动词归类，不靠名词清单")

    r, _k = capability_reply(parse("你把客厅收拾了"))
    ok.append("没有手" in r and "提醒" in r)
    print("⑤ 动手类回答：直说做不到 + 给替代")

    r, _k = capability_reply(parse("你提醒我十点吃药"))
    ok.append(_k == "scheduling")
    print("⑥ 定时类：交给任务层建提醒")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
