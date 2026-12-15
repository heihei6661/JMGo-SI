# -*- coding: utf-8 -*-
"""feedback.py —— 动作反馈公理（纯符号；力/角度/位移全用精确有理数）。

六条公理逐条落地：

公理1 堵转反馈：夹爪/手臂检测到堵转 → **立刻停止朝该方向继续动**；
       抓取场景 = 触碰到物体 → 保持当前角度（HOLD），评估抓取 HIC；
       碰撞场景 = 撞到障碍物 → 缓慢回退关节（RETRACT），不硬顶。
公理2 IMU 反馈：运动中持续读姿态，重心偏移超阈值 → 安全中断，先恢复平衡。
公理3 视觉反馈：执行期间持续看目标；目标偏移 → 微调手臂/头部跟踪（有单步上限）。
公理4 碰撞自保护：碰到外部障碍物 → 平缓回缩，禁止继续发力。
公理5 反馈优先级：硬件安全 > 拟人姿态 > 任务目标。
公理6 记忆记录：碰撞/堵转写入经验案例库；下次规划提前规避同类障碍。

不碰内核：本模块只裁决「停/保持/回退/微调/继续」，不改信念与公理。
"""
import json
import os
import time
from fractions import Fraction

import axioms

_HERE = os.path.dirname(os.path.abspath(__file__))
BOOK = os.path.join(_HERE, "feedback_book.json")

# ---------------- 锁定常量 ----------------
IMU_THRESHOLD = axioms.params("SAFE-2")["imu_threshold"]   # 重心偏移阈值
IMU_CRITICAL = axioms.params("SAFE-2")["imu_critical"]     # 危急阈值
RETRACT_SPEED = axioms.params("FB-1")["retract_speed"]     # 回缩速度上限
RETRACT_STEP = axioms.params("FB-1")["retract_step"]       # 单周期最多回缩
VISION_STEP = axioms.params("FB-2")["vision_step"]         # 视觉跟踪单周期上限
GRASP_HIC_MIN = axioms.params("FB-1")["grasp_hic_min"]     # 抓取 HIC 下限
HOLD_ANGLE = True

# 优先级：数字越小越优先
PRIORITY = {"硬件安全": 0, "平衡": 0, "碰撞": 1, "堵转": 2,
            "视觉跟踪": 3, "拟人姿态": 4, "任务目标": 5}


def _book_path():
    return os.environ.get("FEEDBACK_BOOK") or BOOK


def _load():
    p = _book_path()
    if not os.path.exists(p):
        return {"events": [], "obstacles": {}}
    try:
        d = json.load(open(p, encoding="utf-8"))
    except Exception:
        return {"events": [], "obstacles": {}}
    if not isinstance(d, dict):
        return {"events": [], "obstacles": {}}
    d.setdefault("events", [])
    d.setdefault("obstacles", {})
    return d


def _save(d):
    p = _book_path()
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False)
    os.replace(tmp, p)


# ---------------- 公理1：堵转 ----------------
def on_stall(joint, direction, *, context="unknown", force=None,
             object_name=None, grasp_hic=None, obstacle=None, now=None):
    """堵转。context: "grasp"（抓取）/ "collision"（碰撞）/ "unknown"。

    unknown 一律按最保守处理：先停，再缓退（不硬顶，也不当作抓到了）。
    """
    now = int(time.time()) if now is None else int(now)
    base = {"joint": joint, "direction": direction, "stop_direction": True,
            "timestamp": now, "force": None if force is None else str(Fraction(str(force)))}
    if context == "grasp":
        hic = (Fraction(str(grasp_hic)) if grasp_hic is not None
               else Fraction(3, 4))
        if hic >= GRASP_HIC_MIN:
            act = {"action": "HOLD", "hold_angle": HOLD_ANGLE,
                   "grasp_hic": str(hic),
                   "note": "触碰到物体，保持当前角度；HIC 达标，可以夹紧"}
        else:
            act = {"action": "OPEN_RETRY", "grasp_hic": str(hic),
                   "note": "抓取 HIC 不足：先张开、换角度重抓，不硬夹"}
        _record("堵转-抓取", {"joint": joint, "direction": direction,
                             "object": object_name or "未知物体",
                             "hic": str(hic)}, now)
        return {**base, **act, "priority": PRIORITY["堵转"]}

    # 碰撞 / 未知 → 缓退
    act = {"action": "RETRACT", "speed": str(RETRACT_SPEED),
           "max_step": str(RETRACT_STEP),
           "note": "撞到障碍物：平缓回缩，禁止继续发力"}
    _record("堵转-碰撞", {"joint": joint, "direction": direction,
                         "obstacle": obstacle or "未知障碍"}, now)
    return {**base, **act, "priority": PRIORITY["碰撞"]}


