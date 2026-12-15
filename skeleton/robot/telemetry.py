# -*- coding: utf-8 -*-
"""telemetry.py —— 真机数据闭环（P2）：执行日志 → 统计 → 经验候选。

原则：
  · 只记录事实（场景/技能/成败/失败码/步数/恢复次数），不写主观评价；
  · 统计是确定性的（计数），不估概率分布；
  · 「经验候选」只是候选：同一失败 ≥2 次才提一条，供人和公理层裁决，
    **不自动写进 axioms / experience_book**（避免真机噪声污染认知层）。
"""
from __future__ import annotations

import json
import os
import time
from collections import Counter
from typing import Any

_HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(_HERE, "telemetry.jsonl")


def record(scenario: str, skill: str, ok: bool, code: str | None = None,
           steps: int = 0, recovered: int = 0, extra: dict[str, Any] | None = None,
           ts: float | None = None) -> dict[str, Any]:
    row = {"ts": time.time() if ts is None else float(ts),
           "scenario": str(scenario), "skill": str(skill),
           "ok": bool(ok), "code": code, "steps": int(steps),
           "recovered": int(recovered)}
    if extra:
        row["extra"] = extra
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
    return row


def load() -> list[dict[str, Any]]:
    if not os.path.exists(LOG):
        return []
    rows = []
    with open(LOG, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except Exception:
                continue
    return rows


def stats() -> dict[str, Any]:
    rows = load()
    total = len(rows)
    ok = sum(1 for r in rows if r.get("ok"))
    codes = Counter(r.get("code") for r in rows if r.get("code"))
    skills = Counter(r.get("skill") for r in rows)
    return {"runs": total, "success": ok,
            "success_rate": f"{ok}/{total}" if total else "不可判",
            "codes": dict(codes), "skills": dict(skills),
            "recovered": sum(int(r.get("recovered") or 0) for r in rows)}


def lessons(min_fail: int = 2) -> list[str]:
    """同一技能同一失败码 ≥min_fail → 一条候选经验（不自动入账）。"""
    rows = load()
    fails = Counter((r.get("skill"), r.get("code")) for r in rows
                    if not r.get("ok") and r.get("code"))
    out = []
    for (skill, code), n in fails.most_common():
        if n >= min_fail:
            out.append(f"{skill} 在 {code} 上失败 {n} 次——候选：加前置校验或换技能/换路径")
    return out


def reset() -> None:
    if os.path.exists(LOG):
        os.remove(LOG)


if __name__ == "__main__":
    print("== 遥测闭环：执行日志 → 统计 → 经验候选 ==")
    import tempfile
    old = LOG
    fd, tmp = tempfile.mkstemp(); os.close(fd); os.remove(tmp)
    ok = []
    try:
        globals()["LOG"] = tmp
        record("s1", "navigate", True, steps=6)
        record("s2", "pick", False, code="GRIPPER_EMPTY", steps=3, recovered=1)
        record("s3", "pick", False, code="GRIPPER_EMPTY", steps=4, recovered=1)
        st = stats()
        ok.append(st["runs"] == 3 and st["success"] == 1 and st["success_rate"] == "1/3")
        print(f"① 三次执行 → 成功率 {st['success_rate']}，失败码 {st['codes']}")

        ls = lessons(2)
        ok.append(len(ls) == 1 and "GRIPPER_EMPTY" in ls[0])
        print(f"② 同类失败 ≥2 次 → 候选经验：{ls[0]}")

        ok.append(lessons(3) == [])
        print("③ 阈值提高 → 不再提候选（不硬凑）")

        reset()
        ok.append(stats()["success_rate"] == "不可判")
        print("④ 清空后 → 成功率不可判（不冒充 0%）")
    finally:
        globals()["LOG"] = old
        if os.path.exists(tmp):
            os.remove(tmp)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
