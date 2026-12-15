"""
intent.py —— 前置意图识别模块（纯本地，不联网）。

四步（规格明示）：
  ① 采集输入信号：文本信号（句型/疑问词/动作词/长度）+ 附件信号（has_file）
  ② 抽取动作谓词、目标实体：semantic 词表 + svo 主谓宾 + 修词兜底
     （emerge 的 role/concepts 是同一机制在合成序列上的形态；文本侧器官是词表/句法）
  ③ 符号推演生成 Intent 对象：kind / action / entities / sub_goals /
     search_permit / hard_constraints / confidence（全精确有理数）
  ④ 元认知校验：多动作词同句同强 → 歧义降信、保守修正 kind

think_loop 强制遵守 Intent 全部约束：
  · search_permit=False → 任何联网点直接跳过（本地推演够答就不发检索证）；
  · 本地推演撞大量 GAP → think_loop 二次裁定才升级发证（判断题永不发证）；
  · sub_goals → 沾边事实按子目标相关度排（salience）；
  · hard_constraints → 账面优先/口径闸/不编/来源登记。
"""
import re
from fractions import Fraction

# 动作谓词 + 疑问词（正则家族，全局覆盖结构——不是逐词打地鼠）
# 多语种疑问词（封闭类）：英文/西/法/德/俄/日/韩等主要疑问词，意图识别不再只认中文
_WH_RE = re.compile(r"哪[家款间位些座个种一位]|哪些|哪个|哪一年|哪年|哪一天|哪里|何地|"
                    r"为什么|怎么办|怎么样|怎样|"
                    r"多少|什么|谁|怎么|如何|是不是|有没有|几时|何时|哪天|多久|几|何处|"
                    r"why|por qué|pourquoi|warum|почему|なぜ|どうして|왜|perché|neden|tại sao|mengapa|"
                    r"what|qué|quoi|was|что|何|무엇|o que|"
                    r"how|cómo|comment|wie|как|どう|어떻게|como|"
                    r"where|when|who|dónde|cuándo|quién|où|quand|qui|wo|wann|wer|где|когда|кто|どこ|いつ")
_ACTION_RE = (
    ("画", re.compile(r"画|生成(?:一?张)?图?|生图|出一张|来一张")),
    ("分析", re.compile(r"分析|看下|看看|解读|总结|帮我读")),
    ("查", re.compile(r"查|搜|检索")),
    ("教", re.compile(r"教你|记住|登记|我教你")),
)
_GREET = ("你好", "您好", "hello", "hi", "嗨", "在吗", "早上好", "中午好",
          "晚上好", "晚安", "再见", "拜拜", "谢谢")


def _is_greet(s):
    """寒暄判定：容忍语气词/标点/「呀啊哈」，但只认短句（≤8 字）。"""
    t = re.sub(r"[！!。？?~～，,、\s]", "", str(s or "").lower())
    for _w in ("小元", "小圆", "小源", "小原", "小猿", "晓元", "小机器人", "机器人"):
        if t.startswith(_w) and len(t) > len(_w):
            t = t[len(_w):]
            break
    for p in ("呀", "啊", "哈", "哟", "呦", "哇", "嘛", "啦"):
        if t.endswith(p) and len(t) > 1:
            t = t[:-1]
    if not t or len(t) > 8:
        return False
    return t in _GREET or any(len(g) >= 2 and t.startswith(g) for g in _GREET)
# 实时分两类：温度/汇率词永远实时；天气现象词要带地名锚才实时（为什么下雨=科学题不是天气题）
_REALTIME_TEMP = ("多少度", "气温", "温度", "汇率", "兑换", "美元", "人民币",
                  "欧元", "日元", "英镑", "港币")
_REALTIME_WEATHER = ("下雨", "降水", "天气", "降温", "升温", "气温", "温度",
                     "冷空气", "变冷", "变热", "多少度")
# 定义问句优先：「什么是温度」是知识题，不是实时天气题
_DEF_ASK = re.compile(r"^(什么是|啥是|什么叫|啥叫|定义|解释一下|请解释|含义|什么意思)")
# WH 开放疑问词：命中 → 开放题（不是判断题！）——判断题只留是非问（吗/呢）


# 硬约束（think_loop 强制遵守，不可协商）
HARD_CONSTRAINTS = ("账面优先", "口径闸", "不编", "来源登记")

# ---- 句法层依赖：显式按文件加载 ----
# 进程里可能存在同名模块（emerge/structure.py）；`import structure` 会随 sys.path
# 顺序拿到错的那个，导致 subject_of 静默失败（实测：_prev_topic 丢失、省略还原失效）。
import importlib.util as _ilu
import os as _os

_ST_SPEC = _ilu.spec_from_file_location(
    "_intent_structure",
    _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "structure.py"))
_ST = _ilu.module_from_spec(_ST_SPEC)
_ST_SPEC.loader.exec_module(_ST)

# ---- 会话上下文（进程内，多轮绑定锚）----
# 防污染：上下文按「会话 id」分桶（同一进程多标签/多用户不串台），
# 用线程局部记录本请求的会话 id（ThreadingHTTPServer 每请求一线程）。
import threading as _threading

_CTX_TL = _threading.local()
_CTX_ALL = {}                      # sid -> ctx（插入序即 LRU）
_CTX_CAP = 200                     # 最多保留 200 个会话锚，超出淘汰最老


def _new_ctx():
    return {"kind": None, "action": None, "entities": [], "permit": False, "slots": {}}


def use_session(sid):
    """把本请求绑到某会话（网页端传 session；未传 → default）。"""
    sid = (str(sid or "").strip() or "default")[:64]
    _CTX_TL.sid = sid
    _ctx()


def _ctx():
    """当前会话的上下文（LRU 触碰 + 容量淘汰）。"""
    sid = getattr(_CTX_TL, "sid", None) or "default"
    ctx = _CTX_ALL.pop(sid, None)
    if ctx is None:
        ctx = _new_ctx()
        if len(_CTX_ALL) >= _CTX_CAP:
            _CTX_ALL.pop(next(iter(_CTX_ALL)), None)   # 淘汰最老
    _CTX_ALL[sid] = ctx
    return ctx


_CONT_START = ("那", "再", "还有", "然后", "接着", "另外", "也")
_CONT_WHOLE = ("它", "他", "她", "这个", "那个", "再来一个", "再画一个", "再说一个",
               "继续", "还有一种")


