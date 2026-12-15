"""
v2_selfresolve.py —— 低置信候选自己解决，实在不行才问

三级处理：
  1 直接：子句里含学到的属性后缀（退货率）
  2 重判：值后面紧跟别的单位词（折扣/收益/费率）-> 属性不是退货率，改判
  3 继承：子句没有属性、后面也没有别的单位 -> 继承上一子句的属性类
  4 未解：以上都不成立 -> 进确认队列（问一句，不是标数据集）

全程无人工标注。
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import v1_bootstrap as V1

UNIT_WORDS = ("折扣", "优惠", "收益", "返利", "佣金", "费率", "比例", "补贴")
CONNECT = ("高达", "达到", "约为", "为", "是", "达")


def clauses(line):
    return [c for c in re.split(r"[，。；;]", line) if c.strip()]


def resolve_line(line):
    out = []
    last_suffix_attr = None
    for c in clauses(line):
        m = re.search(V1.RANGE, c)
        if not m:
            continue
        before = c[:m.start()]
        after = c[m.end():]
        bare = re.sub(r"[0-9.%\-~到至\s]", "", before)
        for w in CONNECT:
            bare = bare.replace(w, "")
        attr, status = None, None

        if V1_SUFFIX and V1_SUFFIX in bare:
            attr, status = bare, "direct"
            last_suffix_attr = V1_SUFFIX
        else:
            unit = next((u for u in UNIT_WORDS if u in after), None)
            if unit:
                attr, status = unit, "reassigned"
            elif last_suffix_attr:
                attr, status = bare + last_suffix_attr, "inherited"
            else:
                attr, status = bare, "unresolved"
        out.append(dict(attr=attr, value=m.group(1), status=status,
                        raw=c.strip()))
    return out


if __name__ == "__main__":
    xml = V1.read_docx(V1.DOCX)
    tables = V1.tables_from(xml)
    facts = V1.table_facts(tables)
    V1_SUFFIX = V1.learn_attribute_suffix(facts)

    print("=" * 78)
    print(f"从表格学到的属性后缀：{V1_SUFFIX}")
    print(f"表格事实：{len(facts)} 条（零人工）")

    prose = V1.prose_from(xml)
    resolved = []
    for line in prose.splitlines():
        if not re.search(V1.RANGE, line):
            continue
        resolved += resolve_line(line)

    print("\n" + "=" * 78)
    print("散文候选的三级处理")
    print(f"{'属性':<20}{'值':<12}{'处理':<12}原文")
    for r in resolved:
        print(f"{r['attr']:<20}{r['value']:<12}{r['status']:<12}{r['raw'][:34]}")

    from collections import Counter
    c = Counter(r["status"] for r in resolved)
    print("\n" + "=" * 78)
    print(f"直接 {c['direct']} / 重判 {c['reassigned']} / 继承 {c['inherited']} / "
          f"未解 {c['unresolved']}")

    print("\n" + "=" * 78)
    print("被重判的那条（没有问人，靠值后面的词自己发现）")
    for r in resolved:
        if r["status"] == "reassigned":
            print(f"  原文：{r['raw']}")
            print(f"  判定：这不是「{V1_SUFFIX}」，是「{r['attr']}」")

    print("\n" + "=" * 78)
    print("确认队列（未解的才进来）")
    unresolved = [r for r in resolved if r["status"] == "unresolved"]
    if unresolved:
        for r in unresolved:
            print(f"  问：『{r['raw']}』里的 {r['value']} 是 {V1_SUFFIX} 吗？")
    else:
        print("  空——这篇文档里没有需要问人的候选。")

    print("\n" + "=" * 78)
    print("演示一条真正未解的（构造的，不是文档里的）：")
    demo = dict(attr="某平台", value="12%-18%", status="unresolved", raw="某平台 12%-18%")
    print(f"  问：『{demo['raw']}』里的 {demo['value']} 是 {V1_SUFFIX} 吗？")
    print("  答 yes/no 后：yes -> 入库（来源+行号）；no -> 丢弃。")
    print("  这是一次确认，不是标注数据集。")
