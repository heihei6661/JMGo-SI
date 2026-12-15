"""
semantic.py —— 语法 → 逻辑式 → 推理（纯符号，无浮点权重、无梯度）

核心区别（相对 graph/parse.py 的模板）：
  模板产出的是"边 + 极性标签"；
  这里产出的是逻辑式，量词/否定/模态有正确的辖域，
  推理机可以对它做代入、证明、找矛盾。

代价也很明确：覆盖 = 词表 × 语法规则，两者都是手写/人工维护的。
好处是失败是"响"的：解析不出来就是解析不出来，不会给你一个高置信的错结构。
"""
import fol
from fol import Atom, Not, And, Imp, All, Exists, Dia, Box, Const, Var, pp

# ---------------- 词表（词 → 句法类 + 语义） ----------------
LEX = {
    "苹果": [("N", {"pred": "apple", "name": "apple"})],
    "水果": [("N", {"pred": "fruit", "name": "fruit"})],
    "梨":   [("N", {"pred": "pear", "name": "pear"})],
    "桌子": [("N", {"pred": "table", "name": "table"})],
    "汽车": [("N", {"pred": "car", "name": "car"})],
    "工具": [("N", {"pred": "tool", "name": "tool"})],
    "蔬菜": [("N", {"pred": "vegetable", "name": "vegetable"})],
    "出租车": [("N", {"pred": "taxi", "name": "taxi"})],
    "所有": [("DET", {"q": "all"})],
    "每个": [("DET", {"q": "all"})],
    "有些": [("DET", {"q": "exists"})],
    "是":   [("COP", {"pred": "is_a"})],
    "位于": [("V", {"pred": "located_on"})],
    "在":   [("V", {"pred": "located_at"})],
    "不":   [("NEG", {})],
    "没":   [("NEG", {})],
    "可能": [("MOD", {"m": "dia"})],
    "一定": [("MOD", {"m": "box"})],
    "都":   [("FOCUS", {})],
    "也":   [("FOCUS", {})],
    "上面": [("POST", {"suffix": "_top"})],
    "下面": [("POST", {"suffix": "_bottom"})],
}

MAXLEN = max(len(w) for w in LEX)


def tokenize(text):
    """最长匹配；词表外的字原样保留为 UNK（解析会失败，成为缺口）"""
    toks, spans, i, buf = [], [], 0, ""
    while i < len(text):
        hit = None
        for L in range(min(MAXLEN, len(text) - i), 0, -1):
            if text[i:i + L] in LEX:
                hit = text[i:i + L]
                break
        if hit:
            if buf:
                spans.append(buf); buf = ""
            toks.append(hit)
            i += len(hit)
        else:
            toks.append(("UNK", text[i]))
            buf += text[i]
            i += 1
    if buf:
        spans.append(buf)
    return toks, spans


# ---------------- CYK 解析（带语义组合） ----------------
def parse(tokens):
    n = len(tokens)
    chart = {}
    vid = [0]

    def add(i, j, item):
        chart.setdefault((i, j), []).append(item)
        # 一元提升：N → NP_e（CYK 是二叉规则，一元规则要单独补）
        if item["cat"] == "N":
            d = item["data"]
            chart[(i, j)].append({"cat": "NP_e", "ent": d["name"], "pred": d["pred"]})

    for i, t in enumerate(tokens):
        if isinstance(t, tuple):
            continue
        for cat, data in LEX[t]:
            add(i, i + 1, {"cat": cat, "data": data})

    def fresh():
        vid[0] += 1
        return f"x{vid[0]}"

    def combine(a, b):
        ca, cb = a["cat"], b["cat"]
        out = []
        if ca == "N" and cb == "POST":
            d = a["data"]
            out.append({"cat": "NP_e", "ent": d["name"] + b["data"]["suffix"], "pred": d["pred"]})
        if ca == "DET" and cb == "N":
            out.append({"cat": "NP_q", "q": a["data"]["q"], "pred": b["data"]["pred"]})
        if ca in ("V", "COP") and cb == "NP_e":
            pred = a["data"]["pred"]
            ent = b["ent"]
            out.append({"cat": "VP", "fn": (lambda pred, ent: (lambda x: Atom(pred, x, Const(ent))))(pred, ent)})
        if ca == "NEG" and cb == "VP":
            f = b["fn"]
            out.append({"cat": "VP", "fn": (lambda f: (lambda x: Not(f(x))))(f)})
        if ca == "MOD" and cb == "VP":
            f = b["fn"]
            m = a["data"]["m"]
            out.append({"cat": "VP", "fn": (lambda f, m: (lambda x: (Dia if m == "dia" else Box)(f(x))))(f, m)})
        if ca == "FOCUS" and cb == "VP":
            out.append({"cat": "VP", "fn": b["fn"]})
        if ca == "NP_e" and cb == "VP":
            form = b["fn"](Const(a["ent"]))
            out.append({"cat": "S", "form": form, "preds": [(a["pred"], a["ent"])]})
        if ca == "NP_q" and cb == "VP":
            v = fresh()
            body = b["fn"](Var(v))
            p = Atom(a["pred"], Var(v))
            form = All(v, Imp(p, body)) if a["q"] == "all" else Exists(v, And(p, body))
            out.append({"cat": "S", "form": form, "preds": []})
        return out

    for L in range(2, n + 1):
        for i in range(0, n - L + 1):
            j = i + L
            for k in range(i + 1, j):
                for a in chart.get((i, k), []):
                    for b in chart.get((k, j), []):
                        for item in combine(a, b):
                            add(i, j, item)
    return chart.get((0, n), [])


