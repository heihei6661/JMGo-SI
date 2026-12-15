# -*- coding: utf-8 -*-
"""
emotion_rich.py —— 情绪丰富度回归（13 词 + 评价维度 + 确定性）。

判据：
  ① 词表 13 种；中性 → 平静；
  ② 连续正向 → 兴奋；带新意 → 惊喜；
  ③ 高唤醒 + 低控制 → 挫败；高唤醒 + 高控制 → 紧张；
  ④ 中性区 + 低控制/低确定 → 好奇；
  ⑤ 连续负向后的疲惫 → 疲惫；
  ⑥ 负向触底 → 保守；
  ⑦ 主情绪+次要情绪；effects 含 mood，但仍 execution_effect=none；
  ⑧ appraise 只吃沙盘信号；同输入同输出（确定性）。
"""
import os
import sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "logic"))

import emotion as E


def main():
    ok = []
    ok.append(len(E.MOODS) == 13 and len(set(E.MOODS)) == 13)
    print(f"① 词表 {len(E.MOODS)} 种：{'、'.join(E.MOODS)}")

    ok.append(E.Emotion().mood() == "平静")
    print(f"② 中性 → {E.Emotion().mood()}")

    up = E.Emotion()
    for _ in range(2):
        up.update(positive=True)
    ok.append(up.mood() == "兴奋")
    print(f"③ 连续正向 → {up.mood()}（强度 {float(up.intensity()):.2f}）")

    surprise = E.Emotion()
    for _ in range(2):
        surprise.update(positive=True, novelty=True)
    ok.append(surprise.mood() == "惊喜")
    print(f"④ 正向 + 新意 → {surprise.mood()}")

    defeat = E.Emotion()
    for _ in range(3):
        defeat.update(negative=True, control=Fraction(1, 5))
    ok.append(defeat.mood() == "挫败")
    print(f"⑤ 高唤醒 + 低控制 → {defeat.mood()}")

    tense = E.Emotion()
    for _ in range(3):
        tense.update(negative=True, control=Fraction(3, 4))
    ok.append(tense.mood() == "紧张")
    print(f"⑥ 高唤醒 + 高控制 → {tense.mood()}")

    curious = E.Emotion()
    curious.update(control=Fraction(1, 5), certainty=Fraction(1, 5))
    ok.append(curious.mood() == "好奇")
    print(f"⑦ 中性 + 低控制/低确定 → {curious.mood()}")

    tired = E.Emotion()
    for _ in range(4):
        tired.update(negative=True)
    for _ in range(5):
        tired.update()
    ok.append(tired.mood() == "疲惫")
    print(f"⑧ 连续负向后衰减 → {tired.mood()}")

    conservative = E.Emotion()
    for _ in range(10):
        conservative.update(negative=True)
    ok.append(conservative.mood() == "保守")
    print(f"⑨ 负向触底 → {conservative.mood()}")

    em = E.Emotion()
    em.update(positive=True, control=Fraction(4, 5), certainty=Fraction(9, 10))
    em.update(positive=True, novelty=True, control=Fraction(4, 5),
              certainty=Fraction(9, 10))
    emo = em.emotions()
    eff = em.effects()
    ok.append(len(emo) >= 2 and eff["mood"] == em.mood()
              and eff["execution_effect"] == "none"
              and "valence" not in eff and "retrieval" not in eff)
    print(f"⑩ 主+次情绪 → {[x['mood'] for x in emo]}；effects 只读")

    a = E.appraise(conflicts=2, gaps=3, web_failed=True,
                   belief=[{"confidence": "9/10"}])
    b = E.appraise(conflicts=2, gaps=3, web_failed=True,
                   belief=[{"confidence": "9/10"}])
    ok.append(a == b and a["control"] == 0 and a["certainty"] == Fraction(9, 10))
    print(f"⑪ appraise → control={a['control']}，certainty={a['certainty']}（确定性）")

    one = E.Emotion().update(negative=True, control=Fraction(1, 3))
    two = E.Emotion().update(negative=True, control=Fraction(1, 3))
    ok.append(one.mood() == two.mood() and one.intensity() == two.intensity())
    print(f"⑫ 同输入同输出 → {one.mood()} / {two.mood()}")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    main()