def _is_continuation(q, intent):
    """延续句判据：呢尾短句 / 那·再·还有 开头 / 代词或光秃实体 / 再来一个 /
    实体重现（句中含上一轮的主体实体——「我要的是成都的」重提上轮的「成都」=
    对上轮回答的追问/纠正，不是全新问题）。
    寒暄永不延续（「你好」是新话头，不绑上一轮）。"""
    s = q.strip().strip("！!。？?~ ～，,、")
    ctx = _ctx()
    if not ctx.get("kind") or ctx["kind"] == "寒暄":
        return False                          # 无锚或上轮是寒暄 → 不延续
    if _is_greet(s):
        return False
    if s in _CONT_WHOLE:
        return True
    if s.endswith("呢") and len(s) <= 12:
        return True
    if any(s.startswith(p) for p in _CONT_START) and len(s) <= 15 \
            and (intent["action"] is None
                 or re.search(r"(多久|多少|怎么|怎样|如何|什么|哪|吗|呢)", s)):
        return True
    # 同域天气延续：「成都天气怎么样」→「最近降温吗？」本句只问天气现象、
    # 没点城市，但意图就是上一轮那个城市——不绑就会掉进「判断题+学科库」。
    if (ctx.get("kind") == "实时"
            and any(w in s for w in _REALTIME_WEATHER)
            and not re.search(r"为什么|为何|原因|原理", s)):
        return True
    # 谓词追问：「那要多久」「人均多少」「每天两小时呢」——短句、带疑问谓词、
    # 上轮有主题 → 延续（后续由 resolve_ellipsis 拼成「主题+谓词」完整问句）。
    if (ctx.get("slots", {}).get("_prev_topic") and len(s) <= 12
            and re.search(r"(多久|多长时间|多少|人均|怎么去|在哪|几点|多远|小时)", s)):
        return True
    # 有槽位帧时的短追问（每周两次够吗 / 什么时候测的 / 两者区别）
    try:
        import followup as _FU
        if ctx.get("slots", {}).get("_frame") and _FU.looks_followup(s):
            return True
    except Exception:
        pass
    # 补城市：只在上轮明确「待补城市」时，且本句就是一个裸地名（「成都」「成都呢」），
    # 「成都好玩吗」这种完整问题不绑——避免把旅游问套成天气。
    if (ctx.get("kind") == "实时" and ctx.get("slots", {}).get("待城市")
            and _geo_anchor(s)
            and re.fullmatch(r"[\u4e00-\u9fff]{2,4}(?:的|呢)?", s)):
        return True
    # 纠正/澄清式延续：「我说的成都」「我说的是上海」——重述上一轮的槽位
    if re.match(r"^(?:我说的|我说的是|我指的是|我问的是|是|就是)", s):
        return True
    if intent["action"] is None and len(s) <= 4 and not intent["entities"]:
        return True                           # 光秃实体（上海）→ 延续换槽
    # 实体重现：上一轮实体（≥2字）在本句重现 → 延续（纠正/追问上一轮）
    prev_ents = [e for e in (ctx.get("entities") or []) if isinstance(e, str) and len(e) >= 2]
    if prev_ents and any(e in s for e in prev_ents):
        return True
    return False


def bind(q, intent):
    """多轮绑定：延续句继承上一轮 kind/action/permit（对话延续性）；
    有强信号（动作词/完整句型）→ 不绑定，另起新意图。
    公理（多轮绑定的边界）：实时问（天气/汇率/温度）以「本句新检测」为准，
    绝不被上轮 kind 覆盖——实时特征是本句的（ Civ 明天/天气词在本句），
    上轮往往是不同话题（「成都和重庆…」后问天气），沿用会丢实时通道。"""
    if intent.get("kind") == "实时":
        return intent
    ctx = _ctx()
    if _is_continuation(q, intent) and ctx.get("kind"):
        # 上轮不是实时，但本句问天气且有城市线索（上轮地名/城市槽）→ 走实时
        _geo_ctx = ctx.get("slots", {}).get("城市") or ctx.get("slots", {}).get("_prev_geo")
        if (ctx.get("kind") != "实时" and _geo_ctx
                and any(w in (q or "") for w in _REALTIME_WEATHER)
                and not re.search(r"为什么|为何|原因|原理", q or "")):
            it = dict(intent)
            it["kind"] = "实时"
            it["search_permit"] = True
            it["continued"] = True
            it["entities"] = [_geo_ctx]
            return it
        # 跨域防污染：上轮是实时天气时，只有「本句带天气词」或「本句就是个裸地名/
        # 澄清地名」（那上海呢 / 成都 / 我说的成都）才继承；带地名的完整问题
        # （「成都好玩吗」）一律按本句自己的意图走，绝不套天气。
        if ctx.get("kind") == "实时" and intent.get("kind") != "实时":
            _s2 = (q or "").strip().strip("？?。！! ")
            _bare_geo = bool(re.fullmatch(
                r"(?:那|再|我说的|我说的是)?[\u4e00-\u9fff]{2,4}(?:呢|的)?", _s2)
                and _geo_anchor(_s2))
            if not (any(w in _s2 for w in _REALTIME_WEATHER) or _bare_geo):
                return intent
        it = dict(intent)
        it["kind"] = ctx["kind"]
        it["action"] = ctx.get("action")
        it["search_permit"] = ctx.get("permit", False)
        # 本句实体若是单字碎渣（「降温」→「温」）或句首承接壳（「那要」），
        # 别拿它顶掉上一轮的实体
        _own = [e for e in (intent.get("entities") or []) if isinstance(e, str) and len(e) >= 2]
        if (q or "").strip().startswith(tuple(_CONT_START)):
            _own = [e for e in _own if not e.startswith(("那", "这", "它", "其"))]
        _ne = list(_own)
        it["entities"] = _ne or ctx.get("entities", []) or intent.get("entities", [])
        it["sub_goals"] = it["entities"][:3]
        it["continued"] = True
        # 省略句承接主体（「那要多久」→ 上轮的「数据分析」）：
        # 只有本句自己没实体时才补，避免把上一轮主题盖到新话题上。
        if not _own and not it.get("subject_hint"):
            _pe = [e for e in it["entities"] if isinstance(e, str) and len(e) >= 2]
            if _pe:
                it["subject_hint"] = _pe[0]
        return it
    return intent


def _entity_of(s, intent=None):
    """从「那X呢」里取槽位实体：地名优先，其次账内实体，最后句法主体。"""
    _g = _geo_hit(s or "")
    if _g:
        return _g
    for e in ((intent or {}).get("entities") or []):
        if isinstance(e, str) and 2 <= len(e) <= 8:
            return e
    try:
        return _ST.subject_of(s or "")
    except Exception:
        return None


