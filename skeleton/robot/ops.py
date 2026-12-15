# -*- coding: utf-8 -*-
"""ops.py —— 运维（P2）：急停标志、心跳、健康读数。

纪律：
  · 急停是**文件标志**（`robot/ESTOP`）——任何进程/看门狗/人都能写，
    不需要经过认知层；置上后所有动作在 confirm / 执行入口被拒；
  · 心跳是文件（`robot/heartbeat.json`），超时就说明控制进程不在了；
  · 只读健康读数，不自动解除急停（解除必须由人显式 release）。

这是 P2 的最小可用版：没有网络/容器编排，但边界清楚，后面可以换成
systemd/容器探针而不改上层。
"""
from __future__ import annotations

import json
import os
import time
from typing import Any

_HERE = os.path.dirname(os.path.abspath(__file__))
ESTOP = os.path.join(_HERE, "ESTOP")
HEARTBEAT = os.path.join(_HERE, "heartbeat.json")


def engage(reason: str = "", by: str = "human") -> dict[str, Any]:
    row = {"reason": reason or "未注明", "by": by, "ts": time.time()}
    with open(ESTOP, "w", encoding="utf-8") as fh:
        json.dump(row, fh, ensure_ascii=False)
    return row


def release() -> bool:
    if os.path.exists(ESTOP):
        os.remove(ESTOP)
        return True
    return False


def stopped() -> bool:
    return os.path.exists(ESTOP)


def state() -> dict[str, Any]:
    if not os.path.exists(ESTOP):
        return {"stopped": False}
    try:
        with open(ESTOP, encoding="utf-8") as fh:
            row = json.load(fh)
    except Exception:
        row = {"reason": "标志存在但读不出内容"}
    row["stopped"] = True
    return row


def beat(kind: str = "loop") -> dict[str, Any]:
    row = {"ts": time.time(), "kind": kind}
    with open(HEARTBEAT, "w", encoding="utf-8") as fh:
        json.dump(row, fh)
    return row


def health(max_age: float = 2.0) -> dict[str, Any]:
    age = None
    if os.path.exists(HEARTBEAT):
        try:
            with open(HEARTBEAT, encoding="utf-8") as fh:
                age = time.time() - float(json.load(fh).get("ts", 0))
        except Exception:
            age = None
    return {
        "stopped": stopped(),
        "heartbeat_age": age,
        "heartbeat_ok": (age is not None and age <= max_age),
        "ok": (not stopped()) and (age is not None and age <= max_age),
    }


if __name__ == "__main__":
    print("== 运维：急停标志 + 心跳健康 ==")
    import tempfile
    old = (ESTOP, HEARTBEAT)
    fd, tmp_e = tempfile.mkstemp(); os.close(fd); os.remove(tmp_e)
    fd, tmp_h = tempfile.mkstemp(); os.close(fd); os.remove(tmp_h)
    ok = []
    try:
        globals()["ESTOP"] = tmp_e
        globals()["HEARTBEAT"] = tmp_h
        ok.append(not stopped() and not health()["heartbeat_ok"])
        print("① 无急停、无心跳 → health.ok=False（进程不在了）")

        engage("碰撞风险", by="watchdog")
        ok.append(stopped() and state()["by"] == "watchdog")
        print(f"② 置急停 → {state()['reason']}")

        beat()
        h = health()
        ok.append(h["heartbeat_ok"] and not h["ok"])
        print(f"③ 有心跳但急停中 → ok={h['ok']}（不自动解除）")

        release()
        ok.append(not stopped() and health()["ok"])
        print("④ 人工解除后 → ok=True")
    finally:
        globals()["ESTOP"], globals()["HEARTBEAT"] = old
        for p in (tmp_e, tmp_h):
            if os.path.exists(p):
                os.remove(p)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