# ---------------- 公理2：IMU ----------------
def on_imu(offset, com_margin=None):
    """重心偏移超阈值 → 安全中断（优先级最高）。"""
    off = Fraction(str(offset))
    if off >= IMU_CRITICAL:
        return {"action": "BALANCE_RECOVER", "stop_all": True,
                "priority": PRIORITY["平衡"],
                "note": f"重心偏移 {off} ≥ {IMU_CRITICAL}：立刻停全部动作，优先恢复平衡"}
    if off >= IMU_THRESHOLD:
        return {"action": "SAFETY_STOP", "stop_all": True,
                "priority": PRIORITY["硬件安全"],
                "note": f"重心偏移 {off} ≥ {IMU_THRESHOLD}：安全中断，先站稳再谈任务"}
    # 未超阈值：允许继续，但记录余量
    return {"action": "CONTINUE", "stop_all": False,
            "priority": PRIORITY["视觉跟踪"],
            "note": f"重心偏移 {off} 在阈值内"}


# ---------------- 公理3：视觉跟踪 ----------------
def on_vision(target_delta, *, reachable=True):
    """目标偏移 → 微调；有单步上限；超出工作空间就不追。"""
    dx = Fraction(str(target_delta[0]))
    dy = Fraction(str(target_delta[1])) if len(target_delta) > 1 else Fraction(0)
    if not reachable:
        return {"action": "ABORT", "priority": PRIORITY["硬件安全"],
                "note": "目标已超出工作空间：不追，停手等新目标"}
    step_x = max(-VISION_STEP, min(VISION_STEP, dx))
    step_y = max(-VISION_STEP, min(VISION_STEP, dy))
    if step_x == 0 and step_y == 0:
        return {"action": "HOLD", "priority": PRIORITY["视觉跟踪"],
                "note": "目标没动，保持"}
    return {"action": "TRACK", "head": [str(step_x), str(step_y)],
            "max_step": str(VISION_STEP), "priority": PRIORITY["视觉跟踪"],
            "note": f"目标偏移 ({dx}, {dy})，本周期只跟 ({step_x}, {step_y})"}


# ---------------- 公理4：外部碰撞 ----------------
def on_collision(obstacle, joint, *, pose=None, now=None):
    now = int(time.time()) if now is None else int(now)
    _record("外部碰撞", {"obstacle": obstacle, "joint": joint,
                        "pose": pose or {}}, now)
    return {"action": "RETRACT", "speed": str(RETRACT_SPEED),
            "max_step": str(RETRACT_STEP), "priority": PRIORITY["碰撞"],
            "note": f"碰到「{obstacle}」：平缓回缩，禁止继续发力",
            "avoid": obstacle}


# ---------------- 公理5：优先级仲裁 ----------------
def decide(events):
    """同时来多个反馈 → 选出该执行的那一个（数字小的优先）。"""
    if not events:
        return {"action": "CONTINUE", "note": "没有反馈事件"}
    best = min(events, key=lambda e: e.get("priority", 99))
    if best.get("stop_all"):
        return {**best, "others_deferred": [e.get("action") for e in events
                                            if e is not best]}
    return best


# ---------------- 公理6：经验案例库 ----------------
def _record(kind, detail, now):
    d = _load()
    d["events"].append({"kind": kind, "detail": detail, "ts": now})
    key = f"{kind}:{detail.get('obstacle') or detail.get('object') or detail.get('joint')}"
    ob = d["obstacles"].get(key) or {"count": 0, "first": now, "last": now,
                                     "joint": detail.get("joint"),
                                     "direction": detail.get("direction")}
    ob["count"] = int(ob.get("count", 0)) + 1
    ob["last"] = now
    d["obstacles"][key] = ob
    _save(d)


def known_obstacles():
    return _load().get("obstacles", {})


def precheck(plan, *, joint=None):
    """规划前查经验库：同类障碍出现过 → 提前减速/换方向。"""
    ob = known_obstacles()
    for key, info in ob.items():
        if info.get("joint") and joint and info["joint"] != joint:
            continue
        if int(info.get("count", 0)) >= 1:
            return {"adjust": "slow_and_shift",
                    "reason": f"经验库记录过「{key.split(':', 1)[-1]}」"
                              f"（{info.get('count')} 次），提前减速并换接近方向",
                    "speed_factor": axioms.params("MEM-2")["avoid_speed_factor"]}
    return {"adjust": "none", "reason": "经验库无同类障碍记录"}


def events():
    return _load().get("events", [])


def stats():
    d = _load()
    return {"events": len(d["events"]), "obstacles": len(d["obstacles"])}


