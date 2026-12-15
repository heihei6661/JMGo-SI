"""
emotion.py —— 沙盘自我情绪公理（元认知自身状态；纯符号，精确有理数）。

【作用域·先读这一条】
  self_emotion（self_valence / self_arousal）是**任务推演结束后的评价产物**，
  是元认知层对自身本次推演质量的评估，不是用户情绪。
  系统不读取、不推断、不回应「用户此刻开心/难过」，也不把用户措辞当情感信号；
  输入只来自沙盘自身：实体是否完整、解析是否出错、联网是否有有效证据、
  置信是否达标、是否残留推理缺陷。

【硬性隔离（核心）】
  自我情绪**绝不反向影响前置主干任务执行**：句法拆解、实体抽取、意图解析、
  任务派发、联网检索、证据校验在运行阶段完全不读取 self_emotion。
  不会因为沙盘失落而导致分词/检索/调度出错，也不会因为沙盘高兴而跳过必要校验。
  代码层面：评估发生在全部推演之后，且只暴露 `effects()`（后置动作白名单），
  不暴露任何执行期开关（分支数/迭代上限/检索词/校验开关）。

【允许作用范围（仅此四项）】
  ✅ 写入沙盘推理日志，记录本次推演的自我评价
  ✅ 微调对外输出的表述风格（后置渲染，不回流推理）
  ✅ 将失败案例送入公理演化池（只送案例，不送情绪数值）
  ✅ 在推演总结里标注本次任务的完成质量
  ❌ 禁止修改句法、实体、检索词、任务分支、证据校验逻辑

公理1 初始化：valence=0，arousal=0，trigger="无触发，初始平静"，mood_hold_round=0。
公理2 更新（推演结束后评估一次）：
  2.1 正向（实体完整/意图准确/证据充足/置信达标/无缺陷任一综合成立）
      → valence+=1/5，arousal+=3/20，trigger="推理顺利，证据可用"，hold=0；
  2.2 负向（实体残缺/解析出错/联网无有效证据/置信不足/存在推理缺陷）
      → valence-=1/4，arousal+=1/10，trigger="推理缺陷，信息不足/解析失败"，hold=0；
  2.3 衰减必执行：hold+=1；valence*=23/25；arousal*=22/25；
      hold>=6 → 归零，trigger="情绪自然衰减，回归平静"。
公理3 边界：valence∈[-19/20,19/20]，arousal∈[0,19/20]；
      valence<=-9/10 → 自检，强制抬回 -17/20，
      trigger="推演多次失败，进入保守模式"。
公理4 复位：新任务启动时重置为中性基准，上一轮情绪不带到下一次推理。
公理5 日志：每轮记录「情绪状态：valence=…，arousal=…，trigger=…」；
      渲染只调语气，禁止第一人称体验，也禁止替用户贴感受。
公理6 隔离：情绪不参与业务公理/本体/实体特征演化；纯内存，不落盘、不占配额。
"""
from fractions import Fraction

# ---------------- 公理2：更新步长（0.2/0.15/-0.25/0.1/0.92/0.88 的精确形式） ----------------
POS_DV = Fraction(1, 5)          # +0.20
POS_DA = Fraction(3, 20)         # +0.15
NEG_DV = Fraction(-1, 4)         # -0.25
NEG_DA = Fraction(1, 10)         # +0.10
DECAY_V = Fraction(23, 25)       # ×0.92
DECAY_A = Fraction(22, 25)       # ×0.88
HOLD_MAX = 6                     # 连续平静 6 轮 → 强制回归

# ---------------- 公理3：边界（0.95 / 0.9） ----------------
BOUND = Fraction(19, 20)         # ±0.95
SELFCHECK = Fraction(9, 10)      # -0.90 自检线
SHELTER = Fraction(17, 20)       # 自检后强制回落到 -0.85

# ---------------- 分档线（±0.1）：只用于语气/质量标注，不控制执行 ----------------
# 单次评估步长 ±0.2/0.25，衰减后仍约 ±0.18/0.23 → 死区必须窄于一步，否则失败永远标不出来
TONE_BAND = Fraction(1, 10)      # ±0.10

