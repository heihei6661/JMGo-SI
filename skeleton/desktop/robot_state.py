# -*- coding: utf-8 -*-
"""robot_state.py —— 桌面机器人的动作状态机（纯逻辑，不依赖 GUI）。

状态：idle / walk / wave / sit / bow / dance
输出：pose() 给出各部位的偏移量（像素），GUI 只负责画。

说明：动画是**表现层**，用浮点没问题；决策/计数仍走项目里的有理数纪律。
"""
import math
import re

STATES = ("idle", "walk", "walk_up", "walk_down", "wave", "sit", "bow", "dance")


class RobotState:
    def __init__(self, x=0, y=0, bounds=(0, 1440)):
        self.state = "idle"
        self.t = 0
        self.x = float(x)
        self.y = float(y)
        self.dir = 1                 # 1 向右，-1 向左
        self.bounds = bounds
        self.speed = 2.0

    def set_state(self, name):
        if name not in STATES:
            name = "idle"
        self.state = name
        self.t = 0
        if name == "walk":
            self.dir = self.dir or 1
        return self.state

    def tick(self, dt=1.0):
        self.t += dt
        if self.state in ("walk_up", "walk_down"):
            self.y += self.speed * dt * (-1 if self.state == "walk_up" else 1)
            if self.y < 40:
                self.y = 40
            if self.y > self.bounds[1] + 200:
                self.y = self.bounds[1] + 200
        if self.state == "walk":
            self.x += self.speed * dt * self.dir
            lo, hi = self.bounds
            if self.x <= lo:
                self.x, self.dir = lo, 1
            elif self.x >= hi:
                self.x, self.dir = hi, -1
        return self

    def pose(self):
        """返回绘制用的偏移量（像素）与视线方向。"""
        s, t = self.state, self.t
        bob = math.sin(t * 0.15) * 1.5 if s in ("idle", "sit") else 0
        p = {"head_dy": bob, "body_dy": bob, "lean": 0.0,
             "arm_l": 0.0, "arm_r": 0.0, "leg_l": 0.0, "leg_r": 0.0,
             "eye_open": 1.0, "dir": self.dir, "walking": False}
        if s in ("walk", "walk_up", "walk_down"):
            swing = math.sin(t * 0.6) * 12
            p.update(leg_l=swing, leg_r=-swing, arm_l=-swing * 0.6,
                     arm_r=swing * 0.6, walking=True)
        elif s == "wave":
            p["arm_r"] = -55 + math.sin(t * 0.8) * 10
        elif s == "sit":
            p.update(body_dy=10, leg_l=-35, leg_r=-35, arm_l=6, arm_r=6)
        elif s == "bow":
            p.update(lean=18, head_dy=8)
        elif s == "dance":
            p.update(arm_l=-40 + math.sin(t * 0.7) * 20,
                     arm_r=40 + math.cos(t * 0.7) * 20,
                     body_dy=math.sin(t * 0.5) * 4)
        # 眨眼：每 ~3 秒闭 0.12 秒
        if (t % 3.0) > 2.85:
            p["eye_open"] = 0.15
        return p


def command_of(text):
    """把一句话变成动作（先动作，后聊天）。返回动作名或 None。"""
    t = str(text or "")
    if not t:
        return None
    if any(w in t for w in ("退出", "关掉", "再见")):
        return "quit"
    if any(w in t for w in ("回来", "回到", "回原位", "回位")):
        return "reset"
    if any(w in t for w in ("停下", "别走", "站住", "别动", "停")):
        return "idle"
    if any(w in t for w in ("跳舞", "跳个舞")):
        return "dance"
    if any(w in t for w in ("鞠躬", "弯腰", "谢谢", "躬")):
        return "bow"
    if any(w in t for w in ("坐下", "坐一会")):
        return "sit"
    if any(w in t for w in ("挥手", "打招呼", "招招手")):
        return "wave"
    if any(w in t for w in ("向上", "往上", "上面", "上走")):
        return "walk_up"
    if any(w in t for w in ("向下", "往下", "下面", "下走")):
        return "walk_down"
    if any(w in t for w in ("向左", "往左", "左边", "左走")):
        return "walk_left"
    if any(w in t for w in ("向右", "往右", "右边", "右走")):
        return "walk_right"
    if any(w in t for w in ("走", "散步", "转转", "溜达")):
        return "walk"
    return None


