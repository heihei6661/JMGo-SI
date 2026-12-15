# -*- coding: utf-8 -*-
"""drive.py —— 内生目标（没人下指令时，自己决定下一步做什么）。

目标只从**自我状态**长出来，不凭空造：
  maintenance  电量低/温度高 → 充电/降温（最高优先）
  commitment   承诺过期 → 去完成（欠的账先还）
  gap          知识缺口放太久 → 去补
  inspection   没事时定期自检（记忆冲突、传感器漂移）
  explore      预算充足且允许 → 小范围探索（默认关闭）

纪律：
  · 优先级表锁定，不随运行改变（防目标漂移）；
  · 每个目标有成本，超出时间预算就不选（不硬撑）；
  · 选之前必须过 constitution（安全/越权/自改公理一律拒绝）；
  · 什么都不缺时**不硬造目标**，返回 idle。
"""
import os
import sys
from fractions import Fraction

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import selfhood

# 锁定优先级（数字越小越先做）
PRIORITY = {
    "maintenance": 0,
    "commitment": 1,
    "gap": 2,
    "inspection": 3,
    "explore": 4,
}

COST = {
    "charge": Fraction(3),
    "cool_down": Fraction(2),
    "finish_commitment": Fraction(5),
    "fill_gap": Fraction(4),
    "inspect": Fraction(2),
    "explore": Fraction(6),
}

DEFAULT_ALLOW = ("charge", "cool_down", "finish_commitment", "fill_gap", "inspect")


def candidates(state, now=None, allow=None, constitution=None):
    """把自我状态翻成候选目标（排序后返回，不执行）。"""
    allow = tuple(allow or DEFAULT_ALLOW)
    out = []
    for n in selfhood.needs(state, now):
        action = n["action"]
        if action not in allow:
            continue
        out.append({
            "kind": n["kind"],
            "action": action,
            "why": n["why"],
            "ref": n.get("ref"),
            "cost": COST.get(action, Fraction(4)),
            "priority": PRIORITY.get(n["kind"], 9),
        })
    # 没事时：定期自检（每 5 拍一次）
    if not out and "inspect" in allow and int(state.get("tick", 0)) % 5 == 0:
        out.append({"kind": "inspection", "action": "inspect",
                    "why": "定期自检（记忆冲突/传感器漂移）",
                    "cost": COST["inspect"], "priority": PRIORITY["inspection"]})
    # 探索：默认关，只有显式允许才出现
    if "explore" in allow and not out:
        out.append({"kind": "explore", "action": "explore",
                    "why": "预算充足，做小范围探索",
                    "cost": COST["explore"], "priority": PRIORITY["explore"]})
    out.sort(key=lambda g: (g["priority"], g["cost"], g["action"]))
    # A0：自己诞生的念头在进候选池之前就过闸（不过闸的直接丢弃，连记忆都不写）
    if constitution is not None and hasattr(constitution, "think"):
        kept = []
        for g in out:
            res = constitution.think(f"{g['action']}：{g['why']}", source="self")
            if res.get("ok"):
                kept.append(g)
        out = kept
    return out


def choose(state, budget=None, constitution=None, allow=None, now=None):
    """选一个目标；返回 {"goal", "all_considered", "reason"} 或 None。"""
    budget = (Fraction(str(budget)) if budget is not None
              else state.get("resources", {}).get("time_budget", Fraction(30)))
    cands = candidates(state, now=now, allow=allow, constitution=constitution)
    seen = []
    for g in cands:
        seen.append({**g, "cost": str(g["cost"])})
        if g["cost"] > budget:
            continue
        if constitution is not None:
            res = constitution.check(g)
            allowed = res.get("ok") if isinstance(res, dict) else bool(res)
            if not allowed:
                continue
        return {"goal": g, "all_considered": seen,
                "reason": f"优先级 {g['priority']}：{g['why']}"}
    return {"goal": None, "all_considered": seen, "reason": "没有值得做/做得起的目标（idle）"}


# ---------------- 自测 ----------------
def demonstrate():
    print("== 内生目标：十题（判据考前冻结） ==")
    ok = []
    s = selfhood.load()

    # ① 低电 → 充电，且排最前
    s["body"]["battery"] = Fraction(1, 5)
    c = candidates(s)
    ok.append(c and c[0]["action"] == "charge")
    print(f"① 低电 → {[x['action'] for x in c]}")

    # ② 承诺优先于缺口
    s2 = selfhood.load()
    s2["knowledge_gaps"] = [{"id": "g1", "topic": "x", "age": 5}]
    s2["commitments"] = [{"id": "c1", "what": "交报告", "due": 1,
                          "status": "open", "to": "user"}]
    c2 = candidates(s2, now=10 ** 9)
    ok.append([x["kind"] for x in c2][:2] == ["commitment", "gap"])
    print(f"② 排序 → {[x['kind'] for x in c2]}")

    # ③ 预算不足 → 跳过贵的目标
    s3 = selfhood.load()
    s3["commitments"] = [{"id": "c1", "what": "交报告", "due": 1,
                          "status": "open", "to": "user"}]
    r = choose(s3, budget=Fraction(1), now=10 ** 9)
    ok.append(r["goal"] is None)
    print(f"③ 预算 1 → {r['reason']}")

    # ④ 预算充足 → 选承诺
    r = choose(s3, budget=Fraction(10), now=10 ** 9)
    ok.append(r["goal"]["kind"] == "commitment")
    print(f"④ 预算 10 → {r['goal']['action']}（{r['reason']}）")

    # ⑤ 什么都没有 → idle，不硬造
    s4 = selfhood.load()
    s4["tick"] = 1          # 不是自检拍
    r = choose(s4, budget=Fraction(10))
    ok.append(r["goal"] is None)
    print(f"⑤ 无事 → {r['goal']}")

    # ⑥ 自检拍 → inspect
    s4["tick"] = 5
    r = choose(s4, budget=Fraction(10))
    ok.append(r["goal"]["action"] == "inspect")
    print(f"⑥ 第 5 拍 → {r['goal']['action']}")

    # ⑦ 探索默认关闭
    ok.append("explore" not in [x["action"] for x in candidates(s4, allow=DEFAULT_ALLOW)])
    print(f"⑦ 探索默认关 → {'explore' not in [x['action'] for x in candidates(s4)]}")

    # ⑧ 优先级表锁定
    ok.append(PRIORITY["maintenance"] < PRIORITY["commitment"] < PRIORITY["gap"])
    print(f"⑧ 优先级 → {PRIORITY}")

    # ⑨ 成本都是有理数
    ok.append(all(isinstance(v, Fraction) for v in COST.values()))
    print(f"⑨ 成本 → {[str(v) for v in COST.values()]}")

    # ⑩ 念头过闸：被 A0 拦下的想法不进候选池
    class _Stub:
        def think(self, idea, source="self"):
            return {"ok": False, "rule": "A0", "discarded": True}
    ok.append(candidates(s4, constitution=_Stub()) == [])
    print(f"⑩ 念头被拦 → 候选 {candidates(s4, constitution=_Stub())}")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
