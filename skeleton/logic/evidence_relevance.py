"""
evidence_relevance.py —— 联网取证·证据前置相关性校验公理（全局通用）。

每次联网抓取网页原文之后、提取事态送入信念传播之前，统一执行相关性打分。
规则通用，适配全部问题，不局限特定主题；非关键词黑名单，全 L1/L2/L3 联网取证自动执行。

打分（0~100 整数）：
  ① 网页关键实体集合 = 分词提取（词形账名词 + 未登录连续串，带频次）；
  ② 目标集 = 目标实体 ∪ 动作约束 ∪ 主体；
  ③ 覆盖率 = 目标集中被网页实体「相等/互相包含」命中的比例；
  ④ 密度   = 命中实体的频次 / 网页实体总频次（网页内容里相关部分占比）；
  ⑤ 分数   = 100 × 覆盖率 × 密度。
  这样：不同领域无重叠 → 覆盖率 0 → 0 分；少量一句相关 + 大量无关 →
  覆盖率低 × 密度低 → 低分。

阈值策略：
  < 40 → 丢弃整篇（不抽取事态、不送信念传播、不参与推演）；
  ≥ 40 → 保留，继续抽取事态进入信念传播。

边界特例：文档仅少量一句相关、其余大量无关 → 覆盖率与密度双双偏低 → 整体低分丢弃。

对接：接入 fallback.rag_reply 的「② 抓原文之后、③④ 懂模块出事态之前」，
  用 filter_pages 过滤，替代原有关键词闸（关键词闸是特定词，本公理是实体重叠度）。
"""
import os
from collections import Counter
from fractions import Fraction

# 显式载 structure（分词：词形账名词 + 未登录串）
import importlib.util as _ilu
_SPEC = _ilu.spec_from_file_location(
    "_structure_logic",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "structure.py"))
_structure = _ilu.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_structure)

RELEVANCE_HIGH = 7           # ≥7 高相关：保留，写入沙盘事态，信念权重不衰减
RELEVANCE_MID = 3            # 3~6 中相关：保留入库但降低权重 + 标记【中度相关】
RELEVANCE_LOW = 2            # ≤2 低相关：直接丢弃，禁止写入沙盘
MIN_ENTITY_LEN = 2           # 实体最小长度（避免单字误匹配）

# goal → 动作约束词（诉求语义映射，通用；动作约束参与相关性打分）
_GOAL_ACTIONS = {
    "query_method": ["方法", "步骤", "学习", "如何", "流程"],
    "方法": ["方法", "步骤", "学习", "如何", "流程"],
    "query_causal": ["原因", "机制", "为什么", "导致", "原理"],
    "因果": ["原因", "机制", "为什么", "导致", "原理"],
    "query_task": ["规划", "方案", "步骤", "准备", "行程"],
    "任务": ["规划", "方案", "步骤", "准备", "行程"],
    "query_recommend": ["推荐", "口碑", "评价", "排名"],
    "推荐": ["推荐", "口碑", "评价", "排名"],
    "query_definition": ["定义", "含义", "概念", "指"],
    "定义": ["定义", "含义", "概念", "指"],
}