_CN = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
       "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _cn_num(tok):
    if tok.isdigit():
        return int(tok)
    if tok in _CN:
        return _CN[tok]
    if "十" in tok:
        a, _, b = tok.partition("十")
        return (_CN.get(a, 1) if a else 1) * 10 + (_CN.get(b, 0) if b else 0)
    return 0


def steps_in(text):
    """「左走三步 / 往上走 2 步」→ 3 / 2；没说步数 → 0。"""
    m = re.search(r"([一二两三四五六七八九十\d]+)\s*步", str(text or ""))
    return _cn_num(m.group(1)) if m else 0


def is_obstacle(text):
    """用户在报告/提醒障碍物。"""
    return bool(re.search(r"障碍|挡住|前面有东西|别撞|要撞|躲开|躲过|"
                          r"绕开|绕过|绕过去|避让|避开|撞到",
                          str(text or "")))


_QUESTION = re.compile(
    r"在哪|哪里|哪儿|是什么|什么是|为什么|怎么|如何|谁|多少|几点|几号|"
    r"星期几|是不是|能不能|可不可以|有没有|干什么|做什么|干嘛|吗$|呢$|"
    r"帮我|给我|查一下|搜一下|告诉我|解释一下|翻译|算一下|看一下")


def looks_like_question(text, max_len=30):
    """没听到唤醒词时，判断这句话是不是在提问/请求。

    只放行“问句/请求形态”的短句；陈述句/电视长句仍要唤醒词。
    """
    t = str(text or "").strip("，,。.！!？? 　")
    if not (2 <= len(t) <= max_len):
        return False
    return bool(_QUESTION.search(t))


_CONT_END = ("的话", "但是", "因为", "所以", "如果", "然后", "就是",
             "那个", "这个", "关于", "对于", "觉得", "我想", "我要",
             "想问", "问一下", "说一下", "帮我", "请你", "你能", "可以",
             "还是", "或者", "和", "跟", "与", "的", "是", "有", "要",
             "想", "给", "把", "被", "让", "对", "从", "到", "去", "来")


def continues(text):
    """这句话像没说完？→ 等下一段语音拼接。

    只看词形（结尾是“的话/因为/我想…”，或短到只有一两个字），
    不判断语义；真正的拼接调用方还会排除唤名/命令/完整问句。
    """
    t = str(text or "").strip("，,。.！!？? 　")
    if not t:
        return False
    if len(t) <= 2:
        return True
    return t.endswith(_CONT_END)


def _total_steps(text):
    """总步数：先去掉「第 N 步」（那是障碍位置），再找「走 N 步」。"""
    t = re.sub(r"第[一二两三四五六七八九十\d]+步", "", str(text or ""))
    return steps_in(t)


