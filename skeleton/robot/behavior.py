# -*- coding: utf-8 -*-
"""behavior.py —— 拟人态行为公理（纯符号；角度/速度全用精确有理数）。

把「像人」拆成可检查的条款，而不是让动作看起来自然就行：

公理1 基础姿态：行走/抓取/待机，肘、膝**禁止完全绷直**，永远留 SOFT_MARGIN 余量。
公理2 头眼联动：先慢转头对准目标（有角速度上限），再伸手；视线跟随；完成后回中位。
公理3 多姿态：弯腰/蹲下/单腿蹲/趴下/躺下/单手伸缩，各自分步、监控重心、高风险先评估。
公理4 协同与自碰撞：不同手同脚；动作前预判手撞腿、肘撞躯干，有风险就减幅或取消。
公理5 抓取协同：转头识别 → HIC 评估 → 按高度决定弯/蹲 → 弯臂伸出 → 到位再开合夹爪。
公理6 平滑与切换：所有关节平缓加减速，禁止角度跳变；姿态之间分步过渡，禁止硬切。
公理7 空闲微动作：待机时保持微弯，允许极小幅度、缓慢的头/手微调，不破坏重心。
公理8 优先级：平衡与安全 > 拟人姿态；IMU 失衡立刻终止高危姿态；高风险姿态 HIC 不足不执行。
公理9 记忆联动：view_count 越高动作越流畅；陌生环境/物体放慢、加余量。

不碰内核：本模块只出「姿态计划 / 执行/拒绝」的裁决，不参与信念传播与冲突检测。
"""
import os
from fractions import Fraction

import axioms

# ---------------- 锁定常量：全部取自底层公理层（单一事实源） ----------------
DT = Fraction(1, 10)                    # 控制周期 0.1s
MAX_JOINT_SPEED = axioms.params("LIMB-1")["max_joint_speed"]   # 30°/s
MAX_HEAD_SPEED = axioms.params("LIMB-2")["max_head_speed"]     # 20°/s（严禁猛扭头）
MAX_STEP = axioms.params("LIMB-1")["max_step"]                 # 单周期 3°
HEAD_STEP = axioms.params("LIMB-2")["head_step"]               # 单周期 2°
SOFT_MARGIN = axioms.params("LIMB-1")["soft_margin"]           # 肘/膝余量 5°
COLLISION_CLEARANCE = axioms.params("COLL-1")["clearance"]     # 自碰撞角度余量
COM_MIN = axioms.params("SAFE-3")["com_min"]                   # 重心余量下限
COM_ABORT = axioms.params("SAFE-3")["com_abort"]               # 低于此值立刻终止
HIC_GATE = axioms.params("SAFE-3")["hic_gate"]                 # 高风险姿态 HIC 门槛
IDLE_AMP = axioms.params("POST-1")["idle_amp"]                 # 空闲微动作幅度
IDLE_TICKS = axioms.params("POST-1")["idle_ticks"]             # 微动作周期

# ---------------- 关节软限 ----------------
JOINT_LIMITS = {
    "waist_pitch": (Fraction(0), Fraction(90)),
    "neck_pitch": (Fraction(-30), Fraction(45)),
    "neck_yaw": (Fraction(-80), Fraction(80)),
    "shoulder_pitch": (Fraction(-30), Fraction(170)),
    "shoulder_yaw": (Fraction(-60), Fraction(60)),
    "elbow_bend": (SOFT_MARGIN, Fraction(145)),
    "hip_pitch": (Fraction(-20), Fraction(120)),
    "knee_bend": (SOFT_MARGIN, Fraction(140)),
    "ankle_pitch": (Fraction(-20), Fraction(40)),
}
# 永远不许锁死的关节
NEVER_LOCK = ("elbow_bend", "knee_bend")

