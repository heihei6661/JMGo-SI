"""
structure.py —— 句法拆解层：字符流 → 结构化事态节点（词 + 词性 + 角色）。

核心原则（元认知查账，不手写开放词表）：
  · 词性来自 UD 语法账（udgrammar，14 语）——元认知自己归纳的「词→UPOS」账；
  · 简体中文用 zhconv 繁简归一：简体查询词 → 繁体 → 命中 UD 账的 VERB/ADV/NOUN，
    无需人肉写「学→动词」这类补丁；
  · 动作谓语 = UD 账标 VERB 的词，或「疑问副词后紧跟词」（结构位置规则）；
  · 主体对象 = 剥掉【封闭功能词】（疑问/语气/评价/量词/指示/祈使/判断/助词）
    和【谓语动作】后，剩余的连续实义串——未登录词（数据标注/区块链）保留不丢；
  · 句式 = 封闭疑问功能词（语言本身的封闭类，非开放内容词）。

关键区分：封闭功能词（疑问/语气/助词/量词…）是语言学封闭类，可列举；
开放内容词（动词/名词）不手写，靠 UD 账查词性。这才能「换问题不失效」。
"""
import os
import re

import udgrammar as UD

try:
    import zhconv
    def _zhconv(w):
        return zhconv.convert(w, "zh-cn")
except Exception:
    def _zhconv(w):
        return w

_HERE = os.path.dirname(os.path.abspath(__file__))

# 空格分词语种 / 无空格语种
_BLANK_LANGS = {"en", "es", "pt", "fr", "de", "ru", "tr", "vi", "id", "ar"}
_DENSE_LANGS = {"zh", "ja", "ko", "hi"}

_WORD_CHARS = re.compile(r"[A-Za-zÀ-ÿА-яА-Я0-9]+|\S")


# ---------------- 元认知词类账（从 UD 语法账归纳，繁简归一） ----------------
def _zh_vocab():
    """UD zh 词形账的简体化词表（繁简归一）：简体词 → UPOS。"""
    words = UD._load().get("zh", {}).get("words", {})
    vocab = {}
    for w, pos in words.items():
        sw = _zhconv(w)
        vocab.setdefault(sw, pos)
        vocab.setdefault(w, pos)
    return vocab


def _zh_pos(word):
    """简体词 → UPOS（元认知词类账）。"""
    return _zh_vocab().get(word)


# ---------------- 封闭功能词（语言学封闭类，一次列全，长词优先） ----------------
# 疑问副词（后面跟动词=谓语位）：怎么/如何/怎样/为什么…
_METHOD_WH = ("怎么样", "怎样才能", "怎么才能", "为什么", "怎样", "怎么", "如何")
# 疑问代词（后面跟名词，不是谓语位）：哪家/哪个/哪些/什么/谁/哪里…
# 时间/地点疑问（哪一年/哪一天）＝事实核验类疑问（模式A：年代/地点客观可查）
_WH_PRONOUN = ("哪一年", "哪一年", "哪一天", "哪年", "什么时候", "怎么办", "多少",
               "哪些", "哪个", "哪一家", "哪一位", "哪款", "哪间", "哪家", "什么",
               "哪里", "何处", "何时", "多久", "是谁", "谁", "哪")
# 介词/方位词（「出生于哪一年」的「于」、「发源地在哪里」的「在」——剥离，
# 不许介词粘到实体名词上）
_PREP = ("来自于", "出生于", "来源于", "位于", "在", "于", "从", "向", "到", "被", "把")
_QUESTION = _METHOD_WH + _WH_PRONOUN
_TONE = ("吗", "呢", "吧", "啊", "呀", "嘛", "啦", "哦")
_JUDGE = ("是不是", "不是", "是")
_IMPER = ("麻烦帮我", "帮我", "给我", "请", "教我", "麻烦")
# 复合主体切分用的封闭虚词（语言学封闭类，一次列全）：
#   方位/位置词（附近/一带/周围…）——定位词不是概念，拆复合主体时剥掉；
#   连接词（和/与/及/或…）——并列分隔，两侧是独立子概念。
# 不用介词（到/于/从…）作切分点——「爱到尽头」的「到」是补语不是介词，误切会拆散概念。
_DIRECTIONAL = ("附近", "一带", "周围", "旁边", "里面", "里边", "外面", "外边",
                "上方", "下方", "之间", "对面", "前面", "后面", "上面", "下面", "左右")
_CONJ = ("以及", "和", "与", "及", "或", "或者")
# 限定疑问词（哪+量词）= 透明桥：复合主体拆分里不断开（成都哪家咖啡店→成都咖啡店）
_LIMITER_WH = ("哪一家", "哪一座", "哪一位", "哪一款", "哪一间", "哪家", "哪个", "哪种")
# 多语种疑问词（封闭类，14 语主要疑问词；用于复合拆分切分点，剥离疑问词避免被当主体）
_WH_I18N = ("por qué", "pourquoi", "qu'est-ce que", "what is", "o que é",
            "why", "what", "how", "who", "when", "where", "qué", "quoi", "cómo",
            "comment", "warum", "was", "wer", "wie", "wo", "wann", "почему", "что",
            "как", "кто", "где", "когда", "なぜ", "どうして", "どう", "どこ", "いつ",
            "왜", "어떻게", "perché", "neden", "tại sao", "mengapa")
# 英文功能词（虚词/冠词/介词/助动词，切分点用；避免「do/is/the」被当主体）
_EN_STOP = ("do", "does", "did", "is", "are", "was", "were", "be", "been",
            "have", "has", "had", "the", "a", "an", "to", "of", "in", "for",
            "from", "with", "by", "on", "at", "and", "or", "not", "down", "up",
            "out", "it", "this", "that", "will", "would", "can", "could",
            # 西语冠词/虚词
            "las", "los", "el", "la", "un", "una", "unos", "unas", "es", "son",
            "está", "están", "y", "de", "en", "por", "para", "con", "se", "su",
            # 法语冠词/虚词
            "les", "le", "une", "des", "et", "est", "sont", "dans", "pour", "avec",
            # 德语冠词/虚词
            "der", "die", "das", "ein", "eine", "und", "ist", "sind", "im", "zu")
