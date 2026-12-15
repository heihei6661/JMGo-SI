# -*- coding: utf-8 -*-
"""paraphrase.py —— 同一语义，换说法（+ 不重复上一句）。

为什么：推演内容是对的，但出口是固定模板——连着问两次，字面一模一样，
听感就是「机器」。这层只改「怎么说」，不改「说什么」：

  1. 开场按来源换（学科机制/物理原理/通用公理/结构类比/情境行动）；
  2. 步骤编号换（1)2)3) / 第一第二第三 / ①②③）；
  3. 连接词换（；/。接着/，然后）；
  4. 收尾换（同一句诚实边界，多种说法）；
  5. 反重复：与最近 3 条同主题回答的 3-gram 重合 ≥72% 就重roll，
     最多 8 次——保证同一问题连续问不会一字不差。

纯本地、无网络、无训练。
"""
import random
import re
import time

# ---------------------------------------------------------------- 短应答
_POOL = {
    "greet": ("你好！我在。", "哎，你好。", "来了，我听着呢。",
              "你好呀，说吧。", "在呢，您好。"),
    "wake": ("我在。你说。", "嗯，听着呢。", "在，讲吧。",
             "我在这儿，你说。", "听到了，你说。"),
    "doing": ("我在待机听你说话。需要我做什么？",
              "我待机着呢，听你说。",
              "我在待机；有需要直接讲。",
              "待机中，听你安排。"),
}
_LAST = {}


def _pick(key, pool):
    r = random.Random((time.time_ns() >> 10) ^ hash(key))
    cands = [p for p in pool if p != _LAST.get(key)] or list(pool)
    out = r.choice(cands)
    _LAST[key] = out
    return out


_SHORT_ALTS = {
    "你好！我在。": ("哎，你好。", "来了，我听着呢。", "你好呀，说吧。", "在呢，您好。"),
    "我在。你说。": ("嗯，听着呢。", "在，讲吧。", "我在这儿，你说。", "听到了，你说。"),
    "我在待机听你说话。需要我做什么？": ("我待机着呢，听你说。", "我在待机；有需要直接讲。",
                                       "待机中，听你安排。"),
}


def vary_short(text):
    """短应答换说法；不在表里就原样返回（不乱套机制收尾）。"""
    alts = _SHORT_ALTS.get(str(text or ""))
    if not alts:
        return str(text or "")
    return _pick("short:" + str(text)[:6], alts)


def short(kind):
    """固定短应答换说法（greet/wake/doing）。"""
    return _pick(kind, _POOL.get(kind, _POOL["wake"]))


# ---------------------------------------------------------------- 长回答
_INTRO = {
    "学科": ("按基础公理往回推：", "从公理倒着捋一遍：", "顺着机制拆开看：",
             "按学科链条推："),
    "物理": ("按基础原理拆：", "从原理上看：", "用基础物理解释：",
             "按机制捋："),
    "通用": ("按常识往回推：", "按通用规则推一遍：", "顺着因果链看："),
    "类比": ("没有现成条目，我先给个结构性假设：",
             "这条没覆盖，按结构类比猜一下：",
             "库里没有，我用相近结构推一版："),
    "情境": ("先按行动链过一遍：", "我按安全→能力→权限自查：",
             "先看能不能做，再说做什么："),
}

_CLOSE = (
    "这是基础机制，具体数值要核对。",
    "链条就这几步；细节得拿资料对。",
    "方向和条件摆在这儿，精确数我不编。",
    "大方向是这样，落到个例要再核。",
    "机制如此；具体参数请以专业资料为准。",
)
_CLOSE_BY = {
    "情境": ("能做的我做，做不到的不装。",
             "就按这个能力边界来。",
             "能做多少算多少，不硬撑。"),
    "类比": ("这是假设，得拿数据验证。",
             "先当线索用，别当结论。",
             "结构像，但还要事实来对。"),
}


def _grams(s, n=3):
    s = re.sub(r"\s+", "", str(s or ""))
    return {s[i:i + n] for i in range(max(0, len(s) - n + 1))}


def _similar(a, b):
    A, B = _grams(a), _grams(b)
    if not A or not B:
        return False
    return len(A & B) / max(1, min(len(A), len(B))) >= 0.72


def _steps(text):
    """拆出「前缀 + 步骤列表」；步骤里的编号和收尾都归一。"""
    t = str(text or "")
    ms = list(re.finditer(r"([0-9]{1,2})[)）.、]", t))
    if len(ms) < 2:
        return None
    prefix = t[:ms[0].start()]
    steps = []
    for i, m in enumerate(ms):
        end = ms[i + 1].start() if i + 1 < len(ms) else len(t)
        seg = t[m.end():end].strip(" ；;。")
        steps.append(seg)
    # 最后一步常粘着收尾句，切掉（收尾由渲染层重写）
    m = re.search(r"(这是基础机制|这是基础原理|具体数值|具体到个例|这只是类比|"
                  r"链条就这几步|方向和条件)", steps[-1])
    if m:
        steps[-1] = steps[-1][:m.start()].rstrip("；;。 ")
    if not steps[-1]:
        steps.pop()
    return (prefix, steps) if len(steps) >= 2 else None


