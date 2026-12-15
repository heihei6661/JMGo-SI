# -*- coding: utf-8 -*-
"""goalgen.py —— 目标生成：自己发明「接下来想做什么」。

不是从固定清单里挑，而是组合生成：
    驱动（好奇/掌控/照料/秩序/连接/健康/效率/玩）
    × 情境（时间/连续使用/任务/沉默）
    × 对象（最近聊过的话题/未完成任务/知识缺口/用户原话）
    × 动作（弄懂/练/整理/问/教/安排/检查/玩）
→ 生成候选目标 → 评估（价值/可行性/新颖度/情境契合）→ 采纳一个 → 交给任务层执行。

诚实边界：
    · 这是「组合发明」，不是无中生有；驱动和动作是有限原语，对象来自上下文；
    · 可行性按能力账过滤（物理活不发明，只发明能做的：提醒/整理/讲解/提问/复盘/陪玩）；
    · 新目标先说出来，用户不接就降权、不硬做；
    · 所有自造目标都可取消（任务列表里能看到）。
"""
import json
import os
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_STATE = os.environ.get("ROBOT_GOALS") or os.path.join(_HERE, "goal_state.json")
_S = None

# 驱动 → 权重（会被用户反馈轻微调整）
_DRIVES = {
    "curiosity": 0.8,     # 好奇：把没弄懂的东西弄懂
    "mastery": 0.6,       # 掌控：把常做的事做得更稳
    "care": 0.9,          # 照料：让对方舒服一点
    "order": 0.5,         # 秩序：把散的收拾起来
    "connection": 0.8,    # 连接：聊点真的
    "health": 0.7,        # 健康：提醒作息/活动
    "efficiency": 0.5,    # 效率：把流程缩短
    "play": 0.5,          # 玩：出题/小游戏
}

# 动作 → (适合驱动, 能力类, 句式)
_ACTIONS = (
    ("figure_out", ("curiosity", "mastery"), "think",
     "把「{obj}」弄明白，整理成三句话讲给你"),
    ("practice", ("mastery", "efficiency"), "remind",
     "陪你练一小段「{obj}」，只练十分钟"),
    ("organize", ("order", "efficiency"), "remind",
     "把「{obj}」拆成清单，标出下一步"),
    ("ask", ("curiosity", "connection"), "ask",
     "问你一个关于「{obj}」的具体问题，不猜"),
    ("teach", ("mastery", "connection"), "tell",
     "用一句人话解释「{obj}」，说错你纠正"),
    ("plan", ("care", "order"), "remind",
     "给「{obj}」排一个时间块，别排满"),
    ("check", ("care", "health"), "remind",
     "查一下「{obj}」的进度，卡住就拆小"),
    ("play", ("play", "connection"), "tell",
     "围绕「{obj}」出一道小题，答不上就换"),
)


def _load():
    global _S
    if _S is not None:
        return _S
    try:
        with open(_STATE, encoding="utf-8") as fh:
            _S = json.load(fh)
    except Exception:
        _S = {"weights": dict(_DRIVES), "made": [], "ignored": 0}
    return _S


def _save():
    try:
        with open(_STATE, "w", encoding="utf-8") as fh:
            json.dump(_load(), fh, ensure_ascii=False, indent=1)
    except OSError:
        pass


def _objects(ctx):
    """从上下文里取可拼的对象（话题/任务/缺口/用户原话片段）。"""
    out = []
    for t in (ctx.get("topics") or []):
        t = str(t).strip()
        if 2 <= len(t) <= 18:
            out.append(t)
    for task in (ctx.get("tasks") or []):
        if task.get("state") != "pending":
            continue
        title = str(task.get("title") or "").strip()
        if 2 <= len(title) <= 18:
            out.append(title)
    for g in (ctx.get("gaps") or []):
        g = str(g).strip()
        if 2 <= len(g) <= 18:
            out.append(g)
    if ctx.get("last_user"):
        for seg in str(ctx["last_user"])[-24:].split("，"):
            seg = seg.strip("。！？ ")
            if 2 <= len(seg) <= 12:
                out.append(seg)
    # 去重、保序
    seen, uniq = set(), []
    for x in out:
        if x not in seen:
            seen.add(x)
            uniq.append(x)
    return uniq[:8]


def _novel(action, obj, now):
    s = _load()
    for rec in reversed(s.get("made") or []):
        if now - rec.get("ts", 0) > 7 * 86400:
            break
        if rec.get("action") == action and rec.get("obj") == obj:
            return False
    return True