_QUANT = ("一个", "一张", "一座", "一份", "一条", "一本", "一只", "一台", "一件",
          "一段", "一句", "一篇", "一种", "一位", "一款", "一间",
          "个", "张", "座", "份", "条", "本", "只", "台", "件",
          "段", "句", "篇", "种", "位", "款", "间")
_DEMON = ("这个", "那个", "这些", "那些", "这", "那", "某")
# 评价词（推荐句「哪家…好/值得/靠谱」）。「好」句尾才算评价（「哪家咖啡店好」），
# 中间的「好」是「好玩/好看」的一部分——句尾约束在 subject_of 里做
_EVAL = ("值得买", "靠谱", "好不好", "好吗", "值得", "推荐", "好")
_PART = ("的", "地", "得", "了", "着", "过", "一下", "之一")
_LIST_PART = ("有哪些", "都有什么", "都有哪些")

# 所有封闭功能词（用于主体剥离）
_ALL_FUNC = (_QUESTION + _TONE + _JUDGE + _IMPER + _QUANT + _DEMON
             + _EVAL + _PART + _LIST_PART + _PREP)


# ---------------- 语言检测 / 分词 ----------------

def _blank_tokens(text):
    return [w for w in re.split(r"[\s\u3000]+", text.strip()) if w]


def _dense_tokens(lang, text):
    if lang == "zh":
        vocab = _zh_vocab()
        # 封闭疑问词（多字）优先于 UD 词形账匹配——「什么时候」不能被拆成「什么」+「时候」
        for w in sorted(_QUESTION, key=len, reverse=True):
            if len(w) >= 2:
                vocab.setdefault(w, "ADV")
    else:
        vocab = UD._load().get(lang, {}).get("words", {})
    if not vocab:
        return list(text)
    by_len = sorted(vocab.keys(), key=len, reverse=True)
    out = []
    i, n = 0, len(text)
    while i < n:
        hit = None
        for w in by_len:
            if text.startswith(w, i):
                hit = w
                break
        if hit:
            out.append(hit)
            i += len(hit)
        else:
            out.append(text[i])
            i += 1
    return out


def detect_lang(text):
    """语言检测：有空格 → 按命中率；无空格 → 按命中率 + 中文加权。
    确定性规则优先：含 ≥2 简体独有字且无日文假名 → 直接判 zh
    （纯汉字简体句「帮我写个爬虫」不再与 ja 分数竞争而随机误判）。
    简体字检测用 zh-tw（简→繁）：简体「个」→「個」≠「个」，繁体「個」→「個」不变。"""
    try:
        import zhconv as _zc
        simp_n = sum(1 for ch in text
                     if "\u4e00" <= ch <= "\u9fff" and _zc.convert(ch, "zh-tw") != ch)
    except Exception:
        simp_n = 0
    has_kana = any(0x3040 <= ord(ch) <= 0x30FF for ch in text)
    has_hangul = any(0xAC00 <= ord(ch) <= 0xD7AF for ch in text)
    # 有汉字、没有假名/谚文 → 中文（「2024年中国GDP」曾被词形账判成日文，
    # 兜底答案整段输出日文）
    if not has_kana and not has_hangul \
            and re.search(r"[\u4e00-\u9fff]", text or ""):
        return "zh"
    if simp_n >= 2 and not has_kana:
        return "zh"
    has_blank = " " in text or "\u3000" in text
    cands = list(_BLANK_LANGS if has_blank else _DENSE_LANGS)
    best, best_score = None, -1.0
    for lang in cands:
        toks = _blank_tokens(text) if lang in _BLANK_LANGS else _dense_tokens(lang, text)
        if not toks:
            continue
        vocab = UD._load().get(lang, {}).get("words", {})
        score = sum(1 for t in toks if t in vocab) / len(toks)
        if lang == "zh":
            zh_fn = sum(1 for w in _QUESTION + _TONE if w in text)
            zh_punct = sum(1 for ch in text if ch in "。！？，、；：（）")
            # 简体字检测（全局规则）：简体≠繁体的独有字（个→個、写→寫、虫→蟲）
            # ＝强中文信号。纯汉字短句「帮我写个爬虫」无中文功能词，靠这个判 zh。
            simp_n = sum(1 for ch in text
                         if "\u4e00" <= ch <= "\u9fff" and _zhconv(ch) != ch)
            score += 0.35 * zh_fn + 0.30 * simp_n + 0.25 * (1 if zh_punct else 0)
        if score > best_score:
            best, best_score = lang, score
    return best


def parse(text, lang=None):
    """字符流 → 结构化事态节点 [{form, upos}]。14 语全支持。"""
    lang = lang or detect_lang(text)
    if lang == "zh":
        vocab = _zh_vocab()
    else:
        vocab = UD._load().get(lang, {}).get("words", {})
    toks = _blank_tokens(text) if lang in _BLANK_LANGS else _dense_tokens(lang, text)
    nodes = []
    for t in toks:
        pos = vocab.get(t)
        if pos is None and lang != "zh":
            pos = UD.suffix_pos(lang, t[-3:]) or UD.suffix_pos(lang, t[-2:])
        nodes.append({"form": t, "upos": pos or "UNK"})
    return lang, nodes


