# -*- coding: utf-8 -*-
"""behavior_wire.py —— 拟人态行为公理接进人形适配器（不是只躺在模块里）。

判据：
  ① `posture` 技能走四道闸：软限 / 自碰撞 / 重心 / HIC；
  ② 低重心余量 → 拒绝执行，回安全站姿；
  ③ 单腿蹲 HIC 不足 → 拒绝（POSTURE_REJECTED）；
  ④ 单腿蹲 HIC 足够 → 允许，且返回的姿态里肘/膝不锁死；
  ⑤ `pick` 走抓取协同：低目标 → 下蹲；中目标 → 弯腰；高目标 → 站姿；
  ⑥ `pick` 的 HIC 不足 → LOW_HIC，不硬抓；
  ⑦ 跌倒状态 → 姿态一律拒绝。
"""
import os
import sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "robot"))

import humanoid as H
import behavior as BH


def main():
    ok = []
    a = H.HumanoidAdapter()

    # ① 正常弯腰：允许
    r = a.execute("posture", {"posture": "BEND", "com_margin": Fraction(1, 2)})
    ok.append(r.get("ok"))
    print(f"① 弯腰（余量 1/2）→ {r.get('ok')}")

    # ② 重心余量过低 → 拒绝
    r = a.execute("posture", {"posture": "BEND", "com_margin": Fraction(1, 20)})
    ok.append((not r.get("ok")) and r.get("code") == "POSTURE_REJECTED")
    print(f"② 余量 1/20 → 拒绝={not r.get('ok')}：{r.get('reason', '')[:30]}")

    # ③ 单腿蹲 HIC 不足 → 拒绝
    r = a.execute("posture", {"posture": "SINGLE_LEG_CROUCH",
                              "com_margin": Fraction(1, 2), "hic": Fraction(1, 2)})
    ok.append((not r.get("ok")) and "HIC" in (r.get("reason") or ""))
    print(f"③ 单腿蹲 HIC 1/2 → {r.get('code')}")

    # ④ 单腿蹲 HIC 足够 → 允许且不锁死
    r = a.execute("posture", {"posture": "SINGLE_LEG_CROUCH",
                              "com_margin": Fraction(1, 2), "hic": Fraction(9, 10)})
    pose = r.get("pose") or {}
    ok.append(r.get("ok") and Fraction(pose.get("elbow_bend", "0")) >= BH.SOFT_MARGIN
              and Fraction(pose.get("knee_bend", "0")) >= BH.SOFT_MARGIN)
    print(f"④ 单腿蹲 HIC 9/10 → 允许={r.get('ok')}，膝 {pose.get('knee_bend')}°")

    # ⑤ 抓取按高度选姿态
    low = a.execute("pick", {"object": "杯子", "height": Fraction(3, 10),
                             "hic": Fraction(9, 10)})
    mid = a.execute("pick", {"object": "书", "height": Fraction(6, 10),
                             "hic": Fraction(9, 10)})
    high = a.execute("pick", {"object": "灯", "height": Fraction(9, 10),
                              "hic": Fraction(9, 10)})
    ok.append(low.get("stance") == "CROUCH" and mid.get("stance") == "BEND"
              and high.get("stance") == "STAND")
    print(f"⑤ 抓取姿态 → 低 {low.get('stance')} / 中 {mid.get('stance')} / 高 {high.get('stance')}")

    # ⑥ HIC 不足 → 不硬抓
    r = a.execute("pick", {"object": "杯子", "hic": Fraction(1, 5)})
    ok.append((not r.get("ok")) and r.get("code") == "LOW_HIC")
    print(f"⑥ 抓取 HIC 1/5 → {r.get('code')}")

    # ⑦ 跌倒 → 拒绝姿态
    fallen = H.HumanoidAdapter(wbc=H.SimWbc(fall_at=0))
    fallen.wbc.step((0, 0))          # 第 0 步即跌倒 → mode=fallen
    st = fallen.wbc.state()
    r = fallen.execute("posture", {"posture": "CROUCH", "com_margin": Fraction(1, 2),
                                   "hic": Fraction(9, 10)})
    ok.append(st.get("mode") == "fallen" and not r.get("ok"))
    print(f"⑦ 跌倒态 {st.get('mode')} → 姿态拒绝={not r.get('ok')}")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    main()
