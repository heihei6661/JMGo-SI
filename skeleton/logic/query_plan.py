# -*- coding: utf-8 -*-
"""检索式规划：把用户问句还原成搜索引擎真正能吃的 1~2 个词。

旧版的联网质量来自「模型自己写关键词」（成都有什么好玩的地方 → 成都 旅游景点），
这里用符号规则复刻同一件事——不枚举题型，只做四类切分：
  ① 年份 → 独立检索词（统计题必须带年份，否则会拿 2025 年的值答 2024）；
  ② 地点/国家 → 实体；
  ③ 领域短语（好玩/好吃/景点/公园/酒店…）→ 领域词；
  ④ 统计指标（GDP/人口/房价/出生人口…）/谓词（测/建/发射…）→ 指标、谓词。

组合成最多 2 个词的检索式：Bing RSS 与多数国产引擎对 3 词以上会退化成
「只搜第一个词」（实测 上海免费公园 → 只回上海百科；上海 公园 → 命中免费公园榜）。
"""
import re

_META = re.compile(
    r"(什么是|什么叫|有什么|有哪些|是什么|什么时候|什么|怎么|如何|为什么|为何|"
    r"多少|多大|多久|多远|哪些|哪个|哪里|哪儿|请问|帮我|给我|告诉我|介绍|"
    r"推荐|排行榜|排行|排名|榜单|名单|攻略|好玩|值得|必去|附近|吗|呢|吧|啊|呀|的|了|"
    r"地方|去处|行程|安排|规划|路线|几天|[0-9一二两三四五六七八九十]+\s*[天日]|说说|为什么|原因)")

_YEAR = re.compile(r"((?:19|20)\d{2})\s*(?:年|年度)?")

_LATIN = re.compile(r"([A-Za-z][A-Za-z0-9+#.]{1,12})")

_LOCS = (
    "中国", "美国", "日本", "英国", "法国", "德国", "俄罗斯", "印度", "韩国",
    "巴西", "澳大利亚", "加拿大", "意大利", "西班牙", "越南", "泰国",
    "上海", "北京", "广州", "深圳", "成都", "杭州", "南京", "武汉", "西安",
    "重庆", "苏州", "天津", "泉州", "厦门", "青岛", "长沙", "郑州", "合肥",
    "济南", "福州", "昆明", "贵阳", "南宁", "海口", "三亚", "大连", "沈阳",
    "哈尔滨", "长春", "石家庄", "太原", "兰州", "西宁", "银川", "乌鲁木齐",
    "拉萨", "呼和浩特", "宁波", "无锡", "佛山", "东莞", "珠海", "常州",
    "珠三角", "长三角", "粤港澳", "成渝",
)

# 领域：问句里的口语诉求 → 引擎认识的领域词（不是题型表，是检索词归一）
_DOMAINS = (
    (r"好玩|游玩|旅游|旅行|景点|玩|逛|打卡|溜达|转转|周末去哪|值得去|去处|行程|路线", "旅游景点"),
    (r"好吃|美食|小吃|吃什么|馆子|餐厅", "美食"),
    (r"公园|绿地|踏青|露营", "公园"),
    (r"博物馆|展览|美术馆|科技馆", "博物馆"),
    (r"购物|商场|逛街|买什么|买东西|免税", "购物"),
    (r"住宿|酒店|住哪|民宿|宾馆", "酒店"),
    (r"咖啡", "咖啡店"),
    (r"地铁|公交", "交通"),
)

_METRICS = (
    "出生人口", "死亡人口", "人均可支配收入", "人均GDP", "国内生产总值",
    "GDP", "CPI", "PPI", "LPR", "MLF", "失业率", "增长率", "增速", "总量",
    "人口", "面积", "房价", "收入", "产量", "销量", "出口", "进口", "投资",
    "消费", "零售", "游客", "旅客", "粮食", "利率", "汇率", "降水量",
    "降雨量", "气温", "温度", "市值", "营收", "利润", "票房",
)

