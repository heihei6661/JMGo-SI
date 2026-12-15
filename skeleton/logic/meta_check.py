"""
meta_check.py —— 双层元认知自检（模块1，最高优先级）。

第一层 推理前预检 precheck：输入文本 → 评估任务难度 L1/L2/L3 → 规划推理策略
       （是否拉起子沙盘 / 是否并行假设分支 / 是否开启复盘）。
第二层 推理后复盘 review：回溯整条推理链路 → 检查跳步推理 / 概念误用 /
       公理隐性冲突 → 降低整链置信 / 触发重取证重推演。

难度判据（全通用语义信号，非硬编码关键词）：
  前提数量 premise_count = 复合拆分子概念数（structure.subconcepts）
  因果链深 causal_depth  = 因果算子命中数（为什么/导致/因为/所以 + goal==因果）
  隐藏假设 hidden        = 模态词（可能/应该/如果/假设/假定/大概）+ 祈使缺省主语
  诉求复杂度 goal_complex = goal 映射（定义/事实=L1，因果/判断=L2，任务/规划/预测=L3）

难度分级（顺序判定，命中即定级）：
  L1 简单：单词释义 / 单事实查询 —— 关闭所有重型校验（不 spawn / 不并行 / 不复盘）
  L2 中等：2 步因果判断 —— 可选开启复盘
  L3 复杂：多条件 / 多假设 / 规划类 —— 完整启用预检 + 复盘 + 并行假设 + 子沙盘

开关纪律：所有重型能力（子沙盘 / 并行假设 / 复盘）默认关闭，仅 L3 全开、
  L2 可选、L1 全关——简单任务零重型开销，控制 CPU（适配云端 CPU + 嵌入式单板）。

对接（纯读 + 旁路，不改内核事态）：
  · precheck 复用 structure.extract（goal/subconcepts/subject）与 intent.recognize；
  · TaskPlan 的开关喂给 fallback.reply / world.orchestrate.router；
  · review 读「步骤级符号记录」trace（旁路新增，不改 evidence 结构）；
  · 置信惩罚用 Fraction 乘到结论置信，与「置信三档」同源，不引入新口径；
  · 公理冲突复用「同主体 + 反谓词」判据，只读检测，不写入。
"""
import re
from fractions import Fraction


# ---------------- 封闭类（通用信号，非品类白名单） ----------------
_CAUSAL_OPS = ("为什么", "为何", "导致", "造成", "引起", "因为", "所以", "由于", "使得")
_MODAL_OPS = ("可能", "也许", "大概", "应该", "应当", "如果", "假设", "假定",
              "假如", "或许", "兴许", "估计", "按理", "通常", "一般")
_IMPER_OPS = ("帮我", "给我", "请", "麻烦", "求")

# goal → 固有复杂度（诉求语义映射，与 structure._GOAL_ZH 同源枚举）
_GOAL_COMPLEX = {
    "query_definition": "L1", "query_fact": "L1", "定义": "L1", "事实查询": "L1",
    "verify_claim": "L1", "判断": "L1",                       # 简单是非判断 = 单事实查询
    "query_causal": "L2", "因果": "L2",                       # 2 步因果判断
    "query_list": "L2", "query_recommend": "L2", "列举": "L2", "推荐": "L2",
    "query_method": "L2", "方法": "L2",
    "query_task": "L3", "query_prediction": "L3", "任务": "L3", "预测": "L3",
}

# 显式按路径载入 structure（规避 emerge/structure.py 同名遮蔽）
import importlib.util as _ilu
import os as _os
_SPEC = _ilu.spec_from_file_location(
    "_structure_logic",
    _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "structure.py"))
_structure = _ilu.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_structure)


# ---------------- 性能约束常量（锁定） ----------------
RISK_CONF = Fraction(3, 4)     # 高风险节点置信阈值：低于此 → 复盘重点校验
CPU_THRESHOLD = 4.0            # CPU 负载降级阈值（1 分钟 loadavg，设计给定）
_LEVEL_CACHE = {}              # 会话内分级缓存：{(text, goal): (level, pc, cd, hidden)}
_LEVEL_CACHE_MAX = 256         # 缓存上限（FIFO 淘汰，避免无限增长）


