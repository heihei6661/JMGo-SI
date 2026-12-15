"""
synthesize.py —— 证据推演层：把「抓到的句子」变成「用户要的答案」。

原则（用户口径）：
  · 不把检索资料原样贴给用户（不出现「关于「…」：· 网页原句」这种资料转述）；
  · 先从证据里抽出结构化事实（年份/指标/数值/单位/定义/步骤/成因）；
  · 再按用户问的槽位推演出答案（必要时做差、比、排序、归一）；
  · 抽不出能回答的事实 → 返回 None，由上层走「缺什么」口径，绝不拿无关句充数。

纯符号，不做自由生成：每个字都能追回证据；计算（差/比/百分比）是允许的推演。
"""
import html as _html
import re

# 常见单位（数字后紧跟）
# 数值单位（组合单位优先：「万人/亿元」要整体算一个单位）
_UNIT_RE = (r"(?:万亿|亿|万|千|%|元|岁|公里|千米|米|吨|人|家|个|天|小时|分钟|"
            r"度|倍|所|辆|套|件|台|本|次|届)"
            r"(?:美元|港元|欧元|日元|人|元|吨|公里|米)?")
_NUM = r"\d+(?:\.\d+)?"
def _unit_in(unit, cls):
    """量纲匹配：必须整词同类，不能用子串。
    「亿人」含「亿」但不是钱——问 GDP 不能拿人口数。"""
    u = unit or ""
    if cls == "money":
        if u.endswith(("元", "美元", "港元", "欧元", "日元")):
            return True
        return u in ("万亿", "亿", "万")
    return any(u == x or u.endswith(x) for x in _UNIT_CLASS.get(cls, ()))


_UNIT_CLASS = {
    "len": ("米", "千米", "公里", "厘米", "毫米", "海里"),
    "people": ("人", "万人", "亿人"),
    "money": ("元", "美元", "亿元", "万亿美元", "万亿元", "万亿", "万元",
              "亿", "港元", "欧元", "日元"),
    "area": ("平方米", "平方公里", "公顷", "亩", "万平方公里"),
    "heat": ("大卡", "千卡", "千焦", "焦"),
    "temp": ("°C", "℃", "摄氏度", "度"),
    "time": ("年", "月", "日", "小时", "分钟", "天"),
}


def _expected_unit(q):
    """问句要的量纲（高度→米、GDP→钱、人口→人、热量→大卡…）。"""
    if re.search(r"(高度|海拔|深度|距离|长度|多高|多长|多远)", q or ""):
        return "len"
    if re.search(r"(人口|人数|多少人)", q or ""):
        return "people"
    if re.search(r"(GDP|收入|价格|金额|票价|成本|工资|月薪|营收|利润|市值)", q or ""):
        return "money"
    if re.search(r"(面积|占地|国土)", q or ""):
        return "area"
    if re.search(r"(热量|卡路里|大卡|千卡)", q or ""):
        return "heat"
    if re.search(r"(温度|气温|多少度)", q or ""):
        return "temp"
    if re.search(r"(什么时候|哪一年|哪年|何时|多久|多长时间)", q or ""):
        return "time"
    return None


_YEAR = re.compile(r"(?:19|20)\d{2}")


_INVISIBLE = re.compile(r"[\u200b-\u200f\u2060\ufeff\u00ad]")


