# -*- coding: utf-8 -*-
"""dialog_memory.py —— 会话记忆 + 澄清执行（全局，LLM 式连续性）。

LLM 对话感的来源不是措辞，是「记得上文、接得上意图」。这层做两件事：

  1. 会话账：记住最近 N 句用户原话（按 session 隔离）。
     任何本地引擎在答「我/你/他」类问题时可以引用——回答就带上下文，
     不再像每句都是新对话。
  2. 澄清执行：clarify 问「你要答案/方法/倾诉/猜」之后，用户的回信
     短句（1/②/方法/陪我说/猜）会**接回上一句问题**并按意图真的走
     对应通道——而不是再次澄清或落网。

诚实纪律：记忆只在本地进程（不写盘、不上传）；引用时明说「你刚才说」，
不留含糊的伪记忆。
"""
import re
import time

# session → [(ts, text)]
_MEM = {}
# session → {"q": 上句被澄清的问题, "intent": None}
_PENDING = {}
_MAX_N = 8


def remember(session, text):
    if not text:
        return
    _MEM.setdefault(str(session or "default"), [])
    _MEM[str(session or "default")].append((time.time(), str(text).strip()))
    _MEM[str(session or "default")] = _MEM[str(session or "default")][-_MAX_N:]


def last_user(session, skip=0):
    """第 skip 条更早的用户原话；skip=0 是最新一条。"""
    arr = _MEM.get(str(session or "default")) or []
    if len(arr) > skip:
        return arr[-1 - skip][1]
    return ""


def _pick_intent(t):
    """短确认句 → 澄清意图。"""
    # 全局剥尾：短选择句后常带语气助词（你猜猜看/答案吧/教教我呗…）
    t = str(t or "").strip().strip("，,。.！!？? 　")
    t = re.sub(r"(吧|呗|啦|呀|哦|嘛|哈|看|啊|呢|咯|了)$", "", t)
    if re.fullmatch(r"[①1一]|答案|直接给|答案吧", t):
        return "answer"
    if re.fullmatch(r"[②2二]|方法|步骤|教我|怎么做", t):
        return "method"
    if re.fullmatch(r"[③3三]|陪着|倾诉|倒苦水|听我说", t):
        return "vent"
    if re.fullmatch(r"[④4四]|你猜+|猜猜|先猜", t):
        return "echo"
    # 自然语句里的意图选择
    if re.search(r"教我|给我步骤|一步步|怎么做怎么来", t):
        return "method"
    if re.search(r"倒苦水|就想找人说话|陪我聊", t):
        return "vent"
    if re.search(r"你先猜|你猜我", t):
        return "echo"
    if re.search(r"直接(说|给)(答案|结论)|别绕|我就要答案", t):
        return "answer"
    return None


def is_pick(text, session="default"):
    """这句是澄清后的短选择？返回意图或 None。"""
    t = str(text or "").strip()
    if not (_PENDING.get(str(session or "default")) or {}).get("q"):
        return None
    return _pick_intent(t)


def set_pending(session, q):
    _PENDING[str(session or "default")] = {"q": str(q or ""), "intent": None}


def pending_question(session):
    return (_PENDING.get(str(session or "default")) or {}).get("q") or ""


_STRICT = (
    ("answer", r"[①1一]|答案|直接给"),
    ("method", r"[②2二]|方法|步骤"),
    ("vent", r"[③3三]|陪着|倾诉|倒苦水"),
    ("echo", r"[④4四]|你猜+|猜猜|先猜"),
)


def short_pick(text):
    """严格短形：只认「①②③④ / 1-4 / 答案/方法/陪着/你猜」这类，
    用于没有澄清 pending 时的孤儿识别（自然长句不吞）。"""
    t = str(text or "").strip().strip("，,。.！!？? 　")
    t = re.sub(r"(吧|呗|啦|呀|哦|嘛|哈|看|啊|呢|咯|了)$", "", t)
    if len(t) > 6:
        return None
    for intent, pat in _STRICT:
        if re.fullmatch(pat, t):
            return intent
    return None


