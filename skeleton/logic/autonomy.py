# -*- coding: utf-8 -*-
"""autonomy.py —— 目标 → 计划 → 执行（本地任务自主层）。

解决「什么都要指定」：用户给一个目标（甚至只说「我要早睡」），
系统自己拆步骤、排时间、到点执行/提醒/追问，而不是每步都等指令。

能力边界（诚实）：
  · 能自主做：定时提醒、周期提醒、计划拆解、到点追问、进度报告、取消/暂停；
  · 不能做：物理动作（扫地/关灯/开门）、感知现实（看不到你有没有睡）；
    这类只提醒/记录，不假装执行。
  · 所有自主动作可撤销：说「取消任务 / 暂停 / 任务列表」即可。

纯本地：任务存 JSON，重启不丢；不联网、不训练。
"""
import json
import os
import re
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_STORE = os.environ.get("ROBOT_TASKS") or os.path.join(_HERE, "autonomy_tasks.json")
_TASKS = None          # list[dict]
_STORE_MTIME = None
_SEQ = 0

# 常见目标的通用计划（不是答案，是可执行的步骤骨架）
_PLANS = {
    "早睡": ("23:00", ["22:30 停止高强度用脑", "22:45 放下手机/调暗灯",
                      "23:00 上床，不再刷屏", "第二天同一时间复盘睡够没有"]),
    "减肥": ("每天", ["先定一个可核目标：每周减 0.3–0.5kg 或腰围 -1cm",
                     "每餐先吃蛋白质和蔬菜，再吃主食",
                     "每天走 6000 步或 20 分钟力量训练",
                     "每周同一时间称重一次，只看趋势"]),
    "学习": ("每天", ["定一个可交付的小目标（今天能独立做出什么）",
                     "拆成 25 分钟一段，段间休息 5 分钟",
                     "每段结束写一句「学到了什么」",
                     "每周复盘一次：哪里卡住、下周改什么"]),
    "喝水": ("每2小时", ["每次 200–300ml，不要一次猛灌",
                        "起床后、饭前、运动后各补一次",
                        "尿色偏深就说明还不够"]),
    "久坐": ("每小时", ["站起来 2 分钟，走几步", "肩颈转一转，别一直低头",
                        "顺便看一眼远处，让眼睛休息"]),
    "整理": ("每天", ["先扔垃圾/收走不属于桌面的东西",
                     "把常用物品放回固定位置",
                     "最后擦一遍台面，只留当天要用的"]),
    "出门": ("今天", ["先定目的地、时间、和谁一起（缺的先用默认，出发前再改）",
                     "选交通并给备选：地铁/公交/打车，算上步行时间",
                     "列清单：证件、充电、钥匙、雨具/水",
                     "出发前看天气和路况，留 15 分钟余量"]),
    "吃药": ("每天", ["按医嘱时间吃，别自行加减量",
                     "用温水送服，注意是否空腹",
                     "设一个固定提醒点，吃完记一下"]),
}

_GOAL_WORDS = tuple(_PLANS.keys())

# 通用目标：不靠具体动词清单，认「意图结构」——想要某结果 + 未来/安排
_GOAL = re.compile(
    r"(帮我|给我|替我|我要|我想|我希望|我打算|计划|安排|规划|制定|设计|监督)"
    r".{0,12}(陪|照料|照顾|安排|计划|规划|提醒|休息|放松|学习|运动|早睡|减肥|整理|戒|坚持|开始|做|弄)"
    r"|(交给你|你来|你定|你安排)"
    r"|(出门|出行|旅行|玩).{0,12}(规划|安排|计划|怎么)"
    r"|(规划|安排|计划).{0,12}(交给你|你来|你定)")
_GOAL_CONT = re.compile(r"^(包含|包括|还有|然后|另外|以及|核心是|重点是|主要是|就是)")
_ITEM_HINT = re.compile(r"提醒|休息|放松|陪伴|照料|照顾|喝水|吃饭|运动|学习|睡觉|工作|家务")