def clean(line):
    """去标签/实体/引用角标/站点尾巴/零宽字符，压空白。
    零宽空格会把「苹果手机」拆成「苹\u200b果\u200b手\u200b机」，让主体命中、
    因素归属、证据闸全部失效（实测对比题因此抽不出任何因素）。"""
    s = _html.unescape(str(line or ""))
    s = _INVISIBLE.sub("", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = s.replace("&ensp;", " ").replace("&nbsp;", " ")
    s = re.sub(r"\[\d+\]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def sentences(text):
    return [s.strip() for s in re.split(r"[。！？；\n]", text or "") if len(s.strip()) >= 6]


def _metric_words(q, subject=None):
    """问题要的指标词：问句里的「X是多少」X + 主体词 + 常见指标后缀。"""
    out = []
    m = re.search(r"([\u4e00-\u9fffA-Za-z0-9]{2,12}?)(?:是多少|有多少|为多少|达到多少|共多少|多少)",
                  q or "")
    if m:
        out.append(re.sub(r"^(?:[0-9]{4}年|年|现在|目前|当前|今年|去年|中国|我国|全国)+",
                          "", m.group(1)))
    if subject:
        out.append(str(subject))
    for w in ("出生人口", "人口", "销量", "价格", "收入", "产量", "面积", "距离",
              "重量", "热量", "温度", "增速", "比例", "人均", "消费", "服务费"):
        if w in (q or ""):
            out.append(w)
    # 去重、去单字
    return list(dict.fromkeys(x for x in out if x and len(x) >= 2))


def _metric_ok(ctx, word):
    """指标匹配：头词（末 2 字）+ 限定词（前段任一二字窗）同时命中。
    「出生人口」不会命中「死亡人口」；「中国出生人口」这类带地名的长指标
    仍可用「出生」+「人口」对上（页面常省略/写错字）。"""
    if not word:
        return False
    head = word[-2:]
    mod = word[:-2]
    if not mod:
        return head in ctx
    _mod_ok = mod in ctx or any(mod[i:i + 2] in ctx for i in range(len(mod) - 1))
    if head in ctx and _mod_ok:
        return True
    # 页面省略/错字（「出生人954万」缺「口」）：头词首字 + 限定词都在也认
    return bool(head and head[0] in ctx and _mod_ok)


def _number_facts(text, metric_words, year=None):
    """从一句/一段里抽「指标 + 数值 + 单位」事实。"""
    facts = []
    text = clean(text)
    for m in re.finditer(r"(" + _NUM + r")\s*(" + _UNIT_RE + ")", text):
        val, unit = m.group(1), m.group(2)
        # 日期不是数值事实（2024年/10月/3日）
        if text[m.end():m.end() + 1] in ("年", "月", "日", "届", "次"):
            continue
        # 比较从句里的差值（比 2023 年多 52 万）不是指标值本身
        _pre = text[max(0, m.start() - 14):m.start()]
        if re.search(r"(比.{0,10}(多|少|高|低)|增长|下降|增加|减少|上升|回落)\s*$", _pre):
            continue
        lo = max(0, m.start() - 28)
        ctx = text[lo:m.end() + 28]
        # 指标命中：上下文里有指标词（或指标词的二字窗）
        hit = False
        for w in metric_words:
            if w in ctx:
                hit = True
                break
            if len(w) >= 2 and any(w[i:i + 2] in ctx for i in range(len(w) - 1)):
                hit = True
                break
        if not hit:
            continue
        _y = _YEAR.findall(ctx)
        facts.append({"value": val, "unit": unit, "ctx": ctx,
                      "year": (_y[0] if _y else year)})
    return facts


def _comparative(ctx):
    """同一上下文里的比较从句：「比2023年多52万人」→ (方向, 差值, 单位)。"""
    m = re.search(r"比\s*((?:19|20)\d{2})\s*年?\s*(多|少|高|低|增长|下降|增加|减少)\s*"
                  r"(" + _NUM + r")\s*(" + _UNIT_RE + ")", ctx)
    if not m:
        return None
    return (m.group(1), m.group(2), m.group(3), m.group(4))


def _range_value(ctx):
    m = re.search(r"(" + _NUM + r")\s*(?:至|到|-|~|—|–)\s*(" + _NUM + r")\s*(" + _UNIT_RE + r")",
                  ctx or "")
    if m:
        return f"{m.group(1)}–{m.group(2)}{m.group(3)}"
    return None


def _fmt_value(v, unit):
    try:
        f = float(v)
        s = f"{f:.2f}".rstrip("0").rstrip(".")
    except Exception:
        s = str(v)
    return f"{s}{unit}"


_UNIT_CONV = {
    ("英里", "公里"): 1.609344, ("公里", "英里"): 0.621371,
    ("英尺", "米"): 0.3048, ("米", "英尺"): 3.28084,
    ("英寸", "厘米"): 2.54, ("厘米", "英寸"): 0.393701,
    ("磅", "公斤"): 0.45359237, ("公斤", "磅"): 2.20462262,
    ("盎司", "克"): 28.3495231, ("克", "盎司"): 0.035274,
    ("加仑", "升"): 3.78541178, ("升", "加仑"): 0.264172,
    ("海里", "公里"): 1.852, ("公里", "海里"): 0.539957,
    ("亩", "平方米"): 666.6667,
}
_UNIT_NAMES = ("平方米", "英里", "公里", "千米", "英尺", "英寸", "厘米", "米",
               "公斤", "千克", "磅", "盎司", "克", "加仑", "升", "海里", "亩")


def _norm_unit(u):
    return {"千米": "公里", "千克": "公斤"}.get(u, u)


def answer_unit(q):
    """单位换算：确定性算术，直接算，不查不编。"""
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(" + "|".join(_UNIT_NAMES) + r")\s*"
                  r"(?:等于|是|=|换算成?|合)\s*(?:多少|几)?\s*(" +
                  "|".join(_UNIT_NAMES) + r")", q or "")
    if not m:
        return None
    a, u1, u2 = float(m.group(1)), _norm_unit(m.group(2)), _norm_unit(m.group(3))
    k = _UNIT_CONV.get((u1, u2))
    if not k:
        return None
    v = a * k
    s = f"{v:.6f}".rstrip("0").rstrip(".")
    return f"{m.group(1)} {u1} = {s} {u2}"


def answer_number(q, corpus, subject=None, goal=None):
    """数值/事实问：抽到匹配年份与指标的数 → 直接给答案（可带比上年的差）。"""
    years = _YEAR.findall(q or "")
    metric = _metric_words(q, subject)
    if not metric:
        return None
    facts = []
    for ln in corpus:
        facts += _number_facts(ln, metric, None)
    if years:
        facts = [f for f in facts if f.get("year") in years]
    if facts and metric:
        _long = max(metric, key=len)
        _primary = [f for f in facts if _metric_ok(f["ctx"], _long)]
        if not _primary:
            _primary = [f for f in facts if _metric_ok(f["ctx"], metric[0])]
        if _primary:
            facts = _primary
    # 主体闸：问中国 GDP 不能拿美国/别项的数；「出生人口」不能拿「死亡人口」
    if facts and subject:
        _sp = []
        for _f in facts:
            _c = _f["ctx"]
            # 反义指标先排（「死亡人口」不能因为同有「中国」「人口」就冒充出生人口）
            _drop = False
            for _a, _b in (("出生", "死亡"), ("进口", "出口"), ("收入", "支出"),
                           ("买入", "卖出"), ("流入", "流出"), ("增加", "减少")):
                if _a in subject and _b in _c and _a not in _c:
                    _drop = True
                if _b in subject and _a in _c and _b not in _c:
                    _drop = True
            if _drop:
                continue
            if subject in _c or _metric_ok(_c, subject):
                _sp.append(_f)
                continue
            if any(subject[i:i + 2] in _c for i in range(len(subject) - 1)):
                _sp.append(_f)
        if _sp:
            facts = _sp
    _cls = _expected_unit(q)
    if _cls and facts:
        facts = [f for f in facts if _unit_in(f["unit"], _cls)]
    if not facts:
        return None
    try:
        _vals = {round(float(f["value"]), 2) for f in facts}
        if len(_vals) >= 2 and min(_vals) > 0:
            if (max(_vals) - min(_vals)) / min(_vals) > 0.2:
                return None
    except Exception:
        pass
    # 优先选年份匹配 + 上下文含完整指标的
    def _score(f):
        s = 0
        if years and f.get("year") == years[0]:
            s += 3
        if any(w in f["ctx"] for w in metric if len(w) >= 3):
            s += 2
        s += min(len(f["ctx"]), 60) / 100.0
        return s
    facts.sort(key=_score, reverse=True)
    best = facts[0]
    _m = (max(metric, key=len) if metric else "该指标")
    _m = re.sub(r"^[的了年\s]+", "", _m)
    # 指标标签带上主体，避免「GDP 约 134.9 万亿」这种没有主语的答案
    if subject:
        if subject in _m:
            pass
        elif _m in subject:
            _m = subject
        elif len(_m) <= 4 or re.fullmatch(r"[A-Za-z]+", _m):
            _m = subject + _m
    _y = (years[0] + " 年") if years else ""
    _rv = _range_value(best["ctx"])
    _u = best["unit"]
    if _cls == "money" and _u in ("万亿", "亿", "万"):
        _u += "元"
    _val = _rv or _fmt_value(best["value"], _u)
    if _cls == "money" and _rv and not any(x in _rv for x in ("元", "美元", "欧元", "日元")):
        _val += "元"
    ans = f"{_y}{_m}约 {_val}"
    comp = _comparative(best["ctx"])
    if comp:
        _cy, _dir, _dv, _du = comp
        ans += f"（比 {_cy} 年{_dir} {_fmt_value(_dv, _du)}）"
    ans += "。"
    # 同句若还有同指标的第二数值（区间/上下限）不硬塞，避免歧义
    return ans


def answer_compare(q, corpus, pair):
    """对比问：两方都要有同单位数值 → 直接给对比结论（可算差/比例）。"""
    if not pair:
        return None
    A, B, metric = pair
    years = _YEAR.findall(q or "")
    mw = [m for m in (metric, "人口", "销量", "价格", "收入", "面积", "热量") if m and m in (q or "")]
    if metric:
        mw = [metric] + [x for x in mw if x != metric]
    if not mw:
        mw = [A, B]

    def _pick(ent):
        best = None
        for ln in corpus:
            t = clean(ln)
            if ent not in t:
                continue
            fs = _number_facts(t, mw, years[0] if years else None)
            # 取与实体同句、且上下文含指标的那个
            for f in fs:
                if ent in f["ctx"]:
                    if best is None:
                        best = f
        return best

    fa, fb = _pick(A), _pick(B)
    if not (fa and fb) or fa["unit"] != fb["unit"]:
        return None
    try:
        va, vb = float(fa["value"]), float(fb["value"])
    except Exception:
        return None
    unit = fa["unit"]
    _y = (years[0] + " 年") if years else ""
    diff = abs(va - vb)
    big, small = (A, B) if va >= vb else (B, A)
    pct = (diff / min(va, vb) * 100) if min(va, vb) else 0
    head = (f"{_y}{A}的{metric or '数据'}约 {_fmt_value(fa['value'], unit)}，"
            f"{B} 约 {_fmt_value(fb['value'], unit)}；")
    if diff == 0:
        return head + "两者基本持平。"
    return head + f"{big} 比 {small} 多 {_fmt_value(str(round(diff, 2)), unit)}（约 {pct:.0f}%）。"


_CHOICE_STOP = set((
    "比较 对比 哪个 更好 适合 可以 没有 一个 就是 但是 因为 所以 而且 以及 "
    "还是 这个 那个 我们 你们 他们 自己 时候 现在 目前 如果 这样 那样 什么 "
    "怎么 为什么 两个 方面 来说 而言 一般 其实 非常 很多 一些 不同 重要 主要 "
    "需要 可能 应该 已经 进行 通过 由于 对于 关于 根据 表示 认为 觉得 提供 "
    "使用 选择 地方 问题 情况 数据 资料 内容 相关 同时 此外 另外 因此 然后 "
    "不是 不在 优势 特点 特色 部分 用户 产品 功能 体验 表现"
).split())
_NUMERIC_METRIC = re.compile(
    r"(多少|热量|价格|贵|便宜|高|低|大|小|快|慢|厚|薄|重|轻|差多少|几分|排名|"
    r"人口|面积|gdp|收入|产量|销量|增速|增长率|失业率|汇率|利率|房价|续航)", re.I)


def _choice_factors(corpus, A, B, require_side=True):
    """从证据里抽「因素」：谈到 A/B 的小句中的名词，按小句归属到 A/B/两边。
    不预设手机/城市领域词表——换任何一对比较对象都走同一套。
    小句省略主语时沿用上一小句的一边（「重庆房价低，交通方便，夏天更热」）。"""
    from collections import Counter
    # 显式按文件加载句法层：`import structure` 在本进程会命中 emerge/structure.py
    # （同名遮蔽），那样 parse 不存在/语义不同 → 因素永远为空（实测对比题）。
    _ST = None
    try:
        import importlib.util as _ilu
        import os as _os
        import sys as _sys
        _key = "_synthesize_structure"
        if _key in _sys.modules:
            _ST = _sys.modules[_key]
        else:
            _spec = _ilu.spec_from_file_location(
                _key, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                                    "structure.py"))
            _ST = _ilu.module_from_spec(_spec)
            _spec.loader.exec_module(_ST)
            _sys.modules[_key] = _ST
    except Exception:
        _ST = None
    def _hit(x, clause):
        if x in clause:
            return True
        if len(x) >= 2 and x[:2] in clause:
            return True
        return any(w.lower() in clause.lower()
                   for w in re.findall(r"[A-Za-z]{2,}", x))

    cnt = Counter()
    where = {}
    strong = set()
    _CMP_MARK = re.compile(r"(比|更|不如|胜在|赢在|优势|劣势|缺点|短板|强|弱|"
                           r"贵|便宜|快|慢|续航|价格|性价比)")
    for ln in corpus:
        cur = set()
        for clause in re.split(r"[，,；;。]", clean(ln)):
            clause = clause.strip()
            if not clause:
                continue
            hits = {x for x in (A, B) if _hit(x, clause)}
            if hits:
                cur = hits
            elif cur:
                hits = set(cur)          # 省略主语的后续小句归给上一个小句
            if require_side and not hits:
                continue
            if not _ST:
                continue
            try:
                _, nodes = _ST.parse(clause, "zh")
            except Exception:
                continue
            for n in nodes:
                if n.get("upos") not in ("NOUN", "PROPN"):
                    continue
                w = (n.get("form") or "").strip()
                if (len(w) < 2 or w in _CHOICE_STOP
                        or w in A or w in B or A in w or B in w):
                    continue
                cnt[w] += 1
                where.setdefault(w, set()).update(hits or set())
                if _CMP_MARK.search(clause):
                    strong.add(w)
    names = [w for w, _c in cnt.most_common(20)]
    # 优先「比较句里出现」的因素：那是证据自己在说「比什么」，
    # 比全语料名词更接近判断口径（硬件/性价比/生态 vs 玩家/论坛/朋友）。
    if len(strong) >= 2:
        names = [w for w in names if w in strong]
    return [(w, where.get(w) or set()) for w in names]