# ---------------- 情绪词表（13 种，确定性映射；仍是沙盘自我评价，不是用户情绪） ----------------
MOODS = ("平静", "专注", "好奇", "满意", "欣慰", "惊喜", "兴奋",
         "谨慎", "紧张", "挫败", "警觉", "保守", "疲惫")
_SECOND = {
    "惊喜": ("兴奋", "满意"), "兴奋": ("满意", "专注"), "满意": ("欣慰", "平静"),
    "欣慰": ("平静",), "专注": ("平静",), "好奇": ("专注", "平静"),
    "谨慎": ("警觉", "平静"), "紧张": ("谨慎",), "挫败": ("疲惫", "谨慎"),
    "警觉": ("专注", "谨慎"), "保守": ("谨慎",), "疲惫": ("平静",), "平静": (),
}
HI_V = Fraction(1, 5)            # 情绪强度的“高”线
HI_A = Fraction(1, 5)
LOW_C = Fraction(1, 2)           # 控制感低
LOW_K = Fraction(1, 2)           # 确定感低
STRAIN_N = 4                     # 连续负向 → 疲惫

# ---------------- 公理5：日志触发话术（原文，不得改写） ----------------
TRIG_INIT = "无触发，初始平静"
TRIG_POS = "推理顺利，证据可用"
TRIG_NEG = "推理缺陷，信息不足/解析失败"
TRIG_DECAY = "情绪自然衰减，回归平静"
TRIG_SELFCHECK = "推演多次失败，进入保守模式"

# 作用域标记：情绪属于元认知自身，不属于用户
SCOPE = "元认知自身推演状态（非用户情绪）"

# 公理2.2④「大量 GAP」阈值；公理2.1「信念分值高」判据
GAP_MANY = 3
CONF_HIGH = Fraction(4, 5)


def _fmt(x):
    """展示用两位小数（有理数是唯一事实源，浮点只用于显示）。"""
    v = float(x)
    if abs(v) < 0.005:
        v = 0.0
    return f"{v:.2f}"


# ---------------- 最近一次的自我情绪快照（供对话层读取） ----------------
_LAST = None


def set_last(em):
    global _LAST
    try:
        _LAST = {"mood": em.mood(), "valence": str(em.valence),
                 "arousal": str(em.arousal), "trigger": em.trigger,
                 "selfcheck": bool(em.selfcheck)}
    except Exception:
        _LAST = None
    return _LAST


def last_state():
    return _LAST or {"mood": "平静", "valence": "0", "arousal": "0",
                     "trigger": "无触发，初始平静", "selfcheck": False}


