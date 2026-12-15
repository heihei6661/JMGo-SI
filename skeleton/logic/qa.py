"""
qa.py —— 10 个问题，看它怎么答

答案分五类，这是符号系统相对大模型最重要的区别：
  真    有证明（附证明链）
  否    有明确否定（不是"没找到"，是对立面被断言过）
  矛盾  正反都能证明
  未知  两边都证不出 —— 不等于假
  缺口  概念本身不认识（词表外）

问题覆盖：事实 / 传递推导 / 显式否定 / 证不出 / 模态 / 缺口 / 矛盾。
"""
import fol
import semantic as S
from fol import Atom, Not, Dia, pp


def formula_of(text):
    """把陈述句编译成逻辑式，但不写进 KB"""
    toks, unknown = S.tokenize(text)
    if unknown:
        return None, unknown
    parses = S.parse(toks)
    for p in parses:
        if p["cat"] == "S":
            return p["form"], []
    return None, []


def build_kb(extra_neg=False):
    kb = fol.KB()
    try:
        import autolearn as AL
        AL.ensure_lex()          # 地名账的词进词表（server 重启后词表不空）
    except Exception:
        pass
    stmts = [
        "苹果是水果",
        "梨是水果",
        "出租车是汽车",
        "所有汽车都是工具",
        "苹果可能位于桌子上面",
        "苹果不在桌子下面",
        "苹果不是蔬菜",
    ]
    if extra_neg:
        stmts.append("苹果不是水果")
    for s in stmts:
        S.compile_text(s, kb)
    # 类别成员公理：X 是 Y  =>  Y(X)
    for (f, _) in list(kb.facts):
        if f[0] == "atom" and f[1] == "is_a" and len(f[2]) == 2:
            x, y = f[2]
            if x[0] == "const" and y[0] == "const":
                kb.facts.append((Atom(y[1], x), f"类别成员:{pp(y)}"))
    return kb


def ask(kb, qtext):
    body = qtext.rstrip("？?吗呢 ")
    q, unknown = formula_of(body)
    if unknown:
        return "缺口", [f"词表外片段 {unknown}，不解析"], None
    if q is None:
        return "缺口", ["解析失败：没有合法句法树"], None

    pos, ptr = kb.prove(q)
    negf = q if q[0] == "atom" else None
    neg, ntr = kb.prove_neg(negf) if negf is not None else (False, [])

    if pos and neg:
        return "矛盾", ptr + ntr, q
    if pos:
        return "真", ptr, q
    if neg:
        return "否", ntr, q

    # 证不出原子，看看是不是只能证到"可能"
    if q[0] == "atom":
        mpos, mtr = kb.prove(Dia(q))
        if mpos:
            return "只证到『可能』", mtr, q
    return "未知", ["正反都证不出（不代表为假）"], q


def show(kb, qtext, note=""):
    verdict, why, q = ask(kb, qtext)
    print(f"\n问：{qtext}")
    if q is not None:
        print(f"  逻辑式：{pp(q)}")
    print(f"  答：{verdict}" + (f"   {note}" if note else ""))
    for w in why:
        print(f"      {w}")


if __name__ == "__main__":
    kb = build_kb()
    print("=" * 74)
    print("知识库：")
    for (f, note) in kb.facts:
        print(f"  {pp(f):<34} [{note}]")
    print("  规则：")
    for ((h, body), note) in kb.rules:
        print(f"  {pp(h)}  ←  {', '.join(pp(b) for b in body)}   [{note}]")
    print("  否定：")
    for (f, note) in kb.neg:
        print(f"  ¬{pp(f):<33} [{note}]")

    print("\n" + "=" * 74)
    print("10 个问题")
    print("=" * 74)
    show(kb, "苹果是水果吗")
    show(kb, "梨是水果吗")
    show(kb, "出租车是工具吗", "（没有直接说过，经 汽车 传递）")
    show(kb, "苹果是蔬菜吗", "（知识库里明确否定过）")
    show(kb, "苹果在桌子下面吗", "（明确否定过）")
    show(kb, "桌子是水果吗", "（没说不会，是没证据）")
    show(kb, "苹果可能位于桌子上面吗")
    show(kb, "苹果位于桌子上面吗", "（只有『可能』，没有『实际』）")
    show(kb, "中微子震荡是一种物理效应吗", "（概念不在词表里）")

    print("\n" + "-" * 74)
    kb2 = build_kb(extra_neg=True)
    show(kb2, "苹果是水果吗", "（这一版同时收录了『苹果不是水果』）")

    print("\n" + "=" * 74)
    print("五类答案的含义")
    print("=" * 74)
    for k, v in [
        ("真", "有证明链，可逐条回溯"),
        ("否", "对立面被明确断言过，不是没找到"),
        ("矛盾", "正反都能证明，必须停下来"),
        ("未知", "正反都证不出；不代表假，但也不能用"),
        ("缺口", "概念本身不认识，先去补定义"),
    ]:
        print(f"  {k:<4} {v}")
