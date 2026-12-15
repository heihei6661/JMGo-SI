# -*- coding: utf-8 -*-
"""
hic.py —— HIC（Human Intervention Count，人工干预率）。

命题：每一次「用户不得不纠正它 / 重问一遍」，都是系统的一次失败。
本模块把干预做成一级可观测指标：零浮点、可审计、空窗不冒充。

干预类型与权重（精确有理数）：
  correct      纠错/改答案      2
  repeat       同一问题重问      1
  meta_edit    改元认知账        3/2
  restructure  大改结构          3
  认可（approve）与只读查看不计干预。

读数：
  干预率 = 加权干预 / (认可 + 纠错 + 重问)
  分母 = 「有反馈的交互」；空窗（分母 0）→ None「不可判」，绝不冒充 0%。

数据面：
  · logic/feedback_book.json（既有：认可 / 纠错）
  · logic/interventions.jsonl（本模块新增：重问 / 改账 / 大改结构）

用法：
  python3 hic.py            # 自测（临时账，不碰真账）
  summary(7) / trend(7) / report()
"""
import json
import os
import sys
import time
from fractions import Fraction

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

import feedback_store

EVENTS = os.path.join(_HERE, "interventions.jsonl")
KINDS = ("repeat", "meta_edit", "restructure")
WEIGHT = {
    "correct": Fraction(2),
    "repeat": Fraction(1),
    "meta_edit": Fraction(3, 2),
    "restructure": Fraction(3),
}
DAY = 86400


def _now():
    return int(time.time())


