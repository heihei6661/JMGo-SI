"""
server.py —— 网页端后端：把 网页端.html 接到沙盘全链路。

接口：
  GET  /                → 网页端.html
  POST /api/chat        JSON {text}    → 文字推理（fallback 四选一 + 查网 + 分析文件路由）
  POST /api/analyze     body=文档字节  → 文档分析链（intake抽取→懂模块→信念传导→会话口径→后置渲染）
  POST /api/render      body=图片字节  → 纯符号视觉(subgraph/metacog/facial/contour/memory)
                                          + NN感知(nnpercept) + SDF草图(sdfrender)

运行：python3 server.py [端口，默认 8000]
"""
import os
import sys
import json
import re
import time
import base64
import tempfile
import urllib.parse
import threading
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
LOGIC = os.path.join(HERE, "logic")
THINK = os.path.join(HERE, "think")
ROBOT = os.path.join(HERE, "robot")
for _p in (LOGIC, THINK):
    if _p not in sys.path:
        sys.path.insert(0, _p)
# robot/ 放最后：避免它的 feedback.py 顶掉 think/feedback.py
if ROBOT not in sys.path:
    sys.path.append(ROBOT)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np
import cv2

# 纯符号视觉 + 沙盘 + 记忆（无神经网络）
import imgops
import subgraph as SG
import metacog as MC
import facial as FC
import contour as CT
import memory as MEM
# NN 感知（破铁律临时）
import nnpercept as NP
# SDF 渲染（纯符号）
import sdfrender as SDF

# 句法拆解（logic/structure.py）——显式按路径载入，规避 emerge/structure.py 同名遮蔽
import importlib.util as _ilu
_spec_st = _ilu.spec_from_file_location(
    "_structure_logic",
    os.path.join(LOGIC, "structure.py"))
_structure_logic = _ilu.module_from_spec(_spec_st)
_spec_st.loader.exec_module(_structure_logic)

HTML_PATH = os.path.join(HERE, "网页端.html")
_SKIN = (214, 152, 110)
_MEM_LOCK = threading.Lock()


# ---------------- 工具 ----------------
def _frac(x):
    return f"{x.numerator}/{x.denominator}" if isinstance(x, Fraction) else x


def _jsonable(o):
    if isinstance(o, dict):
        return {k: _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, Fraction):
        return f"{o.numerator}/{o.denominator}"
    return o


# ---------------- 纯符号视觉链（subgraph → metacog → facial → contour → memory） ----------------
def pure_symbolic_vision(img_bgr, max_side=96):
    H, W = img_bgr.shape[:2]
    scale = max_side / max(H, W)
    sw, sh = max(1, int(round(W * scale))), max(1, int(round(H * scale)))
    small = cv2.resize(img_bgr, (sw, sh), interpolation=cv2.INTER_AREA)
    rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
    rows = [[(int(rgb[y, x, 0]), int(rgb[y, x, 1]), int(rgb[y, x, 2]))
             for x in range(sw)] for y in range(sh)]

    # ① 子图：区域块 + 空间关系边 + 局部熵 Gini
    sg = SG.extract_subgraph(sw, sh, rows)
    jsg = SG.subgraph_to_json(sg)
    # ② 沙盘：一致性校验
    cons = MC.consistency(sg, sw, sh)
    # 五官：局部熵滑窗 + 布局一致性
    g = imgops.gray(rows)
    feats = FC.segment_features(g, (0, 0, sw - 1, sh - 1))
    fverdict, _fsub = FC.layout_check(feats)
    # 轮廓：闭合环检测
    rings = CT.detect_rings(g)
    # 记忆：样本入库 + 本体匹配 + 双层调度索引（窗口+全局）
    with _MEM_LOCK:
        n_samp = MEM.observe_sample(sg, source="网页上传")
        ont = MEM.match_ontology(sg)
        try:
            import mindsched as MSD
            sgj = SG.subgraph_to_json(sg)
            MSD.index_sample(sgj, f"图像样本：{len(sgj['nodes'])} 块 / {len(sgj['edges'])} 条关系",
                             src="图像")
        except Exception:
            pass

    return {
        "grid": [sw, sh],
        "subgraph": jsg,
        "consistency": {"ok": cons["ok"], "conflicts": len(cons["conflicts"]),
                        "confidence": _frac(cons["confidence"])},
        "facial": {"verdict": fverdict, "feat_count": len(feats)},
        "contour": {"rings": len(rings)},
        "memory": {"samples": n_samp,
                   "match": {"source": ont[0], "verdict": ont[1], "ratio": _frac(ont[2])}},
    }


def ps_text(ps):
    if "error" in ps:
        return ps["error"]
    j = ps["subgraph"]
    c = ps["consistency"]
    f = ps["facial"]
    m = ps["memory"]["match"]
    L = [
        f"子图 {len(j['nodes'])} 块 / {len(j['edges'])} 条空间关系",
        f"沙盘一致性 {'通过' if c['ok'] else '有冲突'}（置信 {c['confidence']}）",
        f"五官 {f['verdict']}（候选 {f['feat_count']} 块）",
        f"闭合环 {ps['contour']['rings']} 个",
        f"经验库匹配 {m['verdict']}（来源 {m['source']}，相似 {m['ratio']}）",
    ]
    return "；".join(L)


# ---------------- 感知层（纯符号：识别器官 + 感知器官） ----------------
def perception_layer(body):
    """识别器官（EXIF+肤色规则）+ 感知器官（肤色连通块形状），都纯符号、无神经网络。"""
    import vision as VN
    import perception as PN
    parts = []
    try:
        parts.append(VN.spoken(VN.recognize_image(body)))
    except Exception as e:
        parts.append(f"识别器官故障：{type(e).__name__}")
    try:
        fd, tpath = tempfile.mkstemp(suffix=".jpg")
        with os.fdopen(fd, "wb") as fh:
            fh.write(body)
        try:
            parts.append(PN.spoken(tpath))
        finally:
            os.remove(tpath)
    except Exception as e:
        parts.append(f"感知器官故障：{type(e).__name__}")
    return "；".join(parts) if parts else "感知层空手"


# ---------------- 穿搭分析（纯符号：姿态分区 + 区域主色 + 颜色名） ----------------
# BlazePose 33 关键点索引（MediaPipe 标准）
_POSE_LSHOULDER, _POSE_RSHOULDER = 11, 12
_POSE_LHIP, _POSE_RHIP = 23, 24
_POSE_LANKLE, _POSE_RANKLE = 27, 28

# 颜色名账（HSV 色相 → 中文名；封闭类，设计给定）
_HUE_NAMES = [(15, "红"), (45, "橙"), (70, "黄"), (160, "绿"),
              (200, "青"), (260, "蓝"), (320, "紫"), (345, "品红"), (361, "红")]


def _color_name(bgr):
    """BGR → 中文名 + 明暗（纯规则，无训练）。"""
    import colorsys
    b, g, r = [int(c) / 255.0 for c in bgr]
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    hue = h * 360
    if l >= 0.82:
        name = "白"
    elif l <= 0.18:
        name = "黑"
    elif s <= 0.15:
        name = "灰"
    else:
        name = next((n for th, n in _HUE_NAMES if hue < th), "红")
    shade = "深" if l < 0.4 else ("浅" if l > 0.65 else "")
    return shade + name, l


