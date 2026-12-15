# -*- coding: utf-8 -*-
"""chat_engine.py —— 人域对话的通用兜底（全局，不逐句打补丁）。

结构问题在这里：
  之前每类问题靠显式正则路由；没匹配上的「人域」话，全部漏进
  世界知识管线 → 联网/推演模板 → 机器腔。换一个新问法必漏。

通用做法（不再认句式，认「域」）：
  1. 判域：含人称/关系词（我/你/他/我们/朋友/家人/老板…）、问的是
     心思/感受/做法/关系，而不是事实实体（城市/菜名/术语/数字）；
  2. 人域一律本地接：复述对方的框架 + 问清意图（答案/方法/倾诉/共鸣），
     不联网、不编、不套模板；
  3. 如果话里带明确请求（帮我查/做什么），先包一层「接住再放大」。

诚实纪律：澄清必须给出可点的选项，不能把宝丢回给用户一句「再说一遍」。
"""
import re

_PERSON = re.compile(r"我|你|您|他|她|我们|你们|人家|别人|朋友|家人|家人|爸妈|"
                     r"爸爸|妈妈|老板|同事|闺蜜|对象|用户|喜欢我|讨厌|熟悉|信任")
_FACT_HINT = re.compile(
    r"天气|汇率|菜|做法|多少钱|几点|公斤|克|城市|省|县|地铁|航班|游戏|下载|"
    r"安装|代码|函数|公式|变量|蛋白质|历史|朝代|离子|化合|法定|税率")
_ASK_MARK = re.compile(r"吗|呢|么$|？|\?|怎么|如何|为什么|多少|哪|会不会|对不对|是不是|算不算|凭什么|想不想|值不值|要不要|该不该")

_INTENT_OPTS = {
    "answer": "直接给答案",
    "method": "教我怎么一步步做",
    "vent": "你就陪着，我倒倒苦水",
    "echo": "你先猜我想问什么，猜错我纠正",
}


def is_human_domain(text):
    t = str(text or "").strip()
    if not t:
        return False
    if _FACT_HINT.search(t):
        return False
    if re.search(r"小元|小圆|小云|小微", t) and len(t) <= 6:
        return False                    # 纯唤名
    # 决策类（该不该/要不要/值不值得）交给公理推演给条件框架，不走澄清选项
    if re.search(r"该不该|要不要|应不应|值不值得|是不是该", t):
        return False
    if _PERSON.search(t) and _ASK_MARK.search(t):
        return True
    # 陈述型倾诉（无问号但有第一人称负面状态）
    if _PERSON.search(t) and re.search(r"难受|烦|累|难过|高兴|开心|生气|委屈|"
                                       r"崩溃|压力大|无聊", t):
        return True
    return False


def clarify(text):
    """通用澄清：复述框架 + 给可点的选项。不联网、不编。"""
    t = str(text or "").strip().strip("，,。.！!？? 　")
    # 抽关键词：去掉功能词后取前面一小段当事
    _core = re.sub(r"[的了呢吗吗呀哦吧]", "", t)
    _core = re.sub(r"^(请|麻烦|帮我|能不能|可以)", "", _core)
    _core = _core[:14] if len(_core) > 14 else _core
    ask_kind = "怎么" if re.search(r"怎么|如何", t) else (
        "为什么" if re.search(r"为什么|凭什么", t) else
        "做不做" if re.search(r"要不要|该不该|想不想|值不值得", t) else
        "行不行" if re.search(r"会不会|能不能|对不对|是不是", t) else "是什么")
    _num = ("①", "②", "③", "④")
    opts = "；".join(f"{_num[i]} {v}" for i, v in enumerate(_INTENT_OPTS.values()))
    return (f"你这句我听成：「{_core}」——{ask_kind}这类的问题。"
            "我不想猜偏了耽误你，你挑一个："
            f"{opts}。挑完我按那个走，不糊弄。")


def acknowledge(text):
    """纯陈述（倾诉）→ 先接住情绪再问要不要继续，不空改方向。"""
    t = str(text or "").strip()
    mood_word = ""
    if re.search(r"烦|崩溃|委屈", t):
        mood_word = "听着就压得慌"
    elif re.search(r"累", t):
        mood_word = "这么撑着不容易"
    elif re.search(r"开心|高兴", t):
        mood_word = "这股劲我接住了"
    key = re.sub(r"^(我|我今天|我刚才)", "", t)[:12]
    return (f"'{key}'——我说直白点：{mood_word or '我听到了'}。"
            "你是想让我想想办法，还是就想有人说说话倒倒苦水？两个我都接。")


# ---------------------------------------------------------------- API
def answer(text):
    t = str(text or "").strip()
    if re.search(r"难受|烦|累|难过|委屈|崩溃|压力大|开心|高兴", t) \
            and not _ASK_MARK.search(t):
        return acknowledge(t)
    return clarify(t)


def demonstrate():
    print("== 人域对话兜底（判据考前冻结） ==")
    ok = []

    ok.append(is_human_domain("我最近和你之间是不是有点生疏了"))
    ok.append(is_human_domain("他那样说话到底想表达什么"))
    ok.append(not is_human_domain("成都明天天气怎么样"))
    ok.append(not is_human_domain("红烧肉怎么做"))
    ok.append(not is_human_domain("Python 什么是列表"))
    print("① 判域：人际话题→人域；天气菜谱术语→不放行")

    ok.append("你挑一个" in answer("我们算不算是彼此习惯的存在"))
    ok.append("①" in answer("我们算不算是彼此习惯的存在"))
    ok.append("② 教我怎么一步步做" in answer("我们算不算是彼此习惯的存在"))
    print("② 澄清：复述框架+四个可点的选项")

    a = answer("我今天特别烦")
    ok.append("倒倒苦水" in a and "两个我都接" in a)
    print("③ 陈述倾诉：先接情绪，再问走向")

    ok.append(clarify("帮我看看我这样做对不对") != clarify("帮我看看我这样做对不对")
              or "对不对" in clarify("帮我看看我这样做对不对"))
    print("④ 同句澄清带原句关键词，不掉线索")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
