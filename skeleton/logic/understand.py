"""
understand.py —— 意图理解管线（可观测，五步，纯符号）。

字符流 → 句法拆解（structure.extract：谓语/主体/句式）→ 本体匹配 → 信念传播
→ Intent → 派发建议。

句法证据单一来源：structure.py 的 extract()（语言/节点/句式/动作谓语/主体对象）。
本文件只做语义层：本体匹配 + 信念传播 + Intent 组装 + 派发——不再自己正则剥词，
证据链不割裂。

对齐规格（以「数据标注怎么学」为例）：
  ① 句法拆解：谓语=learn、主体=数据标注、句式=query_method（来自 structure.extract）
  ② 本体匹配：数据标注 → 概念标签 null（找不到，节点保留）
  ③ 信念传播：候选1 具体实体方法问（9/10）、候选2 通用兜底（21/100）
  ④ Intent：{user_goal, target_entity, constraints, confidence, ambiguity}
  ⑤ 派发：本体有概念 → 内部整理；本体缺 → 联网子任务
"""
import re
from fractions import Fraction

import geobase
import udgrammar as UD

# 句法拆解（logic/structure.py）——显式按路径载入，规避 emerge/structure.py 同名遮蔽
import importlib.util as _ilu
import os as _os
_here = _os.path.dirname(_os.path.abspath(__file__))
_spec = _ilu.spec_from_file_location("_structure_logic",
                                     _os.path.join(_here, "structure.py"))
ST = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(ST)


def goal_of(text):
    """句式 → user_goal（复用句法层 structure.goal_of）。"""
    return ST.goal_of(text)


def action_of(text):
    """动作谓语 → 目标动作（复用句法层 structure.action_of，返回词形）。"""
    return ST.action_of(text)


def action_label(word):
    """动作词形 → 语义标签（learn/draw/search…），语义层职责。
    这不是词表补丁——词形已是句法层判定结果，这里只做语义归类供派发。"""
    if not word:
        return None
    m = {
        "学习": "learn", "学": "learn", "入门": "learn", "上手": "learn", "学会": "learn",
        "训练": "learn", "练": "learn",
        "画": "draw", "生成": "draw", "绘制": "draw",
        "查": "search", "搜": "search", "搜索": "search", "检索": "search",
        "教": "teach", "记住": "teach", "登记": "teach",
        "分析": "analyze", "解读": "analyze", "总结": "analyze", "理解": "analyze", "解释": "analyze",
        "做": "build", "写": "build", "搭": "build", "建": "build",
        "开发": "build", "设计": "build", "创建": "build",
        "办": "solve", "处理": "solve", "解决": "solve",
    }
    return m.get(word, m.get(ST._zhconv(word)) if hasattr(ST, "_zhconv") else None)


def ontology_lookup(entity):
    """本体匹配：实体 → 概念标签。查三类账，都查不到 → None（节点保留）。
    返回 (标签, 来源) 或 (None, None)。"""
    if not entity:
        return None, None
    # ① 地名账（geobase，48 万简体地名）
    try:
        if geobase.lookup(entity):
            return "地名", "geobase"
    except Exception:
        pass
    # ② UD 词形账（14 语，词 → 词性 UPOS）
    for lang in UD.langs():
        pos = UD.word_pos(lang, entity)
        if pos:
            return f"词形/{pos}", f"ud:{lang}"
    # ③ 自学账（grown_ledger，动态增补）
    try:
        import autolearn as AL
        for r in AL.load_ledger():
            if r.get("word") == entity:
                return r.get("cls", "概念"), "grown_ledger"
    except Exception:
        pass
    return None, None


def believe(text, ext=None):
    """信念传播：生成候选意图列表，各带置信（精确有理数）。
    句法证据来自 ext（structure.extract）；主体明确 → 候选1 高置信 9/10；
    候选2 通用兜底低置信 21/100。"""
    ext = ext or ST.extract(text)
    goal = ext["goal"]
    entity = ext["subject"]
    gz = ST.goal_zh(goal)
    candidates = []
    if entity:
        candidates.append(
            {"user_goal": goal or "query_method", "target_entity": entity,
             "constraints": [], "confidence": Fraction(9, 10), "ambiguity": False,
             "note": f"用户询问【{entity}】的{gz}"})
    # 候选2：通用兜底（不绑具体实体，置信低）
    candidates.append(
        {"user_goal": goal or "query_method", "target_entity": None,
         "constraints": [], "confidence": Fraction(21, 100), "ambiguity": False,
         "note": "通用" + gz})
    return candidates


