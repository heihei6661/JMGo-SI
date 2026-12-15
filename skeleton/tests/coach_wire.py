# -*- coding: utf-8 -*-
"""
coach_wire.py —— 教练旁路接线自测（不开服务，直接打 server 会调的那三个点）。

覆盖：
  ① 缺口 → 原答案末尾挂一个追问；
  ② 回答追问 → 推进 / 完成 → 合并原问题重答；
  ③ 换话题（寒暄）→ 放弃追问，不硬接；
  ④ 复问 → 不重复原答，改掌握度探针，并自动记 HIC；
  ⑤ 追问维度完成 → 回写三层掌握度；
  ⑥ 「直接解释」→ 跳过追问。
"""
import os
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, os.path.join(_ROOT, "think"))
sys.path.insert(0, os.path.join(_ROOT, "logic"))

import coach
import mastery
import hic
import feedback_store

GAP_REASON = "【兜底判定】缺口（把握：未知）"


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
        coach.clear()

        # ① 缺口 → 追问
        line, reason = coach.after(
            "s1", "苹果为什么会变黑", "缺城市槽位：你要问哪个城市的苹果？",
            GAP_REASON, {"entities": ["苹果"]})
        ok.append("教练追问" in reason and "澄清" in line and coach.pending_of("s1"))
        print(f"① 缺口 → 挂起追问（{coach.pending_of('s1')['dim']}）")

        # ② 含糊回答 → 同维再问（server 直接回这一问）
        r = coach.before("s1", "就是那个")
        ok.append(r and r[0] == "ask" and r[1]["dim"] == "澄清")
        print(f"② 含糊回答 → 再问一次（{r[1]['dim']} · 第 {r[1]['attempt']} 次）")

        # ③ 给出理由 → 推进；澄清维度完成 → 回写表层
        r = coach.before("s1", "因为切开后接触空气氧化了")
        layer = mastery.assess("苹果")["layers"]["表层"]
        ok.append(r and r[0] == "ask" and r[1]["dim"] == "假设" and layer["pass"] == 1)
        print(f"③ 给出理由 → 推进到 {r[1]['dim']}，表层探针 +1")

        # ④ 走完链 → 合并原问题重答
        coach.before("s1", "因为我见过切开后变黑")
        r = coach.before("s1", "例如苹果切开十分钟就变黑")
        ok.append(r and r[0] == "merge" and "苹果为什么会变黑" in r[1])
        print(f"④ 追问结束 → 合并重答：{r[1]}")

        # ⑤ 换话题 → 放弃追问
        coach.after("s2", "水为什么沸腾", "资料不足。", GAP_REASON, {"entities": ["水"]})
        r = coach.before("s2", "你好")
        ok.append(r is None and coach.pending_of("s2") is None)
        print("⑤ 寒暄 → 放弃追问，不硬接")

        # ⑥ 复问 → 探针 + HIC repeat
        first = coach.note_question("s3", "什么是过拟合")
        again = coach.note_question("s3", "什么是过拟合？")
        line, reason = coach.after("s3", "什么是过拟合", "过拟合是……",
                                   "【兜底判定】推演（把握：中）",
                                   {"entities": ["过拟合"]}, repeat=again)
        s = hic.summary(7)
        ok.append((not first) and again and "问过一次" in line
                  and s["by_type"].get("repeat") == 1)
        print(f"⑥ 复问 → 改探针，HIC 记 repeat=1（加权 {s['weighted']}/{s['denom']}）")

        # ⑦ 直接解释 → 跳过追问
        coach.after("s4", "什么是正则化", "缺口。", GAP_REASON, {"entities": ["正则化"]})
        r = coach.before("s4", "直接解释")
        ok.append(r and r[0] == "explain" and r[1] == "什么是正则化")
        print(f"⑦ 直接解释 → 跳过追问，直接答原问题")
    finally:
        coach.clear()
        mastery.BOOK, feedback_store.BOOK, hic.EVENTS = old
        for p in (tmp_m, tmp_fb, tmp_ev):
            if os.path.exists(p):
                os.remove(p)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    main()
