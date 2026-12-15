# -*- coding: utf-8 -*-
"""initiative.py —— 主动驱动：自己决定「现在要不要做点什么」。

和「等指令」的区别：
    · 定期自查：现在几点、用户连续用了多久、任务走到哪、多久没说话；
    · 从真实信号里产生意图（不是随机说话、不编看不见的事实）；
    · 每个意图有优先级、冷却时间、安静时段，避免变成骚扰；
    · 大多数时候结论是「不说话」——主动不等于多话。

能主动做的（诚实边界内）：
    到点提醒 / 久坐提醒 / 深夜提醒 / 任务进度跟进 / 晚上复盘 / 沉默后询问
不能做的：看不见现实（睡没睡、有没有打扫），只按时间和你的输入推。
"""
import time

# (驱动名, 冷却秒, 优先级)
_COOLDOWN = {
    "late_night": 4 * 3600,
    "long_session": 90 * 60,
    "idle_checkin": 60 * 60,
    "evening_review": 6 * 3600,
    "plan_stale": 30 * 60,
}


def _hour(now):
    return time.localtime(now).tm_hour


def _h(ts):
    return time.strftime("%H:%M", time.localtime(ts))


def tick(now=None, ctx=None):
    """返回要主动说的话（list[str]），没有就返回空列表。

    ctx 字段（都可缺省）：
      enabled        主动模式开关（默认 True）
      session_start  本次启动时间
      last_user      最后一次用户输入时间
      tasks          当前 pending 任务列表（autonomy._load()）
      last_proactive {drive: ts} 上次触发时间
      quiet_hours    (start,end) 默认 (1,7)
      max_per_hour   默认 3
    """
    now = float(now if now is not None else time.time())
    c = ctx or {}
    if not c.get("enabled", True):
        return []
    qs, qe = c.get("quiet_hours", (1, 7))
    if qs <= _hour(now) < qe:
        return []
    last = c.get("last_proactive") or {}
    tasks = [x for x in (c.get("tasks") or []) if x.get("state") == "pending"]
    start = c.get("session_start") or now
    last_user = c.get("last_user") or start
    out = []

    def ready(drive):
        return now - float(last.get(drive, 0)) >= _COOLDOWN.get(drive, 3600)

    # 1) 深夜还亮着（只在 23 点后，且最近 30 分钟有活动）
    _h_now = _hour(now)
    if (_h_now >= 23 or _h_now < 1) and now - last_user < 1800 and ready("late_night"):
        out.append(("late_night",
                    f"现在 {_h(now)} 了，还亮着屏。该歇了——我不催第二遍，"
                    "你要继续就继续，我把话放这儿。"))

    # 2) 连续使用太久
    if now - start > 90 * 60 and now - last_user < 1800 and ready("long_session"):
        out.append(("long_session",
                    "连续忙了 90 多分钟了。站起来两分钟、喝口水，"
                    "回来我接着陪你；不歇也行，我提醒到这儿。"))

    # 3) 计划卡住/该推进（有任务但 40 分钟没动静）
    if tasks:
        stale = [x for x in tasks if x.get("kind") == "plan"
                 and now - float(x.get("created", now)) > 40 * 60
                 and x.get("step", 0) < len(x.get("steps") or [])]
        if stale and ready("plan_stale"):
            t = stale[0]
            nxt = (t.get("steps") or [""])[min(t.get("step", 0),
                                               len(t.get("steps") or [""]) - 1)]
            out.append(("plan_stale", f"「{t['title']}」还卡在：{nxt}。要不要现在做这一步？"))

    # 4) 晚上复盘（21 点后，有未完成任务）
    if _hour(now) >= 21 and tasks and ready("evening_review"):
        out.append(("evening_review",
                    f"今天还有 {len(tasks)} 件在跑。要不要我念一遍，你挑一件收尾？"))

    # 5) 沉默很久（>45 分钟）且还有任务：只问一次，不追问
    if now - last_user > 45 * 60 and tasks and ready("idle_checkin"):
        out.append(("idle_checkin",
                    "你有一阵没出声了。任务还在跑；要我继续提醒，还是先停一停？"))

    # 限流：每小时最多 3 条
    recent = [x for x in (c.get("recent_proactive") or []) if now - x < 3600]
    room = max(0, int(c.get("max_per_hour", 3)) - len(recent))
    out.sort(key=lambda x: x[0])
    return out[:room]


def demonstrate():
    print("== 主动驱动（判据考前冻结） ==")
    ok = []
    base = time.mktime((2026, 11, 5, 23, 30, 0, 0, 0, -1))

    # 深夜 + 最近有活动 → 提醒一次
    msgs = tick(base, {"session_start": base - 3600, "last_user": base - 60,
                       "tasks": []})
    ok.append(any("该歇了" in m for _d, m in msgs))
    print("① 深夜主动提醒（有活动才说）")

    # 冷却：再说一次不再重复
    msgs2 = tick(base, {"session_start": base - 3600, "last_user": base - 60,
                        "tasks": [], "last_proactive": {"late_night": base - 60}})
    ok.append(not any("该歇了" in m for _d, m in msgs2))
    print("② 冷却生效，不重复唠叨")

    # 安静时段（凌晨 3 点）→ 不说话
    night = time.mktime((2026, 11, 5, 3, 0, 0, 0, 0, -1))
    ok.append(tick(night, {"session_start": night - 3600,
                           "last_user": night - 60, "tasks": []}) == [])
    print("③ 安静时段不说话")

    # 连续使用 100 分钟 → 久坐提醒
    t = time.mktime((2026, 11, 5, 15, 0, 0, 0, 0, -1))
    msgs = tick(t, {"session_start": t - 100 * 60, "last_user": t - 60,
                    "tasks": []})
    ok.append(any("90 多分钟" in m for _d, m in msgs))
    print("④ 久坐提醒（按真实使用时长）")

    # 计划卡住 → 推进一步
    task = {"state": "pending", "kind": "plan", "title": "早睡计划",
            "steps": ["22:30 停用脑", "22:45 放下手机"], "step": 1,
            "created": t - 60 * 60}
    msgs = tick(t, {"session_start": t - 100 * 60, "last_user": t - 60,
                    "tasks": [task]})
    ok.append(any("还卡在" in m for _d, m in msgs))
    print("⑤ 任务卡住主动推进一步")

    # 关闭主动 → 什么都不说
    ok.append(tick(base, {"enabled": False, "session_start": base - 3600,
                          "last_user": base - 60, "tasks": []}) == [])
    print("⑥ 可关闭：用户说“别主动说话”就安静")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
