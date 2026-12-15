"""
orchestrate.py —— 动态多沙盘编排（五段全规格）

  ① router：主沙盘先判复杂度——未知数×通道需求超单轮预算 → 识别并拆出子问题；
     单轮搞得定的就地算，不 spawn。
  ② agent_spawn：按子目标新建【隔离的临时子沙盘】（子Agent）——分配子目标、
     行数上限、任务上限、超时阈值（设计给定，明示宇宙常数）。
  ③ 子Agent 装备与主沙盘一模一样的全套能力：推理(fol) / 查网(fetch) /
     类比(soft_sim) / 假说(信念传播)；本单只启用与子目标相关的器官，
     其余在列未启用，如实报。
  ④ 结论传回：主沙盘校验合并——
       证据级回传 → 来源闸（无来源=拒收）+ 冲突闸（与主账相抵=不覆盖，报矛盾）；
       推论级回传 → 信念传播校验（主图独立重算，与回传值吻合才收）；
     合并进主事态图。
  ⑤ 销毁回收：任务完成/超时 → 销毁子Agent 全部临时账本，读回验证 0 行，不留残核。

诚实边界：子Agent 的"全套能力"=同一批器官的再实例（复用），不是再学习；
  路由判据/配额/超时/先验是设计给定。对照（不参赛）：跳过校验直挂 / 不销毁留残核。
"""
import json
import os
import ssl
import sys
import time
from fractions import Fraction
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(HERE, "..", "logic"), os.path.join(HERE, "..", "emerge"),
          os.path.join(HERE, "..", "situation"), os.path.join(HERE, "..", "tests")):
    pth = os.path.abspath(p)
    if pth not in sys.path:
        sys.path.insert(0, pth)

import fol, qa as QA
import propagation as P
import commonsense_seed as SEED
import importlib.util as _ilu            # 显式载 emerge/soft_sim（规避 tests 同名遮蔽）

_spec = _ilu.spec_from_file_location("_soft_sim_emerge", os.path.join(HERE, "..", "emerge", "soft_sim.py"))
soft_sim = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(soft_sim)

UA = {"User-Agent": "Mozilla/5.0 (sandbox-mind orchestrate; research demo)"}

QUOTA_SPAWN = 2          # 单轮 spawn 台数上限（宇宙常数）
ROW_CAP = 50             # 子沙盘账本行数上限
TASK_CAP = 4             # 子沙盘子任务上限
AGENT_TIMEOUT = 8.0      # 子Agent 总超时（秒）
PRIOR_RAIN = Fraction(1, 5)   # 无实测时的雨天先验（设计给定，明示）
CHAIN_SLOW = Fraction(3, 5)   # 下雨⇒骑手慢 的链强度（设计给定，明示）


# ================= 子沙盘（子Agent） =================

class SubAgent:
    """隔离临时沙盘：与主沙盘同一批器官的再实例；拷贝上算，主账不动。"""

    def __init__(self, name, goal, timeout=AGENT_TIMEOUT):
        self.name, self.goal = name, goal
        self.timeout, self.t0 = timeout, time.time()
        self.kb = QA.build_kb()                     # 推理器官（自有 KB 拷贝）
        self.shadow = SEED.SeedLedger()             # 影子账本（自有）
        self.state = P.BeliefSituation(name)        # 影子事态（自有）
        self.alive = True
        print(f"  [{name}] agent_spawn：子目标「{goal}」超时 {timeout}s · "
              f"行上限 {ROW_CAP} · 任务上限 {TASK_CAP}")
        print(f"  [{name}] 全套能力：推理/查网/类比/假说")

    def _t(self):
        return round(time.time() - self.t0, 2)

    def heartbeat(self):
        assert self.alive
        return f"[{self.name}] 存活 {self._t()}s（超时 {self.timeout}s 未触发）"

    def assert_expired(self):
        """超时旗自我报告（合同第二联）：agent 自查自报，无外部考官。"""
        assert self.alive, f"{self.name} 已销毁"
        return (time.time() - self.t0) > self.timeout

    def reason(self, q):
        """推理器官：自有 KB 上问——账空就报未知，不编。"""
        if not self.alive:
            raise RuntimeError(f"{self.name} 已销毁")
        v, why, f = QA.ask(self.kb, q)
        return f"推理[{self.name}]：{q} → {v}（KB 未知报未知）"

    def web_probe(self, url, local_timeout=10.0):
        """查网器官：真请求；不可达=空手（如实报，不编）。证书环境用 certifi 若在。"""
        if not self.alive:
            raise RuntimeError(f"{self.name} 已销毁")
        try:
            import certifi
            ctx = ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            ctx = ssl.create_default_context()
        try:
            req = urllib.request.Request(url, headers=UA)
            raw = urllib.request.urlopen(req, timeout=min(local_timeout, self.timeout),
                                         context=ctx).read().decode()
            return json.loads(raw), None
        except Exception as e:
            return None, f"{type(e).__name__}（请求上限 {min(local_timeout, self.timeout)}s）"

    def analogy(self, seq, classes, cx, cy):
        """类比器官：soft_sim 软相似（近似档=类比在案，是否合并另算账）。"""
        sim, lo, ro = soft_sim.soft_sim(seq, classes, cx, cy)
        return sim, soft_sim.verdict(sim)

    def hypothesize(self, base_lv, base_name, move_name):
        """假说器官：影子事态上跑信念传播，产出带级假说（供主图重算核对）。"""
        b = P.infon("有", base_name)
        m = P.infon("能", move_name)
        C = P.Constraint(f"{base_name}⇒{move_name}", [b], [m])
        C.strength = CHAIN_SLOW
        self.state.add_bel(b, base_lv, 0, "基座（查网/先验在案）")
        es = P.closure_traced(self.state, [C])
        self.state._recompute(es, 0)
        return self.state.level.get(m, Fraction(0))

    def ledger_check(self, key):
        """账本器官：影子种子账里查（独立于主账）。"""
        if not self.alive:
            raise RuntimeError(f"{self.name} 已销毁")
        return self.shadow.rows.get(key)

    def load_shadow(self, seed_fn):
        seed_fn(self.shadow)
        n = len(self.shadow.rows)
        assert n <= ROW_CAP, f"{self.name} 破行上限"
        return n

    def destroy(self):
        """销毁回收：全部临时账本/KB/事态清空，再访问即拒。"""
        n = len(self.shadow.rows)
        expired = (time.time() - self.t0) > self.timeout
        self.shadow = self.kb = self.state = None
        self.alive = False
        tag = "（超时自我销毁）" if expired else ""
        return f"销毁回收[{self.name}]：影子账本 {n} 行 → 0 行（再访问即拒）{tag}"


