"""
composer.py —— 纯符号文本生成器（内容计划→句子计划→语言实现，零模型）。

三步（符号 NLG 经典管线）：
  ① 内容计划：逐句打分。双模式动态阈值：
       on_demand（网搜 RAG）——语义判断用 soft_sim 分布重叠（右邻分布系数，
         判据线沿用宇宙常数：≥3/4 同类、≥1/2 近似即入榜），门槛动态=
         最优分×1/2，低门槛捞长尾；
       strict（文档/看图）——原高门槛不变：关键词命中≥1 才入榜。
  ② 句子计划：要点分类（定义/方法/提示/事实）+ 概念对齐（定义主语含问题词置顶）
     → 结构（总起→分点→补充→提醒）；近冗余剔除；标题滤。
  ③ 语言实现：压缩（剥来源/推广尾巴，只取第一句）+ 连接词模板拼装。
纪律：每个字都能溯源到语料——压缩只剪不造；结构是沙盘的话术模板。
"""
import re
from fractions import Fraction

import importlib.util as _ilu
import os as _os
_spec = _ilu.spec_from_file_location(
    "_soft_sim_emerge",
    _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
                  "emerge", "soft_sim.py"))
soft_sim = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(soft_sim)

_JUNK_TAIL = re.compile(
    r"(本文|文章来源|来源[:：]|作者|编辑|发布于|时间[:：]|出处|免责声明|责任|"
    r"广告|推广|订阅|关注|点击|查看更多|上一篇|下一篇|阅读原文|举报|App|APP)[:：，,].*$")
_LEAD = re.compile(r"^\s*[-·•*【\[]+\s*")

# 句法层（logic/structure.py）——显式按路径载入，规避 emerge/structure.py 同名遮蔽
_spec_st = _ilu.spec_from_file_location(
    "_structure_logic",
    _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
                  "logic", "structure.py"))
_structure = _ilu.module_from_spec(_spec_st)
_spec_st.loader.exec_module(_structure)
_STAT = re.compile(r"(浏览阅读|点赞|收藏|阅读量|评论数?|转发|粉丝|私信|下载|扫码)")


# 多语种框架模板（固定翻译，非神经网络；输出语言跟随输入语言）
# 只翻译「框架胶水话」（关于…/推理模式B/候选/这条是推演），内容句保持源语言。
_I18N = {
    "zh": {
        "about": "关于「{q}」：",
        "mode_b": "推理模式B（开放式推演创新——不判定绝对对错，按可行性排序，均为推演猜想未实证）：",
        "candidate": "候选{i}（可行性 {pct}%）：",
        "support": "支持证据：语料 {n} 句相关；缺陷：未经实证，可行性需按实际条件验证",
        "infer_tail": "（这条是推演，不是坐实的账面判定——你验证）",
    },
    "en": {
        "about": "Regarding {q}: ",
        "mode_b": "Reasoning mode B (open-ended inference — no absolute right/wrong, ranked by feasibility; all unverified hypotheses): ",
        "candidate": "Candidate {i} (feasibility {pct}%): ",
        "support": "Supporting evidence: {n} relevant sentences; limitation: unverified, feasibility depends on actual conditions",
        "infer_tail": " (This is inference, not a settled ledger judgment — please verify.)",
    },
    "es": {
        "about": "Sobre {q}: ",
        "mode_b": "Modo de razonamiento B (inferencia abierta — sin acierto/error absoluto, ordenado por viabilidad; todas son hipótesis no verificadas): ",
        "candidate": "Candidato {i} (viabilidad {pct}%): ",
        "support": "Evidencia de apoyo: {n} frases relevantes; limitación: no verificado, la viabilidad depende de condiciones reales",
        "infer_tail": " (Esto es inferencia, no un juicio asentado del libro mayor — por favor verifíquelo.)",
    },
    "fr": {
        "about": "À propos de {q} : ",
        "mode_b": "Mode de raisonnement B (inférence ouverte — sans vrai/faux absolu, classée par faisabilité ; toutes sont des hypothèses non vérifiées) : ",
        "candidate": "Candidat {i} (faisabilité {pct}%) : ",
        "support": "Preuves à l'appui : {n} phrases pertinentes ; limite : non vérifié, la faisabilité dépend des conditions réelles",
        "infer_tail": " (Ceci est une inférence, pas un jugement établi du registre — veuillez vérifier.)",
    },
    "de": {
        "about": "Über {q}: ",
        "mode_b": "Schlussfolgerungsmodus B (offene Inferenz — kein absolutes Richtig/Falsch, nach Machbarkeit geordnet; alles ungeprüfte Hypothesen): ",
        "candidate": "Kandidat {i} (Machbarkeit {pct}%): ",
        "support": "Unterstützende Evidenz: {n} relevante Sätze; Einschränkung: ungeprüft, Machbarkeit hängt von realen Bedingungen ab",
        "infer_tail": " (Dies ist eine Inferenz, kein festgeschriebenes Urteil des Registers — bitte prüfen.)",
    },
    "ja": {
        "about": "「{q}」について：",
        "mode_b": "推論モードB（オープンな推論——絶対的な正誤を判定せず、実現可能性で順位付け；すべて未検証の仮説）：",
        "candidate": "候補{i}（実現可能性 {pct}%）：",
        "support": "裏付け証拠：関連 {n} 文；限界：未検証、実現可能性は実際の条件に依存",
        "infer_tail": "（これは推論であり、帳簿の確定判断ではない——検証してください）",
    },
}


