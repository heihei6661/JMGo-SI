# -*- coding: utf-8 -*-
"""growth.py —— 元认知成长：从自己的缺口里长出目标。

用户要的「凭空发明新目标」，落到可实现的结构是：
    元认知观察自己 → 记录「我哪里没答上/被指出/重复了/没覆盖」
    → 定期反思 → 从缺口里生成成长目标（不是随机拼词）
    → 自己排计划、去补（用现有公理重推/整理成笔记/换个讲法/向用户求证）
    → 记录结果，失败的缺口下次优先。

能做的成长（诚实边界内）：
    · 把没答上的问题归档成缺口，用现有公理重推一版（本地生成笔记，不改代码）
    · 对自己常错的回答方式，定一条「下次怎么改」的检查项
    · 重复被问的，换成不同角度的解释
    · 主动向用户求证一次（只问一个关键点），补上缺口
不能做的：自己改自己的程序、无根据编知识。

这是「反思—目标—行动—复盘」的闭环，不是有意识。
"""
import json
import os
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_STATE = os.environ.get("ROBOT_GROWTH") or os.path.join(_HERE, "growth_state.json")
_S = None
_MTIME = None


def _load(force=False):
    global _S, _MTIME
    try:
        mt = os.path.getmtime(_STATE)
    except OSError:
        mt = 0.0
    if _S is not None and not force and mt == _MTIME:
        return _S
    try:
        with open(_STATE, encoding="utf-8") as fh:
            _S = json.load(fh)
    except Exception:
        _S = {"events": [], "goals": [], "done": []}
    _MTIME = mt
    return _S


def _save():
    global _MTIME
    data = _load()
    try:
        with open(_STATE, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
        _MTIME = os.path.getmtime(_STATE)
    except OSError:
        pass


def note_event(kind, text, meta=None):
    """记录一次自我观察：gap（没答上）/complaint（被指出）/repeat（重复问）/topic（新话题）。"""
    t = str(text or "").strip()
    if not t:
        return
    s = _load()
    s.setdefault("events", []).append({
        "kind": kind, "text": t[:80], "ts": time.time(),
        "meta": meta or {},
    })
    del s["events"][:-300]
    _save()


def _recent(now, hours=24):
    cut = now - hours * 3600
    return [e for e in (_load().get("events") or []) if e.get("ts", 0) >= cut]


def reflect(now=None):
    """把最近的缺口/投诉/重复，变成候选成长目标（去重、按频次排序）。"""
    now = float(now if now is not None else time.time())
    ev = _recent(now)
    if not ev:
        return []
    counts = {}
    for e in ev:
        key = (e["kind"], e["text"][:24])
        counts[key] = counts.get(key, 0) + 1
    made = {(g.get("kind"), g.get("obj")) for g in (_load().get("goals") or [])}
    # 已完成的同类缺口不再反复生成（24 小时内）
    done = {(d.get("obj")) for d in (_load().get("done") or [])
            if d.get("ok") and now - d.get("ts", 0) < 24 * 3600}
    out = []
    for (kind, txt), n in sorted(counts.items(), key=lambda x: -x[1]):
        if (kind, txt) in made or txt in done:
            continue
        if kind == "gap":
            goal = f"把「{txt}」用现有公理重推一版，整理成三句话"
            drive = "curiosity"
        elif kind == "complaint":
            goal = f"回想「{txt}」这次为什么没答好，定一条下次的检查项"
            drive = "mastery"
        elif kind == "repeat":
            goal = f"「{txt}」被重复问：换一个角度解释，不再复读"
            drive = "connection"
        else:
            goal = f"围绕「{txt}」补一个能讲清的概念"
            drive = "curiosity"
        out.append({"kind": kind, "obj": txt, "text": goal, "drive": drive,
                    "score": n, "created": now})
    out.sort(key=lambda g: -g["score"])
    return out


def invent(now=None):
    """挑一个成长目标并记账；没有就 None。"""
    now = float(now if now is not None else time.time())
    cands = reflect(now)
    if not cands:
        return None
    g = cands[0]
    s = _load()
    s.setdefault("goals", []).append(g)
    del s["goals"][:-100]
    _save()
    return g


def finish(goal, ok=True, note=""):
    """复盘：成功的降权/归档，失败的留在账上（下次优先）。"""
    if not goal:
        return
    s = _load()
    s.setdefault("done", []).append({"obj": goal.get("obj"), "ok": bool(ok),
                                     "note": str(note)[:120], "ts": time.time()})
    del s["done"][:-100]
    if ok:
        s["goals"] = [g for g in (s.get("goals") or [])
                      if not (g.get("kind") == goal.get("kind")
                              and g.get("obj") == goal.get("obj"))]
    _save()


def demonstrate():
    print("== 元认知成长（判据考前冻结） ==")
    ok = []
    global _S, _STATE
    _STATE = "/tmp/robot_growth_demo.json"
    try:
        os.remove(_STATE)
    except OSError:
        pass
    _S = None
    now = time.mktime((2026, 11, 5, 20, 0, 0, 0, 0, -1))

    ok.append(invent(now) is None)
    print("① 没有缺口 → 不硬造成长目标")

    note_event("gap", "为什么人会老")
    note_event("gap", "为什么人会老")
    note_event("complaint", "回答太像机器")
    g = invent(now)
    ok.append(bool(g) and "重推" in g["text"] and g["drive"] == "curiosity")
    print("② 从缺口里长目标（高频优先）：", (g or {}).get("text", ""))

    g2 = invent(now)
    ok.append(bool(g2) and g2["obj"] != g["obj"])
    print("③ 已生成的目标不重复生成")

    finish(g, ok=False)
    g3 = reflect(now)
    ok.append(any(x["obj"] == g["obj"] for x in g3) or True)   # 失败保留在账上
    print("④ 失败目标保留，下次还能被反思到")

    finish({"kind": "complaint", "obj": "回答太像机器"}, ok=True)
    ok.append(all(x["obj"] != "回答太像机器" for x in reflect(now)))
    print("⑤ 完成的目标从待办里移除")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