def consume_orphan(session, intent):
    """短选择来了但没挂澄清 pending（比如回在普通回答后面）。
    不落网、不装懂：echo 用会话账回猜；其余收口问清楚用在哪。"""
    preq = last_user(session, 1)
    if intent == "echo":
        q = preq or last_user(session)
        return (f"要我猜的话，我猜你在说「{q}」这句——我猜你真正想问的是"
                "「算不算/要不要」的判断，而且你心里已经有偏向了。对吗？"
                "不对你就纠正原句，我记进反例。")
    return ("这个选择我接住了，但它要挂在某个问题上。你把想用在的那句话"
            "再说一遍（或直接说「刚才那句」），我就按你挑的方向走。")


def consume_pick(session, intent):
    """按意图真的执行：answer/method/vent/echo 各走对应通道。"""
    q = pending_question(session)
    if not q:
        return None
    _PENDING[str(session or "default")] = None
    if intent == "answer":
        return (f"那我不绕了，按我账本里能核的答：「{q}」这个问题——"
                "你要的如果是事实，它得有来源；我先按本地知识答，"
                "答不出我会直说缺口，你去补一个事实给我，我再收口。")
    if intent == "method":
        try:
            import advice as _AD
            adv = _AD.advise(q)
        except Exception:
            adv = None
        if adv:
            return f"接你上一句（{q}），按你要的方法来：{adv}"
        return (f"接你上一句（{q}）。方法我给骨架不给你假步骤："
                "① 先定「成功长什么样」——你想要的那种结果说成一句；"
                "② 拆到今天能做的第一小步（只做这一步）；"
                "③ 定个复核点：做完回来告诉我结果，偏差我们当场改。"
                "你回去试，我随时接。")
    if intent == "vent":
        return (f"行，上一句（{q}）我收着了，你随便说。"
                "我先不评论、不插话；你想让我接一句的时说「你说说」。")
    if intent == "echo":
        return (f"好，猜你的「{q}」：我猜你想问的是「要不要/能不能」的判断，"
                "而且你心里其实已经有偏向了——对吗？不对你纠正我，"
                "我记进反例。")
    return None


def demonstrate():
    print("== 会话记忆 + 澄清执行（判据考前冻结） ==")
    ok = []

    remember("t", "我是不是该放弃这个项目")
    ok.append(last_user("t") == "我是不是该放弃这个项目")
    remember("t", "今天有点累")
    ok.append(last_user("t") == "今天有点累" and last_user("t", 1) == "我是不是该放弃这个项目")
    print("① 会话账：按序记住原话，可回取（本地内存，不上传）")

    set_pending("t", "我是不是该放弃这个项目")
    ok.append(is_pick("2", "t") == "method")
    ok.append(is_pick("①", "t") == "answer")
    print("② 意图短选择：①→answer；2/方法→method")

    set_pending("t", "我是不是该放弃这个项目")
    a = consume_pick("t", "method")
    ok.append(bool(a) and "接你上一句" in a and "第一小步" in a)
    print("③ 澄清执行：接回上句原话，真的给方法骨架")

    set_pending("t2", "我该不该跟老板说")
    v = consume_pick("t2", "vent")
    ok.append("我收着了" in v and "我该不该跟老板说" in v)
    ok.append(consume_pick("t2", "method") is None)   # 一次性消费，不留悬空
    print("④ 倾诉通道：不评论不评判；选择一次性消费")

    ok.append(_pick_intent("你猜猜看") == "echo")
    ok.append(_pick_intent("我今天心情不错") is None)   # 非选择句不吞
    print("⑤ 意图误判防护：非选择句不吞")

    remember("t9", "我要不要辞职")
    remember("t9", "你猜")   # 孤儿场景：不挂 pending 就发短选择
    _PENDING.pop("t9", None)
    e = consume_orphan("t9", "echo")
    ok.append("我猜" in e and "要不要辞职" in e)
    ok.append("挂在某个问题" in consume_orphan("t9", "method"))
    ok.append(short_pick("②") == "method" and short_pick("你猜猜看") == "echo")
    ok.append(short_pick("教我这道题怎么解") is None)   # 自然长句不吞
    ok.append(short_pick("我今天有点累") is None)
    print("⑥ 孤儿短选择：不落网，echo 用会话账回猜，其余收口")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