def answer_choice(q, corpus, pair):
    """选择问（A好还是B好）：因素来自证据本身，按小句归属两边；不站队、不编。
    只有真在一侧小句出现的因素才算该侧优势；两边都提到的算共同因素。"""
    if not pair:
        return None
    A, B, M = pair
    if (M or "").strip() and _NUMERIC_METRIC.search(M or ""):
        return None                  # 数值指标交给 answer_compare
    factors = _choice_factors(corpus, A, B)
    if len(factors) < 2:
        # 两边小句里抽不出因素 → 退回「全语料讨论的因素」（不归属到某一边），
        # 给判断口径而不是硬判。仍抽不出才承认对照不足。
        _all = _choice_factors(corpus, A, B, require_side=False)
        _terms = [w for w, _hs in _all if len(w) >= 2][:5]
        if len(_terms) >= 2:
            return ("「" + A + "」和「" + B + "」没有唯一答案，证据里讨论的取舍因素："
                    + "、".join(_terms)
                    + "。\n按你最看重的因素排序，排第一的那条对应的那一方就是你的选择；"
                      "没取到的因素不硬判。")
        if corpus and any(A in clean(x) or B in clean(x) for x in corpus):
            return (f"「{A}」和「{B}」这轮没取到能对照的因素（只有泛介绍或单边信息）。"
                    "要判断，至少需要同一场景/同一条件下的对照；不硬判。")
        return None
    onlyA = [w for w, hs in factors if hs == {A}]
    onlyB = [w for w, hs in factors if hs == {B}]
    both = [w for w, hs in factors if len(hs) >= 2]
    out = [f"「{A}」和「{B}」没有唯一答案，证据里能对上的因素："]
    if onlyA:
        out.append(f"· 只在「{A}」侧出现：" + "、".join(onlyA[:5]))
    if onlyB:
        out.append(f"· 只在「{B}」侧出现：" + "、".join(onlyB[:5]))
    if both:
        out.append("· 两边都提到：" + "、".join(both[:5]))
    if onlyA and onlyB:
        out.append("取舍口径：更看重" + "、".join(onlyA[:2])
                   + " → 倾向「" + A + "」；更看重" + "、".join(onlyB[:2])
                   + " → 倾向「" + B + "」。")
    else:
        out.append("证据没有形成单边优势（因素多为两边共有），不硬判谁更好。")
    out.append("没取到的因素不硬判；这是按证据做的取舍，不是站队。")
    return "\n".join(out)


def answer_mechanism(q, corpus, subject=None):
    """原理/机制/构造/流程问：抽机制句 → 组织成「原理是…；…」。"""
    if not re.search(r"(原理|机制|构造|组成|流程|制造|怎么工作|如何工作|工作过程|推进|能飞|会飞)",
                     q or ""):
        return None
    marks = ("靠", "通过", "利用", "依据", "由于", "使", "产生", "喷射", "燃烧",
             "推进", "反作用", "作用力", "形成", "转换")
    # 图书目录/带货文案不是原理句
    bad = re.compile(r"(第\s*\d+\s*章|介绍了|图书|推荐指数|⭐|👍|🍀|目录|出版社|"
                     r"作者|定价|页数|购买|词条|站内信|通知您|短信|登录|"
                     r"注册|编辑|收藏|播报|扫码|客户端|昨晚|今晨|今天|发射升空|"
                     r"成功将|卫星|记者|报道|新闻|新华社|央视|…|\?\?)")
    cand = []
    for ln in corpus:
        for sent in sentences(clean(ln)):
            if len(sent) < 14 or len(sent) > 120:
                continue
            if bad.search(sent):
                continue
            _m = [m for m in marks if m in sent]
            if not _m:
                continue
            # 原理句必须真的谈到该主体（否则会捡到百科页的登录/通知文案）；
            # 主体可能带限定语（火箭发射原理 → 火箭），用前两字做锚
            if subject:
                _key = subject[:2] if re.search(r"[\u4e00-\u9fff]", subject) else subject
                if _key not in sent:
                    continue
            cand.append((2 + len(_m), sent))
    cand.sort(key=lambda x: -x[0])
    picked = []
    for _sc, sent in cand:
        sent = re.sub(r"^[^\u4e00-\u9fffA-Za-z0-9]+", "", sent).strip(" 。；")
        if sent and sent not in picked:
            picked.append(sent)
        if len(picked) >= 3:
            break
    if not picked:
        return None
    _t = f"「{subject}」" if subject else "它"
    return _t + "的原理/过程是：\n" + "\n".join(
        f"{i}) {x}。" for i, x in enumerate(picked[:3], 1))


def answer_season(q, corpus, subject=None):
    """最佳季节/什么时候去：抽月份/季节 + 推荐词 → 给时间窗答案。"""
    if not re.search(r"(最佳|最适合|适合|什么时候去|几月|季节|气候)", q or ""):
        return None
    _MONTH = r"(?:\d{1,2}|十[一二]|[一二三四五六七八九十])\s*月"
    windows = []
    for ln in corpus:
        t = clean(ln)
        if not re.search(r"(最佳|适合|推荐|最好|宜|旺季|淡季)", t):
            continue
        ms = re.findall(_MONTH, t)
        if ms:
            for m in ms:
                m = m.replace(" ", "")
                if m not in windows:
                    windows.append(m)
        elif re.search(r"[春夏秋冬]", t) and len(windows) < 2:
            _s = re.search(r"([春夏秋冬][季]?)", t).group(1)
            if _s not in windows:
                windows.append(_s)
        if len(windows) >= 4:
            break
    if not windows:
        return None
    _t = f"「{subject}」" if subject else ""
    return f"{_t}适合的时间段，资料里提到：{'、'.join(windows[:4])}（按来源推荐口径，具体以当地当年气候为准）。"