def understand(text):
    """完整管线 → 可观测结构（拆解/本体/候选/Intent/派发）。
    句法证据全部来自 structure.extract（单一来源）。"""
    ext = ST.extract(text)
    goal = ext["goal"]
    action = ext["action"]
    entity = ext["subject"]
    # 任务问：主体应是宾语（「设计一个曲柄滑块机构」→「曲柄滑块机构」而非「设计」），
    # UD 账常把「设计」标 NOUN，subject_of 会误抽成「设计」
    if goal == "query_task":
        _te = _task_entity(text)
        if _te:
            entity = _te
    label, src = ontology_lookup(entity)
    candidates = believe(text, ext)
    # P0 意图句式分类校验 + 冲突裁决（句法拆解后、任务派发前强制执行）：
    #   产出结构命中 → 废弃定义候选，query_outcome 主意图（置信最高），
    #   target_entity 更新为 主体A+主体B+产出实体R（不再锁整短语）。
    _outcome_dec = {"actors": [], "outcome": None}
    _outcome_action = action
    try:
        import intent_check as IC
        _subs = ST.subconcepts(text)
        goal, _c, _note = IC.check(goal, action, _subs, subject=entity)
        has_outcome, _ha, _he = IC.outcome_signal(action, _subs)
        _outcome_action = _ha or action          # 产出动作优先（「生育」而非「结合」）
        _outcome_dec = IC.decompose_outcome(text, _outcome_action, _subs)
        candidates = IC.arbitrate(has_outcome, candidates,
                                  _outcome_dec["actors"], _outcome_dec["outcome"])
    except Exception:
        pass
    # 派发建议：query_outcome 优先（事件结果必须联网检索因果）；否则本体有概念 → 内部整理；本体缺 → 联网
    if goal == "query_outcome":
        # P0 公理：query_outcome 检索任务组装（A+B+P+R 全部要素，不复用原问句短句）
        try:
            import outcome_retrieval as OR
            _act = _outcome_dec.get("actors") or []
            _a = _act[0] if len(_act) > 0 else None
            _b = _act[1] if len(_act) > 1 else None
            _qq = OR.build_outcome_query(_a, _b, _outcome_action, _outcome_dec.get("outcome"))
        except Exception:
            _qq = f"{entity}{_query_suffix(goal)}"
        dispatch = {"route": "web",
                    "note": f"事件结果查询，联网子任务：{_qq}",
                    "query": _qq}
    elif label:
        dispatch = {"route": "internal",
                    "note": f"本体有「{entity}」概念（{label}），沙盘内部整理",
                    "query": entity}
    else:
        _wq = _web_query(text, goal, entity)
        dispatch = {"route": "web",
                    "note": f"本体缺「{entity}」资料，联网子任务：{_wq}",
                    "query": _wq}
    return {
        "syntax": {"lang": ext["lang"], "nodes": ext["nodes"], "roles": ext["roles"],
                   "action": action, "action_label": action_label(action),
                   "subject": entity, "goal": goal,
                   "sentence_type": ST.goal_zh(goal)},
        "ontology": {"entity": entity, "label": label, "source": src},
        "belief": candidates,
        "intent": candidates[0],
        "dispatch": dispatch,
    }


def _web_query(text, goal, entity):
    """本体缺料时的联网检索语。方法问用问题自身的疑问短语（怎么办/怎么学/
    怎样提高…）——检索语按用户问法来，不外加强制重写：旧「怎么入门学习」
    固定后缀把「肚子疼怎么办」重写成 0 召回的垃圾串（「肚子疼怎么入门学习」）。"""
    # 检索式规划优先：审计里的「联网子任务」必须与实际检索词一致
    # （此前显示「成都好玩的地方怎么选」，实际搜的是「成都 旅游景点」）
    try:
        import query_plan as _QP
        _plan = _QP.plan(text, subject=entity)
        if _plan:
            return _plan[0]
    except Exception:
        pass
    if goal == "query_method":
        _m = re.search(r"(?:怎么|怎样|如何)[^？?！!，。]{0,6}", text or "")
        if _m and entity and entity in (text or "") and text.index(entity) < _m.start():
            return f"{entity}{_m.group(0)}"          # 主体+自身疑问短语（语序不变）
        _pref = re.sub(r"^(?:你|请|麻烦|帮我|您好?)[，,]?", "", (text or "").strip())
        _pref = re.sub(r"[？?！!。]+$", "", _pref).strip()
        return _pref or (entity or text)
    return f"{entity}{_query_suffix(goal)}"


