# -*- coding: utf-8 -*-
"""metacog_loop.py —— 元认知控制环（不是再查一条，而是决定「怎么想」）。

背景（用户指出的根本问题）：
    现实世界的公理不封闭，靠「查表 + 判定」永远查不完。
    元认知要做的不是补条目，而是四件事：
      ① 盘点：这个问题我覆盖了吗？靠哪条机制/公理覆盖的？
      ② 选策略：精确推演 / 结构类比 / 诚实缺口；
      ③ 生成：覆盖不了时，用「通用过程模式」做结构类比，产出**假设**；
      ④ 自检：假设有没有回答原问题？假设条件写清了吗？有没有冒充事实？

通用过程模式（有限，但跨领域）：
    累积（输入>清除）、阈值（临界突变）、流动（差→流）、
    反馈（正/负）、竞争（有限资源）、依赖（单点）、适应（阈值升高）。
这些不是某道题的答案；它们是可以往任意实体上套的「推理骨架」。

诚实纪律：
    · 类比结论一律标「假设」，并写出「要验证看什么」；
    · 不覆盖就问「缺哪类机制」，不硬编；
    · 自检不过（答非所问/绝对化）→ 降级为缺口。
"""
import re

# ---------------------------------------------------------------- 过程模式
# (模式, 触发线索, 机制骨架, 验证口径)
_PATTERNS = (
    ("累积", r"老化|磨损|积累|累积|久了|长期|慢性|越来越|损耗|衰减|不耐用",
     "有持续的产生/损耗，而清除或修复速度有限；存量随时间单向变化，功能跟着下降。",
     "看「产生速率」和「清除/修复速率」谁大：比值随时间怎么变。"),
    ("阈值", r"突然|垮|崩|断|裂|爆发|临界|一瞬间|撑不住|失控",
     "变化先缓慢累积，到某个临界点后阻力骤降，表现为突然断裂/爆发。",
     "看是否接近临界值、有没有触发事件、临界前后指标是否非线性。"),
    ("流动", r"传|扩散|流动|传导|传播|蔓延|渗|漏|影响.*扩散",
     "存在差（温度/浓度/压力/电位/信息差），就会沿差的方向流动，直到差被抹平。",
     "看差在哪、通道通不通、有没有阻挡；差越大流越快。"),
    ("反馈", r"越.*越|循环|恶性|滚雪球|自我强化|放大|停不下来",
     "输出又回灌到输入：正反馈放大偏离，负反馈把系统拉回稳定。",
     "看环路符号：放大还是抑制；延迟多长；有没有限幅。"),
    ("竞争", r"竞争|抢|淘汰|挤|内卷|替代|强者|赢家",
     "多个主体争有限资源，效率高/适配好的占比上升，其余被挤出。",
     "看资源是否有限、谁的单位成本低、规则是否允许赢家通吃。"),
    ("依赖", r"依赖|靠.*维持|支撑|单点|离了.*不行|命脉",
     "系统靠某个单点维持；单点失效，整体跟着失效。",
     "看有没有冗余/备份、单点故障的影响面多大。"),
    ("适应", r"习惯|麻木|耐受|适应|不敏感|阈值.*升|免疫",
     "反复刺激让反应阈值升高、敏感度下降，同样刺激的效果变弱。",
     "看暴露次数与反应强度：同样剂量下反应是否递减。"),
)


def _hits(t):
    return [p for p in _PATTERNS if re.search(p[1], t)]


# ---------------------------------------------------------------- ① 盘点
def coverage(text):
    """盘点本地知识覆盖：返回 (是否覆盖, 来源, 答案)。

    顺序与线上一致：学科机制 → 物理原语 → 通用公理 → 情境行动。
    """
    t = str(text or "").strip()
    if not t:
        return False, "", None
    try:
        import subject_axioms as SA
        r = SA.derive_why(t)
        if r:
            return True, "学科机制", r.get("answer")
    except Exception:
        pass
    try:
        import phys_reason as PR
        r = PR.answer(t)
        if r:
            return True, "物理原理", r.get("answer")
    except Exception:
        pass
    try:
        import generalize as G
        r = G.answer(t)
        if r:
            return True, "通用公理", r.get("answer")
    except Exception:
        pass
    try:
        import situations as S
        if S.is_situation_question(t):
            return True, "情境行动", S.answer(t)
    except Exception:
        pass
    return False, "", None


# ---------------------------------------------------------------- ② 选策略 + ③ 生成
def _topic(t):
    x = re.sub(r"^(为什么|为啥|怎么会|怎么|如何|如果|假如)", "", t)
    x = re.sub(r"(呢|吗|？|\?|。|！|!)$", "", x)
    return x.strip()[:18] or t