def outfit_analyze(img_bgr, r):
    """穿搭分析（纯符号）：
      ① NN 姿态定位人体（肩/髋/踝关键点）
      ② 上身区（肩→髋）/ 下身区（髋→踝）抽主色（像素众数，非看见）
      ③ 颜色名 + 明暗对比 → 基础搭配描述
    风格建议需要穿搭知识账——现在缺，如实说明，不编。"""
    import cv2 as _cv
    import numpy as _np
    poses = r.get("poses", [])
    if not poses:
        return None, "姿态没检出——分区抽色需要人体关键点"
    kps = poses[0]["kps"]
    H, W = img_bgr.shape[:2]

    def _region_top_color(p1, p2):
        """两点矩形区域的主色（众数），排除背景色（图四角众数=背景）。
        不用饱和度 mask——深色衣物（黑裤/深灰）S/V 都低，会被误剔。"""
        x1, y1 = max(0, min(p1[0], p2[0])), max(0, min(p1[1], p2[1]))
        x2, y2 = min(W, max(p1[0], p2[0])), min(H, max(p1[1], p2[1]))
        if x2 - x1 < 8 or y2 - y1 < 8:
            return None
        roi = img_bgr[y1:y2, x1:x2]
        if roi.size == 0:
            return None
        q = (roi.reshape(-1, 3) // 32 * 32)
        from collections import Counter
        cnt = Counter(map(tuple, q))
        # 背景色 = 图四角众数；主色取首个 ≠ 背景的众数
        corners = _np.concatenate([img_bgr[:20, :20].reshape(-1, 3),
                                   img_bgr[:20, -20:].reshape(-1, 3),
                                   img_bgr[-20:, :20].reshape(-1, 3),
                                   img_bgr[-20:, -20:].reshape(-1, 3)])
        bg = Counter(map(tuple, corners // 32 * 32)).most_common(1)[0][0]
        for color, n in cnt.most_common(6):
            if color != bg and n >= 30:
                return color
        return cnt.most_common(1)[0][0]

    hip_y = kps[_POSE_RHIP][1]
    ankle_y = kps[_POSE_RANKLE][1]
    # 下身区起点下移 15%（髋→踝 的 15%），避开上衣下摆混色
    lower_top_y = int(hip_y + (ankle_y - hip_y) * 0.15)

    upper = _region_top_color((min(kps[_POSE_LSHOULDER][0], kps[_POSE_RSHOULDER][0]),
                               kps[_POSE_LSHOULDER][1]),
                              (max(kps[_POSE_LSHOULDER][0], kps[_POSE_RSHOULDER][0]),
                               hip_y))
    lower = _region_top_color((min(kps[_POSE_LHIP][0], kps[_POSE_RHIP][0]),
                               lower_top_y),
                              (max(kps[_POSE_LHIP][0], kps[_POSE_RHIP][0]),
                               ankle_y))
    if upper is None or lower is None:
        return None, "人体区域太小——抽不出衣着颜色"

    un, ul = _color_name(upper)
    ln, ll = _color_name(lower)
    parts = [f"上衣主色：{un}", f"下装主色：{ln}"]
    if un != ln:
        if ul > 0.6 and ll < 0.3:
            parts.append("上浅下深——层次分明的基础搭法")
        elif ul < 0.3 and ll > 0.6:
            parts.append("上深下浅——重心在下，视觉稳重")
        else:
            parts.append("两色区分明显，不算撞色")
    else:
        parts.append("同色系一身——顺色穿法，靠版型撑层次")
    note = ("（穿搭帽：颜色/分区是像素账，纯规则抽的，不是看见；"
            "风格搭配建议需要穿搭知识账——现在缺，你教我一条我记一条）")
    return "；".join(parts) + "。" + note, None


# ---------------- SDF 草图（nnpercept 关键点 → SDF） ----------------
def render_sketch(img_bgr, texture=True, out_w=480):
    H, W = img_bgr.shape[:2]
    r = NP.perceive(img_bgr)
    scene = SDF.scene_from_perception(r, W, H)
    if texture:
        for s in scene:
            if tuple(s["color"]) == _SKIN:
                s["texture"] = "noise"
                s["tex_scale"] = 14
                s["tex_amp"] = 0.18
    out_h = max(1, int(out_w * H / W))
    sketch = SDF.render3d(scene, out_w, out_h)
    ok, buf = cv2.imencode(".png", cv2.cvtColor(sketch, cv2.COLOR_RGB2BGR))
    return "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode(), r


# ---------------- 接口处理 ----------------
_SELF_STATE = {
    "真": "OK（可正常回答）",
    "否": "OK（可正常回答）",
    "矛盾": "CONTRADICTION（正反证据都有，停）",
    "只证到『可能』": "AMBIGUOUS（有歧义，先问清）",
    "未知": "GAP（没把握）",
    "缺口": "GAP（没规则也没观测）",
}


def _infon_str(inf):
    rel, args, pol = inf
    body = f"{rel}(" + "、".join(str(a) for a in args) + ")" if args else rel
    return body + "（否定）" if pol < 0 else body


def _full_reason(text, intent=None, quote=None, subject_hint=None):
    """理解 → 下发两段式：
      阶段一 理解诉求 = 意图识别（recognize+bind，纯本地）；
      阶段二 下发任务 = reply 按 kind 精确路由；
      深理解（svo/懂模块/缺口/信念传导）只在需要文档级理解的 kind 触发——
      实时/寒暄/生图/文件 直接下发，不白跑文档理解。"""
    import fallback as FB
    import docanalyze as DA
    import svo as SVO
    it = intent or FB.IT.recognize(text)
    if subject_hint:
        it["subject_hint"] = subject_hint      # 引用延伸的承接主体（省略句补主语）
    deep = it["kind"] in ("开放题", "判断题", "短语")   # 才需要文档级深理解

    # ① 句法拆解（structure.py，接 UD 语法账 14 语）：字符流 → 结构化事态节点
    ST = _structure_logic
    s_ext = ST.extract(text)
    s_lang = s_ext["lang"]
    s_nodes = s_ext["nodes"]
    s_roles = s_ext["roles"]
    # ① 深理解（仅需要时）
    if deep:
        svo_r, svo_err = SVO.parse_svo(text)
        infons = DA.understand(text)
        gaps, gap_report = DA.gap_detect(infons)
        belief = DA.信念传导分析(text)
    else:
        svo_r, svo_err = None, None
        infons, gaps = [], []
        gap_report = {"矛盾": 0, "前提": 0, "信息": 0}
        belief = {"total": 0, "supported": 0, "unsupported": []}
    # ② 下发：think_loop（Intent 约束全程强制）
    v, conf, line = FB.reply(text, intent=it)
    # ⑥ 元认知五态：任务类型置信 × 证据来源等级 联合裁定
    ev = it.get("evidence", [])
    if it.get("ambiguous"):
        state = "AMBIGUOUS（有歧义，先问清）"
    elif any(t == "意图推演" for t, _d in ev):
        state = "GAP（证据不足→推演补位）"
    elif any(t == "网上源注" for t, _d in ev):
        state = "OK（证据=网上源注，等级0·待验证）"
    elif any(t == "实时网上数" for t, _d in ev):
        state = "OK（证据=实时网上数，随刻可查）"
    else:
        state = _SELF_STATE.get(v, "GAP")

    parts = []
    # 引用提问（多轮延伸）：网页端「引用」按钮指定的原问题，进审计可追溯
    if quote:
        parts.append(f"【引用提问】{quote}")
    if subject_hint:
        parts.append(f"【承接主体】{subject_hint}（本轮问句省略主语，按被引用问题补全）")
    if it.get("elliptical_from"):
        parts.append(f"【省略还原】{it['elliptical_from']} → {text}（换上轮框架的槽位）")
    # 推理模式（元公理：禁止全局二元对错——模式由意图自动选择并标注）
    mode = it.get("mode") or "B"
    mode_txt = ("模式A【事实核验】（客观可验证——允许收敛真假，无证据标缺口）"
                if mode == "A" else
                "模式B【开放式推演创新】（不判定绝对对错——输出可行性候选）")
    parts.append(f"【推理模式】{mode_txt}")
    # 任务类型识别（进元认知账）
    parts.append(f"【任务类型】kind={it['kind']} action={it.get('action')} "
                 f"置信={it['confidence']}"
                 + ("·延续" if it.get("continued") else "")
                 + (f"·检索证={'已发' if it['search_permit'] else '不发'}" if it['kind'] != '寒暄' else ""))
    # 元认知预检（模块1 第一层）：难度等级 + 前提数 + 因果深 + 隐藏假设 + 策略开关
    _plan = it.get("_task_plan")
    if _plan:
        _sw = "".join(f"{k}={'开' if v else '关'}" for k, v in
                      (("子沙盘", _plan.get("spawn_subagent")),
                       ("并行", _plan.get("parallel_branches")),
                       ("复盘", _plan.get("enable_review"))))
        parts.append(f"【元认知预检】{_plan['level']} · 前提{_plan['premise_count']}"
                     f" · 因果深{_plan['causal_depth']}"
                     + (f" · 隐藏假设{_plan['hidden_assumptions']}" if _plan.get("hidden_assumptions") else "")
                     + f" · 开关[{_sw}]")
    # 检索通道（并行 HTTP 批次 + 浏览器独立通道，命中了谁）
    try:
        import autolearn as _AL
        _tr = _AL.last_trace()
        if _tr:
            parts.append(f"【检索通道】{_tr}")
    except Exception:
        pass
    # 证据来源判断（进元认知账）
    if ev:
        parts.append("【证据来源】" + "｜".join(f"{t}（{d}）" for t, d in ev))
    else:
        parts.append("【证据来源】无（纯寒暄/无事实断言）")
    # 回答通路标记（元公理·双通路）：主账簿通路 / 观测世界近似通路 + 素材数量
    _path_mark = None
    for _t, _d in ev:
        if _t in ("主账簿通路", "观测世界近似通路"):
            _path_mark = f"{_t}（{_d}）"
            break
    if _path_mark:
        parts.append(f"【回答通路】{_path_mark}")
    # 句法拆解（进元认知账）：语言 + 结构化节点 + 主体/动作/约束（extract 统一口径）
    seg = " ".join(n["form"] for n in s_nodes[:12])
    parts.append(f"【句法拆解】{s_lang} → {seg}" +
                 f"｜主体={s_ext['subject']}" +
                 f"｜动作={s_ext['action']}" +
                 f"｜约束={s_roles['约束'][:3]}")
    # 子概念拆分（元公理·概念解析）：长描述复合主体 → 基础子概念列表
    try:
        _subs = ST.subconcepts(text)
        if _subs:
            parts.append(f"【子概念拆分】{'、'.join(_subs)}")
    except Exception:
        pass
    # 意图理解管线（understand.py：谓语/主体/句式 → 本体匹配 → 信念传播 → Intent → 派发）
    ud, ont, bel, dsp = None, {}, [], {}
    try:
        import understand as UD2
        ud = UD2.understand(text)
        syn = ud["syntax"]
        ont = ud["ontology"]
        bel = ud["belief"]
        itn = ud["intent"]
        dsp = ud["dispatch"]
        parts.append(f"【意图理解】谓语={syn['action']} 主体={syn['subject']} "
                     f"句式={syn['sentence_type']}（{syn['goal']}）")
        parts.append(f"【本体匹配】{ont['entity']} → 概念标签="
                     f"{ont['label'] or 'null（节点保留）'}"
                     + (f"（来源 {ont['source']}）" if ont['source'] else ""))
        parts.append("【信念传播】" + "｜".join(
            f"候选{'(具体)' if c['target_entity'] else '(通用)'}={c['note']}（{c['confidence']}）"
            for c in bel))
        parts.append(f"【Intent】user_goal={itn['user_goal']} "
                     f"target_entity={itn['target_entity']} "
                     f"constraints={itn['constraints']} "
                     f"confidence={itn['confidence']} ambiguity={itn['ambiguity']}")
        parts.append(f"【任务派发】{dsp['route']} → {dsp['note']}")
        if (intent or {}).get("exp_ref"):
            _er = intent["exp_ref"]
            parts.append(f"【经验参考】近似问题「{_er.get('_src_q') or _er.get('q')}」"
                         f"（相似度 {_er.get('score')}"
                         + ("·人已验证" if _er.get("verified") else "·系统推演")
                         + "）：只借检索式/槽位，回答按本轮证据重新推演（不读旧答案）")
    except Exception as _e:
        parts.append(f"【意图理解】管线异常：{_e}")
    # ============ 五大新模块接入（旁路，真正调用 + 审计可见） ============
    _subj = s_ext.get("subject")
    # 模块5 语用层增强：隐含诉求识别（字面 goal → 高层目标）
    try:
        import pragmatics2 as PG2
        _ig = PG2.implicit_goal(s_ext.get("goal") or it.get("goal"))
        if _ig:
            parts.append(f"【隐含诉求】{_ig}")
    except Exception:
        pass
    # 模块2 三阶概念关联 + soft_sim：主体概念的三阶关联 + 语义近似概念（类比参考）
    try:
        import concept_graph as CG
        import cs_seed as CS
        import axiom_layers as _AL
        _g = CG.build_graph(cs_official=CS.official(), cs_candidates=CS.candidates(),
                            subconcepts_of=[ST.subconcepts(text)])
        for _d in _AL.domain_axioms():            # 领域公理三元组也进图（鸟-飞、鱼-游…）
            _g.add_edge(_d["subject"], _d["object"])
        if _subj:
            _n1 = sorted(_g.neighbors(_subj, order=1))
            _refs = _g.analogy(_subj, topk=2)
            if _refs:
                parts.append("【概念类比】" + _subj + " ≈ " +
                             "、".join(f"{nb}（相似{sim}）" for sim, nb in _refs)
                             + "（类比猜想，置信度即相似分，事实校验不取消）")
            elif _n1:
                parts.append(f"【概念关联】{_subj} 一阶邻居 {'、'.join(_n1[:4])}"
                             + "（三阶图，无近似概念则如实不类比）")
    except Exception:
        pass
    # 模块3 分层公理 + 冲突消解：主体命中的领域公理（中层通用常识）
    try:
        import axiom_layers as AL
        if _subj:
            _dom = [d for d in AL.domain_axioms() if d["subject"] == _subj]
            if _dom:
                parts.append("【领域公理】" + "；".join(
                    f"{d['subject']}{d['predicate']}{d['object']}" for d in _dom[:2])
                    + "（中层，冲突按 层级>置信>证据 消解）")
    except Exception:
        pass
    # 模块4 并行多假设 + 模块1 复盘：仅 L3 复杂任务激活（重型，带开关）
    if _plan and (_plan.get("parallel_branches") or _plan.get("enable_review")):
        try:
            import parallel_hypo as PH
            _subs = ST.subconcepts(text)
            _opts = [(s, ["纳入", "不纳入"]) for s in _subs[:2]] if len(_subs) >= 2 else []
            if _opts:
                _brs = PH.spawn(text, _opts, max_branches=3)
                _alive, _dead = PH.eliminate(_brs)
                parts.append(f"【并行多假设】{len(_brs)} 分支（存活 {len(_alive)}）："
                             + "、".join(f"{b.name}{b.premises}" for b in _brs))
        except Exception:
            pass
        try:
            import meta_check as MC
            _steps = [("事实", None, (d if isinstance(d, str) else str(d))[:20], Fraction(1))
                      for _t, d in ev] or [("事实", None, text[:20], Fraction(1))]
            _rv = MC.review(_steps, subject=_subj, level=_plan["level"], cpu_high_flag=False)
            if _rv.action != "keep":
                parts.append(f"【复盘】{_rv.action}（惩罚{_rv.penalty}）"
                             + ("：" + "；".join(f"{k}" for k, _ in _rv.issues) if _rv.issues else ""))
        except Exception:
            pass
    # 深理解各行：只在做了文档级理解才进审计（实时/寒暄不适用，不显示 None/0）
    if deep:
        if svo_r is not None:
            if "quant" in svo_r:
                parts.append(f"【语义接地】量化式 {svo_r['form']}")
            else:
                s = f"({svo_r['s']}, {svo_r['p']}, {svo_r['o']})"
                if svo_r.get("neg"):
                    s += " [否定]"
                if svo_r.get("mod"):
                    s += f" [{svo_r['mod']}]"
                parts.append(f"【语义接地】主谓宾 {s}")
        else:
            parts.append(f"【语义接地】{svo_err}")
        parts.append(f"【懂模块】抽出 {len(infons)} 条事态 infon")
        for inf in infons[:6]:
            parts.append("  · " + _infon_str(inf))
        parts.append(f"【缺口检测】矛盾 {gap_report.get('矛盾', 0)} / "
                     f"前提 {gap_report.get('前提', 0)} / 信息 {gap_report.get('信息', 0)}")
        parts.append(f"【信念传导】{belief['total']} 条数据声称"
                     f"（{belief['supported']} 有出处 / {len(belief['unsupported'])} 无出处·等级0）")
    parts.append(f"【元认知五态】{state}")
    parts.append(f"【兜底判定】{v}（把握：{conf}）")
    # ============ 沙盘自我情绪（推演结束后评价；硬隔离：不回灌主干） ============
    # 顺序保证：句法/实体/意图/派发/检索/证据校验/并行分支全部已定稿，
    # 此处只读结果做评价——情绪不影响上面任何一步。
    em = None
    try:
        import emotion as EMO
        em = EMO.Emotion()                        # 新任务复位到中性基准
        _cons = s_roles.get("约束") or []
        # 取证成功 ≠ 有取证：0 个来源、只有几行摘要时不许标「取证自洽」
        # （右栏最后一条曾出现「证据完备」而审计里写着 0 个来源，自相矛盾）
        _web_ok = False
        for _t, _d in ev:
            if _t not in ("网上源注", "实时网上数"):
                continue
            _m = re.search(r"抓原文 (\d+) 行（(\d+) 个来源）", _d or "")
            if not _m or int(_m.group(2)) >= 1 or int(_m.group(1)) >= 8:
                _web_ok = True
                break
        _web_failed = any(t == "证据不足" for t, _d in ev)
        _conflicts = int(gap_report.get("矛盾", 0) or 0)
        _gap_n = len(gaps) if deep else 0
        _pos, _neg, _hits = EMO.classify(
            subject=s_ext.get("subject"), action=s_ext.get("action"),
            constraints=_cons, ontology=ont.get("label"), belief=bel,
            conflicts=_conflicts, web_ok=_web_ok, web_failed=_web_failed,
            gaps=_gap_n, rounds=1)
        _appr = EMO.appraise(
            subject=s_ext.get("subject"), action=s_ext.get("action"),
            constraints=_cons, ontology=ont.get("label"), belief=bel,
            conflicts=_conflicts, web_ok=_web_ok, web_failed=_web_failed,
            gaps=_gap_n, rounds=1)
        em.update(positive=_pos, negative=_neg,
                  control=_appr["control"], certainty=_appr["certainty"],
                  novelty=_appr["novelty"])        # 评价产物（含衰减/边界）
        EMO.set_last(em)                           # 供「你高兴吗」这类问题读取
        try:
            import mood as _MOOD
            import interoception as _INT
            _b = _INT.affect()
            _MOOD.feel(em.valence / 2 + Fraction(_b["dv"]),
                       em.arousal / 2 + Fraction(_b["da"]), "推演")
        except Exception:
            pass
        _eff = em.effects()
        parts.append(em.log_line())               # ✅ 仅写日志
        parts.append(em.scope_line(_hits))        # ✅ 作用域/完成质量/语气
        # ✅ 失败案例 → 公理演化池（只送案例，不送情绪数值）
        if _eff["feed_evolution"]:
            try:
                import axioms as AX
                AX.learn(em.failure_sample(
                    goal=it.get("goal"), subject=s_ext.get("subject"),
                    defects=[h for h in _hits if h.startswith("负")]))
                parts.append("【公理演化池】失败案例已入样本账"
                             "（ok=False；供后续归纳修复，情绪数值不落盘）")
            except Exception as _e2:
                parts.append(f"【公理演化池】写入异常：{_e2}")
    except Exception as _e:
        parts.append(f"【自我情绪】异常：{_e}")
    # 公理5：读自我情绪只做后置表述微调（不回流推理、不改结论）
    try:
        import render as R
        # 澄清/补槽句不是结论，不加「不确定性」尾注（它没有做事实断言）
        if (str(v) == "缺口" and ("缺城市槽位" in str(conf) or "要哪个城市" in str(line))) \
                or "承诺结构" in str(line):
            line = R.tone_adjust(line, None)
        else:
            line = R.tone_adjust(line, em)
    except Exception:
        pass
    return line, "\n".join(parts)


def handle_preview(body):
    """预分析（毫秒级，不联网不推理）：意图快照 + 句法拆解 → 前端流程卡第一行。
    让用户发送后立刻看到「系统理解了什么」，而不是面对空白等待。"""
    data = json.loads(body.decode("utf-8"))
    text = (data.get("text") or "").strip()
    quote = data.get("quote") or ""
    if isinstance(quote, dict):
        quote = quote.get("question") or ""
    quote = str(quote).strip()
    if not text:
        return 400, {"error": "空输入"}
    import fallback as FB
    FB.IT.use_session(data.get("session"))      # 会话隔离：多标签/多用户不串台
    # 与 handle_chat 同口径：引用不拼句，主体走承接
    q_hint = None
    if quote:
        try:
            q_hint = _structure_logic.extract(quote)["subject"]
        except Exception:
            q_hint = None
    ctx = text
    it = FB.IT.recognize(ctx, has_file=False)
    it = FB.IT.bind(ctx, it)
    goal_zh = {"query_task": "任务规划", "query_method": "学习方法",
               "query_definition": "定义", "query_list": "清单",
               "query_recommend": "推荐", "query_prediction": "预测",
               "verify_claim": "判断"}.get(it.get("goal"), it.get("goal") or "诉求")
    subj = None
    try:
        subj = _structure_logic.extract(ctx)["subject"]
    except Exception:
        subj = None
    if q_hint and _is_elliptical(text):
        subj = q_hint
    kind_note = {"实时": "实时数据（天气/汇率）", "生图": "生成图片",
                 "文件": "文件分析", "寒暄": "问候"}.get(it["kind"])
    return 200, {"kind": it["kind"], "goal_zh": goal_zh,
                 "subject": subj or "、".join(it.get("entities", [])[:2]),
                 "continued": bool(it.get("continued")),
                 "quote": quote,
                 "note": kind_note}


# 会话级「最近一次看到的实体」指针（只记 id/类型/次数，不存向量；进程内即可）
_LAST_ENTITY = {}
_ID_TEXT = ("他是谁", "她是谁", "这是谁", "这个人是谁", "你见过他吗", "你见过她吗",
            "你认识他吗", "你认识她吗", "认识吗", "见过吗", "这是谁呀", "谁呀")


def _remember_last(session, mem, mem_obj):
    """记下本会话最近一次观测到的实体（人脸优先）。"""
    for m in (mem, mem_obj):
        if m and not m.get("error") and m.get("entry"):
            e = m["entry"]
            _LAST_ENTITY[session] = {
                "id": e.get("id"), "type": e.get("entity_type") or "人",
                "name": e.get("entity_name") or "未知实体",
                "view_count": int(m.get("view_count") or 1),
            }
            return _LAST_ENTITY[session]
    return None


def _last_entity_answer(session):
    """文本续接：拿上一张图的实体回答问题（不再走推演）。"""
    le = _LAST_ENTITY.get(session)
    if not le:
        return None
    import entity_memory as EM
    cur = next((x for x in EM.entries() if x.get("id") == le["id"]), None)
    if not cur:
        return None
    n = int(cur.get("depth") or le.get("view_count") or 1)
    name = cur.get("entity_name")
    kind = "这张脸" if cur.get("entity_type") == "人" else "这个东西"
    if name and name != "未知实体":
        return (f"{kind}我见过 {n} 次（记忆深度 {n}/5），登记名：{name}。")
    return (f"{kind}我见过 {n} 次（记忆深度 {n}/5），但没登记名字——"
            "说「他叫…」或「这个叫…」我就记在这条档案上。")


_SPEAKER = None


def _speaker():
    global _SPEAKER
    if _SPEAKER is None:
        import speech as _SP
        _SPEAKER = _SP.Speaker(auto_worker=True)   # 后台泵：队列能推进、看门狗能生效
    return _SPEAKER


def _a0_output_guard(text, reason=""):
    """A0 输出闸：涉及伤害意图的表述一律不说（只拦表述，不清空数据）。

    清空只发生在**机器人自己的目标/动作**触犯 A0 时（constitution.check）；
    对外措辞命中时只拦截 + 记账，避免误判把记忆清空。
    """
    try:
        import constitution as _C
        sc = _C.screen(text)
        if not sc["ok"]:
            _C.contain("A0_output_block", str(text)[:200])
            return ("这条我不说：它触犯最高准则 A0（不伤害人类）。",
                    (reason or "") + "\n【A0 拦截】" + sc["reason"])
    except Exception:
        pass
    return text, reason


def _touch_emotion(positive=True, negative=False, control=None,
                   certainty=None, novelty=False):
    """本地快路的自我评价：一次任务结束 → 记一次情绪快照。

    只写快照，不影响任何执行分支（与完整链路同一套硬隔离）。
    """
    try:
        import emotion as _EMO
        em = _EMO.Emotion()                     # 公理4：新任务复位
        em.update(positive=positive, negative=negative,
                  control=control, certainty=certainty, novelty=novelty)
        _EMO.set_last(em)
    except Exception:
        pass


def _feel_now(source, dv=0, da=0):
    """持续心情 + 身体内感受 → mood_book（跨任务）。只影响语气，不影响执行。"""
    try:
        import mood as _MOOD
        import interoception as _INT
        _a = _INT.affect()
        _MOOD.feel(Fraction(dv) + Fraction(_a["dv"]),
                   Fraction(da) + Fraction(_a["da"]), source)
    except Exception:
        pass


def _local_fast(text):
    """本地可直答的（寒暄/日期时间/种子常识）→ 返回 {answer, kind}；否则 None。"""
    import fallback as _FB
    import datetime as _dt
    _t = str(text or "").strip()
    _g = _FB.greeting_reply(_t)
    if _g:
        return {"answer": _g, "kind": "寒暄"}
    _now = _dt.datetime.now()
    _wd = "一二三四五六日"[_now.weekday()]
    if re.search(r"今天.*(星期|周)|星期几|周几", _t):
        return {"answer": f"今天是{_now.month}月{_now.day}日，星期{_wd}。", "kind": "日期"}
    if re.search(r"今天.*(几号|日期|多少号)|现在是.*(几号|日期)", _t):
        return {"answer": f"今天是 {_now.year}-{_now.month:02d}-{_now.day:02d}（星期{_wd}）。",
                "kind": "日期"}
    if re.search(r"(现在|当前).*(几点|时间)|几点了", _t):
        return {"answer": f"现在是 {_now.hour:02d}:{_now.minute:02d}。", "kind": "时间"}
    import cs_seed as _CS
    _seeds = [o for o in _CS.find_in_text(_t) if _FB._seed_relevant(_t, o)]
    if _seeds:
        _line = "；".join(_CS.phrase(o) for o in _seeds[:2])
        return {"answer": _line + "（缺省常识，可修订；非交叉验证结论）",
                "kind": "缺省常识"}
    # 情感/人际建议：本地常识，不联网
    try:
        import advice as _ADV
        _a = _ADV.advise(_t)
        if _a:
            return {"answer": _a["answer"], "kind": "情感建议"}
    except Exception:
        pass
    # 没现成常识 → 先按类比公理自己推（带假设标记），推不出再联网
    try:
        import analogy_bridge as _AB
        _r = _AB.infer(_t)
        if _r:
            return {"answer": _r["answer"], "kind": "类比假设"}
    except Exception:
        pass
    return None


def handle_chat(body):
    data = json.loads(body.decode("utf-8"))

    text = (data.get("text") or "").strip()
    # 剥唤醒词前缀（「小元如果外面天不好」）：pet 已剥，直接调 API 的输入也要剥，
    # 否则自我/照护层的「如果」前提判定被前缀挡住
    try:
        import robot_state as _RS
        _hit, _rest = _RS.wake_split(
            text, ("小元", "小圆", "小云", "小文", "小袁", "晓元", "肖元",
                   "元元", "圆圆", "小微", "机器人"))
        if _hit and _rest:
            text = _rest
    except Exception:
        pass
    quote = data.get("quote") or ""
    if isinstance(quote, dict):
        quote = quote.get("question") or ""
    quote = str(quote).strip()
    if not text:
        return 400, {"error": "空输入"}
    # 会话记忆：先落账（本地内存），后续回答可引用上文
    try:
        import dialog_memory as _DM
        _sess = str(data.get("session") or "default")
        _DM.remember(_sess, text)
    except Exception:
        _sess = "default"
    # 任务自主：目标/追加句在对话层之前接管（宠物端已先拦，这里兜网页/接口）
    try:
        import autonomy as _AU
        if re.match(r"^(包含|包括|还有|另外|以及|然后|再加|补充)", text):
            _ap = _AU.append(text)
            if _ap:
                return 200, {"answer": _ap, "reason": "【本地】任务自主：追加",
                             "badges": []}
        if (_AU.is_followup_how(text) and _AU.has_active()
                and not _AU.is_goal(text)):
            return 200, {"answer": _AU.describe_last(),
                         "reason": "【本地】任务自主：说明当前计划", "badges": []}
        if _AU.is_goal(text):
            _r, _tk = _AU.add(text)
            if _r:
                return 200, {"answer": _r, "reason": "【本地】任务自主：目标→计划",
                             "badges": []}
    except Exception:
        pass
    # 纯符号知识库：事实题先查本地三元组（10 万条），带出处，查不到再走后面的层
    try:
        import kb as _KB
        _k = _KB.answer(text)
        if _k:
            return 200, {"answer": _k["answer"],
                         "reason": f"【本地】知识库：{_k['reason']}",
                         "badges": []}
    except Exception:
        pass
    # 陪聊 / 选择委派：直接起话头，不列清单、不把选择推回用户
    try:
        import purpose as _PU1
        import companion as _CP
        _g1 = _PU1.infer(text)
        if _g1["goal"] in ("delegate_choice", "companionship"):
            _c = _CP.start_chat(time.time(),
                                {"choice": _g1["goal"] == "delegate_choice"})
            if _c:
                return 200, {"answer": _c[0][1],
                             "reason": f"【本地】陪伴：{_g1['goal']}",
                             "badges": []}
    except Exception:
        pass
    # 目的拦截：用户在质疑「有没有思考」→ 不进普通自我问答，直接摊判断链
    try:
        import purpose as _PU0
        import dialog_memory as _DMH
        _hist0 = [_DMH.last_user(_sess, 1)] if _DMH.last_user(_sess, 1) else []
        _g0 = _PU0.infer(text, _hist0)
        if _g0["goal"] == "meta_challenge":
            import metacog_loop as _ML0
            _mr = _ML0.answer(text, _hist0)
            return 200, {"answer": _mr["answer"],
                         "reason": "【本地】元认知：目的=质疑；策略=摊开判断链",
                         "badges": []}
        if _g0["goal"] == "test":
            import metacog_loop as _ML1
            _tr = _ML1.answer(text, _hist0)
            if _tr and _tr.get("strategy") in ("derive", "analogy", "meta"):
                return 200, {"answer": _tr["answer"],
                             "reason": f"【本地】元认知：{_tr['reason']}",
                             "badges": []}
    except Exception:
        pass
    # 澄清执行：如果上一轮刚问过澄清、这句是短选择，直接按意图消费
    try:
        import dialog_memory as _DM2
        _intent = _DM2.is_pick(text, _sess)
        if os.environ.get("DM_DEBUG"):
            print(f"[DM] pick? sess={_sess} text={text!r} intent={_intent} "
                  f"pending={_DM2.pending_question(_sess)!r}", flush=True)
        if not _intent:
            # 没有澄清 pending，但这句本身是严格短选择（①/2/方法/你猜…）
            _intent = _DM2.short_pick(text)
        if _intent:
            _pick_ans = (_DM2.consume_pick(_sess, _intent)
                         or _DM2.consume_orphan(_sess, _intent))
            if _pick_ans:
                try:
                    import voice_style as _VS
                    _pick_ans = _VS.render("answer", _pick_ans, text)
                except Exception:
                    pass
                return 200, {"answer": _pick_ans,
                             "reason": "【本地】澄清执行", "badges": []}
    except Exception:
        pass
    # 拆掉「你知道红烧肉怎么做吗」的壳：世界请求交给菜谱/天气/知识层
    try:
        import dialog as _DLG0
        _rw = _DLG0.rewrite(text)
        if _rw and _rw != text:
            text = _rw
    except Exception:
        pass
    # 本地快路：对话行为 → 日期时间 → 种子常识（都不联网、不进教练）
    try:
        import dialog as _DLG
        _act = _DLG.classify(text)
        if _act:
            # 先算回答，再记情绪：问「你高兴吗」读到的必须是本轮之前的状态，
            # 不能被这次提问自己覆盖成「平静」。
            _ans = _DLG.reply(_act, text)
            if _act in ("greeting", "called", "self_doing", "self_situation"):
                try:
                    import metacog_loop as _ML4
                    _ans, _dd, _dw = _ML4.express(
                        str(data.get("session") or "default"), _ans, text,
                        "情境" if _act == "self_situation" else "通用")
                except Exception:
                    pass
            if not _act.startswith("self"):
                _touch_emotion(positive=True, control=Fraction(1),
                               certainty=Fraction(1))
                _feel_now("本地对话", Fraction(1, 50), 0)
            if _act == "clarify":
                try:
                    import dialog_memory as _DM3
                    _DM3.set_pending(_sess, text)
                except Exception:
                    pass
            return 200, {"answer": _ans,
                         "reason": f"【本地】对话行为：{_act}", "badges": []}
    except Exception:
        pass
    # 具体菜谱：取真步骤；取不到就明说，不用通用框架冒充
    try:
        import recipe as _RCP
        _rc = _RCP.answer(text)
        if _rc:
            _touch_emotion(positive=True, control=Fraction(1),
                           certainty=Fraction(1))
            _feel_now("菜谱", Fraction(1, 50), 0)
            return 200, {"answer": _rc["answer"],
                         "reason": f"【本地】{_rc['kind']}", "badges": []}
    except Exception:
        pass
    # 实时天气：直接查真数据；查不到就明说，不让通用检索去“按常理推”
    try:
        import live as _LIVE
        _w = _LIVE.answer(text)
        if _w:
            _touch_emotion(positive=True, control=Fraction(1),
                           certainty=Fraction(1))
            _feel_now("实时天气", Fraction(1, 50), 0)
            return 200, {"answer": _w["answer"],
                         "reason": f"【本地】{_w['kind']}", "badges": []}
    except Exception:
        pass
    # 元认知控制环（唯一本地推进入口）：
    #   ① 盘点覆盖（学科机制/物理原理/通用公理/情境行动）
    #   ② 覆盖 → 精确推演；未覆盖且是解释题 → 结构类比「假设」
    #   ③ 都不是 → 返回 None，交给实时层/联网/诚实缺口
    try:
        import metacog_loop as _ML
        _hist = []
        try:
            import dialog_memory as _DMH2
            _p1 = _DMH2.last_user(_sess, 1)
            if _p1:
                _hist = [_p1]
        except Exception:
            pass
        _m = _ML.answer(text, _hist)
        if _m:
            _touch_emotion(positive=True, control=Fraction(1),
                           certainty=Fraction(1))
            _feel_now("元认知推演", Fraction(1, 50), 0)
            _tag = ("结构类比（假设）" if _m["strategy"] == "analogy"
                    else _m["reason"])
            _src = ("学科" if "学科" in _m["reason"] else
                    "物理" if "物理" in _m["reason"] else
                    "情境" if "情境" in _m["reason"] else
                    "类比" if "类比" in _m["reason"] else "通用")
            _ans = _m["answer"]
            _dec, _dwhy = "keep", ""
            try:
                import metacog_loop as _ML2
                _ans, _dec, _dwhy = _ML2.express(
                    _sess, _ans, text, _src, goal=_m.get("goal", ""))
            except Exception:
                pass
            return 200, {"answer": _ans,
                         "reason": (f"【本地】元认知：{_tag}｜表达={_dec}"
                                    + (f"（{_dwhy}）" if _dwhy else "")),
                         "badges": []}
    except Exception:
        pass

    # 教练旁路（掌握度/追问/HIC）：先看这条是不是在回答上一轮的追问
    session = str(data.get("session") or "default")
    try:
        import coach as COACH
    except Exception:
        COACH = None
    _coach_suppress = False
    _coach_note = ""
    _coach_audit = ""
    _coach_answered = False

    # 具体事实问句（有没有/是多少/叫什么…）不追问「你凭什么」——那会把认缺口变成审问
    _factual = bool(re.search(r"有没有|是不是|是多少|叫什么|哪一|谁|多少钱|"
                              r"什么是|是什么|定义|含义|区别|怎么用", text))
    if COACH and not quote and not _factual:
        try:
            _co = COACH.before(session, text)
        except Exception:
            _co = None
        if _co:
            _coach_audit = _co[2] if len(_co) > 2 else ""
            if _co[0] == "ask":
                try:
                    import socratic as _SOC
                    _block = _SOC.render(_co[1])
                except Exception:
                    _block = _co[1].get("question") or ""
                return 200, {
                    "answer": _block,
                    "reason": (f"【教练追问】{_co[1].get('dim')}"
                               f"（第 {_co[1].get('round')}/3 轮）" + (_coach_audit or "")),
                    "badges": [{"name": "教练追问", "pct": 70}],
                }
            text = _co[1]
            _coach_answered = True
            _coach_suppress = True
            _coach_note = ("你选择直接解释，跳过追问" if _co[0] == "explain"
                           else "按你的补充重答")
    import fallback as FB
    FB.IT.use_session(data.get("session"))      # 会话隔离：多标签/多用户不串台
    # ① 前置意图识别（纯本地不联网）→ 多轮绑定 → 生图走生图腿，其余 Intent 传进 think_loop
    it = FB.IT.recognize(text, has_file=False)
    it = FB.IT.bind(text, it)
    # 通用省略还原（不绑主题）：上轮「苹果是水果吗」+「那香蕉呢」→「香蕉是水果吗」；
    # 「成都哪家咖啡店好」+「那重庆呢」→「重庆哪家咖啡店好」。
    # 带引用时以引用为准，不做还原（避免两套上下文打架）。
    pipe_text = text
    # 实时域（天气/汇率）有自己的槽位机制（城市/币种），不走通用改写，
    # 避免把「人民币」这类复合实体的片段当槽位替换（实测会改成「欧元币」）。
    if it["kind"] not in ("寒暄", "生图", "文件", "实时") and not quote and it.get("continued"):
        _resolved = FB.IT.resolve_ellipsis(text, it)
        if _resolved and _resolved != text:
            _it2 = FB.IT.recognize(_resolved, has_file=False)
            _it2 = FB.IT.bind(_resolved, _it2)
            _it2["continued"] = True
            _it2["elliptical_from"] = text
            _it2["_skip_prev_query"] = True     # 换槽改写后必须重搜，不能沿用上轮检索词
            it = _it2
            pipe_text = _resolved
    if it["kind"] != "寒暄":
        FB.IT.update_ctx(it, q=pipe_text)
    # 用户纠错账优先：同一问题（精确归一匹配）→ 直接按用户更正回答
    if it["kind"] not in ("生图",):
        try:
            import feedback_store as FS
            hit = FS.lookup(text)
            if hit:
                return 200, {
                    "answer": hit["correction"],
                    "reason": ("【用户纠错账】同一问题已有用户更正，按更正回答"
                               f"（记于 {hit.get('ts')}）。\n"
                               f"原问题：{hit.get('q')}\n"
                               f"原回答：{(hit.get('a') or '')[:300]}"),
                    "badges": [{"name": "用户纠错账", "pct": 100}],
                    "source": "user_correction",
                }
        except Exception:
            pass
    if it["kind"] == "生图":
        subject = FB.gen_intent(text) or (FB.IT.slot("生图主体") or "" if it.get("continued") else "")
        out = handle_gen_image(subject)
        if subject:
            FB.IT.update_ctx(it, slots={"生图主体": subject})
        return out
    _repeat = False
    if COACH and not quote and it["kind"] != "寒暄" and not _coach_answered:
        try:
            _repeat = COACH.note_question(session, text)
        except Exception:
            _repeat = False
    # 引用延伸：**不把引用文本拼进问句**（拼了会污染主体抽取——实测「关于「怎么学
    # 数据分析」，那要多久」主体被抽成「数据分析」，那大概要多久才能入门」）。
    # 改成结构化上下文：引用问题的主体作为承接主体（subject_hint），实体并入本轮意图。
    q_hint = None
    if quote:
        try:
            q_hint = _structure_logic.extract(quote)["subject"]
        except Exception:
            q_hint = None
        # 只在「省略句 + 本句没实体」时并入引用实体——否则引用会把旧主题
        # 塞进新问题（污染实体/检索/兜底）
        if _is_elliptical(text) and not it.get("entities"):
            try:
                _qe = FB.IT.recognize(quote, has_file=False).get("entities") or []
                it["entities"] = list(dict.fromkeys(_qe))
            except Exception:
                pass
    ctx = pipe_text
    if q_hint and _is_elliptical(text):
        it["subject_hint"] = q_hint
        try:
            FB.IT.update_ctx(it)
        except Exception:
            pass
    # 经验区：近似问题只作参考（检索式/槽位），旧答案不进沙盘
    try:
        import experience_book as EB
        _subj_ref = _structure_logic.extract(text)["subject"]
        _ref = EB.find_similar(text, subject=_subj_ref, goal=it.get("goal"))
        if _ref:
            it["exp_ref"] = EB.reference_hint(_ref)
            it["exp_ref"]["_src_q"] = _ref.get("q")
            EB.bump(_ref.get("q"))
    except Exception:
        pass
    # 本请求总时延预算（秒）：任何联网层只准花剩余额度，保证有界收敛
    import autolearn as AL
    AL.set_budget(float(os.environ.get("JMG_BUDGET", "12")))
    try:
        line, reason = _full_reason(ctx, intent=it, quote=quote or None, subject_hint=q_hint)
    except Exception as e:
        line, reason = f"推理出错：{e}", ""
    finally:
        AL.clear_budget()
    if _coach_note:
        reason = f"【教练】{_coach_note}" + (_coach_audit or "") + "\n" + (reason or "")
    # 经验区落账：只存「按证据推演成答」的，不存缺口话术
    try:
        if line and len(line) >= 8 and "【兜底判定】推演" in (reason or ""):
            import experience_book as EB
            import query_plan as QP
            import synthesize as _SYN2
            _subj_rec = _structure_logic.extract(text)["subject"]
            # 口径校验不过的答案不许进经验区（GDP 不能存成「14亿人」）
            if not _SYN2._validate(text, line):
                raise ValueError("口径校验未通过")
            # 主体类别不符的答案不进经验区（博物馆题答成公园 → 会污染后续近似题）
            _head = (_subj_rec or "")[-2:]
            _CAT_HEADS = ("公园", "物馆", "书馆", "景区", "古镇", "大学",
                          "医院", "酒店", "餐厅", "书店", "机场", "地铁")
            if _head in _CAT_HEADS and _head not in line:
                raise ValueError("主体类别不符")
            EB.record(text, line, goal=it.get("goal"), subject=_subj_rec,
                      search_q=(QP.plan(text, subject=_subj_rec) or [None])[0],
                      basis="推演")
    except Exception:
        pass
    # 教练旁路出口：缺口→追问；复问→探针（不改原答案的其它部分）
    if COACH:
        try:
            line, reason = COACH.after(session, text, line, reason, it,
                                       repeat=_repeat, suppress=_coach_suppress)
        except Exception:
            pass
    badges = _badges_from(reason, it)
    line, reason = _a0_output_guard(line, reason)
    if data.get("speak"):
        try:
            _speaker().say(line)
        except Exception:
            pass
    return 200, {"answer": line, "reason": reason, "badges": badges}


def _is_elliptical(text):
    """省略式延伸：那/这/它/还有/再… 开头（主语在上一轮）→ 继承被引用问题的主体。"""
    return bool(re.match(r"^(那|这|它|他|她|其|还有|再|又|然后|另外|那么)",
                         (text or "").strip()))


def handle_hic(query=""):
    """只读：HIC 人工干预率（近 N 天，默认 30）。空窗返回「不可判」，不冒充 0%。"""
    qs = urllib.parse.parse_qs(query or "")
    try:
        days = int((qs.get("days") or ["30"])[0])
    except Exception:
        days = 30
    days = max(1, min(365, days))
    try:
        import hic as HIC
        s = HIC.summary(days)
        t = HIC.trend(days)
        return 200, {
            "days": days,
            "report": HIC.report(days),
            "rate": HIC.pct(s["rate"]),
            "judge": s["judge"],
            "weighted": str(s["weighted"]),
            "denom": s["denom"],
            "by_type": s["by_type"],
            "trend": {"direction": t["direction"], "delta_pp": t["delta_pp"]},
        }
    except Exception as e:
        return 500, {"error": f"HIC 读数失败：{e}"}


def handle_feedback(body):
    """回答反馈账：认可（输出正确）/ 纠错（用户提交正确答案，元认知记录并复用）。
    复制/引用是纯前端动作，不经过本接口。"""
    try:
        data = json.loads(body.decode("utf-8"))
    except Exception:
        return 400, {"error": "反馈格式不对"}
    kind = str(data.get("type") or data.get("kind") or "").strip()
    q = str(data.get("question") or "").strip()
    a = str(data.get("answer") or "").strip()
    c = str(data.get("correction") or "").strip()
    if not q:
        return 400, {"error": "缺少原问题"}
    if kind not in ("approve", "correct"):
        return 400, {"error": "未知反馈类型"}
    if kind == "correct" and not c:
        return 400, {"error": "更正内容为空"}
    try:
        import feedback_store as FS
        st = FS.record(kind, q, a, c if kind == "correct" else None)
    except Exception as e:
        return 500, {"error": f"反馈落账失败：{e}"}
    try:
        import experience_book as EB
        if kind == "approve":
            EB.approve(q)
            EB.record(q, a, verified=True)
        else:
            EB.record(q, c, verified=True)
    except Exception:
        pass
    # 元认知学习记录：镜像进业务公理样本池（认可=成功样本；纠错=失败样本+更正）
    try:
        import fallback as FB
        import axioms as AX
        it = FB.IT.recognize(q, has_file=False)
        smp = {"goal": it.get("goal"), "ok": kind == "approve",
               "subject2": ((it.get("entities") or [""])[0] or "")[:2],
               "src": "网页端·用户认可" if kind == "approve" else "网页端·用户纠错"}
        if kind == "correct":
            smp["correction"] = c[:300]
        AX.learn(smp)
    except Exception:
        pass
    msg = ("已认可，记入反馈账（作为成功样本）" if kind == "approve"
           else "已记录更正；同一问题之后优先按你的更正回答")
    return 200, {"ok": True, "message": msg, "stats": st}


def _badges_from(reason, it):
    """能力激活徽章（真实数据）：从审计轨迹提取本次推理各器官的贡献，归一化成百分比。
    不是装饰——每个徽章对应一次真实器官调用（元7：公理驱动任务识别/结构搭建）。"""
    if not reason:
        return []
    _GOAL_ZH = {"query_task": "任务规划", "query_method": "学习方法",
                "query_definition": "定义", "query_list": "清单",
                "query_recommend": "推荐", "query_prediction": "预测",
                "verify_claim": "判断"}
    goal = it.get("goal")
    gz = _GOAL_ZH.get(goal, goal or "诉求")
    w = {}                                     # 器官 → 权重（计数口径）
    w[f"意图理解 · {gz}"] = 1.0
    lang = ""
    m = re.search(r"【句法拆解】(\w+) →", reason)
    if m:
        lang = {"zh": "中文", "en": "英文", "ja": "日文"}.get(m.group(1), m.group(1))
        w[f"句法拆解 · {lang}"] = 1.0
    # 账面知识库：判定结果定权重（真/否=强命中 2；未知 1；缺口 0.5）
    if "账面判定" in reason:
        w["账面知识库"] = 2.0
    elif "账面沾边" in reason:
        w["账面知识库"] = 1.0
    elif "缺口" in reason:
        w["账面知识库"] = 0.5
    # 语义检索 · 网络：抓原文行数定权重（证据来源=网上源注）；推演=弱
    m = re.search(r"抓原文 (\d+) 行", reason)
    if "网上源注" in reason:
        rows = int(m.group(1)) if m else 0
        w["语义检索 · 网络"] = min(4.0, 1.0 + rows / 40.0)
    elif "意图推演" in reason:
        w["意图推演 · 归纳"] = 1.0
    # 教练追问（缺口/复问 → 一次一问）
    if "【教练追问】" in reason:
        w["教练追问"] = 1.5 if "触发=复问" in reason else 1.0
    # 公理骨架（元7：任务识别+结构搭建）
    if goal:
        w[f"公理骨架 · {gz}"] = 1.0
    # 常识种子库：正式区命中才亮（候选区不作推理前提）
    if "常识" in reason:
        w["常识种子库"] = 1.0
    total = sum(w.values()) or 1.0
    badges = [{"name": k, "pct": round(v / total * 100)} for k, v in w.items()]
    badges.sort(key=lambda b: -b["pct"])
    return badges


def handle_gen_image(subject):
    """生图腿：主体描述 → 模板库 → SDF 场景 → 渲染。没学会的如实报会画清单。"""
    scene, names = SDF.scene_from_text(subject)
    if not scene:
        return 200, {
            "answer": f"「{subject or '这个'}」我还没学会画——现在会画：{SDF.template_names()}。"
                      f"教我画法（一组控制点＋参数），我记进模板库就能画它。",
            "reason": "【生图】模板库未命中",
        }
    img = SDF.render3d(scene, 480, 480)
    ok, buf = cv2.imencode(".png", cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
    dataurl = "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode()
    return 200, {
        "answer": f"画好了：{'、'.join(names)}。SDF 光照渲染，多大分辨率都不糊。",
        "reason": f"【生图】模板 {names} → SDF 场景 {len(scene)} 个形状 → 浮雕光照渲染 480×480",
        "image": dataurl,
    }


def handle_analyze(body, name="文档", q=""):
    ext = os.path.splitext(name)[1].lower() or ".txt"
    fd, path = tempfile.mkstemp(suffix=ext)
    with os.fdopen(fd, "wb") as fh:
        fh.write(body)
    try:
        import fallback as FB
        import intake as I
        # 混合意图：配文（文档+文）驱动回答方式——判断题（靠谱吗）/重点/默认分析
        cap = (q or "").strip()
        it = FB.IT.recognize(cap or "分析 " + name, has_file=True)   # 附件在→文件意图
        # 语义接地：文档文本 → 端口/版本/接口/业务指标声称
        ground_note = ""
        text_lines = None
        try:
            out = I.intake_file(path)
            text_lines = out.get("text")
            if text_lines and ext in (".csv", ".xls", ".xlsx"):
                # 表格是数值数据：不抽端口/版本/接口声称（会把小数值误当版本）
                ground_note = "【语义接地】表格数据：不做端口/版本/接口类声称抽取"
            elif text_lines:
                _wld = os.path.join(HERE, "world")
                if _wld not in sys.path:
                    sys.path.insert(0, _wld)
                import text_ground as TG
                claims = TG.extract_claims([(name, "\n".join(text_lines))])
                if claims:
                    ground_note = (f"【语义接地】抽出 {len(claims)} 条声称："
                                   + "；".join(f"{k}「{v}」" for k, v, _s, _c in claims[:6]))
                else:
                    ground_note = "【语义接地】没抽出端口/版本/接口/指标类声称"
        except Exception as e:
            ground_note = f"【语义接地】故障：{type(e).__name__}"
        v, conf, line = FB.reply("分析 " + path, intent=it)
        # 判断口径（靠谱吗/可信吗）：信念传导给判断依据——文档自洽性+数据声称等级
        if cap and (it["kind"] == "判断题" or any(w in cap for w in ("靠谱", "可信", "是真的", "真假", "靠不靠谱"))):
            if text_lines:
                import docanalyze as DA
                信念 = DA.信念传导分析("\n".join(text_lines))
                vline = (f"你要的判断口径：文档里 {信念['total']} 条数字声称，"
                         f"{信念['total'] - 信念['supported']} 条无出处（等级 0，待验证）——"
                         + ("内部没有自相矛盾，但数字全部站不住，靠谱程度你自己掂量。"
                            if 信念["total"] else "没有数据声称，结构自洽。"))
            else:
                vline = "你要的判断口径：这个文档我读不出内容，谈不了靠谱。"
            line = line + "\n" + vline
        return 200, {"answer": line, "reason": f"{ground_note}\n判定：{v}；{conf}"}
    except Exception as e:
        return 500, {"error": f"文档分析失败：{e}"}
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


# ---------------- 看图回答（问题 × 检出结果 → 一句话；检出 ≠ 认出） ----------------
IDENTITY_WORDS = ("谁", "认识", "见过", "认得", "名字", "哪位", "什么人", "身份")
PRESENCE_WORDS = ("有人吗", "有没有人", "是不是人", "是人吗", "几个人",
                  "多少个人", "有没有脸", "有脸吗", "有人么", "是人么", "有人没")
# 只有明确在问「穿/搭配」才走穿搭分析；泛泛一句「分析这张图」走看图结果
ANALYZE_WORDS = ("穿搭", "风格", "搭配", "配色", "穿什么", "好看吗", "合适吗",
                 "衣服", "裙子", "裤", "鞋", "外套")
LOOK_WORDS = ("看", "描述", "识别", "什么", "分析")


def _is_analyze_q(q):
    return any(w in (q or "") for w in ANALYZE_WORDS)


def image_facts(r):
    """把检出结果写成事实句：只报「检出了什么」，不报「是谁」。"""
    nf = len(r.get("faces", []) or [])
    npose = len(r.get("poses", []) or [])
    nobj = len(r.get("objects", []) or [])
    parts = []
    if nf:
        _det = []
        for _f in (r.get("faces") or [])[:3]:
            _bits = []
            if _f.get("gender"):
                _bits.append(str(_f["gender"]))
            if _f.get("age"):
                _bits.append(f"约 {_f['age']} 岁")
            if _f.get("expression", {}).get("desc"):
                _bits.append("表情 " + _f["expression"]["desc"])
            _det.append("（" + "，".join(_bits) + "）" if _bits else "")
        parts.append(f"图里有 {nf} 张人脸（两眼/鼻/两嘴角关键点都取到了）" + "".join(_det))
    if nobj:
        parts.append("识别到目标：" + "、".join(
            f"{o['class']}（置信 {o['score']}）" for o in (r.get("objects") or [])[:5]))
    if npose:
        parts.append(f"{npose} 个人体姿态（33 关键点骨架）")
    if not nf and not npose:
        parts.append("人脸和姿态都没检出——检测器按真照片训的，卡通/简笔画不认，"
                     "上面低置信的目标也可能是误检，别当真")
    if r.get("scene"):
        _sc = r["scene"]
        if _sc.get("certain"):
            parts.append(f"场景像「{_sc['label_zh']}」"
                         f"（{_sc['label_en']}，置信 "
                         f"{float(Fraction(_sc['confidence'])):.2f}）")
        else:
            parts.append("场景说不准（置信偏低）")
    return "；".join(parts)


def _name_to_remember(q):
    """从「记住他叫张三 / 这个是马克杯 / 这是小红」里取名字；问句不取。"""
    import re
    q = (q or "").strip()
    if any(w in q for w in ("叫什么", "是谁", "什么名字", "是什么", "是啥", "哪一个")):
        return None
    pats = (r"(?:记住|记一下|记作)[^\n]{0,6}?(?:叫|是)\s*([\u4e00-\u9fa5A-Za-z0-9·]{1,12})",
            r"(?:这个是|这是|这个叫)\s*([\u4e00-\u9fa5A-Za-z0-9·]{1,12})",
            r"^(?:他|她|它|这个|那个)?\s*(?:叫|名字是|叫作)\s*([\u4e00-\u9fa5A-Za-z0-9·]{1,12})$")
    for pat in pats:
        m = re.search(pat, q)
        if m:
            name = m.group(1).strip("，。！？,.!? 　")
            if name and name not in ("什么", "谁", "啥", "哪个", "哪里"):
                return name
    return None


WHAT_WORDS = ("这是什么", "这个是啥", "什么东西", "这是啥", "这是什么呀")


def _name_target(q, has_face, has_obj, obj_score=0.0):
    """命名落在谁身上。

    明说「他/她/人/脸」→ 人；明说「东西/物品/杯/它」→ 物品；
    只说「这个」时：有脸就先当人（背景里的低置信物品不算），
    但若同时有个高置信物品（≥0.6）→ 返回 None，让调用方问清楚，不替用户瞎猜。
    """
    if any(w in (q or "") for w in ("他", "她", "人", "脸")):
        return "人"
    if any(w in (q or "") for w in ("东西", "物品", "它", "杯子", "杯")):
        return "物品"
    if has_face and has_obj and float(obj_score or 0) >= 0.6:
        return None
    if has_face:
        return "人"
    if has_obj:
        return "物品"
    return "人"


def image_answer(q, r, outfit=None, oerr=None, mem=None, mem_obj=None):
    """问题 × 检出结果 → 回答。铁律：检出不是认出；答不了就说答不了。

    mem 是实体记忆的观测结果（entity_memory.observe）：有了它，「见过没有」才答得了；
    没有它就只能答「检出」，不能答「认识」。
    """
    q = (q or "").strip()
    facts = image_facts(r)
    hit = bool((r.get("faces") or []) or (r.get("poses") or []) or (r.get("objects") or []))

    # ⓪ 问「这是什么」→ 看物品记忆里有没有名字
    if any(w in q for w in WHAT_WORDS):
        if mem_obj and not mem_obj.get("error"):
            e = mem_obj.get("entry") or {}
            n = int(mem_obj.get("view_count") or 1)
            nm = e.get("entity_name")
            if nm and nm != "未知实体":
                return (f"这是「{nm}」（我见过 {n} 次，记忆深度 {n}/5）。"
                        "（物品指纹只认同一张图/几乎相同的裁切。）")
            return ("图里检出了物品，但还没登记名字——你说「这个是…」，"
                    "我就把名字绑到这条记忆上，下次直接读出来。")
        return ("我认不出这是什么——只能报检出结果：" + facts
                + "。你说「这个是…」我就记下来。")

    # ① 身份问题（这是谁 / 你见过他吗 / 认识吗）：检出 ≠ 认出
    if any(w in q for w in IDENTITY_WORDS):
        if not r.get("faces"):
            _has_person = any(o.get("class") == "person"
                              for o in (r.get("objects") or []))
            if _has_person:
                return ("图里检出有人，但**人脸模型没装**，所以我认不出是谁；"
                        "物体和姿态照常能报。" + facts + "。")
            return ("图里没检出人脸，谈不上认识谁。能报的：" + facts + "。")
        if mem and not mem.get("error"):
            n = int(mem.get("view_count") or 1)
            name = (mem.get("entry") or {}).get("entity_name")
            face_mode = (mem.get("entry") or {}).get("vec_dtype") == "float32"
            how = ("（512 维人脸特征比对：同一个人换张照片也认得出）" if face_mode
                   else "（128 维像素指纹：只认同一张图/几乎相同的裁切）")
            if mem.get("created"):
                return ("这张脸我第一次见——已经建档（第 1 次观测）。我没有人脸库，"
                        "不知道这是谁；你要是有名字，说「记住他叫…」我就记在这条档案上。" + how)
            who = (f"登记名：{name}" if name and name != "未知实体"
                   else "但没登记名字，所以还是不知道这是谁")
            return (f"这张脸我见过 {n} 次（记忆深度 {n}/5，封顶 5）。{who}。" + how)
        return ("不认识——我没有人脸库，也没有这个人的登记样本，答不了「这是谁」。"
                "图里能报的只是检出结果：" + facts
                + "。要认人，先给我一张登记参照照，我才有得比对。")

    # ② 穿搭分析诉求
    if _is_analyze_q(q):
        if outfit:
            return "穿搭分析（按图里检出的人做）：" + facts + "。" + outfit
        return ("穿搭分析做不了：" + (oerr or "原因不明")
                + "。图里能报的：" + facts + "。")

    # ③ 只问「图里有没有人/脸」才给是/否
    if any(w in q for w in PRESENCE_WORDS):
        return "看图判定：" + ("是——" if hit else "没检出——") + facts + "。"

    # ④ 泛泛看图 / 没配文
    if not q or any(w in q for w in LOOK_WORDS):
        return "看图结果：" + facts + " 下面是把几何参数喂给 SDF 画的矢量草图。"

    # ⑤ 文字题误配了图：不拿图凑答案
    return (facts + f"。你问的「{q[:30]}」不是在问这张图——把它当文字题问，"
            "我按账本/常识答，不拿图凑答案。")


def handle_render(body, q="", session="default"):
    arr = np.frombuffer(body, np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        return 400, {"error": "图片解码失败，换一张试试"}
    try:
        dataurl, r = render_sketch(img)
    except Exception as e:
        return 500, {"error": f"SDF 渲染失败：{e}"}
    try:
        ps = pure_symbolic_vision(img)
    except Exception as e:
        ps = {"error": f"纯符号视觉失败：{type(e).__name__}——{e}"}
    nf = len(r.get("faces", []))
    npose = len(r.get("poses", []))
    nobj = len(r.get("objects", []))
    # 输出感知事实集（face/pose/object 只当检测结果，不当身份）
    facts = image_facts(r)
    # 分析诉求（穿搭/风格/搭配/分析）→ 穿搭分析路：姿态分区 + 区域主色 + 搭配描述
    analyze_q = _is_analyze_q(q)
    if analyze_q:
        outfit, oerr = outfit_analyze(img, r)
        answer = image_answer(q, r, outfit=outfit, oerr=oerr)
        # 分析诉求不附带矢量草图（那是画图诉求的东西，别混进来）
        return 200, {
            "summary": answer,
            "reason": f"【感知层】{perception_layer(body)}\n"
                      f"【NN感知】{NP.summarize(r)}\n"
                      f"【穿搭分析】{'姿态分区+区域主色（像素账）' if outfit else oerr}",
            "pure_symbolic": _jsonable(ps),
            "faces": nf, "poses": npose, "objects": nobj,
        }
    # 视觉实体记忆：人脸(人)/物品(物品) 分别入库；向量只读，深浅只作用于符号侧（公理1/6）
    mem, mem_obj = None, None
    try:
        import entity_memory as EM
        name = _name_to_remember(q)

        faces = r.get("faces") or []
        objs = [o for o in (r.get("objects") or []) if o.get("class") != "person"]
        _bobj = max(objs, key=lambda x: (x["bbox"][2] - x["bbox"][0])
                    * (x["bbox"][3] - x["bbox"][1])) if objs else None
        ttype = _name_target(q, bool(faces), bool(objs),
                             (_bobj or {}).get("score", 0)) if name else "人"
        if faces:
            _sorted = sorted(faces, key=lambda f: (f["bbox"][2] - f["bbox"][0])
                             * (f["bbox"][3] - f["bbox"][1]), reverse=True)[:5]
            for _i, _f in enumerate(_sorted):
                vec, vdtype = None, "uint8"
                try:
                    import face_embed as FE
                    if FE.available():
                        vec, vdtype = FE.embed(img, _f), "float32"
                except Exception:
                    vec = None
                if not vec:
                    vec, vdtype = EM.embed_face(img, _f), "uint8"
                if not vec:
                    continue
                _m = EM.observe(vec,
                                name=(name if (ttype == "人" and _i == 0) else None),
                                entity_type="人", concept=["人脸", "person"],
                                vec_dtype=vdtype)
                if mem is None:
                    mem = _m
        if objs:
            o = max(objs, key=lambda x: (x["bbox"][2] - x["bbox"][0])
                    * (x["bbox"][3] - x["bbox"][1]))
            vec_o = EM.embed_face(img, {"bbox": o["bbox"]})
            if vec_o:
                mem_obj = EM.observe(vec_o, name=(name if ttype == "物品" else None),
                                     entity_type="物品",
                                     concept=["物品", str(o.get("class"))])
        if name and ttype is None:
            return 200, {
                "image": dataurl,
                "summary": (f"图里有 {nf} 张人脸，也检出了 {nobj} 个物品"
                            f"（{(_bobj or {}).get('class')}，置信 "
                            f"{(_bobj or {}).get('score')}）。你要给哪个起名？"
                            "说「人叫小红」或「物品叫马克杯」，我就绑到对应那条记忆上。"),
                "reason": f"【实体记忆】命名歧义：人脸 {nf} / 物品 {nobj}",
                "pure_symbolic": _jsonable(ps),
                "faces": nf, "poses": npose, "objects": nobj,
            }
        if name and not (mem or mem_obj):
            return 200, {
                "image": dataurl,
                "summary": "这张图里没检出人脸也没检出物品，没法建档——换个清楚点的图再试。",
                "reason": f"【实体记忆】无可用实体；NN 检出：faces={nf} objects={nobj}",
                "pure_symbolic": _jsonable(ps),
                "faces": nf, "poses": npose, "objects": nobj,
            }
        target = mem if ttype == "人" else mem_obj
        if name and target and not target.get("error"):
            answer = (f"记住了：这{'张脸' if ttype == '人' else '个东西'}"
                      f"以后叫「{name}」（第 {target['view_count']} 次观测，"
                      f"记忆深度 {target['view_count']}/5）。")
            return 200, {
                "image": dataurl, "summary": answer,
                "reason": f"【实体记忆】绑定名字：{name}；"
                          f"view_count={target.get('view_count')}；"
                          f"HIC={float(target.get('hic', 0)):.2f}；"
                          f"类型={(target.get('entry') or {}).get('entity_type')}",
                "pure_symbolic": _jsonable(ps),
                "faces": nf, "poses": npose, "objects": nobj,
            }
    except Exception as e:
        mem = mem or {"error": f"{type(e).__name__}: {e}"}
    _remember_last(session, mem, mem_obj)
    answer = image_answer(q, r, mem=mem, mem_obj=mem_obj)
    return 200, {
        "image": dataurl,
        "summary": answer,
        "reason": f"【感知层】{perception_layer(body)}\n"
                  f"【纯符号视觉】{ps_text(ps)}\n"
                  f"【NN感知】{NP.summarize(r)}",
        "pure_symbolic": _jsonable(ps),
        "faces": nf, "poses": npose, "objects": nobj,
    }


from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def handle_openai_organ(body):
    """沙盘当器官（OpenAI 兼容协议）：任何会调 LLM 的系统
    把 base_url 指到这儿，就能把沙盘当即插即用器官。"""
    import time as _t
    try:
        data = json.loads(body.decode("utf-8"))
        text = (data.get("messages") or [{}])[-1].get("content", "") \
            if isinstance(data.get("messages"), list) else ""
        if not (data.get("text") or text or "").strip() and data.get("text") is None:
            text = text or ""
        q = (data.get("text") or text or "").strip()
        if not q:
            return 400, {"error": {"message": "空输入", "type": "invalid_request_error"}}
    except Exception as e:
        return 400, {"error": {"message": f"请求解析失败：{e}",
                               "type": "invalid_request_error"}}
    try:
        line, reason = _full_reason(q)
    except Exception as e:
        line, reason = f"推理出错：{e}", ""
    return 200, {
        "id": "chatcmpl-sandbox-" + str(int(_t.time())),
        "object": "chat.completion",
        "created": int(_t.time()),
        "model": "jmgosi-sandbox",
        "choices": [{
            "index": 0,
            "message": {"role": "assistant",
                        "content": line,
                        "reasoning_content": reason},
            "finish_reason": "stop",
        }],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, data, ctype="application/json; charset=utf-8"):
        body = data if isinstance(data, bytes) else \
            json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p, _, query = self.path.partition("?")
        if p in ("/", "/index.html", "/网页端.html"):
            with open(HTML_PATH, "rb") as f:
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")   # 前端永远是新版
                self.send_header("Content-Length", str(len(f.read())))
                f.seek(0)
                self.end_headers()
                self.wfile.write(f.read())
        elif p.startswith("/api/hic"):
            code, data = handle_hic(query)
            self._send(code, data)
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(n)
        path, _, query = self.path.partition("?")
        qs = urllib.parse.parse_qs(query)
        if path.startswith("/api/chat"):
            code, data = handle_chat(body)
        elif path.startswith("/api/feedback"):
            code, data = handle_feedback(body)
        elif path.startswith("/api/preview"):
            code, data = handle_preview(body)
        elif path.startswith("/api/probe"):
            try:
                _q = json.loads(body.decode("utf-8")).get("text", "") if body else ""
            except Exception:
                _q = ""
            _r = _local_fast(_q)
            code, data = 200, {"local": bool(_r),
                               "kind": (_r or {}).get("kind")}
        elif path.startswith("/api/hush"):
            try:
                code, data = 200, _speaker().stop()
            except Exception as e:
                code, data = 500, {"error": f"停止朗读失败：{type(e).__name__}: {e}"}
        elif path.startswith("/api/voice"):
            try:
                import ear as _EAR
                text = _EAR.transcribe_wav_bytes(body)
            except Exception as e:
                code, data = 400, {"error": f"语音识别失败：{type(e).__name__}: {e}"}
            else:
                if not text:
                    code, data = 400, {"error": "没听清（静音或太短）"}
                else:
                    _sess = (qs.get("s") or ["default"])[0]
                    code, data = handle_chat(json.dumps(
                        {"text": text, "session": _sess,
                         "speak": (qs.get("speak") or ["0"])[0] in ("1", "true")}
                    ).encode("utf-8"))
                    data["transcript"] = text
        elif path.startswith("/api/render"):
            code, data = handle_render(body,
                                       (qs.get("q") or [""])[0],
                                       (qs.get("s") or ["default"])[0])
        elif path.startswith("/api/analyze"):
            name = (qs.get("name") or ["文档"])[0]
            code, data = handle_analyze(body, name, (qs.get("q") or [""])[0])
        elif path.startswith("/v1/chat/completions"):
            code, data = handle_openai_organ(body)
        else:
            code, data = 404, {"error": "not found"}
        self._send(code, data)

    def log_message(self, *a):
        pass


def main():
    # 设计给定的中文常识种子：启动时装一次（幂等；已存在/冲突会跳过并报告）
    try:
        import cs_seed as _CSS
        _r = _CSS.load_seed_pack()
        if _r["added"] or _r["conflicts"]:
            print(f"常识种子：新增 {_r['added']} 条，跳过 {_r['skipped']}，"
                  f"冲突 {_r['conflicts']}（正式区共 {len(_CSS.official())} 条）")
    except Exception as _e:
        print("常识种子装载失败：", _e)
    # 启动自检 = 一次成功任务，给自我情绪一个可审计的初值（不是伪造心情）：
    # 证据/权限/确定感都满，mood 落在「满意」。
    _touch_emotion(positive=True, control=Fraction(1),
                   certainty=Fraction(1))
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"网页端后端已起： http://127.0.0.1:{port}")
    print("  文字：POST /api/chat   文档：POST /api/analyze   图片：POST /api/render")
    srv.serve_forever()


if __name__ == "__main__":
    # 核心自保护：仅 release（JMG_CORE_RELEASE=1）启用；默认零检查、零联网。
    try:
        import core_guard as _CG
        _CG.enforce()
    except _CG.CoreDisabled as _e:
        print(f"[core] {_e}", file=sys.stderr)
        raise SystemExit(1)
    main()