_CHORE = re.compile(r"卫生|打扫|扫地|拖地|收拾|整理|垃圾|擦桌|洗碗|洗衣服|家务")
_DELEGATE = re.compile(r"(你|帮我|交给你|你来).{0,8}(把|收拾|打扫|整理|照看|看着|处理|弄)"
                       r"|(家里|家里边).{0,6}(卫生|打扫|收拾|家务)")


def has_active():
    return any(x.get("state") == "pending" for x in _load())


def is_delegation(text):
    """委派：优先用角色+动作类别判断；旧名词规则只作兜底。"""
    try:
        import delegate as _DG
        if _DG.is_request(text):
            return True
    except Exception:
        pass
    t = str(text or "")
    return bool(_CHORE.search(t) and _DELEGATE.search(t))


def is_followup_how(text):
    return bool(re.search(r"(你会怎么|你看你会|你打算怎么|你准备怎么).{0,4}(做|处理|安排)", str(text or "")))


def is_goal(text):
    t = str(text or "")
    return bool(is_delegation(t) or _GOAL.search(t)
                or (_GOAL_CONT.search(t) and _ITEM_HINT.search(t)))


_CONT_END = re.compile(r"(包含|包括|还有|然后|另外|以及|核心是|重点是|主要是|就是|比如|例如)$")
_DANGLE = re.compile(r"(帮我|给我|替我|安排|规划|计划|准备|提醒|盯着|监督)(一下|一个)?$")


def is_partial_goal(text):
    """只有「悬空」片段才等下一段：以 包含/然后… 结尾，或以光杆动词结尾。
    完整目标（有对象、有句号）立即执行，不再挂住。"""
    t = str(text or "").strip().strip("。！？!? 　")
    if not t:
        return False
    return bool(_CONT_END.search(t) or _DANGLE.search(t))


def _generic_plan(text):
    """把自然语言目标拆成通用计划（不是按关键词背答案）。"""
    raw = re.split(r"[、，,；;。]|包含|包括|还有|以及|另外|核心是|重点是|主要是",
                   str(text or ""))
    items = []
    for x in raw:
        x = re.sub(r"^(不过|那么|然后|就是|嗯|那个|这个)[，,]?", "", x.strip(" 　"))
        if len(x) >= 2:
            items.append(x)
    goal = items[0] if items else str(text)[:16]
    steps = [f"明确今天要做到的结果：{goal}"]
    if len(items) > 1:
        steps.append("把这几件事排进时间块：" + "；".join(items[1:5]))
    steps += ["按上午/下午/晚上分块，每块只放 1–2 件，别排满",
              "做完一件记一下；没做完顺延，不追债",
              "晚上复盘：哪件真有用留下，哪件是负担删掉"]
    return goal, steps


def _load(force=False):
    """按文件 mtime 自动重读：多个进程（宠物/接口）写同一份任务时也能同步。"""
    global _TASKS, _STORE_MTIME
    try:
        mt = os.path.getmtime(_STORE)
    except OSError:
        mt = 0.0
    if _TASKS is not None and not force and mt == _STORE_MTIME:
        return _TASKS
    try:
        with open(_STORE, encoding="utf-8") as fh:
            _TASKS = json.load(fh)
    except Exception:
        _TASKS = []
    _STORE_MTIME = mt
    return _TASKS


