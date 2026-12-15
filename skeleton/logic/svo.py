"""
svo.py —— 从现有句法解析里读主谓宾（只覆盖词表/规则内的句子）

不新造解析器；只是把 semantic.py 产出的逻辑式拆成 SVO。
覆盖外的词 -> tokenize 报 UNK -> 解析失败 -> 明确输出“不解析”。
"""
import semantic as S
import fol


def unwrap(f):
    neg, mod = False, None
    while f[0] in ("not", "dia", "box"):
        if f[0] == "not":
            neg = not neg
        else:
            mod = f[0]
        f = f[1]
    return f, neg, mod


def svo_of(form):
    f, neg, mod = unwrap(form)
    if f[0] == "atom":
        pred, args = f[1], f[2]
        if len(args) == 2 and args[0][0] == "const" and args[1][0] == "const":
            return {"s": args[0][1], "p": pred, "o": args[1][1],
                    "neg": neg, "mod": mod}
        if len(args) == 1 and args[0][0] == "const":
            return {"s": args[0][1], "p": pred, "o": None,
                    "neg": neg, "mod": mod}
    if f[0] in ("all", "exists"):
        return {"quant": "∀" if f[0] == "all" else "∃",
                "var": f[1], "form": fol.pp(f), "neg": neg, "mod": mod}
    return None


def parse_svo(text):
    toks, unknown = S.tokenize(text)
    if unknown:
        return None, f"词表外：{unknown}"
    parses = S.parse(toks)
    ss = [p for p in parses if p["cat"] == "S"]
    if not ss:
        return None, "没有合法句法树"
    # 辖域守卫：量词 + “不都/不全是” 时，否定辖域不唯一，不硬给一个读法
    if any(k in text for k in ("不都", "不全是", "不全是")):
        return {"scope_ambiguous": True,
                "form": fol.pp(ss[0]["form"]),
                "readings": ["¬∀（不是所有）", "∀¬（所有都不）"]}, None
    return svo_of(ss[0]["form"]), None


if __name__ == "__main__":
    TESTS = [
        "苹果是水果",
        "梨是水果",
        "苹果不在桌子上面",
        "苹果可能位于桌子上面",
        "苹果位于桌子上面",
        "所有苹果都是水果",
        "张三昨天在图书馆借了一本书",
        "系统把端口改成了 3000",
        "金属球会滚",
        "苹果会滚",
        "The system deployed version 1.1",
    ]
    print("=" * 96)
    print(f"{'句子':<28}{'SVO / 量化':<40}{'结果'}")
    print("=" * 96)
    ok = 0
    for t in TESTS:
        r, err = parse_svo(t)
        if r is None:
            print(f"{t:<28}{'-':<40}{err}")
        else:
            ok += 1
            if "quant" in r:
                desc = r["form"]
            else:
                desc = f"({r['s']}, {r['p']}, {r['o']})"
                if r["neg"]:
                    desc += " [否定]"
                if r["mod"]:
                    desc += f" [{r['mod']}]"
            print(f"{t:<28}{desc:<40}解析")
    print("=" * 96)
    print(f"解析成功 {ok}/{len(TESTS)}")
    print("\n读法")
    print("  前 6 句在词表/规则内：主谓宾或量化式能读出来。")
    print("  后 5 句是真实句子：词表外 -> 直接失败，不硬猜。")