def answer_time(q, corpus, subject=None):
    """时间问（什么时候测的/哪年建的）：从证据原句抽年份/日期，按年排序。
    只抽「谈到主体 + 谈到该动作」的句子，不拿别的事项的年份凑数。"""
    if not re.search(r"(什么时候|哪一年|哪年|何时|几时)", q or ""):
        return None
    acts = [w for w in ("测量", "测", "通车", "开通", "运营", "启用", "建成",
                        "竣工", "落成", "开馆", "开业",
                        "建设", "建", "成立", "发布", "发现",
                        "发射", "上映", "发行", "出生", "开通", "登顶", "夺冠",
                        "发明", "创立", "签署", "完成", "结束", "开始")
            if w in (q or "")]
    acts.sort(key=len, reverse=True)
    _allc = "".join(corpus)
    if "测" in (q or "") and ("测量" in _allc or "高程" in _allc):
        acts = ["测量", "测高", "测定", "高程"]
    hits = []
    for ln in corpus:
        t = clean(ln)
        if len(t) < 10:
            continue
        # 周年/以来/截至 句里的年份不是「发生时间」（通车7周年 → 2025）
        if re.search(r"(周年|以来|截至|预计|将于|计划|规划|倒计时)", t):
            continue
        if subject and subject not in t:
            continue
        if acts and not any(a in t for a in acts):
            continue
        # 登山/登顶年份不是「测量」时间
        if re.search(r"(登顶|登山|攀登|北坡|南坡)", t) and not re.search(
                r"(测量|测高|测定|高程)", t):
            continue
        for m in re.finditer(
                r"((?:19|20)\d{2})(?:\s*年(?:\s*(\d{1,2})\s*月"
                r"(?:\s*(\d{1,2})\s*日)?)?)?", t):
            y = m.group(1)
            if acts:
                _near = t[max(0, m.start() - 30):m.end() + 30]
                if not any(a in _near for a in acts):
                    continue
            # 年份在前、动作在后（2018年正式通车）比动作在前更可信
            _score = 2 if acts and any(a in t[m.end():m.end() + 20] for a in acts) else 1
            md = ""
            if m.group(2):
                md = f"{int(m.group(2))} 月"
                if m.group(3):
                    md += f"{int(m.group(3))} 日"
            hits.append((y, md, _score))
    if not hits:
        return None
    by, score = {}, {}
    for y, md, sc in hits:
        score[y] = max(score.get(y, 0), sc)
        if y not in by or (md and not by[y]):
            by[y] = md
    years = sorted(by, key=lambda y: (-score.get(y, 0), y))
    parts = [f"{y} 年" + (f"（{by[y]}）" if by[y] else "") for y in years[:6]]
    _sub = f"「{subject}」" if subject else ""
    return _sub + "相关记录里提到的时间：" + "、".join(parts) + \
        "（按证据原句抽取，具体口径以来源为准）。"


def answer_definition(q, corpus, subject=None):
    """定义问：抽「X 是/指/称为 Y」→ 用自己的句式给出定义。"""
    subj = subject
    if not subj:
        m = re.search(r"(?:什么是|什么叫)([\u4e00-\u9fffA-Za-z0-9]{2,12})", q or "")
        subj = m.group(1) if m else None
    if not subj:
        return None
    for ln in corpus:
        t = clean(ln)
        if subj not in t:
            continue
        # 允许主体后带英文/括号注释：区块链（Blockchain）是一种…
        m = re.search(re.escape(subj) +
                      r"(?:[（(][^）)]{0,24}[）)])?" +
                      r"[，, ]*(?:是|指|称为|指的是|是一种|属于)(.{6,100})", t)
        if m:
            body = m.group(1).strip(" ，。；")
            # 标题/提问句不是定义（「区块链指的是什么通俗解释 - 知乎」）
            if re.match(r"(什么|如何|怎么|怎样|哪种|哪些)", body):
                continue
            if "？" in body or "?" in body:
                continue
            if re.search(r"[-—|]\s*(知乎|百度|搜狐|新浪|简书|CSDN|博客园)", body):
                continue
            if len(body) < 8 or len(body) > 90:
                continue
            # 只排「以第一/第二人称开头的聊天话」；定义正文里出现“我们”不算
            if re.match(r"^(?:你|我|大家|咱们)", body) or re.search(
                    r"…|\.\.\.|！|!|觉得|开玩笑|哈哈", body):
                continue
            return f"{subj}指的是{body}。"
    return None


def answer_steps(q, corpus, subject=None):
    """方法/怎么学问：抽步骤/建议句，排成编号步骤（不是原句堆叠）。"""
    if not re.search(r"(怎么|如何|怎样|步骤|方法|入门)", q or ""):
        return None
    marks = ("第一步", "首先", "先", "然后", "接着", "其次", "最后", "再", "第1步",
             "第2步", "第3步")
    picked = []
    for ln in corpus:
        t = clean(ln)
        if len(t) < 8 or len(t) > 500:
            continue
        # 编号列表：1、xxx 2、xxx
        _numbered = re.findall(r"(\d+)[、.．]\s*([^0-9]{6,80})", t)
        for _n, _body in _numbered:
            _b = re.split(r"[：:，,。；;、]", _body)[0].strip(" 。；，")
            if 4 <= len(_b) <= 40 and _b not in picked:
                picked.append(_b)
        if _numbered:
            continue                      # 编号句已抽，别再整句重复
        if not any(k in t for k in marks):
            continue
        # 剥掉编号/连接词，留动作
        body = re.sub(r"^(第[一二三四五六七八九十1-9]步|首先|然后|接着|其次|最后|再)[，,：: ]*",
                      "", t)
        body = re.split(r"[：:，,。；;、]", body.strip(" 。；，"))[0].strip(" 。；，")
        if 6 <= len(body) <= 80:
            picked.append(body)
        if len(picked) >= 4:
            break
    if len(picked) < 1:
        return None
    _t = f"「{subject}」" if subject else "这件事"
    return _t + "可以按这几步来：\n" + "\n".join(
        f"{i}) {x}。" for i, x in enumerate(picked, 1))


_FOCUS_STOP = re.compile(
    r"(为什么|为何|怎么|怎样|如何|什么|哪些|哪个|哪里|成因|原因|由来|起源|"
    r"形成|产生|出现|变成|这么|那么|是|的|了|会|能|要|在|有|和|与|及)")


def _focus_terms(q, subject=None):
    """问句焦点词（去掉疑问/功能词与主体后的实词块）。
    「为什么天是蓝的」→ ['蓝']；「泉州提线木偶戏起源」→ ['提线木偶戏']。"""
    t = _FOCUS_STOP.sub("|", q or "")
    if subject:
        t = t.replace(subject, "|")
    out = []
    for part in t.split("|"):
        part = part.strip()
        if not part or part in out:
            continue
        if re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9]{1,8}", part):
            out.append(part)
    return out[:3]


def answer_causal(q, corpus, subject=None):
    """因果问：抽成因句 → 归并成 2-3 条机制（去重、去站点噪声）。"""
    if not re.search(r"(为什么|为何|怎么形成|成因|原因|起源|由来|怎么来的|怎么起源)", q or ""):
        return None
    marks = ("因为", "由于", "所以", "因此", "导致", "形成", "随着", "使得", "从而",
             "源于", "起源于", "始于", "发源", "源头", "由来")
    _focus = _focus_terms(q, subject)
    picked = []
    for ln in corpus:
        t = clean(ln)
        if len(t) < 10:
            continue
        for clause in re.split(r"[。；;]", t):
            clause = clause.strip(" ，,")
            if not (8 <= len(clause) <= 120):
                continue
            if not any(k in clause for k in marks):
                continue
            # 成因句必须谈到主体（或主体的 3 字窗），否则会把别的事物的成因当成答案
            if subject and subject not in clause:
                _w3 = [subject[i:i + 3] for i in range(len(subject) - 2)]
                if not any(w in clause for w in _w3):
                    continue
            # 还要谈到问句焦点（「天」单独太弱：天然/天气 都会误命中）
            if _focus and not any(w in clause for w in _focus):
                continue
            clause = re.sub(r"^[^\u4e00-\u9fffA-Za-z0-9]+", "", clause).strip(" 。；，")
            if clause and clause not in picked:
                picked.append(clause)
            if len(picked) >= 3:
                break
        if len(picked) >= 3:
            break
    if len(picked) < 1:
        return None
    _t = f"「{subject}」" if subject else "这个现象"
    return _t + "的成因，证据里能对上的是这几条：\n" + "\n".join(
        f"{i}) {x}。" for i, x in enumerate(picked, 1))