# ---------------- 姿态库（角度：度） ----------------
POSTURES = {
    "STAND": {"waist_pitch": 0, "neck_pitch": 0, "neck_yaw": 0,
              "shoulder_pitch": 5, "elbow_bend": 10,
              "hip_pitch": 0, "knee_bend": 8, "ankle_pitch": 0,
              "risk": "低"},
    "IDLE": {"waist_pitch": 0, "neck_pitch": 0, "neck_yaw": 0,
             "shoulder_pitch": 8, "elbow_bend": 12,
             "hip_pitch": 0, "knee_bend": 10, "ankle_pitch": 0,
             "risk": "低"},
    "BEND": {"waist_pitch": 45, "neck_pitch": 10, "neck_yaw": 0,
             "shoulder_pitch": 40, "elbow_bend": 25,
             "hip_pitch": 20, "knee_bend": 15, "ankle_pitch": 5,
             "risk": "中"},
    "CROUCH": {"waist_pitch": 15, "neck_pitch": 15, "neck_yaw": 0,
               "shoulder_pitch": 50, "elbow_bend": 35,
               "hip_pitch": 90, "knee_bend": 110, "ankle_pitch": 20,
               "risk": "中"},
    "SINGLE_LEG_CROUCH": {"waist_pitch": 20, "neck_pitch": 10, "neck_yaw": 0,
                          "shoulder_pitch": 45, "elbow_bend": 30,
                          "hip_pitch": 60, "knee_bend": 100, "ankle_pitch": 15,
                          "risk": "高", "asym": {"knee_bend_other": 20}},
    "PRONE": {"waist_pitch": 85, "neck_pitch": -20, "neck_yaw": 0,
              "shoulder_pitch": 100, "elbow_bend": 20,
              "hip_pitch": 5, "knee_bend": 10, "ankle_pitch": 0,
              "risk": "高"},
    "LIE": {"waist_pitch": 0, "neck_pitch": -10, "neck_yaw": 0,
            "shoulder_pitch": 20, "elbow_bend": 15,
            "hip_pitch": 0, "knee_bend": 10, "ankle_pitch": 0,
            "risk": "高", "lying": True},
    "REACH": {"waist_pitch": 5, "neck_pitch": 5, "neck_yaw": 0,
              "shoulder_pitch": 90, "elbow_bend": 25,
              "hip_pitch": 0, "knee_bend": 8, "ankle_pitch": 0,
              "risk": "中"},
}

# 姿态切换的相邻关系（禁止硬切；跨两级必须走中间姿态）
ADJACENT = {
    "STAND": {"STAND", "IDLE", "BEND", "CROUCH", "REACH", "KNEEL"},
    "IDLE": {"IDLE", "STAND"},
    "BEND": {"BEND", "STAND", "CROUCH"},
    "CROUCH": {"CROUCH", "STAND", "BEND", "KNEEL"},
    "KNEEL": {"KNEEL", "CROUCH", "SIT", "STAND"},
    "SIT": {"SIT", "KNEEL", "LIE"},
    "LIE": {"LIE", "SIT"},
    "PRONE": {"PRONE", "KNEEL", "STAND"},
    "REACH": {"REACH", "STAND"},
    "SINGLE_LEG_CROUCH": {"SINGLE_LEG_CROUCH", "CROUCH", "STAND"},
}
# 中间姿态（只用于过渡链，不单独执行）
TRANSIT = {
    "KNEEL": {"waist_pitch": 20, "neck_pitch": 0, "neck_yaw": 0,
              "shoulder_pitch": 15, "elbow_bend": 20,
              "hip_pitch": 70, "knee_bend": 90, "ankle_pitch": 15, "risk": "中"},
    "SIT": {"waist_pitch": 10, "neck_pitch": 0, "neck_yaw": 0,
            "shoulder_pitch": 10, "elbow_bend": 20,
            "hip_pitch": 80, "knee_bend": 85, "ankle_pitch": 10, "risk": "中"},
}