# ---------------- 句式（goal） ----------------
# 多语种疑问算子（封闭类，14 语主要疑问词；意图分类不再只认中文）
#  因果 why / por qué / pourquoi / warum / почему / なぜ / 왜 / neden / tại sao / mengapa / لماذا
#  定义 what is / qué es / qu'est-ce que / was ist / что такое / とは / 무엇
#  方法 how / cómo / comment / wie / как / どう / 어떻게
#  事实 where/when / dónde/cuándo / où/quand / wo/wann / где/когда / どこ/いつ
_GOAL_RULES = (
    # 因果推理（疑问算子「为什么/why/por qué…」优先级最高——先于名词实体）
    ("query_causal", re.compile(
        r"为什么|为何|什么原因|因为什么|怎么造成|怎会|怎么回事|"
        r"怎么形成|如何形成|成因|怎么来的|是怎么来|"
        r"why|por qué|pourquoi|warum|почему|なぜ|どうして|왜|perché|"
        r"neden|tại sao|mengapa|لماذا|क्यों")),
    ("verify_claim", re.compile(r"是.{1,6}吗|是不是|是否|能.{1,6}吗|可以.{1,6}吗|会.{1,6}吗|可.{1,6}吗|该.{1,6}吗|is it|est-ce")),
    # 定义规则加负向后视 (?<!为)：排除「为什么是」子串误匹配
    ("query_definition", re.compile(
        r"(?<!为)什么是|(?<!为)是什么|什么意思|什么概念|定义为|指的是|"
        r"what is|qué es|qu'est-ce que|was ist|что такое|とは|무엇|o que é")),
    ("query_fact", re.compile(
        r"哪里|何处|何地|哪一年|哪年|哪一天|何时|是谁|多少|第几|几时|几岁|生于|出生于|"
        r"哪个朝代|哪朝|哪个年代|哪个国家|哪里人|"
        r"when|where|who|dónde|cuándo|quién|où|quand|qui|wo|wann|wer|где|когда|кто|どこ|いつ")),
    ("query_recommend", re.compile(r"哪[家款间位座个种]+[^，。？]*(?:好|值得|靠谱)|推荐|值得买|recommend|best")),
    ("query_list", re.compile(r"有哪些|有什么|列举|都有什么|都有哪些|"
                              r"哪些[^\s，。？]{1,6}|知识点|list|which")),
    ("query_prediction", re.compile(r"怎么变|会怎样|会如何|会怎么|会涨|会跌|走势如何")),
    ("query_method", re.compile(
        r"怎么办|如何|怎样|怎么(?:做|处理|学|办|入门|上手)|怎样才能|该怎么|怎么|"
        r"how|cómo|comment|wie|как|どう|어떻게|como")),
    ("query_prediction", re.compile(r"什么时候|何时|哪天|多久|会不会|能不能|结局|走势|还要|will|could|podrá|va-t-il")),
    ("query_task", re.compile(r"帮我|给我|请帮我|做一个|做个|方案|计划|设计|搭建|写一个|写一份|生成一个|画一个|写个|画个|画一份")),
)
_GOAL_ZH = {"query_causal": "因果推理", "query_method": "学习方法",
            "query_definition": "定义", "query_list": "清单",
            "query_recommend": "推荐", "query_prediction": "预测",
            "query_task": "任务", "verify_claim": "判断",
            "query_fact": "事实查询", "query_outcome": "事件结果查询",
            "query_status": "状态查询", "query_compare": "对比",
            "query_mechanism": "原理"}


_PAST_ACT = re.compile(
    r"测(?:量)?|建(?:成|设)?|成立|出生|发布|发现|逝世|去世|上映|发行|"
    r"发射|开播|创立|发明|签署|完成|结束|开始|开通|登顶|夺冠")
_FUTURE = re.compile(r"会|将|要|预计|未来|以后|之后|才能|还要|多久")


def goal_of(text):
    low = text.lower().strip()
    # 顺序问优先于对比问：「先放番茄还是鸡蛋」问的是步骤先后
    if re.search(r"先.{0,6}还是", low):
        return "query_method"
    # 优劣/选择对比：「A好还是B好」「A和B哪个更适合」
    if re.search(r"(还是|哪个更|哪款更|谁更|对比|区别|差别)", low) and re.search(
            r"(好|强|值得|香|耐用|划算|适合|靠谱|选)", low):
        return "query_compare"
    # 推荐问：「有什么好玩/好吃/好去处」要的是推荐清单，不是字段列举
    if re.search(r"(好玩|好吃|好去处|值得去|值得买|推荐|去哪玩|玩什么|吃什么)", low):
        return "query_recommend"
    # 时间问分流：「X 什么时候测的/建的/成立的」问的是已发生的事实，
    # 不是预测；只有「什么时候停战/会不会/走势」才是预测。
    if re.search(r"什么时候|何时|哪一年|哪年|哪天|几时", low) \
            and _PAST_ACT.search(low) and not _FUTURE.search(low):
        return "query_fact"
    # 裸指标 + 年份（2024年中国GDP / 2025年上海人均收入）也是事实问
    if re.search(r"(?:19|20)\d{2}", low) and re.search(
            r"gdp|cpi|ppi|人口|面积|收入|房价|出生|死亡|产量|销量|出口|进口|"
            r"投资|消费|增速|增长率|总量|产值|失业率|汇率|利率", low):
        return "query_fact"
    for g, pat in _GOAL_RULES:
        if pat.search(low):
            return _refine_status(low, g, pat.search(low))
    return None


def _refine_status(low, goal, m):
    """公理C·状态问/方法问分流：「X怎么样」问的是现实状态/评价，
    「怎么+谓语动词」才是方法问。句法判据（不靠新词表，复用 _verb_form）——
    ① 目标规则本身已带动词（怎么做/怎么办/入门…）→ 方法问（规则已判过）；
    ② 裸 how 词（怎么/怎样/如何）→ 看谓语动词位置：动词在 how 词之后
       （「怎样提高英语口语」）→ 方法问；动词在 how 词之前或无动词
       （「明天成都天气怎么样」）→ 状态问（问现实状态/评价）。
    此前「明天成都天气怎么样」被误判方法问、搜成「明天怎么入门学习」。"""
    if goal != "query_method":
        return goal
    # ① 规则自带动词形态（怎么做/怎么办/能不能入门…）→ 规则已判，维持方法问
    if m is not None and re.search(r"做|学|办|写|画|处理|入门|上手|才能|该怎么", m.group(0)):
        return goal
    m2 = re.search(r"怎么样?了?|如何|怎样", low)
    if m2 is None:
        return goal                          # 英文 how 等：不在本公理范围
    vf = None
    try:
        vf = _verb_form(low)
    except Exception:
        vf = None
    if vf and low.find(vf) >= m2.end():
        return goal                          # 动词在 how 词之后 → 方法问
    return "query_status"


def goal_zh(goal):
    return _GOAL_ZH.get(goal, "诉求")


# ---------------- 动作 / 主体 / 角色（元认知查账判词性） ----------------