def answer_classification(q, corpus, subject=None):
    """「A 是/属于 B 吗」：从资料里找归类句 → 给分类答案（标注是网上资料）。"""
    # 定义问不是分类问（「什么是区块链」不能被读成「什么属于区块链」）
    if re.search(r"(什么是|是什么|什么叫|指的是|定义|含义)", q or ""):
        return None
    m = re.match(r"^(?:那)?(.{2,10}?)(?:是|属于|算)(.{2,8}?)(?:吗|么|？|\?)*$",
                 (q or "").strip())
    if not m:
        return None
    A, B = m.group(1).strip(), m.group(2).strip()
    if A in ("什么", "啥", "哪些") or B in ("什么", "哪种", "哪个"):
        return None
    for ln in corpus:
        t = clean(ln)
        if A not in t or B not in t:
            continue
        if re.search(r"(不是|并非|不属于|算不上)", t) and re.search(
                re.escape(A) + r".{0,12}(不是|并非|不属于)", t):
            return f"网上分类资料说：{A}不属于{B}。"
        # 取含 A/B 与系词的那一小句，跳过投票/统计噪声（「…水果 480人 草本浆果 691人」）
        for clause in re.split(r"[。；;]", t):
            clause = clause.strip(" ，,")
            if A not in clause or B not in clause:
                continue
            if re.search(r"\d+\s*人", clause) or "?" in clause:
                continue
            if re.search(re.escape(A) + r".{0,24}(?:是|属于|归为|归入|算|称为).{0,12}"
                         + re.escape(B), clause) or \
                    re.search(re.escape(B) + r".{0,10}(包括|包含)" + re.escape(A), clause):
                _why = re.sub(r"^\d{4}年\d{1,2}月\d{1,2}日\s*[·\-]?\s*", "", clause)
                _why = re.sub(r"\[\d+\]|&#?\w+;", "", _why).strip(" ，,·")
                return f"是的，{A}属于{B}（网上分类资料：{_why[:40]}）。"
    return None


_ITEM_FUNC = re.compile(r"[的了是在有和与及或把被让给些个种座家条片处所这那"
                        r"從於與這為著]")
_ITEM_LEAD = re.compile(r"^(?:\d+|[一二三四五六七八九十百]+)"
                        r"(?:个|种|座|家|条|片|处|所|大|星|级)")
_ITEM_GLUE = re.compile(r"必吃|必去|打卡|包括|其中|位于|神似|首推|推荐|值得|"
                        r"来自|以及|虽然|但是")
_ITEM_TAIL = re.compile(r"(十大|最美|大全|攻略|盘点|排行榜|名单)$")
_PLACE_CAT = ("公园", "植物园", "动物园", "博物馆", "美术馆", "纪念馆", "景点",
              "景区", "古镇", "遗址", "基地", "草堂", "祠", "寺", "塔", "山",
              "湖", "街", "巷", "宫", "楼", "园")
_ALL_SUF = ("公园", "植物园", "动物园", "博物馆", "美术馆", "纪念馆", "遗址",
            "广场", "步行街", "基地", "路", "街", "巷", "祠", "寺", "塔",
            "湖", "山", "岛", "桥", "宫", "园", "巷子", "堰", "堂", "楼", "阁", "亭", "书店",
            "咖啡店", "火锅店", "餐厅", "酒店", "古镇", "海岛", "小吃", "烤鸭",
            "面馆", "饭店", "酒楼", "茶馆", "涮肉", "烤肉", "烤鸭店", "小吃店")


def _valid_item(x, cat=""):
    """条目校验（全局唯一一处）：专名不是任意后缀子串。
    排除：疑问/功能虚词、数量限定前缀（十大/五星级/各）、谓词胶水
    （必吃/首推/位于）、榜单修饰尾巴（最美/大全）。"""
    x = re.sub(r"^[和及与\s#、]+", "", (x or "").strip())
    x = re.sub(r"^(如|例如|比如|诸如|包括|介于|其中)+", "", x).strip()
    x = re.sub(r"[（(].*?[)）]", "", x).strip(" 　。，、；：!?！？…")
    if not (2 <= len(x) <= 10):
        return ""
    if re.match(r"^\d", x):          # 「6公里」这类量词不是地点
        return ""
    if re.search(r"(脉|之间|一带|平原|盆地)", x):   # 地理单元不是景点
        return ""
    if re.search(r"(好|美|不错|很多|许多)$", x):      # 「锦里夜景好」这类描述尾巴
        return ""
    if x in _ALL_SUF:                # 「公园」「景点」是类别，不是具体地点
        return ""
    if _ITEM_FUNC.search(x) or _ITEM_LEAD.match(x):
        return ""
    if _ITEM_GLUE.search(x) or _ITEM_TAIL.search(x):
        return ""
    if re.match(r"^(疏浚|修建|重建|开凿|治理|扩建|改建|保护|开发|建设|打造|修复)", x):
        return ""
    # 自由正文里会截到「康熙帝还为西湖」这类片段：含虚词/动词一律不算专名
    if re.search(r"(为|还|称|对|把|被|从|到|和|与|及|等|了|的|是|在|有|也|都|就|将|"
                 r"而|其|该|此|这|那|我|你|他|她|它|们|说法|传说|据|建于|位于|又称|原名)", x):
        return ""
    if cat and x == cat:
        return ""
    return x


def _add(items, x, cat=""):
    x = _valid_item(x, cat)
    if x and x not in items:
        items.append(x)


def _extract_items(corpus, q, subject=None):
    """从证据里抽候选条目：[(name, 来源条数, 首条证据原句)]。
    抽取口径只此一处——清单/推荐/规划共用，避免三套黑名单。"""
    _hit = [x for x in _ALL_SUF if x in (subject or "") or x in (q or "")]
    _SUF = _hit if _hit else _ALL_SUF
    _cat = _hit[0] if _hit else ""

    items = []
    enum_items = []
    for ln in corpus:
        t = clean(ln)
        # ① 编号榜单（「1、#四季民福烤鸭店」「2. 都江堰」）
        # ① 编号榜单：1、 / NO.1 / 第1名 / 1.
        for m in re.finditer(r"(?:^|[\s。；;])(?:NO[.．]?\s*|第\s*)?(\d{1,2})\s*"
                             r"(?:[、.．)）]|名|个|站)\s*#?"
                             r"([\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9]{1,12}?)"
                             r"(?=[\s，。、；：]|位于|是|在|有|可以|以|的|$)",
                             t):
            _add(items, m.group(2), _cat)
        # ② 枚举句（有：A、B／推荐：A、B／榜单：…）
        m = re.search(r"(?:有|包括|分别是|推荐|必去|必玩|去处|景点|好玩的地方|"
                      r"打卡|榜单)\s*[：:]\s*(.{6,200})", t)
        if m:
            for x in re.split(r"[、，,；;。\n]", m.group(1)):
                v = _valid_item(x, _cat)
                if v:
                    if v not in items:
                        items.append(v)
                    enum_items.append(v)
        # ②' 「拥有/有 A、B、C 等…」——百科式枚举（没有冒号）
        for m in re.finditer(r"(?:拥有|内有|包括|有)\s*([^。；\n]{6,140}?)\s*等", t):
            if "、" in m.group(1) or "，" in m.group(1):
                for x in re.split(r"[、，,；;。\n]", m.group(1)):
                    v = _valid_item(x, _cat)
                    if v:
                        if v not in items:
                            items.append(v)
                        enum_items.append(v)
        # ③ 正文里的专名（XX公园/XX烤鸭店）
        for suf in _SUF:
            for m in re.finditer(r"(?:^|[，。、；：！？\s\d])"
                                 r"([\u4e00-\u9fff]{1,6}" + suf + r")", t):
                x = m.group(1)
                x = re.sub(r"^(?:大去|神似|首推|推荐|值得|必去|打卡|走进|"
                           r"位于|包括|其中|以及|从|到|去|来|吃|尝|喝|品|"
                           r"有|是|在|游|逛|和|与|及)+", "", x)
                _city = re.match(r"^(?:上海|北京|广州|深圳|成都|杭州|南京|"
                                 r"武汉|西安|重庆|苏州|天津)(.+)$", x)
                if _city and len(_city.group(1)) >= 4:
                    x = _city.group(1)
                _add(items, x, _cat)
        if len(items) >= 8:
            break

    # 有 3 个以上「A、B、C 等X」枚举候选 → 只用这批（散文截取容易截出半句话）
    if len(enum_items) >= 3:
        items = list(dict.fromkeys(enum_items))

    # 多来源复现：至少两条证据都提到的条目更可能是真专名
    if len(items) >= 4:
        _cnt = {x: sum(1 for ln in corpus if x in clean(ln)) for x in items}
        _strong = [x for x in items if _cnt.get(x, 0) >= 2]
        if len(_strong) >= 2:
            items = _strong

    # 地点+类别问：条目必须属于该类别
    if items:
        try:
            import intent as _IT2
            _place = _IT2._geo_anchor(q)
            if _place and _cat and _cat in _PLACE_CAT:
                _ok = [x for x in items if _cat in x]
                items = _ok
        except Exception:
            pass

    # 去包含：同一家「护国寺」/「护国寺小吃」只留长的
    if items:
        items = [x for x in items if not any(x != y and x in y for y in items)]

    # 地点锚在时：整份语料都没提到该地点 → 判定为跨地域噪声，整批丢弃。
    # （单条证据可能只是榜单里的一行，不要求每行都复述城市名）
    _place0 = _plan_place(q, subject)
    _travel_q = bool(re.search(r"(景点|旅游|旅行|好玩|必去|游玩|打卡|行程|路线|攻略|去处|古镇|公园)", q or ""))
    if _place0 and _travel_q and items:
        if not any(_place0 in clean(ln) for ln in corpus):
            items = []
        else:
            # 「杭州萧山」这类地名+区县不是景点（西湖本身会以「西湖」单独出现）
            items = [x for x in items
                     if not (x.startswith(_place0) and len(x) <= len(_place0) + 3)]
            try:
                import query_plan as _QP
                _LOCS = set(_QP._LOCS)
                items = [x for x in items if x == _place0 or x not in _LOCS]
            except Exception:
                pass

    # 旅游类问题：证据句必须带旅游语义（挡住「杭州萧山」这类行政区/地理句）
    if re.search(r"(景点|好玩|旅游|必去|游玩|打卡|行程|路线|攻略)", q or "") and items:
        _TR = re.compile(r"(景点|名胜|旅游|游玩|打卡|公园|古镇|遗址|街区|风情街|"
                         r"园林|故居|博物馆|纪念馆|步行街|寺|祠|塔|湖|堰|堂)")
        _keep = []
        for x in items:
            for ln in corpus:
                t = clean(ln)
                if x in t and _TR.search(t):
                    _keep.append(x)
                    break
        items = _keep

    out = []
    for x in items:
        cnt = sum(1 for ln in corpus if x in clean(ln))
        ev = ""
        best = None
        for ln in corpus:
            t = clean(ln)
            if x not in t or not (6 <= len(t) <= 140):
                continue
            # 榜单/编号句描述少，优先取「有描述、枚举符号少、长度适中」的那句
            score = (t.count("、") * 3
                     + len(re.findall(r"\d{1,2}\s*[.、．)）]", t)) * 3
                     + abs(len(t) - 28) / 28.0)
            if re.search(r"等[\u4e00-\u9fff]{2,10}", t):
                score -= 6          # 并列 + 类别尾巴
            if re.search(re.escape(x) + r"\s*(则是|便是|也是|是|位于|地处|坐落|建于|始建于|属|以|为|被誉为|被称为)", t):
                score -= 20         # 「X 是/位于/地处…」直接描述，最优先
            if best is None or score < best:
                best, ev = score, t
        out.append((x, cnt, ev))
    return out


