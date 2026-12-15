# -*- coding: utf-8 -*-
"""echo_guard.py —— 桌面机器人的“自听回声”判定。

问题：麦克风一直开着，机器人朗读完的话会被 ASR 再识别一遍，
     变成“用户提问”，于是自问自答、无限重复。

做法：拿识别结果和**本机刚朗读的那句**比 2-gram 重合率。
     ASR 会听错几个字，所以不能比字面完全一致。
     两道门槛：2-gram ≥0.65 或 整句相似度 ≥0.70。
     光看 2-gram 会把同话题追问误杀（黄金问题 vs 黄金回答 0.44）。

边界：纯函数，不读麦克风、不写文件；判不了就返回 False（宁可多听一句）。
"""
import re

MIN_LEN = 6          # 太短的“嗯/好”不判回声，避免误杀
THRESHOLD = 0.65     # 2-gram 重合率门槛（只抓高度重合）
SEQ_THRESHOLD = 0.70 # 整句相似度（ASR 听错几个字时用）


def _norm(text):
    return re.sub(r"[^\u4e00-\u9fff0-9]", "", str(text or ""))


def _grams(text):
    t = _norm(text)
    if len(t) < 2:
        return {t} if t else set()
    return {t[i:i + 2] for i in range(len(t) - 1)}


def overlap(text, last):
    """→ 重合率（0~1，精确到 float）。"""
    g, b = _grams(text), _grams(last)
    if not g or not b:
        return 0.0
    return len(g & b) / len(g)


def is_echo(text, last, threshold=THRESHOLD):
    """识别结果是否像本机刚说过的话。

    只看 2-gram 会把「同一话题的用户追问」误判成回声（黄金问题 vs 黄金回答
    重合 0.44，远超旧门槛 0.35）；所以再加一道整句相似度。
    """
    from difflib import SequenceMatcher
    t = _norm(text)
    last = _norm(last)
    if len(t) < MIN_LEN or not last:
        return False
    if overlap(t, last) >= threshold:
        return True
    return SequenceMatcher(None, t, last).ratio() >= SEQ_THRESHOLD


def demonstrate():
    print("== 回声守卫：六题（判据考前冻结） ==")
    last = "我在待机听你说话。需要我做什么？"
    ok = []

    cases = [
        ("爸爸我在待机听你说话需要我做什么", True),    # 原样回声
        ("爸爸我再来及听你说话需要我做什么", True),    # ASR 听错几个字
        ("我在台机听你说话你为我做什么", True),        # 再错几个字
        ("你在干什么", False),                        # 用户真问题
        ("小元你在干什么", False),                     # 带唤醒词
        ("怎么哄女孩子", False),                       # 无关问题
    ]
    for text, want in cases:
        got = is_echo(text, last)
        ok.append(got == want)
        print(f"  {text:<22} → {got}（期望 {want}，重合 {overlap(text, last):.2f}）")

    ok.append(not is_echo("", last))
    ok.append(not is_echo("你好", last))
    print(f"  空输入/短句 → 不判回声")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