def resolve_ellipsis(q, intent=None):
    """通用省略/换槽还原（所有问句类型通用，不绑天气）：
    上轮问句「苹果是水果吗」+ 本句「那香蕉呢」→「香蕉是水果吗」；
    「成都哪家咖啡店好」+「那重庆呢」→「重庆哪家咖啡店好」；
    「怎么学数据分析」+「那钢琴呢」→「怎么学钢琴」。
    只还原「纯换槽」句（那X呢 / X / 我说的X）；带谓语的完整新问题不还原。
    返回改写句；无法还原 → None。"""
    ctx = _ctx()
    slots = ctx.get("slots") or {}
    # 完整新问题不许被省略还原改写（「上海有哪些免费博物馆」曾被上一轮
    # 「上海有哪些免费公园」拼成病句，检索/答案全串到公园）
    _sx = (q or "").strip()
    # 自我问题不许被上一轮话题改写（「能感知到自己的状态吗」曾被拼成
    # 「现以身陪能感知…」）；「我说的X」这种换槽句不含这些词，仍然放行。
    if re.search(r"你|身份|状态|自己|感受|元认知|情绪|意识", _sx):
        return None
    if re.search(r"(有哪些|有什么|是多少|为什么|怎么|如何)", _sx) and not re.match(
            r"^(那|还有|再|它|他|她|哪个|哪家|哪座|哪款|和|与|跟)", _sx):
        return None
    # 「那北京呢」跟在「哪个离地铁最近」后面时，回到上一轮**清单问**换地点，
    # 而不是把「离地铁最近」这个约束一起搬到北京（那会答非所问）。
    _s0 = (q or "").strip().strip("？?。！! ")
    _mpl = re.fullmatch(r"(?:那|还有|再)?\s*([\u4e00-\u9fff]{2,8}?)(?:呢|的)?", _s0)
    if _mpl and slots.get("_prev_list_q"):
        _tok = _mpl.group(1)
        _new = _geo_hit(_tok)
        _old = slots.get("_prev_geo")
        # 必须整词就是地名（geo 会计 fuzzy 命中，把「每天两小时」截成「小时」）
        if (_new and _new == _tok and 2 <= len(_new) <= 4
                and _old and _old in slots["_prev_list_q"]):
            return slots["_prev_list_q"].replace(_old, _new, 1)
    # 槽位化重建优先（不再做字符串替换）：类型+槽 → 换槽 → 重建完整问句
    try:
        import followup as _FU
        _r = _FU.resolve(q, slots)
        if _r:
            return _r
    except Exception:
        pass
    prev_q = slots.get("_prev_q")
    anchor = slots.get("_prev_anchor")
    if not prev_q or not anchor:
        return None
    s = (q or "").strip().strip("？?。！! ")
    if s in ("再来一个", "再画一个", "再说一个", "继续", "还有一个", "换一个"):
        return None                        # 续作指令（生图/列举）不是槽位换名
    topic = slots.get("_prev_topic")
    # 主题若是上一轮的「时长/数量」追问句，先剥掉旧谓词（否则会拼成
    # 「Python要多久 每天两小时要多久」）
    if topic:
        topic = re.sub(r"(?:要|需要)?(?:多久|多长时间|多少|人均多少|多少钱).*$",
                       "", topic).strip(" 的，。？?")
    # B1 谓词追问：那要多久 → Python要多久；人均多少 → 成都火锅店人均多少
    if topic:
        m2 = re.fullmatch(r"(?:那|还有|再)?\s*((?:人均|要|需要|大概|通常)?"
                          r"(?:多久|多长时间|多少[钱元]?|怎么去|在哪儿?|几点|多远))(?:呢|吗)?", s)
        if m2:
            return f"{topic}{m2.group(1)}"
        # B2 时长约束追问：每天两小时呢 → Python 每天两小时要多久
        m3 = re.fullmatch(r"(?:那|还有)?\s*((?:每天|每周|一天|一周)\s*"
                          r"[0-9一二两三四五六七八九十半]+\s*(?:个)?(?:小时|钟头))(?:呢|的话)?", s)
        if m3:
            return f"{topic} {m3.group(1)}要多久"
    m = re.fullmatch(r"(?:那|还有|再|我说的|我说的是|我指的是)?\s*"
                     r"([\u4e00-\u9fffA-Za-z]{2,8}?)(?:呢|的)?", s)
    if not m:
        return None
    ent = m.group(1)
    # 疑问词/功能词不是槽位实体（「那要多久」不还原）
    if re.search(r"(多久|多少|怎么|什么|哪|吗|呢|如何|为什么|这个|那个)", ent):
        return None
    ent = _geo_hit(ent) or _entity_of(ent, None) or ent
    if not ent or ent == anchor:
        return None
    if anchor not in prev_q:
        return None
    return prev_q.replace(anchor, ent, 1)


def update_ctx(intent, slots=None, q=None):
    """每轮末更新上下文锚（下一轮延续绑定的依据）；slots 深合并。"""
    ctx = _ctx()
    ctx["kind"] = intent.get("kind")
    ctx["action"] = intent.get("action")
    ctx["entities"] = intent.get("entities", [])
    ctx["permit"] = intent.get("search_permit", False)
    if intent.get("kind") != "实时" and not intent.get("continued"):
        ctx["slots"].pop("待城市", None)      # 换话题 → 待补城市标记作废
    if q:
        # 记「上一轮问句 + 槽位锚」：省略句还原用它做框架替换
        ctx["slots"]["_prev_q"] = q
        try:
            _topic = _ST.subject_of(q)
        except Exception:
            _topic = None
        if _topic:
            ctx["slots"]["_prev_topic"] = _topic
        if re.search(r"(有哪些|有什么|推荐|哪家)", q or ""):
            ctx["slots"]["_prev_list_q"] = q
        _geo = _geo_anchor(q) or None
        if _geo:
            ctx["slots"]["_prev_geo"] = _geo
        try:
            import followup as _FU
            _fr = _FU.frame(q)
            if _fr:
                ctx["slots"]["_frame"] = _fr
                if _fr.get("type") == "def":
                    _ts = ctx["slots"].get("_def_targets") or []
                    _ts = (_ts + [_fr["target"]])[-3:]
                    ctx["slots"]["_def_targets"] = _ts
                if _fr.get("ask") == "什么是" and _fr.get("entity"):
                    _ds = ctx["slots"].get("_def_targets") or []
                    ctx["slots"]["_def_targets"] = (_ds + [_fr["entity"]])[-3:]
                _topic = (_fr.get("entity") or _fr.get("subject")
                          or _fr.get("target") or _fr.get("category"))
                if _topic:
                    _ths = ctx["slots"].get("_topic_hist") or []
                    ctx["slots"]["_topic_hist"] = (_ths + [_topic])[-4:]
        except Exception:
            pass
        if re.search(r"(多久|多长时间|多少天|几个月|几年)", q or ""):
            ctx["slots"]["_prev_ask"] = "duration"
        _ents = [e for e in (intent.get("entities") or [])
                 if isinstance(e, str) and 2 <= len(e) <= 8]
        _anchor = _ents[0] if _ents else None
        if not _anchor:
            try:
                _anchor = _ST.subject_of(q)
            except Exception:
                _anchor = None
        if _anchor:
            ctx["slots"]["_prev_anchor"] = _anchor
    if slots:
        ctx["slots"].update(slots)


def slot(name, default=None):
    return _ctx().get("slots", {}).get(name, default)


def _clean_object(x):
    """动词宾语清洗：疑问词/疑问尾巴都不是宾语。
    什么好玩的地方 → 好玩的地方；出生人口是多少 → 出生人口。"""
    x = (x or "").strip()
    x = re.sub(r"^(?:什么|哪些|哪个|哪里|哪儿|怎么|如何|多少|几)", "", x)
    x = re.sub(r"(?:是多少|有多少|为多少|是什么|是几|多少|几)$", "", x)
    x = re.sub(r"^(?:的|地)", "", x)
    return x.strip(" 的")