def answer_list(q, corpus, subject=None):
    """列举/推荐问：枚举结构优先，专名兜底，最后按「多来源复现」排序。"""
    if not re.search(r"(哪家|哪些|推荐|排行|榜|清单|有哪些|有什么|好玩|好去处|"
                     r"必去|玩什么|吃什么|逛什么|买什么|选什么|哪款)", q or ""):
        return None
    info = _extract_items(corpus, q, subject)
    if len(info) < 2:
        return None
    items = [x for x, _c, _e in info]
    _t = f"「{subject}」" if subject else ""
    _cnt = {x: c for x, c, _e in info}
    _multi = [x for x in items if _cnt.get(x, 0) >= 2]
    _single = [x for x in items if _cnt.get(x, 0) < 2]
    _rec = bool(re.search(r"(推荐|好玩|好吃|好去处|必去|玩什么|吃什么)", q or ""))
    _head = ("按「推荐」诉求，证据里反复出现的是：" if _rec
             else "按来源榜单顺序，证据里出现的是：")
    out = _t + _head + "、".join(items[:5]) + "。"
    _why = []
    if _multi:
        _why.append("、".join(_multi[:3]) + " 在多条来源里重复出现，作为首选更稳")
    if _single:
        _why.append("、".join(_single[:2]) + " 只有单条来源提到，优先级次之")
    if _why:
        out += "\n取舍依据：" + "；".join(_why) + "。"
    out += "具体票价/开放时间等字段未取到，不编。"
    return out


