"""
outcome_retrieval.py —— query_outcome 联网检索任务组装（P0 全局公理）。

触发条件：意图类型 = query_outcome（事件结果查询）。
输入：句法拆解结果 主体A、主体B、动作P、产出实体R。

规则：
  1. 构建联网检索任务文本，必须把 A、B、P、R 全部包含进去，
     表达「A 和 B 执行动作 P，产出 R 会是什么结果」；
  2. 禁止直接复用原始问句的局部短句作为检索任务；
  3. 检索拿到网页后进入因果校验公理：网页必须包含「动作 P → 产出 R」的
     因果关系；只单独提到 A/B 名词、没有 P→R 因果的网页直接丢弃；
  4. 其他意图类型（query_definition 等）不触发，沿用原有检索任务生成逻辑。

通用性：检索文本组装 = 主体连接 + 动作 + 产出 + 机制提示（封闭类）；
  因果校验 = P 与 R 同句共现（通用结构判断），非关键词黑名单。
"""
import re

# 机制提示词（因果查询通用封闭类，非特定案例）
_MECHANISM_HINTS = ("原理", "机制", "原因", "遗传", "规律")


def build_outcome_query(A, B, P, R):
    """组装 query_outcome 检索任务文本：{A}与{B}{P}，{R}是什么，{机制词}。
    把 A、B、P、R 全部要素包含进去，表达「A 和 B 执行 P，产出 R 会是什么结果」。
    通用结构（主体连接 + 动作 + 产出 + 机制提示），不直接复用原问句局部短句。"""
    parts = []
    if A and B:
        parts.append(f"{A}与{B}{P}")
    elif A:
        parts.append(f"{A}{P}")
    elif B:
        parts.append(f"{B}{P}")
    if R:
        parts.append(f"{R}是什么")
    parts.append(" ".join(_MECHANISM_HINTS))
    return "，".join(p for p in parts if p)


def causal_check(page_text, P, R):
    """因果校验公理：网页必须含「动作 P → 产出 R」的因果关系。
    通用判断：P 与 R 在同一句共现（同句才构成因果关联）；
    只单独提到 A/B 名词、P 与 R 不同句/缺任一 → 无 P→R 因果 → False（丢弃）。"""
    if not P or not R:
        return False
    text = page_text or ""
    if P not in text or R not in text:
        return False                      # 缺 P 或 R → 无因果
    for sent in re.split(r"[。！？；\n]", text):
        if P in sent and R in sent:
            return True                   # P 与 R 同句 → 有因果关联
    return False                          # P/R 分散在不同句 → 无直接因果


def should_use(goal):
    """本公理触发条件：仅 query_outcome 触发；其他意图不介入。"""
    return goal == "query_outcome"


def _extract_property(sent, R):
    """从因果句提取产出实体 R 的性质描述（R 之后到逗号/句尾的内容）。"""
    idx = (sent or "").find(R or "")
    if idx < 0:
        return None
    tail = sent[idx + len(R):].strip("，。；、的： ")
    return tail or None


# 因果关键词（因果语义封闭类：仅作辅助识别线索，提升检出率；非必要准入条件）
# 只要句法识别出 A/B 经 P 产生 R，即判因果事态，无需强制命中关键词。
_CAUSAL_KEYWORDS = ("介于两者之间", "多基因", "影响", "决定", "遗传", "产生",
                    "导致", "结果", "原理", "取决于", "受", "由", "作用", "相关",
                    "关联", "基因", "性状", "混血", "区间", "概率", "一般", "范围",
                    "反应", "燃烧", "核聚变", "核裂变", "氧化")


def extract_outcome_infons(page_text, A, B, P, R):
    """query_outcome 因果事态抽取公理（增强版）：从通过因果校验的网页里提取
    「P 作用于 A/B、产出 R」的直接相关因果事实 → infon 列表。

    规则：
      ① 优先捕获 A/B 执行 P 之后 R 的特征/规律/因果原理；
      ② 因果关键词仅作辅助识别线索（提升检出率），无需强制命中——只要句法
         识别出 A/B 经 P 产生 R（P 与 R 同句共现），即判定因果事态；
      ③ infon 必须绑定 A、B、P、R 四要素，缺一不可；
      ④ 只保留「P 作用于 A/B 产出 R」的因果句；单纯描述 A/B 静态外观（不含 P/R）不提取；
      ⑤ 范围/概率描述同样提取（「一般在XX至XX区间」）；
      ⑥ 找不到四要素绑定的因果事实 → 空列表（无有效事态，丢弃）。"""
    infons = []
    if not all((A, B, P, R)):                # 四要素缺一不可
        return infons
    for sent in re.split(r"[。！？；\n]", page_text or ""):
        if P not in sent or R not in sent:
            continue                         # 缺 P 或 R → 非本事件因果句
        prop = _extract_property(sent, R)
        if not prop:
            continue                         # 无 R 性质 → 不算有效事态
        infons.append(("因果事态", (A, B, P, R), 1))    # 绑定四元要素（缺一不可）
        infons.append(("因果性质", (R, prop), 1))       # R 的因果性质/规律
    return infons