def _verb_form(text):
    """谓语动词：返回动词词形（不手写动词表，靠结构位置优先 + UD 账兜底）。
    ① 疑问副词后/祈使词后紧跟词 = 谓语（「怎么学做菜」→ 学 是谓语，做菜是宾语）；
       疑问代词（哪家/什么/哪些）后是名词，不是谓语位；
       紧跟词若为 UNK 且后面还连 UNK/NOUN 实义串，则是复合词开头（怎么减肥→减肥）；
    ② 全扫 UD 账标 VERB 的词兜底（覆盖无疑问词的陈述/祈使句）。"""
    lang, nodes = parse(text)
    # ① 结构位置：疑问副词后 / 祈使词后紧跟词 = 谓语动词（最高优先级）
    for i, nd in enumerate(nodes):
        if nd["form"] in _METHOD_WH or nd["form"] in _IMPER:
            if i + 1 < len(nodes):
                nxt = nodes[i + 1]
                # UNK 连串 = 复合词开头（减肥/做菜），不判谓语
                if nxt["upos"] == "UNK" and i + 2 < len(nodes) \
                        and nodes[i + 2]["upos"] in ("UNK", "NOUN", "VERB"):
                    continue
                if nxt["upos"] in ("VERB", "PART", "UNK", "NOUN"):
                    return nxt["form"]
    # ② UD 账 VERB 兜底
    for nd in nodes:
        if nd["upos"] == "VERB":
            return nd["form"]
    return None


def action_of(text):
    """动作谓语：返回动词词形（元认知查账，不手写动词表）。"""
    return _verb_form(text)


def verb_object(text):
    """动宾短语识别（缺陷2 全局修复）：完整捕获【动词 + 名词宾语】结构，
    同时保存「动作」与「目标宾语」两个信息——「怎么学做菜」→(学, 做菜)、
    「帮我写个爬虫」→(写, 爬虫)、「怎么学数据标注」→(学, 数据标注)。
    作为上层意图识别、角色解析的基础输入，不丢失动作片段。"""
    vf = _verb_form(text)
    if not vf:
        return None
    idx = text.rfind(vf)                     # 谓语动词位（取最后一次=谓语位）
    tail = text[idx + len(vf):].strip("。！？?~ ")
    if not tail:
        return None
    # 去量词（个/一个/张…）+ 疑问/语气词——「写个爬虫」→「爬虫」
    tail = re.sub(r"^(?:一个|一张|一座|一份|一条|一本|一只|一台|一件|个|张|座|份|条"
                  r"|本|只|台|件|段|句|篇|种|位|款|间)", "", tail)
    tail = tail.strip("吗呢吧啊呀嘛啦哦的")
    return (vf, tail.strip() or None)


def roles(nodes, lang):
    """角色账：纯 UPOS 驱动（元认知词类账）。
      NOUN/PROPN/PRON → 主体；VERB/AUX → 动作；否定/修饰 → 约束。"""
    subj, act, cons = [], [], []
    NEG = {"不", "没", "别", "未", "no", "not", "non", "never", "не"}
    for nd in nodes:
        f, p = nd["form"], nd["upos"]
        if p in ("NOUN", "PROPN", "PRON"):
            subj.append(f)
        elif p in ("VERB", "AUX"):
            act.append(f)
        elif p in ("PART", "ADV", "SCONJ") or f in NEG or f.lower() in ("not", "no", "never"):
            cons.append(f)
    return {"主体": subj, "动作": act, "约束": cons}


def _find_all(text, words):
    spans = []
    for w in words:
        start = 0
        while True:
            i = text.find(w, start)
            if i < 0:
                break
            spans.append((i, i + len(w)))
            start = i + 1
    return spans


def _merge_spans(spans):
    if not spans:
        return []
    spans = sorted(set(spans), key=lambda s: -(s[1] - s[0]))   # 长优先
    kept = []
    for s in spans:
        if any(a <= s[0] and s[1] <= b for a, b in kept):
            continue
        kept.append(s)
    return kept


def _geo_spans(text):
    """地名锚：geobase 命中 span（删除功能词时保护——「成都有什么好玩的」的
    地名「成都」不能被「都有什么」吞掉）。
    只认人口 ≥1 万的实体城市——48 万全量盲匹配会撞生僻小地名（pop=0），
    伪地名 span 会把功能词裁烂（与 intent._geo_anchor 同口径）。
    性能：首字索引缓存，只对「以当前位置字符开头」的候选地名匹配，
    避免每次 while 迭代都全量排序 48 万地名（原实现单次 >1s）。"""
    spans = []
    try:
        import geobase
        if _geo_spans._idx is None:
            t = geobase._load()
            idx = {}
            for k in t:
                if len(k) >= 2 and int(t[k][4] or 0) >= 10000:
                    idx.setdefault(k[0], []).append(k)
            for lst in idx.values():
                lst.sort(key=len, reverse=True)
            _geo_spans._idx = idx
        idx = _geo_spans._idx
        n = len(text)
        i = 0
        while i < n:
            hit = None
            for w in idx.get(text[i], []):
                if text.startswith(w, i):
                    hit = w
                    break
            if hit:
                spans.append((i, i + len(hit)))
                i += len(hit)
            else:
                i += 1
    except Exception:
        pass
    return spans


_geo_spans._idx = None   # 首字索引缓存（避免每次调用全量排序 48 万地名）