def _frame(lang, key, **kw):
    """多语种框架文字：取 lang 对应模板，未知语种回退 zh。"""
    return _I18N.get(lang, _I18N["zh"]).get(key, "").format(**kw)


def _detect_lang(text):
    """识别输入语言（复用 structure.detect_lang，未知回退 zh）。"""
    try:
        lang = _structure.detect_lang(text or "")
        return lang if lang in _I18N else "zh"
    except Exception:
        return "zh"


def compress(ln):
    """句子压缩：剥来源/推广/统计尾巴，保主干（只取第一句，署名/时间戳全剪）。
    返回 None=整句不要。"""
    t = re.sub(r"\s+", " ", str(ln)).strip()
    t = _LEAD.sub("", t)
    t = re.sub(r"^\d+[.、)]\s*", "", t)            # 列表序号剥掉（连接词自己会加）
    t = _JUNK_TAIL.sub("", t).strip(" ，,；;—-·|")
    if _STAT.search(t) and len(_STAT.sub("", t)) < 15:
        return None                                # 纯统计行
    if re.search(r"(如有侵权|请联系删除|免责声明|版权归原作者|禁止转载)", t):
        return None                                # 免责/版权套话，整句不要
    m = re.match(r"^(.{8,}?[。！？!?])", t)         # 只取第一句：署名/时间戳全剪
    if m:
        t = m.group(1)
    return t or None


_CLS_DEF = re.compile(r"(是指|称为|叫做|指的是|意思是)")
_CLS_METHOD = re.compile(r"(可以|建议|方法|怎么办|如何|试试|不妨|最好|要先|首先要|记得|尽量|第一步|首先|从.{1,4}(开始|入手|学起)|掌握|流程|步骤)")
_CLS_TIP = re.compile(r"(注意|避免|小心|警惕|谨防|不要|别 |切勿)")
_CONN = ("首先，", "其次，", "另外，", "再者，")


def classify(ln):
    if _CLS_DEF.search(ln):
        return "定义"
    if _CLS_METHOD.search(ln):
        return "方法"
    if _CLS_TIP.search(ln):
        return "提示"
    return "事实"


def _redundant(ln, picked):
    """近冗余：12 字头撞车或双向包含——转载/重排版/长短版互斥。"""
    key = ln[:12]
    return any(p[:12] == key or key in p or ln in p for p in picked)


def sem_sim(query, sentence):
    """语义软相似：问题字分布对句子的**包含系数** |Q∩S|/|Q|（Counter 重叠）。
    判据线沿用 emerge/soft_sim 宇宙常数：≥SAME(3/4) 同类、≥NEAR(1/2) 近似、
    on_demand 放宽档=动态（至少 1 个问题字命中，门槛随问题长度自适应）。"""
    from collections import Counter
    qx = Counter(c for c in str(query).replace(" ", "") if c not in "，。？？！! ")
    sx = Counter(str(sentence).replace(" ", ""))
    qn = sum(qx.values())
    if qn == 0:
        return Fraction(0)
    inter = sum(min(q, sx.get(c, 0)) for c, q in qx.items())
    return Fraction(inter, qn)


