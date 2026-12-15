# -*- coding: utf-8 -*-
"""selfhood.py —— 持久的自我状态（跨任务存在，不是每问重置）。

解决什么：
  原来 think/selfmodel.py 是「这一题我知不知道」，问题结束就没了。
  自主性的前提是**同一个自己一直在**：身体、能力、知识缺口、承诺、资源。

五块状态（全部精确有理数）：
  body          battery / temp_c / wear
  capabilities  能力等级 0..3（0 = 不可用）
  knowledge     已知缺口列表（GAP）
  commitments   承诺（答应过谁、还没做完、截止时间）
  resources     时间预算 / 注意力

纪律：
  · 每 tick（60s）衰减一次：电量 −1/100，磨损 +1/2000（动过才加）；
  · 能力降级后 `can()` 立即为假，不靠调用方自觉；
  · 承诺过期只标记 overdue，不自动删（欠的账要留着）；
  · 落盘 JSON，全部字符串化有理数；重启后原样恢复。

落盘：think/selfhood_book.json
"""
import json
import os
import time
from fractions import Fraction

_HERE = os.path.dirname(os.path.abspath(__file__))
BOOK = os.path.join(_HERE, "selfhood_book.json")

TICK_SECONDS = 60
BATTERY_DECAY = Fraction(1, 100)     # 每 tick 掉 1%
WEAR_PER_MOVE = Fraction(1, 2000)    # 每次移动加 0.05%
TEMP_AMBIENT = Fraction(36)
MAX_LEVEL = 3

DEFAULT = {
    "body": {"battery": "4/5", "temp_c": "36", "wear": "0"},
    "capabilities": {"navigate": 3, "pick": 2, "place": 2,
                     "talk": 3, "charge": 3, "inspect": 2},
    "knowledge_gaps": [],
    "commitments": [],
    "resources": {"time_budget": "30", "attention": "3"},
    "tick": 0,
    "updated": 0,
}


def _path():
    return os.environ.get("SELFHOOD_BOOK") or BOOK


def _fr(x):
    return Fraction(str(x))


