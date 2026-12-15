# -*- coding: utf-8 -*-
"""image_qa.py —— 看图回答的判据（检出 ≠ 认出；答不了就说答不了）。

回归的由来：用户发一张人像问「你见过他吗？」，
旧逻辑只要句子以「吗」结尾就回「是的——图里有 1 张人脸…」，
等于凭空声称认识这个人。这里把每条判据钉死。

① 身份问题（谁/认识/见过/认得）→ 必须说「不认识」，不得以「是」开头；
② 「你见过他吗」不因为检出人脸就答「是」；
③ 只有明确问「图里有没有人/脸」才给是/否；
④ 文字题误配图（如「企鹅会飞吗」）→ 不拿图凑答案，点明这不是在问图；
⑤ 穿搭词才走穿搭分析，泛泛「分析这张图」走看图结果；
⑥ 没检出人脸时，身份问题要说「没检出人脸」；
⑦ 事实句只报检出（人脸/目标/姿态），不报身份。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)

import server as SV


PERSON = {
    "faces": [{"score": "0.99"}],
    "poses": [{"kps": list(range(33))}],
    "objects": [{"class": "person", "score": 0.822}],
}
EMPTY = {"faces": [], "poses": [], "objects": []}


def main():
    ok = []

    # ① 身份问题必须说「不认识」
    a1 = SV.image_answer("你见过他吗？", PERSON)
    ok.append("不认识" in a1 and not a1.startswith("是"))
    print(f"① 「你见过他吗？」→ {a1[:60]}…")

    a2 = SV.image_answer("这是谁？", PERSON)
    ok.append("不认识" in a2 and "人脸库" in a2)
    print(f"② 「这是谁？」     → {a2[:60]}…")

    # ② 身份问题不得因为检出人脸就答「是」
    ok.append(not a1.startswith("是的") and not a2.startswith("是的"))
    print(f"③ 不以「是的」开头 → {not a1.startswith('是的')}/{not a2.startswith('是的')}")

    # ③ 只有明确问有没有人，才给判定
    a3 = SV.image_answer("图里有人吗", PERSON)
    a4 = SV.image_answer("图里有人吗", EMPTY)
    ok.append(a3.startswith("看图判定：是") and a4.startswith("看图判定：没检出"))
    print(f"④ 有人/没人 → {a3[:18]}… / {a4[:20]}…")

    # ④ 文字题误配图
    a5 = SV.image_answer("企鹅会飞吗", PERSON)
    ok.append("不是在问这张图" in a5 and not a5.startswith("是的"))
    print(f"⑤ 「企鹅会飞吗」+人像 → {a5}")

    # ⑤ 穿搭词才走穿搭分析；泛泛分析走看图结果
    a6 = SV.image_answer("这套穿搭怎么样", PERSON, outfit="上半身浅色，下半身深色。")
    a7 = SV.image_answer("分析这张图", PERSON)
    ok.append(a6.startswith("穿搭分析") and a7.startswith("看图结果"))
    print(f"⑥ 穿搭/泛分析 → {a6[:12]}… / {a7[:10]}…")

    # ⑥ 没人脸时的身份问题
    a8 = SV.image_answer("你认识他吗", EMPTY)
    ok.append("没检出人脸" in a8)
    print(f"⑦ 无人脸 + 身份 → {a8[:40]}…")

    # ⑦ 有实体记忆时：第一次见 / 见过 N 次 / 登记名
    MEM_NEW = {"created": True, "view_count": 1, "hic": None,
               "entry": {"entity_name": "未知实体"}}
    MEM_SEEN = {"created": False, "view_count": 3, "hic": None,
                "entry": {"entity_name": "未知实体"}}
    MEM_NAMED = {"created": False, "view_count": 2, "hic": None,
                 "entry": {"entity_name": "张三"}}
    m1 = SV.image_answer("你见过他吗", PERSON, mem=MEM_NEW)
    m2 = SV.image_answer("你见过他吗", PERSON, mem=MEM_SEEN)
    m3 = SV.image_answer("这是谁", PERSON, mem=MEM_NAMED)
    ok.append("第一次见" in m1 and "见过 3 次" in m2 and "张三" in m3
              and "第一次见" not in m2)
    print(f"⑨ 实体记忆 → 新:「{m1[:14]}…」/ 3 次:「{m2[:16]}…」/ 具名:「{m3[:14]}…」")

    # ⑨ 物品：「这是什么」读物品记忆里的名字
    MOBJ = {"created": False, "view_count": 2,
            "entry": {"entity_name": "马克杯", "entity_type": "物品"}}
    MOBJ_NEW = {"created": True, "view_count": 1,
                "entry": {"entity_name": "未知实体", "entity_type": "物品"}}
    OBJS = {"faces": [], "poses": [], "objects": [{"class": "cup", "score": 0.8}]}
    w1 = SV.image_answer("这是什么", OBJS, mem_obj=MOBJ)
    w2 = SV.image_answer("这是什么", OBJS, mem_obj=MOBJ_NEW)
    ok.append("马克杯" in w1 and "还没登记名字" in w2)
    print(f"⑪ 物品记忆 → 具名:「{w1[:16]}…」/ 未命名:「{w2[:16]}…」")

    # ⑩ 标注绑定：名字解析 + 落到人/物品（不替用户瞎猜）
    n1 = SV._name_to_remember("这个是马克杯")
    n2 = SV._name_to_remember("这是什么")
    n3 = SV._name_to_remember("他叫什么")
    t1 = SV._name_target("这个是小红", True, True, 0.4)
    t2 = SV._name_target("这个是小红", True, True, 0.8)
    t3 = SV._name_target("这个东西叫杯子", True, True, 0.8)
    ok.append(n1 == "马克杯" and n2 is None and n3 is None
              and t1 == "人" and t2 is None and t3 == "物品")
    print(f"⑬ 标注绑定 → 名字「{n1}」/ 问句不取={n2 is None and n3 is None} / "
          f"低置信物品归人={t1} / 高置信歧义=问清楚={t2 is None}")

    # ⑧ 事实句只报检出
    f = SV.image_facts(PERSON)
    ok.append("1 张人脸" in f and "person" in f and "姿态" in f
              and "认识" not in f and "是谁" not in f)
    print(f"⑭ 事实句 → {f}")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    main()