def avoid_plan(text, step_seconds=0.55, context=None):
    """障碍处理计划 → (phases, 说明)。

    phases 是 [(状态, 秒数)]：先走 N 步、侧移绕开、再把剩下的步数走完。
    没有方向/步数时只停，不假装能绕。

    context 是上一句动作的记忆（direction/steps/obstacle_at），
    用来接住「第三步是障碍物」「你自己判断」这种省略句。
    """
    steps = _total_steps(text)
    direction = ""
    for w, st in (("左", "walk_left"), ("右", "walk_right"),
                  ("上", "walk_up"), ("下", "walk_down")):
        if w in text:
            direction = st
            break
    m = re.search(r"第([一二两三四五六七八九十\d]+)步", text)
    obs_at = steps_in(m.group(0)) if m else None
    ctx = context or {}
    if not direction:
        direction = ctx.get("direction") or ""
    if not steps:
        steps = int(ctx.get("steps") or 0)
    if obs_at is None:
        obs_at = ctx.get("obstacle_at")
    if obs_at is None:
        obs_at = 1
    auto = any(w in text for w in ("绕", "躲", "避", "想办法", "看着办",
                                   "自己处理", "自己看着", "判断"))
    if direction and steps >= 1:
        before = max(1, min(steps, obs_at - 1 or 1))
        rest = max(0, steps - before)
        phases = [(direction, before * step_seconds), ("walk_down", 0.6)]
        if rest:
            phases.append((direction, rest * step_seconds))
        return phases, f"好，我先走{before}步，绕开障碍，再把剩下{rest}步走完。"
    if auto:
        return [("walk_down", 0.8)], "好，我先停下，往旁边绕一下。"
    return [], "收到，前面有障碍物，我先停下。要我绕过去吗？"


def wake_split(text, wakes=("小元", "机器人", "小机器人")):
    """唤醒词：命中就剥掉（含连续重复）；返回 (是否唤醒, 剩余文本)。

    ASR 常把「小元小元」识别成「小圆小圆」「小元小圆」等，
    所以剥掉第一个后，继续剥掉开头残留的唤名，直到不再是唤名。
    """
    t = str(text or "").strip()
    weak = ("元元", "圆圆")          # 太短，只能在句首算唤名
    hit = False
    for w in wakes:
        idx = t.find(w)
        if idx >= 0 and (w not in weak or idx == 0):
            # 唤名前的噪声字（ASR 常吐「枣圆小圆…」）一起丢掉
            t = t[idx + len(w):].lstrip("，,。.！!？? 　")
            hit = True
            break
    if not hit:
        return False, t
    changed = True
    while changed:
        changed = False
        for w in wakes:
            if t.startswith(w):
                t = t[len(w):].lstrip("，,。.！!？? 　")
                changed = True
                break
    return True, t.strip("，,。.！!？? 　")