def _sem_ok(sem, mode, qn):
    if mode == "on_demand":
        # 动态档：至少 1 个问题字命中（语义捞长尾的底线——「褪黑素改善入睡」
        # 字面只含「眠」也是真答案）。离题句压制交给主体词加分制：类型加分
        # 只给含主体词的句子，离题句不加分自然沉底，不在此一刀切。
        return sem >= Fraction(1, max(qn, 1))
    return sem >= soft_sim.SAME                  # strict：同类线（3/4），高门槛不变


def score(ln, kws, pos, total, sem=None, mode="strict", qn=0, floor=None):
    """要点打分（精确有理数）。kws：dict {词: 权重}（首尾内容词×3，中间泛词×1）。
    strict：相关性地板——加权命中≥floor(默认3) 才入（文档/看图，原高门槛不变）。
    on_demand：动态阈值——sem_sim 语义判断（动态放宽档：至少 1 个问题字命中），
    加权命中加分。"""
    if isinstance(kws, dict):
        rel = sum(g for w, g in kws.items() if w in ln)
    else:
        rel = sum(1 for w in kws if w in ln)
    floor = floor if floor is not None else Fraction(3)
    complete = Fraction(1) if 12 <= len(ln) <= 90 else Fraction(1, 2)
    early = Fraction(total - pos, max(total, 1))
    if mode == "on_demand":
        # on_demand 只由语义档把关（动态放宽）；关键词地板是 strict 的机制
        if not _sem_ok(sem or Fraction(0), mode, qn):
            return Fraction(0)
        return Fraction(rel) + (sem or Fraction(0)) * 3 + complete + early
    if rel < floor:                             # strict：加权相关性地板不变
        return Fraction(0)
    return Fraction(rel) * 2 + complete + early


def _split_sents(ln):
    """长行切小句：按标点（。！？；）/长空格切——搜索摘要常无句号（口语空格分隔），
    不切则整段自我介绍混成一句，句子分类全废。每小句≥8字才算独立证据。"""
    t = str(ln)
    parts = re.split(r"[。！？；;]|\s{2,}", t)
    return [p.strip() for p in parts if len(p.strip()) >= 8]


