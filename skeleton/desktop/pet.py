# -*- coding: utf-8 -*-
"""pet.py —— 桌面悬浮机器人（macOS / tkinter）。

功能：
  · 无边框、置顶、可拖动；双击打开聊天
  · 右键菜单：聊天 / 说话（麦克风）/ 散步 / 挥手 / 坐下 / 鞠躬 / 跳舞 / 回位 / 退出
  · 聊天走后端 /api/chat；朗读用 sherpa-onnx TTS；语音输入用 sherpa-onnx ASR
  · 后端没起时自动拉起 server.py

启动：
    python3 desktop/pet.py
自检（不出窗口交互）：
    python3 desktop/pet.py --selftest
"""
import json
import os
import subprocess
import sys
import threading
import re
import time
import tkinter as tk
import urllib.request
from tkinter import messagebox

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in (ROOT, os.path.join(ROOT, "robot"), os.path.join(ROOT, "think"),
          os.path.join(ROOT, "logic")):
    if p not in sys.path:
        sys.path.insert(0, p)

from robot_state import (RobotState, wake_split, command_of,
                         looks_like_question, continues, steps_in,
                         is_obstacle, avoid_plan)

W, H = 180, 220
CFG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "user.json")

# ---- 半句拼接（全局规则，不逐句补）----
# 「如果…」起了头却没有问点（怎么/怎么办/吗/多少…）→ 前提还没说完，
# 这种话不许当场回答（一换气就答=打断用户）。
_SUSPEND_OPEN = re.compile(
    r"^(如果|要是|假如|假如说|万一|当我|等我|比如说|比如说吧|就是|就是说我)")
_ASK_POINT = re.compile(
    r"怎么|如何|怎么样|会怎样|什么反应|怎么办|吗|么$|么$|多少|几|哪|为什么|"
    r"该不该|能不能|会不会|对不对|可不可以|要不要|好不好|告诉我|说一下|"
    r"说说|提醒|陪我|处理|怎么样办")


