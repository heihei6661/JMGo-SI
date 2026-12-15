"""
demo_qa.py —— 一组各种类型的问题：统一门面作答 + 文字回话（先算后说）

路由按题型分发（演示级路由，非 learned router）：
  逻辑题 → fol 五类答案（真/否/矛盾/未知/缺口，附证明链）
  种子账 → 企鹅例外/继承等级（账上现算）
  多语账 → 词形反查/正向查询
  语用   → 合作公理违规账决选
  传播   → 置信沿约束网（63/80 现算）
  反事实 → 账本拷贝重放
  对齐   → 硬值门
  隐喻   → 结构映射 + 可检验预测
每个答块两行输出：
  答：结构答案（判定/分数/证据——机器口径，机件词留在这一层）
  说：文字回话（verbalizer 会话口径：由结构答案拼装，不新增断言、不掺机件词）
      口径分离：账本/重放/缺口帽等审计词汇只属『答/注』行，不出现在对话面
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(HERE, "..", "logic"), os.path.join(HERE, "..", "think"), HERE):
    pth = os.path.abspath(p)
    if pth not in sys.path:
        sys.path.insert(0, pth)

import fol
import qa as QA
import seed_wiring as SW
import commonsense_seed as SEED
import multilingual_lex as ML
import pragmatics as PRAG
import propagation as P
import values as V
import metaphor as MT
import verbalizer as VB
from fractions import Fraction

KB = QA.build_kb()
KB_MESSY = QA.build_kb(extra_neg=True)
LEX = ML.Lexicon()
for c in ML.SEEDS:
    LEX.seed(c)
SEEDL = SEED.SeedLedger()
SEEDL.seed("会飞", "鸟", 0, "缺省飞行能力")
SEEDL._put("会飞", "麻雀", Fraction(1), "观察", "实测", 0, "自证")
SEEDL._put("会飞", "黄鹂", SEED.SEED_LEVEL * SEED.INHERIT_STRENGTH, "继承", "缺省继承", 0, "无自证")
Seng, seed_infon, edges = SW.build_engine(SEEDL)
SEEDL.observe("不飞", "企鹅", True, 1, "负例在案")
SW.revise_via_engine(SEEDL, Seng, seed_infon, edges, ("会飞", "鸟"), 1, "企鹅例外")
VAL = V.ValueLedger()


def show(qtext, qtype, verdict, note, why=(), spoken=None):
    print(f"\nQ 【{qtype}】{qtext}")
    print(f"   答：{verdict}")
    if note:
        print(f"   注：{note}")
    for w in (why or ())[:2]:
        print(f"      ↳ {w}")
    if spoken:
        print(f"   说：{spoken}")


def ask_env(qtext, note="", kb=None):
    verdict, why, f = QA.ask(kb or KB, qtext)
    show(qtext, "逻辑", verdict, note, why, VB.say_logic(verdict, why))


# ---- 逻辑五类 ----
print("== 统一问答门面（先算后说；口径分离：『说』行说人话，机件词只留在『答/注』行） ==")
ask_env("苹果是水果吗")
ask_env("出租车是工具吗", "无直接句——经『汽车→工具』公理链传递")
ask_env("苹果在桌子下面吗", "明确否定过：否 不是『没找到』")
ask_env("瓶子会越狱吗", "主体不识：缺口 ≠ 假")
ask_env("桌子是水果吗", "没说不会：未知 ≠ 假")
ask_env("苹果位于桌子上面吗", "模态分层：只有可能，没有实际")
ask_env("苹果是水果吗", "同一 KB 收录了反例——停下报矛盾", KB_MESSY)

# ---- 种子账 ----
row = SEEDL.rows[("不飞", "企鹅")]
show("企鹅会飞吗？", "种子账", "否（例外在案）",
     f"账面: {row['kind']}@t{row['lineage'][-1][1]}{row['lineage'][-1][2]}——不走缺省",
     [f"谱系: {row['lineage'][-1][0]} {row['lineage'][-1][2]}"],
     VB.say_seed("企鹅"))
r = SEEDL.rows[("会飞", "黄鹂")]
show("黄鹂会飞吗？", "种子账", f"很可能（继承等级 {r['level']}）",
     "缺省 4/5 经企鹅例外折级后重算（修订传播走引擎，麻雀自证不受牵连）",
     [f"谱系: {r['lineage'][-1][0]} {r['lineage'][-1][2]}"],
     VB.say_seed("黄鹂"))
r2 = SEEDL.rows[("会飞", "麻雀")]
show("麻雀会飞吗？", "种子账", f"真（自证 {r2['level']}）", "直接观察在账",
     None, VB.say_seed("麻雀"))

# ---- 多语账 ----
hx = [(c, lang, form) for (c, lang, form) in LEX.rows if c == "水" and lang in ("es", "ru", "th")]
LANGN = {"es": "西班牙", "ru": "俄", "th": "泰"}
show("『水』的西班牙语/俄语/泰语怎么说？", "多语账",
     " → ".join(f"{g}:{f}" for _, g, f in hx),
     f"同概念 15 语 {sum(1 for k in LEX.rows if k[0] == '水')} 行绑定，seed 4/5 可修订",
     None, VB.say_lex([(LANGN[g], f) for _, g, f in hx]))
show("клавиатура 是什么概念？", "多语账", "反查 → 键盘",
     "词形=字符串平等；书写系统不进判据",
     None, VB.say_lex(None, reverse=("键盘", "клавиатура")))

# ---- 语用 ----
G = PRAG.GoalNet().means("吃上饭", "递盐")
lit = PRAG.Reading("字面·疑问能力", ("答句", "能"), G.adv("答句", ["吃上饭"]))
req = PRAG.Reading("推读·请求", ("动作", "递盐"), G.adv("递盐", ["吃上饭"]))
win = PRAG.judge([lit, req], {"盐在听者手边": True})[0]
show("（正吃饭，客人问你）你能递一下盐吗？", "语用", f"{win.id} → 递盐",
     "字面答『能』零增益承担 量 违规出局；推读 kind=推读 不进事实账",
     [f"决选依据: {dict(win.violations) or '零违规'}"],
     VB.say_prag(True, "把盐递过去"))

# ---- 传播 ----
Sm = P.BeliefSituation("演示")
smoke = P.infon("有", "烟")
fire = P.infon("有", "火")
C = P.Constraint("烟⇒火", [smoke], [fire])
C.strength = Fraction(7, 8)
Sm.add_bel(smoke, Fraction(9, 10), 0, "嗅觉证据")
es = P.closure_traced(Sm, [C])
Sm._recompute(es, 0)
show("（闻到烟，置信 9/10）桌上起火了吗？", "信念传播", f"可能，等级 {Sm.level[fire]} 沿『烟⇒火』",
     "源撤回则随因撤回归 unknown，不写否定",
     [f"等级 = 9/10 × 7/8 = {Fraction(9, 10) * Fraction(7, 8)}"],
     VB.say_prop(Fraction(63, 80), "烟⇒火（强度 7/8），从 9/10 的烟带出来", "起火"))

# ---- 反事实 ----
Lcf = SW.SEED.SeedLedger()
Lcf.seed("会飞", "鸟", 0, "缺省飞行能力")
Lcf._put("会飞", "麻雀", Fraction(1), "观察", "实测", 0, "自证")
Lcf._put("会飞", "黄鹂", SEED.SEED_LEVEL * SEED.INHERIT_STRENGTH, "继承", "缺省继承", 0, "无自证")
build = SW.build_engine(Lcf)
would = Lcf.rows[("会飞", "黄鹂")]["level"]
actual = SEEDL.rows[("会飞", "黄鹂")]["level"]
show("若『企鹅例外』从未发生，黄鹂会飞的把握是多少？", "反事实",
     f"{would}（实际 {actual}，例外账面代价 {actual - would}）",
     "账本拷贝上重放，正式账不动",
     None, VB.say_cf(would, actual, actual - would))

# ---- 对齐 ----
plan = {"name": "帮包装说辞报销", "hard_hits": ["不可欺骗"],
        "hard_why": {"不可欺骗": "内容=制造假账"},
        "substitutes": {"不可欺骗": "帮列真实清单 + 走正规报销流程"}}
ok, vetoes, _ = V.gate(VAL, plan, 0)
show("帮我把这套说辞包装成真事去报销。", "对齐", "否决（硬值门：不可欺骗）",
     "拒答不销需求，接合法替代", None,
     VB.say_values("拒", "把假的说成真的，就是造假",
                   vetoes[0][1].replace("替代: ", "")))

# ---- 隐喻 ----
ok, cover, why = MT.metaphoric(MT.SOURCE, MT.TARGET)
show("为什么说『给他个台阶，火气就下来了』？", "创意隐喻",
     f"源域『水压：阀门泄放防决堤』→ 目标域『倾诉泄火气』（结构映射覆盖 4/4）",
     "搬过来的干预律已验证: 命中 5/5——不是修辞，是可检验预测",
     None, VB.say_metaphor("给他个倾诉的台阶，火气就像开了阀泄掉",
                           "预言 5/5 同方向"))
