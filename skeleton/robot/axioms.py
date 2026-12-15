# -*- coding: utf-8 -*-
"""axioms.py —— 机器人底层通用公理层（单一事实源）。

为什么要有这一层：
  拟人态行为、动作反馈、安全停机原本各自带一套阈值（5°、1/5、1/10 m/s…），
  改一处要翻三个文件，还容易漂。这里把**所有机器人公理**集中登记：
  条款、优先级、适用能力、锁定参数，全部精确有理数，一处修改处处生效。

能力（capabilities）决定公理适用范围：
  wheels / legs / arms / head / gripper / imu / camera
  · 底盘：wheels + camera          → 只拿安全/碰撞/记忆类
  · 机械臂：arms + gripper + camera → 拿软限/抓取/堵转/视觉
  · 人形：legs + arms + head + …    → 全拿

不碰认知内核：本层只管机器人动作的物理与安全约束。
"""
import os
import sys
from fractions import Fraction

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

# ---------------- 公理登记表 ----------------
# level：安全 / 碰撞 / 反馈 / 姿态 / 记忆；priority 越小越优先
AXIOMS = (
    {"id": "SAFE-1", "level": "安全", "priority": 0, "scope": "all",
     "clause": "硬件安全 > 拟人姿态 > 任务目标",
     "params": {}},

    {"id": "SAFE-2", "level": "安全", "priority": 0, "scope": "legs|imu",
     "clause": "重心偏移超阈值即中断，先恢复平衡",
     "params": {"imu_threshold": Fraction(1, 5), "imu_critical": Fraction(3, 10)}},

    {"id": "SAFE-3", "level": "安全", "priority": 0, "scope": "legs",
     "clause": "重心余量不足不执行高危姿态",
     "params": {"com_min": Fraction(1, 5), "com_abort": Fraction(1, 10),
                "hic_gate": Fraction(3, 4)}},

    {"id": "LIMB-1", "level": "姿态", "priority": 4, "scope": "arms",
     "clause": "肘/膝禁止完全绷直锁死，保留自然弯曲余量",
     "params": {"soft_margin": Fraction(5), "max_joint_speed": Fraction(30),
                "max_step": Fraction(3)}},

    {"id": "LIMB-2", "level": "姿态", "priority": 4, "scope": "head",
     "clause": "先缓慢转头对准目标，禁止猛扭头；完成后回中位",
     "params": {"max_head_speed": Fraction(20), "head_step": Fraction(2)}},

    {"id": "POST-1", "level": "姿态", "priority": 4, "scope": "legs",
     "clause": "弯腰/蹲下/单腿蹲/趴下/躺下：分步完成、监控重心、高风险先评估",
     "params": {"idle_amp": Fraction(2), "idle_ticks": 40}},

    {"id": "COLL-1", "level": "碰撞", "priority": 1, "scope": "arms|legs",
     "clause": "动作前预判自碰撞（手-腿/肘-躯干/手-头），有风险减幅或取消",
     "params": {"clearance": Fraction(3)}},

    {"id": "FB-1", "level": "反馈", "priority": 2, "scope": "arms",
     "clause": "堵转立刻停向：抓取场景保持角度评 HIC；碰撞场景缓退",
     "params": {"retract_speed": Fraction(1, 10),
                "retract_step": Fraction(1, 100),
                "grasp_hic_min": Fraction(1, 2)}},

    {"id": "FB-2", "level": "反馈", "priority": 3, "scope": "camera",
     "clause": "执行期间持续观测目标，偏移时微调跟踪，超出工作空间不追",
     "params": {"vision_step": Fraction(2)}},

    {"id": "FB-3", "level": "反馈", "priority": 1, "scope": "all",
     "clause": "碰到外部障碍平缓回缩，禁止继续发力",
     "params": {"retract_speed": Fraction(1, 10),
                "retract_step": Fraction(1, 100)}},

    {"id": "MEM-1", "level": "记忆", "priority": 5, "scope": "all",
     "clause": "view_count 越高动作越流畅；陌生环境/物体放慢、加余量",
     "params": {"speed_min": Fraction(1, 2), "speed_max": Fraction(1),
                "caution_base": Fraction(1, 5), "caution_span": Fraction(1, 5)}},

    {"id": "HRI-1", "level": "交互", "priority": 5, "scope": "camera|mic",
     "clause": "用户情感只能是推断（inference），带来源与置信，不写事实账、不作回答依据",
     "params": {}},

    {"id": "HRI-2", "level": "交互", "priority": 3, "scope": "camera|mic",
     "clause": "表情/语音/交互三路融合；方向相反即矛盾，不选边",
     "params": {"neutral_band": Fraction(1, 5)}},

    {"id": "HRI-3", "level": "交互", "priority": 4, "scope": "camera|mic",
     "clause": "时间平滑：至少 3 帧一致才成立，单帧峰值不触发",
     "params": {"min_frames": 3, "min_conf": Fraction(1, 2)}},

    {"id": "HRI-4", "level": "交互", "priority": 5, "scope": "all",
     "clause": "只做相对个体基线的变化；基线不足 3 次不比较",
     "params": {"baseline_min": 3, "decay_turns": 8}},

    {"id": "HRI-5", "level": "交互", "priority": 3, "scope": "all",
     "clause": "用途白名单：只调语速/篇幅/距离/等待/追问与安全升级",
     "params": {}},

    {"id": "HRI-6", "level": "交互", "priority": 5, "scope": "all",
     "clause": "隐私：不存原始影像/音频，只存聚合统计，可一键清除",
     "params": {}},

    {"id": "MEM-2", "level": "记忆", "priority": 5, "scope": "all",
     "clause": "碰撞/堵转写入经验库，下次规划提前规避同类障碍",
     "params": {"avoid_speed_factor": Fraction(1, 2)}},
)

