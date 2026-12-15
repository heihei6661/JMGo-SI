"""
render.py —— 后置渲染模块（只转述/理顺/排版，不判断、不脑补、不加原文没有的信息）。

通用，适配所有对外回话：问答/解释/思考/总结/分析/答复。风格按内容自动切换。

【允许·表达优化（本模块确定性实现的部分）】
  排版美化 / 屏蔽内部标记（基尼·事态·infon 等开发词） / 冗余去重
【允许·语言生成（由语言模型在同样约束下完成，非本模块）】
  语句润色、措辞适配（口语/书面）、扩写衔接词、信息重组重排、长句拆分
【绝对禁止（内核推理，渲染一律不碰）】
  推导新风险/利弊/判断；补上游没有的事实；改原结论；加沙盘没推出的推论。

诚实边界（明示）：本模块只做确定性删改/替换（替换词表是设计给定），
绝不新增断言、不补数、不猜义、不改上游判断。上游内容不变，只是更好看。
"""
import html
import re

# 风格关键词（设计给定，明示）：按内容自动判
_ANALYSIS = ("拆成", "事态关系", "核心定义", "缺口", "定义为", "小节")
_SUMMARY = ("总结", "结论", "汇总", "综上")
_QA = ("？", "吗", "呢")

# 内部开发标记 → 用户友好词（设计给定，明示；空串=直接屏蔽）
DEV_MARKERS = {
    "事态关系": "关系", "基尼": "", "Gini": "", "infon": "",
    "纯度": "", "杂质": "", "连通域": "区域", "严重度": "程度",
}


def mask_markers(s):
    """屏蔽内部标记：把基尼/事态/infon 等开发词换成友好词或去掉。"""
    for k, v in DEV_MARKERS.items():
        s = s.replace(k, v)
    return s


def dedup_lines(s):
    """精简：去掉完全重复的行（保留空行与首次出现）。"""
    seen = set()
    out = []
    for line in s.split("\n"):
        key = line.strip()
        if not key:
            out.append(line)
        elif key not in seen:
            seen.add(key)
            out.append(line)
    return "\n".join(out)


def clean_text(s):
    """排版美化（纯删改，不增内容）：
    解 HTML 实体、剥 markdown 星号、折双标点、去空段、统一空格、去句首孤立标点。"""
    if not s:
        return ""
    s = html.unescape(s)                          # &quot;→"  &amp;→&
    s = re.sub(r"\*\*", "", s)                    # 剥 markdown 加粗
    s = re.sub(r"[，,]{2,}", "，", s)             # 折双逗号
    s = re.sub(r"[。.]{2,}", "。", s)             # 折双句号
    s = re.sub(r"[、]{2,}", "、", s)              # 折双顿号
    s = re.sub(r"[！!]{2,}", "！", s)             # 折双感叹号
    s = re.sub(r"[？?]{2,}", "？", s)             # 折双问号
    s = re.sub(r"[ \t]+", " ", s)                 # 空白归一
    s = re.sub(r"\n{3,}", "\n\n", s)              # 去空段
    s = re.sub(r"([，。！？；：、])[ \t]+", r"\1", s)  # 中文标点后去空格（不动换行）
    s = re.sub(r"^\s*[，。！？；：、]+\s*", "", s)  # 句首孤立标点
    return s.strip()


def style_of(s):
    """按内容自动判风格（设计给定，明示）。"""
    if any(k in s for k in _ANALYSIS):
        return "分析"
    if any(k in s for k in _SUMMARY):
        return "总结"
    if any(k in s for k in _QA):
        return "问答"
    return "答复"


def render(s, style=None):
    """统一入口：排版美化 → 屏蔽标记 → 去重。风格可显式指定或自动判。"""
    style = style or style_of(s)
    s = clean_text(s)
    s = mask_markers(s)
    s = dedup_lines(s)
    return s, style


# ---------------- 情绪语气（元公理5：只调表述，不伪造主观体验） ----------------
# 第一人称主观体验（禁止）：「我感到难过/我很开心/我有点焦虑…」
_FIRST_PERSON_FEEL = re.compile(
    r"我(?:感到|觉得|感觉|很|有点|有些|非常|特别|挺|真)?"
    r"(?:开心|高兴|难过|伤心|沮丧|焦虑|害怕|兴奋|满意|生气|郁闷|失落|紧张|平静)"
    r"(?:\s*[，,、；;]|\s*[。！？]|$)")
# 用户情绪归因（禁止）：情绪是元认知自身状态，不替用户贴感受
_USER_FEEL = re.compile(
    r"你(?:看起来|似乎|好像|一定|肯定|现在|此刻)?"
    r"(?:很|有点|有些|非常|特别|挺|真)?"
    r"(?:开心|高兴|难过|伤心|沮丧|焦虑|害怕|兴奋|满意|生气|郁闷|失落|紧张)"
    r"(?:\s*[，,、；;]|\s*[。！？]|$)")