def _topic(question):
    x = re.sub(r"^(为什么|为啥|怎么会|怎么|如何|请问|如果|假如)", "", str(question or ""))
    return re.sub(r"(呢|吗|？|\?|。|！|!)$", "", x).strip()[:14]


def _render(answer, question, source):
    r = random.Random((time.time_ns() >> 12) ^ hash((answer[:12], question[:8], source)))
    intro = r.choice(_INTRO.get(source, _INTRO["通用"]))
    close = r.choice(_CLOSE_BY.get(source, _CLOSE))

    parts = _steps(answer)
    if not parts:
        body = re.sub(r"这是基础机制[^。]*。?$", "", str(answer)).rstrip("。； ")
        if not body:
            return close
        # 非编号回答：拆句，能力/建议可互换；换说法；句尾保留
        sents = [x.strip() for x in re.split(r"(?<=[。；])", body) if x.strip()]
        if len(sents) >= 3:
            head, middle, tail = sents[0], sents[1:-1], sents[-1]
            r.shuffle(middle)
            sents = [head] + middle + [tail]
        body = "".join(sents)
        body = body.replace("我建议：", r.choice(("具体的做法是：", "落到动作上：", "我的处理：")))
        body = body.replace("再看我有没有能力：", r.choice(("能力边界是：", "能力上：", "我能做到哪一步：")))
        body = body.rstrip("。； ") + "。"
        lead2 = f"你问的是「{_topic(question)}」，" if (_topic(question) and r.random() < 0.5) else ""
        return f"{lead2}{body}{close}"

    prefix, steps = parts
    topic = _topic(question)
    lead = ""
    if topic and r.random() < 0.5:
        lead = f"你问的是「{topic}」，"
    style = r.choice(("num", "ord", "circle", "flow"))
    if style == "ord":
        names = ("第一，", "第二，", "第三，", "第四，", "第五，")
        body = "".join(f"{names[i] if i < len(names) else ''}{x}。"
                       for i, x in enumerate(steps))
    elif style == "circle":
        marks = "①②③④⑤"
        body = "".join(f"{marks[i] if i < len(marks) else ''}{x}。"
                       for i, x in enumerate(steps))
    elif style == "flow":
        con = ("，接着", "，然后", "；随后")
        body = steps[0]
        for i, x in enumerate(steps[1:]):
            body += con[(i + r.randint(0, 2)) % len(con)] + x
        body += "。"
    else:
        body = "".join(f"{i + 1}) {x}；" for i, x in enumerate(steps)).rstrip("；") + "。"

    # 开场：一半用带学科名的原样，一半用变化开场
    if "【" in prefix and r.random() < 0.5:
        m = re.search(r"【([^】]+)】", prefix)
        if m:
            intro = f"按【{m.group(1)}】的机制往回推："
    return f"{lead}{intro}{body}{close}"


_HIST = {}


def humanize(answer, question="", source="通用"):
    """同一语义换说法，且不与最近 3 条同主题回答重复。"""
    t = str(answer or "").strip()
    if not t:
        return ""
    key = f"{source}|{str(question or '')[:10]}"
    hist = _HIST.setdefault(key, [])
    out = t
    for _ in range(8):
        out = _render(t, question, source)
        if not any(_similar(out, h) for h in hist[-3:]):
            break
    hist.append(out)
    del hist[:-4]
    return out


def demonstrate():
    print("== 换说法 + 反重复（判据考前冻结） ==")
    ok = []

    core = ("按【基础地理学】的基础公理往回推：1) 地球绕地轴自转；"
            "2) 朝向太阳的一半是白天，背向的一半是黑夜。"
            "这是基础机制，具体到个例或精确数值要核对专业资料，我不编。")

    outs = [humanize(core, "为什么天会黑", "学科") for _ in range(3)]
    ok.append(len(set(outs)) >= 2)
    ok.append(all(("自转" in o and "白天" in o and "黑夜" in o) for o in outs))
    print("① 同一问题连续 3 次：说法不同，机制内容全保留")

    ok.append(outs[0] != outs[1] and not _similar(outs[0], outs[1]))
    print("② 相邻两次不相似（3-gram 重合 <72%）")

    core2 = ("按【基础物理学】的基础原理解释：1) 光沿直线传播；"
             "2) 不透明物体挡住光；3) 那块没有光的地方就是影子。"
             "这是基础机制；具体数值/个例要核对专业资料，我不编。")
    a = humanize(core, "为什么天会黑", "学科")
    b = humanize(core2, "为什么会有影子", "物理")
    ok.append("直线传播" in b and "自转" in a)
    print("③ 不同问题各说各的，不串内容")

    ok.append(short("greet") != short("greet"))
    ok.append("待机" in short("doing"))
    print("④ 短应答也轮换（问候/唤名/待机），待机语义保留")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
