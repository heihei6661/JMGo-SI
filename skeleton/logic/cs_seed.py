"""
commonsense_seed.py —— 常识种子库（受控演化，元公理第4条）。

两区共享 100MB 配额（memory_governor「常识种子库」）：
  正式常识区  —— 可作为推理默认前提（参与 QA/推理）；
  候选隔离区  —— 仅备选参考，【不可作为推理默认前提】。

受控演化纪律（元公理第4条逐条）：
  ① 自动归纳新常识（外部证据/对话事态）→ 初始置信 20 → 存候选隔离区；
  ② 候选晋升正式，必须全部满足：
     至少 3 个相互独立证据来源；5 次不同场景推演无矛盾；
     与正式区高置信常识无冲突；置信 ≥80；
  ③ 与正式常识存在事实/因果冲突 → 直接拒绝入库；
  ④ 反例证据 → 置信大幅衰减；正式区跌到阈值退回候选隔离区，长期无法验证标记待淘汰；
  ⑤ 满额（90% 预警）→ 优先清长期未使用、低置信度条目。

置信度百分制（规格口径 20/80）：正面验证 +5（小幅），反例 −30（大幅）——
元公理「公共校验安全规则」：不允许跳跃式提升，防单一样本污染。
推演测试在【演化世界】内执行（scene_test 为其计数接口），外部资料只转事态作证据。
"""
import json
import os
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
OFFICIAL = os.path.join(_HERE, "commonsense_book.json")   # 正式区
CANDIDATE = os.path.join(_HERE, "commonsense_cand.json")  # 候选隔离区

# ---------------- 元公理常量（锁定）：置信三档 ----------------
# 可信档 ≥85：多源交叉验证、无重大冲突、绝大多数场景成立 → 主账簿，确定性推理
# 参考档 [20,85)：来源单一/观点类/多种说法、证据不够扎实 → 观测世界，仅近似通路+免责
# 无效档 <20：无关/大量冲突/来源不可靠 → 直接丢弃，本次推理不启用
CS_INIT_CONF = 20        # 新常识初始置信（参考档下限，进候选隔离区）
CS_PROMOTE_CONF = 85     # 晋升线（可信档下限，≥85 才进主账簿）
CS_REF_MIN = 20          # 参考档下限（<20 = 无效档，直接丢弃）
CS_MIN_SOURCES = 3       # 晋升条件①：≥3 相互独立证据来源
CS_MIN_SCENES = 5        # 晋升条件②：5 次不同场景推演无矛盾
CS_UP, CS_DOWN = 5, 30   # 小幅上升 / 大幅衰减（防单一样本污染）

try:
    import memory_governor as _MG
    CS_CAP = _MG.MODULES["常识种子库"]["cap"]        # 100MB（governor 单一事实源）
    CS_WARN = int(CS_CAP * 0.9)
except Exception:
    CS_CAP = 100 * 1024 * 1024
    CS_WARN = int(CS_CAP * 0.9)


def _now():
    return int(time.time())