def _save():
    global _STORE_MTIME
    data = _load()          # 先取数据，再打开文件（"w" 会截断，顺序不能反）
    try:
        with open(_STORE, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
        _STORE_MTIME = os.path.getmtime(_STORE)
    except OSError:
        pass


# ---------------------------------------------------------------- 时间解析
def _cn_num(s):
    mp = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
          "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
    if s.isdigit():
        return int(s)
    if s in mp:
        return mp[s]
    if s.startswith("十"):
        return 10 + mp.get(s[1:], 0)
    if "十" in s:
        a, b = s.split("十", 1)
        return mp.get(a, 1) * 10 + (mp.get(b, 0) if b else 0)
    return None


def _parse_when(t, now=None):
    """→ (due_epoch, every_seconds 或 None, note)"""
    now = float(now if now is not None else time.time())
    # 每隔 N 分钟/小时（周期）
    m = re.search(r"每(?:隔)?\s*([0-9一二两三四五六七八九十]+)\s*(分钟|分|小时|钟头)", t)
    if m:
        n = _cn_num(m.group(1)) or 1
        sec = n * (3600 if "小时" in m.group(2) or "钟头" in m.group(2) else 60)
        return now + sec, sec, f"每 {n} {'小时' if sec >= 3600 else '分钟'}"
    # N 分钟后
    m = re.search(r"([0-9一二两三四五六七八九十]+)\s*(分钟|分|小时|钟头)\s*(?:后|以后|之后)", t)
    if m:
        n = _cn_num(m.group(1)) or 1
        sec = n * (3600 if "小时" in m.group(2) or "钟头" in m.group(2) else 60)
        return now + sec, None, f"{n} {'小时' if sec >= 3600 else '分钟'}后"
    # HH:MM
    m = re.search(r"([0-9]{1,2})\s*[:：]\s*([0-9]{2})", t)
    if m:
        hh, mm = int(m.group(1)), int(m.group(2))
        due = _at_time(now, hh, mm)
        return due, None, f"{hh:02d}:{mm:02d}"
    # X 点（可带 半/刻/分）
    m = re.search(r"([0-9一二两三四五六七八九十]+)\s*点\s*(半|[0-9]{1,2}\s*分?)?", t)
    if m:
        hh = _cn_num(m.group(1)) or 0
        mm = 30 if m.group(2) == "半" else 0
        if m.group(2) and m.group(2).endswith("分"):
            mm = int(re.sub(r"\D", "", m.group(2)) or 0)
        if "下午" in t or "晚上" in t:
            hh = hh + 12 if hh < 12 else hh
        due = _at_time(now, hh, mm)
        return due, None, f"{hh:02d}:{mm:02d}"
    return None, None, ""


def _at_time(now, hh, mm):
    lt = time.localtime(now)
    due = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hh, mm, 0,
                       lt.tm_wday, lt.tm_yday, -1))
    if due <= now:
        due += 86400          # 过了就排到明天
    return due


# ---------------------------------------------------------------- 建任务
def _dup(kind, title, window=300.0):
    now = time.time()
    for x in _load():
        if (x.get("state") == "pending" and x.get("kind") == kind
                and x.get("title") == title and now - x.get("created", 0) < window):
            return x
    return None


def _new(kind, title, steps=None, due=None, every=None, note=""):
    global _SEQ
    _load()
    _SEQ += 1
    task = {"id": f"t{int(time.time())}_{_SEQ}", "kind": kind, "title": title,
            "steps": list(steps or []), "due": due, "every": every,
            "state": "pending", "step": 0, "note": note,
            "created": time.time()}
    _TASKS.append(task)
    _save()
    return task


def _fmt_due(ts):
    if not ts:
        return ""
    return time.strftime("%H:%M", time.localtime(ts))


_APPEND = re.compile(r"^(包含|包括|还有|另外|以及|然后|再加|补充)")


def append(text):
    """把「包含…/还有…」追加到最近一个计划，不新建任务。"""
    tasks = [x for x in _load() if x["state"] == "pending" and x["kind"] == "plan"]
    if not tasks:
        return None
    t = tasks[-1]
    body = re.sub(r"^(包含|包括|还有|另外|以及|然后|再加|补充)[，,]?", "",
                  str(text or "").strip()).strip("。 ")
    if not body:
        return None
    t["steps"].insert(1, "补充：" + body)
    _save()
    return f"加上了：{body}。还是原来那个计划，不新建。"


