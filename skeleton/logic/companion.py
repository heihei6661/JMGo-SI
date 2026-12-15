# -*- coding: utf-8 -*-
"""companion.py —— 陪伴议程：它主动起话头、自己找事做。

定位（用户定的）：
    生活陪伴机器人应当**引导人**，而不是等人下指令。
    平时它自己想「现在适合做什么/说什么」，人只在特殊情况下才下指令。

做什么：
    · 按时段主动问候（早/午/晚，一天一次，不重复）
    · 主动跟进没做完的任务（不是催，是给下一步）
    · 主动提议活动（小谜题/冷知识/简单菜/起身活动/呼吸/聊天话题），轮换不重样
    · 久未出声 → 轻轻报个到，不追问
    · 它自己「找事做」：在议程里挑一件，而不是干等

克制（不做骚扰）：
    · 用户刚说过话（10 分钟内）不插嘴；
    · 凌晨 1–7 点安静；
    · 全局 20 分钟最多主动一次、每小时最多 3 次；
    · 用户说「安静点」立即停；说「可以主动」恢复；
    · 不确定就沉默——主动不等于话多。
"""
import json
import os
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_STATE = os.environ.get("ROBOT_COMPANION") or os.path.join(_HERE, "companion_state.json")
_S = None

# 活动库：轮换，不是每次都问「你想干嘛」
_ACTS = (
    ("riddle", "给你出个小题：什么东西越洗越脏？（想不出就说过，我换一个）"),
    ("fact", "说个冷知识：蜂蜜放很久不容易坏，因为水分少、糖度高，细菌难繁殖。"),
    ("recipe", "今晚要是不想复杂，番茄炒蛋十分钟：先炒蛋盛出，再炒番茄出汁，回锅拌匀。"),
    ("move", "坐久了，起来走两步。我在这儿等你回来，不催。"),
    ("breathe", "跟我做三次慢呼吸：吸四秒、停两秒、呼六秒。做完再继续。"),
    ("topic", "今天有没有一件小事让你觉得「还行」？没有也行，我就随口一问。"),
    ("desk", "我在桌面上走两步给你看——你不用理我，忙你的。"),
)


def _load():
    global _S
    if _S is not None:
        return _S
    try:
        with open(_STATE, encoding="utf-8") as fh:
            _S = json.load(fh)
    except Exception:
        _S = {"rot": 0, "last": {}, "greeted": {}}
    return _S


def _save():
    try:
        with open(_STATE, "w", encoding="utf-8") as fh:
            json.dump(_load(), fh, ensure_ascii=False, indent=1)
    except OSError:
        pass


def _hour(now):
    return time.localtime(now).tm_hour


def _day(now):
    return time.strftime("%Y-%m-%d", time.localtime(now))


_STARTERS = (
    "那我先起个头：今天有没有哪一刻，你特别想吐槽？说一件就行。",
    "不让你选单子，我直接问一个：最近有什么小事让你反复想起来？",
    "聊点具体的——你上一次觉得自己「还行」，是什么时候？",
    "我先说：我最近老在「为什么人会老」这类问题上卡住。你呢，最近卡在哪？",
    "换个轻松的：如果明天可以少做一件事，你想砍掉哪件？",
)


def start_chat(now=None, ctx=None):
    """用户把选择权交过来 / 要陪聊：直接起一个话头，不列清单、不反问。"""
    now = float(now if now is not None else time.time())
    c = ctx or {}
    s = _load()
    i = int(s.get("chat_rot", 0)) % len(_STARTERS)
    s["chat_rot"] = i + 1
    s.setdefault("last", {})["any"] = now
    _save()
    lead = "好，我定。" if c.get("choice") else ""
    return [(("chat_start" if not c.get("choice") else "decide_start"),
             lead + _STARTERS[i])]