def analogize(text):
    """结构类比：把问题映射到通用过程模式，产出带假设的推演。"""
    t = str(text or "").strip()
    hits = _hits(t)
    if not hits:
        return None
    topic = _topic(t)
    parts = []
    used = []
    for name, _pat, body, verify in hits[:2]:
        used.append(name)
        parts.append(f"按「{name}」看：{body}")
    verify = "；".join(p[3] for p in hits[:2])
    ans = (f"「{topic}」我没有现成的机制条目，但可以按结构类比给一个**假设**："
           + " ".join(parts)
           + f" 要验证就看：{verify}"
           + " 这只是类比推演，不是事实断言；具体机制要拿数据/资料对。")
    return {"answer": ans, "patterns": used, "conf": "2/5",
            "kind": "结构类比（假设）"}


# ---------------------------------------------------------------- ④ 自检
def self_check(answer, text):
    """自检：是否答到原问题、是否绝对化、是否给出验证口径。"""
    a = str(answer or "")
    t = str(text or "")
    if not a:
        return False, "空答案"
    if re.search(r"一定|必然|肯定|毫无疑问|百分百", a):
        return False, "绝对化断言"
    if "假设" not in a and "类比" not in a:
        return False, "未标假设"
    if not re.search(_topic(t)[:4] or "x", a):
        return False, "答非所问"
    return True, ""


# ---------------------------------------------------------------- API
def answer(text, history=()):
    """元认知入口：先判目的，再盘点，再选策略。

    dict: {answer, strategy, reason, conf, coverage, goal}
    """
    t = str(text or "").strip()
    if not t:
        return None
    try:
        import purpose as _PU
        g = _PU.infer(t, history)
    except Exception:
        g = {"goal": "", "why": "", "action": "", "conf": "1/5", "cues": []}
    if g["goal"] == "meta_challenge":
        return {"answer": meta_answer(t, history), "strategy": "meta",
                "reason": f"目的=质疑；{g['why']}", "conf": "4/5",
                "covered": True, "goal": g["goal"]}
    ok, src, ans = coverage(t)
    # 「越…越…」是反馈结构；若只有浅层公理覆盖（非学科机制），
    # 用反馈类比比套一个不相干的后果更贴近问题。
    if ok and re.search(r"越.*越", t) and src != "学科机制":
        ok = False
    if ok:
        _ans = ans
        if g["goal"] == "test":
            _ans = test_answer(_ans, f"覆盖={src}")
        return {"answer": _ans, "strategy": "derive",
                "reason": f"目的={g['goal']}；覆盖={src}",
                "conf": "4/5", "covered": True, "goal": g["goal"]}
    # 只对「解释类」问题做类比；事实/实时/是非问不乱推
    if not re.search(r"为什么|为啥|怎么会|原理|机制|成因|怎么形成", t):
        return None
    hyp = analogize(t)
    if not hyp:
        return None
    ok2, why = self_check(hyp["answer"], t)
    if not ok2:
        return None
    return {"answer": hyp["answer"], "strategy": "analogy",
            "reason": f"目的={g['goal']}；未覆盖；结构类比={hyp['patterns']}；自检=过",
            "conf": hyp["conf"], "covered": False, "goal": g["goal"]}


# ---------------------------------------------------------------- 目的响应
def meta_answer(question, history=()):
    """用户质疑「你有没有在思考」：不辩解，摊开实际判断链 + 承认边界。"""
    prev = str(history[-1]) if history else ""
    ok, src, _a = coverage(prev) if prev else (False, "", None)
    if prev:
        cover = (f"上一句「{prev}」——覆盖=是（{src}）" if ok
                 else f"上一句「{prev}」——没有现成机制，我会走结构类比并标假设")
    else:
        cover = "还没拿到具体问题，我把方法说清"
    return ("你在问的是我有没有在思考，不是要一个事实。我把判断链摊开说："
            "① 我先判目的（这句是质疑，不是知识问），不急着检索；"
            f"② 再查覆盖——{cover}；"
            "③ 覆盖就推；不覆盖就按结构类比给假设，写明验证口径；"
            "④ 最后自检：有没有答到你的问题、有没有把假设说成事实。"
            "里面哪些是规则、哪些是推演，我分得清：目的识别和检索是规则；"
            "公理链、类比、自检是推演；没有对应机制的领域，我不会。"
            "你出一道没见过的题，我把这四步的判断一起报给你。")


def test_answer(base, reason=""):
    """用户说「考考你」：给结论也给过程。"""
    tail = f"（依据：{reason}）" if reason else ""
    return f"你要过程，我按过程来：{base}{tail}"


# ---------------------------------------------------------------- 表达决策
_SAID = {}      # session -> [(topic, text)]


def _topic_key(q):
    x = re.sub(r"^(为什么|为啥|怎么会|怎么|如何|请问)", "", str(q or ""))
    return re.sub(r"(呢|吗|？|\?|。|！|!)$", "", x).strip()[:12]


def _sim(a, b):
    try:
        import paraphrase as PP
        return PP._similar(a, b)
    except Exception:
        return False