def _concepts(q):
    """目标实体：账内词（长词优先，去重复包含）。
    疑问算子/长句碎片不是实体（「为什么」「个适合周末去的杭州景点，说说为什么」）。"""
    import repair as RP
    words = [w for w in RP.VOCAB if w in q]
    words = [w for w in words
             if 2 <= len(w) <= 12
             and not re.search(r"[，。？！、,.?!;；:：]", w)
             and not re.match(r"^(为什么|为何|什么|怎么|如何|哪些|哪个|哪里|多少|谁|何时)", w)]
    return [w for w in words if not any(w in o and w != o for o in words)]


def predicates_of(q):
    """动作谓词：svo 主谓宾读谓词；账外句返回 None。"""
    try:
        import svo
        r, _err = svo.parse_svo(q)
        if r and "p" in r:
            return r["p"]
    except Exception:
        pass
    return None


def _geo_hit(q):
    """现实实体锚：geobase 地名账（80 万级，繁简双形式）优先，grown_ledger 补充。"""
    try:
        import geobase
        h = geobase.hit(q)
        if h:
            return h
    except Exception:
        pass
    try:
        import autolearn as AL
        for r in AL.load_ledger():
            if r.get("cls") == "地名" and r.get("word") and r["word"] in q:
                return r["word"]
    except Exception:
        pass
    return None


def _geo_anchor(q, min_pop=10000):
    """现实实体锚（严版）：地名账命中且人口 ≥1 万——真城市才算现实锚
    （「苹果」是四川小村 pop=0，不算；「成都」2000 万算）。"""
    try:
        import geobase
        t = geobase._load()
        hits = [(w, int(t[w][4] or 0)) for w in t if len(w) >= 2 and w in q]
        if not hits:
            return None
        w, p = max(hits, key=lambda z: z[1])
        return w if p >= min_pop else None
    except Exception:
        return None


# 诉求目标分类（全局框架：疑问算子驱动，优先级固定 = 因果 > 预测 > 操作 > 定义）
# 疑问算子（为什么/什么/怎么/会不会 + 多语种 why/what/how）权重高于名词实体——
# 顺序即优先级：更具体的诉求先判，「为什么」最高，杜绝「为什么是」被「什么是」子串误判。
_GOAL_RULES = (
    ("因果", re.compile(r"为什么|为何|什么原因|因为什么|怎么造成|怎会|怎么回事|"
                       r"怎么形成|如何形成|成因|怎么来的|是怎么来|"
                       r"why|por qué|pourquoi|warum|почему|なぜ|どうして|왜|perché|neden|tại sao|mengapa")),
    ("判断", re.compile(r"是.{1,6}吗|是不是|是否|能.{1,6}吗|可以.{1,6}吗|会.{1,6}吗|可.{1,6}吗|该.{1,6}吗|is it|est-ce")),
    ("定义", re.compile(r"(?<!为)什么是|(?<!为)是什么|什么意思|什么概念|定义为|指的是|"
                       r"what is|qué es|qu'est-ce que|was ist|что такое|とは|무엇|o que é")),
    ("事实查询", re.compile(r"哪里|何处|何地|哪一年|哪年|哪一天|何时|是谁|多少|第几|几时|几岁|生于|出生于|"
                          r"哪个朝代|哪朝|哪个年代|哪个国家|哪里人|"
                          r"when|where|who|dónde|cuándo|quién|où|quand|qui|wo|wann|wer|где|когда|кто|どこ|いつ")),
    ("推荐", re.compile(r"哪[家款间位座个种]+[^，。？]*(?:好|值得|靠谱)|推荐|值得买|"
                        r"好玩|好吃|好去处|值得去|去哪玩|玩什么|吃什么|recommend|best")),
    ("列举", re.compile(r"有哪些|有什么|列举|都有什么|都有哪些|哪些[^\s，。？]{1,6}|知识点|list|which")),
    ("原理", re.compile(r"原理|机制|构造|组成|工作过程|怎么工作|如何工作")),
    ("方法", re.compile(r"怎么办|如何|怎样|怎么(?:做|处理|学|办|写|画|入门|上手)|怎样才能|该怎么|怎么|"
                       r"how|cómo|comment|wie|как|どう|어떻게|como")),
    ("预测", re.compile(r"什么时候|何时|哪天|多久|会不会|能不能|结局|走势|还要|will|could|podrá|va-t-il")),
    ("任务", re.compile(r"帮我|给我|请帮我|做一个|做个|方案|计划|设计|搭建|写一个|写一份|生成一个|画一个|写个|画个|画一份")),
)
# 疑问算子 → 应属意图（全局校验器用：算子与意图不匹配 → 驳回重分类）
_OPERATOR_GOAL = (
    (re.compile(r"为什么|为何|什么原因|因为什么"), "因果"),
    (re.compile(r"会不会|能不能|结局|走势|什么时候|何时|哪天|多久"), "预测"),
    (re.compile(r"帮我|给我|请|做一个|做个|方案|计划|设计|写一个|写一份|生成|画一个"), "任务"),
    (re.compile(r"(?<!为)是什么|(?<!为)什么是|什么意思|指的是"), "定义"),
)


_PAST_ACT_I = re.compile(
    r"测(?:量)?|建(?:成|设)?|成立|出生|发布|发现|逝世|去世|上映|发行|"
    r"发射|开播|创立|发明|签署|完成|结束|开始|开通|登顶|夺冠")
_FUTURE_I = re.compile(r"会|将|要|预计|未来|以后|之后|才能|还要|多久")


_REC_OP = re.compile(r"(推荐|哪[家款间位座个种]+[^，。？]*(?:好|值得|靠谱)|值得去|"
                    r"好玩|好吃|好去处|去哪玩|玩什么|吃什么|有哪些|有什么)")
_WHY_TAIL = re.compile(r"(说说|说明|解释|讲讲|告诉我|并说|再说).{0,6}(为什么|原因|理由)|"
                       r"(为什么|原因|理由)[。！!？?\s]*$")