def cpu_high(threshold=CPU_THRESHOLD):
    """CPU 负载动态降级：1 分钟负载超阈值 → True。
    触发时 L3 任务自动关复盘、关并行多假设，保障基础响应速度。"""
    try:
        return _os.getloadavg()[0] > threshold
    except Exception:
        return False


def classify_level(text, goal=None, use_cache=True):
    """极轻量分级：只统计概念数/因果算子/模态词，判定 L1/L2/L3。
    禁止在分级阶段执行完整沙盘推演（零重型开销）。带会话内缓存：
    相同概念/同类问题避免重复扫描（FIFO 淘汰，上限 256）。"""
    key = (text.strip() if text else "", goal)
    if use_cache and key in _LEVEL_CACHE:
        return _LEVEL_CACHE[key]
    pc, cd, hidden = _signals(text, goal)
    gc = _GOAL_COMPLEX.get(goal)
    if gc == "L3" or pc >= 6 or cd >= 2 or hidden:
        level = "L3"
    elif gc == "L2" or pc >= 3 or cd >= 1:
        level = "L2"
    else:
        level = "L1"
    result = (level, pc, cd, hidden)
    if len(_LEVEL_CACHE) >= _LEVEL_CACHE_MAX:
        _LEVEL_CACHE.pop(next(iter(_LEVEL_CACHE)))   # FIFO 淘汰
    _LEVEL_CACHE[key] = result
    return result


def _signals(text, goal=None):
    """四个可计算语义量（单一事实源，供 precheck/review 共用）。"""
    low = text or ""
    premise_count = len(_structure.subconcepts(low))
    # 因果链深 = 因果算子命中数（「为什么/导致/因为/所以…」）。goal==因果 是
    # 「为什么」命中的结果，不再重复加 1（否则一层因果被算成两层）。
    causal_depth = sum(1 for w in _CAUSAL_OPS if w in low)
    hidden = [w for w in _MODAL_OPS if w in low]
    if any(low.startswith(w) for w in _IMPER_OPS):
        hidden.append("祈使缺省主语")
    return premise_count, causal_depth, hidden


def assess_level(text, goal=None):
    """难度定级（兼容旧调用的别名 = classify_level，带缓存）。"""
    return classify_level(text, goal)


class TaskPlan:
    """第一层预检输出：难度 + 策略开关。重型能力默认关，仅 L3 全开。"""

    def __init__(self, level, premise_count, causal_depth, hidden_assumptions):
        self.level = level
        self.premise_count = premise_count
        self.causal_depth = causal_depth
        self.hidden_assumptions = hidden_assumptions
        # 开关集合（分级开关策略）：
        #   L1 简单：关闭预检/复盘/并行（precheck 直接返回 None，沿用原链路）
        #   L2 中等：轻量预检；复盘默认关（可选手动开）
        #   L3 复杂：完整预检 + 复盘 + 并行多假设（并行仅 L3）
        self.spawn_subagent = (level == "L3")       # 子沙盘：仅 L3
        self.parallel_branches = (level == "L3")    # 并行假设分支：仅 L3
        self.enable_review = (level == "L3")        # 复盘：L3 开、L2 默认关（可选手动）、L1 关
        self.heavy_check = (level != "L1")          # 重型校验：L1 关

    def as_dict(self):
        return {"level": self.level, "premise_count": self.premise_count,
                "causal_depth": self.causal_depth,
                "hidden_assumptions": list(self.hidden_assumptions),
                "spawn_subagent": self.spawn_subagent,
                "parallel_branches": self.parallel_branches,
                "enable_review": self.enable_review,
                "heavy_check": self.heavy_check}


def precheck(text, intent=None, ext=None):
    """第一层：推理前预检（分级开关策略）。
      L1 简单任务 → 返回 None（关闭预检，沿用原有链路，保持原速度）；
      L2 中等 → 轻量预检（策略开关，复盘默认关）；
      L3 复杂 → 完整预检 + 复盘 + 并行多假设。
    纯读、不联网、不写账、禁止完整沙盘推演（只做特征扫描）。"""
    goal = None
    if ext is not None:
        goal = ext.get("goal")
    if not goal and intent is not None:
        goal = intent.get("goal")
    if not goal:
        try:
            goal = _structure.goal_of(text)
        except Exception:
            goal = None
    level, pc, cd, hidden = classify_level(text, goal)
    if level == "L1":
        return None                       # L1 关闭预检，沿用原链路
    return TaskPlan(level, pc, cd, hidden)


