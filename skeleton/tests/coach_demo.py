# -*- coding: utf-8 -*-
"""
coach_demo.py —— 三件套合成一圈：掌握度 → 追问 → 干预率。

场景：用户想学「过拟合」。
  ① 掌握度：先探表层（没测过，不预设他会）；
  ② 表层过了 → 深度 1，下一步是「追问为什么」（不是继续灌知识）；
  ③ 用户答得含糊 → 六维追问从「澄清」起，一次一问；
  ④ 用户纠正/重问 → HIC 记一笔，给出可读的干预率（空窗不可判）。

三件套各管一段，不互相污染：mastery 记探针、socratic 记会话、hic 记账。
"""
import os
import sys
import tempfile
from fractions import Fraction

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, os.path.join(_ROOT, "think"))
sys.path.insert(0, os.path.join(_ROOT, "logic"))

import mastery
import socratic
import hic
import feedback_store


def main():
    fd, tmp_m = tempfile.mkstemp(suffix=".json"); os.close(fd); os.remove(tmp_m)
    fd, tmp_fb = tempfile.mkstemp(suffix=".json"); os.close(fd); os.remove(tmp_fb)
    fd, tmp_ev = tempfile.mkstemp(suffix=".jsonl"); os.close(fd); os.remove(tmp_ev)
    old = (mastery.BOOK, feedback_store.BOOK, hic.EVENTS)
    ok = []
    try:
        mastery.BOOK = tmp_m
        feedback_store.BOOK = tmp_fb
        hic.EVENTS = tmp_ev

        c = "过拟合"
        a = mastery.assess(c)
        ok.append(a["depth"] == 0 and a["unmeasured"] == ["表层", "语义", "直觉"])
        print(f"① 掌握度：没测过 → 深度 {a['depth']}（{a['level']}）｜下一步：{a['next'][:26]}…")

        mastery.record(c, "表层", True)
        a = mastery.assess(c)
        ok.append(a["depth"] == 1 and "语义探针" in a["next"])
        print(f"② 表层过 → 深度 {a['depth']}（{a['level']}）｜下一步：{a['next'][:26]}…")

        st = socratic.start({"type": "defer", "concept": c})
        q = socratic.ask(st)
        ok.append(q["dim"] == "澄清")
        print(f"③ 追问：{socratic.render(q).splitlines()[0]}｜{q['question'][:24]}…")

        r = socratic.answer(st, "不太清楚，反正就是把答案背下来了")
        ok.append(r["dim"] == "澄清" and r["attempt"] == 2)
        print(f"④ 答得含糊 → 不换话题，同维追一次（第 {r['attempt']} 次）")

        # 用户纠错 + 重问 → HIC
        NOW = 1_800_000_000
        feedback_store.record("correct", "什么是过拟合", "答案", "是模型记住噪声")
        book = feedback_store._load()
        for row in book["correct"]:
            row["ts"] = NOW - 30
        for i in range(3):
            book["approve"].append({"q": f"q{i}", "a": "a", "ts": NOW - 30})
        feedback_store._save(book)
        hic.record("repeat", "什么是过拟合", NOW - 30)
        s = hic.summary(7, NOW)
        ok.append(s["rate"] == Fraction(3, 5) and hic.pct(s["rate"]) == "60.0%")
        print(f"⑤ HIC：纠错×2 + 重问×1 / 5 次交互 = {hic.pct(s['rate'])}"
              f"（{s['judge']}）")
    finally:
        mastery.BOOK, feedback_store.BOOK, hic.EVENTS = old
        for p in (tmp_m, tmp_fb, tmp_ev):
            if os.path.exists(p):
                os.remove(p)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
    print("闭环：掌握度定「该问多深」→ 追问定「问哪一个」→ HIC 定「有没有变好」")


if __name__ == "__main__":
    main()