def suggest(now=None, ctx=None):
    """返回 [(kind, text)]，最多一条。没有就 []。"""
    now = float(now if now is not None else time.time())
    c = ctx or {}
    if not c.get("enabled", True):
        return []
    h = _hour(now)
    qs, qe = c.get("quiet_hours", (1, 7))
    if qs <= h < qe:
        return []
    last_user = c.get("last_user") or 0
    if last_user and now - last_user < 600:
        return []                      # 刚说过话，不插嘴
    s = _load()
    last = s.get("last") or {}
    recent = [x for x in (c.get("recent_proactive") or []) if now - x < 3600]
    if len(recent) >= int(c.get("max_per_hour", 3)):
        return []
    if now - float(last.get("any", 0)) < 20 * 60:
        return []                      # 全局 20 分钟一条

    tasks = [x for x in (c.get("tasks") or []) if x.get("state") == "pending"]
    day = _day(now)

    # 1) 时段问候（一天一次）
    bucket = ("morning" if 7 <= h < 11 else
              "noon" if 11 <= h < 14 else
              "evening" if 18 <= h < 22 else "")
    gkey = f"{day}:{bucket}"
    if bucket and not (s.get("greeted") or {}).get(gkey):
        text = {
            "morning": "早。今天想先做哪一件？没想好就把最不想做的那件拆小，先做十分钟。",
            "noon": "中午了，先吃饭。吃完我陪你把下午排一下，不排满。",
            "evening": "到晚上了。今天要是有没做完的，挑一件收尾就行，不用全清。",
        }[bucket]
        s.setdefault("greeted", {})[gkey] = now
        s.setdefault("last", {})["any"] = now
        _save()
        return [("greet_" + bucket, text)]

    # 2) 任务跟进（不催，给下一步）
    if tasks and now - last_user > 20 * 60:
        t = tasks[0]
        nxt = (t.get("steps") or [""])[min(t.get("step", 0),
                                            len(t.get("steps") or [""]) - 1)]
        s.setdefault("last", {})["any"] = now
        _save()
        return [("task_follow", f"「{t['title']}」还在：下一步是 {nxt}。要现在做，还是先放着？")]

    # 3) 自己找事做：活动轮换
    if now - last_user > 25 * 60 and now - float(last.get("play", 0)) > 40 * 60:
        kind, text = _ACTS[int(s.get("rot", 0)) % len(_ACTS)]
        s["rot"] = int(s.get("rot", 0)) + 1
        s.setdefault("last", {})["play"] = now
        s.setdefault("last", {})["any"] = now
        _save()
        return [(kind, text)]

    # 4) 久未出声：报到，不追问
    if now - last_user > 45 * 60 and now - float(last.get("check", 0)) > 60 * 60:
        s.setdefault("last", {})["check"] = now
        s.setdefault("last", {})["any"] = now
        _save()
        return [("checkin", "我报个到，不催你。忙你的，有事叫我。")]

    return []


def demonstrate():
    print("== 陪伴议程（判据考前冻结） ==")
    ok = []
    global _S, _STATE
    _STATE = "/tmp/robot_companion_demo.json"
    try:
        os.remove(_STATE)
    except OSError:
        pass
    _S = None

    m = time.mktime((2026, 11, 5, 8, 30, 0, 0, 0, -1))
    r = suggest(m, {"last_user": m - 3600})
    ok.append(bool(r) and r[0][0] == "greet_morning")
    print("① 早上主动问候（不等用户开口）")

    r2 = suggest(m + 60, {"last_user": m - 3600})
    ok.append(r2 == [])
    print("② 同一天同一时段不重复问候 + 20 分钟冷却")

    n = time.mktime((2026, 11, 5, 3, 0, 0, 0, 0, -1))
    ok.append(suggest(n, {"last_user": n - 3600}) == [])
    print("③ 凌晨安静时段不说话")

    # 用户刚说完 → 不插嘴
    ok.append(suggest(m + 600, {"last_user": m + 500}) == [])
    print("④ 用户刚说完话，不插嘴")

    # 空闲 → 自己找事做（活动轮换）
    t = time.mktime((2026, 11, 5, 16, 0, 0, 0, 0, -1))
    r = suggest(t, {"last_user": t - 3600, "tasks": []})
    ok.append(bool(r) and r[0][0] in [a[0] for a in _ACTS])
    print("⑤ 空闲 → 自己挑一件事（谜题/冷知识/活动）")

    # 有任务 → 跟进下一步
    task = {"state": "pending", "title": "出门计划", "steps": ["定目的地", "看天气"],
            "step": 1}
    r = suggest(t + 21 * 60, {"last_user": t - 3600, "tasks": [task]})
    ok.append(bool(r) and "下一步" in r[0][1])
    print("⑥ 有任务 → 给下一步，不干等")

    ok.append(suggest(t, {"enabled": False, "last_user": t - 3600}) == [])
    print("⑦ 可关闭：安静点")

    r1 = start_chat(m, {"choice": True})
    r2 = start_chat(m, {})
    ok.append(bool(r1) and r1[0][1].startswith("好，我定。") and r1 != r2)
    print("⑧ 选择委派/陪聊：直接起话头，轮换不重复")

    n_ok = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n_ok}/{len(ok)} ==")
    print(f"PASS {n_ok}/{len(ok)}" if n_ok == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