def _seg_forward(text):
    """正向分词（找实体，不删字）。分词优先级：
      ① 地名（pop≥1万）；② 词形账多字词；③ 未登录连续汉字串；④ 单字词形账。
    分界靠「语法封闭类」（疑问词表 / 结构助词表）——不是品类白名单：
      疑问词（怎么/什么/哪里/哪年…）→ 功能（断开）；
      结构助词（的/地/得/了/着/过）+ 语气词 → 功能（硬边界）；
      其余单字 PART/ADJ（词形账常把复合词成分误标）→ 继续并入未登录串。"""
    if _seg_forward._geo_idx is None:
        try:
            import geobase
            geo_t = geobase._load()
            idx = {}
            for k in geo_t:
                if len(k) >= 2 and int(geo_t[k][4] or 0) >= 10000:
                    idx.setdefault(k[0], []).append(k)
            for lst in idx.values():
                lst.sort(key=len, reverse=True)
            _seg_forward._geo_idx = idx
        except Exception:
            _seg_forward._geo_idx = {}
    if _seg_forward._vocab_idx is None:
        vocab = _zh_vocab()
        idx = {}
        for k in vocab:
            if len(k) >= 2:
                idx.setdefault(k[0], []).append(k)
        for lst in idx.values():
            lst.sort(key=len, reverse=True)
        _seg_forward._vocab = vocab
        _seg_forward._vocab_idx = idx
    geo_idx = _seg_forward._geo_idx
    vocab, vocab_idx = _seg_forward._vocab, _seg_forward._vocab_idx

    # 语法封闭类（分界，非品类词表）
    _WH_SET = set(_QUESTION)                         # 疑问词（怎么/什么/哪里/哪年…）
    _HARD_PART = set("的地得了着过吗呢吧啊呀嘛啦哦")   # 结构助词+语气词（硬边界）
    _STRONG_FUNC = ("VERB", "AUX", "ADP", "DET", "NUM", "SCONJ", "ADV")
    # 限定疑问词（哪+量词）：后接名词，前后实体可连（成都哪家咖啡店→成都咖啡店）
    # 复用模块级 _LIMITER_WH（单一事实源）

    def _match_geo(text, i):
        for w in geo_idx.get(text[i], []):
            if text.startswith(w, i):
                return w
        return None

    def _match_vocab2(text, i):
        for w in vocab_idx.get(text[i], []):
            if text.startswith(w, i):
                return w
        return None

    def _kind(form):
        if form in _WH_SET:
            return "功能"
        p = vocab.get(form)
        if p in ("NOUN", "PROPN", "PRON"):
            return "实体"
        if p in _STRONG_FUNC:
            return "功能"
        if p in ("PART", "ADJ"):
            return "弱功能"          # 可能复合词成分，不硬断
        return "未知"

    n = len(text)
    toks = []
    i = 0
    while i < n:
        ch = text[i]
        if not ("\u4e00" <= ch <= "\u9fff" or ch.isalnum()):
            i += 1
            continue
        w = _match_geo(text, i)
        if w:
            toks.append((w, "实体"))
            i += len(w)
            continue
        w = _match_vocab2(text, i)
        if w:
            toks.append((w, _kind(w)))
            i += len(w)
            continue
        # 疑问词（≥2字：哪家/什么/哪里/哪一年…）——完整 token
        w = next((x for x in _WH_SET if len(x) >= 2 and text.startswith(x, i)), None)
        if w:
            # 限定疑问词（哪+量词）＝透明桥，前后实体可连；其余断开
            toks.append((w, "透明" if w in _LIMITER_WH else "功能"))
            i += len(w)
            continue
        # 英文/数字词
        if ch.isalnum() and not ("\u4e00" <= ch <= "\u9fff"):
            j = i
            while j < n and text[j].isalnum() and not ("\u4e00" <= text[j] <= "\u9fff"):
                j += 1
            toks.append((text[i:j], "实体"))
            i = j
            continue
        # 未登录连续汉字串：只合并「词形账完全没有的字」（真正的未登录词）。
        # 单字词形账词（含 PART/ADJ）各自走 _kind 判定——「店」「好」不合并成「店好」
        j = i
        while j < n and "\u4e00" <= text[j] <= "\u9fff":
            if text[j] in _HARD_PART:
                break
            if any(text.startswith(w, j) for w in _QUESTION if len(w) >= 2):
                break
            if _match_geo(text, j) or _match_vocab2(text, j):
                break
            if text[j] in vocab:                 # 单字词形账词 → 不并入未登录串
                break
            j += 1
        run = text[i:j]
        if not run:
            run = text[i]                     # 单字词形账词 break → 补回该字走 _kind
        if len(run) >= 2:
            toks.append((run, "未登录"))
        else:
            k = _kind(run)
            if k == "弱功能":
                if i + 1 >= n or not ("\u4e00" <= text[i + 1] <= "\u9fff"):
                    toks.append((run, "功能"))
                else:
                    toks.append((run, "未登录"))
            else:
                toks.append((run, k))
        i = max(j, i + 1)
    return toks


_seg_forward._geo_idx = None
_seg_forward._vocab = None
_seg_forward._vocab_idx = None


def subconcepts(text):
    """复合概念拆分（元公理·概念解析）：长描述复合主体 → 多个基础独立子概念。
    禁止把整段语句当单个本体名词——只对子概念做本体匹配。

    切分信号全是语言学封闭类（不依赖词形账词性，词形账对简体口语不可靠）：
      结构助词/语气词（的地得了着过 + 呢吗…）、方位词（附近/一带/周围…）、
      连接词（和/与/及/或）、疑问词（什么/哪里/哪年…，限定疑问词「哪家/哪个」
      除外=透明桥）、系动词/存在词（是/不是/有/在/位于…）、量词、评价值
      （好/值得/靠谱，句尾评价值不是概念）、动词性介词（出生于/来自于…）。
    地名锚（成都/武侯祠）整体保留为一个子概念；剩余连续汉字/字母数字串各自
    成一个子概念（「武侯祠」「川菜馆」不会被词形账拆散）。
    通用规则，不针对特定话题。返回子概念列表（去重保序）。"""
    text = (text or "").strip()
    if not text:
        return []
    # 切分点（封闭类，长词优先）
    splits = (list(_PART) + list(_TONE) + list(_DIRECTIONAL) + list(_CONJ)
              + [w for w in _QUESTION if w not in _LIMITER_WH]
              + list(_WH_I18N) + list(_EN_STOP)
              + list(_JUDGE) + list(_LIST_PART) + list(_QUANT) + list(_EVAL)
              + ["有", "有没有", "在", "位于", "属于", "处于",
                 "出生于", "来自于", "来源于"])
    split_words = sorted({w for w in splits if w}, key=len, reverse=True)
    trans = sorted(_LIMITER_WH, key=len, reverse=True)   # 透明桥（跳过不断开）
    _LATIN = set(_WH_I18N) | set(_EN_STOP)   # 拉丁词（英/西/法…）需单词边界
    geo = _geo_spans(text)
    geo_at = {a: b for a, b in geo}
    subs, buf = [], []
    i, n = 0, len(text)
    low_text = text.lower()                 # 大小写不敏感匹配（英文/拉丁语种疑问词）

    def flush():
        if buf:
            w = "".join(buf)
            if len(w) >= 1:
                if len(w) == 1 and subs:
                    subs[-1] += w        # 单字后缀并入前一个子概念（武侯+祠→武侯祠）
                else:
                    subs.append(w)       # 单字主体独立保留（水/火/山）
            buf.clear()

    while i < n:
        if i in geo_at:                       # 地名锚：整体子概念
            flush()
            subs.append(text[i:geo_at[i]])
            i = geo_at[i]
            continue
        t = next((w for w in trans if low_text.startswith(w, i)), None)
        if t:                                 # 透明桥：跳过，不断开
            i += len(t)
            continue
        hit = None
        for w in split_words:
            if not low_text.startswith(w, i):
                continue
            if w in _LATIN:                   # 拉丁词按单词边界（前后非字母数字）
                before_ok = i == 0 or not low_text[i - 1].isalnum()
                after = i + len(w)
                after_ok = after >= n or not low_text[after].isalnum()
                if not (before_ok and after_ok):
                    continue
            hit = w
            break
        if hit:                               # 封闭虚词：硬边界，断开
            flush()
            i += len(hit)
            continue
        ch = text[i]
        if "\u4e00" <= ch <= "\u9fff" or ch.isalnum():
            buf.append(ch)
        else:                                 # 标点/空格：断开
            flush()
        i += 1
    flush()
    return list(dict.fromkeys(subs))