# 强断言 → 限定表述（公理4.3：保守模式不给强断言；长词优先，避免把「肯定的」改成病句）
_STRONG_WORDS = (
    (re.compile("毫无疑问"), "从现有证据看"),
    (re.compile("一定是"), "可能是"),
    (re.compile("一定会"), "可能会"),
    (re.compile("一定能"), "可能能"),
    (re.compile("必然是"), "大概是"),
    (re.compile("肯定是"), "也许是"),
    (re.compile("绝对是"), "相对是"),
    (re.compile("显然"), "看起来"),
    (re.compile("一定(?!的)"), "可能"),
    (re.compile("必然(?!的)"), "可能"),
    (re.compile("肯定(?!的)"), "也许"),
)
_UNCERTAIN_TAIL = "（以上结论基于现有证据推演，仍有不确定性，未作强断言）"
_CONJECTURE_TAIL = "（以上含猜想分支，已标注置信度，事实校验未取消）"


def tone_adjust(s, emotion=None, conjectured=False):
    """公理5：读沙盘**自我情绪**（推演后的评价产物）→ 只微调对外表述风格。
    不回流推理、不改结论；情绪是元认知自身状态，不是用户情绪：
      · 不输出「我感到伤心/开心」这类第一人称体验；
      · 不替用户贴感受（「你看起来很难过」）——系统不读用户情绪。
    emotion=None 时只做上述清洗（不引入任何新判断）。"""
    if not s:
        return s
    s = _FIRST_PERSON_FEEL.sub("", s)
    s = _USER_FEEL.sub("", s).strip()
    if emotion is None:
        return s
    try:
        tone = emotion.tone()
    except Exception:
        return s
    # 寒暄/道谢这种短句不加免责尾巴（那不是需要"证据"的话）
    if len(s) <= 12 and ("我在。" in s or "不客气" in s or "再见" in s
                         or "晚安" in s or "拜拜" in s):
        return s
    if tone == "谨慎":
        for _pat, _rep in _STRONG_WORDS:
            s = _pat.sub(_rep, s)
        # 已经是「缺省常识/不可判」这类自曝口径 → 不再叠免责尾巴
        if "缺省常识" in s or "暂时没有" in s:
            return s
        if _UNCERTAIN_TAIL not in s:
            s = s.rstrip() + "\n" + _UNCERTAIN_TAIL
    elif conjectured and tone == "积极":
        if _CONJECTURE_TAIL not in s:
            s = s.rstrip() + "\n" + _CONJECTURE_TAIL
    return s


# ---------------- 考卷（判据考前冻结） ----------------
def _content_tokens(s):
    """抽取内容符号（汉字/字母/数字连续串）——用于证明『渲染不加新信息』。"""
    return set(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]+", s))


def demonstrate():
    print("== 后置渲染模块：六题（判据考前冻结） ==")
    verdicts = []

    def judge(i, ok, note):
        verdicts.append(ok)
        print(f"  判：{'✓ 通过' if ok else '✗ 不及格'}——{note}")

    # 1) 排版美化
    print("\n【第1题】排版美化")
    dirty = "平台流量费年年，，钱全烧给了平台  \n\n\n  **用户端**：&quot;隔空试穿&quot;"
    got, _ = render(dirty)
    print(f"  渲染后：{got!r}")
    ok1 = ("，，" not in got and "**" not in got and "&quot;" not in got
           and "\n\n\n" not in got and "  " not in got)
    judge(1, ok1, "判据（考前冻结）：双标点折叠、markdown 剥除、实体解码、空段去除")

    # 2) 风格自动切换
    print("\n【第2题】风格自动切换")
    a = render("拆成 17 块、45 条事态关系")[1]
    b = render("苹果是水果吗？")[1]
    print(f"  「拆成…事态关系」→ {a}；「苹果是水果吗？」→ {b}")
    judge(2, a == "分析" and b == "问答", "判据（考前冻结）：分析/问答按内容自动判风格")

    # 3) 不增新信息
    print("\n【第3题】不增原文没有的信息")
    src = "AI试衣商城是用AI技术让用户隔空试穿服装的电商平台。"
    out, _ = render(src)
    added = _content_tokens(out) - _content_tokens(src)
    print(f"  新增内容符号：{added or '无'}")
    judge(3, added == set(), "判据（考前冻结）：渲染后内容符号 ⊆ 原文，零新增")

    # 4) 不改判断
    print("\n【第4题】不改判断、只改排版")
    src2 = "内部无矛盾、无断链。1 处没展开（只有名字）。"
    out2, _ = render(src2)
    print(f"  渲染后：{out2}")
    judge(4, _content_tokens(out2) == _content_tokens(src2),
          "判据（考前冻结）：判断语句内容原样保留，只动排版")

    # 5) 屏蔽内部标记
    print("\n【第5题】屏蔽内部标记（基尼/事态/infon）")
    dev = "45 条事态关系；基尼杂质 1/2；连通域 5 块"
    out5, _ = render(dev)
    print(f"  渲染后：{out5}")
    judge(5, "事态关系" not in out5 and "基尼" not in out5 and "杂质" not in out5,
          "判据（考前冻结）：开发标记被换成友好词或屏蔽")

    # 6) 冗余去重
    print("\n【第6题】冗余去重")
    dup = "苹果是水果。\n苹果是水果。\n香蕉是水果。"
    out6, _ = render(dup)
    print(f"  渲染后：{out6!r}")
    judge(6, out6.count("苹果是水果") == 1 and "香蕉是水果" in out6,
          "判据（考前冻结）：完全重复的句子合并，只留一次")

    npass = sum(bool(x) for x in verdicts)
    print(f"\n== 判定汇总：{npass}/{len(verdicts)} ==")
    if npass == len(verdicts):
        print("PASS 6/6")


if __name__ == "__main__":
    demonstrate()
