# -*- coding: utf-8 -*-
"""loop.py —— 实时控制回路（P0）：状态机 + 定频 + 看门狗 + 截止时间 + 安全闸。

状态机（固定，不许跳步）：
    IDLE ──submit──▶ READY ──tick──▶ EXEC ──ok──▶ IDLE
      │                 │              └─fail─▶ HOLD
      └────stop/急停────▶ ESTOP（需人工 reset）      └─安全否决─▶ FAULT

纪律：
  · 一个 tick 只下发一条技能（不做批处理，避免单帧超时）；
  · 相邻 tick 间隔超过 watchdog → 直接 ESTOP（控制进程已不可信）；
  · 单条指令耗时超过 max_latency → 锁存 OVER_LATENCY（实时性也是安全）；
  · 所有下发前过 SafetyGate（锁存式），执行后写遥测；
  · 复位必须人工 `reset(human=True)`。
"""
from __future__ import annotations

import os
import sys
import time
from typing import Any, Callable

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import ops
import safety
import telemetry


class ControlLoop:
    def __init__(self, adapter: Any, gate: "safety.SafetyGate | None" = None,
                 hz: int = 50, watchdog: float = 0.5,
                 clock: Callable[[], float] = time.monotonic,
                 sleeper: Callable[[float], None] = time.sleep):
        self.adapter = adapter
        self.gate = gate or safety.SafetyGate()
        self.period = 1.0 / float(hz)
        self.watchdog = float(watchdog)
        self.clock = clock
        self.sleeper = sleeper
        self.state = "IDLE"
        self.queue: list[dict[str, Any]] = []
        self.last_tick: float | None = None
        self.ticks = 0
        self.history: list[dict[str, Any]] = []

    # ---- 指令入队 ----
    def submit(self, skill: str, params: dict[str, Any] | None = None,
               speed: float = 0.0, force: float = 0.0,
               step: float | None = None) -> bool:
        if self.state in ("ESTOP", "FAULT"):
            return False
        self.queue.append({"skill": skill, "params": dict(params or {}),
                           "speed": speed, "force": force, "step": step,
                           "ts": self.clock()})
        if self.state == "IDLE":
            self.state = "READY"
        return True

    # ---- 一个控制周期 ----
    def tick(self) -> dict[str, Any]:
        now = self.clock()
        self.ticks += 1

        if ops.stopped():
            self.state = "ESTOP"
            return self._done({"ok": False, "code": "ESTOP", "reason": "急停中"})

        if self.last_tick is not None and (now - self.last_tick) > self.watchdog:
            ops.engage(f"看门狗：{now - self.last_tick:.2f}s 无心跳", by="loop")
            self.state = "ESTOP"
            return self._done({"ok": False, "code": "WATCHDOG", "reason": "看门狗超时"})
        self.last_tick = now
        ops.beat("loop")

        if self.gate.latched:
            self.state = "FAULT"
            return self._done({"ok": False, "code": self.gate.latched,
                               "reason": "安全闸已锁存，需人工复位"})

        if not self.queue:
            self.state = "READY" if self.state != "ESTOP" else self.state
            return self._done({"ok": True, "code": None, "reason": "空闲"})

        item = self.queue[0]
        v = self.gate.check(item, self._state_safe())
        if not v["ok"]:
            self.queue.pop(0)
            self.state = "FAULT"
            telemetry.record("loop", item["skill"], False, code=v["code"],
                             steps=0)
            return self._done(v)

        t0 = self.clock()
        self.state = "EXEC"
        try:
            res = self.adapter.execute(item["skill"], item["params"])
        except Exception as e:
            res = {"ok": False, "code": "NO_STATE", "error": str(e)}
        dt = self.clock() - t0
        self.queue.pop(0)

        max_lat = float(self.gate.limits.get("max_latency", 0.5))
        if dt > max_lat:
            self.gate.latched = "OVER_LATENCY"
            self.state = "FAULT"
            telemetry.record("loop", item["skill"], False, code="OVER_LATENCY")
            return self._done({"ok": False, "code": "OVER_LATENCY",
                               "reason": f"指令耗时 {dt:.2f}s > {max_lat}s"})

        self.state = "IDLE" if res.get("ok") else "HOLD"
        telemetry.record("loop", item["skill"], bool(res.get("ok")),
                         code=res.get("code"), steps=int(res.get("steps") or 0))
        out = dict(res)
        out["latency"] = round(dt, 4)
        return self._done(out)

    def _state_safe(self) -> dict[str, Any]:
        try:
            return self.adapter.state()
        except Exception:
            return {}

    def _done(self, out: dict[str, Any]) -> dict[str, Any]:
        out["state"] = self.state
        self.history.append(out)
        return out

    # ---- 停机 / 复位 ----
    def stop(self, reason: str = "") -> dict[str, Any]:
        self.state = "ESTOP"
        try:
            self.adapter.stop(reason)
        finally:
            return {"ok": True, "state": self.state, "reason": reason}

    def reset(self, human: bool = False) -> bool:
        if not self.gate.reset(human=human):
            return False
        self.state = "IDLE"
        self.last_tick = None
        return True

    # ---- 连续运行（真机用；测试用 tick 即可）----
    def run(self, seconds: float = 1.0) -> None:
        end = self.clock() + float(seconds)
        while self.clock() < end and self.state != "ESTOP":
            self.tick()
            self.sleeper(self.period)


