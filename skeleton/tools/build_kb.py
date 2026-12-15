# -*- coding: utf-8 -*-
"""build_kb.py —— 构建纯符号知识库：10 万三元组 + 1 万规则/模式。

数据来源（全部本地、无网络、不可训练）：
  · logic/commonsense_book.json  5 万条常识三元组（主语/谓词/宾语/出处/置信）
  · logic/geo_base.tsv           GeoNames 地名账（名称/纬度/经度/国家/人口）
  · logic/generalize.py          类-属性规则（转成 infer 规则）
  · 地名后缀                     别名归一规则（北京市→北京）

用法：
  python3 tools/build_kb.py            # 重建
  python3 tools/build_kb.py --stats    # 只看统计
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "logic"))

import kb  # noqa: E402

CS_BOOK = os.path.join(ROOT, "logic", "commonsense_book.json")
GEO = os.path.join(ROOT, "logic", "geo_base.tsv")

TRIPLE_TARGET = 100_000
RULE_TARGET = 10_000
GEO_ROWS = 12_500          # ×4 条/行 = 5 万


def load_commonsense():
    with open(CS_BOOK, encoding="utf-8") as fh:
        data = json.load(fh)
    rows = []
    for x in data:
        s, p, o = x.get("subject"), x.get("predicate"), x.get("object")
        if not (s and p and o):
            continue
        src = "、".join((x.get("sources") or ["内置常识库"])[:1])
        rows.append((str(s), str(p), str(o), src, int(x.get("conf", 80))))
    return rows, data


def load_geo():
    rows = []
    with open(GEO, encoding="utf-8") as fh:
        for line in fh:
            f = line.rstrip("\n").split("\t")
            if len(f) < 6:
                continue
            try:
                pop = int(float(f[5]))
            except (ValueError, TypeError):
                pop = 0
            rows.append((f[0], f[1], f[2], f[3], f[4], pop))
    rows.sort(key=lambda x: -x[5])
    return rows


def geo_triples(rows, n):
    out = []
    for name, lat, lng, admin1, country, pop in rows[:n]:
        src = "GeoNames"
        out.append((name, "纬度", lat, src, 80))
        out.append((name, "经度", lng, src, 80))
        out.append((name, "位于国家", country, src, 75))
        out.append((name, "人口", str(pop), src, 70))
    return out


def query_rules(preds):
    tpls = (
        "{p}", "{p}是什么", "什么是{p}", "{p}是多少", "查{p}", "问{p}",
        "{p}怎么样", "他的{p}", "它的{p}", "关于{p}", "{p}的定义",
        "{p}是啥", "求{p}", "{p}多少", "这个{p}", "那个{p}",
        "谁的{p}", "{p}有哪些", "{p}在哪", "{p}怎么算",
    )
    out = []
    for p in preds:
        for i, t in enumerate(tpls):
            out.append(("query", f"{p}#{i}", t.format(p=p), p, 75, "常识谓词"))
    return out


def geo_query_rules():
    rels = ("人口", "经度", "纬度", "位于国家")
    tpls = (
        "{p}", "{p}是多少", "{p}多少", "查{p}", "{p}在哪", "他的{p}",
        "{p}是什么", "问一下{p}", "{p}数据", "这个{p}",
        "那个{p}", "{p}怎么样", "给我{p}", "{p}有没有",
        "求{p}", "{p}是多少来着", "看{p}", "{p}值", "关于{p}", "{p}信息",
    )
    return [("query", f"geo:{p}#{i}", t.format(p=p), p, 80, "GeoNames")
            for p in rels for i, t in enumerate(tpls)]


def alias_rules(geo_rows, need):
    out = []
    suffixes = ("市", "县", "区", "镇", "村", "旗", "盟", "州")
    seen = set()
    for name, *_ in geo_rows:
        if name in seen or len(name) < 3:
            continue
        for suf in suffixes:
            if name.endswith(suf) and len(name) > len(suf) + 1:
                canon = name[:-len(suf)]
                if canon != name:
                    out.append(("alias", f"{name}→{canon}", name, canon, 95,
                                "地名后缀"))
                    seen.add(name)
                break
        if len(out) >= need:
            break
    return out


def infer_rules():
    out = []
    try:
        import generalize as G
        for i, ((rc, rp), (_cc, cp)) in enumerate(G._RULES):
            out.append(("infer", f"rule{i}", json.dumps(
                {"class": rc, "if": rp}, ensure_ascii=False), cp, 80,
                "类公理"))
        for cls, parents in G._ISA.items():
            for par in parents:
                out.append(("infer", f"isa:{cls}->{par}",
                            json.dumps({"class": cls}, ensure_ascii=False),
                            par, 90, "类继承"))
    except Exception:
        pass
    return out


def category_rules(cs_data):
    cats = {}
    for x in cs_data:
        cat = x.get("category") or "通用"
        p = x.get("predicate")
        if p:
            cats.setdefault(cat, set()).add(p)
    out = []
    for cat, preds in cats.items():
        for p in list(preds)[:8]:
            out.append(("infer", f"cat:{cat}:{p}",
                        json.dumps({"category": cat}, ensure_ascii=False),
                        p, 70, "常识分类"))
    return out


def main():
    if "--stats" in sys.argv:
        print(kb.stats())
        return
    kb.reset()
    kb.connect()

    cs_rows, cs_data = load_commonsense()
    geo_all = load_geo()
    geo_rows = geo_all[:GEO_ROWS]
    g_rows = geo_triples(geo_rows, GEO_ROWS)

    triples = cs_rows[:TRIPLE_TARGET - len(g_rows)] + g_rows
    kb.add_triples(triples)

    preds = sorted({r for _s, r, _o, _src, _c in cs_rows})
    rules = query_rules(preds) + geo_query_rules()
    need_alias = max(0, RULE_TARGET - len(rules) - len(infer_rules())
                     - len(category_rules(cs_data)))
    rules += alias_rules(geo_all, need_alias)      # 别名从全量地名里取，够 1 万
    rules += infer_rules() + category_rules(cs_data)
    rules = rules[:RULE_TARGET]
    kb.add_rules(rules)

    st = kb.stats()
    print("== 构建完成 ==")
    print(st)
    # 抽查
    for q in ("水的沸点是多少", "成都在哪", "冰的状态是什么"):
        a = kb.answer(q)
        print(q, "→", (a or {}).get("answer", "（未命中）")[:80])


if __name__ == "__main__":
    main()