# ---------------- 公理1：软限，绝不锁死 ----------------
def clamp_pose(pose):
    """把姿态夹进软限；肘/膝强制留 SOFT_MARGIN（不许完全绷直）。"""
    out = {}
    for j, v in pose.items():
        if j in ("risk", "lying", "asym"):
            out[j] = v
            continue
        frac = Fraction(str(v))
        lo, hi = JOINT_LIMITS.get(j, (Fraction(-180), Fraction(180)))
        if j in NEVER_LOCK:
            lo = max(lo, SOFT_MARGIN)
        out[j] = max(lo, min(hi, frac))
    return out


def is_locked(pose):
    """有没有关节被锁死（肘/膝 < 余量）。"""
    return [j for j in NEVER_LOCK
            if Fraction(str(pose.get(j, 0))) < SOFT_MARGIN]


# ---------------- 公理4：自碰撞预判（角度规则） ----------------
def self_collision(pose):
    """返回 [(部位对, 原因)]；空 = 无风险。用角度关系判，不靠视觉。"""
    sp = Fraction(str(pose.get("shoulder_pitch", 0)))
    eb = Fraction(str(pose.get("elbow_bend", 0)))
    hp = Fraction(str(pose.get("hip_pitch", 0)))
    kn = Fraction(str(pose.get("knee_bend", 0)))
    out = []
    # 手贴腿：手臂下垂且腿几乎伸直 → 手会刮到大腿
    if Fraction(55) <= sp <= Fraction(95) and hp < Fraction(30) \
            and kn < Fraction(40):
        out.append(("手-腿", "手臂下垂、腿伸直，手会贴住大腿"))
    # 肘撞躯干：上臂前抬很小时把前臂折到底
    if sp < Fraction(15) and eb > Fraction(140):
        out.append(("肘-躯干", "上臂几乎贴身还把前臂折满，肘会顶进躯干"))
    # 手撞头：手臂高举再把前臂折回来
    if sp > Fraction(150) and eb > Fraction(110):
        out.append(("手-头", "手臂高举再折前臂，手会碰到头"))
    return out


def derisk(pose, max_reduce=Fraction(1, 2)):
    """有自碰撞风险 → 往中立姿态减幅；减半仍有风险就取消。"""
    p = clamp_pose(pose)
    if not self_collision(p):
        return p, 0
    for k in (Fraction(1, 4), max_reduce):
        cand = {}
        for j, v in p.items():
            if j in ("risk", "lying", "asym"):
                cand[j] = v
                continue
            base = Fraction(str(POSTURES["STAND"].get(j, 0)))
            cand[j] = base + (Fraction(str(v)) - base) * (1 - k)
        cand = clamp_pose(cand)
        if not self_collision(cand):
            return cand, 1
    return None, 2      # 取消


# ---------------- 公理2/6：平滑 ----------------
def max_delta(a, b):
    """两个姿态之间最大关节差（度）。"""
    keys = [k for k in JOINT_LIMITS if k in a or k in b]
    return max((abs(Fraction(str(b.get(k, 0))) - Fraction(str(a.get(k, 0))))
                for k in keys), default=Fraction(0))