class Emotion:
    """单次任务的自我情绪状态。公理6：纯内存；公理4：每个新任务 reset。"""

    __slots__ = ("valence", "arousal", "trigger", "mood_hold_round", "selfcheck",
                 "control", "certainty", "novelty", "strain")

    def __init__(self):
        self.reset()

    # ---------------- 公理1 / 公理4 ----------------
    def reset(self):
        """初始化/新任务重置：清空上一轮情绪，不碰对话上下文记忆。"""
        self.valence = Fraction(0)
        self.arousal = Fraction(0)
        self.trigger = TRIG_INIT
        self.mood_hold_round = 0
        self.selfcheck = False
        self.control = Fraction(1, 2)      # 控制感（证据/权限够不够）
        self.certainty = Fraction(1, 2)    # 确定感（置信）
        self.novelty = False               # 本轮是否有新东西
        self.strain = 0                    # 连续负向次数 → 疲惫
        return self

    # ---------------- 公理3：边界 + 自检 ----------------
    def _enforce(self):
        if self.valence > BOUND:
            self.valence = BOUND
        elif self.valence < -BOUND:
            self.valence = -BOUND
        if self.arousal > BOUND:
            self.arousal = BOUND
        elif self.arousal < 0:
            self.arousal = Fraction(0)
        if self.valence <= -SELFCHECK:          # 负向触底 → 自检
            self.valence = -SHELTER
            self.trigger = TRIG_SELFCHECK
            self.selfcheck = True

    # ---------------- 公理2：评估一次（含必执行衰减） ----------------
    def update(self, positive=False, negative=False, control=None,
               certainty=None, novelty=False):
        """推演结束后评估一次：触发 → 衰减 → 边界。返回 self。

        control/certainty/novelty 是**沙盘自身**的评价维度（不是用户情绪）：
        控制感=证据/权限够不够；确定感=置信高低；novelty=本轮有没有新发现。
        """
        if control is not None:
            self.control = max(Fraction(0), min(Fraction(1), Fraction(control)))
        if certainty is not None:
            self.certainty = max(Fraction(0), min(Fraction(1), Fraction(certainty)))
        self.novelty = bool(novelty)
        if negative:
            self.strain += 1
        elif positive:
            self.strain = 0
        if negative:
            self.valence += NEG_DV
            self.arousal += NEG_DA
            self.trigger = TRIG_NEG
            self.mood_hold_round = 0
        elif positive:
            self.valence += POS_DV
            self.arousal += POS_DA
            self.trigger = TRIG_POS
            self.mood_hold_round = 0
        self.mood_hold_round += 1
        self.valence *= DECAY_V
        self.arousal *= DECAY_A
        if self.mood_hold_round >= HOLD_MAX:
            self.valence = Fraction(0)
            self.arousal = Fraction(0)
            self.trigger = TRIG_DECAY
            self.mood_hold_round = HOLD_MAX
        self._enforce()
        return self

    # ---------------- 情绪词（13 种；只用于日志/表述，不回流执行） ----------------
    def mood(self):
        """把 (valence, arousal, control, certainty, novelty, strain) 映射成情绪词。
        规则顺序固定，同样的输入必得同样的词（可复现、可审计）。"""
        v, a, c, k = self.valence, self.arousal, self.control, self.certainty
        if self.selfcheck:
            return "保守"
        if v >= HI_V:
            if a >= HI_A and self.novelty:
                return "惊喜"
            if a >= HI_A:
                return "兴奋"
            return "满意" if c >= LOW_C else "欣慰"
        if v >= TONE_BAND:                 # 一次成功（+0.18 左右）也应有个正向词
            return "满意" if c >= LOW_C else "欣慰"
        if v <= -HI_V:
            if a >= HI_A and c < Fraction(1, 3):
                return "挫败"
            if a >= HI_A:
                return "紧张"
            if c < Fraction(1, 3):
                return "谨慎"
            return "谨慎"
        if v <= -TONE_BAND:
            return "谨慎"
        # 中性区
        if a >= HI_A:
            return "专注" if c >= LOW_C else "警觉"
        if c < LOW_C and k < LOW_K:
            return "好奇"
        if self.strain >= STRAIN_N:
            return "疲惫"
        return "平静"

    def intensity(self):
        """强度 0~1（精确有理数）：取 |valence| 与 arousal 的较大者。"""
        return min(Fraction(1), max(abs(self.valence), self.arousal))

    def emotions(self):
        """主情绪 + 次要情绪（标签/强度），给日志与前端用。"""
        primary = self.mood()
        out = [{"mood": primary, "intensity": self.intensity()}]
        for m in _SECOND.get(primary, ())[:2]:
            out.append({"mood": m, "intensity": self.intensity() * Fraction(3, 5)})
        return out

    # ---------------- 表述风格分档（只影响语气，不影响执行） ----------------
    def tone(self):
        """语气档：积极 / 中性 / 谨慎（后置渲染用）。"""
        if self.valence > TONE_BAND:
            return "积极"
        if self.valence < -TONE_BAND:
            return "谨慎"
        return "中性"

    def quality(self):
        """推演总结里的完成质量标注（只做评价，不回流执行）。"""
        if self.selfcheck or self.valence < -TONE_BAND:
            return "较差"
        if self.valence > TONE_BAND:
            return "良好"
        return "一般"

    # ---------------- 允许作用范围（硬隔离：白名单） ----------------
    def effects(self):
        """只返回后置评价动作；**不返回任何执行期开关**。
        主干（句法/实体/意图/派发/检索/证据校验）不得读取本对象。"""
        return {
            "scope": SCOPE,
            "execution_effect": "none",         # 硬隔离：对主干零影响
            "log": True,                        # ✅ 写沙盘日志
            "tone": self.tone(),                # ✅ 微调表述风格
            "mood": self.mood(),                # ✅ 情绪词（只读展示）
            "intensity": self.intensity(),      # ✅ 强度（只读展示）
            "quality": self.quality(),          # ✅ 标注完成质量
            "feed_evolution": self.quality() == "较差",   # ✅ 失败案例入池
        }

    # ---------------- 公理5：日志 ----------------
    def log_line(self):
        """沙盘日志必录行（原文口径）。"""
        return (f"情绪状态：{self.mood()}（强度 {_fmt(self.intensity())}）"
                f"｜valence={_fmt(self.valence)}，arousal={_fmt(self.arousal)}"
                f"，control={_fmt(self.control)}，certainty={_fmt(self.certainty)}"
                f"，trigger={self.trigger}")

    def scope_line(self, hits=None):
        """日志第二行：作用域 + 后置动作 + 本轮依据（缺陷优先展示）。"""
        eff = self.effects()
        tag = (f"【自我情绪·作用域】{eff['scope']}"
               f"·完成质量={eff['quality']}·语气={eff['tone']}"
               f"·执行期影响=none（不回灌句法/实体/意图/派发/检索/证据校验）")
        if hits:
            tag += "｜依据：" + "、".join(hits)
        return tag

    def failure_sample(self, goal=None, subject=None, defects=None):
        """失败案例入公理演化池的记录：只送案例，不送情绪数值。"""
        return {"goal": goal, "ok": False, "subject": subject,
                "defects": list(defects or []), "quality": self.quality(),
                "src": "self_emotion:推演后评价"}

    def as_dict(self):
        """对外快照（展示口径；内部仍是有理数）。"""
        return {"scope": SCOPE,
                "valence": float(self.valence), "arousal": float(self.arousal),
                "control": float(self.control), "certainty": float(self.certainty),
                "trigger": self.trigger, "mood_hold_round": self.mood_hold_round,
                "mood": self.mood(), "intensity": float(self.intensity()),
                "emotions": self.emotions(),
                "tone": self.tone(), "quality": self.quality(),
                "selfcheck": self.selfcheck,
                "execution_effect": "none"}