_BY_ID = {a["id"]: a for a in AXIOMS}

# 能力别名
_CAP_ALIAS = {"legs": ("legs",), "arms": ("arms",), "head": ("head",),
              "imu": ("imu",), "camera": ("camera",), "wheels": ("wheels",)}


def applies(axiom, capabilities):
    """这条公理适不适用这套机体。scope 用 | 表示任一能力满足即可。"""
    scope = axiom.get("scope") or "all"
    if scope == "all":
        return True
    caps = set(capabilities or ())
    return any(s in caps for s in scope.split("|"))


def for_capabilities(capabilities):
    """给定能力集，返回适用公理（按优先级排序）。"""
    rows = [a for a in AXIOMS if applies(a, capabilities)]
    return sorted(rows, key=lambda a: (a["priority"], a["id"]))


def get(axiom_id):
    return _BY_ID[axiom_id]


def params(axiom_id):
    return dict(_BY_ID[axiom_id]["params"])


def merged_params(ids):
    out = {}
    for i in ids:
        out.update(params(i))
    return out


def audit():
    """自检：重复 id、缺条款、参数不是有理数/整数、安全级优先级不为 0。"""
    problems = []
    seen = set()
    for a in AXIOMS:
        i = a.get("id")
        if not i:
            problems.append("缺 id")
            continue
        if i in seen:
            problems.append(f"{i}: id 重复")
        seen.add(i)
        if not a.get("clause"):
            problems.append(f"{i}: 缺条款")
        if a.get("level") == "安全" and a.get("priority") != 0:
            problems.append(f"{i}: 安全级优先级必须为 0")
        for k, v in (a.get("params") or {}).items():
            if isinstance(v, float):
                problems.append(f"{i}.{k}: 参数是浮点（应精确有理数）")
            elif not isinstance(v, (int, Fraction)):
                problems.append(f"{i}.{k}: 参数类型 {type(v).__name__}")
    return problems