def _load_cfg():
    try:
        with open(CFG, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save_cfg(d):
    try:
        with open(CFG, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False, indent=1)
    except OSError:
        pass
TICK_MS = 50
API = "http://127.0.0.1:8000"
BG = "#0e131f"


def _round_rect(c, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return c.create_polygon(pts, smooth=True, **kw)


class Pet:
    def __init__(self, selftest=False):
        self.root = tk.Tk()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        # macOS 上 Tk 的 -transparent 会把整窗（含画的内容）变成透明，
        # 所以默认用深色底；确实要透明时加 --transparent 再试。
        self.transparent = False
        if "--transparent" in sys.argv:
            try:
                self.root.wm_attributes("-transparent", True)
                self.root.configure(bg="systemTransparent")
                self.transparent = True
            except tk.TclError:
                self.root.configure(bg=BG)
        else:
            self.root.configure(bg=BG)
        self.sw = self.root.winfo_screenwidth()
        self.sh = self.root.winfo_screenheight()
        self.st = RobotState(x=self.sw - W - 60, y=self.sh - H - 120,
                             bounds=(20, self.sw - W - 20))
        self.root.geometry(f"{W}x{H}+{int(self.st.x)}+{int(self.st.y)}")
        self.canvas = tk.Canvas(self.root, width=W, height=H, highlightthickness=0,
                                bg="systemTransparent" if self.transparent else BG)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<Double-Button-1>", lambda e: self.open_chat())
        self.canvas.bind("<Button-2>", self._menu)
        self.canvas.bind("<Button-3>", self._menu)

        self.chat = None
        self.log = None
        self.entry = None
        self.speak_on = True
        self.spk = None
        self._tts_lock = threading.Lock()
        self._drag_off = (0, 0)
        self._answered = True
        self._last_said = ""
        self._recent_said = []
        self._quiet_until = 0.0
        self._last_speech_end = 0.0
        self._pending_text = ""
        self._pending_at = 0.0
        self._merge_window = 8.0
        self._walk_until = 0.0
        self._plan = []
        self._plan_until = 0.0
        self._motion_ctx = {}
        self._speech_seq = 0
        self._pending_weather = None
        self._auto_beat = time.time()
        self.avatar = None
        self.avatar_flip = None
        self._load_avatar()
        self.cfg = _load_cfg()
        self.address = self.cfg.get("称呼", "爸爸")
        self._need_ask = ("称呼" not in self.cfg) and not selftest
        self._moved = False
        self.session = f"desktop_{int(time.time())}"
        self._menu_build()
        self.selftest = selftest
        self.auto = not selftest          # 无人值守时默认开「自动听」
        self.wakes = ("小元", "小圆", "小源", "小原", "小猿", "小远",
                      "小苑", "小媛", "小冤", "小云", "小愿", "小缘",
                      "小袁", "小文", "小雯", "小闻", "小温", "晓元",
                      "晓圆", "晓云", "晓媛", "肖元", "肖圆", "肖云",
                      "元元", "圆圆",
                      "机器人", "小机器人")
        self._stop_auto = threading.Event()
        self._await_cmd_until = 0.0        # 叫完名字后 8 秒内，下一段直接当指令
        self._goal_active_until = 0.0      # 目标句进行中：后续补充句不用再叫名字
        self._session_start = time.time()
        self._last_user = time.time() - 7200   # 视为「刚启动，还没活动」
        self._proactive_file = os.path.join(HERE, "_proactive.json")
        self._last_proactive = {}
        self._recent_proactive = []
        try:
            with open(self._proactive_file, encoding="utf-8") as _pf:
                _pd = json.load(_pf)
            self._last_proactive = _pd.get("last") or {}
            self._recent_proactive = [x for x in (_pd.get("recent") or [])
                                      if time.time() - x < 3600]
            self._last_any = float(_pd.get("any") or 0)
        except Exception:
            pass
        self._proactive_enabled = True
        self._recent_topics = []
        self._last_self_goal = None
        self._last_goal_at = 0.0
        self._last_growth = None
        self._heard_last = ""
        self._last_any = 0.0
        threading.Thread(target=self._autonomy_loop, daemon=True).start()
        self._empty_streak = 0
        self._hinted = False
        self.heard = []
        self._bubble = ""
        self._bubble_until = 0.0
        # 预热：先把 ASR/TTS 模型和常用短句加载好，第一句不再等几秒
        threading.Thread(target=self._warm_models, daemon=True).start()
        if self.auto:
            threading.Thread(target=self._auto_loop, daemon=True).start()
        if self._need_ask:
            self.root.after(600, self._ask_address)
        self._loop()

    # ---------------- 画 ----------------
    def _draw(self):
        c = self.canvas
        c.delete("all")
        p = self.st.pose()
        if getattr(self, "avatar", None) is not None:
            img = (self.avatar_flip if (p.get("walking") and p.get("dir", 1) < 0)
                   else self.avatar)
            c.create_image(W // 2, H - 8 + p.get("body_dy", 0),
                           image=img, anchor="s")
            if self._bubble and time.time() < self._bubble_until:
                _round_rect(c, 8, H - 40, W - 8, H - 12, 8,
                            fill="#0b1020", outline="#2c3852", width=1)
                txt = self._bubble if len(self._bubble) <= 16 else self._bubble[:16] + "…"
                c.create_text(W / 2, H - 26, text=f"🎧 {txt}", fill="#9fe8ff",
                              font=("PingFang SC", 10))
            return
        lean = p["lean"]
        ox = 0
        # 影子
        c.create_oval(40, H - 26, 140, H - 12, fill="#000000", stipple="gray25",
                      outline="")
        # 腿
        lx, rx = 70, 104
        c.create_line(lx, 150, lx + p["leg_l"] * 0.3, 178, fill="#8f7bff",
                      width=9, capstyle="round")
        c.create_line(rx, 150, rx - p["leg_r"] * 0.3, 178, fill="#8f7bff",
                      width=9, capstyle="round")
        # 身体
        by = 90 + p["body_dy"] + lean * 0.4
        _round_rect(c, 52 + lean * 0.3, by, 128 + lean * 0.3, by + 62, 16,
                    fill="#182033", outline="#46e0ff", width=2)
        # 手臂
        c.create_line(52 + lean * 0.3, by + 14,
                      36, by + 34 + p["arm_l"], fill="#46e0ff", width=7,
                      capstyle="round")
        c.create_line(128 + lean * 0.3, by + 14,
                      144, by + 34 + p["arm_r"], fill="#46e0ff", width=7,
                      capstyle="round")
        # 头
        hy = 28 + p["head_dy"] + lean
        _round_rect(c, 50 + lean * 0.6, hy, 130 + lean * 0.6, hy + 60, 18,
                    fill="#131a2b", outline="#46e0ff", width=2)
        # 天线
        c.create_line(90 + lean * 0.6, hy, 90 + lean * 0.6, hy - 14,
                      fill="#46e0ff", width=3)
        c.create_oval(85 + lean * 0.6, hy - 22, 95 + lean * 0.6, hy - 12,
                      fill="#8f7bff", outline="")
        # 眼睛（眨眼）
        eh = max(1.5, 9 * p["eye_open"])
        for ex in (74 + lean * 0.6, 106 + lean * 0.6):
            c.create_oval(ex - 5, hy + 24 - eh / 2, ex + 5, hy + 24 + eh / 2,
                          fill="#7fe9ff", outline="")
        # 嘴
        c.create_line(82 + lean * 0.6, hy + 44, 98 + lean * 0.6, hy + 44,
                      fill="#8f7bff", width=3, capstyle="round")
        # 听到的话（调试气泡）
        if self._bubble and time.time() < self._bubble_until:
            _round_rect(c, 8, H - 40, W - 8, H - 12, 8,
                        fill="#0b1020", outline="#2c3852", width=1)
            txt = self._bubble if len(self._bubble) <= 16 else self._bubble[:16] + "…"
            c.create_text(W / 2, H - 26, text=f"🎧 {txt}", fill="#9fe8ff",
                          font=("PingFang SC", 10))

    def _loop(self):
        if self.auto and time.time() - getattr(self, "_auto_beat", 0) > 20:
            self._auto_beat = time.time()
            try:
                with open(os.path.join(HERE, "_pet.log"), "a",
                          encoding="utf-8") as _f:
                    _f.write(f"{time.strftime('%H:%M:%S')} [watchdog] "
                             "auto listen stalled -> restart\n")
            except OSError:
                pass
            self._bubble, self._bubble_until = "我卡住了，重启一下耳朵", time.time() + 3
            self.root.after(500, self._restart_self)
            return
        self.st.tick(1.0)
        if self._plan_until and time.time() >= self._plan_until:
            self._next_phase()
        if (self._walk_until and time.time() >= self._walk_until
                and self.st.state in ("walk", "walk_up", "walk_down")):
            self.st.set_state("idle")
            self._walk_until = 0.0
            self._bubble, self._bubble_until = "到了", time.time() + 1.5
        self._draw()
        if self.st.state in ("walk", "walk_up", "walk_down"):
            self.root.geometry(f"+{int(self.st.x)}+{int(self.st.y)}")
        self.root.after(TICK_MS, self._loop)

    # ---------------- 拖动 / 菜单 ----------------
    def _press(self, e):
        self._drag_off = (e.x_root - self.st.x, e.y_root - self.st.y)
        self._moved = False

    def _drag(self, e):
        self.st.x = e.x_root - self._drag_off[0]
        self.st.y = e.y_root - self._drag_off[1]
        self.root.geometry(f"+{int(self.st.x)}+{int(self.st.y)}")
        self._moved = True

    def _menu_build(self):
        self.menu = tk.Menu(self.root, tearoff=0)
        self.menu.add_command(label="聊天…", command=self.open_chat)
        self.menu.add_command(label="说话（麦克风）", command=self.voice_input)
        self.menu.add_command(label="自动听：开/关（唤醒词「小元」）",
                              command=self.toggle_auto)
        self.menu.add_command(label="最近听到…", command=self.show_heard)
        self.menu.add_separator()
        self.menu.add_command(label="换形象…", command=self.choose_avatar)
        self.menu.add_separator()
        self.menu.add_command(label="称呼：爸爸", command=lambda: self.set_address("爸爸"))
        self.menu.add_command(label="称呼：妈妈", command=lambda: self.set_address("妈妈"))
        self.menu.add_separator()
        for label, st in (("散步", "walk"), ("挥手", "wave"), ("坐下", "sit"),
                          ("鞠躬", "bow"), ("跳舞", "dance"), ("站好", "idle")):
            self.menu.add_command(label=label,
                                  command=lambda s=st: self.st.set_state(s))
        self.menu.add_separator()
        self.menu.add_command(label="回到右下角", command=self.reset_pos)
        self.menu.add_command(label="退出", command=self.quit)

    def _menu(self, e):
        try:
            self.menu.tk_popup(e.x_root, e.y_root)
        finally:
            self.menu.grab_release()

    def reset_pos(self):
        self.st.x = self.sw - W - 60
        self.st.y = self.sh - H - 120
        self.root.geometry(f"{W}x{H}+{int(self.st.x)}+{int(self.st.y)}")

    # ---------------- 聊天 ----------------
    def open_chat(self):
        if self.chat and tk.Toplevel.winfo_exists(self.chat):
            self.chat.lift()
            return
        w = tk.Toplevel(self.root)
        w.title("元认知骨架 · 聊天")
        w.configure(bg=BG)
        w.geometry("420x520+%d+%d" % (max(20, self.sw - 480), 80))
        w.attributes("-topmost", True)
        self.chat = w

        log = tk.Text(w, bg="#0b1020", fg="#e8edf7", bd=0, wrap="word",
                      font=("PingFang SC", 13), padx=10, pady=8)
        log.pack(fill="both", expand=True, padx=8, pady=(8, 4))
        log.configure(state="disabled")
        self.log = log

        bar = tk.Frame(w, bg=BG)
        bar.pack(fill="x", padx=8, pady=(0, 4))
        entry = tk.Entry(bar, bg="#182033", fg="#e8edf7", insertbackground="#46e0ff",
                         relief="flat", font=("PingFang SC", 13))
        entry.pack(side="left", fill="x", expand=True, ipady=6)
        entry.bind("<Return>", lambda e: self._send_entry())
        self.entry = entry
        tk.Button(bar, text="发送", command=self._send_entry, bg="#6c63ff",
                  fg="white", relief="flat", padx=10).pack(side="left", padx=6)
        tk.Button(bar, text="🎤", command=self.voice_input, bg="#46e0ff",
                  fg="#0b1020", relief="flat", padx=8).pack(side="left")

        bar2 = tk.Frame(w, bg=BG)
        bar2.pack(fill="x", padx=8, pady=(0, 8))
        self.speak_var = tk.BooleanVar(value=True)
        tk.Checkbutton(bar2, text="朗读回答", variable=self.speak_var,
                       bg=BG, fg="#9fb3cf", selectcolor="#182033",
                       activebackground=BG, activeforeground="#e8edf7"
                       ).pack(side="left")
        tk.Button(bar2, text="清除", command=self._clear,
                  bg="#182033", fg="#9fb3cf", relief="flat").pack(side="right")

        self._append("我", "双击我随时能开这个窗口。右键有动作菜单。")
        entry.focus_set()

    def _append(self, who, text):
        try:
            if not self.log or not self.log.winfo_exists():
                self.log = None
                return
            self.log.configure(state="normal")
            self.log.insert("end", f"{who}：{text}\n\n")
            self.log.see("end")
            self.log.configure(state="disabled")
        except tk.TclError:
            self.log = None

    def _clear(self):
        try:
            if not self.log or not self.log.winfo_exists():
                self.log = None
                return
            self.log.configure(state="normal")
            self.log.delete("1.0", "end")
            self.log.configure(state="disabled")
        except tk.TclError:
            self.log = None

    def _send_entry(self):
        if not self.entry:
            return
        text = self.entry.get().strip()
        if not text:
            return
        self.entry.delete(0, "end")
        self._append("你", text)
        self._answered = False
        self.root.after(1200, self._maybe_thinking)
        threading.Thread(target=self._ask_and_show, args=(text,), daemon=True).start()

    def _local_only(self, text):
        """本地能答（寒暄/日期/种子常识）→ True；需要联网 → False。"""
        try:
            import re
            import fallback as FB
            import cs_seed as CS
            import dialog as DLG
            t = str(text or "")
            if DLG.classify(t):          # 寒暄/自我/闲聊：本地就有答案
                return True
            try:
                import recipe as RC
                if RC.is_recipe_question(t):   # 菜谱要查真步骤 → 先说要上网
                    return False
            except Exception:
                pass
            try:
                import advice as AD
                if AD.advise(t):         # 情感/人际建议 → 本地
                    return True
            except Exception:
                pass
            try:
                import analogy_bridge as AB
                if AB.infer(t):          # 类比能推出假设 → 本地回答
                    return True
            except Exception:
                pass
            if FB.greeting_reply(t):
                return True
            if re.search(r"今天.*(星期|周|几号|日期)|现在.*(几点|时间)|几点了", t):
                return True
            return bool([o for o in CS.find_in_text(t)
                         if FB._seed_relevant(t, o)])
        except Exception:
            return False

    def _maybe_thinking(self):
        if not self._answered:
            self._append("机器人", "我查一下，稍等…")

    def _can_speak(self):
        try:
            return bool(self.speak_var.get())
        except Exception:
            return False

    def _goal_feedback(self, text):
        gg = getattr(self, "_last_growth", None)
        if gg and time.time() - float(gg.get("created", 0)) < 600:
            try:
                import growth as _GR
                if re.search(r"好|行|可以|来|继续|说说|对", str(text or "")):
                    _GR.finish(gg, True, "用户接了")
                    self._last_growth = None
                elif re.search(r"不用|不要|别说|停|换个|没兴趣", str(text or "")):
                    _GR.finish(gg, False, "用户没接")
                    self._last_growth = None
            except Exception:
                pass
        g = getattr(self, "_last_self_goal", None)
        if not g:
            return
        if time.time() - float(g.get("created", 0)) > 600:
            self._last_self_goal = None
            return
        t = str(text or "")
        try:
            import goalgen as _GG
            if re.search(r"好|行|可以|来|继续|说说|听|试试", t):
                _GG.feedback(g, True)
                self._last_self_goal = None
            elif re.search(r"不用|不要|别说|停|换个|没兴趣", t):
                _GG.feedback(g, False)
                self._last_self_goal = None
        except Exception:
            pass

    def _note_observation(self, text):
        """把「被指出/重复问」记进成长账。"""
        try:
            import growth as _GR
            t = str(text or "").strip()
            if re.search(r"不像人|像机器|没思考|复读|重复|答非所问|不对|太笨|还是不行", t):
                _GR.note_event("complaint", t[:60])
            if t and t == self._heard_last:
                _GR.note_event("repeat", t[:60])
            self._heard_last = t
        except Exception:
            pass

    def _maybe_autonomy(self, text):
        """任务自主层：提醒/周期/计划/盯人/任务列表/取消。返回是否已处理。"""
        try:
            import autonomy as A
        except Exception:
            return False
        t = str(text or "").strip()
        if not t:
            return False
        try:
            import autonomy as _A0
            if (_A0.is_followup_how(t) and _A0.has_active()
                    and not _A0.is_goal(t)):
                _d = _A0.describe_last()
                self._answered = True
                self.root.after(0, lambda: self._append("机器人", _d))
                if self._can_speak():
                    self.say(_d)
                return True
            if re.match(r"^(包含|包括|还有|另外|以及|然后|再加|补充)", t):
                _ap = _A0.append(t)
                if _ap:
                    self._answered = True
                    self.root.after(0, lambda: self._append("机器人", _ap))
                    if self._can_speak():
                        self.say(_ap)
                    return True
            if _A0.is_partial_goal(t):
                return False          # 「包含…」还可能没说完，交给拼接层
        except Exception:
            pass
        if re.search(r"你在想什么|你自己想做什么|你有什么目标|你自己想干", t):
            try:
                import goalgen as _GG
                _g = self._last_self_goal or _GG.invent(time.time(), {
                    "topics": self._recent_topics[-5:],
                    "tasks": A._load(),
                    "idle_min": 30})
            except Exception:
                _g = None
            _r = ("我自己在想：" + _g["text"]) if _g else "暂时没想好；你给我个话头，我接着想。"
            self._answered = True
            self.root.after(0, lambda: self._append("机器人", _r))
            if self._can_speak():
                self.say(_r)
            return True
        if re.search(r"别主动|不要主动|安静点|少说点|别提醒我|闭嘴", t):
            self._proactive_enabled = False
            self._answered = True
            _r = "好，我不主动开口了；你说「可以主动」再恢复。"
            self.root.after(0, lambda: self._append("机器人", _r))
            if self._can_speak():
                self.say(_r)
            return True
        if re.search(r"可以主动|恢复主动|继续提醒|主动一点|多提醒我", t):
            self._proactive_enabled = True
            self._answered = True
            _r = "行，我恢复主动提醒；太吵就说「安静点」。"
            self.root.after(0, lambda: self._append("机器人", _r))
            if self._can_speak():
                self.say(_r)
            return True
        if re.search(r"任务列表|待办|我的任务|有什么任务|任务清单", t):
            reply = A.list_text()
        elif re.search(r"取消(全部|所有|任务)|都取消|清空任务", t):
            reply = A.cancel(None)
        elif re.search(r"取消第\s*([0-9一二两三四五六七八九十]+)\s*个", t):
            m = re.search(r"取消第\s*([0-9一二两三四五六七八九十]+)\s*个", t)
            num = m.group(1)
            if not num.isdigit():
                cn = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
                      "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
                num = str(cn.get(num, 1))
            reply = A.cancel(num)
        else:
            reply, _task = A.add(t)
            if not reply:
                return False
            if _task:
                self._goal_active_until = time.time() + 15.0
        self._answered = True
        self.root.after(0, lambda: self._append("机器人", reply))
        if self._can_speak():
            self.say(reply)
        return True

    def _proactive_tick(self):
        """主动驱动：按时间/使用时长/任务进度/沉默，自己决定要不要开口。"""
        try:
            # 全局冷却：任何主动消息之间至少 20 分钟，避免多源叠加刷屏
            if time.time() - self._last_any < 20 * 60:
                return
            import initiative as I
            import autonomy as A
            msgs = I.tick(time.time(), {
                "enabled": self._proactive_enabled,
                "session_start": self._session_start,
                "last_user": self._last_user,
                "tasks": A._load(),
                "last_proactive": self._last_proactive,
                "recent_proactive": self._recent_proactive,
            })
            if not msgs:
                # 没有照护类提醒时，走陪伴议程：自己起话头/找事做
                try:
                    import companion as _CMP
                    msgs = _CMP.suggest(time.time(), {
                        "enabled": self._proactive_enabled,
                        "last_user": self._last_user,
                        "tasks": A._load(),
                        "recent_proactive": self._recent_proactive,
                    })
                except Exception:
                    msgs = []
            if not msgs:
                # 先看成长账：从自己的缺口里长目标（比随机拼词更实）
                try:
                    import growth as _GR
                    _idle = (time.time() - self._last_user) / 60.0
                    if _idle >= 20 and time.time() - self._last_goal_at > 45 * 60:
                        _gg = self._last_growth or _GR.invent(time.time())
                        if _gg:
                            self._last_growth = _gg
                            self._last_goal_at = time.time()
                            try:
                                A._new("self_goal", _gg["text"][:16],
                                       steps=[_gg["text"]], due=time.time() + 60)
                            except Exception:
                                pass
                            msgs = [("growth",
                                     "我复盘了一下自己：" + _gg["text"] +
                                     "。这是我自己定的，做得不对你直接说。")]
                except Exception:
                    pass
            if not msgs:
                # 没有成长缺口时，才用组合生成找一件事做
                try:
                    import goalgen as _GG
                    _idle = (time.time() - self._last_user) / 60.0
                    if _idle >= 20 and time.time() - self._last_goal_at > 45 * 60:
                        _g = _GG.invent(time.time(), {
                            "topics": self._recent_topics[-5:],
                            "tasks": A._load(),
                            "idle_min": _idle,
                        })
                        if _g:
                            self._last_goal_at = time.time()
                            self._last_self_goal = _g
                            try:
                                A._new("self_goal", _g["text"][:16],
                                       steps=[_g["text"]], due=time.time() + 60)
                            except Exception:
                                pass
                            msgs = [("self_goal",
                                     "我自己琢磨了一件事：" + _g["text"] +
                                     "。不想听就说「不用说这个」。")]
                except Exception:
                    pass
            for drive, msg in msgs[:1]:
                if self._speaking():
                    continue          # 正在说：这轮不抢话，下轮再说
                self._last_proactive[drive] = time.time()
                self._last_any = time.time()
                self._recent_proactive.append(time.time())
                del self._recent_proactive[:-10]
                try:
                    with open(self._proactive_file, "w", encoding="utf-8") as _pf:
                        json.dump({"last": self._last_proactive,
                                   "recent": self._recent_proactive,
                                   "any": self._last_any},
                                  _pf, ensure_ascii=False)
                except OSError:
                    pass
                try:
                    with open(os.path.join(HERE, "_actions.log"), "a",
                              encoding="utf-8") as _f:
                        _f.write(f"{time.strftime('%H:%M:%S')}\t(主动)\t{msg}\n")
                except OSError:
                    pass
                self.root.after(0, lambda m=msg: self._append("机器人", m))
                if self._can_speak():
                    self.say(msg)
        except Exception as _e:
            try:
                with open(os.path.join(HERE, "_pet.log"), "a",
                          encoding="utf-8") as _f:
                    _f.write(f"{time.strftime('%H:%M:%S')} [initiative] "
                             f"{type(_e).__name__}: {_e}\n")
            except OSError:
                pass

    def _autonomy_loop(self):
        """任务心跳：到点自己执行，不等指令。"""
        time.sleep(3.0)
        _last_pro = 0.0
        while not self._stop_auto.is_set():
            try:
                import autonomy as A
                for msg in A.tick():
                    try:
                        with open(os.path.join(HERE, "_actions.log"), "a",
                                  encoding="utf-8") as _f:
                            _f.write(f"{time.strftime('%H:%M:%S')}\t(任务)\t{msg}\n")
                    except OSError:
                        pass
                    self.root.after(0, lambda m=msg: self._append("机器人", m))
                    if self._can_speak() and not self._speaking():
                        self.say(msg)
            except Exception as _e:
                try:
                    with open(os.path.join(HERE, "_pet.log"), "a",
                              encoding="utf-8") as _f:
                        _f.write(f"{time.strftime('%H:%M:%S')} [task] "
                                 f"{type(_e).__name__}: {_e}\n")
                except OSError:
                    pass
            if time.time() - _last_pro >= 20.0:
                _last_pro = time.time()
                self._proactive_tick()
            time.sleep(5.0)

    def _ask_and_show(self, text):
        self._note_observation(text)
        if self._maybe_autonomy(text):
            return
        if not self._local_only(text):
            wait = (f"{self.address}，稍等一下，这个问题需要更多的数据，请等我几秒，"
                    "我先上网查询一下，稍后给你答案。")
            self.root.after(0, lambda: self._append("机器人", wait))
            self.say(wait)
        ans, reason = self.ask(text)
        try:
            import growth as _GR
            if ("结构类比" in (reason or "") or "未覆盖" in (reason or "")
                    or "缺口" in (reason or "")):
                _GR.note_event("gap", text[:60])
        except Exception:
            pass
        if "哪个城市" in (ans or "") or "把城市名带上" in (ans or ""):
            self._pending_weather = {
                "ts": time.time(),
                "prefix": ("明天" if "明天" in text else
                           ("今天" if "今天" in text else "")),
            }
        self._answered = True
        try:
            with open(os.path.join(HERE, "_chat.log"), "a", encoding="utf-8") as _f:
                _f.write(f"{time.strftime('%H:%M:%S')}\t你：{text}\n"
                         f"{time.strftime('%H:%M:%S')}\t机器人：{ans}\n")
        except OSError:
            pass
        _spoken = self._speakable(ans)
        full = f"{self.address}，" + _spoken
        self.root.after(0, lambda: self._append("机器人", full))
        if self._can_speak():
            self.say(full)

    def ask(self, text):
        ensure_server()
        try:
            req = urllib.request.Request(
                API + "/api/chat",
                data=json.dumps({"text": text, "session": self.session,
                                 "speak": False}).encode("utf-8"),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as r:
                d = json.load(r)
            return d.get("answer", ""), d.get("reason", "")
        except Exception as e:
            return f"（后端没连上：{type(e).__name__}）", ""

    def _speakable(self, text):
        """把服务器答案转成口语：剥掉内部格式标志（这些只该看，不该念）。"""
        t = str(text or "")
        keep = []
        for line in t.splitlines():
            ln = line.strip()
            if not ln:
                continue
            if ln.startswith(("【", "🤔", "·", "· ", "-", "*")):
                continue           # 内部证据（推理模式/任务类型/候选……）不出声
            if re.match(r"^(候选\d|证据|提问|第\s*\d+\s*/\s*\d+\s*轮)", ln):
                continue
            keep.append(ln)
        out = "\n".join(keep).strip()
        if not out:
            m = re.search(r"[^。\n]+。", t)
            out = m.group(0) if m else t
        return out

    def say(self, text):
        try:
            if self.spk is None:
                import speech
                self.spk = speech.Speaker(auto_worker=True)
            import re as _re
            t = str(text or "")
            t = _re.sub(r"[^\u4e00-\u9fff0-9，。！？、；：]", "", t)
            # 朗读上限 140 字：优先在完整句号/分号处收，绝不念半句；
            # 再长就只念前两句，详细留在屏幕上（避免十几秒没反应）。
            if len(t) > 140:
                cut = max(t.rfind("。", 0, 140), t.rfind("；", 0, 140),
                          t.rfind("！", 0, 140), t.rfind("？", 0, 140))
                if cut >= 40:
                    t = t[:cut + 1]
                else:
                    cut2 = t.rfind("，", 0, 140)
                    t = t[:cut2 + 1] + "详细看屏幕。" if cut2 >= 40 else t[:140] + "…"
            self._last_said = t
            self._recent_said.append((time.time(), t))
            self._recent_said = self._recent_said[-5:]
            self._quiet_until = time.time() + max(1.0, len(t) / 4.0 + 1.0)
            with self._tts_lock:
                r = self.spk.say(t) if t else {"ok": False, "code": "EMPTY"}
            # 先记账（否则长回答要等十几秒播完才出现在 _actions.log）
            self._log_action("(TTS)", "ok" if r.get("ok") else f"失败:{r.get('code')}")
            # 播放结束后的收尾放到后台线程：say() 不再阻塞 UI，
            # 否则避障的“走-绕-走”会在朗读期间卡住不动。
            self._speech_seq += 1
            seq = self._speech_seq

            def _wait():
                deadline = time.time() + 60
                while self._speaking() and time.time() < deadline:
                    time.sleep(0.1)
                if seq == self._speech_seq:
                    self._quiet_until = time.time() + 0.15
                    self._last_speech_end = time.time()

            threading.Thread(target=_wait, daemon=True).start()
            return r
        except Exception as e:
            self._log_action("(TTS)", f"{type(e).__name__}:{e}")
            return {"ok": False, "code": type(e).__name__}

    def hush(self):
        try:
            if self.spk is not None:
                self.spk.stop()
        except Exception:
            pass

    def voice_input(self):
        def run():
            self.hush()
            try:
                import ear
                text, info = ear.listen(silence_seconds=0.65)
            except Exception as e:
                self.root.after(0, lambda: self._append("机器人", f"麦克风不可用：{e}"))
                return
            if not text:
                self.root.after(0, lambda: self._append("机器人", "没听清，再说一次？"))
                return
            self.root.after(0, lambda: self._show_heard(text))
            self.root.after(0, lambda t=text: self._on_auto(t))
        threading.Thread(target=run, daemon=True).start()

    # ---------------- 自动听（VAD + 唤醒词） ----------------
    def _speaking(self):
        try:
            return bool(self.spk and self.spk.state().get("speaking"))
        except Exception:
            return False

    def _is_echo(self, text):
        """语音识别结果与本机刚朗读的内容高度重合 → 判为回声。

        用 2-gram 重合率，不要求字面完全一致：ASR 会把自己的话听错几个字。
        """
        now = time.time()
        # 只在“刚说完”的窗口内判回声；过一会儿用户复述同一句话不算回声
        if now - getattr(self, "_last_speech_end", 0) > 10:
            return False
        # 可能同时有“等待语”和“正式回答”两段，不能只比对最后一句
        cands = [x for ts, x in getattr(self, "_recent_said", [])
                 if now - ts <= 10]
        last = getattr(self, "_last_said", "") or ""
        if last and last not in cands:
            cands.append(last)
        try:
            import echo_guard
            return any(echo_guard.is_echo(text, c) for c in cands if c)
        except Exception:
            t = str(text or "")
            for c in cands:
                grams = {t[i:i + 2] for i in range(max(1, len(t) - 1))}
                base = {c[i:i + 2] for i in range(max(1, len(c) - 1))}
                if grams and len(grams & base) / len(grams) >= 0.35:
                    return True
            return False

    def _take_pending_city(self, text):
        """上一句刚问过“哪个城市”，这一句是裸城市名 → 接回天气问题。"""
        p = getattr(self, "_pending_weather", None)
        if not p:
            return None
        if time.time() - p.get("ts", 0) > 60:
            self._pending_weather = None
            return None
        t = str(text or "").strip()
        if not re.fullmatch(r"[\u4e00-\u9fff]{2,6}", t):
            return None
        if t in ("好的", "可以", "不对", "没有", "停下", "你好", "谢谢",
                 "再见", "知道", "知道啦"):
            return None
        self._pending_weather = None
        return (p.get("prefix") or "") + t + "天气"

    def _looks_incomplete(self, text):
        """这句话像没说完？唤名/命令/完整问句/寒暄都不算。"""
        t = str(text or "").strip().strip("，,。.！!？? 　")
        if not t:
            return False
        hit, rest = wake_split(t, self.wakes)
        if hit and not rest:
            return False
        if command_of(t):
            return False
        # 假设句前提挂起：「如果／要是…」开头但句中没有问点 → 没问到答案
        # （用去掉唤醒词的文本判，防止「小元如果外面天不好」被当成完整句）
        _t2 = rest if hit else t
        if _SUSPEND_OPEN.match(_t2) and not _ASK_POINT.search(_t2):
            return True
        try:
            import autonomy as _A1
            if _A1.is_partial_goal(_t2):
                return True
        except Exception:
            pass
        # 任务句被停顿切断：「提醒我十分钟后…」「每两小时…」→ 等后半句再建任务
        if (re.search(r"(提醒我|叫我|告诉我|盯着我?|监督我?|计划)\s*$", _t2)
                or (re.search(r"(分钟|分|小时|钟头|点)\s*(后|以后|之后)\s*$", _t2)
                    and re.search(r"提醒|叫|告诉|每", _t2))
                or re.match(r"^每(隔)?\s*[0-9一二两三四五六七八九十]+\s*(分钟|分|小时|钟头)\s*$", _t2)):
            return True
        try:
            import dialog as _D
            _act = _D.classify(t)
            # 泛闲聊不算完整：『我想问一下』会被归到 smalltalk，但它明显没说完
            if _act and _act != "smalltalk":
                return False
        except Exception:
            pass
        if looks_like_question(t):
            return False
        return continues(t)

    def _merge_segments(self, text):
        """把被停顿切断的两段语音拼起来。

        返回：
          None  → 先存着，等下一段（或超时后由下一次空录音触发 flush）
          ""    → 没东西可处理
          str   → 要处理的完整文本（可能是两段拼起来的）
        """
        now = time.time()
        if not text:
            if self._pending_text:
                if now - self._pending_at >= self._merge_window:
                    out = self._pending_text
                    self._pending_text, self._pending_at = "", 0.0
                    return out
                return None          # 还在等下一段
            return ""
        t = str(text).strip()
        if self._pending_text:
            if now - self._pending_at <= self._merge_window + 0.5:
                merged = self._pending_text + t
                self._pending_text, self._pending_at = "", 0.0
                # 拼完还像没说完（换了口气才说到问点）→ 继续等下一段
                if self._looks_incomplete(merged):
                    self._pending_text, self._pending_at = merged, now
                    return None
                return merged
            self._pending_text, self._pending_at = "", 0.0
        if self._looks_incomplete(t):
            self._pending_text, self._pending_at = t, now
            return None
        return t

    def _restart_self(self):
        try:
            self._stop_auto.set()
            self.hush()
        except Exception:
            pass
        try:
            os.execv(sys.executable,
                     [sys.executable, os.path.abspath(__file__)])
        except Exception as e:
            try:
                with open(os.path.join(HERE, "_pet.log"), "a",
                          encoding="utf-8") as _f:
                    _f.write(f"{time.strftime('%H:%M:%S')} [watchdog] "
                             f"restart failed: {e}\n")
            except OSError:
                pass

    def _auto_loop(self):
        time.sleep(1.0)                    # 等窗口起来
        while not self._stop_auto.is_set():
            self._auto_beat = time.time()
            if self._speaking():
                time.sleep(0.3)            # 只在正在朗读时停收；刚说完立刻接
                continue
            try:
                with open(os.path.join(HERE, "_alive"), "w") as _f:
                    _f.write(time.strftime("%H:%M:%S"))
                import ear
                _t0 = time.time()
                text, _info = ear.listen(max_seconds=6.0, silence_seconds=0.65)
                with open(os.path.join(HERE, "_levels.log"), "a",
                          encoding="utf-8") as _f:
                    _f.write(f"{time.strftime('%H:%M:%S')}\tpeak={_info.get('peak')}"
                             f"\tthr={_info.get('threshold')}"
                             f"\tsec={_info.get('seconds')}\theard={text!r}\n")
            except Exception as _e:
                try:
                    with open(os.path.join(HERE, "_pet.log"), "a",
                              encoding="utf-8") as _f:
                        _f.write(f"{time.strftime('%H:%M:%S')} [auto] "
                                 f"{type(_e).__name__}: {_e}\n")
                except OSError:
                    pass
                time.sleep(3.0)
                continue
            # 这段录音与本机朗读时间窗重叠 → 大概率录到了自己的声音，丢弃
            if text and (self._speaking() or
                         self._last_speech_end >= _t0 + 0.1):
                continue
            if text and self._is_echo(text):
                continue
            text = self._merge_segments(text)
            if text is None:
                continue
            if not text:
                self._empty_streak += 1
                if self._empty_streak >= 5 and not self._hinted:
                    self._hinted = True
                    self.root.after(0, lambda: self._append(
                        "机器人", "好像听不到声音。检查：系统设置 → 隐私与安全性 → 麦克风，"
                                  "把运行我的程序（终端 / Python / OpenCode）打开。"))
                continue
            self._empty_streak = 0
            self.root.after(0, lambda t=text: self._show_heard(t))
            self.heard.append((time.strftime("%H:%M:%S"), text))
            self.heard = self.heard[-50:]
            try:
                with open(os.path.join(HERE, "_heard.log"), "a",
                          encoding="utf-8") as fh:
                    fh.write(f"{time.strftime('%H:%M:%S')}\t{text}\n")
            except OSError:
                pass
            # 刚叫完名字（比如「小元」停一下才说事）→ 这段直接当指令，不再要求唤醒词
            if not self._speaking() and time.time() < self._await_cmd_until:
                self._await_cmd_until = 0.0
                self.root.after(0, lambda t=text: self._on_auto(t))
                continue
            hit, rest = wake_split(text, self.wakes)
            cand = rest if hit else text
            q = self._take_pending_city(cand)
            if q:
                self.root.after(0, lambda t=q: self._on_auto(t))
                continue
            if not hit:
                # 目标句进行中（刚说过整日安排）→ 补充句直接接上
                if time.time() < self._goal_active_until:
                    self.root.after(0, lambda t=text: self._on_auto(t))
                    continue
                # 任务/计划类指令不要求唤醒词（语音常把名字吞掉）
                if re.search(r"提醒我|每隔|每\s*[0-9一二两三四五六七八九十]+\s*(分钟|小时)|"
                             r"盯着|监督我|计划|规划|安排|交给你|你来定|出门|出行|"
                             r"卫生|打扫|收拾|家里|家务|"
                             r"任务列表|待办|取消任务", text):
                    self.root.after(0, lambda t=text: self._on_auto(t))
                    continue
                # 没叫名字也要能应答「在干什么 / 你会什么」这类自我问题
                # （ASR 经常把「小元」漏掉，只留后半句）
                try:
                    import dialog as _D
                    _act = _D.classify(text)
                except Exception:
                    _act = None
                if _act:
                    self.root.after(0, lambda t=text: self._on_auto(t))
                    continue
                # 没叫名字但在提问（ASR 常把「小元」吞掉）→ 也回答
                if looks_like_question(text):
                    self.root.after(0, lambda t=text: self._on_auto(t))
                    continue
                # 长句里带障碍报告 / 带步数的动作：不受 14 字限制
                if is_obstacle(text) or (steps_in(text) and command_of(text)):
                    self.root.after(0, lambda t=text: self._on_auto(t))
                    continue
                # 其余动作命令仍只接受短句（≤14 字），防噪声幻觉触发动作
                cmd = command_of(text) if len(text.strip()) <= 14 else None
                if cmd:
                    self.root.after(0, lambda t=text, c=cmd: self._on_command(t, c))
                continue
            if not rest:
                # 只叫了名字：本地答，别把「在」当问题送去检索
                self.root.after(0, self._on_wake_only)
                continue
            self.root.after(0, lambda t=rest: self._on_auto(t))

    STEP_SECONDS = 0.55

    def _clear_motion(self):
        self._plan = []
        self._plan_until = 0.0
        self._walk_until = 0.0

    def _next_phase(self):
        if not self._plan:
            self._plan_until = 0.0
            self.st.set_state("idle")
            self._bubble, self._bubble_until = "绕过来了", time.time() + 2
            return
        state, dur = self._plan.pop(0)
        if state in ("walk_left", "walk_right"):
            self.st.dir = -1 if state == "walk_left" else 1
            self.st.set_state("walk")
        else:
            self.st.set_state(state)
        self._plan_until = time.time() + dur
        self._bubble = {"walk_left": "往左", "walk_right": "往右",
                        "walk_up": "往上", "walk_down": "往下"}.get(state, "走")
        self._bubble_until = self._plan_until

    def _obstacle_response(self, text):
        """障碍处理：能算出“走几步+第几步有障碍”就绕过去继续走。

        没有方向和步数时，才退化成“停下+问要不要绕”。
        """
        self._clear_motion()
        self.st.set_state("idle")
        ctx = self._motion_ctx
        if not ctx or time.time() - ctx.get("ts", 0) > 30:
            ctx = None
        phases, msg = avoid_plan(text, self.STEP_SECONDS, context=ctx)
        # 记住这次障碍位置/方向，下一句「你自己判断」能接上
        m = re.search(r"第([一二两三四五六七八九十\d]+)步", text)
        if m:
            self._motion_ctx["obstacle_at"] = steps_in(m.group(0))
        if self._motion_ctx:
            self._motion_ctx["ts"] = time.time()
        if phases:
            self._plan = list(phases)
            self._log_action(text, "(避障)")
            self._next_phase()
        else:
            self._log_action(text, "(障碍)")
        self._bubble, self._bubble_until = msg, time.time() + 5
        self._append("机器人", msg)
        if self._speak_enabled():
            self.say(msg)

    def _do_command(self, cmd):
        if cmd == "walk_right":
            self.st.dir = 1
            self.st.set_state("walk")
            self._bubble, self._bubble_until = "向右走", time.time() + 3
        elif cmd == "walk_left":
            self.st.dir = -1
            self.st.set_state("walk")
            self._bubble, self._bubble_until = "向左走", time.time() + 3
        elif cmd in ("walk_up", "walk_down"):
            self.st.set_state(cmd)
            self._bubble, self._bubble_until = ("往上走" if cmd == "walk_up"
                                                else "往下走"), time.time() + 3
        elif cmd in ("idle", "reset"):
            self._walk_until = 0.0
            if cmd == "reset":
                self.reset_pos()
            self.st.set_state("idle")
        elif cmd == "quit":
            self.quit()
        elif cmd in ("walk", "wave", "sit", "bow", "dance", "idle",
                     "walk_up", "walk_down"):
            self.st.set_state(cmd)
        return cmd

    def _log_action(self, text, cmd):
        try:
            with open(os.path.join(HERE, "_actions.log"), "a", encoding="utf-8") as fh:
                fh.write(f"{time.strftime('%H:%M:%S')}\t{text}\t{cmd}\n")
        except OSError:
            pass

    def _on_command(self, text, cmd):
        # 句子里带障碍报告时，先停/绕，不执行走路
        if is_obstacle(text):
            self._append("你（语音）", text)
            self._obstacle_response(text)
            return
        self._append("你（语音）", text)
        self._bubble, self._bubble_until = f"{text} → {cmd}", time.time() + 4
        self._log_action(text, cmd)
        self._clear_motion()
        self._do_command(cmd)
        if cmd in ("walk_left", "walk_right", "walk_up", "walk_down"):
            n = steps_in(text)
            self._walk_until = (time.time() + max(0.5, n * 0.55)) if n else 0.0
            self._motion_ctx = {"direction": cmd, "steps": n,
                                "obstacle_at": None, "ts": time.time()}

    def _warm_models(self):
        try:
            import ear
            ear.warm()
        except Exception:
            pass
        try:
            import speech
            speech.prewarm()
        except Exception:
            pass

    def _speak_enabled(self):
        """聊天窗没开时 speak_var 还不存在，用初始开关兜底。"""
        try:
            return bool(self.speak_var.get())
        except Exception:
            return bool(getattr(self, "speak_on", True))

    def _on_wake_only(self):
        self._await_cmd_until = time.time() + 8.0
        """只叫名字（小元/小元小元）→ 一句应答，不查网。"""
        self._answered = True
        try:
            import metacog_loop as _ML
            _w = _ML.express(self.session, "我在。你说。", "叫名字", "通用")[0]
        except Exception:
            _w = "我在。你说。"
        self._bubble, self._bubble_until = _w, time.time() + 4
        if self.chat and tk.Toplevel.winfo_exists(self.chat):
            self._append("机器人", "我在。你说。")
        if self._speak_enabled():
            self.say(_w)

    def _on_auto(self, text):
        self._goal_feedback(text)
        self._append("你（语音）", text)
        if self._maybe_autonomy(text):
            return
        if text.strip("，,。.！!？? ") in ("你好", "您好", "嗨", "在吗", "哈喽"):
            self.st.set_state("wave")
            try:
                import metacog_loop as _ML
                self.say(_ML.express(self.session, "你好！我在。",
                                     "问候", "通用")[0])
            except Exception:
                self.say("你好！我在。")
            return
        # 只有“报告障碍/下令躲开”才停；问“遇到障碍怎么避让”仍走知识层
        if is_obstacle(text) and not looks_like_question(text):
            self._obstacle_response(text)
            return
        cmd = command_of(text)
        if cmd:
            self._log_action(text, cmd)
            self._do_command(cmd)
            return
        if not (self.chat and tk.Toplevel.winfo_exists(self.chat)):
            self.open_chat()
        self._ask_and_show(text)

    def _show_heard(self, text):
        self._last_user = time.time()
        try:
            self._recent_topics.append(str(text or "")[:20])
            del self._recent_topics[:-6]
        except Exception:
            pass
        self._bubble = str(text or "")
        self._bubble_until = time.time() + 6
        if self.chat and tk.Toplevel.winfo_exists(self.chat):
            self._append("🎧 听到", self._bubble)

    def _load_avatar(self):
        p = os.path.join(HERE, "avatar.png")
        if not os.path.exists(p):
            return
        try:
            from PIL import Image, ImageTk
            im = Image.open(p).convert("RGBA")
            im.thumbnail((170, 200), Image.LANCZOS)   # 宽高都塞进窗口
            self.avatar = ImageTk.PhotoImage(im)
            self.avatar_flip = ImageTk.PhotoImage(im.transpose(Image.FLIP_LEFT_RIGHT))
        except Exception:
            self.avatar = None

    def choose_avatar(self):
        from tkinter import filedialog, messagebox
        p = filedialog.askopenfilename(
            title="选择机器人形象", filetypes=[("图片", "*.png *.jpg *.jpeg *.webp")])
        if not p:
            return
        try:
            import avatar as AV
            out, size = AV.prepare(p)
            self._load_avatar()
            self._append("机器人", f"形象已换（{size[0]}x{size[1]}）。")
        except Exception as e:
            messagebox.showerror("换形象失败", f"{type(e).__name__}: {e}")

    def _ask_address(self):
        w = tk.Toplevel(self.root)
        w.title("称呼")
        w.configure(bg=BG)
        w.geometry("320x150+%d+%d" % (self.sw // 2 - 160, self.sh // 2 - 75))
        w.attributes("-topmost", True)
        tk.Label(w, text="我该怎么称呼你？", bg=BG, fg="#e8edf7",
                 font=("PingFang SC", 14)).pack(pady=(18, 10))
        bar = tk.Frame(w, bg=BG)
        bar.pack()
        def pick(name):
            self.set_address(name)
            w.destroy()
        tk.Button(bar, text="爸爸", width=10, command=lambda: pick("爸爸"),
                  bg="#6c63ff", fg="white", relief="flat").pack(side="left", padx=8)
        tk.Button(bar, text="妈妈", width=10, command=lambda: pick("妈妈"),
                  bg="#46e0ff", fg="#0b1020", relief="flat").pack(side="left", padx=8)

    def set_address(self, name):
        self.address = name
        self.cfg["称呼"] = name
        _save_cfg(self.cfg)
        self._append("机器人", f"好，以后叫你{name}。")

    def show_heard(self):
        w = tk.Toplevel(self.root)
        w.title("最近听到的（含未唤醒）")
        w.geometry("380x260")
        w.configure(bg=BG)
        t = tk.Text(w, bg="#0b1020", fg="#e8edf7", font=("Menlo", 12), bd=0)
        t.pack(fill="both", expand=True, padx=8, pady=8)
        rows = self.heard[-30:] or [("-", "（还没听到任何话）")]
        t.insert("end", "\n".join(f"{ts}  {txt}" for ts, txt in rows))
        t.configure(state="disabled")

    def toggle_auto(self):
        self.auto = not self.auto
        if self.auto:
            self._stop_auto.clear()
            threading.Thread(target=self._auto_loop, daemon=True).start()
            self._append("机器人", "自动听已开：先说「小元」再说话。")
        else:
            self._stop_auto.set()
            self._append("机器人", "自动听已关，点 🎤 才收音。")
        return self.auto

    def quit(self):
        try:
            self._stop_auto.set()
            self.hush()
        finally:
            self.root.destroy()


def ensure_server():
    try:
        urllib.request.urlopen(API + "/api/hush", data=b"", timeout=1)
        return True
    except Exception:
        pass
    try:
        subprocess.Popen([sys.executable, os.path.join(ROOT, "server.py"), "8000"],
                         cwd=ROOT, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    except Exception:
        return False
    for _ in range(40):
        time.sleep(0.5)
        try:
            urllib.request.urlopen(API + "/api/hush", data=b"", timeout=1)
            return True
        except Exception:
            continue
    return False


def selftest():
    print("== 桌面机器人 GUI 自检 ==")
    pet = Pet(selftest=True)
    seq = [("walk", 1.0), ("wave", 0.6), ("sit", 0.6), ("bow", 0.6),
           ("dance", 0.6), ("idle", 0.4)]
    ok = True

    def step(i=0):
        nonlocal ok
        if i >= len(seq):
            ok = ok and pet.canvas.find_all()
            print(f"画布元素 {len(pet.canvas.find_all())} 个；状态链完成={ok}")
            pet.root.destroy()
            print("PASS 1/1" if ok else "FAIL")
            return
        st, delay = seq[i]
        pet.st.set_state(st)
        pet.root.update()
        pet.root.after(int(delay * 1000), lambda: step(i + 1))

    pet.root.after(200, step)
    pet.root.mainloop()


def say_mode(text):
    """无麦克风调试：把一句话送进同一条分发逻辑，打印结果。"""
    pet = Pet(selftest=True)
    pet.auto = False

    def go():
        cmd = command_of(text)
        print(f"输入：{text}")
        print(f"称呼：{pet.address}")
        print(f"命令：{cmd}")
        if cmd:
            pet._on_command(text, cmd)
            print(f"状态：{pet.st.state} dir={pet.st.dir}")
        else:
            pet._on_auto(text)
        pet.root.after(2500, lambda: (print(f"最终状态：{pet.st.state}"),
                                      pet.root.destroy()))

    pet.root.after(400, go)
    pet.root.mainloop()


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    elif "--say" in sys.argv:
        i = sys.argv.index("--say")
        say_mode(sys.argv[i + 1] if len(sys.argv) > i + 1 else "你好")
    else:
        Pet().root.mainloop()