# 谓词：只收「什么时候/哪年 + 动词」这类时间问会用到的动作词
_PREDS = (
    ("测量", r"测(?:量|高|绘)?"),
    ("建设", r"建(?:设|成|造)?"),
    ("发射", r"发射"),
    ("成立", r"成立"),
    ("发布", r"发布"),
    ("上映", r"上映|首映"),
    ("发行", r"发行"),
    ("出生", r"出生"),
    ("发现", r"发现"),
    ("开通", r"开通"),
    ("登顶", r"登顶|登峰"),
    ("夺冠", r"夺冠"),
)


def _strip_meta(s):
    s = _META.sub("", s or "")
    s = re.sub(r"[？?！!。，,、；;：:（）()【】\[\]\s“”\"'‘’《》]+", "", s)
    s = re.sub(r"^(?:是|有|叫|指|为)", "", s)     # 疑问壳残留的系动词
    return s.strip()


def _locate(q):
    """最长匹配地点（先长后短：珠三角 优先于 珠）。"""
    for loc in sorted(_LOCS, key=len, reverse=True):
        if loc in q:
            return loc
    return ""


def _metric(q):
    for m in _METRICS:
        if m in q:
            return m
    lat = _LATIN.search(q)
    if lat and lat.group(1).upper() in ("GDP", "CPI", "PPI", "LPR", "MLF"):
        return lat.group(1).upper()
    return ""


def _domain(q):
    for pat, word in _DOMAINS:
        if re.search(pat, q):
            return word
    return ""


def _head(q):
    """中心名词（2~4 字）：从去壳后的尾部取，只留引擎能匹配的短词。"""
    cleaned = _strip_meta(q)
    for h in ("出生人口", "人均可支配收入", "免费公园", "公园", "景区", "景点",
              "博物馆", "美术馆", "古镇", "大学", "机场", "高铁", "地铁",
              "医院", "酒店", "美食", "小吃", "电影", "歌曲", "小说", "游戏",
              "手机", "汽车", "火箭", "卫星", "房价", "人口", "面积", "价格",
              "天气", "汇率", "利率", "政策", "标准", "流程", "步骤", "区别",
              "原因", "影响", "原理", "起源", "由来", "历史", "定义", "名单",
              "排名", "GDP", "CPI"):
        if cleaned.endswith(h):
            return h
    return ""


def _pred(q):
    for word, pat in _PREDS:
        if re.search(pat, q):
            return word
    return ""


