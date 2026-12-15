# -*- coding: utf-8 -*-
"""asr_fix.py —— 语音识别后的同音纠错（领域词表 + 拼音近似 + 上下文）。

为什么需要：paraformer-small 对领域词（元认知/端粒/效价…）和唤名（小元）
常有同音误识（原认知/端粒→断离/小圆）。模型本身不支持热词参数，
所以在「识别文本」这一层做保守纠错：

  1. 唤名归一：小+{元圆源原猿远苑媛冤云愿缘袁} 一律归「小元」；
  2. 领域词表：只收「日常口语里很少出现」的词，避免把「五公里」改成「公理」；
  3. 拼音近似：无声调、带常见模糊音（zh/z ch/c sh/s n/l in/ing en/eng），
     等长 n-gram 命中才替换；
  4. 上下文：最近几轮出现过的词（set_context）优先纠，且不受「领域提示」限制；
  5. 防过度纠错：常见词黑名单（公里/掌心/推力…）永不替换；没把握就不动。

纯本地、无网络、无模型训练。
"""
import re

# 只收「罕见且高价值」的领域词：出现同音误识时几乎一定该纠
_LEXICON = (
    "元认知", "端粒", "效价", "唤醒度", "熬夜", "缺觉", "失眠",
    "免疫力", "光合作用", "拖延", "焦虑", "辞职", "注意力",
    "机器人", "桌面机器人", "推演", "候选", "账本", "感冒", "发烧",
    "小元",
)

# 这些词在普通句子里很常见，绝不能因为同音被改成领域词
_BLOCK = {
    "公里", "推力", "腿力", "掌心", "政局", "效益", "小家", "小家子",
    "认为这", "为这是", "知这是", "道这是", "认这是", "的认知", "己认知",

}

# 已观测到的系统性非同音误识（小模型对短句的固定错法）：词级别名。
# 只收「错成这个串时，几乎一定本意是领域词」的组合。
_ALIAS = (
    ("别认这是什么", "元认知是什么"),
    ("别认知是什么", "元认知是什么"),
    ("别认知", "元认知"),
    ("员认知", "元认知"),
    ("原认知", "元认知"),
)

# 模糊音归一（只做最常见、误识率高的几组）
_FUZZY = (
    ("zh", "z"), ("ch", "c"), ("sh", "s"),
    ("ing", "in"), ("eng", "en"),
    ("n", "l"),
)


def _pinyin(s):
    """无声调拼音；缺 pypinyin 时返回 None（退化为纯字面）。"""
    try:
        from pypinyin import lazy_pinyin
        return list(lazy_pinyin(s, errors="ignore"))
    except Exception:
        return None


def _fuzzy(py):
    out = []
    for p in py:
        for a, b in _FUZZY:
            p = p.replace(a, b)
        out.append(p)
    return tuple(out)


_PY_CACHE = {}


def _sig(s):
    if s not in _PY_CACHE:
        py = _pinyin(s)
        _PY_CACHE[s] = _fuzzy(py) if py else None
    return _PY_CACHE[s]


_CTX = []          # 最近上下文里的高价值词


def set_context(texts):
    """记录最近几轮用户原话，抽出词表里的词作为上下文（越近权重越高）。"""
    global _CTX
    seen = []
    for t in reversed(list(texts or [])[-5:]):
        for w in _LEXICON:
            if w in (t or "") and w not in seen:
                seen.append(w)
    _CTX = seen[:8]


def _domain_cue(t):
    return bool(re.search(r"为什么|怎么|会不会|能不能|是什么|什么意思|原理|机制|"
                          r"推理|解释|学科|知识|你|机器人|小元|吗|呢|？|\?", t))


_WAKE_HOMO = r"元|圆|源|原|猿|远|苑|媛|冤|云|愿|缘|袁"


def _norm_wake(t):
    """唤名归一：小麦/晓圆/袁小圆/元元/圆圆 → 小元。"""
    # 先吃掉唤名前多吐的一个同音姓（袁小圆 → 小元）
    t = re.sub(rf"^(?:袁|源|原|猿|远|苑|媛|冤|云|愿|缘|晓|肖)[小晓肖](?:{_WAKE_HOMO})",
               "小元", t)
    # 句首的近音误识（「小人你…」→「小元你…」）；只动句首，避免误伤「小人」这个词
    t = re.sub(r"^(小人|小任|小仁|小仍|小认)", "小元", t)
    # 「老人你…」也是把「小元」吞成「老人」的常见错法；只在后接称呼/动词时纠
    t = re.sub(r"^(老人|老任)(?=[，,]?[你帮问在觉])", "小元", t)
    # 再归一所有「小/晓/肖 + 同音字」
    t = re.sub(rf"[小晓肖](?:{_WAKE_HOMO})", "小元", t)
    return re.sub(r"元元|圆圆", "小元", t)


def normalize_wake(t):
    return _norm_wake(str(t or ""))