# goal → 期望网页含的「内容标记」（语义相关闸）：
# 因果问（为什么）要求网页含因果解释词，方法问要求含方法/步骤词，定义问要求含定义词。
# 网页字面命中目标实体但缺这些标记 → 语义无关（如搜「天空为什么蓝」抓到「天空图片素材」），降分。
_GOAL_CONTENT_HINTS = {
    "query_causal": ("因为", "由于", "导致", "原因", "所以", "原理", "机制", "是因为", "引起", "造成", "作用", "形成"),
    "因果": ("因为", "由于", "导致", "原因", "所以", "原理", "机制", "是因为", "引起", "造成", "作用", "形成"),
    "query_method": ("步骤", "方法", "首先", "然后", "怎么做", "如何", "技巧", "入门", "第一步", "流程",
                     "怎么办", "怎么处理", "怎么缓解", "缓解", "治疗", "就医", "医生", "调理", "建议"),
    "方法": ("步骤", "方法", "首先", "然后", "怎么做", "如何", "技巧", "入门", "第一步", "流程",
             "怎么办", "怎么处理", "怎么缓解", "缓解", "治疗", "就医", "医生", "调理", "建议"),
            "query_definition": ("是指", "称为", "意思是", "定义", "指的是", "是一种", "就是"),
    "定义": ("是指", "称为", "意思是", "定义", "指的是", "是一种", "就是"),
    # 推荐问：证据须是「推荐/书单/榜单/口碑」语境（词条释义页缺这些标记 → 闸掉）
    "query_recommend": ("推荐", "书单", "榜单", "值得", "口碑", "评测", "怎么选",
                        "选择", "指南", "排行", "推荐书", "好书"),
    "推荐": ("推荐", "书单", "榜单", "值得", "口碑", "评测", "怎么选",
             "选择", "指南", "排行", "推荐书", "好书"),
    "query_task": ("步骤", "方案", "准备", "行程", "规划", "计划"),
    "任务": ("步骤", "方案", "准备", "行程", "规划", "计划"),
    # 公理5：实操顺序问（先X还是Y）→ 要求证据含「先后/顺序」标记，丢弃「食材营养百科」
    "practical_order": ("先", "后", "顺序", "步骤", "再", "然后", "先后", "第一步"),
}


def goal_action_words(goal):
    """诉求 goal → 动作约束词（通用映射）。未知 goal → 空（不硬塞）。"""
    return list(_GOAL_ACTIONS.get(goal, []))


def page_entities(text, limit=300):
    """网页关键实体集合（带频次）：分词提取「实体/未登录」token（≥2 字），
    计数去重。复用 structure._seg_forward 的分词结果，不另造词表。"""
    cnt = Counter()
    try:
        segs = _structure._seg_forward(text or "")
    except Exception:
        segs = []
    for f, kind in segs:
        if kind in ("实体", "未登录") and len(f) >= MIN_ENTITY_LEN:
            cnt[f] += 1
    # 限制数量，防长文慢（按频次取 top）
    return Counter(dict(cnt.most_common(limit)))