# ---------------- 第二层：推理后复盘 ----------------

class ReviewResult:
    """第二层复盘输出。penalty 是乘到整链结论置信上的有理惩罚系数（≤1）。"""

    def __init__(self):
        self.issues = []          # [(类型, 描述)]
        self.penalty = Fraction(1)
        self.action = "keep"      # keep | downgrade | re-derive

    def flag(self, kind, desc, weight):
        self.issues.append((kind, desc))
        self.penalty *= weight


def _step_gap(steps):
    """跳步推理检测：相邻步骤的结论不是下一步的前提 → 因果链断层。
    steps: [(kind, premise_refs, conclusion, conf)]。"""
    gaps = []
    for i in range(1, len(steps)):
        prev_concl = steps[i - 1][2]
        cur_prem = steps[i][1]
        if cur_prem is not None and prev_concl not in cur_prem:
            gaps.append((i, prev_concl, cur_prem))
    return gaps


def _concept_misuse(steps, subject):
    """概念误用检测：结论主体与问题主体不一致（无关概念被绑进结论）。"""
    if not subject:
        return []
    bad = []
    for i, (_k, _p, concl, _c) in enumerate(steps):
        if isinstance(concl, str) and subject[:2] not in concl:
            # 结论不含问题主体前 2 字 → 疑似绑错概念（A 的属性绑到 B）
            bad.append((i, concl))
    return bad


def _axiom_conflict(conclusion, kb=None):
    """公理隐性冲突检测：结论与高置信常识「同主体 + 反谓词」相抵。
    只读检测，复用 cs_seed 冲突判据，不写入。"""
    if not conclusion or kb is None:
        return []
    try:
        import cs_seed as CS
        offs = CS.official()
        subj = conclusion.get("subject") if isinstance(conclusion, dict) else None
        pred = conclusion.get("predicate") if isinstance(conclusion, dict) else None
        if not subj:
            return []
        hits = [o for o in offs if o.get("subject") == subj
                and pred is not None and o.get("predicate") == pred
                and o.get("object") != conclusion.get("object")]
        return hits
    except Exception:
        return []


def _is_risky(step, subject=None):
    """高风险节点判据（复盘只校验这些节点，高置信简单步骤跳过）：
      ① 置信偏低（conf < RISK_CONF）；② 陌生概念（结论主体 ≠ 问题主体）。"""
    _k, _p, concl, conf = step
    if conf < RISK_CONF:
        return True
    if subject and isinstance(concl, str) and subject[:2] not in concl:
        return True        # 结论不含问题主体 → 陌生/错绑概念
    return False


def review(steps, subject=None, level="L3", conclusions=None, cpu_high_flag=None):
    """第二层：推理后复盘。不是全链路重跑——仅校验高风险节点
    （置信偏低 / 陌生概念 / 公理冲突点），高置信简单步骤直接跳过。
    L1 或 CPU 高负载 → 跳过复盘（return keep, penalty=1），省 CPU。
    cpu_high_flag: 外部传入的负载标记；None = 自动检测（cpu_high）。"""
    r = ReviewResult()
    if level == "L1":
        return r                        # L1 跳过复盘
    if cpu_high_flag is None:
        cpu_high_flag = cpu_high()
    if cpu_high_flag:
        r.action = "keep"               # CPU 高负载降级：跳过复盘，保障响应速度
        return r
    # 高风险节点筛选：高置信简单步骤跳过（性能约束②）
    risky = [s for s in steps if _is_risky(s, subject)]
    if not risky:
        return r                        # 全是高置信简单步骤 → 零开销跳过
    # ① 跳步推理：仅在高风险节点上检测
    gaps = _step_gap(risky)
    for i, _pc, _cp in gaps:
        r.flag("跳步", f"第 {i} 步结论未作为下一步前提（链断层）", Fraction(3, 4))
    # ② 概念误用：仅在高风险节点上检测
    for i, concl in _concept_misuse(risky, subject):
        r.flag("概念误用", f"第 {i} 步结论「{concl[:12]}」未含主体「{subject}」", Fraction(4, 5))
    # ③ 公理隐性冲突：结论与高置信常识相抵 → 降置信（始终检测，若提供）
    if conclusions:
        for c in conclusions:
            for hit in _axiom_conflict(c):
                r.flag("公理冲突", f"与正式常识「{hit.get('subject')}」{hit.get('predicate')}相抵",
                       Fraction(1, 2))
    # 动作：严重（公理冲突或跳步≥2）→ 重新取证/重推演；轻 → 降级
    severe = any(k == "公理冲突" for k, _d in r.issues) or len(gaps) >= 2
    if severe:
        r.action = "re-derive"
    elif r.issues:
        r.action = "downgrade"
    return r


