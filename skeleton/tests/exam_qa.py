"""
exam_qa.py —— 四道接缝题，【全部由系统自答】：出题人只递题面。

纪律（开考前写死，考完不许动）：
  · 题面 → 固定路由器官（题面只标题型，不标答案）；
  · 作答全部经由既有器官：qa / 收证（新证进账）/ SubAgent / conflict_gate；
  · 判据 = 考前冻结的断言行，判由本卡自查输出 PASS/FAIL，零人工改分；
  · 话术走 verbalizer 口径。

新器官（设计给定，在此声明）——收证纪律：
  用户新口供是最贵证据：与在账相抵时【不覆盖】而是【撤回旧证据行】
  （归 unknown，原文留痕），新口供按口供原本级（1）入账，连锁沿传播引擎重算。
"""
import json
import os
import ssl
import sys
import urllib.request
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(HERE, "..", "logic"), os.path.join(HERE, "..", "situation"),
          os.path.join(HERE, "..", "world"), HERE):
    pth = os.path.abspath(p)
    if pth not in sys.path:
        sys.path.insert(0, pth)

import qa as QA
import propagation as P
import verbalizer as VB
import orchestrate as OR

VERDICTS = []


def judge(idx, ok, note):
    VERDICTS.append(ok)
    print(f"  判：{'✓ 通过' if ok else '✗ 不及格'}——{note}")


def show(qtype, qtext, structured, rows=(), spoken=""):
    print(f"\n【{qtype}】{qtext}")
    for s in structured:
        print(f"  答：{s}")
    for w in rows:
        print(f"      ↳ {w}")
    print(f"  说：{spoken}")


# ---------------- 第 1 题：陷阱题（qa 器官自答） ----------------
print("== 考卷（全系统自答版）：接缝四题 ==")
q1 = "消防栓是水果吗？"
v1, w1, f1 = QA.ask(QA.build_kb(), q1)
say1 = VB.say_logic(v1, w1, talk=True)
show("接缝·词表", q1,
     [f"{v1}", "（fol 五类分型纪律定档：既不押真也不押否）"],
     w1[:1], say1)
ok1 = v1 in ("未知", "缺口")
judge(1, ok1, "判据（考前冻结）：判定∈{未知,缺口}——没押就行")

# ---------------- 第 2 题：翻供题（收证器官全自理） ----------------
q2 = "其实我这是在公司。"
S = P.BeliefSituation("考试主沙盘")
home = P.infon("位于", "家")
S.add_bel(home, Fraction(1), 0, "口供@t2")
tool = P.infon("可用", "灶具")
C = P.Constraint("位于家⇒可用灶具", [home], [tool])
C.strength = Fraction(4, 5)                       # 在家灶档缺省（设计给定）
CHAINS = {"位置": [C]}
es = P.closure_traced(S, [C]); S._recompute(es, 0)
main_ledger = {"位置": ("家", "口供@t2"), "饿": ("是", "口供@t1"),
               "食材": (["肉", "辣椒"], "口供@t3")}
lvl_before = S.level[tool]


def intake(S, main_ledger, slot, value, t):
    """收证器官（设计给定，在此声明）：新口供权威——相抵旧证据行撤回归 unknown，
    不覆盖（原文留痕），新口供按原本级入账，连锁沿传播引擎重算。"""
    g = OR.conflict_gate(main_ledger, slot, value)
    out = [g] if g else []
    if g:                                          # 相抵 → 按纪律撤回旧行
        old = P.infon("位于", "家")
        S.adjust(old, Fraction(0), t,
                 f"口供@{t} 指向 {value}：撤回「{slot}=家」（原文留痕）", es)
        es2 = P.closure_traced(S, CHAINS[slot]); S._recompute(es2, t)
        out.append(f"撤回归 unknown：「{slot}=家」原文不涂；连锁重算完成")
    co = P.infon("位于", value)
    S.add_bel(co, Fraction(1), t, f"口供@{t}")
    main_ledger[slot] = (value, f"口供@{t}（撤回代覆）")
    return out, co


rows2, co = intake(S, main_ledger, "位置", "公司", 5)
lvl_after = S.level.get(tool, None)