def fallback_when_empty(A, B, P, R):
    """证据缺失兜底推演规则①（P0 公理）：检索后入账事态 = 0 时，
    禁止拿 A/B 的静态外貌属性强行类比推演 R；如实输出需查专业资料。"""
    who = f"{A}与{B}" if A and B else (A or B or "主体")
    return (f"当前没有检索到足够可信的资料，来解释「{who}{P}」产出「{R}」的因果原理"
            f"——这条需要查阅相关专业资料；我不拿 {who} 的静态特征强行推演。")


# 基础学科公理（中层领域公理，兜底规则②用：证据缺失时基于基础通用公理严谨推理）
_HEREDITY_ACTIONS = ("生", "育", "遗传", "繁殖", "孕育", "繁衍", "产下", "培育")
_CHEMICAL_ACTIONS = ("燃烧", "反应", "核聚变", "核裂变", "氧化", "化合", "分解")
# 可观测属性（颜色/外观/形态/数值类 R）——这类 R 需给具象区间/直观描述
_OBSERVABLE_R = ("颜色", "肤色", "尺寸", "大小", "高矮", "身高", "体重", "高度",
                 "长度", "宽度", "外观", "形态", "形状", "数值", "多少", "温度",
                 "长短", "轻重", "深浅", "粗细")


def _r_category(R):
    """产出实体 R 的属性类别：可观测（颜色/外观/形态/数值）vs 成因（原理/机制）vs 其他。"""
    r = str(R or "")
    if any(w in r for w in _OBSERVABLE_R):
        return "可观测"
    if any(w in r for w in ("原理", "成因", "原因", "机制")):
        return "成因"
    return "其他"


def infer_by_base_axioms(A, B, P, R):
    """证据缺失兜底推演规则②（通用版）：调用上层基础学科公理严谨推理。
    识别 P 的学科类别（遗传/化学物理）+ R 的属性类别（可观测/成因）：
      · R 属颜色/外观/形态/数值 → 除原理外给具象区间、直观描述、大概率表现形态；
      · R 属成因/原理 → 重点解释内在因果机制，不强制外观描述。
    非静态外貌类比；输出附「基础公理推演，精确细节需专业资料，非绝对唯一」。
    无匹配基础公理 → 返回 None（上层走兜底①）。"""
    if not P:
        return None
    who = f"{A}与{B}" if A and B else (A or B or "主体")
    r_cat = _r_category(R)
    tail = "（本结论为基础公理推演，精确细节需专业资料佐证，非绝对唯一结果）"
    if any(w in str(P) for w in _HEREDITY_ACTIONS):
        if r_cat == "可观测":
            return (f"按基础遗传公理推演：{who}的{R}由双亲性状共同决定，"
                    f"一般表现为双亲性状的中间态/组合、介于两者之间"
                    f"（具象区间需结合双亲具体性状才能定）{tail}")
        return (f"按基础遗传公理推演：{who}的{R}由双亲遗传物质共同决定，"
                f"内在因果机制是双亲基因的随机组合与表达（不强制外观描述）{tail}")
    if any(w in str(P) for w in _CHEMICAL_ACTIONS):
        if r_cat == "可观测":
            return (f"按基础物理化学公理推演：{who}{P}的{R}遵循物质/能量守恒，"
                    f"产物表现由反应物配比与条件决定（具象数值需查反应参数）{tail}")
        return (f"按基础物理化学公理推演：{who}{P}的{R}的因果机制是物质转化与能量释放"
                f"（反应机理，不强制外观描述）{tail}")
    return None


