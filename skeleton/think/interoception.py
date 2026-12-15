# -*- coding: utf-8 -*-
"""interoception.py —— 身体内感受：把可测的身体/运行状态翻成感受增量。

为什么需要它：
  只有“推演结果好不好”的评价，还只是一个打分器；
  一个个体要有**身体感**：电量低会不舒服、过热会紧张、错误变多会烦躁。

做法（只读、精确分数、不猜）：
  · 身体账本：think/selfhood_book.json 的 body（battery/temp_c/wear）；
    没有这本账就说“没有身体传感器”，不拿默认值冒充真实电量；
  · 运行遥测：desktop/_pet.log 最近错误数、_levels.log 最近麦克风峰值；
  · 输出 {dv, da, needs, notes}，交给 mood.feel() 叠加。

边界：
  · 不产生执行动作（不会自己跑去充电/降温），只改心情和措辞；
  · 没有传感器就不编，notes 里明说。
"""
import os
import time
from fractions import Fraction

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)


def _fr(x):
    try:
        return Fraction(str(x))
    except Exception:
        return Fraction(0)


def read_body(state=None):
    """→ {battery,temp_c,wear} 或 {}（没有身体账本）。"""
    if state is None:
        try:
            import selfhood
            state = selfhood.load()
        except Exception:
            return {}
    body = (state or {}).get("body") or {}
    if not body:
        return {}
    out = {}
    for k in ("battery", "temp_c", "wear"):
        if k in body:
            out[k] = body[k]
    return out


def read_telemetry(pet_log=None, levels_log=None, tail=80, fresh=600):
    """→ {errors, mic_peak}；只读最近 tail 行，且只认 fresh 秒内写过的日志。

    旧日志里的历史错误不能一直让心情变差——那是“过去”，不是“现在”。
    """
    out = {}
    p = pet_log or os.path.join(_ROOT, "desktop", "_pet.log")
    try:
        if time.time() - os.path.getmtime(p) <= fresh:
            with open(p, encoding="utf-8", errors="ignore") as fh:
                lines = fh.readlines()[-tail:]
            out["errors"] = sum(1 for ln in lines
                                if ("Error:" in ln or "Exception:" in ln
                                    or "失败" in ln))
        else:
            out["errors"] = 0
    except Exception:
        pass
    q = levels_log or os.path.join(_ROOT, "desktop", "_levels.log")
    try:
        with open(q, encoding="utf-8", errors="ignore") as fh:
            last = fh.readlines()[-1] if fh else ""
        for part in last.split("\t"):
            if part.startswith("peak="):
                out["mic_peak"] = float(part.split("=", 1)[1])
    except Exception:
        pass
    return out


def affect(body=None, telemetry=None):
    """→ {dv, da, needs, notes}。没有信号就中性和明说。"""
    body = body if body is not None else read_body()
    tel = telemetry if telemetry is not None else read_telemetry()
    dv, da = Fraction(0), Fraction(0)
    needs, notes = [], []

    if body:
        b = _fr(body.get("battery", 1))
        t = _fr(body.get("temp_c", 36))
        w = _fr(body.get("wear", 0))
        if b <= Fraction(1, 5):
            dv -= Fraction(1, 10)
            needs.append("电量低，想充电")
        elif b <= Fraction(2, 5):
            dv -= Fraction(1, 20)
            needs.append("电量偏低")
        if t >= 45:
            dv -= Fraction(1, 5)
            da += Fraction(1, 10)
            needs.append("温度高，想降温")
        if w >= Fraction(1, 2):
            dv -= Fraction(1, 10)
            needs.append("磨损大，想检修")
        notes.append(f"身体账：电 {b:.2f} 温 {t:.0f} 磨 {w:.2f}")
    else:
        notes.append("没有身体传感器（selfhood_book 不存在），不编电量")

    err = tel.get("errors")
    if err is not None:
        if err >= 5:
            dv -= Fraction(1, 10)
            da += Fraction(1, 20)
            needs.append(f"最近错误 {err} 条，想排错")
        notes.append(f"最近错误 {err} 条")

    if not body and err is None:
        return {"dv": "0", "da": "0", "needs": needs, "notes": notes}
    if not needs:
        dv += Fraction(1, 50)          # 身体/运行正常：轻微正向底色
        notes.append("身体与运行正常")
    return {"dv": str(dv), "da": str(da), "needs": needs, "notes": notes}


def demonstrate():
    print("== 身体内感受：八题（判据考前冻结） ==")
    ok = []

    a1 = affect(body={"battery": "1/5", "temp_c": "36", "wear": "0"},
                telemetry={})
    ok.append(_fr(a1["dv"]) < 0 and any("电" in n for n in a1["needs"]))
    print(f"① 低电量 → dv={a1['dv']}，{a1['needs']}")

    a2 = affect(body={"battery": "4/5", "temp_c": "48", "wear": "0"},
                telemetry={})
    ok.append(_fr(a2["dv"]) < 0 and _fr(a2["da"]) > 0
              and any("降温" in n for n in a2["needs"]))
    print(f"② 过热 → dv={a2['dv']} da={a2['da']}，{a2['needs']}")

    a3 = affect(body={"battery": "4/5", "temp_c": "36", "wear": "3/5"},
                telemetry={})
    ok.append(_fr(a3["dv"]) < 0 and any("检修" in n for n in a3["needs"]))
    print(f"③ 磨损 → dv={a3['dv']}，{a3['needs']}")

    a4 = affect(body={"battery": "4/5", "temp_c": "36", "wear": "0"},
                telemetry={"errors": 9})
    ok.append(_fr(a4["dv"]) < 0 and any("排错" in n for n in a4["needs"]))
    print(f"④ 错误多 → dv={a4['dv']}，{a4['needs']}")

    a5 = affect(body={"battery": "4/5", "temp_c": "36", "wear": "0"},
                telemetry={"errors": 0})
    ok.append(_fr(a5["dv"]) > 0 and not a5["needs"])
    print(f"⑤ 一切正常 → dv={a5['dv']}（轻微正向）")

    a6 = affect(body={}, telemetry={})
    ok.append(a6["dv"] == "0" and any("没有身体传感器" in n for n in a6["notes"]))
    print(f"⑥ 无传感器 → 中性，{a6['notes'][0]}")

    ok.append(_fr(a1["dv"]) > -Fraction(1, 2)
              and _fr(a2["dv"]) > -Fraction(1, 2))
    print("⑦ 边界 → 单次增量有界，不会情绪爆炸")

    ok.append("不编电量" in a6["notes"][0])
    print("⑧ 诚实 → 没数据就明说，不拿默认值冒充")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
