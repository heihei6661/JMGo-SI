# -*- coding: utf-8 -*-
"""narrative.py —— 叙事记忆（以「我」为主语的经历，不是流水日志）。

每条经历记：目标、为什么、做了哪些动作、结果、学到什么、当时的自我状态。
查询用关键词重合度；**没有记录就明说没有**，不编。

落盘：think/narrative_book.json（只存文字与摘要，不存原始传感器数据）
"""
import json
import os
import re
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
BOOK = os.path.join(_HERE, "narrative_book.json")

MIN_SCORE = 1          # 至少命中 1 个词才算相关


def _path():
    return os.environ.get("NARRATIVE_BOOK") or BOOK


def _load():
    p = _path()
    if not os.path.exists(p):
        return {"episodes": []}
    try:
        d = json.load(open(p, encoding="utf-8"))
    except Exception:
        return {"episodes": []}
    if not isinstance(d, dict):
        return {"episodes": []}
    d.setdefault("episodes", [])
    return d


def _save(d):
    p = _path()
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False)
    os.replace(tmp, p)


def _terms(text):
    """粗分词：中文按字 + 连续字母数字词；够用且确定。"""
    text = str(text or "")
    words = re.findall(r"[A-Za-z0-9_]+", text)
    chars = re.findall(r"[\u4e00-\u9fff]", text)
    return set(words) | set(chars)


def record(goal, why, actions, outcome, lesson="", state=None, now=None):
    """记一条经历。返回 episode。"""
    now = int(time.time()) if now is None else int(now)
    ep = {
        "id": f"ep_{now}_{int(time.time() * 1000) % 1000}",
        "ts": now,
        "goal": str(goal),
        "why": str(why),
        "actions": [str(a) for a in (actions or [])],
        "outcome": str(outcome),
        "lesson": str(lesson),
        "self": ({"battery": str(state["body"]["battery"]),
                  "tick": int(state.get("tick", 0))}
                 if state else None),
    }
    d = _load()
    d["episodes"].append(ep)
    _save(d)
    return ep


def _text_of(ep):
    return " ".join([ep.get("goal", ""), ep.get("why", ""),
                     " ".join(ep.get("actions") or []),
                     ep.get("outcome", ""), ep.get("lesson", "")])


def recall(query, topk=1, min_score=MIN_SCORE):
    """按关键词找相关经历；没有就返回空列表（不编）。"""
    q = _terms(query)
    if not q:
        return []
    rows = []
    for ep in _load()["episodes"]:
        score = len(q & _terms(_text_of(ep)))
        if score >= min_score:
            rows.append({"score": score, "episode": ep})
    rows.sort(key=lambda r: (-r["score"], -int(r["episode"]["ts"])))
    return rows[:topk]


def why_last(n=1):
    """最近 n 条经历的理由链（用于回答「你上次为什么停」）。"""
    eps = _load()["episodes"][-int(n):]
    return [{"goal": e["goal"], "why": e["why"], "actions": e["actions"],
             "outcome": e["outcome"], "lesson": e["lesson"]} for e in eps]


def stats():
    eps = _load()["episodes"]
    return {"episodes": len(eps),
            "last_ts": eps[-1]["ts"] if eps else None}


def demonstrate():
    import tempfile

    print("== 叙事记忆：八题（判据考前冻结） ==")
    ok = []
    old = os.environ.get("NARRATIVE_BOOK")
    tmp = tempfile.mkdtemp()
    os.environ["NARRATIVE_BOOK"] = os.path.join(tmp, "nb.json")
    try:
        # ① 记一条
        ep = record("给用户倒水", "用户说要喝水", ["转头", "伸手", "夹爪闭合"],
                    "成功", "杯子要抓杯柄", state={"body": {"battery": "3/5"}, "tick": 2})
        ok.append(ep["goal"] == "给用户倒水" and ep["self"]["battery"] == "3/5")
        print(f"① 记录 → {ep['goal']} / 结果 {ep['outcome']}")

        # ② 按关键词回忆
        r = recall("倒水")
        ok.append(len(r) == 1 and r[0]["episode"]["goal"] == "给用户倒水")
        print(f"② 回忆「倒水」 → 命中 {len(r)} 条，分数 {r[0]['score'] if r else 0}")

        # ③ 无关查询 → 空（不编）
        ok.append(recall("火星重力") == [])
        print(f"③ 无关查询 → {recall('火星重力')}")

        # ④ 空查询 → 空
        ok.append(recall("") == [])
        print(f"④ 空查询 → {recall('')}")

        # ⑤ 理由链
        w = why_last()
        ok.append(w and w[-1]["why"] == "用户说要喝水")
        print(f"⑤ 理由链 → {w[-1]['why']}")

        # ⑥ 学习点保存
        ok.append("杯柄" in w[-1]["lesson"])
        print(f"⑥ 学习点 → {w[-1]['lesson']}")

        # ⑦ 多条按相关度/时间排序
        record("给用户倒水", "第二次", ["伸手"], "成功", "更快了")
        r2 = recall("倒水", topk=2)
        ok.append(len(r2) == 2 and int(r2[0]["episode"]["ts"]) >= int(r2[1]["episode"]["ts"]))
        print(f"⑦ 排序 → {len(r2)} 条，最新在前={int(r2[0]['episode']['ts']) >= int(r2[1]['episode']['ts'])}")

        # ⑧ 落盘统计
        ok.append(stats()["episodes"] == 2)
        print(f"⑧ 统计 → {stats()}")
    finally:
        if old is None:
            os.environ.pop("NARRATIVE_BOOK", None)
        else:
            os.environ["NARRATIVE_BOOK"] = old
        for f in os.listdir(tmp):
            os.remove(os.path.join(tmp, f))
        os.rmdir(tmp)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