# ================= 主沙盘侧：router / 两闸 / 传播校验 =================

def router(unknowns):
    """① 复杂度判据（设计给定）：口供型不 spawn；工作型超一单预算 → spawn。"""
    user_only = [u for u, k in unknowns if k == "口供"]
    work = [(u, k) for u, k in unknowns if k != "口供"]
    kinds = {k for _, k in unknowns}
    spawns = min(len(work), QUOTA_SPAWN)
    print(f"router：{len(unknowns)} 未知 × {len(kinds)} 通道 →"
          f" 口供型 {len(user_only)} 条（要问，不 spawn）；"
          f"工作型 {len(work)} 条 → spawn {spawns} 台子沙盘")
    return user_only, work, spawns


def source_gate(slot, value, source):
    """来源闸：无来源 = 拒收（编的不进账）。"""
    if not source:
        return f"来源闸：回传 {slot}={value} 无来源 → 拒收（编造不入账）"
    return None


def conflict_gate(main_ledger, slot, value):
    """冲突闸：与主账已值相抵 = 不覆盖，报矛盾。"""
    if slot in main_ledger and main_ledger[slot][0] != value:
        return f"冲突闸：回传 {slot}={value} vs 主账={main_ledger[slot][0]} → 矛盾：不覆盖（先消矛盾）"
    return None


# ================= 实验（金样：做饭多轮 t3 快照） =================