def goal_of(low):
    # 时间问分流（与 structure.goal_of 同一判据）：已发生的动作 + 什么时候
    # → 事实问，不是预测；预测只留给「会不会/停战/走势」。
    # 「推荐几个…说说为什么」：为什么是求理由，不是问因果——主诉求仍是推荐
    if _REC_OP.search(low) and _WHY_TAIL.search(low):
        return "推荐"
    if re.search(r"什么时候|何时|哪一年|哪年|哪天|几时", low) \
            and _PAST_ACT_I.search(low) and not _FUTURE_I.search(low):
        return "事实查询"
    if re.search(r"(?:19|20)\d{2}", low) and re.search(
            r"gdp|cpi|ppi|人口|面积|收入|房价|出生|死亡|产量|销量|出口|进口|"
            r"投资|消费|增速|增长率|总量|产值|失业率|汇率|利率", low):
        return "事实查询"
    # 顺序问优先于对比问：「先放番茄还是鸡蛋」问的是步骤先后
    if re.search(r"先.{0,6}还是", low):
        return "方法"
    # 优劣/选择对比：「A好还是B好」「A和B哪个更适合」
    if re.search(r"(还是|哪个更|哪款更|谁更|对比|区别|差别)", low) and re.search(
            r"(好|强|值得|香|耐用|划算|适合|靠谱|选)", low):
        return "对比"
    for g, pat in _GOAL_RULES:
        if pat.search(low):
            # 公理C：状态问/方法问分流（句法判据同 structure._refine_status）——
            # how 词收尾（后无谓语动词）→「事实查询」（问现实状态/评价，走模式A/实时）；
            # 「天气怎么样」此前被误判方法问、搜成「明天怎么入门学习」。
            if g == "方法":
                try:
                    if _ST.goal_of(low) == "query_status" and _ST.subject_of(low) is not None:
                        return "事实查询"      # how 词收尾 → 状态问（问现实状态）
                except Exception:
                    pass                       # 账不可用 → 维持原判
            return g
            return g
    return None


def _validate_goal(low, goal):
    """全局意图校验器：识别完成后，按「疑问算子优先级」复核意图类型。
    算子（为什么→因果、会不会→预测、帮我→任务、是什么→定义）与已判 goal
    矛盾 → 以算子意图为准重分类。解决「为什么是蓝色的」被「什么是」子串
    误判成定义这类系统性错误。"""
    if not goal:
        return goal
    # 推荐 + 求理由 的句子不参与「为什么→因果」重分类
    if _REC_OP.search(low) and _WHY_TAIL.search(low):
        return "推荐"
    # 已发生动作 + 时间问 → 事实查询，不被「什么时候→预测」算子覆盖
    if goal == "事实查询" and re.search(
            r"什么时候|何时|哪一年|哪年|哪天|几时", low) \
            and _PAST_ACT_I.search(low) and not _FUTURE_I.search(low):
        return goal
    for pat, want in _OPERATOR_GOAL:
        if pat.search(low):
            # 算子命中 → 意图应属 want；若已判 goal 是「定义」而算子要求因果/预测，
            # 则重分类（疑问算子权重 > 名词实体/子串）
            if goal != want:
                return want
            return goal
    return goal


def _mode_of(kind, goal, q=""):
    """推理模式切换（元公理：禁止全局二元对错，语义判定不依赖品类白名单）。
      模式A【事实核验】：诉求是查询「现实已存在、可查证」的信息（判断/定义/
        事实查询/实时）——答案有真伪，靠证据核验。
      模式B【开放式推演创新】：诉求是创作/设计/规划/方案/权衡——无唯一答案，
        输出多候选可行性。
    判定优先级：优先判事实查询（goal 属 A 类）→ A；不满足才 B。
    goal 兼容两套枚举：intent 中文 / structure 英文。"""
    if kind == "实时":
        return "A"
    # 因果推理（为什么）→ 模式B 推演链路（原因→机制→结论，非词义检索）
    if goal in ("因果", "query_causal"):
        return "B"
    if goal in ("verify_claim", "query_definition", "query_fact",
                "判断", "定义", "事实查询"):
        return "A"
    return "B"


def recognize(q, has_file=False):
    """①→④：文本+附件信号 → Intent 对象（纯本地推演，零联网）。"""
    s = q.strip()
    low = s.lower().strip("！!。？?~ ～，,、")
    # ② 动作谓词（正则家族）+ 目标实体
    action = None
    for act, pat in _ACTION_RE:
        if pat.search(low):
            action = act
            break
    if action is None and _WH_RE.search(low):
        action = "问"
    hitword = None
    entities = _concepts(low)
    # 现实实体锚进 entities（地名账命中）——多轮延续靠它重现识别（「我要的是成都的」）
    _geo = _geo_hit(low)
    if _geo and _geo not in entities:
        entities.insert(0, _geo)
    # ③ 符号推演 kind
    if _is_greet(low):
        kind = "寒暄"
    elif has_file:
        kind = "文件"
    elif action == "画":
        kind = "生图"
    elif _DEF_ASK.search(low):
        kind = "定义"            # 定义题优先于实时词（温度/汇率都有定义）
    elif any(w in low for w in _REALTIME_TEMP) or             (any(w in low for w in _REALTIME_WEATHER) and _geo_anchor(low)):
        kind = "实时"
    elif _WH_RE.search(low):
        kind = "开放题"          # WH 疑问句（正则家族）→ 开放题；判断题只留是非问
    elif low.endswith(("吗", "呢")):
        # 是非问三级裁决：
        #   ① 是…吗（is-a 断言）→ 判断题走账面；
        #   ② 主语是错字但能修回账内（平果→苹果）→ 判断题（修词的账）；
        #   ③ 现实城市的状态问（成都工作岗位多吗，锚=人口≥1万）→ 开放题走搜索
        if re.search(r"是.{1,6}吗", low):
            kind = "判断题"
        else:
            import repair as RP
            subj = RP.subject(low)
            tier = RP.repair(subj)[0] if subj else None
            if tier == "推荐":
                kind = "判断题"
            elif _geo_anchor(low):
                kind = "开放题"
            else:
                kind = "判断题"
    elif action in ("查", "分析"):
        kind = "开放题"
    else:
        kind = "开放题" if len(low) >= 6 else "短语"
    # search_permit 初裁：只有「实时数据」先天持证；其余一律 False——
    # 本地推演撞大量 GAP 后由 think_loop 二次裁定升级（判断题永不发证）
    search_permit = kind == "实时"   # 实时数据要联网（先天持证）
    # ④ 元认知校验：跨动作多命中（画+分析同句）才是真歧义 → 降信、保守修正；
    # 同组动作多词命中（画一个/画）是一个动作的确认，不算歧义
    acts_hit = {act for act, pat in _ACTION_RE if pat.search(low)}
    amb = len(acts_hit) > 1
    conf = Fraction(1, 2) if amb else Fraction(1)
    if amb and kind not in ("寒暄", "文件", "生图", "天气"):
        kind = "开放题"                  # 修正：歧义保守走开放题（RAG 兜底）
    # 意图校验器（疑问算子权重 > 名词实体）：goal 矛盾 → 重分类
    _goal = _validate_goal(low, goal_of(low))
    # 动宾短语（缺陷2 全局修复）：完整捕获【动词+宾语】，保存动作+目标两个信息
    _vo = None
    try:
        import importlib.util as _ilu
        import os as _os
        _spec = _ilu.spec_from_file_location(
            "_structure_logic", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                                              "structure.py"))
        _ST = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_ST)
        _vo = _ST.verb_object(q)
    except Exception:
        _vo = None
    _obj = _clean_object(_vo[1]) if _vo and _vo[1] else None
    if _obj:
        # 量词开头/带标点/过长 → 是句子碎片，不是实体（「个适合周末去的杭州景点，说说为什么」）
        _obj = re.sub(r"^(?:个|几个|一些|些)", "", _obj)
        if len(_obj) > 12 or re.search(r"[，。？！、,.?!;；:：]", _obj):
            _obj = None
    if _obj and len(_obj) >= 2 and _obj not in entities and _obj != " ":
        entities.append(_obj)                # 宾语补进实体（写爬虫→爬虫）
    return {"kind": kind, "action": action, "hitword": hitword,
            "goal": _goal,
            "verb_object": _vo,
            "entities": entities, "sub_goals": entities[:3],
            "search_permit": search_permit,
            "hard_constraints": list(HARD_CONSTRAINTS),
            "confidence": conf, "ambiguous": amb,
            "mode": _mode_of(kind, _goal, low)}


