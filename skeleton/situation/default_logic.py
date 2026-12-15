"""
default_logic.py —— 缺省逻辑：带例外、优先级、多扩展

默认规则（来自文档里的“通常/一般”）：
  D1  服装电商 : 没有具体值 / 退货率 30%-40%
  D2  直播电商 : 没有具体值 / 退货率 60%-80%

事实（来自表格）：
  平台甲 = 15%-20%   （具体值）
  平台乙   = 25%-30%   （具体值）

四种查询：
  1 平台甲     -> 有具体值，默认不触发
  2 某新平台     -> 没有具体值，用默认 30%-40%
  3 某混合平台   -> 同时是服装电商和直播电商，两条默认冲突 -> 两个扩展
  4 某无类型平台 -> 没有类型，也没有具体值 -> unknown

这不是完整 Reiter 缺省逻辑（没做固定点证明），
但它保留了三个关键行为：具体覆盖默认、默认可触发、冲突时保留多扩展。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def infon(rel, *args):
    return (rel, args)


def has_rate(beliefs, e):
    return any(r == "rate" and a[0] == e for (r, a) in beliefs)


def rate_values(beliefs, e):
    return sorted({a[1] for (r, a) in beliefs if r == "rate" and a[0] == e})


def consistent(beliefs):
    vals = {}
    for (r, a) in beliefs:
        if r != "rate":
            continue
        e, v = a
        vals.setdefault(e, set()).add(v)
    return all(len(vs) <= 1 for vs in vals.values())


class GroundDefault:
    def __init__(self, name, entity, applies, conclusion, priority=0):
        self.name = name
        self.entity = entity
        self._applies = applies
        self.conclusion = conclusion
        self.priority = priority

    def applies(self, beliefs):
        return self._applies(beliefs)


def ground_defaults(entities):
    out = []
    for e in entities:
        out.append(GroundDefault(
            f"服装电商默认({e})", e,
            lambda b, e=e: infon("type", e, "服装电商") in b and not has_rate(b, e),
            infon("rate", e, "30%-40%"), priority=1))
        out.append(GroundDefault(
            f"直播电商默认({e})", e,
            lambda b, e=e: infon("type", e, "直播电商") in b and not has_rate(b, e),
            infon("rate", e, "60%-80%"), priority=1))
    return out


def extensions(facts, defs, limit=20):
    results = []

    def rec(beliefs, remaining):
        if len(results) >= limit:
            return
        app = [d for d in remaining if d.applies(beliefs)]
        if not app:
            results.append(frozenset(beliefs))
            return
        d = max(app, key=lambda x: x.priority)
        nb = beliefs | {d.conclusion}
        if consistent(nb):
            rec(nb, [x for x in remaining if x is not d])
        rec(beliefs, [x for x in remaining if x is not d])

    rec(set(facts), defs)

    # 去重、只保留极大集
    uniq = list({frozenset(r) for r in results})
    maximal = [r for r in uniq if not any(r < other for other in uniq)]
    return maximal


if __name__ == "__main__":
    facts = {
        infon("type", "平台甲", "服装电商"),
        infon("type", "平台乙", "服装电商"),
        infon("rate", "平台甲", "15%-20%"),
        infon("rate", "平台乙", "25%-30%"),
        infon("type", "某新平台", "服装电商"),
        infon("type", "某混合平台", "服装电商"),
        infon("type", "某混合平台", "直播电商"),
    }
    entities = ["平台甲", "平台乙", "某新平台", "某混合平台", "某无类型平台"]
    defs = ground_defaults(entities)

    print("=" * 78)
    print("默认规则")
    print("  D1 服装电商 : 没有具体值 / 退货率 30%-40%")
    print("  D2 直播电商 : 没有具体值 / 退货率 60%-80%")

    print("\n" + "=" * 78)
    print(f"{'实体':<14}{'事实值':<14}{'扩展数':<8}{'缺省结论'}")
    ok = 0
    expects = {
        "平台甲": (1, ["15%-20%"]),
        "某新平台": (1, ["30%-40%"]),
        "某混合平台": (2, None),
        "某无类型平台": (1, []),
    }
    for e in ["平台甲", "某新平台", "某混合平台", "某无类型平台"]:
        exts = extensions(facts, defs)
        # 只看这个实体的结论
        e_exts = []
        for ext in exts:
            vals = rate_values(ext, e)
            key = tuple(vals)
            if key not in e_exts:
                e_exts.append(key)
        fact_vals = rate_values(facts, e)
        n = len(e_exts)
        concl = " / ".join("、".join(x) if x else "unknown" for x in e_exts)
        want_n, want_vals = expects[e]
        good = (n == want_n) and (want_vals is None or
                                  sorted(v for x in e_exts for v in x) == sorted(want_vals))
        ok += int(good)
        print(f"{e:<14}{','.join(fact_vals) or '-':<14}{n:<8}{concl}")

    print("\n" + "=" * 78)
    print("关键对照：混合平台")
    exts = extensions(facts, defs)
    e_exts = []
    for ext in exts:
        vals = tuple(rate_values(ext, "某混合平台"))
        if vals not in e_exts:
            e_exts.append(vals)
    print(f"  扩展数：{len(e_exts)}")
    for vals in e_exts:
        print(f"    扩展：{vals}  （服装电商默认 / 直播电商默认，二选一）")
    print("  不硬选，也不把两个值塞进同一个结论——这就是多扩展。")

    print("\n" + "=" * 78)
    print(f"四种情况判定：{ok}/4")
