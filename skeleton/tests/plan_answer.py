# -*- coding: utf-8 -*-
"""
plan_answer.py —— 推荐/规划答案结构自测（去哪裡 / 怎么安排 / 为什么推荐 / 缺口）。

判据（全局，不按城市写死）：
  ① 清单只来自证据，按「多来源复现」优先；
  ② 有天数 → 分天，且每个候选恰好出现一次（不重复、不丢）；
  ③ 每个候选都有一条「为什么推荐」：有描述用描述，没描述就如实说没有；
  ④ 没取到的字段（门票/开放时间/交通）只报缺口，不编数字；
  ⑤ 没说天数 → 给顺序，不擅自编一个天数；
  ⑥ 「推荐…说说为什么」不得被劫持成因果题；疑问词/长句碎片不得当实体；
  ⑦ 检索式归一到「地点 + 领域」。
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, os.path.join(_ROOT, "logic"))

import synthesize as SYN
import intent as IT
import query_plan as QP

CORPUS = [
    "成都有哪些值得去的地方？宽窄巷子是老成都街区，适合慢慢逛。",
    "成都必去：宽窄巷子、锦里、武侯祠。锦里夜景好，武侯祠三国文化。",
    "成都三日游行程推荐：1. 宽窄巷子 2. 锦里 3. 武侯祠 4. 杜甫草堂",
    "杜甫草堂是诗圣故居，环境清幽。",
]
Q = "成都有哪些值得去的地方，三天怎么安排"


def main():
    ok = []
    a = SYN.answer_plan(Q, CORPUS, subject="成都", use_wiki=False)

    ok.append(bool(a) and all(k in a for k in ("【去哪】", "【怎么安排（3 天）】",
                                               "【为什么推荐】", "【缺口】")))
    print("① 四段结构（去哪/怎么安排/为什么/缺口）→", bool(a))

    why_lines = [ln for ln in a.splitlines() if ln.startswith("· ")]
    names = [ln[2:].split("：")[0] for ln in why_lines]
    ok.append(len(names) >= 3 and all(n in a for n in names))
    print(f"② 候选来自证据 → {len(names)} 个：{'、'.join(names)}")

    day_lines = [ln for ln in a.splitlines() if ln.startswith("第 ")]
    in_days = []
    for ln in day_lines:
        in_days += [n for n in names if n in ln]
    ok.append(len(day_lines) == 3 and sorted(in_days) == sorted(names))
    print(f"③ 分天不重不漏 → {len(day_lines)} 天 / {len(in_days)} 个条目")

    ok.append(len(why_lines) == len(names))
    print(f"④ 逐条理由 → {len(why_lines)} 条")

    ok.append(("门票" in a) and not any(x in a for x in ("￥", "元）", "8:00", "开放时间：")))
    print("⑤ 没取到的字段只报缺口、不编数字")

    no_days = SYN.answer_plan("成都有哪些值得去的地方", CORPUS, subject="成都", use_wiki=False)
    ok.append(bool(no_days) and "没说几天" in no_days and "第 1 天" not in no_days)
    print("⑥ 没给天数 → 给顺序，不擅自编天数")

    it = IT.recognize("推荐几个适合周末去的杭州景点，说说为什么")
    ok.append(it.get("goal") == "推荐"
              and it.get("entities") == ["杭州"])
    print(f"⑦ 「说说为什么」仍是推荐、实体只留地名 → goal={it.get('goal')} entities={it.get('entities')}")

    ok.append(QP.plan(Q)[0] == "成都 旅游景点")
    print(f"⑧ 检索式归一 → {QP.plan(Q)[0]}")

    noise = ["【越南】河内必去景点推荐：下龙湾、水上木偶戏必去攻略",
             "【法国】去巴黎哪里喝最好的咖啡，长安名胜群不在巴黎"]
    ok.append(SYN.answer_plan("阿巴阿巴有哪些景点，三天怎么安排", noise, subject="阿巴阿巴", use_wiki=False) is None)
    gap = SYN.plan_gap(Q, "成都")
    ok.append(all(k in gap for k in ("【去哪】", "【怎么安排】", "【为什么推荐】", "【缺口】"))
              and "不编" in gap)
    print("⑨ 外地噪声不进清单；抽不到候选 → 结构化缺口（不编）")

    ok.append(SYN._days_of("两天怎么玩") == 2 and SYN._days_of("周末去杭州") == 2
              and SYN._days_of("随便看看") is None)
    print("⑩ 天数只读明示（两天/周末=2；没说=None）")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    main()