# ---- 意图语义槽位：purpose / task_category / constraints / intent_confidence / intent_summary ----
# router 级任务类别 + 用户真实目标 + 全部约束 + 解析置信度 + 一句话复述（L1 自检）。
import importlib.util as _ilu
import os as _os


def _load_structure():
    """句法层（logic/structure.py）——显式按路径载入，规避 emerge/structure.py 同名遮蔽。"""
    if _load_structure._mod is None:
        _spec = _ilu.spec_from_file_location(
            "_structure_logic",
            _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "structure.py"))
        _mod = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        _load_structure._mod = _mod
    return _load_structure._mod


_load_structure._mod = None

# 实操域词（practical_action：需要「动手操作的具体步骤」，学科库无此类静态公理）
_PRACTICAL_WORDS = (
    "炒", "煮", "炸", "煎", "蒸", "烤", "炖", "煲", "烧", "焖", "焯", "腌", "拌",
    "红烧", "清蒸", "做菜", "做饭", "煮面", "煮饭", "炒菜", "做汤", "煲汤", "切菜",
    "操作", "安装", "修理", "维修", "更换", "组装", "拆卸", "设置", "开机", "关机",
    "重启", "连接", "接线", "焊接", "插", "拔", "拧", "修", "换", "调",
)
# 先后顺序（practical_action 强信号：「先…还是/再/然后」「先放/先做…」「步骤/流程/顺序」）
_ORDER_RE = re.compile(
    r"先[^，。？?！]{0,6}?(?:还是|再|然后)"
    r"|先(?:放|做|加|炒|煮|炸|煎|蒸|烤|倒|切|洗|开|关|装|拆|按|插|拔|拌|腌|焯)"
    r"|步骤|流程|顺序|先后|第一步|第二步")
# 主观观点词（subjective_opinion）
_OPINION_WORDS = ("推荐", "哪个好", "哪家好", "哪款好", "评价", "值得", "好不好",
                  "看法", "观点", "觉得", "怎么样", "点评")

# 约束词（数量/时间/空间/对象要求——用户明示的硬性限定）
_CONSTRAINT_ADJ = ("简单", "便宜", "适合新手", "新手", "入门", "耐用", "好看",
                   "好用", "便携", "省电", "省钱", "轻便", "复杂", "高级", "初级",
                   "简洁", "详细", "简单易懂", "低成本", "高性能")
_CONSTRAINT_TIME = ("三天", "一周", "一个月", "一年", "半年", "一天", "两天",
                    "一小时", "两小时", "十分钟", "半小时", "明天", "今天", "后天",
                    "晚上", "周末", "今年", "明年", "马上", "尽快")
_CONSTRAINT_SPACE = ("附近", "周围", "里面", "外面", "旁边", "对面", "楼上", "楼下")
# 数量约束：≥2 或显式数字（排除「一个/一张」这类不定冠词虚指）
_CONSTRAINT_NUM = re.compile(
    r"(?:[两三四五六七八九十百千万]+|[2-9]\d*|1\d+)\s*[个张座份条本只台件段句篇种位款间字行元块年天小时分钟]")


def constraints_of(q):
    """抽取用户明示的全部约束（数量/时间/空间/对象要求）。"""
    cons = []
    for w in _CONSTRAINT_ADJ:
        if w in q and w not in cons:
            cons.append(w)
    for w in _CONSTRAINT_TIME:
        if w in q and w not in cons:
            cons.append(w)
    for w in _CONSTRAINT_SPACE:
        if w in q and w not in cons:
            cons.append(w)
    for m in _CONSTRAINT_NUM.finditer(q):
        if m.group(0) not in cons:
            cons.append(m.group(0))
    return cons


def task_category_of(q, goal=None):
    """任务类别（router 级）：static_principle / practical_action / fact_query / subjective_opinion。
    优先级固定：因果(static) > 实操(practical) > 主观观点(subjective) > 事实(fact) > 原理(static 默认)。
    「为什么」优先于实操词——「为什么炒菜会糊」是解释原理（static），不是获取步骤（practical）。
    判定依据是诉求语义（疑问算子 + 动作域），不是品类白名单。"""
    low = q.lower().strip("！!。？?~ ～，,、")
    goal = goal or goal_of(low)
    # ① 因果（为什么/why）→ 解释原理，优先于任何实操词
    if goal == "因果":
        return "static_principle"
    # ② 实操：先后顺序 / 烹饪·物理操作词
    if _ORDER_RE.search(low) or any(w in low for w in _PRACTICAL_WORDS):
        return "practical_action"
    # ③ 主观观点：推荐/评价/哪个好
    if goal == "推荐" or any(w in low for w in _OPINION_WORDS):
        return "subjective_opinion"
    # ④ 事实查询：时间/地点/数量/人物/实时/列举/判断/预测
    if goal in ("事实查询", "列举", "预测", "判断") or any(w in low for w in _REALTIME_TEMP):
        return "fact_query"
    # ⑤ 默认静态原理（定义/设计/任务/方法学习类）
    return "static_principle"


def purpose_of(q, goal=None, task=None):
    """用户真正想达成的目标（更细粒度，用于 intent_summary / L1 自检）。"""
    goal = goal or goal_of(q.lower().strip("！!。？?~ ～，,、"))
    task = task or task_category_of(q, goal)
    low = q.lower().strip()
    # 设计/规划类任务要的是方案，不是操作步骤
    if any(w in low for w in ("设计", "方案", "构思", "规划", "搭建", "策划", "制定")):
        return "设计方案"
    if goal in ("任务", "query_task") or task == "practical_action":
        return "获取步骤"
    if goal in ("推荐", "query_recommend"):
        return "获取观点"
    if goal in ("事实查询", "query_fact", "列举", "query_list") or task == "fact_query":
        return "查询事实"
    if goal in ("定义", "query_definition"):
        return "解释定义"
    if goal in ("原理", "query_mechanism"):
        return "解释原理"
    if any(w in low for w in ("设计", "方案", "构思", "规划", "搭建", "策划", "制定", "策划案")):
        return "设计方案"
    return "解释原理"