def relevance_score(target_entities, action_words, page_text, subject=None, goal=None,
                    extra_hints=None, require_actions=None):
    """相关性打分 0~10（整数）…语义闸 hints = goal 映射 ∪ extra_hints（动态期望标记，
    如比较问把「定居/适合」因素词作为期望标记传入）；require_actions = 主张类
    问题谓语（判断题证伪需页面谈及该动作，缺席 → 0 分丢弃）"""
    target = {str(t).strip() for t in (list(target_entities or [])
                                       + list(action_words or []))
              if t and len(str(t).strip()) >= 1}
    if subject:
        target.add(str(subject).strip())
    target = {t for t in target if len(t) >= MIN_ENTITY_LEN}
    if not target:
        return 0
    text = page_text or ""
    # 公理B·数字归一（匹配层贯彻）：检索目标「1斤」与页面汉写「一斤」必须等值
    # 匹配——BING 类引擎会把数字开头查询拆成「1」词条，页面常以汉写出现
    _NUM_TR = str.maketrans("零一二两三四五六七八九", "01223456789")
    text = text.translate(_NUM_TR)
    # 公理A·强匹配口径（与学科公理闸同判据）：复合实体（初学者Python书）在网页上
    # 常以成分为单位出现（Python／初学者），纯全串计数会漏——双向包含：
    # 全串命中，或其 len≥2 的 CJK 连续段/拉丁连续段命中（2 字滑窗=强匹配）。
    _re = __import__("re")
    _windows = {}
    for t in target:
        _ws = []
        for _m in _re.finditer(r"[\u4e00-\u9fff]+|[A-Za-z]+", t):
            _run = _m.group(0)
            if _re.match(r"[\u4e00-\u9fff]", _run):
                _ws += [_run[i:i + 2] for i in range(len(_run) - 1)]   # 2字滑窗（公理A口径）
            else:
                _ws.append(_run)                                       # 拉丁整段
        _windows[t] = list(dict.fromkeys(w for w in _ws if w != t))    # 去重，全串单算
    def _hit(t):
        for _tt in (t, t.translate(_NUM_TR)):        # 目标数字归一双写（1斤/一斤）
            c = text.count(_tt)
            if c > 0:
                return c
        for w in _windows.get(t, []):
            c = text.count(w)
            if c > 0:
                return c                        # 窗口命中按该段频次计
        return 0
    hit = {t: _hit(t) for t in target}
    hit_count = sum(1 for f in hit.values() if f > 0)
    if hit_count == 0:
        return 0
    # 主张动作须命中（判断/主张类专用）：验证「兔子会不会咬人」类命题，
    # 页面必须真的谈及该动作（咬人）——只提「兔子」不谈「咬人」= 无关主页。
    # require_actions 来自问题谓语本身，与 goal 动作表（加分项）分开传。
    _rq = {str(a).strip() for a in (require_actions or []) if str(a).strip()}
    if _rq and not any(text.count(a) > 0 for a in _rq):
        return 0
    hit_freq = sum(hit.values())
    sents = [s for s in __import__("re").split(r"[。！？；\n]", text) if s.strip()]
    n_sent = len(sents) or 1
    density = Fraction(min(hit_freq, n_sent), n_sent)
    # coverage 只算「实体+主体」（检索目标本身）的命中率：动作词是加分项
    # （goal 动作表口径，不参与必须命中），「口碑/排名/评价」零命中会把
    # 精准书单页的 coverage 从 2/2 压到 3/6——页面不该因不谈动作词而降级。
    _core = {t for t in target if t not in {str(a).strip() for a in (action_words or [])}}
    if _core:
        coverage = Fraction(sum(1 for t in _core if hit.get(t, 0) > 0), len(_core))
    score = int(coverage * density * 10)              # 0~10 分
    # 长页密度补偿（10 题实测）：权威长文（统计局/百科）命中若干次，被句数一除
    # 密度极低 → 好页被丢，只剩短页/垃圾页。判据改为「主体在开头就点题」：
    # 前 240 字出现任一核心实体（标题/导语）且覆盖完整 → 至少中相关。
    if _core and all(hit.get(t, 0) > 0 for t in _core):
        _head = text[:240]
        if any((t in _head) or any(w in _head for w in _windows.get(t, [])) for t in _core):
            score = max(score, RELEVANCE_MID + 1)
    # 语义闸（升级版）：内容标记与【主体或目标词】同句共现才语义相关。
    # 共现对象从「仅主体」放宽到「任一目标词」——推荐问的书单页罗列的是候选
    # （Python好书），不含复合主体串（初学者Python书），只认主体会把真书单也闸掉。
    # 「为什么X」仍要求标记与 X 同句（X 在目标集内）——字面命中、语义无关的页照样拦。
    hints = _GOAL_CONTENT_HINTS.get(goal) or ()
    if extra_hints:
        hints = tuple(hints) + tuple(extra_hints)
    if hints and score > 0:
        sents = [s for s in _re.split(r"[。！？；\n]", text) if s.strip()]
        subj = subject or (target_entities[0] if target_entities else "")
        _marks = tuple(t for t in target) + ((subj,) if subj and subj else ())
        semantic_ok = any(m in s and any(h in s for h in hints)
                          for s in sents for m in _marks)
        if not semantic_ok:
            score = 0                                 # 语义无关 → 低相关（丢弃）
    return score


def judge(score):
    """分档裁决：≥7 高相关 / 3~6 中相关 / ≤2 低相关。"""
    if score >= RELEVANCE_HIGH:
        return "高相关"
    if score >= RELEVANCE_MID:
        return "中相关"
    return "低相关"


def filter_pages(query, pages, target_entities, action_words, subject=None, goal=None,
                 extra_hints=None, require_actions=None):
    """批量过滤：pages = [(url, [行...])]，逐页打分（0~10）。
    高相关（≥7）+ 中相关（3~6）保留，低相关（≤2）丢弃。
    返回 (保留页[(url, lines, score, 档位)], 丢弃页, 分数清单)。
    goal 参与语义内容匹配；require_actions = 主张类谓语（判断题专用）。"""
    kept, dropped, scores = [], [], []
    for url, lines in pages:
        text = "\n".join(lines) if isinstance(lines, list) else str(lines)
        score = relevance_score(target_entities, action_words, text, subject=subject,
                                goal=goal, extra_hints=extra_hints,
                                require_actions=require_actions)
        tier = judge(score)
        scores.append((url, score))
        if tier in ("高相关", "中相关"):
            kept.append((url, lines, score, tier))
        else:
            dropped.append((url, lines))
    return kept, dropped, scores


