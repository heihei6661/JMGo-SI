# -*- coding: utf-8 -*-
"""目标口径（goal taxonomy）——全局唯一的一套诉求分类。

问题根因：intent 用中文标签（列举/推荐/事实查询/因果…），structure 用英文
（query_list/query_recommend/query_fact/query_causal…），fallback 里到处写
`_goal in ("query_list", "query_recommend", "列举", "推荐")` 这种双写集合。
只要新增一个同义标签，某一处集合漏写，就会出现「检索到了却不采纳」「清单问
落到推演B」这类系统性错位——这正是 旧版对比里反复出现的根因。

这里把两套枚举收成 8 个**诉求族**，所有下游只问族，不再问具体标签：
  list / fact / causal / mechanism / task / judge / define / predict / status / chat
新增标签只需在 GROUPS 里登记一次，全链路自动生效。
"""

GROUPS = {
    "list": {"query_list", "列举", "清单", "query_recommend", "推荐"},
    "fact": {"query_fact", "事实查询"},
    "causal": {"query_causal", "因果"},
    "mechanism": {"query_method", "方法", "query_mechanism", "原理"},
    "task": {"query_task", "任务"},
    "judge": {"verify_claim", "判断"},
    "define": {"query_definition", "定义"},
    "predict": {"query_prediction", "预测"},
    "compare": {"query_compare", "对比"},
    "status": {"query_status", "状态", "实时"},
    "outcome": {"query_outcome", "事件结果查询"},
    "chat": {"寒暄", "chat"},
}

_BY_LABEL = {}
for _fam, _labels in GROUPS.items():
    for _l in _labels:
        _BY_LABEL[_l] = _fam


def canon(goal):
    """把任意标签归一成族名；未登记的原样返回（不吞未知目标）。"""
    return _BY_LABEL.get(goal, goal)


def in_group(goal, family):
    """goal 是否属于某族（自动兼容中/英两套标签）。"""
    return canon(goal) == family


def is_list(goal):
    return canon(goal) == "list"


def is_fact(goal):
    return canon(goal) == "fact"


def wants_enumeration(goal):
    """要不要拿「清单/条目」当答案：列举、推荐、任务清单都算。"""
    return canon(goal) in ("list", "task")


if __name__ == "__main__":
    cases = [
        ("query_list", "list"), ("列举", "list"), ("推荐", "list"),
        ("query_recommend", "list"), ("query_fact", "fact"),
        ("事实查询", "fact"), ("因果", "causal"), ("query_causal", "causal"),
        ("任务", "task"), ("query_task", "task"), ("判断", "judge"),
        ("定义", "define"), ("预测", "predict"), ("状态", "status"),
        ("寒暄", "chat"), ("unknown_goal", "unknown_goal"),
    ]
    ok = 0
    for label, want in cases:
        got = canon(label)
        ok += got == want
        print(("PASS" if got == want else "FAIL"), f"{label} → {got}（应 {want}）")
    grouped = (is_list("列举") and is_list("query_recommend")
               and is_fact("事实查询") and not is_list("query_fact")
               and wants_enumeration("推荐") and not wants_enumeration("判断"))
    ok += grouped
    print(("PASS" if grouped else "FAIL"), "族判定：列举/推荐同族，事实不同族")
    n = ok
    print(f"\n== 判定汇总：{n}/{len(cases) + 1} ==")
    print(f"PASS {n}/{len(cases) + 1}" if n == len(cases) + 1 else "FAIL")