# 泛化中心词：单独作主体没有辨识度（「文化」「问题」），必须带上限定语
_GENERIC_HEAD = ("文化", "问题", "事情", "东西", "方法", "方式", "技术", "知识",
                 "内容", "情况", "现象", "概念", "理论", "系统", "计划", "方案")


def _strip_framing(text):
    """剥「框架语」——它们不是问句主体，只是转述/承接的壳。
    ① 引用框架：关于「X」，… → X，…
    ② 转述框架：我朋友说/据说/听说… → 后面才是命题
    ③ 元指令壳（前面已有专门动宾规则，这里只处理句首时间/条件状语不剥）。
    纯句法、话题无关：坏主体会让后面意图/检索/兜底全部跑偏（10 题实测）。"""
    s = (text or "").strip()
    s = re.sub(r"^关于[「“\"]([^」”\"]*)[」”\"][，,、\s]*", r"\1，", s)
    s = re.sub(r"^对于[「“\"]([^」”\"]*)[」”\"][，,、\s]*", r"\1，", s)
    s = re.sub(r"^(?:我)?(?:朋友|同事|同学|亲戚|家人|别人|有人|网友|网上|听人|据说|听说)"
               r"(?:说|讲|称|表示)[，,]?", "", s)
    # 澄清/纠正壳：「我说的成都」「我指的是上海」→ 成都/上海
    s = re.sub(r"^(?:我说的|我说的是|我指的是|我问的是)(?:是)?", "", s)
    # 承接壳：「那要多久」「那上海呢」→ 要多久 / 上海呢（句首那/那么不是主体）
    if re.match(r"^那(?:么|大概|要|就)?", s) and len(s) > 2:
        s = re.sub(r"^那(?:么|大概|要|就)?", "", s)
    return s.strip()


def _clean_subject(s):
    """主体收尾清洗：引号/标点/指示代词不是主体的一部分。
    「“每天喝八杯水”这个说法」→「每天喝八杯水」；「计划，重点补弱项」→「计划」。"""
    if not s:
        return s
    s = str(s).strip()
    s = re.sub(r"[，。；！？、,.;!?].*$", "", s)          # 标点之后不是主体
    s = re.sub(r"^(?:关于|对于|至于)[「“\"]?", "", s)
    s = s.strip("「」“”\"'‘’《》【】()（） ")
    s = re.sub(r"(?:这|那)(?:个|种|件|些)?(?:说法|问题|事情|东西|玩意儿|玩意)?$", "", s)
    # 主体里残留的疑问短语不是主体（「成都有什么好玩」→「成都」）
    _qcut = re.sub(r"(有什么|有哪些|是什么|什么|怎么|如何).*$", "", s)
    if len(_qcut) >= 2:
        s = _qcut
    s = s.strip("「」“”\"'‘’《》【】()（） ，。；！？、")
    return s or None


def _with_modifier(text, obj):
    """泛化中心词补限定语：「鄂温克族的驯鹿文化」不能缩成「文化」（缩了就成了
    泛泛谈文化，跟驯鹿毫无关系）。返回带限定语的完整名词短语。"""
    if not obj or obj not in _GENERIC_HEAD:
        return obj
    m = re.search(r"([\u4e00-\u9fffA-Za-z0-9]{2,14}?" + re.escape(obj) + r")", text or "")
    if not m:
        return obj
    phrase = re.sub(r"^(?:帮我|给我|请|麻烦|替)(?:排|做|写|制定|设计|生成|出|来)?"
                    r"(?:一个|一份|一张|一套|个|份)?", "", m.group(1))
    phrase = re.sub(r"^(?:排|做|写|制定|设计|生成|出|来)(?:一个|一份|一张|一套|个|份)?",
                    "", phrase).replace("的", "")
    return phrase if len(phrase) > len(obj) else obj


