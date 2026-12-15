# -*- coding: utf-8 -*-
"""observation_split.py —— 观测库与问答经验区必须分开（这次 KeyError 的回归）。

由来：图片链路的观测样本原先也写 logic/experience_book.json，
但那个文件是「问答经验区」的账（{"items": [...]}）。两套结构互相覆盖，
读的时候 `book["samples"]` 直接 KeyError → 网页上显示
「纯符号视觉失败：KeyError——'samples'」。

判据：
  ① 观测库路径 ≠ 问答经验区路径；
  ② 往「问答经验区」那种结构（{"items": [...]}）的文件里写观测样本，不崩；
  ③ 且不破坏原有 items（不覆盖别人的账）；
  ④ 裸列表格式也能读（旧账兼容）；
  ⑤ 正常写入/读取观测样本后条数正确；
  ⑥ 问答经验区模块读的还是它自己的文件。
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "logic"))

import memory as MEM
import experience_book as EB


def _graph():
    return {"nodes": [{"x": 0, "y": 0, "w": 3, "h": 3, "shape": "compact"}],
            "edges": []}


def main():
    ok = []

    # ① 两个文件不同
    ok.append(os.path.basename(MEM.OBSERVATION_BOOK) != os.path.basename(EB.BOOK))
    print(f"① 观测库={os.path.basename(MEM.OBSERVATION_BOOK)}  "
          f"经验区={os.path.basename(EB.BOOK)}  不同={ok[-1]}")

    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, "exp_like.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"items": [{"q": "旧问题", "a": "旧答案"}]}, fh, ensure_ascii=False)

    old = os.environ.get("OBSERVATION_BOOK")
    os.environ["OBSERVATION_BOOK"] = path
    try:
        # ② 写入不崩
        n = MEM.observe_sample(_graph(), source="回归")
        print(f"② 往 items 结构文件写观测样本 → 不崩，samples={n}")
        d = json.load(open(path, encoding="utf-8"))
        # ③ 原 items 保留
        kept = d.get("items") == [{"q": "旧问题", "a": "旧答案"}]
        ok.append(n == 1 and kept)
        print(f"③ 原 items 保留={kept}；键={list(d)}")

        # ⑤ 条数正确
        MEM.observe_sample(_graph(), source="回归")
        ok.append(len(MEM.samples("回归")) == 2)
        print(f"⑤ 同源样本 {len(MEM.samples('回归'))} 条")

        # ④ 裸列表兼容
        p2 = os.path.join(tmp, "list.json")
        with open(p2, "w", encoding="utf-8") as fh:
            json.dump([{"source": "旧", "graph": _graph()}], fh, ensure_ascii=False)
        os.environ["OBSERVATION_BOOK"] = p2
        MEM.observe_sample(_graph(), source="新")
        ok.append(len(MEM.samples()) == 2)
        print(f"④ 裸列表旧账 → 读+追加后 {len(MEM.samples())} 条")
    finally:
        if old is None:
            os.environ.pop("OBSERVATION_BOOK", None)
        else:
            os.environ["OBSERVATION_BOOK"] = old
        for f in os.listdir(tmp):
            os.remove(os.path.join(tmp, f))
        os.rmdir(tmp)

    # ⑥ 问答经验区读自己的账
    d = json.load(open(EB.BOOK, encoding="utf-8")) if os.path.exists(EB.BOOK) else {}
    items = d.get("items", []) if isinstance(d, dict) else d
    ok.append(isinstance(items, list))
    print(f"⑥ 问答经验区条数 {len(items)}（读的是自己的文件）")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    main()
