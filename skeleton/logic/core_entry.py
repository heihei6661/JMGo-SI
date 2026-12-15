#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""core_entry.py —— 闭源核心的二进制入口（JSON Lines over stdin/stdout）。

协议（每行一个 JSON）：
  {"op":"version"}
  {"op":"plan","query":...,"subject":...}
  {"op":"reason","query":...,"subject":...,"goal":...,"evidence":{"items":[...]}}
  {"op":"verify","answer":{...}}
  {"op":"retrieve",...}  # v0.1 由开放框架负责检索，核心返回空并说明

设计：核心只做“规划/推演/校验”，检索留在开放框架（可替换），
这样二进制不必打包 150MB 地名账与浏览器栈，体积和攻击面都更小。
"""
from __future__ import annotations

import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import query_plan  # noqa: E402
import synthesize  # noqa: E402

VERSION = "0.1.1"
CAPS = ["plan", "reason", "verify", "task"]


def _plan(req):
    q = str(req.get("query") or "")
    subj = req.get("subject")
    qs = [x for x in query_plan.plan(q, subject=subj)
          if len(x) >= 4 and not x.endswith(("是", "的", "了"))]
    return {"queries": qs, "slots": {}, "steps": []}


def _reason(req):
    q = str(req.get("query") or "")
    subj = req.get("subject")
    if not subj:
        try:
            from structure import subject_of
            subj = subject_of(q)
        except Exception:
            subj = None
    goal = req.get("goal")
    corpus = []
    for it in (req.get("evidence") or {}).get("items") or []:
        corpus.append(str(it.get("title") or ""))
        corpus.append(str(it.get("snippet") or ""))
    ans = synthesize.answer(q, corpus, subject=subj, goal=goal)
    if ans:
        return {"answer": ans, "status": "ok", "basis": [], "actions": []}
    return {
        "answer": "这轮证据不足，无法推出可靠结论；不拿无关材料充数。",
        "status": "gap",
        "basis": [],
        "actions": [],
    }


def _task(req):
    """任务拆解 → 通用扩散 → 安全闸 → 文本渲染（一个 op 走完）。"""
    import action_render as _render
    import diffusion_policy as _diff
    import task_axiom as _task

    task = str(req.get("task") or req.get("query") or "")
    ctx = dict(req.get("ctx") or {})
    plan = _task.decompose(task, ctx)
    motion = verdict = None
    if plan.get("applicable") and "start" in ctx and "goal" in ctx:
        obs = {
            "start": ctx["start"],
            "goal": ctx["goal"],
            "obstacles": ctx.get("obstacles") or [],
            "constraints": ctx.get("constraints") or {},
        }
        policy = _diff.DiffusionPlanner(seed=int(ctx.get("seed", 0)))
        motion = policy.sample(obs, horizon=int(ctx.get("horizon", 22)))
        verdict = {"ok": bool(motion.get("ok")),
                   "reasons": list(motion.get("reasons") or [])}
    text = _render.render(plan, motion, verdict, executed=bool(ctx.get("executed")))
    return {"task": task, "plan": plan, "motion": motion,
            "verdict": verdict, "text": text}


def _verify(req):
    ans = req.get("answer") or {}
    status = ans.get("status")
    ok = status in ("ok", "partial") and bool(ans.get("answer"))
    return {"ok": bool(ok), "reasons": [] if ok else [status or "no_answer"],
            "risk": "low" if ok else "unknown"}


def handle(req):
    op = str(req.get("op") or "")
    if op == "version":
        return {"version": VERSION, "capabilities": CAPS}
    if op == "plan":
        return _plan(req)
    if op == "retrieve":
        return {"items": [], "errors": ["framework_retrieval"]}
    if op == "reason":
        return _reason(req)
    if op == "verify":
        return _verify(req)
    if op == "task":
        return _task(req)
    return {"error": f"unknown op: {op}"}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            resp = handle(req)
        except Exception as exc:  # noqa: BLE001
            resp = {"error": f"{type(exc).__name__}: {exc}"}
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    if "--version" in sys.argv:
        print(VERSION)
    elif "--selftest" in sys.argv:
        print(json.dumps(handle({"op": "version"}), ensure_ascii=False))
        p = handle({"op": "plan", "query": "2024年中国GDP是多少"})
        print(json.dumps(p, ensure_ascii=False))
        r = handle({"op": "reason", "query": "2024年中国GDP是多少",
                    "subject": "中国GDP", "goal": "事实查询",
                    "evidence": {"items": [{"title": "2024年，中国GDP为134.91万亿。"}]}})
        print(json.dumps(r, ensure_ascii=False))
        t = handle({"op": "task", "task": "把桌上的水拿过来", "ctx": {
            "start": [0, 0], "goal": [6, 4],
            "obstacles": [{"x": 3, "y": 2, "r": 0.8}],
            "constraints": {"max_step": 0.5, "clearance": 0.15,
                            "goal_tol": 0.2, "bounds": (0, 8, 0, 6)},
            "horizon": 22,
        }})
        print(json.dumps({k: t[k] for k in ("verdict", "text")}, ensure_ascii=False))
    else:
        main()
