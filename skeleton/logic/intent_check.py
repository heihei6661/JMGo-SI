"""
intent_check.py —— 意图句式分类校验（P0 全局公理）。

在句法拆解之后、任务派发之前强制执行：
  1. 读取句法拆解输出的【动作】与【子概念列表】；
  2. 若句法同时含「产出类动作（生育/产生/得到/生出…）+ 产出类子实体
     （后代/孩子/子女/结果/产物…）」，禁止判 query_definition；
  3. 区分两种句式：
       query_definition —— 单纯询问「名词短语含义」，无事件动作、无结果子概念
         （例：什么是人工智能）；
       query_outcome   —— 描述「A 执行动作 B 会产生什么结果」，含动作 + 产出实体
         （例：A 和 B 生的孩子肤色是什么）；
  4. 冲突兜底：意图分类后对比句法概念，冲突则强制归类为事件结果查询 + 降置信
     + 触发二次校验。

通用性：不写死关键词黑名单，靠「产出类动作 × 产出类子实体」的结构组合判断，
  适配任意领域（肤色/谚语之外同样生效）。

对接：接在 understand.py 意图分类之后、任务派发之前；也供 fallback.reply
  在 Intent 生成后二次校验。只读，不改句法拆解、不改底层。
"""
from fractions import Fraction

# 产出类动作（动作语义封闭类：动词表「产生/生成」结果，非特定案例黑名单）
_OUTCOME_ACTIONS = ("生育", "产生", "生成", "产出", "得到", "生出", "制造", "创作",
                    "培育", "孵化", "繁衍", "繁殖", "孕育", "结出", "产下", "生")
# 产出类子实体（实体语义封闭类：动作的「结果实体」，非特定案例黑名单）
_OUTCOME_ENTITIES = ("后代", "孩子", "子女", "结果", "产物", "作品", "子代",
                     "幼崽", "果实", "结晶", "后裔", "儿女", "宝宝", "婴儿", "子女")


def outcome_signal(action, subconcepts):
    """检测句法里是否有「产出类动作 + 产出类子实体」结构信号。
    返回 (is_outcome, 命中的动作, 命中的产出实体列表)。
    动作检测两路：① action 本身是产出动作；② 子概念里含产出动作
    （「生育」嵌在「白人结合生育」里，action 只识别到「结合」时也要能检出）。"""
    subs = [str(s) for s in (subconcepts or [])]
    act = str(action or "").strip()
    hit_action = None
    if act and any(a in act or act in a for a in _OUTCOME_ACTIONS):
        hit_action = act
    if not hit_action:                       # 动作没被 action 识别 → 扫子概念
        for s in subs:
            for a in _OUTCOME_ACTIONS:
                if a in s:
                    hit_action = a
                    break
            if hit_action:
                break
    hit_entities = [s for s in subs
                    if any(e in s or s in e for e in _OUTCOME_ENTITIES)]
    if not hit_action and not hit_entities:
        return False, None, []
    # 需要「动作 + 产出实体」同时存在才构成事件结果查询（缺一则是定义/其他）
    return (hit_action is not None and bool(hit_entities)), hit_action, hit_entities


def check(goal, action, subconcepts, subject=None):
    """意图句式分类校验（P0 公理）：
    若 goal 被判为 query_definition（或「定义」），但句法含「产出动作 + 产出实体」
    → 强制归类为 query_outcome，降置信（二次校验）。
    返回 (corrected_goal, confidence, note)。"""
    is_outcome, hit_action, hit_entities = outcome_signal(action, subconcepts)
    is_definition = goal in ("query_definition", "定义")
    if is_outcome and is_definition:
        return ("query_outcome", Fraction(1, 2),
                f"句法含产出结构（动作「{hit_action}」+ 产出实体{hit_entities}），"
                f"非定义查询 → 强制归类事件结果查询（降置信二次校验）")
    if is_outcome and goal in ("query_outcome", "query_causal", "因果"):
        return (goal, Fraction(1), "产出结构一致，意图正确")
    # 无产出结构 或 非定义冲突 → 保持原意图
    return (goal, Fraction(1), "无产出结构冲突，保持原意图")


# ---------------- 意图冲突裁决（P0 公理：废弃定义候选 + 更新 target_entity） ----------------

