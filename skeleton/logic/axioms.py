"""
axioms.py —— 业务公理库（元公理锁定，业务公理演化）。

元公理（底层固定，代码即宪法；任何业务公理不得修改本区语义）：
  元1 系统从对话样本/成功推理案例归纳【业务公理】；业务公理不可修改元公理。
  元2 业务公理主库硬上限 1MB（元公理不计入配额）。
  元3 淘汰：占用达 900KB 触发清理；优先淘汰「长期未使用 + 置信度低」；
      高置信高频优先保留。
  元4 准入：新公理过信念校验（与现有高置信公理严重冲突 → 拒绝入库）；
      新公理赋初始置信度，效果好提升、多次出错降低。
  元5 淘汰的公理移出主库（不参与推理）→ 可选冷存档（不计 1MB，仅存档）；
      再遇同类任务先查冷档：命中 → 恢复回主库；未命中 → 依元公理重新归纳。
  元6 冷存档设上限，长期归档且从未恢复 → 永久删除。
  元7 业务公理作用：识别任务类型、自动搭建回答结构、融合检索事实组织回答
      （不是罗列检索标题）。
  元8 冲突兜底：公理置信度不足 → 自动降级，仅输出提炼事实，不强行套框架。

公理结构：
  {id, kind, match:{goal}, body:{骨架参数}, conf:"9/10"(Fraction),
   use_count, last_use, src, created}
纯符号：置信/容量/占比全精确有理数与字节计数，无浮点训练。
"""
import json
import re
import os
import time
from fractions import Fraction

_HERE = os.path.dirname(os.path.abspath(__file__))
MAIN = os.path.join(_HERE, "axioms.json")
COLD = os.path.join(_HERE, "axioms_cold.json")

# ---------------- 元公理常量（锁定；业务公理不可写此处） ----------------
# 容量对齐「全局内存治理器」规格：业务公理配额 2MB（governor.MODULES 同源）
try:
    import memory_governor as _MG
    AX_MAIN_CAP = _MG.MODULES["业务公理"]["cap"]      # 2MB（单一事实源）
    AX_WARN = int(AX_MAIN_CAP * 0.9)                  # 90% 预警（governor 同纪律）
except Exception:
    AX_MAIN_CAP = 2 * 1024 * 1024
    AX_WARN = int(AX_MAIN_CAP * 0.9)
AX_COLD_CAP = 1 << 20                 # 元6：冷存档上限
AX_MIN_CONF = Fraction(3, 10)         # 元8：低于此置信 → 降级兜底
AX_CONFLICT_CONF = Fraction(4, 5)     # 元4：高置信线（与之冲突即拒）
AX_INIT_CONF = Fraction(7, 10)        # 元4：新公理初始置信
AX_UP, AX_DOWN = Fraction(1, 10), Fraction(2, 10)   # 元4：演化步长
AX_COLD_TTL = 90 * 86400              # 元6：冷档 90 天未恢复 → 永久删除


def _now():
    return int(time.time())


def size_of(path):
    return os.path.getsize(path) if os.path.exists(path) else 0


def load_main():
    if not os.path.exists(MAIN):
        return []
    with open(MAIN, encoding="utf-8") as fh:
        return json.load(fh)


def load_cold():
    if not os.path.exists(COLD):
        return []
    with open(COLD, encoding="utf-8") as fh:
        return json.load(fh)


def save_main(axs):
    with open(MAIN, "w", encoding="utf-8") as fh:
        json.dump(axs, fh, ensure_ascii=False, separators=(",", ":"))


def save_cold(axs):
    with open(COLD, "w", encoding="utf-8") as fh:
        json.dump(axs, fh, ensure_ascii=False, separators=(",", ":"))


def _conf(ax):
    try:
        return Fraction(ax.get("conf", "5/10"))
    except Exception:
        return Fraction(5, 10)