if __name__ == "__main__":
    print("== 实时回路：定频/看门狗/截止时间/安全闸/人工复位 ==")
    import tempfile
    import adapter as AD

    class FakeClock:
        def __init__(self): self.t = 100.0
        def __call__(self): return self.t
        def advance(self, d): self.t += d
        def sleep(self, _d): pass

    old = (ops.ESTOP, ops.HEARTBEAT)
    fd, te = tempfile.mkstemp(); os.close(fd); os.remove(te)
    fd, th = tempfile.mkstemp(); os.close(fd); os.remove(th)
    fd, tl = tempfile.mkstemp(); os.close(fd); os.remove(tl)
    ops.ESTOP, ops.HEARTBEAT = te, th
    old_log = telemetry.LOG
    telemetry.LOG = tl
    ok = []
    try:
        clk = FakeClock()
        loop = ControlLoop(AD.make("sim"), clock=clk, sleeper=clk.sleep,
                           watchdog=0.5, hz=50)
        loop.submit("navigate", {"goal": (1, 0)}, speed=0.3)
        r = loop.tick()
        ok.append(r.get("ok") and r["state"] == "IDLE")
        print(f"① 正常下发 → ok={r.get('ok')}，状态 {r['state']}，耗时 {r.get('latency')}s")

        loop.submit("navigate", {"goal": (0, 1)}, speed=9)
        r = loop.tick()
        ok.append((not r.get("ok")) and r["code"] == "OVER_SPEED" and r["state"] == "FAULT")
        print(f"② 超速 → {r['code']}，状态 {r['state']}（锁存）")

        ok.append(loop.reset() is False)
        ok.append(loop.reset(human=True) is True and loop.state == "IDLE")
        print("③ 复位 → 程序自复位无效 / 人工复位成功")

        loop.tick()               # 先建立一次心跳
        clk.advance(1.0)          # 超过 watchdog，且中间没 tick
        r = loop.tick()
        ok.append(r["code"] == "WATCHDOG" and loop.state == "ESTOP")
        print(f"④ 看门狗超时 → {r['code']}，状态 {loop.state}")

        loop.reset(human=True)

        class SlowAdapter:
            def __init__(self, c): self.c = c
            def state(self): return {}
            def execute(self, skill, params):
                self.c.advance(2.0)
                return {"ok": True}
            def stop(self, reason=""): return {}

        slow = ControlLoop(SlowAdapter(clk), clock=clk, sleeper=clk.sleep)
        slow.submit("navigate", {"goal": (1, 1)})
        r = slow.tick()
        ok.append(r["code"] == "OVER_LATENCY" and slow.state == "FAULT")
        print(f"⑤ 单条指令超时 → {r['code']}（实时性也是安全）")

        slow.reset(human=True)
        ops.engage("测试急停")
        r = slow.tick()
        ok.append(r["code"] == "ESTOP")
        print(f"⑥ 急停 → {r['code']}（最高优先级）")
    finally:
        ops.release()
        ops.ESTOP, ops.HEARTBEAT = old
        telemetry.LOG = old_log
        for p in (te, th, tl):
            if os.path.exists(p):
                os.remove(p)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