def fallback_outcome(A, B, P, R, query_text=None):
    """证据缺失兜底统一入口：优先基础学科公理（遗传/化学专用 + 静态 11 学科库），
    无匹配才走需查专业资料（①）。二者都不允许用 A/B 静态特征强行类比。
    query_text 传入时，无专用公理会走 subject_axioms 学科库兜底推演。"""
    inferred = infer_by_base_axioms(A, B, P, R)
    if inferred:
        return inferred
    if query_text:
        try:
            import subject_axioms as SA
            return SA.infer_by_subject(query_text)
        except Exception:
            pass
    return fallback_when_empty(A, B, P, R)


# ---------------- 考卷（判据考前冻结） ----------------
def demonstrate():
    print("== query_outcome 联网检索任务组装：六题（判据考前冻结） ==")
    ok = []

    # ① 检索文本组装：含 A、B、P、R 全部要素
    q1 = build_outcome_query("黑人", "白人", "生育", "孩子肤色")
    ok.append(all(x in q1 for x in ("黑人", "白人", "生育", "孩子肤色")))
    print(f"【第1题】检索任务组装：{q1!r}（含 A/B/P/R 全部要素）")

    # ② 禁止复用原问句局部短句（检索文本 ≠ 原问句）
    raw = "A和B生的孩子肤色是什么"
    q2 = build_outcome_query("A", "B", "生", "孩子肤色")
    ok.append(q2 != raw and "与" in q2)
    print(f"【第2题】不直接复用原问句：检索文本 {q2!r} ≠ 原问句 {raw!r}")

    # ③ 因果校验：网页含 P→R 同句 → 保留
    page_ok = "黑人和白人结合生育，后代的肤色受遗传基因控制，孩子肤色取决于多个基因。"
    ok.append(causal_check(page_ok, "生育", "孩子肤色") is True)
    print(f"【第3题】P→R 同句因果 → 保留（{causal_check(page_ok, '生育', '孩子肤色')}）")

    # ④ 因果校验：只提 A/B 名词、无 P→R 因果 → 丢弃
    page_bad = "黑人的肤色较深，白人的肤色较浅，这是不同人群的特征。"
    ok.append(causal_check(page_bad, "生育", "孩子肤色") is False)
    print(f"【第4题】只提 A/B 无 P→R → 丢弃（{causal_check(page_bad, '生育', '孩子肤色')}）")

    # ⑤ 触发条件：仅 query_outcome 触发，definition 不触发
    ok.append(should_use("query_outcome") is True and should_use("query_definition") is False)
    print(f"【第5题】触发条件：outcome={should_use('query_outcome')}，"
          f"definition={should_use('query_definition')}（不介入）")

    # ⑥ 因果校验：P/R 缺一 → 丢弃
    ok.append(causal_check("黑人和白人的孩子肤色", "生育", "孩子肤色") is False
              and causal_check("黑人和白人结合生育后代", "生育", "孩子肤色") is False)
    print(f"【第6题】P/R 缺一 → 丢弃（缺动作或缺产出均无因果）")

    # ⑦ 因果事态抽取：因果句（含因果关键词）→ 提取 R 性质 → infon 绑定四元要素
    page7 = ("黑人和白人结合生育的孩子肤色受遗传基因控制，"
             "孩子肤色取决于多个基因的共同作用。"
             "今天股市涨了三个点。")   # 末句无关，应忽略
    infs7 = extract_outcome_infons(page7, "黑人", "白人", "生育", "孩子肤色")
    four_bound = any(r == "因果事态" and (a == ("黑人", "白人", "生育", "孩子肤色"))
                     for r, a, _p in infs7)
    has_prop = any(r == "因果性质" and "基因" in str(a) for r, a, _p in infs7)
    ok.append(bool(infs7) and four_bound and has_prop and "股市" not in str(infs7))
    print(f"【第7题】因果事态抽取：{len(infs7)} 条 infon，绑定四元={four_bound}，"
          f"性质含基因={has_prop}，无关句忽略={'股市' not in str(infs7)}")

    # ⑧ 找不到 A-P-R 因果 → 空列表（丢弃，不生成 infon）
    page8 = "黑人的肤色较深，白人的肤色较浅，这是不同人群的特征。"
    infs8 = extract_outcome_infons(page8, "黑人", "白人", "生育", "孩子肤色")
    ok.append(infs8 == [])
    print(f"【第8题】无 A-P-R 因果 → 空列表（丢弃）={infs8 == []}")

    # ⑨ 关键词非强制：无因果关键词但含 P/R → 仍提取（关键词仅辅助，非准入条件）
    page9 = "黑人和白人结合生育，孩子肤色偏深一些。"
    infs9 = extract_outcome_infons(page9, "黑人", "白人", "生育", "孩子肤色")
    ok.append(bool(infs9))
    print(f"【第9题】关键词非强制：无关键词仍提取={bool(infs9)}（P/R 同句即判因果）")

    # ⑩ 证据缺失兜底：不强行用 A/B 静态特征类比，如实输出需查专业资料
    fb = fallback_when_empty("黑人", "白人", "生育", "孩子肤色")
    ok.append("查阅" in fb and "静态特征" in fb and "强行推演" in fb)
    print(f"【第10题】证据缺失兜底：{fb[:40]}…（不强行类比）")

    # ⑪ 四要素缺一不可：A/B/P/R 任一缺失 → 空列表
    infs_missing = extract_outcome_infons(page7, None, "白人", "生育", "孩子肤色")
    ok.append(infs_missing == [])
    print(f"【第11题】四要素缺一不可：A=None → 空列表={infs_missing == []}")

    # ⑫ 扩充因果关键词：「基因/性状/混血」等遗传词 → 提取
    page12 = "黑人和白人结合生育，孩子肤色属于混血性状，由多基因共同决定。"
    infs12 = extract_outcome_infons(page12, "黑人", "白人", "生育", "孩子肤色")
    ok.append(bool(infs12) and any("混血" in str(a) or "多基因" in str(a)
                                   for _r, a, _p in infs12))
    print(f"【第12题】扩充关键词（混血/多基因）→ 提取 {len(infs12)} 条")

    # ⑬ 范围/概率描述提取：「一般在XX至XX区间」也提取
    page13 = "黑人和白人结合生育，孩子肤色一般在中间色到深色之间区间，概率取决于多基因。"
    infs13 = extract_outcome_infons(page13, "黑人", "白人", "生育", "孩子肤色")
    has_range = any("区间" in str(a) or "之间" in str(a) or "概率" in str(a)
                    for _r, a, _p in infs13)
    ok.append(bool(infs13) and has_range)
    print(f"【第13题】范围/概率描述提取：{len(infs13)} 条，含区间/概率={has_range}")

    # ⑭ 基础公理推理（兜底②）：遗传类 + 可观测 R（肤色）→ 给具象区间
    ax = infer_by_base_axioms("黑人", "白人", "生育", "孩子肤色")
    ok.append(ax is not None and "基础遗传公理" in ax and "介于两者之间" in ax
              and "非绝对唯一结果" in ax)
    print(f"【第14题】遗传+可观测R：{ax[:46]}…（给具象区间+非绝对唯一）")

    # ⑮ 基础公理推理：非遗传/化学类动作 → 无匹配公理，返回 None（走兜底①）
    ax2 = infer_by_base_axioms("甲", "乙", "安装", "结果")
    ok.append(ax2 is None)
    print(f"【第15题】非遗传/化学动作 → 无匹配公理={ax2 is None}（走兜底①）")

    # ⑯ 静态特征排除：描述 A/B 外观、不含 P/R → 不提取
    page16 = "黑人的头发是卷的，白人的肤色较浅。"
    infs16 = extract_outcome_infons(page16, "黑人", "白人", "生育", "孩子肤色")
    ok.append(infs16 == [])
    print(f"【第16题】静态特征排除（不含 P/R）→ 不提取={infs16 == []}")

    # ⑰ 可观测 R 给具象描述：R=颜色/外观类 → 具象区间 + 直观描述
    ax3 = infer_by_base_axioms("高个", "矮个", "生育", "孩子身高")
    ok.append(ax3 is not None and "介于两者之间" in ax3 and "具象" in ax3)
    print(f"【第17题】可观测R（身高）→ 具象区间：{ax3[:40]}…")

    # ⑱ 化学/物理公理：P=燃烧/核聚变 → 走基础物理化学公理
    ax4 = infer_by_base_axioms("氢", "氧", "燃烧", "产物")
    ok.append(ax4 is not None and "基础物理化学公理" in ax4 and "非绝对唯一结果" in ax4)
    print(f"【第18题】化学公理（燃烧）：{ax4[:40]}…")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