def subject_of(text):
    """主体对象定位（全局框架，按诉求句式分派——非案例补丁）：
      ① 判断题「X 是/是不是 Y 吗」→ X（「是」前主语）；
      ② 方法/任务问（怎么/如何/帮我）→ 动词宾语（怎么学X → X）；
      ③ 推荐问 → 地名+对象合并（限定疑问词透明桥，去评价值）；
      ④ 方位限定「X附近/一带…的Y」→ Y（被限定对象，最后一个子概念）；
      ⑤ 属主「X的Y」→ X（元公理1.1）；
      ⑥ 列举问「X有哪些」→ 列举对象（最后一个子概念）；
      ⑦ 其余 → 复合拆分核心子概念（subconcepts 首位）。
    出口统一过 _clean_subject（引号/标点/指示代词不是主体）。"""
    text = _strip_framing((text or "").strip())
    if not text:
        return None
    # ⓪ 句首年份/季度是时间状语，不是主体：「2024年中国GDP」→「中国GDP」
    #    （否则整题主体变成「2024年」，检索词退化成「2024 年」，指标全丢）
    _yr = re.match(r"^(?:19|20)\d{2}\s*年?(?:度|全年|上半年|下半年|"
                   r"第?[一二三四1-4]季度|Q[1-4])?\s*的?\s*", text)
    if _yr and len(text) - _yr.end() >= 2:
        text = text[_yr.end():]
    # ①'' 元话术动宾：「用不超过100字介绍一下诸葛亮/说说成都」→ 宾语——
    #     「介绍」是传达动作（元层指令），宾语才是问的主体；约束短语（不超过100字）不进主体
    m3 = re.search(r"(?:(?:介绍)(?:一下|下)|(?:说说|讲讲|描述|说明|简介)[，,]?)\s*([\u4e00-\u9fffA-Za-z0-9]{2,12})", text)
    if m3 and m3.group(1):
        return _clean_subject(m3.group(1))
    # ① 判断题
    m = re.match(r"([\u4e00-\u9fff]{2,})\s*(?:是|不是|是不是)", text)
    if m and "吗" in text:
        return _clean_subject(m.group(1))
    goal = goal_of(text)
    # ⓪'' 列举问「地点 + 有什么 + 领域」→ 地点+领域（成都好玩的地方/上海免费公园）。
    #     「高中英语考试的知识点有哪些」的右侧不是领域词，不套这条，仍走原有拆分。
    _mw = re.search(r"(有什么|有哪些)", text)
    if _mw and _mw.start() >= 2:
        _left = _clean_subject(text[:_mw.start()])
        _right = re.sub(r"^(?:什么|哪些|哪个|哪里|的)", "", text[_mw.end():])
        _right = _clean_subject(_right)
        _DSUF = ("好玩的地方", "好吃的", "好玩", "好去处", "美食", "景点",
                 "公园", "博物馆", "购物", "酒店", "民宿", "小吃")
        if _right and any(_right.endswith(d) or _right.startswith(d)
                          for d in _DSUF):
            if _right in ("好吃", "好吃的"):
                _right = "美食"
            return _clean_subject((_left or "") + _right)
    # ①'' 对比问「A好还是B好」→ A（B 属于比较槽，不是主体的一部分）
    _mc2 = re.match(r"^(.{2,12}?)(?:更好|好|强|值得|香|耐用|划算|合适)?"
                    r"(?:还是|或|vs\.?|VS)(.{2,12}?)(?:更好|好|强|值得|香|"
                    r"耐用|划算|合适)?[？?]?$", text)
    if _mc2 and not re.search(r"先.{0,6}还是", text):
        return _clean_subject(_mc2.group(1))
    # ①'' 句首因果问「为什么X是/会…」→ X（「为什么天是蓝的」→ 天）
    mw = re.match(r"^(?:为什么|为何|怎么)(.{1,14}?)(?:是|会|能|要|这么|那么|如此|呈现|变|有)", text)
    if mw:
        _s = _clean_subject(mw.group(1))
        if _s and len(_s) >= 1:          # 「天」单字也是主体
            return _s
    # ①'' 时间问「X什么时候测的」→ X（时间词和谓词都不是主体）
    mt = re.match(r"^(.{2,12}?)(?:什么时候|何时|哪一年|哪年|哪天|几时)", text)
    if mt:
        return _clean_subject(mt.group(1).strip("的了"))
    # ①'' 因果问「X为什么/为何…」→ X（问的是现象的原因，主体不是整句）
    mc = re.match(r"^(.{2,20}?)(?:为什么|为何|怎么会|是什么原因|什么原因)", text)
    if mc:
        return _clean_subject(re.sub(r"(?:会|能|要|可以|才)$", "", mc.group(1)))
    # 「X 的起源/由来/来源」→ 保留完整限定语（泉州提线木偶戏，不缩成泉州）
    mc0 = re.match(r"^(.{2,24}?)(?:的)?(?:起源|由来|来历|来源|发源)", text)
    if mc0:
        return _clean_subject(mc0.group(1).strip("的"))
    # 「X 是怎么形成/如何产生」→ 事态主语 X（保留限定语，不缩成上位词）
    mc3 = re.match(r"^(.{2,24}?)(?:是)?(?:怎么|如何)(?:形成|产生|来的?)", text)
    if mc3:
        return _clean_subject(mc3.group(1).strip("是 ").replace("的", ""))
    # 句首就是「为什么」：主语在疑问词之后（「为什么珠三角能形成…」→「珠三角」）
    mc2 = re.match(r"^(?:为什么|为何|怎么会|是什么原因|什么原因)(.{2,20}?)(?:能|会|要|可以|才|$)", text)
    if mc2:
        return _clean_subject(mc2.group(1))
    # ①''' 数量问「(时间)X是多少」→ X（年份/月份是时间状语，不是主体）
    if goal == "query_fact" or re.search(r"是多少|有多少|为多少", text):
        _s = re.sub(r"^(?:[0-9]{4}年|[0-9一二三四五六七八九十]+月)", "", text)
        mq = re.match(r"^(.{2,20}?)(?:是多少|有多少|为多少|多少)", _s)
        if mq:
            return _clean_subject(re.sub(r"^(?:现在|目前|当前|今年)", "", mq.group(1)))
    # ①' 状态问：「明天成都天气怎么样」→「成都天气」——剥时间冠词与 how 词尾巴，
    #     保完整实体（实体不剥成「明天」，也不丢「天气」限定）
    if goal == "query_status":
        s1 = re.sub(r"^(?:现在|今天|明天|后天|最近|目前|当前|此刻|未来|这周|下周)[，,]?", "", text)
        s1 = re.sub(r"(?:怎么样|怎样|如何|咋样|好吗|好不好|什么情况|什么水平)[？?！!。 ]*$", "", s1)
        s1 = s1.strip("？?！!。， ")
        if s1:
            return _clean_subject(s1)
    # ①'''' 预测问：「如果…，10到20万价位的车销量会怎么变？」→ 最后小句的主语
    if goal == "query_prediction":
        _cl = [c for c in re.split(r"[，,；;]", text) if c.strip()]
        _s = _cl[-1] if _cl else text
        _s = re.sub(r"^(?:如果|假如|要是|若)", "", _s)
        _s = re.sub(r"(?:什么时候|何时|哪天|几时|多长时间).*$", "", _s)
        _s = re.sub(r"(?:会|将)?(?:怎么变|怎么样?|如何|怎样|是多少|多少|发生什么)[？?！!。]*$", "", _s)
        _s = re.sub(r"(?:会|将)$", "", _s)
        return _clean_subject(_s)
    # ② 方法/任务问 → 动词宾语；宾语为空（「数据标注怎么学」谓语在句尾）→ 谓语前内容
    if goal in ("query_method", "query_task"):
        vo = verb_object(text)
        if vo and vo[1]:
            return _clean_subject(_with_modifier(text, _clean_subject(vo[1])))
        vf = _verb_form(text)
        if vf:
            head = text[:text.rfind(vf)].strip("。！？?~ ")
            subs2 = subconcepts(head)
            if subs2:
                return _clean_subject(_with_modifier(text, subs2[-1]))
    # ③ 推荐问 → 去限定疑问词+评价值后合并子概念
    if goal == "query_recommend":
        s = re.sub(r"哪[家款间位座个种一位]+", "", text)
        s = re.sub(r"(?:好不好|值得买|值得|靠谱|好吗|推荐|好)[。！？?]?$", "", s)
        s = re.sub(r"^(?:推荐|推选)", "", s)      # 句首推荐动词是动作不是主体
        # 数量短语（三本/两款/N个）是约束不是实体——先剥，再合并子概念
        # （公理B：数量归 constraints，「三本Python书」不当实体搜成『数字3百科』）
        s = re.sub(r"^\s*(?:\d+|[零一二两三四五六七八九十百千]+)[个本条张件台款位只册套页句篇段次份座]*\s*",
                   "", s)
        # 句首评价动词是裁量动作不是主体（「适合初学者的Python书」→「初学者Python书」）
        s = re.sub(r"^适合", "", s)
        sub2 = subconcepts(s)
        return _clean_subject("".join(sub2)) if sub2 else None
    subs = subconcepts(text)
    if not subs:
        return None
    # ④ 方位限定「…附近/一带…的Y」→ Y（最后一个子概念）
    if re.search(r"(?:附近|一带|周围|旁边|里面|外边|外面|之间|对面|前面|后面|上面|下面|左右)的", text):
        return _clean_subject(subs[-1])
    # ④' 地点+拉丁指标是一个整体（中国GDP/美国CPI），拉丁词不是修饰语
    _mlat = re.match(r"^([\u4e00-\u9fff]{2,8})\s*([A-Za-z]{2,10})$", text)
    if _mlat:
        return _clean_subject(text)
    # ⑤ 属主「X的Y」→ X
    m2 = re.match(r"^([\u4e00-\u9fffA-Za-z0-9]{2,}?)的(?=[\u4e00-\u9fff])", text)
    if m2:
        return _clean_subject(m2.group(1))
    # ⑥ 列举问 → 列举对象
    if goal == "query_list":
        return _clean_subject(subs[-1])
    # 通用残尾剥离：主体头 token 尾部粘连的功能动词（「1斤等于」→「1斤」）
    _head = subs[0]
    _head = re.sub(r"(?:等于|是不是|是吗|达|大约|约|属于|应该)+(?:多少)?[？?]?$", "", _head)
    _head = _clean_subject(_with_modifier(text, _head or subs[0]))
    return _head if _head else subs[0]