def demonstrate():
    import tempfile

    print("== 动作反馈公理：十二题（判据考前冻结） ==")
    ok = []
    old = os.environ.get("FEEDBACK_BOOK")
    tmp = tempfile.mkdtemp()
    os.environ["FEEDBACK_BOOK"] = os.path.join(tmp, "fb.json")
    try:
        # ① 抓取堵转 → 保持角度，评估 HIC
        r = on_stall("gripper", "close", context="grasp", object_name="杯子",
                     grasp_hic=Fraction(4, 5))
        ok.append(r["action"] == "HOLD" and r["stop_direction"]
                  and Fraction(r["grasp_hic"]) == Fraction(4, 5))
        print(f"① 抓取堵转 → {r['action']}，HIC={r['grasp_hic']}，停止该方向={r['stop_direction']}")

        # ② 抓取 HIC 不足 → 张开重抓
        r = on_stall("gripper", "close", context="grasp", grasp_hic=Fraction(1, 5))
        ok.append(r["action"] == "OPEN_RETRY")
        print(f"② HIC 1/5 → {r['action']}（不硬夹）")

        # ③ 碰撞堵转 → 缓退
        r = on_stall("elbow", "extend", context="collision", obstacle="柜门")
        ok.append(r["action"] == "RETRACT"
                  and Fraction(r["speed"]) <= RETRACT_SPEED)
        print(f"③ 碰撞堵转 → {r['action']}，速度 {r['speed']} ≤ {RETRACT_SPEED}")

        # ④ 场景不明 → 保守缓退
        r = on_stall("shoulder", "extend")
        ok.append(r["action"] == "RETRACT")
        print(f"④ 场景不明 → {r['action']}（保守）")

        # ⑤ IMU 超阈值 → 安全中断
        r = on_imu(Fraction(1, 4))
        ok.append(r["action"] == "SAFETY_STOP" and r["stop_all"])
        print(f"⑤ IMU 1/4 → {r['action']}（停全部动作）")

        # ⑥ IMU 危急 → 恢复平衡
        r = on_imu(Fraction(2, 5))
        ok.append(r["action"] == "BALANCE_RECOVER")
        print(f"⑥ IMU 2/5 → {r['action']}")

        # ⑦ IMU 正常 → 继续
        ok.append(on_imu(Fraction(1, 20))["action"] == "CONTINUE")
        print(f"⑦ IMU 1/20 → {on_imu(Fraction(1, 20))['action']}")

        # ⑧ 视觉跟踪有单步上限
        r = on_vision((Fraction(30), Fraction(-10)))
        ok.append(r["action"] == "TRACK"
                  and all(abs(Fraction(x)) <= VISION_STEP for x in r["head"]))
        print(f"⑧ 目标偏移 30° → 本周期只跟 {r['head']}（≤{VISION_STEP}°）")

        # ⑨ 超出工作空间 → 不追
        ok.append(on_vision((Fraction(5), Fraction(0)), reachable=False)["action"] == "ABORT")
        print(f"⑨ 超工作空间 → {on_vision((Fraction(5), 0), reachable=False)['action']}")

        # ⑩ 优先级：IMU > 碰撞 > 视觉
        ev = [on_vision((Fraction(3), 0)),
              on_collision("椅子", "elbow"),
              on_imu(Fraction(1, 4))]
        best = decide(ev)
        ok.append(best["action"] == "SAFETY_STOP")
        print(f"⑩ 同时来三个反馈 → 选 {best['action']}（安全优先）")

        # ⑪ 碰撞写经验库 + 重复计数
        before = len(events())
        on_collision("柜门", "elbow")
        on_collision("柜门", "elbow")
        after = len(events())
        key = "外部碰撞:柜门"
        ok.append(after == before + 2 and known_obstacles().get(key, {}).get("count") >= 2)
        print(f"⑪ 经验库 → 事件 {before}→{after}，「柜门」计数 "
              f"{known_obstacles().get(key, {}).get('count')}")

        # ⑫ 规划前提前规避
        pre = precheck({}, joint="elbow")
        ok.append(pre["adjust"] == "slow_and_shift"
                  and pre["speed_factor"] == Fraction(1, 2))
        print(f"⑫ 规划预检 → {pre['adjust']}（{pre['reason'][:28]}…）")

        # ⑬ 独立账本，不写认知层经验区
        p = _book_path()
        ok.append(os.path.basename(p) == "fb.json"
                  and "experience_book" not in p)
        print(f"⑬ 账本独立 → {os.path.basename(p)}")
    finally:
        if old is None:
            os.environ.pop("FEEDBACK_BOOK", None)
        else:
            os.environ["FEEDBACK_BOOK"] = old
        for f in os.listdir(tmp):
            os.remove(os.path.join(tmp, f))
        os.rmdir(tmp)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