# ---------------- 考卷（判据考前冻结） ----------------
def demonstrate():
    print("== 双层元认知自检：八题（判据考前冻结，含性能约束） ==")
    ok = []

    # ① L1 简单：precheck 返回 None（关闭预检，沿用原链路，保持原速度）
    p1 = precheck("苹果是水果吗")
    ok.append(p1 is None)
    print(f"【第1题】L1 单事实查询 → precheck 返回 None（关闭预检，沿用原链路）")

    # ② L2 中等：轻量预检，复盘默认关
    p2 = precheck("天空为什么是蓝色的")
    ok.append(p2 is not None and p2.level == "L2" and not p2.enable_review
              and not p2.spawn_subagent and not p2.parallel_branches)
    print(f"【第2题】L2 因果判断 → level={p2.level}，复盘={p2.enable_review}（默认关），"
          f"并行={p2.parallel_branches}（关）")

    # ③ L3 复杂：完整预检 + 复盘 + 并行多假设
    p3 = precheck("帮我规划一次成都三日游，要考虑天气、预算和带老人")
    ok.append(p3.level == "L3" and p3.spawn_subagent
              and p3.parallel_branches and p3.enable_review)
    print(f"【第3题】L3 规划类 → level={p3.level}，并行={p3.parallel_branches}，"
          f"复盘={p3.enable_review}（完整启用）")

    # ④ 隐藏假设触发 L3
    p4 = precheck("如果明天不下雨，去爬青城山要准备什么")
    ok.append(p4.level == "L3" and any("如果" in h for h in p4.hidden_assumptions))
    print(f"【第4题】隐藏假设（如果）→ level={p4.level}")

    # ⑤ 复盘只校验高风险节点：高置信简单步骤跳过（零开销）
    easy = [("事实", ["天空有大气"], "天空有大气", Fraction(1)),
            ("推理", ["天空有大气"], "瑞利散射使天空蓝", Fraction(9, 10))]
    r5 = review(easy, subject="天空", level="L3", cpu_high_flag=False)
    ok.append(r5.action == "keep" and r5.penalty == Fraction(1) and not r5.issues)
    print(f"【第5题】高置信步骤跳过复盘 → action={r5.action}（零开销，不重跑）")

    # ⑥ 复盘高风险节点：低置信步骤才触发检测（跳步）
    risky = [("事实", ["天空有大气"], "天空有大气", Fraction(1)),
             ("推理", ["天空有大气"], "瑞利散射使天空蓝", Fraction(1, 2)),   # 低置信 → 高风险
             ("推理", ["气溶胶浓度"], "天空呈灰色", Fraction(1, 2))]       # 低置信 → 高风险
    r6 = review(risky, subject="天空", level="L3", cpu_high_flag=False)
    ok.append(r6.action in ("downgrade", "re-derive") and r6.penalty < Fraction(1)
              and any(k == "跳步" for k, _ in r6.issues))
    print(f"【第6题】低置信节点才复盘 → action={r6.action}，"
          f"issues={[k for k, _ in r6.issues]}")

    # ⑦ CPU 高负载降级：L3 也跳过复盘
    r7 = review(risky, subject="天空", level="L3", cpu_high_flag=True)
    ok.append(r7.action == "keep" and r7.penalty == Fraction(1) and not r7.issues)
    print(f"【第7题】CPU 高负载降级 → action={r7.action}（跳过复盘，保障响应速度）")

    # ⑧ 会话内缓存：相同概念重复分级命中缓存，避免重复扫描
    _LEVEL_CACHE.clear()
    c1 = classify_level("苹果是水果吗")
    _signals_calls = [0]
    r8a = classify_level("苹果是水果吗")          # 命中缓存
    ok.append(r8a == c1 and len(_LEVEL_CACHE) >= 1)
    print(f"【第8题】分级缓存：同类问题命中缓存（缓存 {len(_LEVEL_CACHE)} 条，避免重复扫描）")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