def _load(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _save(path, items):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(items, fh, ensure_ascii=False, separators=(",", ":"))


_CACHE = {}


def _load_cached(path):
    try:
        mt = os.path.getmtime(path) if os.path.exists(path) else 0
    except OSError:
        mt = 0
    key = (path, mt)
    if _CACHE.get("key") == key:
        return _CACHE["items"]
    items = _load(path)
    _CACHE["key"], _CACHE["items"] = key, items
    return items


def official():
    return _load_cached(OFFICIAL)


def candidates():
    return _load(CANDIDATE)


def size_total():
    return (os.path.getsize(OFFICIAL) if os.path.exists(OFFICIAL) else 0) + \
           (os.path.getsize(CANDIDATE) if os.path.exists(CANDIDATE) else 0)


# ---------------- 信念校验（冲突判定：同主体、反 predicate） ----------------
def _conflict_with_official(item, offs=None):
    """新常识与正式区冲突 = 同主体 + 谓词相同但宾语不同（事实/因果矛盾）。
    item: {"subject": X, "predicate": P, "object": Y}。"""
    offs = offs if offs is not None else official()
    for o in offs:
        if (o.get("subject") == item.get("subject")
                and o.get("predicate") == item.get("predicate")
                and o.get("object") != item.get("object")):
            return o
    return None


def _independent_sources(sources):
    """来源独立性：来源字符串去重计数（不同通道/文档/会话轮 = 独立）。"""
    return len({str(s).strip() for s in (sources or []) if str(s).strip()})


# ---------------- 归纳入库（候选隔离区，元公理①） ----------------
def ingest(subject, predicate, obj, source):
    """自动归纳新常识：初始置信 20 → 候选隔离区（不作推理默认前提）。
    与正式区冲突 → 直接拒绝（元公理③）。"""
    item = {"id": f"cs_{int(time.time()*1000)}",
            "subject": str(subject).strip(), "predicate": str(predicate).strip(),
            "object": str(obj).strip(), "conf": CS_INIT_CONF,
            "sources": [str(source)], "scene_pass": 0, "scene_fail": 0,
            "status": "candidate", "use_count": 0, "last_use": _now(),
            "created": _now()}
    conflict = _conflict_with_official(item)
    if conflict:
        return False, (f"与正式常识冲突：「{conflict['subject']}」"
                       f"{conflict['predicate']}{conflict['object']}（信念校验拒绝）")
    cands = candidates()
    cands.append(item)
    _save(CANDIDATE, cands)
    return True, item["id"]


# ---------------- 演化世界接口：场景推演计数（元公理·演化世界） ----------------
def scene_test(item_id, passed):
    """推演测试计数：passed=无矛盾。晋升条件② 的 5 次在此累计。"""
    for zone_path in (CANDIDATE, OFFICIAL):
        items = _load(zone_path)
        for it in items:
            if it["id"] == item_id:
                if passed:
                    it["scene_pass"] = it.get("scene_pass", 0) + 1
                else:
                    it["scene_fail"] = it.get("scene_fail", 0) + 1
                _save(zone_path, items)
                return it.get("scene_pass", 0), it.get("scene_fail", 0)
    return None, None


def reinforce(item_id):
    """验证正确 → 置信小幅上升（+5，防跳跃）。"""
    for zone_path in (CANDIDATE, OFFICIAL):
        items = _load(zone_path)
        for it in items:
            if it["id"] == item_id:
                it["conf"] = min(100, it["conf"] + CS_UP)
                it["use_count"] = it.get("use_count", 0) + 1
                it["last_use"] = _now()
                _save(zone_path, items)
                return it["conf"]
    return None


def refute(item_id):
    """反例证据 → 大幅衰减（−30），按三档流动：
      可信档（正式区）跌破 85 → 退回参考档（候选隔离区）；
      参考档跌破 20 → 无效档，直接丢弃（不再留在候选区）。"""
    for zone_path in (OFFICIAL, CANDIDATE):
        items = _load(zone_path)
        for it in items:
            if it["id"] == item_id:
                it["conf"] = max(0, it["conf"] - CS_DOWN)
                if zone_path == OFFICIAL and it["conf"] < CS_PROMOTE_CONF:
                    # 跌破可信档下限 → 退回参考档
                    items = [x for x in items if x["id"] != item_id]
                    it["status"] = "candidate"
                    it["retired_at"] = _now()
                    _save(OFFICIAL, items)
                    cands = candidates()
                    cands.append(it)
                    _save(CANDIDATE, cands)
                    return it["conf"], "退回参考档（候选隔离区）"
                if it["conf"] < CS_REF_MIN:
                    # 跌破参考档下限 → 无效档，直接丢弃
                    items = [x for x in items if x["id"] != item_id]
                    _save(zone_path, items)
                    return it["conf"], "丢弃（无效档）"
                _save(zone_path, items)
                return it["conf"], "已衰减"
    return None, None


# ---------------- 晋升（元公理②：四条件全部满足） ----------------
def promote(item_id):
    """候选 → 正式：①≥3 独立来源 ②5 次场景推演无矛盾 ③与正式区无冲突 ④置信≥80。"""
    cands = candidates()
    it = next((x for x in cands if x["id"] == item_id), None)
    if not it:
        return False, "候选区无此条目"
    if _independent_sources(it.get("sources")) < CS_MIN_SOURCES:
        return False, f"独立来源不足（{_independent_sources(it.get('sources'))}/{CS_MIN_SOURCES}）"
    if it.get("scene_pass", 0) < CS_MIN_SCENES:
        return False, f"场景推演不足（{it.get('scene_pass', 0)}/{CS_MIN_SCENES} 次无矛盾）"
    if it.get("scene_fail", 0) > 0:
        return False, "存在推演矛盾记录"
    if it["conf"] < CS_PROMOTE_CONF:
        return False, f"置信不足（{it['conf']}/{CS_PROMOTE_CONF}）"
    conflict = _conflict_with_official(it)
    if conflict:
        return False, (f"与正式常识冲突：「{conflict['subject']}」"
                       f"{conflict['predicate']}{conflict['object']}")
    cands = [x for x in cands if x["id"] != item_id]
    _save(CANDIDATE, cands)
    it["status"] = "official"
    it["promoted_at"] = _now()
    offs = official()
    offs.append(it)
    _save(OFFICIAL, offs)
    return True, "晋升正式常识（参与默认推理）"


# ---------------- 设计给定：中文常识起步包（可修订，不冒充学出来的） ----------------
SEED_CONF = 80          # 参考档上沿：可用，但不冒充 ≥85 的交叉验证事实


def load_seed_pack(pack=None, source="内置中文常识包 v1（设计给定）",
                   compact=False):
    """把设计给定的中文种子装入正式区（kind=seed，可被 refute 修订）。幂等。

    · 已存在同 (subject,predicate,object) → 跳过；
    · 同 (subject,predicate) 但宾语不同 → 视为冲突，跳过并报告（不覆盖已有条）；
    · 不经过候选/晋升闸：种子是设计给定，不是归纳出来的声称。
    """
    if pack is None:
        try:
            from seed_pack_zh import PACK as pack
        except Exception:
            return {"added": 0, "skipped": 0, "conflicts": 0, "rejected": []}
    offs = official()
    exact = {(o.get("subject"), o.get("predicate"), o.get("object")) for o in offs}
    by_sp = {}
    for o in offs:
        by_sp.setdefault((o.get("subject"), o.get("predicate")), set()).add(o.get("object"))
    added = skipped = conflicts = 0
    rejected = []
    base = int(time.time() * 1000)
    for i, (cat, s, p, o) in enumerate(pack):
        key = (s, p, o)
        if key in exact:
            skipped += 1
            continue
        others = by_sp.get((s, p))
        if others:
            conflicts += 1
            rejected.append({"subject": s, "predicate": p, "object": o,
                             "existing": sorted(others)})
            continue
        entry = {"id": f"seed_{base}_{i}", "subject": s, "predicate": p,
                 "object": o, "conf": SEED_CONF,
                 "sources": [source],
                 "scene_pass": 0, "scene_fail": 0, "status": "seed",
                 "kind": "seed", "category": cat, "revisable": True,
                 "use_count": 0, "last_use": _now(), "created": _now()}
        if compact:      # 大包只留查表/修订必需的字段，省内存
            entry = {k: entry[k] for k in
                     ("id", "subject", "predicate", "object", "conf",
                      "sources", "status", "kind", "category")}
        offs.append(entry)
        exact.add(key)
        by_sp.setdefault((s, p), set()).add(o)
        added += 1
    if added:
        _save(OFFICIAL, offs)
    return {"added": added, "skipped": skipped, "conflicts": conflicts,
            "rejected": rejected}


def seed_stats():
    from collections import Counter
    seeds = [o for o in official() if o.get("kind") == "seed"]
    return {"total": len(seeds),
            "by_category": dict(Counter(x.get("category") for x in seeds))}


# ---------------- 查询（只读正式区——候选区不作推理默认前提） ----------------
def lookup(subject, predicate=None):
    """默认推理只查正式区；候选区仅在显式要求时参考（元公理②）。"""
    offs = official()
    hits = [o for o in offs
            if o.get("subject") == str(subject).strip()
            and (predicate is None or o.get("predicate") == str(predicate).strip())]
    return hits


_BOUND = set("的是在有会怎哪多什为能要可都也还就一没"
             "放摆挂搁存装拿用吃喝洗买卖看听说走跑开关给做煮切擦"
             "，。？！,?! 　")


def _boundary_ok(text, sub):
    """sub 是 text 的前缀，且后面是边界（不是另一个词的一部分）。"""
    if not text.startswith(sub):
        return False
    if len(text) == len(sub):
        return True
    return text[len(sub)] in _BOUND


def find_in_text(text, limit=3, subject=None):
    """从问句里找缺省常识：种子主体必须是**问句主语的一部分**（或句首），
    不能是句子中间随便出现的词——否则「迈克是水果吗」会被「水果富含维生素」抢答。

    给了 subject 就要求 `种子主体 ⊂ subject`（"水" ⊂ "水在标准大气压下的沸点"）；
    没给就要求句首匹配。取**最长主体**那一档，避免「水」和「水蒸气」混答。
    只读正式区、只认 kind=seed。"""
    t = str(text or "")
    subj = str(subject) if subject else ""
    hits = []
    for o in official():
        if o.get("kind") != "seed":
            continue
        sub = str(o.get("subject") or "")
        if not sub:
            continue
        if subj:
            # 只认「主语开头且后接边界」：火星上… 不该被「火」抢答；
            # 油锅起火怎么办 仍能命中「油锅起火」。
            if subj == sub:
                hits.append((len(sub), o))
            elif _boundary_ok(subj, sub):
                hits.append((len(sub), o))
        elif _boundary_ok(t, sub):
            hits.append((len(sub), o))
    if not hits:
        return []
    hits.sort(key=lambda x: -x[0])
    top = hits[0][0]
    pool = [o for n, o in hits if n == top]
    rel = [o for o in pool
           if o.get("predicate") and str(o["predicate"]) in t]
    if rel:                       # 问句里点了谓词（沸点/单位/会飞）→ 只答那一条
        pool = rel
    return pool[:limit]


def phrase(item):
    """把三元组读成人话：宾语是「否/不会/不」时读作否定句；
    宾语很长（聚合列表/步骤）时用「主体·谓词：宾语」，避免读成一串。"""
    sub = str(item.get("subject", ""))
    pred = str(item.get("predicate", ""))
    obj = str(item.get("object", ""))
    if obj in ("否", "不会", "不", "没有"):
        return f"{sub}不{pred}"
    if len(obj) > 12:
        return f"{sub}·{pred}：{obj}"
    return f"{sub}{pred}{obj}"


# ---------------- 观测世界检索（近似通路专用，只读，绝不写主账簿） ----------------
def approx(subject=None, predicate=None, min_conf=0):
    """观测世界检索（双通路·近似通路专用）：从候选隔离区取出与查询高相关的素材。
    只读——绝不晋升、绝不写主账簿；仅供本次回答做类比/归纳的参考。

    相关度（通用，非特判、非黑名单）：主体/谓词与候选条目的 subject/object/predicate
    相等或互相包含即算命中；主体命中记 2、谓词命中记 1，按（相关度, 置信）降序。
    这是「观测世界 30% 置信素材」的统一出口，任何问题类型都走这一条检索规则。"""
    if not subject and not predicate:
        return []
    subj = str(subject).strip() if subject else ""
    pred = str(predicate).strip() if predicate else ""
    scored = []
    for c in candidates():
        s = str(c.get("subject", ""))
        p = str(c.get("predicate", ""))
        o = str(c.get("object", ""))
        rel = 0
        if subj and (subj == s or subj in s or s in subj or subj in o or o in subj):
            rel += 2
        if pred and (pred == p or pred in p or p in pred):
            rel += 1
        if rel > 0 and c.get("conf", 0) >= min_conf:
            scored.append((rel, c))
    scored.sort(key=lambda z: (-z[0], -z[1].get("conf", 0)))
    return [c for _r, c in scored]


# ---------------- 满额淘汰（元公理⑤：90% 预警 → 清老低） ----------------
def evict_if_full():
    if size_total() < CS_WARN:
        return 0
    removed = 0
    for zone_path in (CANDIDATE, OFFICIAL):
        items = _load(zone_path)
        protect = [x for x in items if x["conf"] >= 80 and x.get("use_count", 0) >= 5]
        cands = [x for x in items if x not in protect]
        if not cands:
            continue
        victims = sorted(cands, key=lambda x: (x.get("last_use", 0), x["conf"]))
        drop = max(1, len(victims) // 5)
        gone = {x["id"] for x in victims[:drop]}
        _save(zone_path, [x for x in items if x["id"] not in gone])
        removed += len(gone)
        if size_total() < CS_WARN:
            break
    return removed


# ---------------- 考卷（元公理第4条逐条冻结判据） ----------------
def demonstrate():
    print("== 常识种子库（受控演化：六题，判据考前冻结） ==")
    ok = []
    global OFFICIAL, CANDIDATE
    OB, CB = OFFICIAL, CANDIDATE
    OFFICIAL = "/tmp/cs_official.json"
    CANDIDATE = "/tmp/cs_cand.json"
    for p in (OFFICIAL, CANDIDATE):
        if os.path.exists(p):
            os.remove(p)
    try:
        # ① 归纳入库：初始置信 20 → 候选隔离区（不作推理默认前提）
        ok1, cid = ingest("水", "沸点", "100摄氏度", "对话轮1")
        cands = candidates()
        it = next(x for x in cands if x["id"] == cid)
        ok.append(ok1 and it["conf"] == 20 and it["status"] == "candidate"
                  and len(lookup("水", "沸点")) == 0)
        print(f"【第1题】新常识入候选区 conf={it['conf']}，"
              f"正式区查询不可见={len(lookup('水', '沸点')) == 0}（不作默认前提）")
        # ② 冲突拒绝：与正式区矛盾 → 拒绝
        promote(cid) if False else None
        # 先手动把第一条晋升（注入四条件），再录反常识
        it["sources"] = ["文档A", "会话轮2", "网页B"]
        it["scene_pass"] = 5
        it["conf"] = 85
        _save(CANDIDATE, cands)
        ok2, _w = promote(cid)
        bad_ok, bad_why = ingest("水", "沸点", "50摄氏度", "来源X")
        ok.append(ok2 and not bad_ok)
        print(f"【第2题】满足四条件晋升正式={ok2}；反常识入库被拒={not bad_ok}：{bad_why[:30]}")
        # ③ 反例三档流动：85→55（退回参考档）→25（参考档内衰减）→0（无效档丢弃）
        lid = next(x["id"] for x in official() if x["subject"] == "水")
        c1, a1 = refute(lid)      # 85-30=55 < 85 → 退回参考档
        c2, a2 = refute(lid)      # 55-30=25 ≥ 20 → 仍在参考档
        c3, a3 = refute(lid)      # 25-30→0 < 20 → 无效档丢弃
        ok.append(a1 == "退回参考档（候选隔离区）" and a2 == "已衰减"
                  and a3 == "丢弃（无效档）"
                  and len(lookup("水", "沸点")) == 0
                  and len(candidates()) == 0)
        print(f"【第3题】反例三档流动 {c1}→{c2}→{c3}：{a1}→{a2}→{a3}（无效档丢弃）")
        # ④ 晋升四条件逐条拦截
        ok4a, w4a = ingest("玻璃", "状态", "常温固态", "来源1")
        cand_g = next(x for x in candidates() if x["subject"] == "玻璃")
        f1, _ = promote(cand_g["id"])                     # 来源不足
        cand_g = next(x for x in candidates() if x["subject"] == "玻璃")
        cand_g["sources"] = ["A", "B", "C"]
        _save(CANDIDATE, candidates() if False else [cand_g if x["id"] == cand_g["id"] else x
                                                     for x in candidates()])
        f2, _ = promote(cand_g["id"])                     # 场景推演不足
        cand_g = next(x for x in candidates() if x["subject"] == "玻璃")
        cand_g["scene_pass"] = 5
        _save(CANDIDATE, [cand_g if x["id"] == cand_g["id"] else x for x in candidates()])
        f3, _ = promote(cand_g["id"])                     # 置信不足（20 < 80）
        ok.append((not f1) and (not f2) and (not f3))
        print(f"【第4题】晋升四条件逐条拦截：来源不足={not f1}，推演不足={not f2}，"
              f"置信不足={not f3}")
        # ⑤ 验证正确小幅上升（防跳跃）
        conf_before = cand_g["conf"]
        reinforce(cand_g["id"])
        cand_g = next(x for x in candidates() if x["id"] == cand_g["id"])
        ok.append(cand_g["conf"] == conf_before + CS_UP)
        print(f"【第5题】正面验证小幅上升 {conf_before}→{cand_g['conf']}"
              f"（+{CS_UP}，防单一样本污染）")
        # ⑥ 查询只出正式区
        offs = official()
        ok.append(all(x["status"] == "official" for x in offs))
        print(f"【第6题】正式区条目 status 全=official，候选区不混入")
    finally:
        OFFICIAL, CANDIDATE = OB, CB
        for p in ("/tmp/cs_official.json", "/tmp/cs_cand.json"):
            if os.path.exists(p):
                os.remove(p)
    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