def _dump(state):
    """递归把 Fraction 转成 "n/d"，其余原样；不依赖 json 的 default。"""
    def conv(x):
        if isinstance(x, Fraction):
            return str(x)
        if isinstance(x, dict):
            return {k: conv(v) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [conv(v) for v in x]
        return x
    return conv(state)


def _load_raw():
    p = _path()
    if not os.path.exists(p):
        return json.loads(json.dumps(DEFAULT))
    try:
        d = json.load(open(p, encoding="utf-8"))
    except Exception:
        return json.loads(json.dumps(DEFAULT))
    base = json.loads(json.dumps(DEFAULT))
    base.update(d or {})
    return base


def load():
    d = _load_raw()
    d["body"] = {k: _fr(v) for k, v in d["body"].items()}
    d["resources"] = {k: _fr(v) for k, v in d["resources"].items()}
    for g in d.get("knowledge_gaps", []):
        g["age"] = _fr(g.get("age", 0))
    return d


def save(state):
    p = _path()
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(_dump(state), fh, ensure_ascii=False)
    os.replace(tmp, p)
    return state


def reset():
    return save(load())


# ---------------- 时间与衰减 ----------------
def tick(state, n=1, moved=False, now=None):
    """过 n 个 tick：电量降、磨损（动过才加）、温度回落。"""
    n = int(n)
    b = state["body"]
    b["battery"] = max(Fraction(0), b["battery"] - BATTERY_DECAY * n)
    if moved:
        b["wear"] = min(Fraction(1), b["wear"] + WEAR_PER_MOVE * n)
        b["temp_c"] = min(Fraction(80), b["temp_c"] + Fraction(1, 10) * n)
    else:
        b["temp_c"] = TEMP_AMBIENT + (b["temp_c"] - TEMP_AMBIENT) * Fraction(9, 10) ** n
    state["tick"] = int(state.get("tick", 0)) + n
    state["updated"] = int(time.time()) if now is None else int(now)
    # 缺口老化
    for g in state.get("knowledge_gaps", []):
        g["age"] = g.get("age", Fraction(0)) + n
    return state


# ---------------- 能力 ----------------
def can(state, capability):
    lvl = int(state.get("capabilities", {}).get(capability, 0))
    return lvl > 0


def degrade(state, capability, to=0):
    state.setdefault("capabilities", {})[capability] = int(to)
    return state


def upgrade(state, capability, to=MAX_LEVEL):
    state.setdefault("capabilities", {})[capability] = min(MAX_LEVEL, int(to))
    return state


# ---------------- 知识缺口 ----------------
def add_gap(state, topic, source="unknown"):
    gid = f"gap_{int(time.time() * 1000)}_{len(state['knowledge_gaps'])}"
    state.setdefault("knowledge_gaps", []).append(
        {"id": gid, "topic": str(topic), "source": source, "age": Fraction(0)})
    return gid


def close_gap(state, gid):
    before = len(state.get("knowledge_gaps", []))
    state["knowledge_gaps"] = [g for g in state.get("knowledge_gaps", [])
                               if g.get("id") != gid]
    return len(state["knowledge_gaps"]) < before


# ---------------- 承诺 ----------------
def commit(state, what, due_ts=None, to="user"):
    cid = f"cm_{int(time.time() * 1000)}_{len(state['commitments'])}"
    state.setdefault("commitments", []).append(
        {"id": cid, "what": str(what), "to": to, "due": due_ts,
         "status": "open"})
    return cid


def complete(state, cid):
    for c in state.get("commitments", []):
        if c.get("id") == cid:
            c["status"] = "done"
            return True
    return False


def overdue(state, now=None):
    now = int(time.time()) if now is None else int(now)
    out = []
    for c in state.get("commitments", []):
        if c.get("status") == "open" and c.get("due") is not None \
                and int(c["due"]) <= now:
            out.append(c)
    return out


# ---------------- 需求（给 drive 用） ----------------
def needs(state, now=None):
    """从状态推出「当前需要什么」，按内在优先级排序（只描述，不决定）。"""
    b = state["body"]
    out = []
    if b["battery"] <= Fraction(1, 4):
        out.append({"kind": "maintenance", "why": f"电量 {b['battery']} 低",
                    "action": "charge", "urgent": 2})
    if b["temp_c"] >= Fraction(60):
        out.append({"kind": "maintenance", "why": f"温度 {b['temp_c']} 高",
                    "action": "cool_down", "urgent": 2})
    for c in overdue(state, now):
        out.append({"kind": "commitment", "why": f"承诺过期：{c['what']}",
                    "action": "finish_commitment", "ref": c["id"], "urgent": 1})
    for g in state.get("knowledge_gaps", []):
        if g.get("age", 0) >= 3:
            out.append({"kind": "gap", "why": f"缺口 {g['topic']} 放了 {g['age']} 拍",
                        "action": "fill_gap", "ref": g["id"], "urgent": 1})
    return out


def summary(state):
    return {
        "battery": str(state["body"]["battery"]),
        "temp_c": str(state["body"]["temp_c"]),
        "wear": str(state["body"]["wear"]),
        "can": [k for k, v in state.get("capabilities", {}).items() if v > 0],
        "degraded": [k for k, v in state.get("capabilities", {}).items() if v <= 0],
        "gaps": len(state.get("knowledge_gaps", [])),
        "open_commitments": len([c for c in state.get("commitments", [])
                                 if c.get("status") == "open"]),
        "tick": state.get("tick", 0),
    }


# ---------------- 自测 ----------------
def demonstrate():
    import tempfile

    print("== 自我状态时间线：十一题（判据考前冻结） ==")
    ok = []
    old = os.environ.get("SELFHOOD_BOOK")
    tmp = tempfile.mkdtemp()
    os.environ["SELFHOOD_BOOK"] = os.path.join(tmp, "sh.json")
    try:
        s = load()
        ok.append(s["body"]["battery"] == Fraction(4, 5) and can(s, "navigate"))
        print(f"① 初始 → 电量 {s['body']['battery']}，能走={can(s, 'navigate')}")

        # ② 落盘/重启恢复
        s = tick(s, 3, moved=True)
        s = save(s)
        s2 = load()
        ok.append(s2["tick"] == 3 and s2["body"]["battery"] == s["body"]["battery"])
        print(f"② 重启恢复 → tick={s2['tick']}，电量 {s2['body']['battery']}")

        # ③ 衰减：电量下降、磨损上升
        b0, w0 = s2["body"]["battery"], s2["body"]["wear"]
        s2 = tick(s2, 5, moved=True)
        ok.append(s2["body"]["battery"] < b0 and s2["body"]["wear"] > w0)
        print(f"③ 衰减 → 电量 {b0}→{s2['body']['battery']}，磨损 {w0}→{s2['body']['wear']}")

        # ④ 低电 → 需要维护
        s2["body"]["battery"] = Fraction(1, 5)
        nd = needs(s2)
        ok.append(any(n["kind"] == "maintenance" and n["action"] == "charge" for n in nd))
        print(f"④ 低电 → {[n['action'] for n in nd]}")

        # ⑤ 能力降级立即生效
        degrade(s2, "pick", 0)
        ok.append(not can(s2, "pick"))
        print(f"⑤ 降级 → 能抓={can(s2, 'pick')}")

        # ⑥ 承诺：登记 / 完成
        cid = commit(s2, "给用户回电话", due_ts=1)
        ok.append(any(c["id"] == cid for c in s2["commitments"]))
        complete(s2, cid)
        ok.append(all(c["status"] == "done" for c in s2["commitments"] if c["id"] == cid))
        print(f"⑥ 承诺 → 登记并完成={s2['commitments'][-1]['status']}")

        # ⑦ 过期承诺能被发现（且不自动删）
        cid2 = commit(s2, "交报告", due_ts=1)
        od = overdue(s2, now=10 ** 9)
        ok.append(any(c["id"] == cid2 for c in od)
                  and any(c["id"] == cid2 for c in s2["commitments"]))
        print(f"⑦ 过期 → 检出={len(od)} 条，仍保留在账上")

        # ⑧ 知识缺口老化
        gid = add_gap(s2, "火星重力")
        for _ in range(4):
            tick(s2, 1)
        g = [x for x in s2["knowledge_gaps"] if x["id"] == gid][0]
        ok.append(g["age"] >= 4)
        print(f"⑧ 缺口老化 → age={g['age']}")

        # ⑨ 汇总一致
        sm = summary(s2)
        ok.append(sm["gaps"] >= 1 and "pick" in sm["degraded"])
        print(f"⑨ 汇总 → {sm}")

        # ⑩ 落盘全是有理数字符串/整数，无浮点
        save(s2)
        raw = json.load(open(_path(), encoding="utf-8"))
        vals = list(raw["body"].values()) + list(raw["resources"].values())
        ok.append(all(isinstance(v, str) and "/" in v or str(v).isdigit()
                      for v in vals))
        print(f"⑩ 落盘 → 字段类型 {[type(v).__name__ for v in vals]}")
    finally:
        if old is None:
            os.environ.pop("SELFHOOD_BOOK", None)
        else:
            os.environ["SELFHOOD_BOOK"] = old
        for f in os.listdir(tmp):
            os.remove(os.path.join(tmp, f))
        os.rmdir(tmp)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
