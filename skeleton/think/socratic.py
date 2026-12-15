# -*- coding: utf-8 -*-
"""
socratic.py —— 六维追问（缺口驱动，一次一问）。

六维：澄清 → 假设 → 证据 → 视角 → 后果 → 反思

纪律（防"走流程"）：
  ① 不是六连问：按缺口类型选一条三维链，最多 3 轮；
  ② 一次只问一个维度；下一个问题由上一个「回答的特征」决定；
  ③ 同一维最多追一次（答不上来就换维，不纠缠）；
  ④ 用户说「直接解释 / 不知道」立即退出，转讲解，不硬问；
  ⑤ 判据是语言学特征（含糊 / 理由 / 例子 / 对立 / 后果 / 自省），
     不是主题关键词——换任何领域都同一套判据。

用法：
  st = start({"type": "defer", "concept": "监督学习"})
  q = ask(st)                    # 第一问
  q = answer(st, "就是让机器学…")  # 按回答决定下一问或结束

缺口类型：defer（信息不全）/ evidence（无依据）/ multi（多解）/ apply（会说不会用）/ unknown
"""
import re

DIMS = ("澄清", "假设", "证据", "视角", "后果", "反思")
MAX_ROUNDS = 3

_Q = {
    "澄清": "你说的「{c}」具体指哪一种？能给一个具体例子吗？",
    "假设": "这个结论成立，需要先假设什么？如果前提不成立，会怎样？",
    "证据": "你凭什么这么判断？有没有具体依据（数据、原文、或你见过的例子）？",
    "视角": "有没有另一种解释也说得通？换个立场看，结论会不一样吗？",
    "后果": "如果按这个理解去做，最坏会怎样？举一个会出问题的场景。",
    "反思": "你原来是怎么想的？现在哪里变了？下次遇到同类问题会先做什么？",
}
_H = {
    "澄清": "别急着解释，先把「你指的是哪一个」说具体。",
    "假设": "找前提，不是找结论。",
    "证据": "一句「我觉得」不算依据。",
    "视角": "能说出对立面，才算真的想过。",
    "后果": "想到代价，才算会用。",
    "反思": "说出变化，才算学会。",
}

# 缺口 → 三维链（不是六维全上）
ORDERS = {
    "defer":    ("澄清", "假设", "证据"),
    "evidence": ("证据", "视角", "反思"),
    "multi":    ("视角", "证据", "反思"),
    "apply":    ("后果", "证据", "反思"),
    "unknown":  ("澄清", "证据", "反思"),
}

_EXIT = re.compile(r"(直接解释|直接说|直接告诉|跳过|别问了|不想答|不知道|不懂|不会)")
_VAGUE = re.compile(r"(不知道|不清楚|不太清楚|不太懂|不太明白|说不上来|讲不清|搞不清|没想过|忘了|说不好|大概是|可能是|好像|应该吧|差不多|就是那个)")
_REASON = re.compile(r"(因为|所以|由于|导致|原理|本质|之所以|原因是|前提是|依赖于)")
_EXAMPLE = re.compile(r"(例如|比如|举例|比方|拿.{0,8}来说|像.{0,8}一样|我见过|有一次)")
_CONTRAST = re.compile(r"(但是|不过|另一方面|也有人|反过来|另一种|相反|换个角度)")
_CONSEQ = re.compile(r"(会导致|后果|最坏|万一|如果.{0,12}(就|会|则)|影响是)")
_SELFCHECK = re.compile(r"(我原来|我之前|以前|现在明白|学到了|反思|下次|原来以为)")

_SAT = {
    "澄清": lambda f, t: ("vague" not in f) and len(t) >= 8,
    "假设": lambda f, t: "reason" in f,
    "证据": lambda f, t: ("example" in f) or ("reason" in f),
    "视角": lambda f, t: "contrast" in f,
    "后果": lambda f, t: "conseq" in f,
    "反思": lambda f, t: "selfcheck" in f,
}


def classify(text):
    """回答特征（语言学信号，不含主题词）。"""
    t = text or ""
    f = set()
    if _VAGUE.search(t):
        f.add("vague")
    if _REASON.search(t):
        f.add("reason")
    if _EXAMPLE.search(t):
        f.add("example")
    if _CONTRAST.search(t):
        f.add("contrast")
    if _CONSEQ.search(t):
        f.add("conseq")
    if _SELFCHECK.search(t):
        f.add("selfcheck")
    return f


def start(gap):
    """按缺口类型开一条链。gap={"type":..., "concept":...}"""
    g = gap or {}
    gtype = g.get("type") if g.get("type") in ORDERS else "unknown"
    return {
        "type": gtype,
        "concept": (g.get("concept") or "这件事"),
        "order": list(ORDERS[gtype]),
        "i": 0,
        "round": 1,
        "attempts": 0,
        "asked": [],
        "done": False,
        "last": None,
    }