def add(text, now=None):
    """解析一句目标，建任务。返回 (reply, task) 或 (None, None)。"""
    t = str(text or "").strip()
    if not t:
        return None, None
    due, every, when_note = _parse_when(t, now)

    # 1) 周期/定时提醒：提醒我… / 每隔…
    if re.search(r"提醒|叫我|告诉我", t) and (due or every):
        body = re.sub(r"^(小元|小圆|小云)?[，,]?", "", t)
        body = re.sub(r"(每隔|每)\s*[0-9一二两三四五六七八九十]+\s*(分钟|分|小时|钟头)",
                      "", body)
        body = re.sub(r"(提醒我|叫我|告诉我)", "", body)
        body = re.sub(r"[0-9一二两三四五六七八九十]+\s*(点\s*[0-9一二三四五六七八九十半]*|[0-9]{1,2}[:：][0-9]{2})",
                      "", body)
        body = re.sub(r"[0-9一二两三四五六七八九十]+\s*(分钟|分|小时|钟头)\s*(后|以后|之后)",
                      "", body).strip("，,。.！! 　")
        body = body or "该做这件事了"
        task = _new("reminder", body, due=due, every=every, note=when_note)
        when_txt = (_fmt_due(due) + " 到点") if not every else (
            f"每 {int(every // 3600)} 小时" if every >= 3600
            else f"每 {int(every // 60)} 分钟")
        reply = (f"接了，不用你盯着：{when_txt}提醒你「{body}」。"
                 "说「任务列表」能看，说「取消」能撤。")
        return reply, task

    # 1a) 委派（角色+动作类别，不靠名词清单）
    try:
        import delegate as _DG
        _d = _DG.parse(t)
        if (_DG.is_request(t) and _d["cls"] == "physical"
                and not _CHORE.search(t)):
            _title = (f"{_d['verb']}{_d['obj']}")[:16] or "动手类请求"
            _old = _dup("plan", _title)
            if _old:
                return (f"这件事已经在清单里了：{_old['title']}。"
                        "说「任务列表」看进度，说「取消」能撤。", _old)
            steps = ["确认范围：具体做哪些、多久一次",
                     "我能做的：拆清单、按你定的时间提醒、回来跟你核对",
                     "我做不到：没有手、进不了你家，实际动手要你或叫人",
                     "回来按清单验收，没做的顺延"]
            task = _new("plan", _title, steps=steps,
                        due=(now or time.time()) + 600)
            task["step"] = 1
            _r, _k = _DG.capability_reply(_d)
            return (_r + " 我把它记成了清单任务，说「取消」能撤。", task)
        if _DG.is_request(t) and _d["cls"] == "sensing":
            _r, _k = _DG.capability_reply(_d)
            task = _new("monitor", (_d["verb"] + (_d["obj"] or ""))[:16] or "盯一下",
                        every=1800, due=(now or time.time()) + 1800, note="每 30 分钟")
            return (_r + " 我先按每 30 分钟提醒一次，说「取消」能撤。", task)
    except Exception:
        pass

    # 1b) 委派家务（旧规则兜底）：先能力核对
    if is_delegation(t) and _CHORE.search(t):
        steps = ["确认范围：哪些房间、哪些活、多久做一次",
                 "我能做的：把活拆成清单、按你定的时间提醒、回来跟你核对",
                 "我扫不了地、也进不了你家；实际动手要你做或叫保洁",
                 "回来按清单验收，没做的顺延到下次"]
        _old = _dup("chore", "家里卫生安排")
        if _old:
            return (f"卫生这件事已经在安排了。{_old['steps'][0]}；"
                    "下一步我提醒你确认范围。说「任务列表」看，说「取消」能撤。",
                    _old)
        task = _new("chore", "家里卫生安排", steps=steps, due=(now or time.time()) + 600)
        task["step"] = 1
        reply = ("我先把能做的说清，不装：我扫不了地、也进不了你家。"
                 "你出门这段时间，我能做的是——"
                 "① 把卫生拆成清单（哪个房间、哪几样活）；"
                 "② 按你定的时间提醒你/保洁；"
                 "③ 你回来按清单核对，没做的顺延。"
                 "你说个时间，我到点提醒；具体清单要你补一句范围。")
        return reply, task

    # 2) 目标计划：我要早睡 / 帮我减肥 / 监督我学习
    for kw, (sched, steps) in _PLANS.items():
        if kw in t and re.search(r"我|帮|监督|坚持|开始|计划|规划|安排|交给你", t):
            task = _new("plan", f"{kw}计划", steps=steps, note=sched,
                        due=(now or time.time()) + 1800)
            task["step"] = 1          # 第一步已在回复里说了，下一跳从第二步开始
            reply = (f"这个不用你一步步指定，我拆好了：{kw}计划，{sched}。"
                     f"第一步：{steps[0]}。"
                     "到点我会提醒/追问，也能随时说「暂停」或「任务列表」。")
            return reply, task

    # 2b) 通用目标：自然语言描述的计划，不要求固定句式
    if is_goal(t):
        goal, steps = _generic_plan(t)
        _title = f"{goal[:12]}…" if len(goal) > 12 else goal
        _old = _dup("plan", _title)
        if _old:
            return (f"这个目标已经在跑了：{_old['title']}。说「任务列表」能看进度，"
                    "要重排就说「取消」再重新说一遍。", _old)
        task = _new("plan", _title,
                    steps=steps, note="通用计划", due=(now or time.time()) + 600)
        task["step"] = 1
        # 提到「提醒/休息」→ 附带一个周期提醒（默认 90 分钟，明说可改）
        if re.search(r"提醒|休息", t) and not _dup("reminder", "起来休息一下、活动两分钟"):
            _new("reminder", "起来休息一下、活动两分钟", every=5400,
                 due=(now or time.time()) + 5400, note="每 90 分钟")
        return ("这个我按目标拆了，不用你一步步指定："
                f"{steps[0]}；" +
                (f"{steps[1]}；" if len(steps) > 1 else "") +
                "我会按时间块提醒/追问，说「任务列表」能看，说「取消」能撤。",
                task)

    # 3) 监测类：盯着…（诚实：看不到现实，只能定时问/提醒）
    if re.search(r"盯着|看着|注意|留意|监督", t):
        task = _new("monitor", t[:20], every=1800, due=(now or time.time()) + 1800,
                    note="每 30 分钟问一次")
        return ("我接了这个盯着的活，但先说清：我没有眼睛看你现实里做没做，"
                "只能每 30 分钟提醒/问一次。你说「任务列表」能看，「取消」能撤。",
                task)

    return None, None