def demonstrate():
    print("== 桌面机器人状态机：十题（判据考前冻结） ==")
    ok = []
    r = RobotState(x=100, bounds=(0, 200))

    ok.append(r.pose()["arm_l"] == 0 and r.pose()["leg_l"] == 0)
    print(f"① 待机 → {r.state}")

    r.set_state("walk")
    x0 = r.x
    r.tick(1)
    ok.append(r.x > x0 and r.pose()["walking"])
    print(f"② 走动 → x {x0}→{r.x}")

    r.x = 200
    r.tick(1)
    ok.append(r.dir == -1)
    print("③ 边界 → 掉头")

    r.set_state("wave")
    ok.append(r.pose()["arm_r"] < -40)
    print(f"④ 挥手 → arm_r={r.pose()['arm_r']:.1f}")

    r.set_state("sit")
    ok.append(r.pose()["body_dy"] > 0 and r.pose()["leg_l"] < 0)
    print("⑤ 坐下 → 身体下沉、腿收起")

    r.set_state("bow")
    ok.append(r.pose()["lean"] > 0)
    print(f"⑥ 鞠躬 → lean={r.pose()['lean']}")

    r.set_state("dance")
    a1 = r.pose()["arm_l"]
    r.tick(1.5)
    ok.append(r.pose()["arm_l"] != a1)
    print("⑦ 跳舞 → 手臂摆动")

    r.set_state("unknown")
    ok.append(r.state == "idle")
    print("⑧ 非法状态 → 回 idle")

    # ⑨ 动作词
    cases = {"向右走两步": "walk_right", "向左走": "walk_left",
             "别走了": "idle", "挥挥手": "wave", "坐下": "sit",
             "鞠个躬": "bow", "跳个舞": "dance", "回来": "reset",
             "今天天气怎么样": None}
    ok.append(all(command_of(k) == v for k, v in cases.items()))
    print(f"⑨ 动作词 → {[(k, command_of(k)) for k in list(cases)[:3]]}…")

    # ⑩ 唤醒词：句首命中剥掉，句中不误触
    w1, t1 = wake_split("小元，今天天气怎么样")
    w2, _t2 = wake_split("今天天气怎么样")
    ok.append(w1 and t1 == "今天天气怎么样" and not w2)
    print(f"⑩ 唤醒词 → 命中={w1} 剩余「{t1}」；未命中={not w2}")

    # ⑪ 连叫两声 / 只叫名字
    w3, t3 = wake_split("小元小元", ("小元", "小圆"))
    w4, t4 = wake_split("小圆小元", ("小元", "小圆"))
    w5, t5 = wake_split("小元小元你好", ("小元", "小圆"))
    w6, _t6 = wake_split("汤圆圆圆的很可爱", ("小元", "元元", "圆圆"))
    w7, t7 = wake_split("枣圆小圆你在干什么", ("小元", "小圆"))
    ok.append(w3 and t3 == "" and w4 and t4 == ""
              and w5 and t5 == "你好" and not w6
              and w7 and t7 == "你在干什么")
    print(f"⑪ 连续唤名 → 「{t3}」「{t4}」「{t5}」；"
          f"句中「圆圆」不误触={not w6}；噪声前缀 → 「{t7}」")

    # ⑫ 没唤醒词时的问句兜底
    ok.append(looks_like_question("我的衣服在哪")
              and looks_like_question("朋友生气了应该怎么哄")
              and looks_like_question("帮我查一下明天天气")
              and not looks_like_question("今天电视里那个人说话了")
              and not looks_like_question("嗯"))
    print("⑫ 问句兜底 → 在哪/怎么 放行；陈述句/太短 不放行")

    # ⑬ 半句判定：中断的两段语音要能拼起来
    ok.append(continues("觉得现在的黄金的话")
              and continues("我想问一下")
              and not continues("买风险高不高")
              and not continues("今天天气怎么样"))
    print("⑬ 半句判定 → 的话/我想问 等下一段；完整问句/寒暄 直接答")

    ok.append(steps_in("左走三步") == 3 and steps_in("往上走2步") == 2
              and steps_in("走十二步") == 12 and steps_in("往前走") == 0)
    print("⑭ 步数 → 三=3 / 2=2 / 十二=12 / 没说=0")

    ok.append(is_obstacle("第二步有一个障碍物")
              and is_obstacle("前面有东西别撞")
              and not is_obstacle("往前走"))
    print("⑮ 障碍 → 报告/提醒=True；普通走动=False")

    ph, msg = avoid_plan("往左走三步第二步有个障碍物你自己想办法")
    ok.append(len(ph) == 3 and ph[0][0] == "walk_left"
              and ph[-1][0] == "walk_left" and "绕开" in msg)
    ph2, msg2 = avoid_plan("第二步有一个障碍物")
    ok.append(ph2 == [] and "要" in msg2)
    ph3, _ = avoid_plan("绕过去")
    ok.append(ph3 and ph3[0][0] == "walk_down")
    print(f"⑯ 避障计划 → 走-绕-走 {len(ph)} 段；无步数只停；绕过去侧移")

    ctx = {"direction": "walk_right", "steps": 3, "obstacle_at": None}
    ph4, msg4 = avoid_plan("第三步是障碍物", context=ctx)
    ok.append(len(ph4) == 3 and ph4[0][0] == "walk_right"
              and "走2步" in msg4 and "剩下1步" in msg4)
    ctx["obstacle_at"] = 2
    ph5, _ = avoid_plan("你自己判断", context=ctx)
    ok.append(len(ph5) == 3 and ph5[-1][0] == "walk_right")
    print(f"⑰ 省略句 → 「第三步是障碍物」接上上一句：{msg4}")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