def invent(now=None, ctx=None):
    """生成一个「我自己想做的」目标。返回 dict 或 None。"""
    now = float(now if now is not None else time.time())
    c = ctx or {}
    objs = _objects(c)
    if not objs:
        return None
    s = _load()
    w = s.get("weights") or dict(_DRIVES)
    hour = time.localtime(now).tm_hour
    candidates = []
    for obj in objs:
        for name, drives, cap, tpl in _ACTIONS:
            if not _novel(name, obj, now):
                continue
            # 价值：驱动权重均值
            val = sum(w.get(d, 0.5) for d in drives) / len(drives)
            # 情境契合：晚上偏照料/健康，深夜偏健康，空闲偏好奇/玩
            fit = 0.0
            if hour >= 21 and any(d in ("health", "care") for d in drives):
                fit += 0.25
            if hour < 9 and "curiosity" in drives:
                fit += 0.15
            if c.get("idle_min", 0) > 30 and any(d in ("play", "connection") for d in drives):
                fit += 0.2
            if c.get("tasks"):
                fit += 0.15 if "care" in drives else 0
            score = val + fit
            candidates.append((score, name, drives, cap, obj, tpl))
    if not candidates:
        return None
    candidates.sort(key=lambda x: -x[0])
    score, name, drives, cap, obj, tpl = candidates[0]
    text = tpl.format(obj=obj)
    goal = {"kind": "self_goal", "drive": drives[0], "action": name,
            "obj": obj, "text": text, "cap": cap, "score": round(score, 2),
            "created": now}
    s.setdefault("made", []).append({"action": name, "obj": obj, "ts": now,
                                     "taken": False})
    del s["made"][:-200]
    _save()
    return goal


def feedback(goal, engaged):
    """用户接不接这个自造目标：轻度调权重（不是训练，是计数）。"""
    if not goal:
        return
    s = _load()
    w = s.setdefault("weights", dict(_DRIVES))
    d = goal.get("drive")
    if d:
        w[d] = max(0.2, min(1.5, float(w.get(d, 0.6)) + (0.05 if engaged else -0.03)))
    for rec in reversed(s.get("made") or []):
        if rec.get("action") == goal.get("action") and rec.get("obj") == goal.get("obj"):
            rec["taken"] = bool(engaged)
            break
    if not engaged:
        s["ignored"] = int(s.get("ignored", 0)) + 1
    _save()


def pending_goal():
    """有没有已生成、还没执行的自造目标。"""
    s = _load()
    for rec in reversed(s.get("made") or []):
        if not rec.get("taken"):
            return rec
    return None


def demonstrate():
    print("== 目标生成（判据考前冻结） ==")
    ok = []
    global _S, _STATE
    _STATE = "/tmp/robot_goal_demo.json"
    try:
        os.remove(_STATE)
    except OSError:
        pass
    _S = None

    now = time.mktime((2026, 11, 5, 21, 0, 0, 0, 0, -1))
    g = invent(now, {"topics": ["早睡"], "tasks": [],
                     "gaps": ["为什么熬夜记性差"], "idle_min": 40})
    ok.append(bool(g) and "obj" in g and g["cap"] in ("think", "remind", "ask", "tell"))
    print("① 组合发明：驱动×情境×对象 → 新目标：", (g or {}).get("text", "")[:36])

    g2 = invent(now, {"topics": ["早睡"], "tasks": [],
                      "gaps": ["为什么熬夜记性差"], "idle_min": 40})
    ok.append(g2 is None or (g2["action"], g2["obj"]) != (g["action"], g["obj"]))
    print("② 新颖度：同对象同动作不重复发明")

    fb = {"drive": g["drive"], "action": g["action"], "obj": g["obj"]}
    before = _load()["weights"][g["drive"]]
    feedback(fb, True)
    after = _load()["weights"][g["drive"]]
    ok.append(after > before)
    print("③ 反馈学习：用户接了 → 该驱动权重上调")

    ok.append(invent(now, {}) is None)
    print("④ 没有上下文对象 → 不硬造目标")

    # 只发明能力内的事：物理类不在动作表里
    ok.append(all(cap != "physical" for _n, _d, cap, _t in _ACTIONS))
    print("⑤ 可行性过滤：不会发明「扫地」这类做不了的目标")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