def describe_last():
    """「你会怎么做」→ 把当前任务的实际步骤说一遍，不新建。"""
    tasks = [x for x in _load() if x["state"] == "pending"]
    if not tasks:
        return "现在没有在跑的任务；你给个目标，我先拆步骤。"
    t = tasks[-1]
    steps = t.get("steps") or []
    body = "；".join(f"{i + 1}) {x}" for i, x in enumerate(steps[:4]))
    return f"按现在这个「{t['title']}」：{body}。要不要我按这个到点提醒？"


def list_text():
    tasks = [x for x in _load() if x["state"] != "done"]
    if not tasks:
        return "现在没有在跑的任务。你说「提醒我…」或「帮我…计划」，我自己排。"
    lines = []
    for i, x in enumerate(tasks, 1):
        nxt = (f"下一步：{x['steps'][x['step']]}" if x["kind"] == "plan" and x["steps"]
               else (f"到点 {_fmt_due(x['due'])}" if x.get("due") else "进行中"))
        lines.append(f"{i}. {x['title']}（{nxt}）")
    return "在跑的任务：\n" + "\n".join(lines) + "\n说「取消第几个」或「取消全部」。"


def cancel(which=None):
    tasks = _load()
    if not tasks:
        return "没有任务可取消。"
    if which is None:
        for x in tasks:
            x["state"] = "done"
        _save()
        return "全取消了。"
    try:
        idx = int(which) - 1
        tasks[idx]["state"] = "done"
        _save()
        return f"取消了：{tasks[idx]['title']}。"
    except Exception:
        return "没找到这个序号。"