def plan(q, subject=None):
    """返回按优先级排序的检索式（最多 6 条）。第一条给主检索，其余给变体进化。"""
    q0 = (q or "").strip()
    if not q0:
        return []
    out = []

    def add(*terms):
        v = " ".join(t for t in terms if t).strip()
        if v and len(v) >= 2 and v not in out:
            out.append(v)

    year = _YEAR.search(q0)
    y = year.group(1) if year else ""
    cleaned = _strip_meta(q0)
    loc = _locate(q0)
    metric = _metric(q0)
    domain = _domain(q0)
    head = _head(q0)
    pred = _pred(q0)
    # 谓词前的实体：「珠峰什么时候测的」→ 珠峰（不是「珠峰测」）
    _ent = loc
    if not _ent and pred:
        _pm = re.search(r"测|建|发射|成立|发布|上映|发行|出生|发现|开通|登顶|夺冠", q0)
        if _pm:
            _ent = _strip_meta(q0[:_pm.start()])
    if not _ent and cleaned:
        _ent = cleaned[:2]

    # ① 对比问：「A好还是B好」→「A B」（两个词，两边都能召回）
    _mcmp = re.match(r"^(.{2,12}?)(?:更好|好|强|值得|香|耐用|划算|合适)?"
                     r"(?:还是|或|vs\.?|VS)(.{2,12}?)(?:更好|好|强|值得|香|"
                     r"耐用|划算|合适)?[？?]?$", q0)
    if _mcmp and not re.search(r"先.{0,6}还是", q0):
        add(_mcmp.group(1), _mcmp.group(2))
    # 预算 + 品类 + 侧重：预算3000元，主要拍照，买什么手机 → 「3000元 拍照手机」
    _bm = re.search(r"预算\s*([0-9]+(?:\.[0-9]+)?)\s*元", q0)
    if _bm:
        _cat = next((c for c in ("手机", "电脑", "笔记本", "相机", "平板",
                                 "耳机", "手表", "车") if c in q0), "")
        _focus = next((w for w in ("拍照", "游戏", "续航", "办公", "轻薄",
                                   "剪辑", "音质", "性能", "自拍") if w in q0), "")
        if _cat:
            add(f"{_bm.group(1)}元", (_focus + _cat) or _cat)
    # ① 因果/成因问：中文长句整句检索最准（Bing RSS 对「天为什么是蓝的」
    #    整句能召回知乎/百科的物理解释；拆成「天 蓝」只会回颜色词/图片）。
    _whole = re.sub(r"[？?！!？。，,、；;：:（）()\s“”\"']+", "", q0)
    _why_ask = bool(re.search(r"(说说|说明|解释|讲讲|告诉我|并说).{0,6}(为什么|原因|理由)", q0))
    if re.search(r"为什么|为何", q0) and not _why_ask:
        # 中文因果问的主语要前置：「为什么天是蓝的」→「天为什么是蓝的」
        # （后者 Bing RSS 才召回物理解释；前者只回「为/天」字典页）
        _mwhy = re.match(r"^(?:为什么|为何)(.+)$", _whole)
        if _mwhy and subject:
            _rest = _mwhy.group(1)
            if _rest.startswith(subject):
                add(f"{subject}为什么{_rest[len(subject):]}")
            else:
                add(f"{subject}为什么{_rest}")
    if re.search(r"为什么|为何|成因|起源|由来|怎么形成|怎么来的", q0) and not _why_ask:
        add(_whole)
    # ② 统计题：年份 + 指标最优先（2024年中国GDP → 「2024年 GDP」）
    if y and metric:
        add(f"{y}年", metric)
        add(loc, metric)
    # ② 列举/推荐：地点 + 领域（成都 旅游景点）
    if loc and domain:
        add(loc, domain)
    if loc and head:
        add(loc, head)
    if domain and not loc:
        add(domain)
    # ③ 时间问 + 谓词：实体 + 谓词（珠峰什么时候测的 → 「珠峰 测量」）
    if pred:
        add(_ent or _strip_meta(subject or ""), pred)
    # ③' 原理/机制/起源：实体 + 中心词（火箭的制造原理 → 「火箭 原理」）
    if head and _ent and not (loc and head == domain):
        add(_ent, head)
    # ④ 主语兜底：去壳整句 / 传入主体
    add(_strip_meta(q0))
    add(_strip_meta(subject or ""))
    add(q0)
    return out[:6]


def bad(query, original):
    """检索词是否明显跑偏：带问句壳、丢指标、丢拉丁词、丢年份。"""
    if not query:
        return True
    if re.search(r"(有什么|有哪些|是什么|怎么|如何|为什么|为何)", query):
        return True
    if _LATIN.search(original or "") and not _LATIN.search(query):
        return True
    if _metric(original or "") and not _metric(query):
        return True
    if _YEAR.search(original or "") and not _YEAR.search(query):
        return True
    return False


if __name__ == "__main__":
    cases = [
        ("成都有什么好玩的地方", ["成都 旅游景点"]),
        ("上海有哪些免费公园", ["上海 公园"]),
        ("2024年中国GDP", ["2024年 GDP", "中国 GDP"]),
        ("珠峰什么时候测的", ["珠峰 测量"]),
        ("泉州提线木偶戏起源", ["泉州 起源"]),
        ("北京有哪些博物馆", ["北京 博物馆"]),
        ("杭州有什么好吃的小吃", ["杭州 美食"]),
        ("2024年中国出生人口是多少", ["2024年 出生人口"]),
        ("火箭的制造原理", ["火箭 原理"]),
    ]
    ok = 0
    for q, want in cases:
        got = plan(q)
        hit = any(w in got for w in want)
        ok += hit
        print(("PASS" if hit else "FAIL"), q, "→", got[:3])
    print(f"\n== 判定汇总：{ok}/{len(cases)} ==")
    print(f"PASS {ok}/{len(cases)}" if ok == len(cases) else "FAIL")