def generate(q, corpus, kws, mode="strict", max_points=5, goal=None,推理模式="B"):
    """纯符号生成：切小句/压缩/标题滤 → 打分（双模式门槛）→ 动态阈值 → 冗余剔除
    → 概念对齐 → 分类分组 → 【业务公理驱动】回答结构 → 模板实现。
    元7：任务类型识别 + 回答结构搭建全部由业务公理驱动（axioms.json）；
    元8：公理缺失/置信不足 → 回退内置默认骨架 + 只出事实，不强行套框架。
    推理模式（元公理·信念传播模式切换）：
      A 事实核验 —— 收敛真假判定，输出单一判定+证据，无证据标缺口；
      B 开放式推演创新 —— 不判定绝对对错，并行多假说（各自置信/支持证据/
        缺陷），保留多方案；推演外推明示「猜想未实证」；
        只有强冲突证据才淘汰假说，弱矛盾仅降置信。"""
    q_tokens = str(q).replace(" ", "")
    mode_b = 推理模式 != "A"
    # 公理·时间锚（10 题实测）：问「2024年…」却拿「2025年…」的句子作答＝答非所问。
    # 问句带年份 → 优先只留含该年份的句子；一句都没有才保留全集（并如实标缺口）。
    _years = re.findall(r"(?:19|20)\d{2}", str(q or ""))
    if _years and corpus:
        _keep = [c for c in corpus if any(y in c for y in _years)]
        if _keep:
            corpus = _keep
    # 公理·指标锚：问「出生人口是多少」不能拿「死亡人口」的句子作答。
    # 问句有个明确指标 → 只留有该指标的句子；一条都没有就不硬答别的指标。
    _mm = re.search(r"([\u4e00-\u9fff]{2,8}?)(?:是多少|有多少|为多少|达到多少|共多少)", str(q or ""))
    if _mm and corpus:
        _metric = re.sub(r"^(?:[0-9]{4}年|年|现在|目前|当前|今年|去年|中国|我国|全国)+",
                         "", _mm.group(1))
        if len(_metric) >= 2:
            _mw = {_metric[i:i + 2] for i in range(len(_metric) - 1)}
            _mh = [c for c in corpus
                   if sum(1 for w in _mw if w in c) >= min(2, len(_mw))]
            if _mh:
                corpus = _mh
            else:
                return None
    # 公理装载（元7）：filter 过滤规则 / goal_order 顺序 / subject_boost 加分 / task_plan 槽位
    try:
        import axioms as AX
        _ax_filter = AX.match_goal("*")            # filter 公理（goal=*）
        _ax_order = AX.match_goal(goal) if goal else None
        if _ax_order and _ax_order.get("kind") != "goal_order":
            _ax_order = AX.match_goal(goal) if goal else None
    except Exception:
        _ax_filter = _ax_order = None
    # filter 公理 → 过滤正则（缺失回退内置默认=种子同款）
    _F_OPEN = _F_INC = None
    if _ax_filter and _ax_filter.get("kind") == "filter":
        for rule in _ax_filter["body"].get("rules", []):
            try:
                if rule["name"] == "opening":
                    _F_OPEN = re.compile(rule["re"])
                elif rule["name"] == "incomplete":
                    _F_INC = re.compile(rule["re"])
            except Exception:
                pass
    if _F_INC is None:
        _F_INC = re.compile(r"(在|的|了|是|和|与|及|或|把|被|对|从|向|到|于|给|让)$")
    if _F_OPEN is None:
        _F_OPEN = re.compile(r"(大家好|你们好|各位好).{0,10}(我是|我叫|我叫做)")
    # ① 切小句 + 压缩 + 标题滤（打分前剔，别让标题占阈值）
    cands, seen = [], set()
    for raw in corpus:
        for ln in _split_sents(raw) or [raw]:
            ln = compress(ln)
            if not ln or ln in seen:
                continue
            seen.add(ln)
            if "，" not in ln and "、" not in ln and not ln.endswith("。"):
                continue                  # 标题（无内部停顿、无句号收尾）
            # 公理过滤：句尾虚词悬空（截断碎句）+ 开场白第一人称自述
            if _F_INC.search(ln) or _F_OPEN.search(ln):
                continue
            # SEO 标签噪音剔除（主题无关通用）：含「#」的句/串是话题标签碎渣
            # （「就是诸葛亮#三国 #诸葛亮 #历史」），不是可引用的事实陈述
            if "#" in ln:
                continue
            cands.append(ln)
    # ② 打分（strict 关键词地板 / on_demand 动态语义档）
    total = len(cands)
    scored = []
    # 句子类型与 goal 的匹配加权（全局规则）：方法题里方法句是真答案，
    # 定义题里定义句是真答案——sem_sim 只看问题字覆盖率，会把「大家好我是
    # 数据标注姐」（含主体字）打得比「第一步：打基础」（无问题字面）还高。
    _GOAL_TYPE = {"query_method": "方法", "query_definition": "定义",
                  "verify_claim": "定义", "query_task": "方法"}
    want_type = _GOAL_TYPE.get(goal)
    # 主体词（与 web_search 质量闸同源）：类型加分只给「含主体词前2字」的句子——
    # 「清迈天灯节攻略」含「一个/攻略」高频字 sem 能过线，但不含主体词，不该当真答案
    subj2 = None
    try:
        s0 = _structure.extract(str(q))["subject"]
        if s0 and len(s0) >= 2:
            subj2 = s0[:2]
    except Exception:
        subj2 = None
    for i, ln in enumerate(cands):
        sem = sem_sim(q_tokens, ln) if mode == "on_demand" else None
        s = score(ln, kws, i, total, sem=sem, mode=mode, qn=len(q_tokens))
        if s > 0 and want_type and classify(ln) == want_type:
            if not subj2 or subj2 in ln:
                s += Fraction(2)             # 类型匹配 + 主体相关 → 真答案优先
        if s > 0:
            scored.append((s, ln))
    scored.sort(key=lambda z: (-z[0], z[1]))
    if not scored:
        return None
    # ③ 动态阈值：on_demand 只留 ≥ 最优分 1/2 的（长尾噪声出局）
    if mode == "on_demand":
        best = scored[0][0]
        scored = [(s, ln) for s, ln in scored if s >= best * Fraction(1, 2)]
    # ④ 冗余剔除 + 分组
    groups = {"定义": [], "方法": [], "提示": [], "事实": []}
    picked = []
    for _s, ln in scored:
        if _redundant(ln, picked):
            continue
        picked.append(ln)
        groups[classify(ln)].append(ln)
        if len(picked) >= max_points * 2:
            break
    # ⑤ 概念对齐：定义主语含问题词的置顶
    qset = set(q_tokens)
    groups["定义"].sort(key=lambda d: -sum(1 for ch in qset if ch in "".join(d)))
    # 句子计划 → 语言实现（按 goal 定优先级）
    # ===== 模式B【开放式推演创新】：并行多假说，不判定绝对对错 =====
    # 每个假说 = 主题相近的句簇：独立置信（可行性）+ 支持证据 + 缺陷；
    # 强冲突证据才淘汰（与正式常识/账面矛盾），弱矛盾仅降置信。
    # 任务类（query_task）走任务规划骨架（公理驱动），输出带模式B标注。
    # 方法题走 goal_order 公理输出（步骤序列），多假说留给更开放类（攻略/创意/探索）
    if mode_b and goal not in ("query_task", "query_method"):
        seeds = [ln for _, ln in scored]           # 已按分数降序
        hyps = []                                  # [{core, sents, conf}]
        for ln in seeds[:max_points * 3]:
            placed = False
            for h in hyps:
                if sem_sim(ln, h["core"]) >= Fraction(3, 10):   # 主题相近 → 同簇
                    h["sents"].append(ln)
                    placed = True
                    break
            if not placed and len(hyps) < 3:       # 保留最多 3 个并行假说
                hyps.append({"core": ln, "sents": [ln],
                             "conf": sem_sim(q_tokens, ln)})
        # 弱支撑候选闸（与 on_demand 动态阈值同基准 1/2）：问题词覆盖率过半的
        # 假说才入输出——单句弱相关（如「成都得名」句撞「定居」字面 33%）不该
        # 占候选位；全被刷掉 = 证据不足 → None，上层走诚实口径。
        hyps = [h for h in hyps if h["conf"] >= Fraction(1, 2)]
        if not hyps:
            return None
        lang = _detect_lang(str(q))
        seg = [_frame(lang, "mode_b")]
        for i, h in enumerate(hyps, 1):
            conf_pct = int(h["conf"] * 100)
            seg.append(_frame(lang, "candidate", i=i, pct=conf_pct))
            seg += [f"  · {s}" for s in h["sents"][:2]]
            seg.append(_frame(lang, "support", n=len(h["sents"])))
        head2 = _frame(lang, "about", q=q[:20]) if q else ""
        return head2 + "".join(p if p.endswith(("。", "！", "？", "：", "）", ".", "!", "?", ":")) else p + "。"
                               for p in seg)
    # 任务规划公理（task_plan）驱动（模式B 标注）：槽位正则/数量/前缀来自公理 body（元7）
    if goal == "query_task":
        axp = None
        try:
            import axioms as AX
            axp = AX.match_goal("query_task")
        except Exception:
            axp = None
        if axp and axp.get("body", {}).get("slots"):
            slots = axp["body"]["slots"]
            head_txt = axp["body"].get("head", "任务规划：")
            fb_note = axp["body"].get("fallback_note", "以下是要点")
        else:
            # 元8 兜底：公理缺失 → 内置默认（通用任务方案骨架，非旅游攻略专用）
            slots = [{"name": "目标", "re": r"(目标|定位|面向|用户|人群|场景|需求|要解决|目的是|核心诉求)", "take": 3, "prefix": "· 目标："},
                     {"name": "要素", "re": r"(功能|模块|内容|环节|组成|要素|包括|包含|具备|提供)", "take": 5, "prefix": "· 要素："},
                     {"name": "步骤", "re": r"(先|再|然后|接着|最后|第[一二三1-9]步|实施|落地|执行|流程|顺序)", "take": 3, "prefix": "· 步骤："},
                     {"name": "风险", "cls": "提示", "take": 2, "prefix": "· 风险："}]
            head_txt = "任务方案（按语料整理）："
            fb_note = "语料里没搜到相关要点，以下是要点"
        # 槽位抽句
        filled, used = {}, set()
        for slot in slots:
            name = slot["name"]
            if slot.get("cls"):
                vals = groups.get(slot["cls"], [])[:slot.get("take", 1)]
            else:
                pat = re.compile(slot["re"])
                vals = [ln for ln in picked if pat.search(ln) and ln not in used]
                not_in = slot.get("not_in")
                if not_in and not_in in filled:
                    vals = [ln for ln in vals if ln not in filled[not_in]]
                vals = vals[:slot.get("take", 3)]
            if vals:
                filled[name] = vals
                used.update(vals)
        if filled.get(slots[0]["name"]):
            seg = [f"推理模式B（开放式推演创新——方案为推演猜想，未实证，可行性你验证）：", head_txt]
            for slot in slots:
                for ln in filled.get(slot["name"], [])[:slot.get("take", 3)]:
                    seg.append(slot.get("prefix", "· ") + ln)
            head2 = f"关于「{q[:20]}」：" if q else ""
            return head2 + "".join(p if p.endswith(("。", "！", "？", "：")) else p + "。"
                                   for p in seg)
        # 首槽没料 → 子任务闭环：若语料里无任何有效要点（证据不足），
        # 返回 None 让上层回退学科方案框架（不硬编空答案/垃圾）；若有次要槽料，给要点。
        if not filled and not groups.get("方法"):
            return None
        seg = [f"任务方案（{fb_note}）："]
        seg += [f"· {ln}" for ln in groups.get("方法", [])[:3]]
        for slot in slots[1:]:
            for ln in filled.get(slot["name"], [])[:slot.get("take", 2)]:
                seg.append(slot.get("prefix", "· ") + ln)
        head2 = f"关于「{q[:20]}」：" if q else ""
        return head2 + "".join(p if p.endswith(("。", "！", "？", "：")) else p + "。"
                               for p in seg)
    # 方法/定义/判断题：输出顺序由 goal_order 公理驱动（元7）；缺失回退内置
    out = []
    conn = list(_CONN)
    ax_o = None
    try:
        import axioms as AX
        ax_o = AX.match_goal(goal) if goal else None
    except Exception:
        ax_o = None
    if ax_o and ax_o.get("kind") == "goal_order":
        order = ax_o["body"].get("order", ["定义", "方法", "事实", "提示"])
        group_take = ax_o["body"].get("take", {"方法": 3, "定义": 1, "事实": 2, "提示": 1})
    elif goal == "query_method":
        order = ["方法", "提示"]
        group_take = {"方法": 3, "定义": 1, "事实": 2, "提示": 1}
    elif goal in ("query_definition", "verify_claim"):
        order = (["事实", "定义", "方法", "提示"] if goal == "verify_claim"
                 else ["定义", "方法", "提示"])
        group_take = {"方法": 3, "定义": 1, "事实": 3, "提示": 1}
    else:
        order = ["定义", "方法", "事实", "提示"]
        group_take = {"方法": 3, "定义": 1, "事实": 2, "提示": 1}
    emitted = set()
    # 后置渲染（元公理）：模式A 事实核验 → 要点列表（禁止「首先/其次」句子堆叠）；
    # 模式B 推演 → 连接词自然段
    list_style = 推理模式 == "A"
    for gname in order:
        for m in groups[gname][:group_take[gname]]:
            if m in emitted:
                continue
            emitted.add(m)
            if gname == "提示":
                tip_body = re.sub(r"^(注意[:：]|注意|小心|警惕|切记)[:：]?", "", m).strip()
                out.append(("注意：" + tip_body) if tip_body else m)
            elif list_style:
                out.append("· " + m)               # 事实核验：要点列表
            else:
                glue = conn[min(len(out), len(conn) - 1)]
                out.append(m if m.startswith(("首先", "其次", "另外", "再者")) else glue + m)
    if not out:
        return None
    body = "".join(p if p.endswith(("。", "！", "？", "：", "）")) else p + "。" for p in out)
    # 相关性硬闸①：问「有没有X / 是不是X」时，X 必须在正文里
    try:
        _m = re.search(r"有没有(.{1,6})|是不是(.{1,6})", q or "")
        _x = (_m.group(1) or _m.group(2)) if _m else None
        if _x and _x not in body:
            return None
    except Exception:
        pass
    # 相关性硬闸②：**专有名词主语**（人名/地名）不在正文里 → 问的不是这件事
    try:
        _ex = _structure.extract(q) or {}
        _subj = _ex.get("subject")
        _nodes = _ex.get("nodes") or []
        _upos = next((n.get("upos") for n in _nodes if n.get("form") == _subj), None)
        if _subj and _upos == "PROPN" and _subj not in body:
            return None
    except Exception:
        pass
    # 相关性硬闸③：问句的核心名词不在正文里 → 视为没查到（别拿别的资料凑答案）
    try:
        _head = None
        for _n in (_structure.extract(q).get("nodes") or []):
            if _n.get("upos") in ("NOUN", "PROPN") and _n.get("form"):
                _head = _n["form"]
                break
        if _head and _head not in body and _head not in (
                "问题", "东西", "这个", "那个", "事情", "情况"):
            return None
    except Exception:
        pass
    head = f"关于「{q[:20]}」：" if q else "网上资料是这样说的："
    return head + body