# ---------------- 元4：准入（信念校验 + 冲突拒绝） ----------------
def _conflicts(new, existing):
    """信念校验：同 kind + 同 match 的两公理，骨架语义互斥才算冲突。
    （槽位集合完全不同且顺序相反 = 严重冲突；参数微调 = 演化，不是冲突）"""
    if new.get("kind") != existing.get("kind"):
        return False
    if new.get("match") != existing.get("match"):
        return False
    nb, eb = new.get("body", {}), existing.get("body", {})
    n_order = [s.get("name") for s in nb.get("slots", [])] or nb.get("order", [])
    e_order = [s.get("name") for s in eb.get("slots", [])] or eb.get("order", [])
    if not n_order or not e_order:
        return False
    # 槽位集合完全不同 → 冲突；交集过半 → 演化兼容
    inter = set(n_order) & set(e_order)
    return len(inter) < max(1, min(len(n_order), len(e_order)) // 2)


def admit(new):
    """准入：信念校验 → 冲突拒绝；容量预检先腾位（淘汰不碰新公理本身）→ 入库。
    顺序错了新公理会刚诞生就被自己的容量检查淘汰（元4② 置信演化失去起点）。"""
    axs = load_main()
    # 元4①：与高置信公理严重冲突 → 拒绝
    for ex in axs:
        if _conf(new) < AX_CONFLICT_CONF and _conflicts(new, ex):
            return False, f"与高置信公理 {ex['id']} 冲突（{ex['kind']}），拒绝入库"
        if new.get("id") == ex.get("id"):
            return False, "同 id 已存在"
    # 元2/元3：容量预检——先淘汰腾位再入库（淘汰候选排除新公理本身）。
    # 每次淘汰立即持久化：主库/冷档状态必须同步，否则候选耗尽提前返回时
    # 冷档已写、主库未写 → 状态分裂（同一条公理两处出现）。
    new_size = len(json.dumps(new, ensure_ascii=False,
                              separators=(",", ":")).encode("utf-8"))
    evicted = []
    while size_of(MAIN) + new_size > AX_MAIN_CAP:
        victim = _pick_evict([a for a in axs if a["id"] != new.get("id")])
        if not victim:
            save_main(axs)                   # 已腾位的状态持久化（淘汰不回滚）
            return False, (f"主库被高置信高频公理占满：已腾位 {len(evicted)} 条仍不够，"
                           f"拒绝入库（腾位已生效，进冷存档）")
        evicted.append(victim["id"])
        axs = [a for a in axs if a["id"] != victim["id"]]
        _to_cold(victim)
        save_main(axs)
    axs.append(new)
    save_main(axs)
    warned = size_of(MAIN) >= AX_WARN
    return True, (f"入库（{'预警：接近容量上限，已淘汰 ' + str(len(evicted)) + ' 条'
                  if evicted else '容量正常'}）")


def _pick_evict(axs):
    """元3②：淘汰排序——「长期未使用 + 置信度低」优先；高置信高频保留。
    排序键：last_use 越老越先、conf 越低越先；保护线：conf ≥ 9/10 且高频不动。"""
    cands = [a for a in axs if not (_conf(a) >= Fraction(9, 10)
                                    and a.get("use_count", 0) >= 5)]
    if not cands:
        return None
    return min(cands, key=lambda a: (a.get("last_use", 0), _conf(a)))


def _to_cold(ax):
    """元5②：淘汰公理入冷存档（不计主库容量）。"""
    cold = load_cold()
    ax["cold_at"] = _now()
    cold.append(ax)
    # 元6：冷档超限 → 最老的永久删除
    while size_of(COLD) > AX_COLD_CAP and cold:
        cold.pop(0)
    save_cold(cold)


# ---------------- 元5③：冷档检索与恢复 ----------------
def cold_lookup(kind, match):
    """同类任务先查冷档：同 kind + 同 match → 命中。"""
    cold = load_cold()
    for ax in cold:
        if ax.get("kind") == kind and ax.get("match") == match:
            return ax
    return None


def restore(cold_id):
    """冷档命中 → 恢复回主库（保留置信），冷档移除。"""
    cold = load_cold()
    ax = next((a for a in cold if a["id"] == cold_id), None)
    if not ax:
        return False, "冷档无此公理"
    cold = [a for a in cold if a["id"] != cold_id]
    save_cold(cold)
    axs = load_main()
    ax.pop("cold_at", None)
    axs.append(ax)
    save_main(axs)
    return True, "已恢复回主库"


def purge_cold():
    """元6：长期归档且从未恢复的旧公理永久删除。"""
    cold = load_cold()
    now = _now()
    keep = [a for a in cold if now - a.get("cold_at", now) < AX_COLD_TTL]
    removed = len(cold) - len(keep)
    if removed:
        save_cold(keep)
    return removed


# ---------------- 元4②：置信演化 / 元8：降级 ----------------
def reinforce(ax_id):
    """推理效果好 → 置信提升（封顶 1）。"""
    axs = load_main()
    for a in axs:
        if a["id"] == ax_id:
            a["conf"] = str(min(Fraction(1), _conf(a) + AX_UP))
            a["use_count"] = a.get("use_count", 0) + 1
            a["last_use"] = _now()
            save_main(axs)
            return _conf(a)
    return None


def degrade(ax_id):
    """多次出错 → 置信降低。"""
    axs = load_main()
    for a in axs:
        if a["id"] == ax_id:
            a["conf"] = str(max(Fraction(0), _conf(a) - AX_DOWN))
            save_main(axs)
            return _conf(a)
    return None


def use(ax_id):
    """调用计数（高频保护依据）。"""
    axs = load_main()
    for a in axs:
        if a["id"] == ax_id:
            a["use_count"] = a.get("use_count", 0) + 1
            a["last_use"] = _now()
            save_main(axs)
            return True
    return False


# ---------------- 考卷（元公理逐条冻结判据） ----------------
def demonstrate():
    print("== 业务公理库（元公理锁定，九题：判据考前冻结） ==")
    ok = []
    import shutil as _sh
    # 隔离沙盒：考卷不碰真库
    global MAIN, COLD, SAMPLES
    MAIN_BAK, COLD_BAK, SAMPLES_BAK = MAIN, COLD, SAMPLES
    MAIN = "/tmp/ax_test_main.json"
    COLD = "/tmp/ax_test_cold.json"
    # 样本账也隔离：考卷会删样本重写（原实现直接删真账 → 每次回归都清掉用户样本）
    SAMPLES = "/tmp/ax_test_samples.json"
    for p in (MAIN, COLD, SAMPLES):
        if os.path.exists(p):
            os.remove(p)

    try:
        # 元2+种子：库初始化，占用远小于 1MB
        init_seeds()
        st = stats()
        ok.append(st["主库条数"] == 6 and st["主库占用"] < AX_MAIN_CAP)
        print(f"【第1题】种子库初始化 6 条，占用 {st['主库占用']}B < 2MB（治理器配额）")

        # 元4①：冲突拒绝——与高置信 task_plan 同槽位完全相反的新公理
        conflict_ax = {"id": "ax_conflict", "kind": "task_plan",
                       "match": {"goal": "query_task"},
                       "body": {"slots": [{"name": "广告位"}, {"name": "促销位"}]},
                       "conf": "3/10", "src": "冲突测试"}
        admitted, why = admit(conflict_ax)
        ok.append(admitted is False)
        print(f"【第2题】冲突公理准入 → 拒绝：{why}（元4① 信念校验）")

        # 元4②：置信演化——reinforce 升 / degrade 降
        c0 = _conf(load_main()[0])
        c1 = reinforce(load_main()[0]["id"])
        c2 = degrade(load_main()[0]["id"])
        ok.append(c1 > c0 > c2)
        print(f"【第3题】置信演化 {c0} → 好用 {c1} → 出错 {c2}（元4②）")

        # 元3：低置信+老旧 → 先淘汰；高置信高频保留
        old_bad = {"id": "ax_old_bad", "kind": "goal_order",
                   "match": {"goal": "query_test"},
                   "body": {"order": ["事实"], "take": {}}, "conf": "2/10",
                   "use_count": 0, "last_use": 1, "src": "老低"}
        high = {"id": "ax_high", "kind": "goal_order",
                "match": {"goal": "query_high"},
                "body": {"order": ["方法"], "take": {}}, "conf": "10/10",
                "use_count": 9, "last_use": _now(), "src": "高置信"}
        admit(old_bad)
        admit(high)
        # 填容触发淘汰：filler 受保护（高置信高频+最新）——淘汰只能从别的里挑，
        # 排序语义（老+低置信优先）决定 ax_old_bad 第一个进冷档
        pad = 50000
        while size_of(MAIN) <= AX_MAIN_CAP and pad <= AX_MAIN_CAP * 2:
            filler = {"id": f"ax_big_{pad}", "kind": "filler", "match": {"goal": "none"},
                      "body": {"pad": "x" * pad}, "conf": "10/10",
                      "use_count": 9, "last_use": _now(), "src": "填容（受保护）"}
            admit(filler)
            pad *= 2
        axs = load_main()
        gone_old = not any(a["id"] == "ax_old_bad" for a in axs)
        kept_high = any(a["id"] == "ax_high" for a in axs)
        cold_first = load_cold()[0]["id"] if load_cold() else None
        ok.append(gone_old and kept_high and cold_first == "ax_old_bad")
        print(f"【第4题】容量触发淘汰：老低置信出局={gone_old}，高置信高频保留={kept_high}，"
              f"冷档首个={cold_first}（元3：老+低置信优先）")

        # 元5：淘汰的进冷档；冷档检索命中 → 恢复回主库
        cold = load_cold()
        hit = cold_lookup("goal_order", {"goal": "query_test"})
        restored = False
        if hit and hit["id"] == "ax_old_bad":
            r, _why = restore(hit["id"])
            restored = bool(r) and any(a["id"] == "ax_old_bad" for a in load_main())
        ok.append(hit is not None and restored)
        print(f"【第5题】冷存档：冷档检索命中={hit is not None}，恢复回主库={restored}（元5）")

        # 元7+元5③ 闭环：主库的 task_plan 被容量淘汰 → 再遇同类任务 →
        # 冷档命中 → 恢复回主库 → 任务类型重新匹配到骨架
        ax = match_goal("query_task")
        gone = ax is None
        hit_cold = cold_lookup("task_plan", {"goal": "query_task"})
        if hit_cold:
            restore(hit_cold["id"])
        ax = match_goal("query_task")
        ok.append(gone and hit_cold is not None and ax is not None
                  and ax["kind"] == "task_plan" and len(ax["body"]["slots"]) == 4)
        print(f"【第7题】公理淘汰→冷档恢复闭环：主库暂失={gone}，冷档命中={hit_cold is not None}，"
              f"恢复后 query_task → {ax['kind'] if ax else 'None'}"
              f"（{len(ax['body']['slots']) if ax else 0} 槽骨架）（元7+元5③）")

        # 元8：置信不足 → 降级标记（兜底口径）
        low = {"id": "ax_low", "kind": "task_plan", "match": {"goal": "query_low"},
               "body": {"slots": []}, "conf": "2/10", "src": "低置信"}
        admit(low)
        low_in库 = next((a for a in load_main() if a["id"] == "ax_low"), None)
        ok.append(low_in库 is not None and _conf(low_in库) < AX_MIN_CONF)
        print(f"【第8题】低置信公理 {low_in库['conf'] if low_in库 else '未入库'} "
              f"< {AX_MIN_CONF} → 降级线触发（元8：只出事实不套框架）")

        # 元6：冷档老化清理（把 cold_at 拨回 91 天前）——放最后（前面各题还要用冷档）
        cold = load_cold()
        for a in cold:
            a["cold_at"] = _now() - 91 * 86400
        save_cold(cold)
        removed = purge_cold()
        ok.append(removed > 0)
        print(f"【第6题】冷档老化清理：永久删除 {removed} 条（元6）")

        # 元1：样本账 → 自动归纳演化（query_recommend 无公理，3 次成功样本 → 生成）
        if os.path.exists(SAMPLES):
            os.remove(SAMPLES)
        for _ in range(AX_EVOLVE_MIN):
            learn({"goal": "query_recommend", "ok": True, "subject2": "咖啡"})
        evos = evolve()
        got = match_goal("query_recommend")
        ok.append(bool(evos) and got is not None
                  and got.get("src", "").startswith("自动归纳"))
        print(f"【第9题】样本驱动归纳：{AX_EVOLVE_MIN} 次成功样本 → "
              f"{'生成 ' + evos[0]['evolved'] if evos else '未生成'}"
              f"（元1：从案例演化业务公理）")
    finally:
        MAIN, COLD, SAMPLES = MAIN_BAK, COLD_BAK, SAMPLES_BAK
        for p in ("/tmp/ax_test_main.json", "/tmp/ax_test_cold.json",
                  "/tmp/ax_test_samples.json"):
            if os.path.exists(p):
                os.remove(p)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


# ---------------- 元7：公理匹配（识别任务类型 → 取回答骨架） ----------------
def match_goal(goal):
    """按诉求 goal 取业务公理（任务类型识别 → 回答结构骨架）。"""
    for ax in load_main():
        if ax.get("match", {}).get("goal") == goal:
            return ax
    return None


def stats():
    axs = load_main()
    return {"主库条数": len(axs), "主库占用": size_of(MAIN),
            "主库上限": AX_MAIN_CAP, "预警线": AX_WARN,
            "冷档条数": len(load_cold()), "冷档占用": size_of(COLD)}


# ---------------- 元1：样本账 + 自动归纳演化（从成功推理案例生成业务公理） ----------------
SAMPLES = os.path.join(_HERE, "axioms_samples.json")
AX_EVOLVE_MIN = 3              # 同类成功样本 ≥3 次 → 触发归纳
AX_SAMPLES_CAP = 500           # 样本账上限（样本不是公理，不计 1MB）


def load_samples():
    if not os.path.exists(SAMPLES):
        return []
    with open(SAMPLES, encoding="utf-8") as fh:
        return json.load(fh)


def learn(sample):
    """成功推理案例入样本账（generate 通过口径闸 = 弱成功信号）。"""
    samps = load_samples()
    samps.append({**sample, "ts": _now()})
    if len(samps) > AX_SAMPLES_CAP:
        samps = samps[-AX_SAMPLES_CAP:]
    with open(SAMPLES, "w", encoding="utf-8") as fh:
        json.dump(samps, fh, ensure_ascii=False, separators=(",", ":"))
    return len(samps)


def evolve():
    """元1 归纳器：同类成功样本 ≥3 次 → 归纳生成业务公理（走 admit 通道：
    信念校验 + 容量预检，与手写规则同纪律）。返回归纳清单（审计可见）。"""
    from collections import defaultdict
    samps = load_samples()
    by_goal = defaultdict(list)
    for s in samps:
        if s.get("ok") and s.get("goal"):
            by_goal[s["goal"]].append(s)
    out = []
    now = _now()
    # ① goal_order 缺失归纳：某诉求类没有回答结构公理且成功样本足够 → 归纳默认骨架
    for goal, ss in by_goal.items():
        if len(ss) < AX_EVOLVE_MIN:
            continue
        if match_goal(goal):
            continue                              # 已有公理 → 演化=reinforce，不重复生成
        new = {"id": f"evo_goal_order_{goal}", "kind": "goal_order",
               "match": {"goal": goal},
               "body": {"order": ["定义", "方法", "事实", "提示"],
                        "take": {"方法": 3, "定义": 1, "事实": 2, "提示": 1},
                        "filters": ["opening", "incomplete"]},
               "conf": str(AX_INIT_CONF), "use_count": 0, "last_use": now,
               "src": f"自动归纳：{len(ss)} 次成功样本（元1）", "created": now}
        ok, why = admit(new)
        if ok:
            out.append({"evolved": new["id"], "kind": "goal_order", "goal": goal,
                        "samples": len(ss)})
    # ② task_plan 槽位强化归纳：同类任务里反复命中的新槽位词 → 槽位补充公理
    task_ss = by_goal.get("query_task", [])
    if len(task_ss) >= AX_EVOLVE_MIN:
        ax = match_goal("query_task")
        have_res = [re.compile(s["re"]) for s in ax["body"]["slots"]
                    if s.get("re")] if ax else []
        hit_words = defaultdict(int)
        for s in task_ss:
            for w in s.get("slot_words", []):
                if not any(p.search(w) for p in have_res):
                    hit_words[w] += 1
        for w, cnt in sorted(hit_words.items(), key=lambda kv: -kv[1]):
            if cnt < 2 or len(w) < 2:
                continue                          # ≥2 个不同任务命中才算模式
            ext_id = f"evo_task_slot_{w}"
            new = {"id": ext_id, "kind": "task_plan_ext",
                   "match": {"goal": "query_task"},
                   "body": {"slot": {"name": w, "re": re.escape(w),
                                     "take": 2, "prefix": f"· {w}："}},
                   "conf": str(AX_INIT_CONF), "use_count": 0, "last_use": now,
                   "src": f"自动归纳：{cnt} 次任务命中槽位词「{w}」（元1）", "created": now}
            ok, why = admit(new)
            if ok:
                out.append({"evolved": ext_id, "kind": "task_plan_ext",
                            "slot": w, "hits": cnt})
            break                                 # 一次归纳一条，防刷屏
    return out


# ---------------- 种子公理（验证过的手写规则 → 业务公理；仅首次初始化） ----------------
SEEDS = [
    {"kind": "task_plan", "match": {"goal": "query_task"},
     "body": {"head": "任务方案（按语料整理）：",
              "fallback_note": "语料里没搜到相关要点，以下是要点",
              "slots": [
                  {"name": "目标", "re": r"(目标|定位|面向|用户|人群|场景|需求|要解决|目的是|核心诉求)", "take": 3, "prefix": "· 目标："},
                  {"name": "要素", "re": r"(功能|模块|内容|环节|组成|要素|包括|包含|具备|提供)", "take": 5, "prefix": "· 要素："},
                  {"name": "步骤", "re": r"(先|再|然后|接着|最后|第[一二三1-9]步|实施|落地|执行|流程|顺序)", "take": 3, "prefix": "· 步骤："},
                  {"name": "风险", "cls": "提示", "take": 2, "prefix": "· 风险："}]},
     "src": "种子：任务方案通用骨架（目标/要素/步骤/风险，非旅游攻略专用）"},
    {"kind": "goal_order", "match": {"goal": "query_method"},
     "body": {"order": ["方法", "提示"], "take": {"方法": 3, "定义": 1, "事实": 2, "提示": 1},
              "filters": ["opening", "incomplete"]},
     "src": "种子：方法题只出方法+提示（背景/自我介绍是噪音）"},
    {"kind": "goal_order", "match": {"goal": "query_definition"},
     "body": {"order": ["定义", "方法", "提示"], "take": {"定义": 1, "方法": 3, "提示": 1},
              "filters": ["opening", "incomplete"]},
     "src": "种子：定义题定义句优先"},
    {"kind": "goal_order", "match": {"goal": "verify_claim"},
     "body": {"order": ["事实", "定义", "方法", "提示"], "take": {"事实": 3, "定义": 1, "方法": 3, "提示": 1},
              "filters": ["opening", "incomplete"]},
     "src": "种子：判断题以「事实句」（证据陈述）为载体——兔子咬人类证据句全落在事实组，"
            "order 缺「事实」会让 generate 无话可出（证据在手却不采纳）"},
    {"kind": "filter", "match": {"goal": "*"},
     "body": {"rules": [{"name": "opening", "re": r"(大家好|你们好|各位好).{0,10}(我是|我叫|我叫做)"},
                        {"name": "incomplete", "re": r"(在|的|了|是|和|与|及|或|把|被|对|从|向|到|于|给|让)$"}]},
     "src": "种子：开场白自述+句尾虚词悬空（截断碎句）过滤"},
    {"kind": "subject_boost", "match": {"goal": "*"},
     "body": {"boost": "2/10", "require": "主体词前2字命中才加"},
     "src": "种子：类型匹配且含主体词才加分（离题句压制）"},
]


def init_seeds(force=False):
    """首次初始化：种子公理入库（高置信——它们是验证过的规则）。"""
    if os.path.exists(MAIN) and not force:
        return False
    now = _now()
    axs = []
    for i, s in enumerate(SEEDS):
        axs.append({"id": f"seed_{s['kind']}_{i}", "kind": s["kind"],
                    "match": s["match"], "body": s["body"],
                    "conf": "9/10", "use_count": 0, "last_use": now,
                    "src": s["src"], "created": now})
    save_main(axs)
    return True


if __name__ == "__main__":
    demonstrate()