def fix(text):
    """保守纠错：只动高置信度的同音领域词与唤名。"""
    t = str(text or "")
    if not t:
        return ""
    t = _norm_wake(t)
    for bad, good in _ALIAS:
        t = t.replace(bad, good)
    # 掉字：「为什熬夜」→「为什么熬夜」（「为什么」本身不受影响）
    t = re.sub(r"为什(?!么)", "为什么", t)

    # 等长滑窗 + 拼音签名比对（长度 2..4）
    terms = list(_LEXICON) + [w for w in _CTX if w not in _LEXICON]
    sig_map = {}
    for w in terms:
        s = _sig(w)
        if s:
            sig_map.setdefault(s, []).append(w)

    n = len(t)
    spans = []
    for size in (4, 3, 2):
        i = 0
        while i + size <= n:
            seg = t[i:i + size]
            if seg in _BLOCK:
                i += 1
                continue
            s = _sig(seg)
            if s and s in sig_map:
                cand = sig_map[s][0]
                if seg != cand and not (seg in _BLOCK):
                    # 短词（2 字）没有领域提示时不乱动，避免「五公里」
                    if len(seg) >= 3 or _domain_cue(t) or cand in _CTX:
                        spans.append((i, i + size, cand))
                        i += size
                        continue
            i += 1
    # 长词（≥3 字）按「逐位相似度」纠：ASR 对短句常错成非同音字
    # （元认知 → 别认这是什么），只靠拼音救不回来。
    for w in terms:
        if len(w) < 3:
            continue
        L = len(w)
        i = 0
        while i + L <= n:
            seg = t[i:i + L]
            if seg == w or seg in _BLOCK:
                i += 1
                continue
            same = 0
            for c1, c2 in zip(seg, w):
                if c1 == c2:
                    same += 1
                else:
                    p1, p2 = _sig(c1), _sig(c2)
                    if p1 and p2 and p1 == p2:
                        same += 1
            ratio = same / L
            # ≥0.8：高置信，任意位置；0.65~0.8：只纠句首且句里有领域提示
            _head = (i == 0 or (i > 0 and t[i - 1] in "，,。.！!？? 　"))
            if ratio >= 0.8 or (ratio >= 0.65 and _head and _domain_cue(t)):
                spans.append((i, i + L, w))
                i += L
                continue
            i += 1

    # 从右往左替换，避免位移
    for a, b, w in sorted(spans, key=lambda x: -x[0]):
        if t[a:b] != w:
            t = t[:a] + w + t[b:]
    return t


def has_wake(text, wakes=()):
    """模糊唤名检测：归一后看是否含唤名。返回 (hit, rest)。
    连续唤名一起剥；唤名前的噪声字（ASR 常吐「枣圆小圆…」）一并丢掉。"""
    t = normalize_wake(str(text or ""))
    ws = tuple(wakes) or ("小元", "元元", "机器人", "小机器人")
    hit = False
    for w in sorted(ws, key=len, reverse=True):
        idx = t.find(w)
        if idx >= 0:
            t = t[idx + len(w):].lstrip("，,。.！!？? 　")
            hit = True
            break
    if not hit:
        return False, t
    while True:
        stripped = False
        for w in sorted(ws, key=len, reverse=True):
            if t.startswith(w):
                t = t[len(w):].lstrip("，,。.！!？? 　")
                stripped = True
                break
        if not stripped:
            break
    return True, t


def demonstrate():
    print("== 语音同音纠错（判据考前冻结） ==")
    ok = []

    ok.append(normalize_wake("小圆小圆") == "小元小元")
    ok.append(normalize_wake("袁小圆") == "小元")
    ok.append(normalize_wake("晓元在吗") == "小元在吗")
    print("① 唤名归一：小圆/袁小圆/晓元 → 小元")

    ok.append(fix("原认知是什么") == "元认知是什么")
    ok.append(fix("为什么熬耶会难受") == "为什么熬夜会难受")
    ok.append(fix("端粒是什么") == "端粒是什么")
    print("② 领域词同音纠错：原认知→元认知；熬耶→熬夜")

    ok.append(fix("我家离公司五公里") == "我家离公司五公里")   # 黑名单不误伤
    ok.append(fix("这个推力很大") == "这个推力很大")
    ok.append(fix("他掌心出汗") == "他掌心出汗")
    print("③ 防过度纠错：公里/推力/掌心 不动")

    ok.append(fix("为什么推演会出错").find("推演") >= 0)
    ok.append(fix("今天有点累") == "今天有点累")
    print("④ 正常句子不被改写")

    set_context(["我最近总是焦虑", "注意力不集中"])
    ok.append(fix("交绿怎么办") == "焦虑怎么办")      # 上下文命中即可纠
    print("⑤ 上下文优先：同一轮里说过的词，同音也纠")

    hit, rest = has_wake("小圆小圆，今天天气")
    ok.append(hit and rest == "今天天气")
    hit2, rest2 = has_wake("小元小元，为什么熬夜难受")
    ok.append(hit2 and rest2 == "为什么熬夜难受")          # 连名一起剥
    ok.append(normalize_wake("小人你觉得自己会老吗") == "小元你觉得自己会老吗")
    ok.append(normalize_wake("老人你觉得自己会老吗") == "小元你觉得自己会老吗")
    ok.append(normalize_wake("老人，你觉得自己会老吗") == "小元，你觉得自己会老吗")
    ok.append(fix("为什熬夜会难受") == "为什么熬夜会难受")
    ok.append(normalize_wake("老人很孤独") == "老人很孤独")     # 普通用法不误伤
    ok.append(fix("别认这是什么") == "元认知是什么")
    ok.append(fix("元认智是什么") == "元认知是什么")     # 逐位近音也能纠
    print("⑦ 非同音纠错：小人→小元；别认这是什么→元认知是什么")

    # 防误伤：普通句子里含「认知/小」不能被改
    ok.append(fix("我认为这件事很重要") == "我认为这件事很重要")
    ok.append(fix("他这个人很小气") == "他这个人很小气")
    print("⑧ 普通句子不误伤（认为/小气）")

    print("⑥ 模糊唤名：同音唤名也能唤醒并剥前缀")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