if __name__ == "__main__":
    print("== 纯符号生成器：六题（判据考前冻结） ==")
    ok = []
    corpus = [
        "失眠是指无法入睡或无法保持睡眠状态，导致睡眠不足。",
        "经常失眠怎么办？医生提醒：这8种方法，助你改善睡眠！ 快乐的小大夫 发布于吉林",
        "浏览阅读1.3k次，点赞27次，收藏31次",
        "失眠的人睡前可以泡脚或喝温牛奶，避免摄入咖啡因。",
        "失眠的人注意睡前不要玩手机，屏幕蓝光会抑制褪黑素分泌。",
        "本文来自网络，如有侵权请联系删除",
    ]
    kws = {"失眠": 3, "睡眠": 3, "入睡": 3}
    # 1) strict：原高门槛
    g1 = generate("失眠怎么办", corpus, kws, mode="strict", goal="query_method", 推理模式="B")
    print(g1)
    ok.append(g1 is not None and "首先" in g1 and "注意" in g1)
    # 2) on_demand：动态阈值也能成话
    g2 = generate("失眠怎么调理", corpus, kws, mode="on_demand", goal="query_method", 推理模式="B")
    ok.append(g2 is not None)
    print(g2)
    # 3) on_demand 语义捞长尾：「褪黑素」句不含关键词「失眠怎么办」但语义近 → 入榜
    corpus3 = ["失眠怎么办",
               "褪黑素分泌不足会打乱睡眠节律，补充褪黑素可以改善入睡困难。",
               "长期眠不好的人，白天往往没精神，睡前少看手机能缓解。"]
    g3 = generate("失眠怎么办", corpus3, {"失眠": 3}, mode="on_demand", goal="query_method", 推理模式="B")
    strict3 = generate("失眠怎么办", corpus3, {"失眠": 3}, mode="strict", goal="query_method", 推理模式="B")
    ok.append(g3 is not None and "褪黑素" in g3)          # on_demand 捞回语义近句
    ok.append(strict3 is None or "褪黑素" not in strict3)  # strict 高门槛拒之
    print(f"on_demand 捞回褪黑素句：{g3 is not None and '褪黑素' in g3}；strict 拒之：{strict3 is None or '褪黑素' not in strict3}")
    # 4) 垃圾全剥
    ok.append(g1 is not None and "浏览阅读" not in g1 and "本文来自" not in g1)
    # 5) 概念对齐：定义主语含问题词置顶（失眠定义在第一句）
    ok.append(g1 is not None and g1.find("失眠是指") < 20)
    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