def intent_confidence_of(base):
    """解析置信度（Fraction）：1 全信 − 歧义 − 诉求缺失。"""
    c = base.get("confidence", Fraction(1))
    if base.get("ambiguous"):
        c -= Fraction(1, 2)
    if not base.get("goal"):
        c -= Fraction(1, 4)
    return max(c, Fraction(0))


_SUMMARY_TPL = {
    "解释原理": "用户想理解「{s}」的原理/机制",
    "设计方案": "用户想得到「{s}」的基础设计思路",
    "获取步骤": "用户想知道「{s}」的具体操作步骤",
    "查询事实": "用户想查询「{s}」的客观事实",
    "获取观点": "用户想了解对「{s}」的评价/推荐",
    "解释定义": "用户想弄清「{s}」的定义",
}


def summary_of(q, subject, purpose, cons):
    """一句话复述理解到的用户需求（L1 自检用）。"""
    s = (subject or q).strip()
    if len(s) > 16:
        s = s[:16] + "…"
    base = _SUMMARY_TPL.get(purpose, "用户想了解「{s}」").format(s=s)
    if cons:
        base += "（约束：" + "、".join(cons) + "）"
    return base + "。"


_IMPERATIVE_RE = re.compile(r"^(请|麻烦|帮我|给我|设计|做|写|画|生成|搭建|构思|创建|弄|来一个|出一个|求)")

# 任务/祈使动词（UD 账常把「设计/方案」标 NOUN，但祈使句里它们是谓语）
_TASK_VERBS = ("设计", "搭建", "生成", "规划", "构思", "创建", "制定", "方案", "做", "写", "画", "建")


def _task_verb_object(q):
    """任务类祈使句的 谓语+宾语（设计/搭建/生成/做/写/画…）。
    UD 账把「设计」标 NOUN，structure._verb_form 查不到 → 这里从任务动词位切。"""
    low = q.strip()
    for tv in sorted(set(_TASK_VERBS), key=len, reverse=True):
        idx = low.find(tv)
        if idx < 0:
            continue
        tail = low[idx + len(tv):].strip("，,。！？?~ ")
        tail = re.sub(r"^(?:一个|一张|一座|一份|一条|一本|一只|一台|一件|个|张|座|份|条|本|只|台|件)",
                      "", tail)
        tail = tail.strip("吗呢吧啊呀嘛啦哦的")
        return tv, tail.strip() or None
    return None, None


def enrich(it, q):
    """在已有 Intent 上补充语义槽位（不重跑 recognize）——router 裁决用。
    产出：S/V/O + purpose + task_category + constraints + intent_confidence + intent_summary。
    路由铁律依据 task_category：practical_action（实操）→ 切联网、禁止学科公理推演。"""
    if it.get("task_category") and it.get("purpose") and it.get("intent_summary"):
        return it
    goal = it.get("goal")
    task = task_category_of(q, goal)
    purpose = purpose_of(q, goal, task)
    cons = constraints_of(q)
    S = V = O = None
    try:
        _ST = _load_structure()
        ext = _ST.extract(q)
        vo = _ST.verb_object(q)
        S = ext.get("subject")
        V = ext.get("action") or it.get("action")
        O = (vo[1] if vo and vo[1] else None) or ext.get("subject")
        if it.get("goal") in ("对比", "query_compare"):
            _mc = re.match(r"^(.{2,12}?)(?:更好|好|强|值得|香|耐用|划算|合适)?"
                           r"(?:还是|和|与|跟)(.{2,12}?)"
                           r"(?:哪个|哪款|谁|更|好|强|值得|香|耐用|划算|合适)", q)
            if _mc:
                O = f"{_mc.group(1)} vs {_mc.group(2)}"
        if ext.get("subject") and it.get("goal") in (
                "列举", "推荐", "query_list", "query_recommend",
                "事实查询", "query_fact", "定义", "query_definition",
                "原理", "query_mechanism", "因果", "query_causal"):
            O = ext["subject"]                # 成都好玩的地方 / 出生人口 / 火箭
        else:
            O = _clean_object(O) or ext.get("subject")
        # 任务祈使（设计/做/写/画/搭建…）UD 账常标 NOUN → 从任务动词位切谓语+宾语
        if not V or V in ("问", "询问"):
            _tv, _tobj = _task_verb_object(q)
            if _tv:
                V = _tv
                if _tobj:
                    O = _tobj
        # 剥掉宾语里的约束形容词（「简单曲柄滑块机构」→「曲柄滑块机构」）
        if O:
            for _c in _CONSTRAINT_ADJ:
                if O.startswith(_c):
                    O = O[len(_c):].lstrip("的")
                    break
            # 标点之后是并列约束不是宾语（「计划，重点补弱项」→「计划」）
            _clean = getattr(_ST, "_clean_subject", None)
            if _clean:
                O = _clean(O) or O
        if _IMPERATIVE_RE.match(q.strip()):
            S = "用户"
            if V:
                V = "请求" + V
    except Exception:
        pass
    subj = O or S or q.strip()
    it.update({
        "S": S or "用户",
        "V": V or it.get("action") or "询问",
        "O": O,
        "purpose": purpose,
        "task_category": task,
        "constraints": cons,
        "intent_confidence": intent_confidence_of(it),
        "intent_summary": summary_of(q, subj, purpose, cons),
    })
    return it


def parse_intent(q, has_file=False):
    """完整意图解析入口：recognize + enrich（S/V/O + 5 语义槽位）。"""
    return enrich(recognize(q, has_file=has_file), q)


def salience_rank(items, sub_goals):
    """sub_goals 送入显著度筛选：按与子目标的特征重叠数排序（稳定，同分保原序）。"""
    goals = [str(g) for g in (sub_goals or [])]

    def score(item):
        t = str(item)
        return sum(1 for g in goals if g in t)

    return sorted(items, key=lambda it: -score(it))