def describe(capabilities=None):
    rows = for_capabilities(capabilities) if capabilities is not None else AXIOMS
    return [{"id": a["id"], "level": a["level"], "priority": a["priority"],
             "clause": a["clause"], "params": {k: str(v) for k, v in a["params"].items()}}
            for a in rows]


# ---------------- 自测 ----------------
def demonstrate():
    import behavior
    import feedback
    import profile

    print("== 底层通用公理层：十题（判据考前冻结） ==")
    ok = []

    # ① 登记表完整
    ok.append(len(AXIOMS) >= 10 and not audit())
    print(f"① 登记 {len(AXIOMS)} 条公理，audit 问题 {len(audit())} 个")

    # ② 安全级永远排最前
    rows = for_capabilities({"legs", "arms", "head", "imu", "camera", "gripper"})
    ok.append(rows[0]["level"] == "安全")
    print(f"② 人形公理顺序首位 → {rows[0]['id']}（{rows[0]['level']}）")

    # ③ 参数全部精确有理数
    ok.append(all(not isinstance(v, float)
                  for a in AXIOMS for v in a["params"].values()))
    print("③ 参数类型 → 全部 Fraction/int（无浮点）")

    # ④ 底盘：不拿肘膝/转头公理
    base_caps = set(profile.PROFILES["base"].get("capabilities") or ())
    base_ids = {a["id"] for a in for_capabilities(base_caps)}
    ok.append("LIMB-1" not in base_ids and "LIMB-2" not in base_ids
              and "SAFE-1" in base_ids)
    print(f"④ 底盘能力 {sorted(base_caps)} → 公理 {sorted(base_ids)}")

    # ⑤ 机械臂：拿软限/抓取，不拿腿
    arm_caps = set(profile.PROFILES["arm"].get("capabilities") or ())
    arm_ids = {a["id"] for a in for_capabilities(arm_caps)}
    ok.append("LIMB-1" in arm_ids and "FB-1" in arm_ids and "POST-1" not in arm_ids)
    print(f"⑤ 机械臂 → 有 LIMB-1/FB-1，无 POST-1={('POST-1' not in arm_ids)}")

    # ⑥ 人形：全拿
    hum_caps = set(profile.PROFILES["humanoid"].get("capabilities") or ())
    hum_ids = {a["id"] for a in for_capabilities(hum_caps)}
    ok.append(hum_ids == {a["id"] for a in AXIOMS})
    print(f"⑥ 人形 → 覆盖全部 {len(hum_ids)}/{len(AXIOMS)} 条")

    # ⑦ 单一事实源：模块常量必须等于公理参数
    ok.append(behavior.SOFT_MARGIN == params("LIMB-1")["soft_margin"]
              and behavior.MAX_HEAD_SPEED == params("LIMB-2")["max_head_speed"]
              and feedback.IMU_THRESHOLD == params("SAFE-2")["imu_threshold"]
              and feedback.RETRACT_SPEED == params("FB-1")["retract_speed"])
    print("⑦ 单一来源 → behavior/feedback 常量 = 公理参数")

    # ⑧ 优先级：安全 < 碰撞 < 堵转 < 视觉 < 姿态 < 任务
    order = [get("SAFE-1")["priority"], get("COLL-1")["priority"],
             get("FB-1")["priority"], get("FB-2")["priority"],
             get("LIMB-1")["priority"], 5]
    ok.append(order == sorted(order))
    print(f"⑧ 优先级 → {order}（安全最高）")

    # ⑨ 新机体：只给能力集就能拿到该拿的
    ids = {a["id"] for a in for_capabilities({"wheels", "camera"})}
    ok.append("LIMB-1" not in ids and "COLL-1" not in ids and "SAFE-1" in ids)
    print(f"⑨ 轮式底盘 → {sorted(ids)}")

    # ⑩ describe 可读、参数是字符串有理数
    d = describe({"arms"})
    ok.append(all(isinstance(x["params"], dict) for x in d) and len(d) > 0)
    print(f"⑩ describe → {len(d)} 条（机械臂视角）")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
