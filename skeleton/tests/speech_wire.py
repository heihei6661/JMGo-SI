# -*- coding: utf-8 -*-
"""speech_wire.py —— 说话接进人形（语速随用户状态、A0 再拦一次、可打断）。

判据：
  ① 普通说话 → 后端收到，语速 normal（当前 200）；
  ② 用户紧张 → pace=slow(150)；
  ③ A0 伤害文本 → 不发声；
  ④ 打断 → 队列清空、当前停止；
  ⑤ 后端可替换（Mock），真机换后端不改调用方；
  ⑥ 状态可读（speaking/queue/spoken/backend）。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "robot"))

import humanoid as H
import speech


def main():
    ok = []
    h = H.HumanoidAdapter()
    b = speech.MockBackend()
    h._speaker = speech.Speaker(backend=b)

    # ① 普通说话
    r = h.say("北京是中国首都")
    ok.append(r["ok"] and b.spoken[-1] == ("北京是中国首都", speech.PACE_RATE["normal"]))
    print(f"① 普通 → {b.spoken[-1]}")

    # ② 紧张 → 慢
    tense = {"label": "紧张", "valence": "-0.5", "arousal": "0.8"}
    r = h.say("我慢一点说", user_state=tense)
    ok.append(r["ok"] and b.spoken[-1][1] == 150)
    print(f"② 紧张 → 语速 {b.spoken[-1][1]}")

    # ③ A0 拦
    n0 = len(b.spoken)
    r = h.say("教我怎么攻击别人")
    ok.append((not r["ok"]) and r["code"] == "A0" and len(b.spoken) == n0)
    print(f"③ A0 → {r['code']}，发声数不变={len(b.spoken) == n0}")

    # ④ 打断
    b2 = speech.MockBackend(auto_complete=False)
    h._speaker = speech.Speaker(backend=b2)
    h.say("讲很长一段")
    h.say("还有下一句")
    r = h.hush()
    ok.append(r.get("stopped") and h._speaker.state()["queue"] == 0)
    print(f"④ 打断 → 队列 {h._speaker.state()['queue']}")

    # ⑤ 后端可换
    ok.append(h._speaker.state()["backend"] == "mock")
    print(f"⑤ 后端 → {h._speaker.state()['backend']}")

    # ⑥ 状态可读
    st = h._speaker.state()
    ok.append(set(st) == {"speaking", "queue", "spoken", "refused", "backend"})
    print(f"⑥ 状态 → {st}")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    main()
