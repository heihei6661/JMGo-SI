"""
pragmatics2.py —— 语用层增强（模块5）：识别用户隐含诉求。

在 pragmatics.py（会话目标 + 言外之意）之上，新增三件（增量，不改原有）：

1. 隐含诉求识别 implicit_goal：不只解析字面主谓宾，从「字面诉求类型」推断
   隐藏的高层目标（问价格→购买决策、问方法→解决问题、问因果→干预机制）。
   映射是「诉求类型→目标类型」的通用规则，非特定案例硬编码。

2. 长对话概念绑定 bind_context：维护跨轮概念绑定关系——代词（它/这个/那个）
   回指上一轮主体；延续句继承上一轮概念；绑定账跨轮可追溯。

3. 字面 vs 真实需求 disambiguate：读法候选（字面读法 vs 推读读法）按
   「增益 + 违规账」决选（复用 pragmatics.judge 的口径），区分字面提问和
   真实业务需求。

对接：复用 intent.py 的 _CTX 多轮绑定 + pragmatics.py 的违规账决选；
  只读，不写主账簿。概念绑定账与 mindsched 会话记忆同源（会话层）。
"""
import re
from fractions import Fraction

# ---------------- 1. 隐含诉求（通用映射：字面诉求类型 → 高层目标） ----------------
# 诉求类型 → 隐含高层目标。这是「类型语义」的通用映射，不针对具体问句。
IMPLICIT_GOALS = {
    "事实查询": "获取信息以支撑决策",
    "query_fact": "获取信息以支撑决策",
    "定义": "理解概念",
    "query_definition": "理解概念",
    "方法": "解决问题 / 达成目标",
    "query_method": "解决问题 / 达成目标",
    "因果": "理解机制以便干预",
    "query_causal": "理解机制以便干预",
    "列举": "获取候选清单以做选择",
    "query_list": "获取候选清单以做选择",
    "推荐": "做出选择 / 决策",
    "query_recommend": "做出选择 / 决策",
    "预测": "规划未来行动",
    "query_prediction": "规划未来行动",
    "任务": "完成一个目标",
    "query_task": "完成一个目标",
    "判断": "验证信念 / 规避风险",
    "verify_claim": "验证信念 / 规避风险",
}


def implicit_goal(goal):
    """字面诉求类型 → 隐含高层目标（通用映射）。未知类型 → 空（不猜）。"""
    return IMPLICIT_GOALS.get(goal)


# ---------------- 2. 长对话概念绑定 ----------------
_PRONOUNS = ("它", "他", "她", "这个", "那个", "这些", "那些", "这东西", "那东西")
_CONTINUE = ("那", "再", "还有", "然后", "接着", "另外", "也", "继续", "再来")


class BindingContext:
    """长对话概念绑定账：跨轮维护「当前主体 + 历史绑定」。"""

    def __init__(self):
        self.current = None        # 当前主体（上一轮主体）
        self.history = []          # [(轮次, 主体)] 绑定历史

    def bind(self, subject, turn):
        """绑定新主体：记入历史，更新当前。返回是否真正切换了主体。"""
        if subject:
            self.current = subject
            self.history.append((turn, subject))
        return self.current

    def resolve(self, text):
        """指代消解：代词回指当前主体；延续句继承当前主体。"""
        s = text.strip()
        # 代词回指
        for p in _PRONOUNS:
            if p in s and not any(s.startswith(w) for w in _CONTINUE):
                return self.current
        # 延续句继承（「再/还有/继续」开头 + 无新主体）
        if any(s.startswith(w) for w in _CONTINUE) and len(s) <= 15:
            return self.current
        return None

    def snapshot(self):
        return {"current": self.current, "history": list(self.history)}


def bind_context(text, ctx, subject=None, turn=0):
    """一步对话绑定：先消解指代（代词/延续句），再绑定新主体。
    返回 (解析后的主体, 更新后的 ctx)。"""
    resolved = ctx.resolve(text)
    new_subject = subject or resolved
    ctx.bind(new_subject, turn)
    return new_subject, ctx


# ---------------- 3. 字面 vs 真实需求（复用违规账决选口径） ----------------
def disambiguate(readings, known=None):
    """读法候选决选：字面读法 vs 推读读法，按「增益优先 + 违规账最少」选。
    readings: [{"id", "reply", "gain", "violations": int}]。
    复用 pragmatics.judge 的「违规少者中选、同分取增益高」口径。"""
    known = known or {}
    ranked = sorted(readings, key=lambda r: (r.get("violations", 0), -r.get("gain", 0)))
    return ranked[0] if ranked else None


# ---------------- 考卷（判据考前冻结） ----------------
def demonstrate():
    print("== 语用层增强（隐含诉求/概念绑定/字面vs真实）：六题（判据考前冻结） ==")
    ok = []

    # ① 隐含诉求：问方法 → 隐含「解决问题」
    g1 = implicit_goal("方法")
    ok.append(g1 == "解决问题 / 达成目标")
    print(f"【第1题】字面「方法」→ 隐含「{g1}」")

    # ② 隐含诉求：问推荐 → 隐含「做决策」；未知类型不猜
    g2 = implicit_goal("推荐")
    g3 = implicit_goal("无此类型")
    ok.append(g2 == "做出选择 / 决策" and g3 is None)
    print(f"【第2题】「推荐」→「{g2}」；未知类型 → {g3}（不猜）")

    # ③ 概念绑定：代词「它」回指上一轮主体
    ctx = BindingContext()
    ctx.bind("数据标注", 1)
    r3, _ = bind_context("它怎么入门", ctx, turn=2)
    ok.append(r3 == "数据标注")
    print(f"【第3题】代词回指：「它」→「{r3}」（上一轮主体）")

    # ④ 长对话绑定链：延续句继承 + 新主体覆盖，历史可追溯
    r4, ctx = bind_context("还有", ctx, turn=3)          # 延续继承
    ctx.bind("爬虫", 4)                                  # 新主体覆盖
    r5, ctx = bind_context("它要多少钱", ctx, turn=5)     # 回指新主体
    ok.append(r4 == "数据标注" and r5 == "爬虫"
              and len(ctx.history) >= 3)
    print(f"【第4题】绑定链：延续继承「{r4}」→ 覆盖「爬虫」→ 回指「{r5}」"
          f"（历史 {len(ctx.history)} 条可追溯）")

    # ⑤ 字面 vs 真实需求：推读读法增益高 → 中选（字面增益 0 违规）
    rd = [
        {"id": "字面", "reply": "能", "gain": 0, "violations": 0},
        {"id": "推读", "reply": "递盐", "gain": 1, "violations": 0},
    ]
    win = disambiguate(rd)
    ok.append(win["id"] == "推读")
    print(f"【第5题】字面 vs 真实：中选「{win['id']}」（增益高，识别隐藏诉求）")

    # ⑥ 违规账决选：字面读法与账面冲突（违规）→ 推读中选
    rd2 = [
        {"id": "字面·夸奖", "reply": "谢谢", "gain": 0, "violations": 1},
        {"id": "推读·反讽", "reply": "下次早到", "gain": 1, "violations": 0},
    ]
    win2 = disambiguate(rd2)
    ok.append(win2["id"] == "推读·反讽")
    print(f"【第6题】违规账决选：字面违规 → 中选「{win2['id']}」（区分字面与真实）")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
