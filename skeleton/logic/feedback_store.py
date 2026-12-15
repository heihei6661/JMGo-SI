"""
feedback_store.py —— 回答反馈账（用户认可 / 用户纠错）。

用途：网页端每条回答下方的四个小按钮（认可 / 纠错 / 复制 / 引用）里，
「认可」「纠错」落账；「复制」「引用」是纯前端动作，不进账。

账目（logic/feedback_book.json）：
  {"approve":[{q,a,ts}], "correct":[{q,a,correction,ts}]}
上限：每类 2000 条（旧记录先出，纯字节/条数计数，无浮点）。

查询纪律（防误用）：
  · 只按「同一问题」精确匹配：问题去空白/标点/大小写后完全相同才算命中；
  · 不做语义猜测、不跨问题套用；命中则用最新一次更正回答，并标明来源；
  · 纠错是监督信号：同时镜像进业务公理样本池（ok=False + correction），
    供后续自我迭代；情绪数值不写入本账。
"""
import json
import os
import re
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
BOOK = os.path.join(_HERE, "feedback_book.json")
CAP = 2000                     # 每类记录上限
_PUNCT = re.compile(r"[\s，。？！、,.?!;；:：\"'“”‘’()（）\[\]【】{}<>《》/\\|~`@#$%^&*+=_—-]+")


def _now():
    return int(time.time())


def normalize(q):
    """同一问题判据：去空白/标点/大小写（只做规范化，不做语义改写）。"""
    return _PUNCT.sub("", (q or "")).lower()


def _load():
    if not os.path.exists(BOOK):
        return {"approve": [], "correct": []}
    try:
        with open(BOOK, encoding="utf-8") as fh:
            book = json.load(fh)
    except Exception:
        return {"approve": [], "correct": []}
    book.setdefault("approve", [])
    book.setdefault("correct", [])
    return book


def _save(book):
    with open(BOOK, "w", encoding="utf-8") as fh:
        json.dump(book, fh, ensure_ascii=False, separators=(",", ":"))


def record(kind, question, answer="", correction=None):
    """记一笔反馈：kind ∈ {approve, correct}；返回两类计数。"""
    if kind not in ("approve", "correct"):
        raise ValueError(f"未知反馈类型：{kind}")
    q = (question or "").strip()
    if not q:
        raise ValueError("缺少原问题")
    if kind == "correct" and not (correction or "").strip():
        raise ValueError("更正内容为空")
    book = _load()
    row = {"q": q, "a": (answer or "").strip(), "ts": _now()}
    if kind == "correct":
        row["correction"] = correction.strip()
        if _is_complaint(row["correction"]):
            row["meta"] = True          # 吐槽 ≠ 答案：留作学习信号，检索时跳过
    book[kind].append(row)
    if len(book[kind]) > CAP:
        book[kind] = book[kind][-CAP:]
    _save(book)
    return stats(book)


def _is_complaint(text):
    """「没有实际东西 / 不是我想要的答案 / 答非所问」是负反馈，不是答案内容：
    纠错账里可以留作学习信号，但绝不能当成正确答案回给用户。"""
    t = _PUNCT.sub("", text or "")
    if len(t) > 14:            # 长文本里可能夹着真答案，不按纯吐槽处理
        return False
    return bool(re.search(
        r"没有(?:实际)?(?:东西|内容)|没(?:有)?(?:答|说)|不是我要的|不是我想要|"
        r"答非所问|不对|错了|不准确|重答|再答|废话|没用|看不懂|乱七八糟|垃圾", t))


def lookup(question):
    """同一问题的最新更正（精确匹配；纯吐槽型纠错不算答案，跳过）。"""
    key = normalize(question)
    if not key:
        return None
    for row in reversed(_load()["correct"]):
        if normalize(row.get("q")) == key:
            cor = row.get("correction") or ""
            if row.get("meta") or _is_complaint(cor):
                continue
            return row
    return None


def stats(book=None):
    book = book or _load()
    return {"approve": len(book["approve"]), "correct": len(book["correct"])}


if __name__ == "__main__":
    print("== 反馈账：六题（判据考前冻结；用临时账，不碰真账） ==")
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    old = BOOK
    ok = []
    try:
        BOOK = tmp
        os.remove(tmp)
        # ① 认可入账
        c = record("approve", "苹果是水果吗？", "是的")
        ok.append(c == {"approve": 1, "correct": 0})
        print(f"【第1题】认可入账 → {c}")
        # ② 纠错入账
        c = record("correct", "苹果是水果吗？", "不是", "苹果是水果。")
        ok.append(c == {"approve": 1, "correct": 1})
        print(f"【第2题】纠错入账 → {c}")
        # ③ 同一问题精确命中（标点/空白/大小写归一）
        hit = lookup(" 苹果是水果吗 ")
        ok.append(hit is not None and hit["correction"] == "苹果是水果。")
        print(f"【第3题】归一命中 → {hit['correction'] if hit else None}")
        # ④ 不同问题不命中（不做语义猜测）
        ok.append(lookup("香蕉是水果吗") is None)
        print("【第4题】跨问题不套用 → 未命中")
        # ⑤ 最新更正优先
        record("correct", "苹果是水果吗", "旧", "旧答案")
        record("correct", "苹果是水果吗", "新", "新答案")
        ok.append(lookup("苹果是水果吗")["correction"] == "新答案")
        print("【第5题】最新更正优先 → 新答案")
        # ⑥ 空更正拒绝
        try:
            record("correct", "某问题", "旧", "   ")
            ok.append(False)
        except ValueError:
            ok.append(True)
        print("【第6题】空更正拒绝 → ValueError")
    finally:
        BOOK = old
        if os.path.exists(tmp):
            os.remove(tmp)
    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