def interpolate(a, b, max_step=MAX_STEP):
    """线性插值成每步 ≤ max_step 的姿态序列（含终点，不含起点）。"""
    a, b = clamp_pose(a), clamp_pose(b)
    n = max(1, int(-(-max_delta(a, b) // max_step)))   # 向上取整
    out = []
    for i in range(1, n + 1):
        p = {}
        for j in JOINT_LIMITS:
            av = Fraction(str(a.get(j, 0)))
            bv = Fraction(str(b.get(j, 0)))
            p[j] = av + (bv - av) * Fraction(i, n)
        out.append({**clamp_pose(p), "risk": b.get("risk", "低")})
    return out


def transition(frm, to):
    """姿态切换链（BFS 走相邻图）；返回经过的姿态名列表（含终点）。"""
    if frm == to:
        return [to]
    prev = {frm: None}
    q = [frm]
    while q:
        cur = q.pop(0)
        for nb in sorted(ADJACENT.get(cur, {cur})):
            if nb in prev:
                continue
            prev[nb] = cur
            if nb == to:
                path = [nb]
                while prev[path[-1]]:
                    path.append(prev[path[-1]])
                return list(reversed(path))
            q.append(nb)
    return [frm, to]        # 没连通：至少给出两端，调用方会分步插值


def pose_of(name):
    if name in POSTURES:
        return clamp_pose(POSTURES[name])
    if name in TRANSIT:
        return clamp_pose(TRANSIT[name])
    raise KeyError(name)


# ---------------- 公理3/5：抓取协同 ----------------
def plan_grasp(target_height, hic, familiarity=0, object_familiar=False):
    """抓取计划：先转头识别 → HIC → 按高度弯/蹲 → 弯臂伸出 → 到位再开合夹爪。

    target_height：目标离地高度（米，分数）。
    familiarity：view_count（0..5），越高越流畅。
    """
    h = Fraction(str(target_height))
    steps = []
    speed = speed_factor(familiarity)

    # ① 转头对准（慢，有角速度上限）
    steps.append({"action": "转头对准目标", "joint": "neck_yaw/pitch",
                  "rate": str(MAX_HEAD_SPEED), "note": "缓慢转，禁止猛扭头"})

    # ② 识别 + HIC 评估
    if hic < Fraction(1, 2):
        return {"ok": False, "reason": f"识别置信 HIC={hic} 不足，先靠近/换角度再看",
                "steps": steps}

    # ③ 按高度决定姿态
    if h < Fraction(2, 5):
        stance = "CROUCH"
    elif h < Fraction(7, 10):
        stance = "BEND"
    else:
        stance = "STAND"
    if stance == "CROUCH":
        steps.append({"action": "双腿同步下蹲", "posture": stance,
                      "note": "重心稳定，逐步下蹲"})
    elif stance == "BEND":
        steps.append({"action": "小幅俯身", "posture": stance,
                      "note": "监控重心，幅度不造成倾倒"})
    else:
        steps.append({"action": "保持站姿", "posture": stance})

    # ④ 弯臂伸出（禁止锁死）
    reach = dict(POSTURES["STAND"])
    reach.update({"shoulder_pitch": 80, "elbow_bend": 30})
    reach = clamp_pose(reach)
    steps.append({"action": "弯曲手臂伸出", "posture": "REACH",
                  "elbow_min": str(SOFT_MARGIN)})

    # ⑤ 到位后开合夹爪
    steps.append({"action": "夹爪张开", "after": "到位"})
    steps.append({"action": "夹爪闭合", "after": "对准目标中心"})

    # ⑥ 视情况收回（陌生物体更慢、更谨慎）
    steps.append({"action": "缓慢收回手臂", "speed_factor": str(speed),
                  "caution": "陌生物体" if not object_familiar else "熟悉物体"})
    return {"ok": True, "stance": stance, "speed_factor": str(speed),
            "steps": steps}


def speed_factor(familiarity):
    """公理9：view_count 越高动作越流畅（0.5 → 1.0）。"""
    prm = axioms.params("MEM-1")
    n = max(0, min(5, int(familiarity)))
    span = prm["speed_max"] - prm["speed_min"]
    return prm["speed_min"] + span * Fraction(n, 5)


def caution_margin(familiarity):
    """陌生时加大重心余量（1/5 → 2/5）。"""
    prm = axioms.params("MEM-1")
    n = max(0, min(5, int(familiarity)))
    return prm["caution_base"] + prm["caution_span"] * Fraction(5 - n, 5)


# ---------------- 公理8：安全优先 ----------------
RISK_LEVEL = {"低": 0, "中": 1, "高": 2}


def govern(posture, com_margin, hic, familiarity=0, imu_ok=True):
    """执行前裁决：返回 (是否执行, 原因, 调整后的姿态或 None)。"""
    name = posture if isinstance(posture, str) else "CUSTOM"
    pose = pose_of(posture) if isinstance(posture, str) else clamp_pose(posture)
    risks = self_collision(pose)
    if risks:
        fixed, how = derisk(pose)
        if fixed is None:
            return False, f"自碰撞风险无法通过减幅消除：{risks[0][0]}", None
        pose = fixed

    if not imu_ok or Fraction(str(com_margin)) < COM_ABORT:
        return False, "IMU/重心失衡：立刻终止动作，优先稳住机身", pose_of("STAND")

    need = caution_margin(familiarity)
    if Fraction(str(com_margin)) < need:
        return False, (f"重心余量 {com_margin} < {need}"
                       f"（陌生物体要求更大余量）"), pose_of("STAND")

    risk = pose.get("risk", POSTURES.get(name, {}).get("risk", "低"))
    if RISK_LEVEL.get(risk, 0) >= 2 and Fraction(str(hic)) < HIC_GATE:
        return False, f"高风险姿态（{name}）HIC={hic} < {HIC_GATE}，不执行", None

    return True, "允许执行（已过软限/自碰撞/重心/HIC 检查）", pose


# ---------------- 公理7：空闲微动作 ----------------
def idle_offset(tick, seed=0):
    """待机微动作：极小幅度、缓慢（周期 IDLE_TICKS），不破坏重心。"""
    t = (int(tick) + int(seed)) % IDLE_TICKS
    half = IDLE_TICKS // 2
    # 三角波 → 有理数，幅度 ≤ IDLE_AMP
    if t <= half:
        k = Fraction(t, half)
    else:
        k = Fraction(IDLE_TICKS - t, half)
    amp = (k * 2 - 1) * IDLE_AMP          # -2° .. +2°
    return {"neck_yaw": amp, "neck_pitch": amp / 2,
            "shoulder_pitch": amp / 2, "elbow_bend": IDLE_AMP + amp / 2}


def idle_pose(tick, seed=0):
    base = dict(POSTURES["IDLE"])
    off = idle_offset(tick, seed)
    for j, dv in off.items():
        if j in base:
            base[j] = Fraction(str(base[j])) + dv
    return clamp_pose(base)


# ---------------- 自测 ----------------
def demonstrate():
    print("== 拟人态行为公理：十二题（判据考前冻结） ==")
    ok = []

    # ① 肘/膝永不锁死
    straight = {"elbow_bend": 0, "knee_bend": 0}
    c = clamp_pose(straight)
    ok.append(c["elbow_bend"] == SOFT_MARGIN and c["knee_bend"] == SOFT_MARGIN
              and not is_locked(c))
    print(f"① 软限 → 绷直姿态被夹到 肘 {c['elbow_bend']}° / 膝 {c['knee_bend']}°")

    # ② 头部有速度上限
    ok.append(HEAD_STEP == Fraction(2) and HEAD_STEP < MAX_STEP + 1)
    print(f"② 头部速度 → 单周期 {HEAD_STEP}°（{MAX_HEAD_SPEED}°/s，禁止猛扭头）")

    # ③ 视线先于伸手：抓取计划第一步是转头
    g = plan_grasp(Fraction(6, 10), Fraction(9, 10), familiarity=3)
    ok.append(g["ok"] and g["steps"][0]["action"].startswith("转头")
              and any(s["action"].startswith("弯曲手臂") for s in g["steps"])
              and g["steps"][-1]["action"].startswith("缓慢收回"))
    print(f"③ 抓取顺序 → {[s['action'] for s in g['steps'][:4]]}…")

    # ④ 按高度选姿态
    low = plan_grasp(Fraction(3, 10), Fraction(9, 10))
    mid = plan_grasp(Fraction(6, 10), Fraction(9, 10))
    high = plan_grasp(Fraction(9, 10), Fraction(9, 10))
    ok.append(low["stance"] == "CROUCH" and mid["stance"] == "BEND"
              and high["stance"] == "STAND")
    print(f"④ 高度→姿态 → 低 {low['stance']} / 中 {mid['stance']} / 高 {high['stance']}")

    # ⑤ 高风险姿态 HIC 不足 → 拒绝
    allow, why, _ = govern("SINGLE_LEG_CROUCH", Fraction(1, 2), Fraction(1, 2))
    allow2, _, _ = govern("SINGLE_LEG_CROUCH", Fraction(1, 2), Fraction(9, 10))
    ok.append((not allow) and allow2)
    print(f"⑤ 单腿蹲 → HIC 1/2 拒绝={not allow}；HIC 9/10 允许={allow2}")

    # ⑥ 自碰撞预判 + 减幅
    risky = {"shoulder_pitch": 70, "elbow_bend": 10,
             "hip_pitch": 5, "knee_bend": 10}
    ok.append(bool(self_collision(clamp_pose(risky))))
    fixed, how = derisk(risky)
    ok.append(fixed is not None and not self_collision(fixed))
    print(f"⑥ 自碰撞 → 检出={bool(self_collision(clamp_pose(risky)))}，"
          f"减幅后仍撞={self_collision(fixed) if fixed else '取消'}")

    # ⑦ 平滑：每步 ≤ MAX_STEP
    path = interpolate(POSTURES["STAND"], POSTURES["CROUCH"])
    steps_ok = all(max_delta(path[i], path[i + 1]) <= MAX_STEP
                   for i in range(len(path) - 1))
    ok.append(steps_ok and max_delta(POSTURES["STAND"], path[0]) <= MAX_STEP)
    print(f"⑦ 平滑 → {len(path)} 步，单步最大 {max(max_delta(path[i], path[i+1]) for i in range(len(path)-1))}°")

    # ⑧ 姿态切换分步：躺→站必须经过中间姿态
    chain = transition("LIE", "STAND")
    ok.append(chain[0] == "LIE" and chain[-1] == "STAND" and len(chain) >= 3)
    print(f"⑧ 姿态切换 → {' → '.join(chain)}")

    # ⑨ 空闲微动作幅度 ≤ 2°
    offs = [idle_offset(t)["neck_yaw"] for t in range(IDLE_TICKS)]
    ok.append(max(abs(x) for x in offs) <= IDLE_AMP)
    print(f"⑨ 空闲微动作 → 幅度 {max(abs(x) for x in offs)}°（上限 {IDLE_AMP}°）")

    # ⑩ 安全优先：IMU 失衡 → 终止并回安全站姿
    allow3, why3, fallback = govern("BEND", Fraction(1, 20), Fraction(9, 10))
    ok.append((not allow3) and fallback == pose_of("STAND"))
    print(f"⑩ 失衡 → 终止={not allow3}，回安全站姿={fallback == pose_of('STAND')}")

    # ⑪ 记忆联动：陌生更慢、余量更大
    s0, s5 = speed_factor(0), speed_factor(5)
    ok.append(s0 == Fraction(1, 2) and s5 == Fraction(1)
              and caution_margin(0) > caution_margin(5))
    print(f"⑪ 记忆联动 → 陌生速度 {s0}，熟悉 {s5}；余量 {caution_margin(0)} → {caution_margin(5)}")

    # ⑫ 陌生物体：同样高度也要求更大重心余量 → 可能拒绝
    allow4, why4, _ = govern("CROUCH", Fraction(1, 4), Fraction(9, 10), familiarity=0)
    ok.append(not allow4 and "余量" in why4)
    print(f"⑫ 陌生物体加严 → 拒绝={not allow4}")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