if __name__ == "__main__":
    print("== 前置意图识别：十题（判据考前冻结） ==")
    tests = [
        ("你好", False), ("苹果是水果吗", False), ("画一个太阳", False),
        ("明天成都多少度", False), ("成都旅游攻略做一份", False),
        ("帮我分析这个文件", True), ("画一个太阳和一座房子", False),
        ("美元兑人民币汇率多少", False),
    ]
    ok = []
    Is = []
    for q, hf in tests:
        I = recognize(q, has_file=hf)
        Is.append((q, I))
        ok.append({
            "你好": I["kind"] == "寒暄" and not I["search_permit"],
            "苹果是水果吗": I["kind"] == "判断题" and not I["search_permit"],
            "画一个太阳": I["kind"] == "生图" and I["action"] == "画",
            "明天成都多少度": I["kind"] == "实时" and I["search_permit"],
            "成都旅游攻略做一份": I["kind"] == "开放题" and not I["search_permit"],
            "帮我分析这个文件": I["kind"] == "文件" and I["action"] == "分析",
            "画一个太阳和一座房子": I["kind"] == "生图" and I["confidence"] == Fraction(1),
            "美元兑人民币汇率多少": I["kind"] == "实时" and I["search_permit"],
        }[q])
    for i, (q, I) in enumerate(Is, 1):
        print(f"【第{i}题】{q} → kind={I['kind']} action={I['action']} "
              f"permit={I['search_permit']} 置信={I['confidence']}")
    # 第9题 家族回归：换说法不失效（全局正则规则，不是逐词打地鼠）
    variants = ["成都哪家咖啡店好", "成都哪款手机好", "哪个平台值得", "怎么理财",
                "为什么下雨", "多久能学会", "哪一位是老板", "何处可停车", "何时开盘"]
    hits = [(v, recognize(v)["kind"]) for v in variants]
    all_open = all(k == "开放题" for _v, k in hits)
    ok.append(all_open)
    print("【第9题】疑问家族回归：")
    for v, k in hits:
        print(f"    {v} → {k}")
    print(f"    → 全中开放题：{all_open}")

    # 第10题 诉求目标分类（有序决策程序：定义/列举/推荐/预测/方法/任务）
    goals = [("高中英语考试的知识点有哪些", "列举"), ("成都哪家咖啡店好", "推荐"),
             ("俄乌什么时候停战", "预测"), ("失眠怎么办", "方法"),
             ("什么是区块链", "定义"), ("给我做一个陪玩app的方案", "任务")]
    gok = [(q, goal_of(q), want) for q, want in goals]
    all_goal = all(g == w for _q, g, w in gok)
    ok.append(all_goal)
    print("【第10题】诉求目标分类：")
    for q, g, w in gok:
        print(f"    {q} → {g}（应 {w}）")
    print(f"    → 全对：{all_goal}")

    # 第11题 意图语义槽位（purpose / task_category / constraints / S·V·O / intent_summary）
    print("【第11题】意图语义槽位（purpose/task_category/constraints/S·V·O）：")
    slots = [
        ("设计一个简单曲柄滑块机构", "static_principle", "设计方案", "简单"),
        ("番茄炒蛋先放番茄还是鸡蛋", "practical_action", "获取步骤", None),
        ("天空为什么是蓝色的", "static_principle", "解释原理", None),
        ("为什么炒菜会糊", "static_principle", "解释原理", None),
        ("成都哪家咖啡店好", "subjective_opinion", "获取观点", None),
        ("苹果是水果吗", "fact_query", "查询事实", None),
        ("一杯水放三天还能喝吗", "fact_query", "查询事实", "三天"),
    ]
    sok = []
    for q, wt, wp, wc in slots:
        I = parse_intent(q)
        good = ((wt is None or I["task_category"] == wt)
                and (wp is None or I["purpose"] == wp)
                and (wc is None or wc in I["constraints"])
                and I["intent_summary"])
        sok.append(good)
        print(f"    {q}")
        print(f"        task={I['task_category']} purpose={I['purpose']} "
              f"constraints={I['constraints']}")
        print(f"        S={I['S']} V={I['V']} O={I['O']} conf={I['intent_confidence']}")
        print(f"        summary={I['intent_summary']}  → {'✓' if good else '✗'}")
    ok.append(all(sok))

    # 12. 多轮绑定（天气延续 + 澄清句）：
    #     「成都天气怎么样」→「最近降温吗？」（无城市，沿用成都）→「我说的成都」
    print("\n【第12题】多轮绑定：天气延续与澄清句")
    try:
        _c12 = _ctx()
        _bak = dict(_c12)
        _bak["slots"] = dict(_c12.get("slots") or {})
        update_ctx({"kind": "实时", "action": "问", "entities": ["成都"],
                    "search_permit": True},
                   slots={"实时问": "天气", "城市": "成都"})
        i1 = bind("最近降温吗？", recognize("最近降温吗？"))
        i2 = bind("我说的成都", recognize("我说的成都"))
        # 普通追问承接（非天气域）：那要多久 → 上轮主体当 subject_hint
        update_ctx({"kind": "开放题", "action": "问", "entities": ["数据分析"],
                    "search_permit": True})
        i3 = bind("那要多久", recognize("那要多久"))
        # 跨域防污染：天气上下文下问「那怎么学钢琴」不继承实时
        update_ctx({"kind": "实时", "action": "问", "entities": ["成都"],
                    "search_permit": True}, slots={"城市": "成都"})
        i4 = bind("那怎么学钢琴", recognize("那怎么学钢琴"))
        # 通用省略还原（判断/推荐/方法都走同一机制，不绑天气）
        update_ctx({"kind": "判断题", "entities": ["苹果"], "search_permit": False},
                   q="苹果是水果吗")
        i5 = resolve_ellipsis("那香蕉呢", recognize("那香蕉呢"))
        update_ctx({"kind": "开放题", "entities": ["成都"], "search_permit": True},
                   q="成都哪家咖啡店好")
        i6 = resolve_ellipsis("那重庆呢", recognize("那重庆呢"))
        # 谓词追问：人均多少 / 每天两小时呢（主题+谓词拼接）
        update_ctx({"kind": "开放题", "entities": ["成都"], "search_permit": True},
                   q="成都哪家火锅店好")
        i7 = resolve_ellipsis("人均多少", recognize("人均多少"))
        update_ctx({"kind": "开放题", "entities": ["Python"], "search_permit": True},
                   q="怎么学Python")
        _i8a = resolve_ellipsis("那要多久", recognize("那要多久"))
        i8 = resolve_ellipsis("每天两小时呢", recognize("每天两小时呢"))
        ok12 = (i1["kind"] == "实时" and i1.get("continued")
                and i1["entities"][:1] == ["成都"] and i1["search_permit"]
                and i2["kind"] == "实时" and i2.get("continued")
                and i2["entities"][:1] == ["成都"]
                and i3["kind"] == "开放题" and i3.get("subject_hint") == "数据分析"
                and i4["kind"] != "实时"
                and i5 == "香蕉是水果吗" and i6 == "重庆哪家咖啡店好"
                and i7 == "成都火锅店人均多少"
                and _i8a == "Python要多久" and i8 == "Python每天两小时要多久")
        print(f"  最近降温吗？→ kind={i1['kind']} 延续={i1.get('continued')} ents={i1['entities']}")
        print(f"  我说的成都   → kind={i2['kind']} 延续={i2.get('continued')} ents={i2['entities']}")
        print(f"  那要多久     → kind={i3['kind']} hint={i3.get('subject_hint')}")
        print(f"  那怎么学钢琴 → kind={i4['kind']}（不继承天气）")
        print(f"  苹果是水果吗 + 那香蕉呢 → {i5}")
        print(f"  成都哪家咖啡店好 + 那重庆呢 → {i6}")
        print(f"  成都火锅店 + 人均多少 → {i7}")
        print(f"  怎么学Python + 每天两小时呢 → {i8}")
        print(f"  → {'✓ 通过' if ok12 else '✗ 不及格'}")
        _c12.clear(); _c12.update(_bak)
        ok.append(ok12)
    except Exception as _e:
        print(f"  ✗ 异常：{_e}")
        ok.append(False)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
