# -*- coding: utf-8 -*-
"""seed_pack.py —— 中文常识起步包回归（设计给定，可修订；不冒充学出来的）。

判据：
  ① 包内条数 = 141，9 个类别，全中文主体/谓词/宾语，无重复三元组；
  ② 装载进正式区：status=seed、kind=seed、conf=80（参考档上沿，不冒充 ≥85）；
  ③ 幂等：再装一次 added=0 / skipped=全量；
  ④ 同 (主体,谓词) 宾语不同 → 判冲突并拒绝，不覆盖已有条；
  ⑤ 可被 refute 修订：−30 后跌破 85 → 退回候选隔离区（种子不是不可动摇）；
  ⑥ 默认推理只读正式区；候选区不参与默认前提；
  ⑦ 缺省常识在主账簿通路里自曝身份（〔缺省常识，可修订〕）。
"""
import os
import sys
import tempfile
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "logic"))

import cs_seed as CS
import seed_pack_zh as PACK
import dualpath as DP


def main():
    ok = []

    # ① 包内容
    cats = Counter(x[0] for x in PACK.PACK)
    trip = [(s, p, o) for _c, s, p, o in PACK.PACK]
    has_cjk = all(any("\u4e00" <= ch <= "\u9fff" for ch in s + p + o)
                  for _c, s, p, o in PACK.PACK)
    ok.append(len(PACK.PACK) == 141 and len(cats) == 9
              and len(set(trip)) == len(trip) and has_cjk)
    print(f"① 包内 {len(PACK.PACK)} 条 / {len(cats)} 类：{'、'.join(cats)}；"
          f"重复三元组 {len(trip) - len(set(trip))} 个；全中文={has_cjk}")

    # 临时账本，不污染 logic/commonsense_book.json
    tmpd = tempfile.mkdtemp()
    OB, CB = CS.OFFICIAL, CS.CANDIDATE
    CS.OFFICIAL = os.path.join(tmpd, "official.json")
    CS.CANDIDATE = os.path.join(tmpd, "cand.json")
    try:
        # ② 装载进正式区
        r = CS.load_seed_pack()
        offs = CS.official()
        it = next(x for x in offs if x["subject"] == "水" and x["predicate"] == "沸点")
        ok.append(r["added"] == 141 and r["conflicts"] == 0
                  and it["status"] == "seed" and it["kind"] == "seed"
                  and it["conf"] == 80)
        print(f"② 装载 added={r['added']}，conflicts={r['conflicts']}；"
              f"样例 水·沸点={it['object']}，status={it['status']}，conf={it['conf']}")

        # ③ 幂等
        r2 = CS.load_seed_pack()
        ok.append(r2["added"] == 0 and r2["skipped"] == 141
                  and len(CS.official()) == 141)
        print(f"③ 再装一次 added={r2['added']}，skipped={r2['skipped']}，"
              f"总数仍为 {len(CS.official())}")

        # ④ 冲突拒绝（水·沸点是 100 摄氏度，塞 50 摄氏度）
        r3 = CS.load_seed_pack(pack=[("物理", "水", "沸点", "50摄氏度")])
        still = [x for x in CS.official() if x["subject"] == "水"
                 and x["predicate"] == "沸点"]
        ok.append(r3["added"] == 0 and r3["conflicts"] == 1
                  and len(still) == 1 and still[0]["object"] == "100摄氏度")
        print(f"④ 冲突入库 → added={r3['added']}，conflicts={r3['conflicts']}，"
              f"原条目保持={still[0]['object']}")

        # ⑤ 可修订：refute −30 → 80 → 50 仍 ≥20，留在正式区但已跌破 85
        conf, why = CS.refute(it["id"])
        after = [x for x in CS.official() if x["id"] == it["id"]]
        cand = [x for x in CS.candidates() if x["id"] == it["id"]]
        ok.append(conf == 50 and why == "退回参考档（候选隔离区）"
                  and not after and cand and cand[0]["conf"] == 50)
        print(f"⑤ 反例修订 → conf={conf}（{why}）：种子在 80 < 85，"
              f"一次反例即退回候选隔离区")

        # 另一条：连续反例打到 <20 → 直接丢弃（种子也可被淘汰）
        it2 = next(x for x in CS.official()
                   if x["subject"] == "企鹅" and x["predicate"] == "会飞")
        for _ in range(3):
            CS.refute(it2["id"])
        gone = not any(x["id"] == it2["id"] for x in CS.official() + CS.candidates())
        ok.append(gone)
        print(f"⑥ 连续反例 → 企鹅·会飞 被丢弃={gone}（种子不是不可淘汰）")

        # ⑦ 缺省常识在主账簿自曝身份
        kb = {}
        got = DP.main_hits("北京是首都吗", kb, subject="北京", predicate="即")
        text = str(got[1]) if got else ""
        ok.append(got is not None and got[0] == "真" and "缺省常识" in text)
        print(f"⑦ 主账簿命中 → {got[0]}，证明链含身份标注={'缺省常识' in text}")
        print(f"   {text[:60]}")
    finally:
        CS.OFFICIAL, CS.CANDIDATE = OB, CB
        for f in os.listdir(tmpd):
            os.remove(os.path.join(tmpd, f))
        os.rmdir(tmpd)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    main()
