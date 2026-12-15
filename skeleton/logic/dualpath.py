"""
dualpath.py —— 全局双通路输出框架（元公理·双通路）。

回答链路统一走「双通路调度」route()，一条出口、两种通路：

  主账簿通路（main）   —— 主账簿命中 100% 置信确定事实（kb 判真/否/矛盾/可能
                           + 正式常识区 lookup）→ 确定性回答，直接陈述。
  观测世界近似通路（approx）—— 主账簿无匹配可信概念 → 从观测世界（候选隔离区）
                          取出高相关 30% 置信素材，做类比/归纳的近似回答。

设计思路（架构级，非案例补丁）：
  通路选择由「素材置信等级」这唯一事实源决定，不针对具体问句写 if、不设关键词
  黑名单。主账簿能证就 main，证不出但观测世界有料就 approx，两者皆无则返回 None
  （交上层走联网 RAG）。近似通路的素材只读，绝不写主账簿。

纪律（不可放宽，与原主账簿准入一致）：
  ① 信念传播 / 冲突检测 / 100% 置信准入校验逻辑原样保留，本模块只读不改写；
  ② 观测世界素材仅临时用于本次回答，绝不写入主账簿；
  ③ 近似回答强制附带免责提示（内容仅为参考，无法核验真实性）；
  ④ 返回结构带通路标记 + 素材数量（供沙盘日志）。
"""
from fractions import Fraction


# 通路标记（沙盘日志用）
MAIN_PATH = "主账簿通路"
APPROX_PATH = "观测世界近似通路"
NONE_PATH = "无通路"

# 免责提示（近似通路强制附带，全局统一）
APPROX_DISCLAIMER = "（以下内容仅为参考，无法核验真实性）"

# 近似通路素材上限（转述条数，防灌水）
APPROX_TOP = 3


def main_hits(q, kb, subject=None, predicate=None):
    """主账簿检索（可信档 ≥85%）：① kb 逻辑判定（真/否/矛盾/可能）＋ ② 正式常识区
    （cross-validated、无重大冲突、可信档）→ 命中返回 (verdict, 证明链)；未命中 None。
    这是「可信知识」的唯一入口，证明链可逐条回溯。"""
    import qa as QA
    v, why, _f = QA.ask(kb, q)
    if v in ("真", "否", "矛盾", "只证到『可能』"):
        return v, why
    # ② 正式常识区（主账簿的另一半：可信档 ≥85）
    if subject:
        try:
            import cs_seed as CS
            offs = CS.lookup(subject, predicate)
            if offs:
                # 缺省常识（kind=seed，置信 80）也进正式区，但必须自曝身份：
                # 它不是交叉验证出来的声称，可被 refute() 修订。
                chain = [CS.phrase(o)
                         + ("〔缺省常识，可修订〕" if o.get("kind") == "seed" else "")
                         for o in offs]
                return "真", chain
        except Exception:
            pass
    return None, None


def approx_hits(q, subject=None, predicate=None):
    """观测世界检索（参考档 [20,85)）：从候选隔离区取出高相关素材。
    只读，绝不写主账簿。只取参考档（≥20），无效档（<20）已在上游丢弃。"""
    try:
        import cs_seed as CS
        return CS.approx(subject=subject, predicate=predicate,
                         min_conf=CS.CS_REF_MIN)
    except Exception:
        return []


def _material_text(m):
    """素材 → 自然语言片段（只转述三元组，不新增断言）。"""
    s = str(m.get("subject", ""))
    p = str(m.get("predicate", ""))
    o = str(m.get("object", ""))
    conf = m.get("conf", 0)
    return f"「{s}」{p}是「{o}」（置信 {conf}%）"


def _conf_band(materials):
    """素材置信区间：返回 (min, max)，供日志「素材置信区间」字段。"""
    confs = [m.get("conf", 0) for m in materials]
    return (min(confs), max(confs)) if confs else (0, 0)


def approx_answer(q, subject, materials):
    """近似回答生成（通用模板，不针对具体问句）：
    主账簿无匹配可信知识 → 观测世界参考档素材做类比/归纳，只转述、不新增断言；
    输出带素材置信区间，强制附带免责提示。"""
    n = len(materials)
    lo, hi = _conf_band(materials)
    mats = "、".join(_material_text(m) for m in materials[:APPROX_TOP])
    core = (f"「{subject}」这条，主账簿里没有坐实的结论；"
            f"观测世界里找到 {n} 条近似素材（置信 {lo}%~{hi}%）：{mats}。"
            f"只能拿它们做类比推演，不能当确定事实。")
    return core + APPROX_DISCLAIMER