def _query_suffix(goal):
    return {"query_method": "怎么入门学习", "query_definition": "是什么",
            "query_list": "有哪些", "query_recommend": "怎么选",
            "query_prediction": "什么时候", "query_task": "方案/策划",
            "verify_claim": "是不是", "query_status": ""}.get(goal, "")


# 任务动词（UD 账常把「设计」标 NOUN，subject_of 会误抽成「设计」）
_TASK_VERBS = ("设计", "搭建", "生成", "策划", "规划", "制作", "编写", "创建",
               "制定", "做", "写", "画", "建")


def _task_entity(text):
    """任务问的主体：剥掉任务动词（设计/做/写/画/策划…）+ 量词 → 宾语。
    「设计一个曲柄滑块机构」→「曲柄滑块机构」（而非「设计」）。"""
    for tv in sorted(_TASK_VERBS, key=len, reverse=True):
        idx = text.find(tv)
        if idx < 0:
            continue
        tail = text[idx + len(tv):].strip()
        tail = re.sub(r"^(?:一个|一张|一座|一份|一条|一本|一只|一台|一件|个|张|座|份|条|本|只|台|件)",
                      "", tail)
        tail = tail.strip("的了吗呢吧啊呀嘛啦哦，。！？? ")
        if tail:
            return tail
    return None


if __name__ == "__main__":
    print("== 意图理解管线（五步）：六题（判据考前冻结） ==")
    ok = []

    r = understand("怎么学数据标注")
    print("【第1题】怎么学数据标注（动作在前，语序变了也拿得到）")
    print(f"  拆解: 谓语={r['syntax']['action']} 主体={r['syntax']['subject']} "
          f"句式={r['syntax']['sentence_type']}")
    print(f"  本体: {r['ontology']}")
    print(f"  候选: {[(c['note'], str(c['confidence'])) for c in r['belief']]}")
    print(f"  Intent: {r['intent']}")
    print(f"  派发: {r['dispatch']}")
    ok.append(r["syntax"]["action_label"] == "learn"
              and r["syntax"]["subject"] == "数据标注"
              and r["syntax"]["goal"] == "query_method")

    r = understand("数据标注怎么学")
    ok.append(r["syntax"]["subject"] == "数据标注" and r["syntax"]["action_label"] == "learn")
    print(f"\n【第2题】数据标注怎么学（动作在后）→ 主体={r['syntax']['subject']} 动作={r['syntax']['action_label']}")

    r = understand("怎么学数据分析")
    ok.append(r["syntax"]["subject"] == "数据分析" and r["syntax"]["action_label"] == "learn")
    print(f"【第3题】怎么学数据分析（分析=名词复合）→ 主体={r['syntax']['subject']} 动作={r['syntax']['action_label']}")

    r = understand("苹果是水果吗")
    ok.append(r["intent"]["user_goal"] == "verify_claim" and r["syntax"]["subject"] == "苹果")
    print(f"【第4题】苹果是水果吗 → {r['intent']['user_goal']} 主体={r['syntax']['subject']}")

    r = understand("成都哪家咖啡店好")
    ok.append(r["intent"]["user_goal"] == "query_recommend" and r["syntax"]["subject"] == "成都咖啡店")
    print(f"【第5题】成都哪家咖啡店好 → {r['intent']['user_goal']} 主体={r['syntax']['subject']}")

    r = understand("数据标注怎么学")
    c = r["intent"]
    ok.append(c["confidence"] == Fraction(9, 10) and c["ambiguity"] is False)
    print(f"【第6题】置信/歧义 → {c['confidence']} 歧义={c['ambiguity']}")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/6 ==")
    print(f"PASS {n}/6" if n == len(ok) else "FAIL")
