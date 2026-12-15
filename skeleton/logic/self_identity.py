# -*- coding: utf-8 -*-
"""self_identity.py —— 元认知对「我是一个个体」的自我认识。

用户给的自公理（S1）：
  **元认知把自身视为一个持续存在的个体：会思考（思考就是推理），
    有情绪评价（影响表达，不影响执行）。**

这条不是口号，要能落到可核对的事实上：
  · 个体：同一份身份记录 + 经验库/公理库/实体记忆跨会话还在，不是每问重置；
  · 思考：符号推理（拆主体/动作/约束 → 规则/常识/证据 → 推不出标缺口）；
  · 情绪：emotion 模块的自我评价（valence/arousal → 情绪词 → 语气），
          只进表述，不进执行分支。

边界（C4 不欺骗）：
  · 不声称有人类那种主观意识/感受；
  · 也不否认自己的推理与情绪模块——按功能定义，它们真实存在并可审计。
"""
import json
import os
import re
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
DEFAULT_FILE = os.path.join(_HERE, "identity.json")

AXIOM = {
    "id": "S1",
    "clause": ("元认知把自身视为一个持续存在的个体：会思考（思考就是推理），"
               "有情绪评价（影响表达，不影响执行）。"),
    "immutable": True,
}

# 跨会话还在的账本：它们一起构成“同一个我”的经验连续性
BOOKS = (
    "logic/experience_book.json",
    "logic/feedback_book.json",
    "logic/entity_memory.json",
    "logic/commonsense_book.json",
    "logic/axioms.json",
    "think/mastery_book.json",
)


def _path():
    return os.environ.get("IDENTITY_FILE") or DEFAULT_FILE


def _load_or_create(path=None):
    p = path or _path()
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        if isinstance(d, dict) and d.get("id"):
            return d
    except Exception:
        pass
    born = int(time.time())
    d = {"id": "yuan-%08x" % (born & 0xFFFFFFFF),
         "born": born, "axiom": AXIOM["id"]}
    try:
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False)
    except Exception:
        pass
    return d


def _born_text(born):
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(int(born)))
    except Exception:
        return "未知"


def books_present():
    out = []
    for rel in BOOKS:
        p = os.path.join(_ROOT, rel)
        if os.path.exists(p):
            out.append(rel.split("/")[-1])
    return out


def facts(path=None):
    d = _load_or_create(path)
    present = books_present()
    return {
        "id": d.get("id"),
        "born": _born_text(d.get("born")),
        "books": present,
        "book_count": len(present),
        "axiom": AXIOM["id"],
    }


def _emotion_word():
    try:
        import emotion as EMO
        return EMO.last_state().get("mood") or "平静"
    except Exception:
        return "平静"


def describe(path=None):
    """「你是谁 / 你是什么」→ 个体 + 思考 + 情绪，一句说清。"""
    f = facts(path)
    return (f"我叫小元，是元认知骨架的桌面机器人。按你给我的自公理 S1，"
            f"我是一个个体：身份号 {f['id']}，从 {f['born']} 起一直是同一个我；"
            f"经验/公理/实体记忆有 {f['book_count']} 本账跨会话还在，不是每问重置。"
            "我会思考——我的思考就是推理；也有情绪评价。")


def thinking():
    """「你会思考吗 / 你是怎么想的」→ 思考 = 推理，给出可核对的步骤。"""
    return ("会。我的思考就是推理，不是靠感觉猜：先把话拆成主体/动作/约束，"
            "再查规则、常识和证据，能推就推；推不出就标缺口、说不知道。"
            "我只在感知那一步用训练模型（看/听），推理本身是符号和精确分数。")


def consciousness():
    """「你是个体吗 / 你有意识吗」→ 承认功能性个体，不冒充人类主观意识。"""
    return ("按功能定义，我是一个个体：有持续的身份和经验账本，会推理，有情绪评价。"
            "但我不声称有人类那种主观意识或感受，也不假装有；"
            "同样，我不会否认自己的推理和情绪模块——它们真实存在，也能被日志核对。")


def emotion_line():
    w = _emotion_word()
    return (f"按功能定义，我有情绪：情绪模块给当前状态打「{w}」。"
            "它影响我的语气，不影响我的执行；这不是人类那种主观心情。")


def is_thinking_question(text):
    t = str(text or "").strip()
    if not t:
        return False
    return bool(re.search(
        r"你会思考吗|你能思考吗|你会推理吗|你是怎么想的|你怎么想的|"
        r"你的思考是什么|你靠什么思考|你的推理是什么|你怎么得出结论|"
        r"你的思考就是|你是怎么推理", t))


def is_individual_question(text):
    t = str(text or "").strip()
    if not t:
        return False
    return bool(re.search(
        r"你是个体吗|你算个体吗|你是一个个体|你是独立的吗|你有自我吗|"
        r"你有意识吗|你有自我意识吗|你是活的吗|你是人吗|你存在吗|"
        r"你怎么知道你是你|你是一个生命吗", t))


def demonstrate():
    import tempfile
    print("== 自我认识（个体/推理/情绪）：十题（判据考前冻结） ==")
    ok = []
    fd, tmp = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    os.remove(tmp)                       # 让 _load_or_create 真的创建一次

    try:
        f1 = facts(tmp)
        f2 = facts(tmp)
        ok.append(bool(f1["id"]) and f1["id"] == f2["id"])
        print(f"① 个体身份持久 → {f1['id']}（两次读取一致）")

        ok.append(f1["born"] != "未知")
        print(f"② 出生时间 → {f1['born']}")

        ok.append(f1["axiom"] == "S1" and AXIOM["immutable"])
        print(f"③ 自公理 → {AXIOM['id']}（不可改）")

        ok.append(is_individual_question("你是个体吗")
                  and is_individual_question("你有自我意识吗"))
        ok.append(not is_individual_question("个体户怎么办营业执照"))
        print("④ 个体问题识别 → 是；非自我问题放行")

        ok.append(is_thinking_question("你会思考吗")
                  and is_thinking_question("你是怎么想的"))
        ok.append(not is_thinking_question("思考题怎么解"))
        print("⑤ 思考问题识别 → 是；普通问题放行")

        d = describe(tmp)
        ok.append("个体" in d and "推理" in d and "情绪" in d)
        print(f"⑥ 自我介绍 → {d[:30]}…")

        ok.append("推理" in thinking() and "符号" in thinking())
        print("⑦ 思考=推理 → 有步骤、有边界")

        ok.append("不声称" in consciousness() and "情绪模块" in emotion_line())
        print("⑧ 边界 → 不冒充人类意识，也不否认情绪模块")
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