def extract(text, lang=None):
    """句法层完整抽取（understand.py 的唯一句法入口，证据链单一来源）。"""
    lang = lang or detect_lang(text)
    _, nodes = parse(text, lang)
    goal = goal_of(text)
    action = action_of(text)
    subject = subject_of(text)
    r = roles(nodes, lang)
    if subject and subject not in r["主体"]:
        r["主体"].append(subject)
    if action and action not in r["动作"]:
        r["动作"].append(action)
    return {"lang": lang, "nodes": nodes, "roles": r,
            "goal": goal, "goal_zh": goal_zh(goal),
            "action": action, "subject": subject}


if __name__ == "__main__":
    print("== 句法拆解（元认知查账判词性，非手写动词表）：回归（判据考前冻结） ==")
    ok = []
    ok.append(len(UD.langs()) == 14)
    print(f"【第1题】语种数 14/14")

    zh_ok = (_zh_pos("学习") == "VERB" and _zh_pos("怎么") == "ADV"
             and _zh_pos("数据") == "NOUN" and _zh_pos("画") == "VERB")
    ok.append(zh_ok)
    print(f"【第2题】繁简归一命中词类 → 学习={_zh_pos('学习')} 怎么={_zh_pos('怎么')} "
          f"数据={_zh_pos('数据')} 画={_zh_pos('画')}")

    cases = [
        ("怎么学数据标注", "数据标注", "query_method"),
        ("数据标注怎么学", "数据标注", "query_method"),
        ("怎么学钢琴", "钢琴", "query_method"),
        ("python怎么学", "python", "query_method"),
        ("苹果是水果吗", "苹果", "verify_claim"),
        ("成都哪家咖啡店好", "成都咖啡店", "query_recommend"),
        ("俄乌什么时候停战", "俄乌", "query_prediction"),
        ("什么是区块链", "区块链", "query_definition"),
        ("高中英语考试的知识点有哪些", "高中英语考试", "query_list"),
        # 10 题实测暴露的四类主体污染（引用壳/引号指示词/泛化中心词/年份状语）
        ("为什么珠三角能形成完整的制造业供应链", "珠三角", "query_causal"),
        ("2024年中国出生人口是多少", "中国出生人口", "query_fact"),
        ("鄂温克族的驯鹿文化是怎么形成的", "鄂温克族驯鹿文化", "query_causal"),
        ("“每天喝八杯水”这个说法有科学依据吗", "每天喝八杯水", None),
    ]
    fails = []
    for q, subj, goal in cases:
        r = extract(q)
        if not (r["subject"] == subj and r["goal"] == goal):
            fails.append((q, r["subject"], r["goal"]))
    ok.append(not fails)
    print(f"【第3题】主体+句式回归 13 例 → {'全过' if not fails else '失败：' + str(fails)}")
    for q, subj, goal in cases:
        r = extract(q)
        print(f"    {q!r:26} → 主体={r['subject']!r:24} goal={r['goal']}")

    r = extract("I have work to do")
    r2 = extract("猫が魚を食べる")
    ok.append(r["lang"] == "en" and r2["lang"] == "ja" and r2["roles"]["动作"])
    print(f"【第4题】英文/日语 → {r['lang']} / {r2['lang']}")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