def tick(now=None):
    """到点要说的消息列表；执行后推进状态。"""
    now = float(now if now is not None else time.time())
    out = []
    changed = False
    for x in _load():
        if x["state"] != "pending":
            continue
        due = x.get("due") or 0
        if not due or now < due:
            continue
        if x["kind"] == "plan":
            steps = x.get("steps") or []
            i = x.get("step", 0)
            if i < len(steps):
                out.append(f"{x['title']}：{steps[i]}")
                x["step"] = i + 1
                x["due"] = now + 1800        # 下一步 30 分钟后
                changed = True
            else:
                out.append(f"{x['title']}：这一轮做完了，明天同一时间再跟。")
                x["state"] = "done"
                changed = True
        else:
            out.append(f"到点了：{x['title']}")
            if x.get("every"):
                x["due"] = now + x["every"]
            else:
                x["state"] = "done"
            changed = True
    if changed:
        _save()
    return out


def demonstrate():
    print("== 任务自主层（判据考前冻结） ==")
    ok = []
    now = 1_700_000_000.0
    global _TASKS, _STORE
    _STORE = os.path.join("/tmp", "robot_autonomy_demo.json")
    try:
        os.remove(_STORE)
    except OSError:
        pass
    def _reset():
        global _TASKS, _STORE_MTIME
        try:
            os.remove(_STORE)
        except OSError:
            pass
        _TASKS, _STORE_MTIME = [], None

    _reset()

    r, t = add("提醒我十分钟后喝水", now)
    ok.append(bool(t) and t["kind"] == "reminder" and t["due"] == now + 600)
    print("① 定时提醒：十分钟后 → 建一次性任务")

    r, t = add("每两小时提醒我起来走走", now)
    ok.append(bool(t) and t["every"] == 7200)
    print("② 周期提醒：每两小时 → 循环任务")

    r, t = add("我要开始早睡", now)
    ok.append(bool(t) and t["kind"] == "plan" and len(t["steps"]) >= 3)
    print("③ 目标计划：只说目标也能拆步骤（早睡）")

    msg = tick(now + 601)
    ok.append(any("喝水" in m for m in msg))
    print("④ 到点自己执行：tick 产出提醒，不用再指定")

    msg = tick(now + 601)
    ok.append(not any("喝水" in m for m in msg))   # 一次性不重复
    print("⑤ 一次性任务执行完不重复")

    r, t = add("盯着我别摸鱼", now)
    ok.append("没有眼睛" in r)
    print("⑥ 监测类：诚实说明看不见现实，只能定时问")

    ok.append("在跑的任务" in list_text())
    ok.append("取消" in cancel("1") or "取消了" in cancel("1"))
    print("⑦ 可查看、可取消")

    # 自然语言目标（不是固定句式）
    _reset()
    r, t = add("帮我安排今天一整天的居家陪伴照料，包含提醒休息、放松", now)
    ok.append(bool(t) and t["kind"] == "plan" and "时间块" in " ".join(t["steps"]))
    _tk = [x for x in _load() if x["kind"] == "reminder"]
    ok.append(bool(_tk) and _tk[0]["every"] == 5400)
    print("⑨ 自然语言目标：整日陪伴/照料 → 计划 + 每 90 分钟休息提醒")

    ok.append(not is_partial_goal("包含提醒休息"))
    ok.append(is_goal("安排今天一整天的居家陪伴照料"))
    ok.append(is_goal("今天出门的规划交给你来安排"))
    print("⑩ 目标识别：整日安排/交给你安排都能认；包含…走追加不挂起")

    # 计划任务推进
    _reset()
    _add_plan = add("帮我做减肥计划", now)[1]
    m1 = tick(now + 1801)
    ok.append(bool(m1) and "蛋白质" in m1[0])
    print("⑧ 计划任务：到点给下一步并自动排下一次")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