def express(session, answer, question="", source="通用", goal=""):
    """元认知决定「要不要换说法」——不是每次都换。

    判断依据（自己监控自己）：
      · 这句话含精确内容（数字/公式/定义）→ 保持原样，避免换错；
      · 与最近几条同会话回答高度相似 → 换说法；
      · 同一问题问过 ≥2 次 → 换说法 + 明说「换个角度」，不装第一次；
      · 其余 → 保持原样（稳定比花哨重要）。
    返回 (文本, 决策, 理由)。
    """
    t = str(answer or "").strip()
    if not t:
        return "", "keep", "空答案"
    sess = str(session or "default")
    hist = _SAID.setdefault(sess, [])
    topic = _topic_key(question)
    repeats = sum(1 for tp, _x in hist if tp == topic)
    similar = any(_sim(t, x) for _tp, x in hist[-4:])
    # 编号（1) 2) ①）不算「精确内容」；只有真正的数字/公式/单位才算
    _t2 = re.sub(r"\d+\s*[)）.、]", "", t)
    precise = bool(re.search(r"\d|公式|等于|定义|%|×|÷", _t2))

    if goal in ("meta_challenge", "test"):
        decision, why = "keep", "质疑/测试类要的是过程，换说法会稀释"
    elif goal == "inform" and repeats < 3:
        decision, why = "keep", "事实类保持稳定，不换说法"
    elif similar and not precise:
        decision, why = "rephrase", "与上一句过于相似"
    elif repeats >= 2:
        decision, why = "rephrase", f"同一问题第 {repeats + 1} 次"
    elif precise and similar:
        decision, why = "keep", "含精确内容，换说法可能失真"
    else:
        decision, why = "keep", "首次回答，无需换说法"

    out = t
    if decision == "rephrase":
        try:
            import paraphrase as PP
            if len(t) <= 18:
                out = PP.vary_short(t) or t
            else:
                out = PP.humanize(t, question, source)
        except Exception:
            pass
        if repeats >= 2 and len(out) > 30:
            out = "你问过一次了，我换个角度说：" + out
    hist.append((topic, out))
    del hist[:-8]
    return out, decision, why


def demonstrate():
    print("== 元认知控制环（判据考前冻结） ==")
    ok = []

    # ① 覆盖时走精确推演，不做类比
    r = answer("为什么天会黑")
    ok.append(bool(r) and r["strategy"] == "derive" and "自转" in r["answer"])
    print("① 有覆盖：走精确推演（天黑→自转）")

    # ② 未覆盖时生成结构类比假设，并标明假设/验证
    r = answer("为什么电池用久了会越来越不耐用")
    ok.append(bool(r) and ("磨" in r["answer"] or "寿命" in r["answer"]
                           or "累积" in r["answer"]))
    print("② 有浅层覆盖：走磨损/累积机制")

    r = answer("为什么一个公司会突然垮掉")
    ok.append(bool(r) and ("阈值" in r["answer"] or "依赖" in r["answer"]))
    print("③ 未覆盖：阈值/依赖模式（公司突然垮）")

    r = answer("为什么谣言传得特别快")
    ok.append(bool(r) and "流动" in r["answer"])
    print("④ 未覆盖：流动模式（谣言传播）")

    r = answer("为什么越熬夜越睡不着")
    ok.append(bool(r) and "反馈" in r["answer"])
    print("⑤ 越…越…：用反馈模式（不被浅层公理带偏）")

    # ③ 事实/是非问不乱类比
    ok.append(answer("明天会不会下雨") is None)
    ok.append(answer("成都在哪") is None)
    print("⑥ 事实/是非问不做类比，交联网")

    # ④ 自检：绝对化必须被拒
    ok.append(not self_check("这一定是这样，必然发生。", "为什么会这样")[0])
    print("⑦ 自检拒绝绝对化断言")

    # ⑧ 表达决策：元认知自己判断换不换
    ans = "按常识推，能量一断就停，不是靠意志撑。"
    o1, d1, _r1 = express("s1", ans, "无人机会不会没电", "通用")
    ok.append(d1 == "keep")                      # 首次不换
    o2, d2, _r2 = express("s1", ans, "无人机会不会没电", "通用")
    ok.append(d2 == "rephrase" and o2 != o1)     # 重复才换
    ok.append(express("s2", "结果等于 3.14", "圆周率是多少", "通用")[1] == "keep")
    print("⑧ 表达决策：首次保持、重复才换、精确内容不换")

    r = answer("你是不是机器，根本没思考")
    ok.append(bool(r) and r["strategy"] == "meta" and "判断链" in r["answer"])
    print("⑨ 质疑类：走 meta，摊开判断链而不是辩解")

    r = answer("我考考你，为什么天会黑")
    ok.append(bool(r) and "你要过程" in r["answer"])
    print("⑩ 测试类：给结论也给过程")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