_DIGITS = {"一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5,
           "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _days_of(q):
    """从问句里读天数（唯一硬约束）；读不到返回 None，绝不默认编一个。"""
    m = re.search(r"([一二两三四五六七八九十\d]{1,3})\s*(?:天|日)", q or "")
    if m:
        s = m.group(1)
        if s.isdigit():
            n = int(s)
        elif s == "十":
            n = 10
        elif s.startswith("十"):
            n = 10 + _DIGITS.get(s[1:], 0)
        elif "十" in s:
            a, b = s.split("十", 1)
            n = _DIGITS.get(a, 0) * 10 + (_DIGITS.get(b, 0) if b else 0)
        else:
            n = _DIGITS.get(s, 0)
        if 1 <= n <= 15:
            return n
    if re.search(r"周末", q or ""):
        return 2
    if re.search(r"小长假", q or ""):
        return 3
    return None


def _plan_place(q, subject):
    """地点只认地名账命中；账没命中就不硬贴一个可能是垃圾的主体。"""
    try:
        import intent as _IT
        p = _IT._geo_anchor(q)
        if p and len(p) >= 2:
            return p
    except Exception:
        pass
    s = re.sub(r"([0-9一二两三四五六七八九十]+\s*[天日]).*$", "", subject or "")
    s = re.sub(r"(旅游|旅行|行程|安排|规划|路线|攻略|景点|推荐|怎么|如何|的)", "", s).strip()
    return s if 2 <= len(s) <= 8 else ""


def _reason_of(name, cnt, ev, names=()):
    """每个地方一条理由：取证据里对它描述最完整的一个短句。
    先去榜单痕迹、再去其它候选名，剩下的才是「为什么推荐它」。"""
    t = ev or ""
    parts = re.split(r"[。；;！!？?\n，,]", t) or [t]

    # ① 先找“名字 + 谓语”的描述句（这是真正的分析依据）
    _best, _best_score = "", -10 ** 9
    for p in parts:
        if name not in p:
            continue
        pos = p.find(name)
        after = p[pos + len(name):].strip(" 　，,、：:。；;")
        m = re.match(r"^(则是|便是|也是|是|位于|地处|坐落于|坐落|建于|始建于|"
                     r"属|为|以|因|可|由|又|有|拥有|被誉为|被称为|素有|距|占地)", after)
        if not m:
            continue
        seg = after[len(m.group(0)):].strip(" 　，,、：:。；;")
        seg = re.sub(r"[、，,]{2,}", "、", seg).strip("、，, ：:。 ")
        if len(seg) < 6 or seg.endswith("等"):
            continue
        score = len(seg) - seg.count("、") * 6
        if score > _best_score:
            _best, _best_score = seg, score
    if _best:
        if len(_best) > 46:
            _best = _best[:46] + "…"
        return _best + (f"（{cnt} 条来源）" if cnt > 1 else "")

    # ② 没有描述句，才退回“并列类别”
    _m = re.search(r"等([\u4e00-\u9fff]{2,10})", t)
    if _m and name in t and "、" in t:
        return (f"属「{_m.group(1)}」类（与其它候选并列列出）"
                + (f"（{cnt} 条来源）" if cnt > 1 else ""))
    best, best_score = "", -10 ** 9
    for p in parts:
        if name not in p:
            continue
        # 取「名字之后」的部分：X 是/位于/地处… → 描述在名字后面
        pos = p.find(name)
        after = p[pos + len(name):].strip(" 　，,、：:。；;")
        seg = re.sub(r"^(则是|便是|也是|是|位于|地处|坐落于|坐落|建于|始建于|"
                     r"属|为|以|因|可|由|又|有|拥有|被誉为|被称为|素有|距|占地)", "", after)
        seg = re.sub(r"^[：:，,、\s\-—]+", "", seg)
        seg = re.sub(r"[、，,]{2,}", "、", seg).strip("、，, ：:。 ")
        seg = re.sub(r"(展开|阅读全文|更多|广告|点击).*$", "", seg).strip()
        if len(seg) < 4:
            continue
        if re.fullmatch(r".{0,4}(必去|推荐|榜单|清单|行程|景点|去哪|哪里)[：:]?", seg):
            continue
        score = len(seg) - seg.count("、") * 6 - seg.count("推荐") * 4
        if score > best_score:
            best, best_score = seg, score
    if best:
        if len(best) > 42:
            best = best[:42] + "…"
        return best + (f"（{cnt} 条来源）" if cnt > 1 else "")
    return (f"{cnt} 条来源提到，但没有介绍句——不编"
            if cnt > 1 else "仅单条来源提到，未取到介绍——不编")


_PLAN_Q = re.compile(r"(景点|好玩|必去|好去处|去处|地方|游玩|去哪玩|玩什么|周末去哪|"
                     r"行程|安排|规划|路线|"
                     r"[0-9一二两三四五六七八九十]+\s*[天日])")


def plan_gap(q, subject=None):
    """规划/推荐问但证据里没有可用候选：给结构化缺口，不拿因果作文顶替。"""
    place = _plan_place(q, subject)
    days = _days_of(q)
    lines = [f"【去哪】这轮没从来源里抽到{('「' + place + '」') if place else ''}的具体地点"
             "（来源里没有可用条目，不编）。"]
    lines.append("【怎么安排】" + (f"没有候选地点，{days} 天排不了；先把地点定下来再分天。"
                                   if days else "没有候选地点，先定地点，再按天数分。"))
    lines.append("【为什么推荐】没有候选就没有推荐理由——不编。")
    lines.append("【缺口】需要 2-3 个带名字的地点，且来源里要提到"
                 + (f"「{place}」" if place else "该地点") + "；换个更具体的问法或来源再试。")
    return "\n".join(lines)


def answer_plan(q, corpus, subject=None, use_wiki=True):
    """推荐/规划问：去哪（清单）＋ 怎么安排（分天）＋ 为什么推荐（逐条理由）＋ 缺口。
    全局结构，不按城市/品类写死；证据不够就如实缺，不编票价/时长。"""
    if not _PLAN_Q.search(q or ""):
        return None
    # 规划/推荐：有地名锚时优先用百科正文的景点句（搜索摘要常被截断/混入无关段落）
    try:
        if not use_wiki:
            raise RuntimeError("skip")
        import intent as _ITp
        _pl0 = _ITp._geo_anchor(q)
        if _pl0:
            import autolearn as _ALp
            _wl = _ALp.wiki_lines(_pl0)[:60]
            if _wl:
                corpus = list(_wl) + list(corpus or [])
    except Exception:
        pass
    info = _extract_items(corpus, q, subject)
    if len(info) < 3 and use_wiki:
        # 候选不够：用地名锚取百科正文的景点句再抽一次（搜索摘要常被截断）
        try:
            import intent as _ITw
            import autolearn as _ALw
            _pl = _ITw._geo_anchor(q)
            if _pl:
                _extra = _ALw.wiki_lines(_pl)[:60]
                if _extra:
                    info = _extract_items(list(corpus or []) + _extra, q, subject or _pl)
                    if not corpus:
                        corpus = _extra
        except Exception:
            pass
    if len(info) < 3:
        return None
    place = _plan_place(q, subject)
    days = _days_of(q)
    names = [x for x, _c, _e in info]

    lines = []
    lines.append(f"【去哪】{place + '：' if place else ''}" + "、".join(names[:8])
                 + f"（共 {len(names)} 个候选，均有来源提到）")

    if days:
        base, rem = divmod(len(names), days)
        idx = 0
        lines.append(f"\n【怎么安排（{days} 天）】")
        for d in range(days):
            take = base + (1 if d < rem else 0)
            chunk = names[idx:idx + take]
            idx += take
            lines.append(f"第 {d + 1} 天：" + ("、".join(chunk) if chunk
                                              else "机动/休息（候选不够分天，不硬凑）"))
        lines.append("说明：按来源顺序分天；距离、开放时间、门票未取到，不做路线优化，不编。")
    else:
        lines.append("\n【怎么安排】没说几天，先给顺序：" + " → ".join(names[:6])
                     + "；告诉我天数我再分天。")

    lines.append("\n【为什么推荐】")
    for x, c, e in info[:8]:
        lines.append(f"· {x}：{_reason_of(x, c, e, names)}")

    lines.append("\n【缺口】门票/开放时间/交通时长本轮未取到；要做路线优化需要这些数据。")
    return "\n".join(lines)


def answer_inferred(q, corpus, subject=None, goal=None, pair=None):
    """证据不齐时的「推演答案」：不硬给数字，但把能推的结论推出来。
    允许：单边数值 + 方向性判断；邻近年份值 + 年份标注；候选清单；成因归并。
    禁止：凭空造数字、把单边数据当两方对比。"""
    corpus = [clean(x) for x in (corpus or []) if clean(x)]
    if not corpus:
        return None
    # 1) 对比：只有单边数值 → 给单边 + 方向性材料（若有）
    if pair:
        A, B, metric = pair
        one = answer_number(q, corpus, subject=A) or answer_number(q, corpus, subject=B)
        if one:
            other = B if A in one else A
            direction = None
            for ln in corpus:
                t = clean(ln)
                if other in t and re.search(r"(超过|低于|高于|持平|反超|领先)", t):
                    direction = t[:60]
                    break
            tail = (f"另一侧（{other}）这轮没取到同口径数值"
                    + (f"；材料里的方向性说法：{direction}" if direction else "")
                    + "。按现有数据只能确认单边量级，差值等取到同口径数据再算。")
            return one + tail
        # 没有数值：把两方的定性材料归并成可核结论
        pts = []
        for ln in corpus:
            t = clean(ln)
            if (A in t or B in t) and 8 <= len(t) <= 90:
                pts.append(t)
            if len(pts) >= 3:
                break
        if pts:
            return f"「{A}」和「{B}」的直接对比数字没取到，但材料里能对上的是：\n" + "\n".join(
                f"{i}) {x}" for i, x in enumerate(pts, 1))
        return None
    # 2) 先按问法选推演方式：清单/因果/步骤，不拿「门店数/销量」当推荐答案
    if re.search(r"(哪家|哪些|推荐|排行|榜|清单|有哪些|有什么|好玩|好去处|"
                 r"必去|玩什么|吃什么|逛什么)", q or ""):
        a = answer_plan(q, corpus, subject) or answer_list(q, corpus, subject)
        if a:
            return a
    if re.search(r"(为什么|为何|怎么形成|怎么来的|成因|起源|由来|原因)", q or ""):
        # 因果问只走因果推演：抽不出成因就交给上层框架，不许落成「几步」
        return answer_causal(q, corpus, subject)
    if re.search(r"(怎么|如何|怎样|步骤|入门)", q or ""):
        a = answer_steps(q, corpus, subject)
        if a:
            return a
    # 定义问只走定义推演，不拿「10 分钟」这类数字充定义
    if re.search(r"(什么是|是什么|什么叫|指的是|定义|含义)", q or ""):
        return answer_definition(q, corpus, subject)
    # 3) 数值问：仅在明确问数量时做；预测/方法/推荐/定义一律不做伪数值
    if not re.search(r"(是多少|有多少|多少|几|人均|多少钱|多少人)", q or ""):
        return None
    if re.search(r"(会怎么|会怎样|怎么走|趋势|预测|会如何|怎么办|怎么学|如何学|"
                 r"哪家|哪些|推荐|排行|榜)", q or ""):
        return None
    years = _YEAR.findall(q or "")
    facts = []
    for ln in corpus:
        facts += _number_facts(ln, _metric_words(q, subject), None)
    _cls0 = _expected_unit(q)
    if _cls0 and facts:
        facts = [f for f in facts if _unit_in(f["unit"], _cls0)]
    if facts:
        facts.sort(key=lambda f: 0 if (years and f.get("year") == years[0]) else 1)
        f = facts[0]
        _y = (f.get("year") + " 年") if f.get("year") else "现有材料"
        if years and f.get("year") and f["year"] != years[0]:
            # 年份口径：不把别的年份的值当答案（可以告知取到了什么，但不冒充）
            return (f"你要的 {years[0]} 年数据这轮没取到；只取到 {f['year']} 年的值"
                    f"（{_fmt_value(f['value'], f['unit'])}），不拿它当 {years[0]} 年的答案。")
        note = ""
        _mw = _metric_words(q, subject)
        _label = (subject if subject and any(
            m in subject for m in _mw) else (_mw[0] if _mw else "该指标"))
        _label = re.sub(r"^[的了年\s]+", "", _label)
        _u = f["unit"]
        if _expected_unit(q) == "money" and _u in ("万亿", "亿", "万"):
            _u += "元"
        return f"{_y}{_label}约 {_fmt_value(f['value'], _u)}{note}。"
    # 3) 成因/步骤/清单：复用已有抽取器
    for fn in (answer_plan, answer_causal, answer_steps, answer_list, answer_definition):
        a = fn(q, corpus, subject)
        if a:
            return a
    return None


def _validate(q, ans):
    """答案口径校验：年份、单位、时间问必须对得上；对不上就不把答案交出去。"""
    if not ans:
        return False
    if re.search(r"(什么时候|哪一年|哪年|何时)", q or ""):
        if not re.search(r"(?:19|20)\d{2}|\d{1,2}月|\d{1,2}日", ans):
            return False
    years = _YEAR.findall(q or "")
    if years and not any(y in ans for y in years):
        if "你要的是" not in ans:
            return False
    cls = _expected_unit(q)
    if cls and not any(u in ans for u in _UNIT_CLASS[cls]):
        return False
    return True


def answer(q, corpus, subject=None, goal=None, pair=None):
    """总入口：按问句类型选推演方式；抽不出事实/口径不符 → None。"""
    _u = answer_unit(q)
    if _u:
        return _u
    corpus = [clean(x) for x in (corpus or []) if clean(x)]
    if not corpus:
        return None
    _out = _answer_inner(q, corpus, subject, goal, pair)
    if _out and not _validate(q, _out):
        return None
    return _out


_SUP_NEED = {
    "最近": "距离", "最远": "距离", "最便宜": "价格", "最贵": "价格",
    "最好": "评价", "最大": "面积", "最小": "面积", "最快": "时间", "最慢": "时间",
}


def _superlative_gap(q, corpus):
    """清单里选「最近/最便宜/最好」：没有每项指标就不排，直接说缺什么。"""
    m = re.search(r"(?:哪个|哪家|哪座|哪款|哪一位)[^，。？?]{0,12}?"
                  r"(最近|最远|最便宜|最贵|最好|最大|最小|最快|最慢)", q or "")
    if not m:
        return None
    key = m.group(1)
    need = _SUP_NEED.get(key, key)
    if any(key in ln or need in ln for ln in corpus):
        return None
    return (f"这轮证据里没有排「{key}」需要的{need}数据（每个候选的{need}），"
            f"不能替你排；补上每项的{need}后再比。")


def _answer_inner(q, corpus, subject=None, goal=None, pair=None):
    _sg = _superlative_gap(q, corpus)
    if _sg:
        return _sg
    if pair:
        # 优劣/选择问（好/适合/值得）→ 按维度取舍；数值指标 → 数值对比；
        # 两方不齐都不许拿单边证据硬判。
        _a = answer_choice(q, corpus, pair)
        if _a:
            return _a
        return answer_compare(q, corpus, pair)
    _ask_num = re.search(r"(是多少|有多少|为多少|达到多少|共多少|差多少|人均多少|多少钱|多少人)",
                         q or "")
    _ask_pred = re.search(r"(会怎么|会怎样|怎么走|趋势|预测|会如何|怎么办|怎么学|如何学)", q or "")
    # 裸指标 + 年份（2024年中国GDP）也是数值问：goal 已判为 query_fact
    _is_fact = False
    try:
        import goal_taxonomy as _GT
        _is_fact = _GT.is_fact(goal)
    except Exception:
        _is_fact = goal in ("query_fact", "事实查询")
    if (_ask_num or _is_fact) and not _ask_pred:
        a = answer_number(q, corpus, subject, goal)
        if a:
            return a
    if re.search(r"(原理|机制|构造|组成|流程|制造|怎么工作|如何工作|工作过程)", q or ""):
        a = answer_mechanism(q, corpus, subject)
        if a:
            return a
    if re.search(r"(最佳|最适合|什么时候去|几月|季节)", q or ""):
        a = answer_season(q, corpus, subject)
        if a:
            return a
    if re.search(r"(什么时候|哪一年|哪年|何时|几时)", q or ""):
        a = answer_time(q, corpus, subject)
        if a:
            return a
    if re.search(r"(什么是|什么叫|是什么(?!时候)|指的是)", q or ""):
        a = answer_definition(q, corpus, subject)
        if a:
            return a
    # 推荐/规划问优先于因果： 「推荐几个…说说为什么」里的为什么是求理由，
    # 不是问成因；先出「去哪/怎么安排/为什么推荐」，别被因果腿劫持。
    if _PLAN_Q.search(q or ""):
        a = answer_plan(q, corpus, subject)
        if a:
            return a
        # 规划问不落因果/通用模板：没候选就报结构化缺口
        return plan_gap(q, subject)
    _rec_q = re.search(r"(哪家|哪些|推荐|排行|榜|清单|有哪些|有什么|好玩|好去处|"
                       r"必去|去处|地方|景点|行程|安排|规划|路线|几天|"
                       r"[0-9一二两三四五六七八九十]+\s*[天日])", q or "")
    if _rec_q:
        a = answer_list(q, corpus, subject)
        if a:
            return a
    _causal_q = re.search(r"(为什么|为何|怎么形成|怎么来的|成因|起源|由来|原因)", q or "")
    if _causal_q:
        a = answer_causal(q, corpus, subject)
        if a:
            return a
    if re.search(r"(怎么|如何|怎样|步骤|入门)", q or "") and not _causal_q:
        a = answer_steps(q, corpus, subject)
        if a:
            return a
    if re.search(r"(哪家|哪些|推荐|排行|榜|清单|有哪些|有什么|好玩|好去处|"
                 r"必去|玩什么|吃什么|逛什么)", q or ""):
        a = answer_list(q, corpus, subject)
        if a:
            return a
    a = answer_classification(q, corpus, subject)
    if a:
        return a
    return None


if __name__ == "__main__":
    print("== 证据推演层：八题（判据考前冻结；不贴资料，只出推演答案） ==")
    ok = []
    # ① 数值：2024 出生人口（证据含错别字「出生人」也要能对上）
    c1 = ["中国历年新生人口数（1949-2024）",
          "2024年，中国出生人954万人，比2023年多52万人。",
          "2024年，中国死亡人口1093万人，比2023年少17万人。"]
    a1 = answer("2024年中国出生人口是多少？", c1, subject="中国出生人口")
    ok.append(a1 == "2024 年中国出生人口约 954万人（比 2023 年多 52万人）。")
    print(f"【第1题】数值 → {a1}")

    # ② 数值：年份不匹配的证据不能拿来答
    a2 = answer("2024年中国出生人口是多少？", ["2025年出生人口792万人。"], subject="出生人口")
    ok.append(a2 is None)
    print(f"【第2题】年份不符 → {a2}（应为 None）")

    # ③ 对比：两方都有 → 算差与比例
    c3 = ["中国2024年人口14.08亿。", "印度2024年人口14.29亿。"]
    a3 = answer("中国和印度2024年人口差多少？", c3, pair=("中国", "印度", "人口"))
    ok.append(a3 and "14.08亿" in a3 and "14.29亿" in a3 and "多 0.21亿" in a3)
    print(f"【第3题】对比 → {a3}")

    # ④ 对比：只有单边 → 不编
    a4 = answer("中国和印度2024年人口差多少？", ["印度2024年人口14.29亿。"], pair=("中国", "印度", "人口"))
    ok.append(a4 is None)
    print(f"【第4题】单边对比 → {a4}（应为 None）")

    # ⑤ 定义：改写成自己的句式
    a5 = answer("什么是区块链？", ["区块链是一种分布式账本技术，按时间顺序记录交易。"], subject="区块链")
    ok.append(a5 and a5.startswith("区块链指的是") and "分布式账本" in a5)
    print(f"【第5题】定义 → {a5}")

    # ⑥ 步骤：抽步骤编号，不原样堆句子
    c6 = ["首先，安装 Python 并配置环境。", "然后，跟着教程写小练习。",
          "最后，做一个完整项目并复盘。", "Python 是一门语言。"]
    a6 = answer("怎么学 Python？", c6, subject="Python")
    ok.append(a6 and "1)" in a6 and "3)" in a6 and "Python 是一门语言" not in a6)
    print(f"【第6题】步骤 → {a6}")

    # ⑦ 列表：只出短清单，不贴长句
    c7 = ["入选榜单的有：海底捞、呷哺呷哺、小龙坎、巴奴毛肚火锅、珮姐重庆火锅等。",
          "品牌指数 93.4，创始于 1994 年。"]
    a7 = answer("成都哪家火锅店好？", c7, subject="成都火锅")
    ok.append(a7 and "海底捞" in a7 and "品牌指数" not in a7)
    print(f"【第7题】清单 → {a7}")

    # ⑧ 没关系证据 → None（上层走缺口，不贴资料）
    a8 = answer("2024年中国出生人口是多少？", ["今天天气不错，适合散步。"], subject="出生人口")
    ok.append(a8 is None)
    print(f"【第8题】无事实 → {a8}（应为 None）")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
