# -*- coding: utf-8 -*-
"""seed_answer.py —— 缺省常识真的进了回答通路（不是只躺在账本里）。

判据：
  ① 种子已落盘：logic/commonsense_book.json ≥141 条；
  ② FB.reply 对「北京是首都吗 / 企鹅会飞吗 / 水的沸点 / 三角形内角和」
     走缺省常识分支，答案含正确事实 + 身份标注，且**不联网**（秒回）；
  ③ 否定宾语读成人话：企鹅会飞+否 → 企鹅不会飞（不是「会飞否」）；
  ④ 问句点了谓词只答那一条（水 + 沸点 → 不把凝固点/用途一起倒出来）；
  ⑤ 无种子的主体不硬凑：find_in_text("量子纠缠是什么") 为空；
  ⑥ 分支顺序：缺省常识在近似通路/联网之前（否则会被噪声覆盖）。
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "logic"))

import cs_seed as CS

TAG = "缺省常识，可修订"


def main():
    ok = []

    # ① 落盘
    n = len(CS.official())
    ok.append(n >= 141)
    print(f"① 正式区落盘 {n} 条（种子 {CS.seed_stats()['total']} 条）")

    import fallback as FB

    # ② 四条种子问答（离线、秒回、带身份）
    cases = [
        ("北京是首都吗", "中国首都"),
        ("企鹅会飞吗", "企鹅不会飞"),
        ("水在标准大气压下的沸点是多少", "100摄氏度"),
        ("三角形的内角和是多少", "180度"),
    ]
    for q, need in cases:
        t0 = time.time()
        v, conf, line = FB.reply(q)
        dt = time.time() - t0
        good = (TAG in line) and (need in line) and dt < 3
        ok.append(good)
        print(f"② {q} → {line[:46]}｜{dt:.2f}s｜{need in line}")

    # ③ 否定读法
    ok.append(CS.phrase({"subject": "企鹅", "predicate": "会飞", "object": "否"})
              == "企鹅不会飞")
    print(f"③ 否定宾语 → {CS.phrase({'subject': '企鹅', 'predicate': '会飞', 'object': '否'})}")

    # ④ 谓词相关：只答沸点
    hit = CS.find_in_text("水在标准大气压下的沸点是多少")
    ok.append(len(hit) == 1 and hit[0]["predicate"] == "沸点")
    print(f"④ 谓词相关 → {[CS.phrase(x) for x in hit]}")

    # ⑤ 无种子不硬凑
    ok.append(CS.find_in_text("量子纠缠是什么") == [])
    print(f"⑤ 无种子主体 → {CS.find_in_text('量子纠缠是什么')}")

    # ⑥ 分支位置：源码里缺省常识块在近似通路之前
    src = open(os.path.join(ROOT, "logic", "fallback.py"), encoding="utf-8").read()
    i_seed = src.index('_ev("缺省常识"')
    i_approx = src.index('_ev(DP.APPROX_PATH')
    ok.append(i_seed < i_approx)
    print(f"⑥ 分支顺序 → 缺省常识在前={i_seed < i_approx}")

    k = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{k}/{len(ok)} ==")
    print(f"PASS {k}/{len(ok)}" if k == len(ok) else "FAIL")


if __name__ == "__main__":
    main()
