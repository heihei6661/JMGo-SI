# -*- coding: utf-8 -*-
"""session_followup.py —— 文本续接（发完图之后，用文字起名/追问）。

由来：用户在网页上发图问「你见过他吗」，然后**不带图**打了一句「他叫小红」，
旧逻辑把这句话当成普通文本丢进推演，回了一段小说片段。

判据：
  ① 「他叫小红 / 她叫小美 / 它叫杯子」能解析出名字；「这是谁 / 他叫什么」不解析；
  ② 上一张图的实体能被记住，文本「这是谁」直接读出档案（不再走推演）；
  ③ 没名字的实体，文本追问要如实说「没登记名字」；
  ④ 绑定后名字留在账本里，再问就读出来；
  ⑤ 别的会话问「这是谁」不会串到这条实体；
  ⑥ 前端 /api/render 带会话号，后端 handle_render 收 session。
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "logic"))

import server as SV
import entity_memory as EM


def main():
    ok = []

    # ① 名字解析
    n1 = SV._name_to_remember("他叫小红")
    n2 = SV._name_to_remember("她叫小美")
    n3 = SV._name_to_remember("它叫杯子")
    n4 = SV._name_to_remember("这是谁")
    n5 = SV._name_to_remember("他叫什么")
    ok.append(n1 == "小红" and n2 == "小美" and n3 == "杯子"
              and n4 is None and n5 is None)
    print(f"① 名字解析 → {n1}/{n2}/{n3}；问句不取={n4 is None and n5 is None}")

    tmp = tempfile.mkdtemp()
    old = os.environ.get("ENTITY_BOOK")
    os.environ["ENTITY_BOOK"] = os.path.join(tmp, "em.json")
    try:
        vec = tuple(0.01 * (i % 7) + 0.1 for i in range(EM.FACE_DIM))
        mem = EM.observe(vec, entity_type="人", vec_dtype="float32",
                         concept=["人脸"])
        SV._LAST_ENTITY.clear()
        SV._remember_last("s1", mem, None)

        # ② 文本追问读档案（未命名）
        a = SV._last_entity_answer("s1")
        ok.append(a and "没登记名字" in a and "1 次" in a)
        print(f"② 文本追问（未命名）→ {a}")

        # ④ 绑定后读名字
        EM.set_name(mem["entry"]["id"], "小红")
        b = SV._last_entity_answer("s1")
        ok.append(b and "小红" in b)
        print(f"③ 绑定后追问 → {b}")

        # ⑤ 别的会话不串
        ok.append(SV._last_entity_answer("s2") is None)
        print(f"④ 会话隔离 → s2={SV._last_entity_answer('s2')}")

        # ⑥ 前后端接线
        src = open(os.path.join(ROOT, "server.py"), encoding="utf-8").read()
        html = open(os.path.join(ROOT, "网页端.html"), encoding="utf-8").read()
        be = 'def handle_render(body, q="", session="default")' in src and 'qs.get("s")' in src
        fe = ("encodeURIComponent(currentId)" in html) and ("'/api/render'+qs" in html)
        ok.append(be and fe)
        print(f"⑤ 接线 → 后端收 session={be}；前端带会话号={fe}")
    finally:
        if old is None:
            os.environ.pop("ENTITY_BOOK", None)
        else:
            os.environ["ENTITY_BOOK"] = old
        for f in os.listdir(tmp):
            os.remove(os.path.join(tmp, f))
        os.rmdir(tmp)
        SV._LAST_ENTITY.clear()

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    main()
