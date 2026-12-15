# -*- coding: utf-8 -*-
"""affect_wire.py —— 用户情感推断接进人形交互。

判据：
  ① 无信号 → 不可判，交给默认交互，不猜；
  ② 多路一致正向 → 愉快，交互正常；
  ③ 紧张 → 放慢 + 拉远 + 盯安全（SLOW）；
  ④ 附近有障碍 → 安全优先 STOP，忽略情绪适配；
  ⑤ 结果永远带 inference 标记；
  ⑥ 基线只存聚合（n / v_sum / a_sum / last），不存影像音频；
  ⑦ 不同用户的基线互不串。
"""
import os
import sys
import tempfile
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "robot"))

import humanoid as H
import affect as A


HAPPY = {"face": {"mouth_curve": Fraction(8, 10), "brow_down": 0,
                  "eye_open": Fraction(7, 10), "frames": 6},
         "voice": {"energy": Fraction(6, 10), "pitch_var": Fraction(2, 10),
                   "rate": Fraction(1), "frames": 6},
         "interaction": {"corrections": 0, "repeats": 0, "turns": 8,
                         "latency_s": Fraction(1)}}

TENSE = {"face": {"mouth_curve": Fraction(-6, 10), "brow_down": Fraction(7, 10),
                  "eye_open": Fraction(9, 10), "frames": 8},
         "voice": {"energy": Fraction(9, 10), "pitch_var": Fraction(7, 10),
                   "rate": Fraction(18, 10), "frames": 8},
         "interaction": {"corrections": 2, "repeats": 1, "turns": 6,
                         "latency_s": Fraction(2)}}


def main():
    ok = []
    tmp = tempfile.mkdtemp()
    old = os.environ.get("AFFECT_BOOK")
    os.environ["AFFECT_BOOK"] = os.path.join(tmp, "ab.json")
    try:
        h = H.HumanoidAdapter()

        # ① 无信号
        r = h.perceive_user({}, user_id="u1")
        ok.append(r["state"]["label"] == "不可判" and r["adapt"]["pace"] == "normal")
        print(f"① 无信号 → {r['state']['label']}，交互 pace={r['adapt']['pace']}")

        # ② 愉快
        r = h.perceive_user(HAPPY, user_id="u1")
        ok.append(r["state"]["label"] == "愉快"
                  and r["safety"]["action"] == "NORMAL")
        print(f"② 正向 → {r['state']['label']}，安全 {r['safety']['action']}")

        # ③ 紧张
        r = h.perceive_user(TENSE, user_id="u1")
        ok.append(r["state"]["label"] in ("紧张", "不满")
                  and r["adapt"]["pace"] == "slow"
                  and r["safety"]["action"] == "SLOW")
        print(f"③ 紧张 → {r['state']['label']}，pace={r['adapt']['pace']}，"
              f"安全 {r['safety']['action']}")

        # ④ 安全优先
        sig = dict(TENSE)
        sig["obstacle_near"] = True
        r = h.perceive_user(sig, user_id="u1")
        ok.append(r["safety"]["action"] == "STOP")
        print(f"④ 附近障碍 → {r['safety']['action']}（忽略情绪适配）")

        # ⑤ 推断标记
        ok.append(r["inference"] is True and r["state"]["inference"] is True)
        print(f"⑤ 标记 → inference={r['inference']}")

        # ⑥ 基线只存聚合
        b = A.baseline("u1")
        ok.append(b is not None and set(b) <= {"n", "v_sum", "a_sum", "last"})
        print(f"⑥ 基线字段 → {sorted(b)}")

        # ⑦ 用户隔离
        ok.append(A.baseline("u2") is None)
        print(f"⑦ 用户隔离 → u2 基线={A.baseline('u2')}")
    finally:
        if old is None:
            os.environ.pop("AFFECT_BOOK", None)
        else:
            os.environ["AFFECT_BOOK"] = old
        for f in os.listdir(tmp):
            os.remove(os.path.join(tmp, f))
        os.rmdir(tmp)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    main()