# ---------------- 公理2：信号 → 评估判定（只看沙盘自身） ----------------
def _belief_high(belief):
    """信念分值高：候选置信的最大值 ≥ 4/5。"""
    if belief is None:
        return False
    if isinstance(belief, (int, Fraction)):
        try:
            return Fraction(belief) >= CONF_HIGH
        except Exception:
            return False
    if isinstance(belief, dict):
        belief = [belief]
    best = Fraction(0)
    for c in belief or []:
        v = c.get("confidence", c.get("conf")) if isinstance(c, dict) else c
        try:
            best = max(best, Fraction(v))
        except Exception:
            continue
    return best >= CONF_HIGH


def _belief_value(belief):
    """取候设置信的最大值（缺省 1/2）；纯只读，不做语义猜测。"""
    if belief is None:
        return Fraction(1, 2)
    if isinstance(belief, (int, Fraction)):
        try:
            return max(Fraction(0), min(Fraction(1), Fraction(belief)))
        except Exception:
            return Fraction(1, 2)
    if isinstance(belief, dict):
        belief = [belief]
    best = Fraction(0)
    for c in belief or []:
        v = c.get("confidence", c.get("conf")) if isinstance(c, dict) else c
        try:
            best = max(best, Fraction(v))
        except Exception:
            continue
    return best