def ask(st):
    """出当前维度的问题（一维一问）。"""
    dim = st["order"][st["i"]]
    out = {
        "dim": dim,
        "round": st["round"],
        "question": _Q[dim].format(c=st["concept"]),
        "hint": _H[dim],
        "attempt": st["attempts"] + 1,
        "can_exit": True,
        "done": False,
    }
    st["asked"].append(dim)
    st["last"] = out
    return out


def answer(st, text):
    """收一个回答 → 推进、重问一次、或结束。"""
    t = (text or "").strip()
    if st["done"]:
        return st.get("result") or dict(st["last"] or {}, done=True)

    if not t:                                   # 空回答：给一次更具体的提示
        st["attempts"] += 1
        if st["attempts"] < 2:
            return ask(st)
        closed = (st["order"][st["i"]], False)
        st["i"] += 1
        st["attempts"] = 0
        st["round"] += 1
        _res = _advance(st)
        _res.update({"dim_done": closed[0], "sat": closed[1]})
        return _res

    if _EXIT.search(t):
        st["done"] = True
        st["result"] = {"done": True, "reason": "用户要求直接解释", "round": st["round"],
                        "explored": _uniq(st["asked"]), "question": None}
        return st["result"]

    dim = st["order"][st["i"]]
    feats = classify(t)
    if _SAT[dim](feats, t):
        closed = (dim, True)
        st["i"] += 1
        st["attempts"] = 0
    else:
        st["attempts"] += 1
        if st["attempts"] < 2:                  # 同一维最多追一次
            return ask(st)
        closed = (dim, False)
        st["i"] += 1
        st["attempts"] = 0
    st["round"] += 1
    _res = _advance(st)
    _res.update({"dim_done": closed[0], "sat": closed[1]})
    return _res


def _advance(st):
    if st["i"] >= len(st["order"]) or st["round"] > MAX_ROUNDS:
        st["done"] = True
        st["result"] = {"done": True, "reason": "该链问完（最多 3 轮）", "round": st["round"] - 1,
                        "explored": _uniq(st["asked"]), "question": None}
        return st["result"]
    return ask(st)


def _uniq(seq):
    out = []
    for x in seq:
        if x not in out:
            out.append(x)
    return out


def render(out):
    """把一问渲染成对话块（网页端可直接用）。"""
    if out.get("done"):
        return f"（结束：{out.get('reason')}；已探索：{'、'.join(out.get('explored') or []) or '无'}）"
    return (f"🤔 【第 {out['round']}/{MAX_ROUNDS} 轮 · {out['dim']}】\n"
            f"{out['question']}\n"
            f"提示：{out['hint']}\n"
            f"[直接解释] 跳过追问")


if __name__ == "__main__":
    print("== 六维追问：缺口驱动 · 一次一问 · 答后推进 ==")
    ok = []

    st = start({"type": "defer", "concept": "监督学习"})
    q1 = ask(st)
    ok.append(q1["dim"] == "澄清" and q1["round"] == 1)
    print(f"【第1题】信息不全 → 第一问 {q1['dim']}（第 {q1['round']} 轮）")

    q2 = answer(st, "就是那个东西吧")
    ok.append(q2["dim"] == "澄清" and q2["attempt"] == 2)
    print(f"【第2题】含糊回答 → 同一维追一次（{q2['dim']} · 第 {q2['attempt']} 次）")

    q3 = answer(st, "还是说不清楚")
    ok.append(q3["dim"] == "假设" and q3["attempt"] == 1)
    print(f"【第3题】答不上来不纠缠 → 换维 {q3['dim']}")

    q4 = answer(st, "因为它需要标注数据，所以前提是有标签")
    ok.append(q4["dim"] == "证据")
    print(f"【第4题】给出理由 → 推进到 {q4['dim']}")

    st2 = start({"type": "evidence", "concept": "过拟合"})
    ask(st2)
    end = None
    for _ in range(MAX_ROUNDS):
        end = answer(st2, "直接解释")
    ok.append(end is not None and end.get("done") and "直接解释" in end.get("reason", ""))
    print(f"【第5题】用户要求直讲 → 立即结束（{end.get('reason')}）")

    st3 = start({"type": "evidence", "concept": "推荐系统"})
    seq = []
    ask(st3)
    for a in ("例如我看过一篇论文有数据", "但是也有人给出相反结论", "我以前只想到算法，现在明白要看数据"):
        r = answer(st3, a)
        seq.append(r.get("dim") or "END")
    ok.append(len(seq) == 3 and seq[-1] == "END" and len(set(seq[:-1])) == 2)
    print(f"【第6题】三轮封顶 → 维度序列 {seq}")

    st4 = start({"type": "defer", "concept": "强化学习"})
    ask(st4)
    a = answer(st4, "比如说下棋")
    b = answer(st4, "直接解释")
    ok.append(b.get("done") is True)
    print(f"【第7题】任何链都能随时退出 → done={b.get('done')}")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