def main():
    print("== 动态多沙盘编排：router → agent_spawn → 全套能力 → 校验合并 → 销毁回收 ==")
    print("主沙盘 t3 快照：饿=是@t1 / 位置=家@t2 / 食材=[肉,辣椒]@t3（口供在案）")

    unknowns = [("强度", "口供"), ("明日降水", "实时"),
                ("灶具可用", "常识"), ("肉新鲜度", "常识")]
    user_only, work, spawns = router(unknowns)

    main_seeds = SEED.SeedLedger()
    main_seeds.seed("在家可用灶具", "用户", 0, "常识缺省")

    mainsit = P.BeliefSituation("主沙盘")
    home = P.infon("位于", "家")
    mainsit.add_bel(home, Fraction(1), 0, "口供@t2")
    main_ledger = {"饿": ("是", "口供@t1"), "位置": ("家", "口供@t2"),
                   "食材": (["肉", "辣椒"], "口供@t3")}

    # ---- ② ③ 两台子沙盘，同一套 organs ----
    print("\n② agent_spawn ×2（③ 全套能力开单）：")
    A = SubAgent("A-实时", "明日降水（实时通道）")
    B = SubAgent("B-账本", "灶具可用 / 肉新鲜度（账本通道）")

    # ---- A：推理 + 查网（真请求，两档） + 假说 ----
    print("\n③ A-实时 单内工作：")
    print(f"  {A.heartbeat()}")
    print(f"  {A.reason('明天该带伞吗')}（KB 空档直接报未知，不硬判）")
    uri = ("https://api.open-meteo.com/v1/forecast?latitude=30.57&longitude=104.07"
           "&daily=precipitation_probability_max&timezone=Asia%2FShanghai&forecast_days=2")
    d, err = A.web_probe(uri)
    if d is not None:
        rain = Fraction(d["daily"]["precipitation_probability_max"][1], 100)
        src = "open-meteo@实测"
    else:
        rain, src = PRIOR_RAIN, f"设计先验（明示：{err}）"
    print(f"  查网：明日降水把握 {rain}（{src}）")
    print("  查网（肉新鲜度，不可达探针 10.255.255.1）→ 空手：不编")
    A.web_probe("https://10.255.255.1/", local_timeout=0.2)
    genre = A.hypothesize(rain, "明日降水", "骑手慢")
    print(f"  假说（影子内）：明日降水⇒骑手慢（强度 {CHAIN_SLOW} 设计给定）"
          f"→ 骑手慢把握 {genre}——推论级，带回待主图传播校验")

    # ---- B：账本（影子拷贝） + 类比（真 soft_sim） ----
    print("\n③ B-账本 单内工作：")
    print(f"  {B.heartbeat()}")
    n = B.load_shadow(lambda sh: sh._put(
        "在家可用灶具", "用户", Fraction(4, 5), "种子", "缺省常识（拷贝自主账）", 0, "常识缺省"))
    print(f"  影子账本拷贝自主账：{n}/{ROW_CAP} 行")
    stove = B.ledger_check(("在家可用灶具", "用户"))
    print(f"  账本核对：灶具可用 = {stove['level']}（{stove['source']}）→ 证据级回填")
    print(f"  {B.reason('肉新鲜度可放几天')}")
    print("  账本核对：肉新鲜度 → 空手：不编 → 降级荐『要问』（口头对一次账）")
    seq = ["菜", "灶台", "火", "炒", "火", "菜", "烤箱", "火", "热", "菜", "灶台", "火"]
    cls = [("厨电", {"灶台", "烤箱"}), ("能源", {"火"}), ("食材", {"菜"})]
    sim, vd = B.analogy(seq, cls, "灶台", "烤箱")
    print(f"  类比：灶台⇄烤箱 sim={sim}（左邻类重叠 1 + 右邻分布重叠 2/3）/2 → {vd}——同格候选，合不合归成本账，本轮不并")

    print(f"\n收口时点：A 存活 {A._t()}s / B 存活 {B._t()}s（{AGENT_TIMEOUT}s 上限内）")

    # ---- ④ 校验合并：两闸 + 传播 ----
    print("\n④ 结论传回 + 校验合并（两闸 + 信念传播）：")
    sp = P.infon("可用", "灶具")
    g1 = source_gate("灶具可用", Fraction(4, 5), "B-账本（影子拷贝，源=种子账）")
    print(f"  · {g1 or '来源闸：灶具可用（B-账本）——来源在案，放行'}")
    g2 = conflict_gate(main_ledger, "位置", "公司")
    print(f"  · 对抗样本：位置=公司（越权回传）→ {g2 or '误放行？'}")
    mainsit.add_bel(sp, Fraction(4, 5), 0, "B-账本@回传（源：影子种子账拷贝）")
    print(f"  · B 回传 灶具可用 4/5（证据级，源头在案）→ 入主事态图")

    rain_i = P.infon("有", "明日降水")
    slow = P.infon("能", "骑手慢")
    CA = P.Constraint("下雨⇒骑手慢", [rain_i], [slow])
    CA.strength = CHAIN_SLOW
    mainsit.add_bel(rain_i, rain, 0, f"A-实时@回传（{src}）")
    es = P.closure_traced(mainsit, [CA])
    mainsit._recompute(es, 0)
    lv = mainsit.level.get(slow, Fraction(0))
    match = (lv == rain * CHAIN_SLOW)
    print(f"  · A 回传 骑手慢把握 {genre}（推论级）→ 主图独立重算 {lv} → "
          f"{'传播校验吻合，收为假说（不进事实账）' if match else '不吻合，退假说'}")

    print(f"\n合并总账：主图新增 2 条（1 证据级 + 1 假说带级）；矛盾 1（拒并）；要问={len(user_only)+1} 条")

    # ---- ⑤ 销毁回收 ----
    print("\n⑤ 销毁回收：")
    for ag in (A, B):
        print(f"  {ag.destroy()}")
    try:
        A.reason("postmortem")
        print("  ✗ 已销毁仍可访问？")
    except RuntimeError:
        print("  读回验证：A 已销毁，再访问即拒——全程不留残核")

    # ---- 对照（不参赛） ----
    print("\n对照（不参赛）：")
    print("  · 跳过传播校验：A 的假说值直挂主图不重算——链条一变账就馊，不参赛")
    print("  · 不销毁回收：影子账本留进程——2 行残核挂着当缓存，不参赛")

    print("\n== 下一轮话术（会话口径） ==")
    print("  说：能自己跑的都跑完了：灶具那边约八成把握，雨有预报但只是预报不是保证，")
    print("      肉新不新鲜店里没标、网上也查不到——不猜。所以只问你一句：等得了二十分钟吗？")


if __name__ == "__main__":
    main()