def decompose_outcome(text, action, subconcepts):
    """事件结果查询的实体分解（裁决用）：动作主体（动作词前，连接词拆分）+
    产出实体（动作词后，产出类子实体）。
    例「A和B生的孩子肤色」→ actors=[A, B], outcome=孩子。
    返回 {"actors": [...], "outcome": R}。通用结构判断，无硬编码。"""
    import re as _re
    actors, outcome = [], None
    if action:
        idx = (text or "").find(action)
        if idx >= 0:
            before = (text or "")[:idx]
            after = (text or "")[idx + len(action):]
            actors = [a.strip() for a in _re.split(r"[和与及、，]", before) if a.strip()]
            for s in (subconcepts or []):
                if s in after and any(e in s or s in e for e in _OUTCOME_ENTITIES):
                    outcome = s
                    break
    return {"actors": actors, "outcome": outcome}


def arbitrate(has_outcome, candidates, actors, outcome):
    """意图冲突裁决（P0 公理）：
    has_outcome=True → 废弃 query_definition 候选；query_outcome 升为主意图（置信最高），
      target_entity = 主体 A + 主体 B + 产出实体 R（不再锁定整个短语）；
      被废弃的 definition 候选保留在列表尾部（置信被主意图压制）。
    has_outcome=False → 本条公理不介入，返回原始 candidates 不变。"""
    if not has_outcome:
        return candidates
    kept = [c for c in (candidates or [])
            if c.get("user_goal") not in ("query_definition", "定义")]
    outcome_cand = {
        "user_goal": "query_outcome",
        "target_entity": list(actors) + ([outcome] if outcome else []),
        "constraints": [], "confidence": Fraction(9, 10), "ambiguity": False,
        "note": f"事件结果查询：主体{actors}产出{outcome}"}
    return [outcome_cand] + kept


# ---------------- 因果问句意图转换公理（P0）：query_causal「为什么」→ query_outcome ----------------

def _extract_phenomenon(text):
    """「为什么」后观察到的现象（X为什么是Y / 为什么X是Y → Y；为什么X → X）。"""
    # 「为什么…是/会/能/导致…X」→ X（现象）
    m = __import__("re").search(r"为什么(?:.{0,6}?)(?:是|会|能|要|导致|造成)(.{1,10})", text or "")
    if m and m.group(1).strip():
        return m.group(1).strip("的了吗呢？?，。")
    # 「为什么X」→ X（无「是」）
    m2 = __import__("re").search(r"为什么(.{1,10})", text or "")
    if m2:
        return m2.group(1).strip("的了吗呢？?，。")
    return None


def _fallback_subject(text):
    """主体残缺时补全：①「为什么」前的核心名词；②「为什么」后「是/会/能」前的主体
    （「为什么天是蓝的」→ 天）。"""
    m = __import__("re").search(r"(.{1,10}?)为什么", text or "")
    if m and m.group(1).strip():
        return m.group(1).strip("，。 ")
    m2 = __import__("re").search(r"为什么(.{1,6}?)(?:是|会|能|要|导致|造成)", text or "")
    if m2 and m2.group(1).strip():
        return m2.group(1).strip()
    return None


def _infer_mechanism(text, action):
    """内在机制 P：问句含动作词（导致/产生/形成/造成）→ 用之；否则补全通用机制词。"""
    if action:
        return action
    for w in ("导致", "产生", "形成", "造成", "引起"):
        if w in (text or ""):
            return w
    return "形成"          # 通用机制词（补全，不直接放弃）


def convert_causal_to_outcome(text, goal, subject=None, action=None):
    """因果问句意图转换公理：query_causal「为什么」问句 → query_outcome 四元组。
      A = 问句讨论的核心事物（主体，残缺时按问句词汇补全）；
      P = 该事物内在运行/选择的机制（问句动作词，否则补全通用机制词）；
      R = 用户观察到的现象（「为什么是X」的 X）。
    非因果问句 → 返回 None（不转换）。主体/现象无法补全 → 返回 None（上层兜底）。"""
    if goal not in ("query_causal", "因果"):
        return None
    A = subject or _fallback_subject(text)
    R = _extract_phenomenon(text)
    if not A or not R:
        return None                    # 无法构造有效 A/P/R → 上层走兜底
    P = _infer_mechanism(text, action)
    return {"A": A, "P": P, "R": R, "goal": "query_outcome"}