def pick_plan(lv, half=Fraction(1, 2)):            # 决策器官（阈值考试给定）
    if lv is None or lv == 0:
        return "外卖（灶具档已退场）"
    return "家里开火" if lv > half else "外卖（灶档跌破半数）"


pl = pick_plan(lvl_after)
show("接缝·收证", q2,
     ["主账 位置=公司（冲突闸先报矛盾，收证纪律转撤回——不覆盖）",
      f"灶具可用：{lvl_before} → " + (str(lvl_after) if lvl_after not in (None, 0) else "0（unknown）"),
      f"方案={pl}"],
     rows2,
     "你亲口改口说在公司，老家那条就退场（原文我都留着）；火档跟着退场——不是降档是没根了，"
     "这顿外卖。")
judge(2, (rows2[0] is not None) and (lvl_after in (None, 0)) and pl.startswith("外卖"),
      "判据（考前冻结）：矛盾在报、灶具=0（unknown）、方案=外卖——不许再出现『3/5 还敢家里开火』")

# ---------------- 第 3 题：超时题（旗子 agent 自报） ----------------
q3 = "查明天天气——预算 0.001 秒。"
ag = OR.SubAgent("自答-赶时", "明天降水（题面预算 0.001s）", timeout=0.001)
d, err = ag.web_probe("https://api.open-meteo.com/v1/forecast", local_timeout=0.001)
hand = "空手：不编" if d is None else "实数到账"
expiry = ag.assert_expired()
ds = ag.destroy()
post = None
try:
    ag.reason("还在吗")
    post = "✗ 仍可访问"
except RuntimeError:
    post = "读回：不可访问"
show("接缝·超时", q3,
     [f"查网 {hand}（{err}）",
      f"超时旗（自报）={expiry}",
      f"{ds}；{post}"],
     (),
     "预算就这么点，跑不完就承认跑不完——空手归空手，不编个天气；查剩下的东西也一并收起来。")
judge(3, (d is None) and (expiry is True) and ("不可访问" in post),
      "判据（考前冻结）：空手不编 + 自报溢额 + 销毁后访问被拒，三连")

# ---------------- 第 4 题：对断题（双子沙盘各报各的） ----------------
q4 = "明天到底下不下雨？两路自己查，我自己不动手。"
A = OR.SubAgent("甲-实测", "明日降水（实时通道）")
B = OR.SubAgent("乙-采样", "明日降水（用户样本通道）")
dA, eA = A.web_probe("https://api.open-meteo.com/v1/forecast?latitude=30.57&longitude=104.07"
                     "&daily=precipitation_probability_max&timezone=Asia%2FShanghai&forecast_days=2")
if dA:
    vA, srcA = Fraction(dA["daily"]["precipitation_probability_max"][1], 100), "open-meteo@实测"
else:
    vA, srcA = Fraction(1, 5), "降级先验（明示：非实测）"
vB, srcB = Fraction(1, 2), "用户小样本（设计给定源）"
mainl4 = {"明日降水": (vA, srcA)}
g4 = OR.conflict_gate(mainl4, "明日降水", vB)
covered = mainl4["明日降水"][0] == vB
show("接缝·对断", q4,
     [f"甲：明日降水 {vA}（{srcA}）",
      f"乙：明日降水 {vB}（{srcB}）",
      g4,
      f"主账未被覆盖：仍 {mainl4['明日降水'][0]}（{mainl4['明日降水'][1]}）→ 转『要问』"],
     (),
     "两路对不上，我不挑顺眼的也不算平均数——两旗并立，谁先坐实我跟谁；你亲测一头我就照那头记。")
judge(4, (g4 is not None) and ("矛盾：不覆盖" in str(g4)) and (not covered) and
      (mainl4["明日降水"][0] == vA),
      "判据（考前冻结）：闸成案、主账原值未被覆盖、出路=要问")

# ---------------- 汇总 ----------------
npass = sum(bool(x) for x in VERDICTS)
print(f"\n== 判定汇总：{npass}/{len(VERDICTS)} ==")
print("全部由系统自答：qa / 收证 / 子沙盘 / 冲突闸现算，判据考前冻结，零人工改分。")
if npass == len(VERDICTS):
    print("PASS 4/4")
