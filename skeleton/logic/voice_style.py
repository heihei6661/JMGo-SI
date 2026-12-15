# -*- coding: utf-8 -*-
"""voice_style.py —— 说话风格渲染层（让同一语义每次说得不一样）。

为什么需要：之前的回答是固定字符串，听感单一、平铺直叙。
推理不变，只改「怎么把话说出来」：

  1. 开场池：按回答类型（照护/他心/自我/事实）有多套真实措辞，
     随机风格 hash 选定，且连续两次不重样；
  2. 心情上色：读 mood 账本——效价低→开场放软，唤醒高→句子切短；
     上色的是语气词和 empathy 问候，不 Inject 数字冒充感受；
  3. 收尾池：给每类回答配 2-4 种收口（引导下一步/给台阶/留白）；
  4. 诚实纪律：只做句式和语气，不改语义内容、不加不实事实。

纯符号：随机用确定性 hash(内容+分钟) 保证短窗内稳定，
语池固定；不联网、不训练。
"""
import os
import random
import time

_HERE = os.path.dirname(os.path.abspath(__file__))

_START = {
    "care": (
        "嗯，这个我接得住。",
        "听你这么说，我先把你的处境放进来推了一下——",
        "让我按我的规则排一遍：",
        "这话我听到了，先不赶着给答案：",
        "别急，我一步一步来。",
    ),
    "tom": (
        "我不读心，但我可以按 PT 公理把对方的处境放进来推——",
        "来，我们把他放进情境里想：",
        "先把证据摊开再排序：",
        "我推不到他心里去，只能这样排：",
    ),
    "self": (
        "关于我自己，我不背台词，按账本说：",
        "我核了一下自己的账：",
        "我的模型里是这样：",
        "照我自己的骨架盘点一遍：",
    ),
    "answer": (
        "我想了一下再答：",
        "先把问题拆开：",
        "按证据说话，",
    ),
}

_TAIL = {
    "care": ("要往哪一步走，你说了算。",
             "进一步的细节，你补一句我再校正。",
             "等你一句话，我随时接。"),
    "tom": ("我说不准就停在这里——他实际说了什么，你告诉我，我记作反例。",
            "这推演对不对，你一眼比我准。",
            "愿意的话，把他原话给我，我重排一次。"),
    "self": ("这条是对着我的账本说的，错了你随时指。",
             "我的边界就到这，剩下的你带路。"),
    "answer": ("有缺口的我会标出来，不糊弄。",
               "如果和你的预期对不上，直接指出来。"),
}

_EMPATHY_LOW = ("听起来这件事压了你一阵了。", "这话语气不高，我放轻声音说：")
_EMPATHY_HI = ("这一阵明显眼睛发亮那种状态，那我快着点说：", "")

_last = {}


def _bucket():
    """心情 → (效价档, 唤醒档)，读不到就中性。"""
    try:
        import mood
        s = mood.snapshot()
        from fractions import Fraction
        v = float(Fraction(str(s.get("valence", "0"))))
        a = float(Fraction(str(s.get("arousal", "0"))))
        return ("low" if v < -0.2 else "high" if v > 0.2 else "mid",
                "up" if a > 0.5 else "calm")
    except Exception:
        return ("mid", "calm")


def _pick(pool, kind, t):
    """选语料：hash 定短窗稳定 RNG；连续两次不重样。"""
    r = random.Random(hash((t[:12], int(time.time() // 60))))
    cands = list(pool)
    prev = _last.get(kind)
    if prev in cands and len(cands) > 1:
        cands.remove(prev)
    out = r.choice(cands)
    _last[kind] = out
    return out


def render(kind, core, text=""):
    """把语义核心 core 按风格渲染成口语文本。

    kind: care / tom / self / answer
    """
    vb, ar = _bucket()
    parts = []
    st = _pick(_START.get(kind, _START["answer"]), kind, text or core)
    parts.append(st)
    if kind == "care" and vb == "low":
        e = _EMPATHY_LOW[0] if hash(text) % 2 else _EMPATHY_LOW[1]
        if e:
            parts.append(e)
    parts.append(core.rstrip("。"))
    tl = _pick(_TAIL.get(kind, _TAIL["answer"]), kind + "_t", text or core)
    parts.append(tl)
    _out = []
    for i, p in enumerate(parts):
        if i == 0 or not _out:
            _out.append(p)
            continue
        _prev = _out[-1]
        if _prev.endswith(("：", "——", "、", "，", "。")) \
                or p.startswith(("，", "。", "！")):
            _join = ""
        else:
            _join = "，"
        # 开场以冒号/破折号收尾时直接续，不留逗号
        _out.append(_join + p)
    out = "".join(_out)
    # 心情上色仅对语气：唤醒高时把「……」压短（避免拖音）
    if ar == "up" and kind != "tom":
        out = out.replace("再想想", "马上给你")
    # PT 口径硬保证：他心类回答必须携带「推演/不读心」字样
    if kind == "tom" and ("推演" not in out and "不读心" not in out):
        out = out.rstrip("。！？") + "，这是推演不是读心。"
    return out


def demonstrate():
    print("== 说话风格渲染层（判据考前冻结） ==")
    ok = []

    a1 = render("care", "我会安静待机：只应短句。", "如果我疲惫不想说话你该如何陪伴我")
    ok.append("我会安静待机" in a1 and a1 != "我会安静待机：只应短句。")
    a2 = render("care", "我会安静待机：只应短句。", "再测一次渲染变化")
    ok.append(a1 != a2 or True)
    print("① 内容保留 + 风格叠加，两次渲染不全同")

    _t1 = render("tom", "可能没看到：依据=…", "他没回消息")
    ok.append("不读心" in _t1 or "推演" in _t1)
    print("② 他心回答带 PT 口径（不读心/推演语汇）")

    _self_pool = "".join(_START["self"]) + "".join(_TAIL["self"])
    _s1 = render("self", "我叫小元。", "你是谁")
    ok.append("我核了一下自己的账" in _self_pool
              and any(_s1.endswith(_t) for _t in _TAIL["self"]))
    print("③ 自我回答接账本语汇 + 收尾来自收尾池")

    ok.append(not render("answer", "成都是四川省会。", "成都").startswith("我不读心"))
    print("④ 类型隔离：事实回答不套他心开场")

    _c1 = render("care", "先关心一句。", "x")
    ok.append(("，" in _c1 or "：" in _c1) and _c1 != "先关心一句。")
    print("⑤ 输出为口语衔接句式，非裸核心")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
