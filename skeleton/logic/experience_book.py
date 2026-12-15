# -*- coding: utf-8 -*-
"""experience_book.py —— 经验区（用户问过的问题 + 已验证的推演答案）。

定位（用户口径）：
  · 单独一片区域，不塞进反馈账、不塞进公理样本池；
  · 存「问题 + 当时推演出来的答案 + 检索式/主体/诉求」；
  · 新问题近似时，只把**经验当参考**注入沙盘（借用检索式/槽位口径），
    沙盘仍跑自己的通用公理、按**本轮证据**重新生成回答；
  · 任何路径都不允许把旧答案原样读出（reference_hint() 明确不含 a 字段）。

账目：logic/experience_book.json
  {"items":[{q,a,ts,goal,subject,search_q,basis,verified,hits}]}
  verified=True：用户点过「认可」或提交过更正（人验证过）；False=系统按证据推演。
"""
import json
import os
import re
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
BOOK = os.path.join(_HERE, "experience_book.json")
CAP = 800
_PUNCT = re.compile(r"[\s，。？！、,.?!;；:：\"'“”‘’()（）\[\]【】{}<>《》/\\|~`@#$%^&*+=_—-]+")
_STOP = set((
    "什么 怎么 如何 为什么 哪些 哪个 哪里 多少 是不是 可以 需要 一个 这个 那个 "
    "我们 你们 他们 自己 时候 现在 目前 如果 这样 那样 以及 还是 但是 因为 所以"
).split())


def _now():
    return int(time.time())


def _norm(q):
    return _PUNCT.sub("", (q or "")).lower()


def _terms(s):
    """近似判据：中文二字窗（去功能词）+ 拉丁词。"""
    t = _norm(s)
    out = set(w for w in re.findall(r"[a-z]{2,}", t))
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", t):
        for i in range(len(run) - 1):
            w = run[i:i + 2]
            if w not in _STOP:
                out.add(w)
    return out


def _sim(a, b):
    ta, tb = _terms(a), _terms(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / float(len(ta | tb))


def _load():
    if not os.path.exists(BOOK):
        return {"items": []}
    try:
        with open(BOOK, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:
        return {"items": []}
    d.setdefault("items", [])
    return d


def _save(d):
    with open(BOOK, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, separators=(",", ":"))


def _bad_answer(a):
    return (not a) or any(x in a for x in (
        "无法得出可靠结论", "学科库未覆盖", "推理出错", "没有取到能对照",
        "这轮没取到", "证据不足"))


def record(q, a, goal=None, subject=None, search_q=None, basis="", verified=False):
    """落一条经验：同一问题覆盖（保留最新），近似问题各存一条。"""
    q = (q or "").strip()
    a = (a or "").strip()
    if not q or _bad_answer(a):
        return False
    d = _load()
    key = _norm(q)
    for row in d["items"]:
        if _norm(row.get("q")) == key:
            row.update({"a": a, "ts": _now(), "goal": goal, "subject": subject,
                        "search_q": search_q, "basis": basis,
                        "verified": bool(verified or row.get("verified"))})
            _save(d)
            return True
    d["items"].append({
        "q": q, "a": a, "ts": _now(), "goal": goal, "subject": subject,
        "search_q": search_q, "basis": (basis or "")[:200],
        "verified": bool(verified), "hits": 0,
    })
    d["items"] = d["items"][-CAP:]
    _save(d)
    return True


def approve(q):
    """用户认可/更正 → 这条经验升级为「人验证过」。"""
    key = _norm(q)
    d = _load()
    hit = False
    for row in d["items"]:
        if _norm(row.get("q")) == key:
            row["verified"] = True
            hit = True
    if hit:
        _save(d)
    return hit


def find_similar(q, subject=None, goal=None, min_score=0.5):
    """找一条最像的旧问题。人验证过的优先；同主体+同诉求加权。
    返回经验行（含旧答案，仅用于审计/参考），不含则 None。"""
    key = _norm(q)
    best, best_sc = None, 0.0
    for row in _load()["items"]:
        if _norm(row.get("q")) == key:
            sc = 1.0
        else:
            sc = _sim(q, row.get("q"))
            if subject and row.get("subject") and subject == row["subject"]:
                sc += 0.12
            if goal and row.get("goal") and goal == row["goal"]:
                sc += 0.06
            if sc > 1.0:
                sc = 1.0
        if row.get("verified"):
            sc += 0.05
        if sc > best_sc:
            best, best_sc = row, sc
    if not best or best_sc < min_score:
        return None
    best = dict(best)
    best["score"] = round(best_sc, 2)
    return best


def reference_hint(ref):
    """注入沙盘的东西：只给检索式/主体/诉求，**绝不给旧答案**。
    这是「参考不是照抄」的代码级保证。"""
    if not ref:
        return {}
    return {k: ref.get(k) for k in
            ("q", "goal", "subject", "search_q", "score", "verified")
            if ref.get(k) not in (None, "", False)}


def bump(q):
    """记一次命中：用于观察经验区是否真被用到。"""
    key = _norm(q)
    d = _load()
    for row in d["items"]:
        if _norm(row.get("q")) == key:
            row["hits"] = int(row.get("hits") or 0) + 1
            _save(d)
            return True
    return False


def stats():
    items = _load()["items"]
    return {"total": len(items),
            "verified": sum(1 for x in items if x.get("verified")),
            "used": sum(int(x.get("hits") or 0) for x in items)}


if __name__ == "__main__":
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    os.remove(tmp)
    old = BOOK
    ok = []
    try:
        BOOK = tmp
        record("2024年中国GDP是多少", "2024 年中国GDP约 134.91万亿元。",
               goal="事实查询", subject="中国GDP", search_q="2024年 GDP")
        record("上海有哪些免费公园", "世纪公园、共青森林公园。",
               goal="列举", subject="上海免费公园", search_q="上海 公园")
        r = find_similar("2024年中国GDP是多少")
        ok.append(r and r["score"] == 1.0)
        print("① 同问题命中 →", bool(r))
        r2 = find_similar("2023年中国GDP是多少？", subject="中国GDP", goal="事实查询")
        ok.append(r2 is not None and r2["q"].startswith("2024"))
        print("② 近似问题命中 →", r2["q"] if r2 else None)
        r3 = find_similar("为什么天是蓝的")
        ok.append(r3 is None)
        print("③ 无关问题不命中 →", r3 is None)
        hint = reference_hint(r2)
        ok.append(hint and "a" not in hint and "134.91" not in json.dumps(hint, ensure_ascii=False))
        print("④ 参考不含旧答案 →", hint)
        record("2024年中国GDP是多少", "【系统】坏答案：无法得出可靠结论")
        ok.append(find_similar("2024年中国GDP是多少")["a"].startswith("2024 年"))
        print("⑤ 缺口答案不覆盖经验 →", find_similar("2024年中国GDP是多少")["a"][:12])
        approve("2024年中国GDP是多少")
        ok.append(find_similar("2024年中国GDP是多少")["verified"])
        print("⑥ 用户认可 → verified")
        bump("2024年中国GDP是多少")
        ok.append(stats()["used"] >= 1)
        print("⑦ 命中计数 →", stats())
    finally:
        BOOK = old
        if os.path.exists(tmp):
            os.remove(tmp)
    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