# ---------------- 句子 → 逻辑式 ----------------
def clauses(text):
    import re
    return [c.strip() for c in re.split(r"[，。；;！？!?]", text) if c.strip()]


def compile_text(text, kb, last_ent=None, notes=None):
    """把一段话编译进 KB。返回 (成功条数, 缺口列表, 新 last_ent)"""
    notes = notes if notes is not None else []
    ok = 0
    gaps = []
    for c in clauses(text):
        toks, unknown = tokenize(c)
        if unknown:
            gaps += unknown
            notes.append(f"「{c}」含词表外字符 {unknown}，不解析")
            continue
        parses = parse(toks)
        S = [p for p in parses if p["cat"] == "S"]
        VP = [p for p in parses if p["cat"] == "VP"]
        if S:
            best = S[0]
            kb.add(best["form"], note=c)
            for (pred, ent) in best["preds"]:
                kb.add(Atom(pred, Const(ent)), note=f"实例:{ent}")
            ok += 1
            notes.append(f"「{c}」→ {pp(best['form'])}")
            if len(S) > 1:
                notes.append(f"  （歧义 {len(S)} 种，取第一种）")
        elif VP and last_ent:
            form = VP[0]["fn"](Const(last_ent))
            kb.add(form, note=c)
            ok += 1
            notes.append(f"「{c}」省略主语 → {pp(form)}")
        elif VP and not last_ent:
            notes.append(f"「{c}」是谓词短语但缺主语，拒建（不猜）")
            gaps.append("<缺主语>")
        else:
            notes.append(f"「{c}」解析失败：没有合法句法树")
            gaps.append("<解析失败>")
    return ok, gaps, last_ent


if __name__ == "__main__":
    TESTS = [
        "苹果是水果",
        "苹果不是水果",
        "所有苹果都是水果",
        "苹果可能位于桌子上面",
        "苹果不在桌子上面",
        "不是苹果，是梨",
        "中微子震荡是一种微观粒子现象",
    ]
    print("=" * 72)
    print("语法 → 逻辑式（纯符号）")
    for t in TESTS:
        kb = fol.KB()
        notes = []
        compile_text(t, kb, notes=notes)
        print(f"\n句：{t}")
        for n in notes:
            print(f"  {n}")

    print("\n" + "=" * 72)
    print("推理：所有苹果都是水果 + 已知个体「苹果」属于苹果类 -> 苹果是水果")
    kb = fol.KB()
    compile_text("所有苹果都是水果", kb)
    kb.add(Atom("apple", Const("apple")), note="已知个体")
    ok, trace = kb.prove(Atom("is_a", Const("apple"), Const("fruit")))
    print(f"  可证：{ok}")
    for line in trace:
        print(f"    {line}")

    print("\n" + "=" * 72)
    print("矛盾检测：同时说「苹果是水果」和「苹果不是水果」")
    kb2 = fol.KB()
    compile_text("苹果是水果", kb2)
    compile_text("苹果不是水果", kb2)
    ok, trace = kb2.prove(Atom("is_a", Const("apple"), Const("fruit")))
    for (nfact, nnote) in kb2.neg:
        hit, ntr = kb2.prove(nfact)
        if hit:
            print(f"  发现矛盾：{pp(nfact)}")
            print(f"    正证据：{' / '.join(trace)}")
            print(f"    负证据：{nnote} 断言了 ¬{pp(nfact)}")

    print("\n" + "=" * 72)
    print("解析失败 = 缺口（不会造出高置信的错结构）")
    kb3 = fol.KB()
    notes = []
    okc, gaps, _ = compile_text("中微子震荡是一种微观粒子现象", kb3, notes=notes)
    print(f"  成功 {okc} 条，缺口 {gaps}")
    for n in notes:
        print(f"  {n}")
