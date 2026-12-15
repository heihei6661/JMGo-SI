# -*- coding: utf-8 -*-
"""forward.py —— 前向模型（做之前先想：几步、多久、多大把握）。

没有它，自主就是瞎试；有它，「我知道这么做会失败」才是真的。

机制（纯符号，精确有理数）：
  · 每个任务记 (成功, 失败, 步数和, 耗时和)；
  · 成功率 = Laplace (ok+1)/(n+2)，不吹 100%；
  · 步数/耗时 = 历史均值；没历史用保守默认；
  · 执行后记实际值，算预测误差（步数/耗时/成败）；
  · 校准分 = Brier 平均（越小越准）。

落盘：think/forward_book.json
"""
import json
import os
from fractions import Fraction

_HERE = os.path.dirname(os.path.abspath(__file__))
BOOK = os.path.join(_HERE, "forward_book.json")

DEFAULT_STEPS = Fraction(8)
DEFAULT_TIME = Fraction(30)          # 秒
MAJOR_DP = Fraction(3, 10)           # 成败预测偏差超过 0.3 → 重大误判


def _path():
    return os.environ.get("FORWARD_BOOK") or BOOK


def _load():
    p = _path()
    if not os.path.exists(p):
        return {}
    try:
        d = json.load(open(p, encoding="utf-8"))
    except Exception:
        return {}
    return d if isinstance(d, dict) else {}


def _save(d):
    p = _path()
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False)
    os.replace(tmp, p)


def _rec(d, task):
    r = d.get(task) or {"ok": 0, "fail": 0, "steps": "0", "time": "0", "n": 0}
    return r


def predict(task, state=None):
    """预测这个任务：成功率 / 步数 / 耗时 / 风险。"""
    r = _rec(_load(), task)
    ok, fail = int(r["ok"]), int(r["fail"])
    n = ok + fail
    p = Fraction(ok + 1, n + 2)
    steps = (Fraction(r["steps"]) / n) if n else DEFAULT_STEPS
    secs = (Fraction(r["time"]) / n) if n else DEFAULT_TIME
    # 电量低 → 同样的任务更慢、更容易失败（前向模型也得看自己状态）
    if state is not None:
        bat = Fraction(str(state.get("body", {}).get("battery", 1)))
        if bat < Fraction(1, 3):
            p = max(Fraction(1, 10), p - Fraction(1, 10))
            secs = secs * Fraction(3, 2)
    return {"task": task, "p": p, "steps": steps, "time": secs,
            "risk": Fraction(1) - p, "n": n}


def record(task, ok, steps=0, seconds=0):
    d = _load()
    r = _rec(d, task)
    if ok:
        r["ok"] = int(r["ok"]) + 1
    else:
        r["fail"] = int(r["fail"]) + 1
    r["steps"] = str(Fraction(r["steps"]) + Fraction(str(steps)))
    r["time"] = str(Fraction(r["time"]) + Fraction(str(seconds)))
    r["n"] = int(r["n"]) + 1
    d[task] = r
    _save(d)
    return r


def error(pred, actual):
    """预测 vs 实际：成败、步数、耗时。"""
    dp = Fraction(1 if actual.get("ok") else 0) - pred["p"]
    ds = Fraction(str(actual.get("steps", 0))) - pred["steps"]
    dt = Fraction(str(actual.get("seconds", 0))) - pred["time"]
    return {"dp": dp, "dsteps": ds, "dtime": dt,
            "major": abs(dp) > MAJOR_DP}


def calibrate():
    """Brier 平均：sum((p - y)^2)/n；没有样本返回 None（不可判）。"""
    d = _load()
    total, cnt = Fraction(0), 0
    for task, r in d.items():
        n = int(r["n"])
        if not n:
            continue
        # 用「第一次预测」近似：冷启动 p=1/2，之后按前 n-1 次算
        p = Fraction(1, 2)
        ok = 0
        for i in range(n):
            y = 1 if ok < int(r["ok"]) else 0     # 近似：先成功后失败（只用于校准分）
            total += (p - y) ** 2
            cnt += 1
            if y:
                ok += 1
            p = Fraction(ok + 1, i + 3)
    if not cnt:
        return None
    return {"brier": total / cnt, "n": cnt}


def stats():
    d = _load()
    return {k: {"ok": v["ok"], "fail": v["fail"], "n": v["n"]} for k, v in d.items()}


def demonstrate():
    import tempfile

    print("== 前向模型：八题（判据考前冻结） ==")
    ok = []
    old = os.environ.get("FORWARD_BOOK")
    tmp = tempfile.mkdtemp()
    os.environ["FORWARD_BOOK"] = os.path.join(tmp, "fw.json")
    try:
        # ① 冷启动：一半把握 + 保守步数
        p = predict("给用户倒水")
        ok.append(p["p"] == Fraction(1, 2) and p["steps"] == DEFAULT_STEPS)
        print(f"① 冷启动 → p={p['p']}，步数 {p['steps']}")

        # ② 三次成功后把握上升
        for _ in range(3):
            record("给用户倒水", True, steps=4, seconds=12)
        p = predict("给用户倒水")
        ok.append(p["p"] == Fraction(4, 5))
        print(f"② 3 次成功 → p={p['p']}")

        # ③ 失败一次 → 把握下降
        record("给用户倒水", False, steps=6, seconds=20)
        p2 = predict("给用户倒水")
        ok.append(p2["p"] < p["p"])
        print(f"③ 失败一次 → p={p2['p']}")

        # ④ 步数取历史均值（3×4 + 6 = 18，4 次 → 9/2）
        ok.append(p2["steps"] == Fraction(9, 2))
        print(f"④ 步数均值 → {p2['steps']}")

        # ⑤ 误差可算
        e = error(p2, {"ok": False, "steps": 10, "seconds": 40})
        ok.append(e["dsteps"] == Fraction(11, 2)
                  and e["dtime"] == 40 - p2["time"])
        print(f"⑤ 误差 → 步数差 {e['dsteps']}，时间差 {e['dtime']}")

        # ⑥ 重大误判标记
        e2 = error({"p": Fraction(9, 10), "steps": 4, "time": 10},
                   {"ok": False, "steps": 4, "seconds": 10})
        ok.append(e2["major"])
        print(f"⑥ 高把握却失败 → major={e2['major']}")

        # ⑦ 低电时更保守
        low = predict("给用户倒水", state={"body": {"battery": "1/5"}})
        ok.append(low["p"] < p2["p"] and low["time"] > p2["time"])
        print(f"⑦ 低电 → p={low['p']}，时间 {low['time']}")

        # ⑧ 校准分可算（越小越准）
        c = calibrate()
        ok.append(c is not None and c["brier"] >= 0)
        print(f"⑧ 校准 → Brier={float(c['brier']):.3f}（n={c['n']}）")
    finally:
        if old is None:
            os.environ.pop("FORWARD_BOOK", None)
        else:
            os.environ["FORWARD_BOOK"] = old
        for f in os.listdir(tmp):
            os.remove(os.path.join(tmp, f))
        os.rmdir(tmp)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