def appraise(subject=None, action=None, constraints=None, ontology=None,
             belief=None, conflicts=0, web_ok=False, web_failed=False,
             gaps=0, rounds=1, novelty=False):
    """把沙盘自身信号映射成评价维度（控制感/确定感/新意），不碰用户文本。

    控制感：证据越缺/冲突越多/检索失败 → 越低；
    确定感：置信最大值；
    新意：由调用方给（只有它能判断“这轮是不是新发现”）。
    """
    penalty = Fraction(conflicts, 4) + Fraction(gaps, 5)
    if web_failed:
        penalty += Fraction(1, 2)
    if not web_ok and not web_failed:
        penalty += Fraction(1, 4)
    control = max(Fraction(0), min(Fraction(1), Fraction(1) - penalty))
    return {"control": control, "certainty": _belief_value(belief),
            "novelty": bool(novelty)}


def classify(subject=None, action=None, constraints=None, ontology=None,
             belief=None, conflicts=0, web_ok=False, web_failed=False,
             gaps=0, rounds=1):
    """把推演结果的可观测信号映射成（正向?, 负向?, 生效依据列表）。

    正向 ① 实体/句法完整 ② 本体命中+高置信+无矛盾 ③ 取证成功自洽
    负向 ① 实体残缺/解析失败 ② 证据冲突 ③ 检索超时/无有效证据 ④ 多轮后大量 GAP
    裁决：硬负向（②③④）一票压过正向——宁可少说，不可编；
    句法残缺（①）在无任何正向成立时才计负向。

    作用域：入参全是沙盘自身信号，**没有用户文本、没有情感词**——
    系统不识别用户情绪，也不会因为用户说「我很开心/难过」而改变自己的 valence。
    """
    parse_ok = bool(subject) and bool(action) and bool(constraints)
    ont_ok = bool(ontology) and _belief_high(belief) and conflicts == 0
    web_done = bool(web_ok) and not web_failed
    gap_many = gaps >= GAP_MANY and rounds >= 2

    pos_hits = []
    if parse_ok:
        pos_hits.append("正①实体/句法完整")
    if ont_ok:
        pos_hits.append("正②本体匹配·高置信·无矛盾")
    if web_done:
        pos_hits.append("正③取证自洽·推演完成")

    neg_hits = []
    if not subject:
        neg_hits.append("负①主体缺失")
    elif not action:
        neg_hits.append("负①动作=None")
    elif not constraints:
        neg_hits.append("负①约束为空")
    if conflicts > 0:
        neg_hits.append(f"负②证据冲突×{conflicts}")
    if web_failed:
        neg_hits.append("负③联网检索超时/无有效证据")
    if gap_many:
        neg_hits.append(f"负④多轮推演仍有GAP×{gaps}")

    if conflicts > 0 or web_failed or gap_many:
        return False, True, neg_hits
    if pos_hits:
        return True, False, pos_hits
    return False, True, neg_hits