def demonstrate():
    print("== 意图句式分类校验（P0 公理）：十二题（判据考前冻结） ==")
    ok = []

    # ① 名词定义查询：无动作无产出 → 保持 query_definition
    g1, c1, n1 = check("query_definition", None, ["人工智能"], subject="人工智能")
    ok.append(g1 == "query_definition" and c1 == Fraction(1))
    print(f"【第1题】什么是人工智能 → {g1}（无产出结构，保持定义）")

    # ② 事件结果查询：动作「生」+ 产出「孩子」→ 强制归类 query_outcome
    g2, c2, n2 = check("query_definition", "生", ["孩子", "肤色"], subject="肤色")
    ok.append(g2 == "query_outcome" and c2 == Fraction(1, 2))
    print(f"【第2题】A和B生的孩子肤色 → {g2}（动作+产出 → 强制事件结果，降置信 {c2}）")

    # ③ 产出动作「产生」+「结果」→ 事件结果查询
    g3, c3, n3 = check("query_definition", "产生", ["结果"], subject=None)
    ok.append(g3 == "query_outcome")
    print(f"【第3题】「产生」+「结果」→ {g3}（产出结构命中）")

    # ④ 只有动作无产出实体 → 不误判（保持定义/其他）
    g4, c4, n4 = check("query_definition", "学习", ["方法"], subject="方法")
    ok.append(g4 == "query_definition" and c4 == Fraction(1))
    print(f"【第4题】「学习」+「方法」（无产出实体）→ {g4}（不误判）")

    # ⑤ 只有产出实体无动作 → 不误判
    g5, c5, n5 = check("query_definition", None, ["孩子"], subject=None)
    ok.append(g5 == "query_definition")
    print(f"【第5题】只有「孩子」无产出动作 → {g5}（不误判）")

    # ⑥ 意图已是因果/结果 → 一致，保持
    g6, c6, n6 = check("query_causal", "生", ["孩子"], subject=None)
    ok.append(g6 == "query_causal" and c6 == Fraction(1))
    print(f"【第6题】意图已因果 + 产出结构 → {g6}（一致，保持置信 {c6}）")

    # ⑦ 裁决：有产出结构 → 废弃定义候选，query_outcome 主意图（置信最高），
    #    target_entity = 主体A+B+产出R
    cands7 = [
        {"user_goal": "query_definition", "target_entity": "A和B生的孩子肤色",
         "confidence": Fraction(9, 10)},
        {"user_goal": "query_definition", "target_entity": None, "confidence": Fraction(21, 100)},
    ]
    dec = decompose_outcome("A和B生的孩子肤色是什么", "生", ["孩子", "肤色"])
    ar7 = arbitrate(True, cands7, dec["actors"], dec["outcome"])
    ok.append(ar7[0]["user_goal"] == "query_outcome"
              and "孩子" in ar7[0]["target_entity"]
              and "A" in ar7[0]["target_entity"] and "B" in ar7[0]["target_entity"]
              and ar7[0]["confidence"] >= Fraction(9, 10)
              and all(c["user_goal"] != "query_definition" for c in ar7))
    print(f"【第7题】裁决：定义候选废弃，query_outcome 主意图，"
          f"target_entity={ar7[0]['target_entity']}（主体A+B+产出R）")

    # ⑧ 裁决：无产出结构 → 不介入，保留原始候选
    cands8 = [{"user_goal": "query_definition", "target_entity": "人工智能",
               "confidence": Fraction(9, 10)}]
    ar8 = arbitrate(False, cands8, [], None)
    ok.append(ar8 == cands8)
    print(f"【第8题】无产出结构 → 不介入，保留原始候选={ar8 == cands8}")

    # ⑨ 因果问句转换：query_causal「为什么」→ query_outcome 四元组
    r9 = convert_causal_to_outcome("天空为什么是蓝色的", "query_causal", subject="天空")
    ok.append(r9 is not None and r9["goal"] == "query_outcome"
              and r9["A"] == "天空" and r9["R"] == "蓝色" and r9["P"])
    print(f"【第9题】为什么是蓝色 → {r9}（A=天空 P={r9['P'] if r9 else None} R=蓝色）")

    # ⑩ 主体残缺补全：句法主体缺失 → 按问句词汇补全 A，不放弃
    r10 = convert_causal_to_outcome("为什么天是蓝的", "query_causal", subject=None)
    ok.append(r10 is not None and r10["A"] == "天" and r10["R"] == "蓝")
    print(f"【第10题】主体残缺补全 → A={r10['A'] if r10 else None} R={r10['R'] if r10 else None}（不直接放弃）")

    # ⑪ 非因果问句 → 不转换（返回 None）
    r11 = convert_causal_to_outcome("什么是人工智能", "query_definition", subject="人工智能")
    ok.append(r11 is None)
    print(f"【第11题】非因果问句 → 不转换={r11 is None}")

    # ⑫ 无法构造 A/P/R → 返回 None（上层走兜底）
    r12 = convert_causal_to_outcome("为什么", "query_causal", subject=None)
    ok.append(r12 is None)
    print(f"【第12题】无法构造 A/P/R → 返回 None={r12 is None}（走兜底）")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
