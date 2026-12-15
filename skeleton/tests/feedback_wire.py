# -*- coding: utf-8 -*-
"""feedback_wire.py —— 动作反馈接进人形适配器。

判据：
  ① `react` 抓取堵转 → HOLD（保持角度）；
  ② `react` 碰撞 → RETRACT，速度不超过回缩上限；
  ③ `react` IMU 超阈值 → 停全部动作 + 调 brace 稳住机身；
  ④ `react` 视觉跟踪 → 单步不超过 2°；
  ⑤ 抓取前查经验库：撞过的障碍 → 返回规避提示 + 半速；
  ⑥ E-STOP 期间不执行任何反馈动作；
  ⑦ 未知事件类型 → NO_STATE，不瞎动。
"""
import os
import sys
import tempfile
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "robot"))

import humanoid as H
import feedback as FB
import ops


def main():
    ok = []
    ops.release()          # 测试夹具：清掉上一次中断残留的急停标志
    tmp = tempfile.mkdtemp()
    old = os.environ.get("FEEDBACK_BOOK")
    os.environ["FEEDBACK_BOOK"] = os.path.join(tmp, "fb.json")
    try:
        a = H.HumanoidAdapter()

        # ① 抓取堵转 → HOLD
        r = a.execute("react", {"type": "stall", "joint": "gripper",
                                "direction": "close", "context": "grasp",
                                "grasp_hic": Fraction(4, 5), "object": "杯子"})
        ok.append(r.get("action") == "HOLD")
        print(f"① 抓取堵转 → {r.get('action')}")

        # ② 碰撞 → 缓退
        r = a.execute("react", {"type": "stall", "joint": "elbow",
                                "direction": "extend", "context": "collision",
                                "obstacle": "柜门"})
        ok.append(r.get("action") == "RETRACT"
                  and Fraction(r.get("speed")) <= FB.RETRACT_SPEED)
        print(f"② 碰撞 → {r.get('action')}，速度 {r.get('speed')}")

        # ③ IMU 超阈值 → 停 + brace
        r = a.execute("react", {"type": "imu", "offset": Fraction(1, 4)})
        ok.append(r.get("stop_all") and a.wbc.state().get("mode") == "brace")
        print(f"③ IMU → {r.get('action')}，WBC 模式 {a.wbc.state().get('mode')}")

        # ④ 视觉跟踪单步上限
        r = a.execute("react", {"type": "vision", "delta": (Fraction(30), 0)})
        ok.append(r.get("action") == "TRACK"
                  and all(abs(Fraction(x)) <= FB.VISION_STEP for x in r.get("head")))
        print(f"④ 视觉 → 本周期 {r.get('head')}")

        # ⑤ 抓取前规避（经验库里已有「柜门」）
        r = a.execute("pick", {"object": "杯子", "height": Fraction(3, 10),
                               "hic": Fraction(9, 10)})
        ok.append(r.get("ok") and r.get("avoid") and r.get("speed_factor") == "1/2")
        print(f"⑤ 抓取预检 → 规避={bool(r.get('avoid'))}，速度 {r.get('speed_factor')}")

        # ⑥ E-STOP 期间不执行
        ops.engage("test", by="feedback_wire")
        try:
            r = a.execute("react", {"type": "stall", "joint": "gripper",
                                    "direction": "close", "context": "grasp"})
            ok.append((not r.get("ok")) and r.get("code") == "ESTOP")
            print(f"⑥ E-STOP → {r.get('code')}")
        finally:
            ops.release()

        # ⑦ 未知事件
        r = a.execute("react", {"type": "wat"})
        ok.append((not r.get("ok")) and r.get("code") == "NO_STATE")
        print(f"⑦ 未知事件 → {r.get('code')}")
    finally:
        if old is None:
            os.environ.pop("FEEDBACK_BOOK", None)
        else:
            os.environ["FEEDBACK_BOOK"] = old
        for f in os.listdir(tmp):
            os.remove(os.path.join(tmp, f))
        os.rmdir(tmp)
        try:
            ops.release()
        except Exception:
            pass

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    main()