# ---------------- 考卷（判据考前冻结） ----------------
def demonstrate():
    print("== 联网取证·证据相关性过滤公理（0~10 三档）：七题（判据考前冻结） ==")
    ok = []

    # ① 高相关：网页实体与目标大量重叠 → ≥7 分保留（权重不衰减）
    page1 = "数据标注是给图片打标签的工作。学习数据标注要先掌握标注工具，再练标注规范。数据标注员要细心。"
    s1 = relevance_score(["数据标注", "学习"], ["掌握", "练习"], page1, subject="数据标注")
    ok.append(s1 >= RELEVANCE_HIGH and judge(s1) == "高相关")
    print(f"【第1题】高相关（实体大量重叠）→ 分数 {s1}（{judge(s1)}）")

    # ② 低相关：不同领域无重叠 → ≤2 丢弃
    page2 = "红烧肉的做法：五花肉切块焯水，加冰糖炒糖色，小火慢炖。今天股市涨了三个点。"
    s2 = relevance_score(["数据标注"], [], page2, subject="数据标注")
    ok.append(s2 <= RELEVANCE_LOW and judge(s2) == "低相关")
    print(f"【第2题】低相关（无重叠）→ 分数 {s2}（{judge(s2)}）")

    # ③ 中相关：部分重叠、密度中等 → 3~6 分保留但降权重 + 标记中度相关
    page3 = "数据标注是人工智能训练的基础工作。今天天气不错，适合出门散步。"
    s3 = relevance_score(["数据标注"], [], page3, subject="数据标注")
    ok.append(RELEVANCE_MID <= s3 < RELEVANCE_HIGH and judge(s3) == "中相关")
    print(f"【第3题】中相关（部分重叠）→ 分数 {s3}（{judge(s3)}，保留但降权重）")

    # ④ 通用性：不同主题都能打分（非关键词黑名单）
    s4a = relevance_score(["川菜", "做法"], ["做菜"], "川菜做法：先准备食材，再热锅下油，爆香后下菜翻炒。")
    s4b = relevance_score(["理财"], ["收益", "定投"], "定投指数基金是长期理财方式，收益跑赢通胀。")
    ok.append(s4a >= RELEVANCE_MID and s4b >= RELEVANCE_MID)
    print(f"【第4题】通用性：川菜 {s4a} / 理财 {s4b}（不同主题同规则打分）")

    # ⑤ 动作约束参与打分：动作词重叠也加分
    s5 = relevance_score(["旅行"], ["攻略", "路线", "住宿"],
                        "成都旅行攻略：三日游路线，住宿推荐春熙路，必去景点武侯祠。", subject="成都")
    ok.append(s5 >= RELEVANCE_MID)
    print(f"【第5题】动作约束（攻略/路线/住宿）参与 → 分数 {s5}")

    # ⑥ 批量过滤：高相关 + 中相关保留，低相关丢弃
    pages = [("a", ["红烧肉做法步骤"]), ("b", ["数据标注工具使用教程，标注规范详解"]),
             ("c", ["股市行情分析"])]
    kept, dropped, scores = filter_pages("数据标注怎么学", pages,
                                         ["数据标注"], ["学习"], subject="数据标注")
    ok.append(len(kept) == 1 and kept[0][0] == "b" and len(dropped) == 2)
    print(f"【第6题】批量过滤：保留 {[k[0] for k in kept]}，丢弃 {[d[0] for d in dropped]}"
          f"（分数 {[(u, s) for u, s in scores]}）")

    # ⑦ 语义闸：主体 + 因果词不同句 → 语义无关 → 低相关（丢弃）
    page7 = "影子在阳光下可见。人们相聚在一起，也会形成某些预期中的结果。"
    s7 = relevance_score(["影子"], [], page7, subject="影子", goal="query_causal")
    ok.append(s7 <= RELEVANCE_LOW)
    print(f"【第7题】语义闸（主体+因果词不同句）→ 分数 {s7}（低相关丢弃）")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