def record(kind, question="", ts=None):
    """记一次非反馈类干预（重问 / 改账 / 大改结构）。"""
    if kind not in KINDS:
        raise ValueError(f"未知干预类型：{kind}")
    row = {"kind": kind, "q": (question or "").strip(), "ts": int(ts or _now())}
    with open(EVENTS, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
    return row


def _events():
    if not os.path.exists(EVENTS):
        return []
    out = []
    with open(EVENTS, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except Exception:
                continue
    return out


def _fb():
    book = feedback_store._load()
    return book.get("approve", []), book.get("correct", [])


def _in(ts, start, end):
    return start <= int(ts or 0) <= end


def _window(days=7, now=None):
    end = int(now or _now())
    return end - days * DAY, end


def _count(days=7, now=None):
    start, end = _window(days, now)
    approve, correct = _fb()
    a = sum(1 for r in approve if _in(r.get("ts"), start, end))
    c = sum(1 for r in correct if _in(r.get("ts"), start, end))
    ev = [e for e in _events() if _in(e.get("ts"), start, end)]
    by_type = {"approve": a, "correct": c}
    for e in ev:
        by_type[e["kind"]] = by_type.get(e["kind"], 0) + 1
    weighted = Fraction(c) * WEIGHT["correct"]
    for e in ev:
        weighted += WEIGHT.get(e["kind"], Fraction(0))
    denom = a + c + by_type.get("repeat", 0)
    rate = (weighted / denom) if denom else None
    return {
        "days": days,
        "start": start,
        "end": end,
        "by_type": by_type,
        "weighted": weighted,
        "denom": denom,
        "rate": rate,
        "judge": "可判" if rate is not None else "不可判",
    }


def summary(days=7, now=None):
    return _count(days, now)


def pct(frac):
    """精确有理数 → 一位小数百分比（截断，不用浮点）。"""
    if frac is None:
        return "不可判"
    v = int(Fraction(frac) * 1000)
    return f"{v // 10}.{v % 10}%"


def trend(days=7, now=None):
    """本期 vs 上期；上期空窗 → 上期不可判（不冒充持平）。"""
    now = int(now or _now())
    cur = _count(days, now)
    prev = _count(days, now - days * DAY)
    if cur["rate"] is None or prev["rate"] is None:
        return {"prev": prev, "curr": cur, "delta_pp": None,
                "direction": "不可判" if prev["rate"] is None else "上期不可判"}
    delta = (cur["rate"] - prev["rate"]) * 100
    v = int(abs(delta) * 10)
    sign = "+" if delta > 0 else ("-" if delta < 0 else "")
    direction = "上升" if delta > 0 else ("下降" if delta < 0 else "持平")
    return {"prev": prev, "curr": cur,
            "delta_pp": f"{sign}{v // 10}.{v % 10}pp",
            "direction": direction}


def report(days=7, now=None):
    s = summary(days, now)
    t = trend(days, now)
    bt = s["by_type"]
    lines = [
        f"HIC 人工干预率（近 {days} 天）",
        f"  交互：认可 {bt.get('approve', 0)} · 纠错 {bt.get('correct', 0)}"
        f" · 重问 {bt.get('repeat', 0)}",
        f"  加权干预：{s['weighted']} / {s['denom']}",
        f"  干预率：{pct(s['rate'])}（{s['judge']}）",
    ]
    if t["delta_pp"] is None:
        lines.append(f"  趋势：{t['direction']}")
    else:
        lines.append(f"  趋势：上期 {pct(t['prev']['rate'])} → 本期 {pct(t['curr']['rate'])}"
                     f"（{t['delta_pp']}，{t['direction']}）")
    return "\n".join(lines)


if __name__ == "__main__":
    print("== HIC：人工干预率（权重 / 空窗不可判 / 趋势） ==")
    import tempfile
    fd, tmp_fb = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    os.remove(tmp_fb)
    fd, tmp_ev = tempfile.mkstemp(suffix=".jsonl")
    os.close(fd)
    os.remove(tmp_ev)
    old_fb, old_ev = feedback_store.BOOK, EVENTS
    NOW = 1_800_000_000
    ok = []
    try:
        feedback_store.BOOK, EVENTS = tmp_fb, tmp_ev

        s0 = summary(7, NOW)
        ok.append(s0["rate"] is None and s0["judge"] == "不可判")
        print(f"【第1题】空窗 → {pct(s0['rate'])}（{s0['judge']}，不冒充 0%）")

        for i in range(3):
            feedback_store.record("approve", f"问题{i}", "答", )
        # 让时间落在窗口内
        book = feedback_store._load()
        for r in book["approve"]:
            r["ts"] = NOW - 60
        book["correct"].append({"q": "问题0", "a": "答", "correction": "更正", "ts": NOW - 60})
        feedback_store._save(book)

        s1 = summary(7, NOW)
        ok.append(s1["rate"] == Fraction(2, 4) and pct(s1["rate"]) == "50.0%")
        print(f"【第2题】3 认可 + 1 纠错 → 加权 {s1['weighted']} / {s1['denom']} = {pct(s1['rate'])}")

        record("repeat", "问题1", NOW - 60)
        s2 = summary(7, NOW)
        ok.append(s2["rate"] == Fraction(3, 5) and pct(s2["rate"]) == "60.0%")
        print(f"【第3题】加 1 次重问 → {s2['weighted']} / {s2['denom']} = {pct(s2['rate'])}")

        ok.append(s2["by_type"]["correct"] == 1 and s2["by_type"]["repeat"] == 1)
        print(f"【第4题】按类型分账 → {s2['by_type']}")

        # 上期：2 认可 + 2 纠错（50%）；本期：4 认可 + 1 纠错（33.3%）
        book = feedback_store._load()
        for i in range(2):
            book["approve"].append({"q": f"旧{i}", "a": "答", "ts": NOW - 10 * DAY})
        for i in range(2):
            book["correct"].append({"q": f"旧{i}", "a": "答", "correction": "改", "ts": NOW - 10 * DAY})
        feedback_store._save(book)
        t = trend(7, NOW)
        ok.append(t["direction"] == "下降" and t["delta_pp"].startswith("-"))
        print(f"【第5题】趋势 → {pct(t['prev']['rate'])} → {pct(t['curr']['rate'])}"
              f"（{t['delta_pp']}，{t['direction']}）")

        # 上期空窗 → 不可判，不冒充持平
        t2 = trend(1, NOW)
        ok.append(t2["delta_pp"] is None and t2["direction"] in ("不可判", "上期不可判"))
        print(f"【第6题】上期无数据 → {t2['direction']}（不冒充持平）")
    finally:
        feedback_store.BOOK, EVENTS = old_fb, old_ev
        for p in (tmp_fb, tmp_ev):
            if os.path.exists(p):
                os.remove(p)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