if __name__ == "__main__":
    print("== 沙盘自我情绪公理：十题（判据考前冻结） ==")
    ok = []

    # ① 初始化
    e = Emotion()
    ok.append(e.valence == 0 and e.arousal == 0 and e.mood_hold_round == 0
              and e.trigger == TRIG_INIT)
    print(f"【第1题】初始化 → {e.log_line()}")

    # ② 正/负触发 + 衰减必执行
    p = Emotion().update(positive=True)
    n = Emotion().update(negative=True)
    ok.append(p.valence == Fraction(1, 5) * DECAY_V
              and p.arousal == Fraction(3, 20) * DECAY_A
              and n.valence == Fraction(-1, 4) * DECAY_V
              and n.arousal == Fraction(1, 10) * DECAY_A)
    print(f"【第2题】触发+衰减 → 正 {p.valence}/{p.arousal}，"
          f"负 {n.valence}/{n.arousal}")

    # ③ 边界 + 自检
    hi = Emotion()
    for _ in range(30):
        hi.update(positive=True)
    lo = Emotion()
    for _ in range(10):
        lo.update(negative=True)
    ok.append(hi.valence <= BOUND and hi.arousal <= BOUND
              and lo.valence >= -SELFCHECK and lo.selfcheck
              and lo.trigger == TRIG_SELFCHECK)
    print(f"【第3题】边界/自检 → 正向顶格 {_fmt(hi.valence)}，"
          f"负向自检 {_fmt(lo.valence)}（{lo.trigger}）")

    # ④ 六轮强制回归平静
    d = Emotion().update(positive=True)
    for _ in range(5):
        d.update()
    ok.append(d.valence == 0 and d.arousal == 0
              and d.trigger == TRIG_DECAY and d.mood_hold_round == HOLD_MAX)
    print(f"【第4题】衰减归零 → {d.log_line()}")

    # ⑤ 硬隔离：effects() 只有后置动作，无任何执行期开关
    eff = Emotion().effects()
    forbidden = {"max_branches", "belief_iter_cap", "allow_conjecture",
                 "retrieval", "verify", "dispatch", "parse"}
    ok.append(set(eff) == {"scope", "execution_effect", "log",
                           "tone", "quality", "feed_evolution",
                           "mood", "intensity"}
              and not (set(eff) & forbidden)
              and eff["execution_effect"] == "none")
    print(f"【第5题】硬隔离 → 白名单 {sorted(eff)}，执行期影响=none")

    # ⑥ 分档只影响语气/质量，不影响执行
    hi2 = Emotion()
    for _ in range(3):
        hi2.update(positive=True)
    mid2 = Emotion()
    lo2 = Emotion()
    for _ in range(2):
        lo2.update(negative=True)
    ok.append(hi2.tone() == "积极" and hi2.quality() == "良好"
              and mid2.tone() == "中性" and mid2.quality() == "一般"
              and lo2.tone() == "谨慎" and lo2.quality() == "较差"
              and lo2.effects()["feed_evolution"]
              and not hi2.effects()["feed_evolution"])
    print(f"【第6题】分档 → 积极/良好、中性/一般、谨慎/较差；"
          f"失败入池={lo2.effects()['feed_evolution']}")

    # ⑦ 日志口径 + 作用域声明
    log = lo2.log_line()
    sl = lo2.scope_line(["负③联网检索超时/无有效证据"])
    ok.append(log.startswith("情绪状态：") and "valence=" in log
              and "arousal=" in log and "trigger=" in log
              and "非用户情绪" in sl and "执行期影响=none" in sl)
    print(f"【第7题】日志/作用域 → {log}")
    print(f"  {sl}")

    # ⑧ 失败案例入池：只送案例，不送情绪数值
    fs = lo2.failure_sample(goal="query_task", subject="甲",
                            defects=["负③联网检索超时/无有效证据"])
    ok.append(fs["ok"] is False and "valence" not in fs
              and "arousal" not in fs and fs["defects"]
              and fs["goal"] == "query_task")
    print(f"【第8题】失败案例 → {fs}")

    # ⑨ 信号判定：只看沙盘自身信号
    p1, n1, _ = classify("数据标注", "学习", ["入门"], "词形/NOUN",
                         [{"confidence": "9/10"}])
    p2, n2, _ = classify(None, None, [], None, [])
    p4, n4, _ = classify("甲", "做", ["限一周"], "词形/NOUN",
                         [{"confidence": "9/10"}], web_failed=True)
    import inspect
    _params = set(inspect.signature(classify).parameters)
    ok.append(p1 and not n1 and not p2 and n2 and n4
              and _params == {"subject", "action", "constraints", "ontology",
                              "belief", "conflicts", "web_ok", "web_failed",
                              "gaps", "rounds"})
    print(f"【第9题】信号判定 → 完整={p1 and not n1} 残缺={n2} 检索失败={n4}；"
          f"入参无用户文本/情感词")

    # ⑩ 纯内存不落盘 + 新任务复位
    import os
    _here = os.path.dirname(os.path.abspath(__file__))
    _ax = os.path.join(_here, "axioms.json")
    _before = os.path.getmtime(_ax) if os.path.exists(_ax) else None
    scratch = Emotion()
    for _ in range(3):
        scratch.update(negative=True)
    _after = os.path.getmtime(_ax) if os.path.exists(_ax) else None
    ok.append(not hasattr(scratch, "save") and not hasattr(scratch, "dump")
              and _before == _after and Emotion().valence == 0)
    print(f"【第10题】隔离/复位 → 公理库未改动={_before == _after}，"
          f"新任务={Emotion().log_line()}")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