def infer(q, intent, facts=None):
    """意图推演（证据不足时）：按「诉求目标」给推演答案——不是表面词表匹配。
    goal 来自 intent（英文枚举 query_method 等）；主体 topic 来自句法层 subject
    （structure.extract），不是正则取首窗——「怎么学数据标注」点题「数据标注」，
    不点「怎么」。纪律：不出『我不会/我不编』；推演性质明示；账内沾边有料填进。"""
    low = str(q)
    # 主体：优先句法层 subject；回退 intent 里的 target_entity；再回退首窗
    try:
        topic = _structure.extract(low)["subject"]
    except Exception:
        topic = None
    topic = topic or (intent or {}).get("target_entity") or (intent or {}).get("entities")
    if isinstance(topic, list):
        topic = topic[0] if topic else None
    if not topic:
        m = re.findall(r"[\u4e00-\u9fff]{2,}", low)
        topic = (m[0][:2] if m else low[:8]).strip("的了呢吗")
    goal = (intent or {}).get("goal")
    # goal 归一化：intent.py 中文枚举（方法/定义…）↔ structure.py 英文（query_method…）
    _GOAL_ALIAS = {"定义": "query_definition", "列举": "query_list",
                   "推荐": "query_recommend", "方法": "query_method",
                   "预测": "query_prediction", "任务": "query_task",
                   "判断": "verify_claim", "因果": "query_causal",
                   "事实查询": "query_fact"}
    goal = _GOAL_ALIAS.get(goal, goal)
    if goal == "query_causal":
        # 因果推理模板（缺陷1）：原因→机制→结论，不是词义检索
        head = f"「{topic}」这个「为什么」，按因果链给你推："
        body = ("先分清直接原因和深层机制——现象背后往往有多层因果；"
                "账里证据够就按证据推，不够就明说哪一环待查。")
    elif goal == "query_definition":
        head = f"「{topic}」的定义："
        body = "得看它用在哪个领域（同一词不同域定义不同）；给我一句它的用法或领域，我帮你定准。"
    elif goal == "query_list":
        head = f"「{topic}」这类要列清单，我按通用框架给你推："
        body = "通常分基础、进阶、应用几大块——具体细目要查官方口径（考纲/教材/规范）。"
    elif goal == "query_recommend":
        head = f"「{topic}」这类推荐题，我按通用思路给你推："
        body = ("先定你的偏好（口味/环境/位置/预算），再看本地口碑和评分挑两三家试，"
                "别只看广告；具体哪家实时口碑最好，得查当下一手评价。")
    elif goal == "query_method":
        head = f"「{topic}」的方法题，我按通用步骤框架给你推："
        body = ("① 明确目标与准备（要达成什么、备什么材料/工具）；"
                "② 按顺序执行核心步骤（先做什么、再做什么、注意什么）；"
                "③ 验证与调整（结果对不对、哪里可改）。"
                "——具体做法步骤需联网核实，这里给的是通用框架，不是该主题的实操步骤。")
    elif goal == "query_prediction":
        head = f"「{topic}」这类预测题——准时间没人能给，我按事理给你推："
        body = "走向取决于当事各方的关键条件凑没凑齐；盯信号（谈判、局势变化）比盯日期靠谱。"
    elif goal == "query_task":
        head = "这是开放任务，我给你推推进路径："
        body = ("先拆小题：目标是什么、给谁用、要哪些功能、拿什么资源做——"
                "你把第一小题抛过来，我一题一题陪你推。")
    elif (intent or {}).get("kind") == "实时":
        head = "实时数据这会儿没取到。"
        body = ("我不拿旧数或常理冒充现在的数据（天气、行情这类数会变）；"
                "稍后再问我一次，或告诉我具体来源。")
    else:
        head = "账里没有现成答案，我按同类事理给你推："
        body = f"把「{low[:14]}」拆成你已经知道的部分，再类比你知道的相似事物推它的性质。"
    if facts:
        body += "账里沾边的：「" + "」、「".join(facts[:2]) + "」——可作参考。"
    lang = _detect_lang(low)
    return head + body + _frame(lang, "infer_tail")
