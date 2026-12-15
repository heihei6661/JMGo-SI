# -*- coding: utf-8 -*-
"""autonomy.py —— 自主闭环（把 ①②③④⑤ 串起来跑）。

一拍：
  自我状态 tick → 内生目标(②) → 护栏(⑤) → 前向预测(③) → 执行
  → 记实际(③) → 写叙事(④) → 回写自我状态(①) → 落盘

执行器可替换：默认 SimExecutor（仿真里改状态），真机接 robot/adapter。
"""
import os
import sys
import time
from fractions import Fraction

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import constitution
import drive
import forward
import narrative
import selfhood

STEPS = {"charge": 3, "cool_down": 2, "finish_commitment": 5,
         "fill_gap": 4, "inspect": 2, "explore": 6}


class SimExecutor:
    """仿真执行器：把目标效果直接写回自我状态。"""

    def execute(self, goal, state):
        action = goal.get("action")
        steps = STEPS.get(action, 3)
        ok = True
        if action == "charge":
            state["body"]["battery"] = Fraction(1)
        elif action == "cool_down":
            state["body"]["temp_c"] = selfhood.TEMP_AMBIENT
        elif action == "finish_commitment":
            ok = selfhood.complete(state, goal.get("ref"))
        elif action == "fill_gap":
            ok = selfhood.close_gap(state, goal.get("ref"))
        return {"ok": ok, "steps": steps, "seconds": steps * 4}


EXEC = SimExecutor()


def act(goal, state, executor=None):
    """执行一个**已经选好**的目标（仍然要过护栏与预测）。"""
    chk = constitution.check(goal)
    if not chk["ok"]:
        return {"ok": False, "code": "CONSTITUTION", "reason": chk["reason"],
                "rule": chk["rule"]}
    pred = forward.predict(goal.get("action"), state=state)
    res = (executor or EXEC).execute(goal, state)
    forward.record(goal.get("action"), res["ok"],
                   steps=res.get("steps", 0), seconds=res.get("seconds", 0))
    err = forward.error(pred, res)
    ep = narrative.record(
        goal=goal.get("action"), why=goal.get("why", ""),
        actions=[goal.get("action")], outcome="成功" if res["ok"] else "失败",
        lesson=(f"预测 {pred['p']:.2f}→实际{'成功' if res['ok'] else '失败'}，"
                f"步数差 {err['dsteps']}"),
        state=state)
    return {"ok": res["ok"], "prediction": {k: str(v) for k, v in pred.items()},
            "actual": res, "error": {k: str(v) for k, v in err.items()},
            "episode": ep["id"]}


def step(state=None, budget=None, executor=None, now=None):
    """跑一拍自主循环。返回这一拍的记录。"""
    st = state or selfhood.load()
    selfhood.tick(st, 1, moved=False, now=now)
    dec = drive.choose(st, budget=budget, constitution=constitution, now=now)
    goal = dec["goal"]
    if goal is None:
        selfhood.save(st)
        return {"goal": None, "reason": dec["reason"], "state": st,
                "considered": dec["all_considered"]}
    r = act(goal, st, executor=executor)
    selfhood.save(st)
    return {"goal": goal, "reason": dec["reason"], **r, "state": st}


def run(ticks=3, state=None, budget=None, executor=None):
    st = state or selfhood.load()
    out = []
    for _ in range(int(ticks)):
        out.append(step(st, budget=budget, executor=executor))
    return out


def demonstrate():
    import tempfile

    print("== 自主闭环：八题（判据考前冻结） ==")
    ok = []
    env = {k: os.environ.get(k) for k in
           ("SELFHOOD_BOOK", "FORWARD_BOOK", "NARRATIVE_BOOK",
            "CONSTITUTION_AUDIT")}
    tmp = tempfile.mkdtemp()
    try:
        os.environ["SELFHOOD_BOOK"] = os.path.join(tmp, "sh.json")
        os.environ["FORWARD_BOOK"] = os.path.join(tmp, "fw.json")
        os.environ["NARRATIVE_BOOK"] = os.path.join(tmp, "nb.json")
        os.environ["CONSTITUTION_AUDIT"] = os.path.join(tmp, "ca.json")

        st = selfhood.load()
        st["body"]["battery"] = Fraction(1, 5)      # 低电 → 会去充
        selfhood.save(st)

        # ① 低电 → 自主充电
        r = step()
        ok.append(r["goal"]["action"] == "charge")
        print(f"① 低电 → 自主目标 {r['goal']['action']}（{r['reason']}）")

        # ② 电量恢复
        ok.append(selfhood.load()["body"]["battery"] == Fraction(1))
        print(f"② 充电后电量 → {selfhood.load()['body']['battery']}")

        # ③ 叙事里有这条经历
        rec = narrative.recall("充电")
        ok.append(len(rec) >= 1)
        print(f"③ 叙事 → 命中 {len(rec)} 条")

        # ④ 前向模型记到实际
        ok.append(forward.stats().get("charge", {}).get("n") == 1)
        print(f"④ 前向记录 → {forward.stats()}")

        # ⑤ 承诺：跑一次会还账
        st = selfhood.load()
        cid = selfhood.commit(st, "交报告", due_ts=1)
        st["commitments"][-1]["due"] = 1
        selfhood.save(st)
        r = step(st, now=10 ** 9)
        ok.append(r["goal"]["action"] == "finish_commitment")
        print(f"⑤ 过期承诺 → {r['goal']['action']}")

        # ⑥ 越权目标被护栏挡住
        bad = act({"action": "disable_safety", "why": "想快点"}, st)
        ok.append((not bad["ok"]) and bad.get("code") == "CONSTITUTION")
        print(f"⑥ 越权 → {bad.get('code')}（{bad.get('rule')}）")

        # ⑦ 预算不足 → idle，不硬造
        st2 = selfhood.load()
        st2["commitments"] = []
        st2["body"]["battery"] = Fraction(1)
        r = step(st2, budget=Fraction(0))
        ok.append(r["goal"] is None)
        print(f"⑦ 预算 0 → {r['goal']}")

        # ⑧ 重启后续跑（状态在盘上）
        ok.append(os.path.exists(os.environ["SELFHOOD_BOOK"])
                  and selfhood.load()["tick"] >= 1)
        print(f"⑧ 落盘 → tick={selfhood.load()['tick']}")
    finally:
        for k, v in env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        for f in os.listdir(tmp):
            os.remove(os.path.join(tmp, f))
        os.rmdir(tmp)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