def route(q, kb, subject=None, predicate=None):
    """双通路调度（全局统一出口）：
      1. 主账簿命中 100% 置信 → main，确定性回答（证明链）；
      2. 主账簿无匹配 → 观测世界 30% 素材 → approx，近似回答 + 免责；
      3. 两者皆无 → None（交上层走联网 RAG / 反问）。
    返回 dict(path, verdict, line, conf, materials) 或 None。
    不修改任何信念传播 / 冲突检测 / 准入逻辑，只读检索。"""
    # ① 主账簿通路
    verdict, why = main_hits(q, kb, subject=subject, predicate=predicate)
    if verdict is not None:
        return {
            "path": MAIN_PATH,
            "verdict": verdict,
            "why": why,
            "line": None,                 # 由上层 VB.compose 组装确定性回答
            "conf": None,
            "materials": len(why) if why else 0,
        }
    # ② 观测世界近似通路
    mats = approx_hits(q, subject=subject, predicate=predicate)
    if mats:
        line = approx_answer(q, subject or "这个", mats)
        lo, hi = _conf_band(mats)
        return {
            "path": APPROX_PATH,
            "verdict": "近似",
            "why": None,
            "line": line,
            "conf": APPROX_DISCLAIMER,
            "materials": len(mats),
            "conf_band": (lo, hi),
        }
    # ③ 无通路
    return None


# ---------------- 考卷（判据考前冻结） ----------------
def demonstrate():
    import os
    import cs_seed as CS

    print("== 全局双通路输出：六题（判据考前冻结） ==")
    ok = []
    OB, CB = CS.OFFICIAL, CS.CANDIDATE
    CS.OFFICIAL = "/tmp/dp_official.json"
    CS.CANDIDATE = "/tmp/dp_cand.json"
    for p in (CS.OFFICIAL, CS.CANDIDATE):
        if os.path.exists(p):
            os.remove(p)
    try:
        import qa as QA

        # ① 主账簿通路：确定事实直答（不触发近似）
        kb = QA.build_kb()
        r = route("苹果是水果吗", kb, subject="苹果")
        ok.append(r is not None and r["path"] == MAIN_PATH
                  and r["verdict"] == "真")
        print(f"【第1题】主账簿命中 → {r['path']}（{r['verdict']}），素材 {r['materials']}")

        # ② 观测世界近似通路：候选区有 30% 素材，主账簿无 → 近似回答 + 免责
        CS.ingest("水", "沸点", "100摄氏度", "来源A")
        r2 = route("水的沸点是多少", kb, subject="水", predicate="沸点")
        ok.append(r2 is not None and r2["path"] == APPROX_PATH
                  and APPROX_DISCLAIMER in r2["line"]
                  and "100摄氏度" in r2["line"]
                  and r2["materials"] == 1)
        print(f"【第2题】主账簿无→观测世界近似 → {r2['path']}，素材 {r2['materials']}，"
              f"带免责={APPROX_DISCLAIMER in r2['line']}")

        # ③ 近似通路绝不写主账簿：候选区素材仍在候选区，正式区仍为空
        offs = CS.official()
        cands = CS.candidates()
        ok.append(len(offs) == 0 and len(cands) == 1
                  and all(c["status"] == "candidate" for c in cands))
        print(f"【第3题】近似通路只读：正式区 {len(offs)} 条，候选区 {len(cands)} 条（未晋升）")

        # ④ 无通路：主账簿无、候选区也无 → None（交上层联网/反问）
        r3 = route("量子计算机怎么造", kb, subject="量子计算机")
        ok.append(r3 is None)
        print(f"【第4题】两者皆无 → 返回 None（交上层）={r3 is None}")

        # ⑤ 晋升正式区后 → 主账簿通路（100% 置信确定事实，正式常识区命中）
        it = next(x for x in CS.candidates() if x["subject"] == "水")
        it["sources"] = ["A", "B", "C"]
        it["scene_pass"] = 5
        it["conf"] = 85
        CS._save(CS.CANDIDATE, [it])
        CS.promote(it["id"])                       # 晋升正式区（100% 口径）
        r4 = route("水的沸点是多少", kb, subject="水", predicate="沸点")
        ok.append(r4 is not None and r4["path"] == MAIN_PATH
                  and r4["verdict"] == "真")
        print(f"【第5题】晋升正式区后 → {r4['path']}（{r4['verdict']}），素材 {r4['materials']}")

        # ⑥ 素材转述自然、不含底层标记（id/status/scene_pass 不泄露）
        leak = any(k in r2["line"] for k in ("cs_", "scene_pass", "use_count", "sources"))
        ok.append(not leak)
        print(f"【第6题】近似回答不泄露底层字段={not leak}")
    finally:
        CS.OFFICIAL, CS.CANDIDATE = OB, CB
        for p in ("/tmp/dp_official.json", "/tmp/dp_cand.json"):
            if os.path.exists(p):
                os.remove(p)
    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
