# -*- coding: utf-8 -*-
"""seed_big.py —— 大常识包回归（约 10MB，六类 + 数学事实）。

判据：
  ① 生成量 ≥ 48000 条，落盘 ≥ 9.5MB；
  ② 六类都在（空间/物体/物理/生活/规划/逻辑/情感）；
  ③ 包内无自相矛盾（同主体同谓词只有一个宾语）；
  ④ 装入幂等：第二次全部 skipped；
  ⑤ 大包用紧凑字段（不带 scene_pass 等运行期字段）；
  ⑥ 查询速度：20 次 lookup < 1s；
  ⑦ find_in_text 能按主体命中；
  ⑧ 可被 refute 修订（种子不是不可动）。
"""
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "logic"))

import cs_seed as CS
import seed_pack_big as SB


def main():
    ok = []
    rows = SB.generate()
    st = SB.stats(rows)
    ok.append(len(rows) >= 48000)
    print(f"① 生成 → {len(rows)} 条")

    cats = st["categories"]
    need = {"空间", "物体", "物理", "生活", "规划", "逻辑", "情感"}
    ok.append(need <= set(cats))
    print(f"② 类别 → {cats}")

    # 包内无重复 (主体,谓词) 多值
    seen = {}
    conflict = 0
    for c, s, p, o in rows:
        k = (s, p)
        if k in seen and seen[k] != o:
            conflict += 1
        seen[k] = o
    ok.append(conflict == 0)
    print(f"③ 包内矛盾 → {conflict}")

    tmp = tempfile.mkdtemp()
    old = (CS.OFFICIAL, CS.CANDIDATE)
    CS.OFFICIAL = os.path.join(tmp, "o.json")
    CS.CANDIDATE = os.path.join(tmp, "c.json")
    try:
        r1 = CS.load_seed_pack(pack=rows, source="模板生成常识包 v1（设计给定）",
                               compact=True)
        size = os.path.getsize(CS.OFFICIAL)
        ok.append(r1["added"] == len(rows) and size >= 9.5 * 1024 * 1024)
        print(f"④ 落盘 → {r1['added']} 条，{size/1048576:.2f} MB")

        r2 = CS.load_seed_pack(pack=rows, source="x", compact=True)
        ok.append(r2["added"] == 0 and r2["skipped"] == len(rows))
        print(f"⑤ 幂等 → 再装 added={r2['added']}，skipped={r2['skipped']}")

        items = CS.official()
        ok.append("scene_pass" not in items[0] and "id" in items[0])
        print(f"⑥ 紧凑字段 → {sorted(items[0])}")

        t0 = time.time()
        for _ in range(20):
            CS.lookup("杯子")
        dt = time.time() - t0
        ok.append(dt < 1.0)
        print(f"⑦ 查询 20 次 → {dt*1000:.0f} ms")

        hits = CS.find_in_text("杯子放在桌子上")
        ok.append(any("杯子" in (h.get("subject") or "") for h in hits))
        print(f"⑧ find_in_text → {[h['object'][:12] for h in hits][:2]}")

        target = next(i for i in items if i["subject"] == "杯子")
        conf, why = CS.refute(target["id"])
        ok.append(conf == 50 and "退回" in (why or ""))
        print(f"⑨ refute → conf={conf}（{why}）")
    finally:
        CS.OFFICIAL, CS.CANDIDATE = old
        for f in os.listdir(tmp):
            os.remove(os.path.join(tmp, f))
        os.rmdir(tmp)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    main()
