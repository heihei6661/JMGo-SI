"""
docanalyze.py —— 文档分析任务本体 + 缺口检测 + 观测样本打标 + 注意力调度。

懂模块直接输出**原生事态子图**——一组 infon：(关系, 参数元组, 极性)，
与 situation/engine.py 同格式，不经过 S-P-O 三元组中间层。

① 任务本体（固定骨架，非知识本体）：分割→局部子图→跨段关联→一致性校验→聚合→产出样本
② 缺口检测器（复用 Gini/Rényi-3 杂质，直接吃 infon）：
   · 同一实体同一属性多个值 → 【矛盾缺口】
   · 同一 infon 正反两极性 → 【直接矛盾缺口】
   · 因果只有结果、没有前置条件 → 【前提缺口】
   · 实体只被提及、无属性无关连 → 【信息缺口】
   缺口 = 事态子图里的特殊边。
③ 观测样本打标：任务=文档分析 → 总事态网络标「观测样本」+来源=文档，入样本池。
④ 注意力调度器：长文档分块；逐块局部校验→跨块关联；超内存只留实体索引，原文存C端缓存。
"""
import os
import sys
from collections import Counter
from fractions import Fraction

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from think import dt          # purity2/purity3，精确有理数

# ---------------- ① 任务本体（不是知识本体，极小骨架） ----------------
TASK_ANALYZE = {
    "task": "文档分析",
    "nodes": [
        {"id": 1, "act": "分割文档", "desc": "拆成独立事态段落（分句、分论点）"},
        {"id": 2, "act": "局部子图", "desc": "每段生成局部事态子图（懂模块）"},
        {"id": 3, "act": "跨段关联", "desc": "实体/关系重复、因果、矛盾、递进"},
        {"id": 4, "act": "一致性校验", "desc": "GINI/熵评估，找冲突点与信息缺口"},
        {"id": 5, "act": "聚合", "desc": "分散子图合并为总事态网络"},
        {"id": 6, "act": "产出样本", "desc": "观测样本集合，入经验库备归纳"},
    ],
    "edges": [{"a": 1, "b": 2, "rel": "下一步"}, {"a": 2, "b": 3, "rel": "下一步"},
              {"a": 3, "b": 4, "rel": "下一步"}, {"a": 4, "b": 5, "rel": "下一步"},
              {"a": 5, "b": 6, "rel": "下一步"}],
}

# 关系词 / 因果谓词 / 否定词（设计给定，明示）
REL_WORDS = ["导致", "造成", "使得", "引起", "属于", "位于", "来自", "高达",
             "损失", "降低", "提高", "拥有", "达到", "占", "是", "有",
             "分析", "推荐", "提供", "解决", "帮助", "需要", "上涨", "下降",
             "上升", "增加", "减少", "变成", "成为", "依靠", "依赖"]
# 描写/产出动词（事态方向判断用，封闭类）：X 后紧跟=施事（产出），X 前紧跟=受事（被描述）
_DESCRIBE_VERBS = ("创作", "撰写", "编写", "著作", "绘制", "拍摄", "记录",
                   "描写", "描述", "介绍", "研究", "分析", "解读", "评论",
                   "著", "写", "画", "绘", "撰")


def direction_of(sentence, entity):
    """事态角色方向标记（缺陷3 全局修复）：entity 是「施事」（产出/主动方）
    还是「受事」（被描述对象）。
    判据：entity 与描写动词的相对位置——「老子写道德经」=施事（老子产出）；
    「后人写老子」=受事（老子被写）。用于组装层全局校验，防止把「写老子」的
    事态错误绑到「老子产出」上。通用规则，不针对具体实体。"""
    idx = sentence.find(entity)
    if idx < 0:
        return "未知"
    after = sentence[idx + len(entity): idx + len(entity) + 4]
    before = sentence[max(0, idx - 4): idx]
    if any(v in after for v in _DESCRIBE_VERBS):
        return "施事"
    if any(v in before for v in _DESCRIBE_VERBS):
        return "受事"
    return "未知"
CAUSAL = {"导致", "造成", "使得", "引起"}
NEG_WORDS = ("不是", "没有", "无法", "并非", "不会")
PRONOUNS = {"这", "这个", "这种", "它", "其", "该", "此", "这种模式", "这件事", "这一"}


# ---------------- 懂模块：文本 → 原生事态子图（infon） ----------------
def infon(rel, *args, pol=1):
    """原生事态原语：(关系, 参数元组, 极性)。与 situation/engine.py 同构。"""
    return (rel, tuple(args), pol)


def understand(text):
    """懂模块：文本 → 原生事态子图（infon 列表），不抽 S-P-O 三元组。

    顺序处理句子，做四件事：
    ① 代词回溯消解：代词不共用实体，绑定前文显著实体（消除代词造成的虚假矛盾）
    ② 序号/冒号/标题列表：标题：内容 → 内容【属于】标题；序号条目 → 【属于】当前小节
    ③ 破折号同位：A——B → B 是 A 的解释定义，生成【定义为】关系（B 挂到 A）
    ④ 关系词抽取：主语是代词 → 锚回显著实体
    """
    import re
    out = []
    salient = None    # 显著实体（代词回溯锚点）
    section = None    # 当前小节标题
    for raw in re.split(r"(?<=[。！？；\n])", text):
        s = raw.strip()
        if not s:
            continue
        is_question = s.endswith("？") or s.endswith("?") or s.endswith("吗")
        s = s.rstrip("。！？；?\n").strip()
        if not s:
            continue
        # 剥括号注释前缀：（痛点描述）/（你要加的功能）→ 注解，不当实体
        s = re.sub(r"^[（(][^）)]*[）)]\s*", "", s).strip()
        if not s:
            continue
        # ① 冒号标题结构：标题：内容
        if "：" in s:
            head, tail = s.split("：", 1)
            head, tail = head.strip(), tail.strip()
            if head and tail:
                section = head
                out.append(infon("小节", head))
                out.append(infon("属于", tail, head))
                # 尾段若含破折号，再拆同位「A——B」
                if "——" in tail:
                    a, b = tail.split("——", 1)
                    a, b = a.strip(), b.strip()
                    if a and b:
                        out.append(infon("定义为", a, b))
                salient = tail
                continue
        # ② 序号/列表项：1. / 一、 / ①② / 第X条
        m = re.match(r"^(?:[一二三四五六七八九十百\d]+[、.．)]|[①②③④⑤⑥⑦⑧⑨⑩]"
                     r"|第[一二三四五六七八九十百\d]+[条章节部分篇])\s*", s)
        if m:
            item = s[m.end():].strip() or s
            if section:
                out.append(infon("属于", item, section))
            else:
                out.append(infon("小节", item))
            salient = item
            continue
        # ③ 破折号同位解释：A——B → 定义为(A, B)
        if "——" in s:
            a, b = s.split("——", 1)
            a, b = a.strip(), b.strip()
            if a and b:
                out.append(infon("定义为", a, b))
                salient = a
                continue
        # ③.5 疑问句：当小节标题，不当赋值（「痛点是什么」不切成「痛点/什么」）
        if is_question:
            out.append(infon("小节", s))
            section = s
            continue
        # ④ 关系词抽取（代词回溯消解）
        hit = None
        for w in REL_WORDS:
            idx = s.find(w)
            if idx >= 0 and (hit is None or idx < hit[0]):
                hit = (idx, w)
        if hit:
            idx, w = hit
            subj = s[:idx].strip().rstrip("，,。；：") or s
            obj = s[idx + len(w):].strip().lstrip("，,。；：")
            if subj in PRONOUNS and salient:
                subj = salient          # 代词 → 前文显著实体
            pol = -1 if any(nw in s for nw in NEG_WORDS) else 1
            out.append(infon(w, subj, obj, pol=pol) if obj else infon(w, subj, pol=pol))
            salient = obj or subj
        else:
            out.append(infon("提及", s))
            salient = s
    return out


# ---------------- ② 缺口检测器（直接吃 infon） ----------------
def gap_detect(infons):
    """infons: [(关系, 参数元组, 极性)]。返回 (gaps, report)。"""
    from collections import defaultdict
    valmap = defaultdict(set)      # (关系, 实体) → 值集合
    polmap = defaultdict(set)      # (关系, 参数) → 极性集合（直接矛盾）
    as_subj = defaultdict(set)     # 实体 → 作主动参数的关系集合
    as_obj = defaultdict(set)      # 实体 → 作被动参数的关系集合
    mention = set()

    for (rel, args, pol) in infons:
        if rel == "提及":
            mention.add(args[0])
            continue
        if len(args) >= 2:
            valmap[(rel, args[0])].add(args[1])
            as_subj[args[0]].add(rel)
            as_obj[args[1]].add(rel)
            polmap[(rel, args)].add(pol)
        elif len(args) == 1:
            as_subj[args[0]].add(rel)

    gaps = []

    # 矛盾缺口：同一实体同一属性多个值（严重度 = 值分布的 Gini 杂质）
    for (rel, ent), vals in sorted(valmap.items()):
        if len(vals) > 1:
            imp = 1 - dt.purity2(list(vals)) / len(vals)
            gaps.append({"type": "矛盾缺口", "entity": ent, "rel": rel,
                         "values": sorted(vals), "severity": imp})

    # 直接矛盾缺口：同一 infon 正反两极性
    for (rel, args), pols in sorted(polmap.items()):
        if len(pols) > 1:
            gaps.append({"type": "直接矛盾缺口", "infon": (rel, args),
                         "severity": Fraction(1)})

    # 前提缺口：因果关系的「因」没有任何前件（从不作被动参数）
    for (rel, args, pol) in infons:
        if rel in CAUSAL and len(args) >= 2 and args[0] not in as_obj:
            gaps.append({"type": "前提缺口", "edge": (args[0], rel, args[1]),
                         "severity": Fraction(1)})

    # 信息缺口：只被提及、无属性无关连
    linked = set()
    for (rel, args, pol) in infons:
        if rel != "提及":
            linked.update(args)
    for ent in sorted(mention):
        if ent not in linked:
            gaps.append({"type": "信息缺口", "entity": ent, "severity": Fraction(1)})

    report = {"矛盾": sum(1 for g in gaps if g["type"] in ("矛盾缺口", "直接矛盾缺口")),
              "前提": sum(1 for g in gaps if g["type"] == "前提缺口"),
              "信息": sum(1 for g in gaps if g["type"] == "信息缺口")}
    return gaps, report


# ---------------- ③ 观测样本打标 ----------------
def tag_sample(graph, source="文档"):
    """任务=文档分析 → 总事态网络自动标「观测样本」+来源，入样本池。"""
    return {"type": "观测样本", "source": source, "graph": graph,
            "kind": "文档分析总事态网络"}


# ---------------- ④ 注意力调度器 ----------------
def split_chunks(text, max_chars=120):
    """按句切块，累计不超过 max_chars（保留原句末标点，供疑问句判定）。"""
    import re
    sents = [s for s in re.split(r"(?<=[。！？；\n])", text) if s.strip()]
    chunks, cur, n = [], "", 0
    for s in sents:
        if cur and n + len(s) > max_chars:
            chunks.append(cur)
            cur, n = s, len(s)
        else:
            cur += s
            n += len(s)
    if cur:
        chunks.append(cur)
    return chunks


def index_only(entities, max_nodes=50):
    """超内存：只留实体索引，原文存 C 端缓存。"""
    if len(entities) <= max_nodes:
        return {"offloaded": False, "nodes": list(entities)}
    return {"offloaded": True, "index": list(entities), "raw_text": "C端缓存"}


# ---------------- 表格归纳分析（CSV/TSV/分隔符数据 → 归纳统计报告） ----------------
def table_detect(text):
    """表格识别：≥3 行同列数（逗号/制表符/分号分隔）→ (rows, 分隔符) 或 None。
    行的列数一致才算同构——散文里的逗号不会误判。BOM（\\ufeff）剥掉。"""
    lines = [ln.strip().lstrip("\ufeff").strip()
             for ln in text.strip().lstrip("\ufeff").split("\n") if ln.strip()]
    if len(lines) < 3:
        return None
    for sep in (",", "\t", ";", "|"):
        counts = [ln.count(sep) for ln in lines[:20]]
        cols = [c + 1 for c in counts]
        # 同构：≥80% 行列数相同且 ≥2 列
        common_col, n_rows = Counter(cols).most_common(1)[0]
        if n_rows >= max(3, int(len(cols) * 0.8)) and common_col >= 2 \
                and counts.count(common_col - 1) >= 3:
            rows = [[c.strip().strip('"').strip() for c in ln.split(sep)]
                    for ln in lines]
            rows = [r for r in rows if len(r) == common_col]
            if len(rows) >= 3:
                return rows, sep
    return None


def _is_num(cell):
    """单元格是否数值（去引号/空格/百分号/千分位/正负号）。"""
    c = str(cell).strip().strip('"').replace(",", "").replace("%", "")
    try:
        float(c)
        return True
    except ValueError:
        return False


def _num(cell):
    return float(str(cell).strip().strip('"').replace(",", "").replace("%", ""))


def table_analyze(rows, source="表格"):
    """表格归纳分析（纯符号统计，全局规则）：
      ① 表头识别（首行含非数值 → 表头）
      ② 列类型判定：数值列 / 文本列
      ③ 数值列：总和/均值/最大/最小（附归属行的文本列值）
      ④ 文本列：唯一值数 + top3 频次
      ⑤ 归纳：以第一个数值列排序的 top3 + 总量
    输出「归纳总结的分析报告」。"""
    from fractions import Fraction
    if not rows or len(rows) < 2:
        return None
    header = None
    if not all(_is_num(c) for c in rows[0] if str(c).strip()):
        header = [str(c).strip().strip('"') for c in rows[0]]
        body = rows[1:]
    else:
        body = rows
        header = [f"列{i+1}" for i in range(len(rows[0]))]
    if not body:
        return None
    ncol = len(header)
    # 列类型
    col_types = []
    for ci in range(ncol):
        vals = [r[ci] for r in body if ci < len(r)]
        nums = sum(1 for v in vals if _is_num(v))
        col_types.append("数值" if vals and nums >= len(vals) * 0.8 else "文本")
    # 统计
    lines = [f"《{source}》归纳分析：共 {len(body)} 行 × {ncol} 列"]
    col_stats = {}
    for ci in range(ncol):
        cname = header[ci]
        vals = [r[ci] for r in body if ci < len(r)]
        if col_types[ci] == "数值":
            nums = [_num(v) for v in vals]
            total = sum(nums)
            mean = Fraction(int(total * 100), len(nums) * 100)
            mx = max(nums)
            mn = min(nums)
            who_mx = next((r for r in body
                           if ci < len(r) and _is_num(r[ci]) and _num(r[ci]) == mx), [])
            who_str = str(who_mx[0]).strip('"') if who_mx else ""
            lines.append(f"  「{cname}」合计 {total:g}，均值 {float(mean):.1f}，"
                         f"最高 {mx:g}（{who_str}），最低 {mn:g}")
            col_stats[ci] = nums
        else:
            uniq = Counter(str(v).strip('"').strip() for v in vals)
            lines.append(f"  「{cname}」{len(uniq)} 个不同值"
                         + (f"，多为：{'、'.join(f'{k}({v})' for k, v in uniq.most_common(3))}"
                            if len(uniq) < len(vals) else "（逐行唯一，如："
                            + "、".join(list(uniq)[:3]) + "…）"))
    # 归纳：核心指标 = 均值最大的数值列（量级列才是核心——「指数」5163 > 「流行度」12）
    num_cols = [ci for ci in range(ncol) if col_types[ci] == "数值"]
    if num_cols:
        means = {}
        for ci in num_cols:
            nums = col_stats[ci]
            means[ci] = sum(nums) / len(nums) if nums else 0
        ci = max(num_cols, key=lambda c: means[c])
        ranked = sorted(body, key=lambda r: -_num(r[ci]) if _is_num(r[ci]) else 0)
        cname = header[ci].strip('"').strip()
        top3 = "、".join(str(r[0]).strip('"').strip() for r in ranked[:3])
        grand = sum(col_stats[ci])
        lead = ranked[0]
        lead_v = _num(lead[ci]) if _is_num(lead[ci]) else 0
        share = Fraction(int(lead_v * 100), int(grand) * 100) if grand else 0
        lines.append(f"  归纳：按「{cname}」看，{top3} 占大头；"
                     f"头名 {str(lead[0]).strip(chr(34)).strip()} 一项 {lead_v:g}，"
                     f"占总量的 {float(share)*100:.0f}%")
    # ── 洞察层（通用统计维度，非此数据专属）──
    insights = []
    if num_cols:
        # ① 集中度：top10 占核心指标总量的比例 → 头部效应强弱
        vals_ci = sorted((_num(r[ci]) if _is_num(r[ci]) else 0) for r in body)
        grand_abs = sum(vals_ci)
        if grand_abs:
            top10 = sum(vals_ci[-10:])
            conc = Fraction(int(top10 * 100), int(grand_abs) * 100)
            degree = ("高度集中（头部效应强）" if conc >= Fraction(1, 2)
                      else "中度集中" if conc >= Fraction(3, 10)
                      else "分散（长尾特征）")
            insights.append(f"  集中度：前 10 项占「{cname}」总量 {float(conc)*100:.0f}%——{degree}")
        # ② 分布：均值 vs 中位数 → 是否长尾
        svals = sorted(vals_ci)
        n = len(svals)
        median = svals[n // 2] if n % 2 else (svals[n // 2 - 1] + svals[n // 2]) / 2
        if median > 0 and means[ci] > median * 2:
            insights.append(f"  分布：均值 {means[ci]:.0f} 远高于中位数 {median:.0f}"
                            f"——头部拉高，长尾明显")
        # ③ 趋势：有「变动/变化/涨跌」列时，统计升降
        chg_cols = [c for c in num_cols
                    if any(w in header[c] for w in ("变动", "变化", "涨跌", "增减", "较昨"))]
        for cc in chg_cols[:1]:
            cvals = [(_num(r[cc]) if _is_num(r[cc]) else 0) for r in body]
            ups = [v for v in cvals if v > 0]
            downs = [v for v in cvals if v < 0]
            if ups or downs:
                up_top = max(cvals)
                dn_top = min(cvals)
                who_up = next((str(r[0]).strip('"').strip() for r in body
                               if _is_num(r[cc]) and _num(r[cc]) == up_top), "")
                who_dn = next((str(r[0]).strip('"').strip() for r in body
                               if _is_num(r[cc]) and _num(r[cc]) == dn_top), "")
                insights.append(
                    f"  趋势（{header[cc].strip('"').strip()}）：升 {len(ups)} 项 / 降 {len(downs)} 项"
                    + (f"，升最多 {who_up}(+{up_top:g})" if ups else "")
                    + (f"，降最多 {who_dn}({dn_top:g})" if downs else ""))
    lines += insights
    # ④ 一句话总结（关键发现）
    if insights and num_cols:
        top_name = str(ranked[0][0]).strip('"').strip()
        joined = "".join(insights)
        if "高度集中" in joined:
            concl = "头部效应明显，量往头部集中"
        elif "长尾" in joined:
            concl = "长尾结构，头部拉高整体"
        else:
            concl = "整体分布较均匀"
        lines.append(f"  总结：{len(body)} 项里「{top_name}」以{cname} {lead_v:g} 居首——{concl}。")
    lines.append("（数据帽：以上是表格统计归纳——数字照原文算的，口径/真伪你保）")
    return "\n".join(lines)


def analyze_document(text, source="文档"):
    """完整链：分块 → 懂模块出 infon → 缺口检测 → 样本打标。"""
    chunks = split_chunks(text)
    infons = []
    for ch in chunks:
        infons += understand(ch)
    gaps, report = gap_detect(infons)
    sample = tag_sample({"infons": infons, "gaps": gaps}, source=source)
    return {"chunks": len(chunks), "infons": infons, "gaps": gaps,
            "report": report, "sample": sample}


def render_report(res):
    """把分析结果渲染成可读报告（纯符号模板渲染，不训练、不写自然语言）。"""
    from collections import defaultdict
    byrel = defaultdict(int)
    for (rel, _args, _pol) in res["infons"]:
        byrel[rel] += 1
    lines = []
    lines.append("═" * 44)
    lines.append("文档分析报告")
    lines.append(f"来源：{res['sample']['source']}")
    lines.append("═" * 44)
    lines.append("")
    lines.append("【一、总体结构】")
    lines.append(f"- 分块 {res['chunks']} 块，抽取事态子图 {len(res['infons'])} 条")
    lines.append("- 关系类型：" + "、".join(f"{k}×{v}" for k, v in sorted(byrel.items())))
    defs = [args for (rel, args, pol) in res["infons"] if rel == "定义为"]
    if defs:
        lines.append("")
        lines.append("【二、关键定义】")
        for a, b in defs[:8]:
            lines.append(f"- {a} —— {b[:36]}")
    lines.append("")
    lines.append("【三、缺口检测】")
    lines.append(f"- 矛盾 {res['report']['矛盾']}｜前提 {res['report']['前提']}｜信息 {res['report']['信息']}")
    info = [g for g in res["gaps"] if g["type"] == "信息缺口"]
    for i, g in enumerate(info[:8], 1):
        lines.append(f"  {i}. 「{g['entity'][:36]}」—— 只有名字，缺属性/关联")
    for g in res["gaps"]:
        if g["type"] == "矛盾缺口":
            lines.append(f"  · 矛盾：「{g['entity']}」{g['rel']} 前后冲突 {g['values']}")
        elif g["type"] == "前提缺口":
            lines.append(f"  · 前提缺失：{g['edge']}")
    lines.append("")
    lines.append("【四、结论】")
    lines.append("- 文档内部" + ("无矛盾、无前提缺失" if res["report"]["矛盾"] == 0
                       else f"存在 {res['report']['矛盾']} 处矛盾"))
    lines.append(f"- {len(info)} 处信息不完整（只有名字，未展开）" if info else "- 信息完整")
    lines.append(f"- 已作为观测样本入库（来源={res['sample']['source']}），待多文档归纳公理")
    return "\n".join(lines)


# ---------------- 考卷（判据考前冻结） ----------------
def 信念传导分析(doc_text):
    """数据声称 → 信念传导：无出处标等级 0（待验证，不是假）。"""
    import re as _re
    _here = os.path.dirname(os.path.abspath(__file__))
    _sit = os.path.abspath(os.path.join(_here, "..", "situation"))
    if _sit not in sys.path:
        sys.path.insert(0, _sit)
    from propagation import BeliefSituation, infon

    claims = []
    for m in _re.finditer(r"([\u4e00-\u9fffA-Za-z0-9，、()（）]{0,16})"
                          r"(\d+(?:\.\d+)?%|\d+亿|\d+万)"
                          r"([^。；\n]{0,8})", doc_text):
        text = (m.group(1) + m.group(2) + m.group(3)).strip()
        if len(text) < 5:
            continue
        has_src = any(w in text for w in ("据", "来源", "数据显示", "报告", "统计", "调查"))
        claims.append((text, has_src))

    S = BeliefSituation("文档查证")
    for text, has_src in claims:
        S.add_bel(infon("声称", text),
                  Fraction(1) if has_src else Fraction(0), 0,
                  "有出处" if has_src else "无出处")
    unsupported = [t for t, hs in claims if not hs]
    supported = [t for t, hs in claims if hs]
    return {"total": len(claims), "supported": len(supported),
            "unsupported": unsupported}


def render_会话口径(res, 信念=None):
    """把分析结果渲染成会话口径答案（整段话，不分条）。避口径闸禁词。"""
    import html as _html
    from collections import defaultdict
    byrel = defaultdict(int)
    for (rel, _args, _pol) in res["infons"]:
        byrel[rel] += 1
    defs = [a for (r, a, p) in res["infons"] if r == "定义为"]
    info = [g for g in res["gaps"] if g["type"] == "信息缺口"]

    def _clip(x, n):
        x = _html.unescape(x).strip()          # 先解实体再截，避免切断 &quot;
        return x[:n] if len(x) > n else x

    L = []
    if defs:
        dlist = "；".join(f"{_clip(a, 24)}，就是{_clip(b, 28)}" for a, b in defs[:5])
        L.append(f"文档里说的是：{dlist}。")
    if 信念 is not None:
        if 信念["total"]:
            L.append(f"信念传导标出 {信念['total']} 条数据声称，"
                     + ("全部没有出处" if 信念["supported"] == 0
                        else f"其中 {len(信念['unsupported'])} 条没有出处")
                     + "，等级 0，待验证——这些数字站不住。")
    L.append("内部没有自相矛盾、没有断链。" if res["report"]["矛盾"] == 0
             else f"内部有 {res['report']['矛盾']} 处说法冲突。")
    if info:
        L.append(f"有一处没展开——「{_clip(info[0]['entity'], 30)}」，文档里空着没给因果。")
    L.append("已存进样本池，等更多同类文档进来再归纳。")
    return "".join(L)


def demonstrate():
    print("== 文档分析任务本体 + 缺口 + 打标 + 调度：十三题（判据考前冻结） ==")
    verdicts = []

    def judge(i, ok, note):
        verdicts.append(ok)
        print(f"  判：{'✓ 通过' if ok else '✗ 不及格'}——{note}")

    # 1) 任务本体：6 步、顺序链完整
    print("\n【第1题】任务本体（固定骨架）")
    acts = [n["act"] for n in TASK_ANALYZE["nodes"]]
    chain = [e["rel"] for e in TASK_ANALYZE["edges"]]
    print("  动作链：", " → ".join(acts))
    ok1 = len(acts) == 6 and len(chain) == 5 and all(c == "下一步" for c in chain)
    judge(1, ok1, "判据（考前冻结）：6 步子动作、5 条顺序边，骨架完整")

    # 2) 缺口检测：三类缺口全检出（直接吃 infon）
    print("\n【第2题】缺口检测器（吃原生 infon，复用 Gini 杂质）")
    infons = [
        infon("是", "退货率", "30%"),
        infon("是", "退货率", "50%"),          # 矛盾：同属性两个值
        infon("是", "退货率", "30%", pol=-1),  # 直接矛盾：正反极性
        infon("导致", "AI试衣", "退货率降低"),  # 前提缺口：因无前件
        infon("提及", "某品牌"),                # 信息缺口：只有名字
    ]
    gaps, report = gap_detect(infons)
    for g in gaps:
        detail = g.get("entity") or g.get("edge") or g.get("infon")
        print(f"  缺口：{g['type']} {detail} 严重度 {g['severity'].numerator}/{g['severity'].denominator}")
    types = {g["type"] for g in gaps}
    ok2 = ({"矛盾缺口", "直接矛盾缺口", "前提缺口", "信息缺口"} <= types
           and any(g["type"] == "矛盾缺口" and g["severity"] > 0 for g in gaps))
    judge(2, ok2, "判据（考前冻结）：矛盾/直接矛盾/前提/信息 全检出，矛盾带 Gini 严重度")

    # 3) 观测样本打标
    print("\n【第3题】观测样本打标（来源=文档）")
    sample = tag_sample({"infons": infons, "gaps": gaps})
    print(f"  样本：{sample['type']} / 来源={sample['source']} / {sample['kind']}")
    judge(3, sample["type"] == "观测样本" and sample["source"] == "文档",
          "判据（考前冻结）：文档分析产出自动标观测样本，来源=文档，入池")

    # 4) 注意力调度
    print("\n【第4题】注意力调度器")
    text = "第一段。第二段。第三段。第四段。第五段。" * 10
    chunks = split_chunks(text, max_chars=40)
    big = index_only([f"实体{i}" for i in range(60)], max_nodes=50)
    print(f"  分块 {len(chunks)} 块；超内存实体 60 → offloaded={big['offloaded']}、原文存 {big['raw_text']}")
    judge(4, len(chunks) > 1 and big["offloaded"] and big["raw_text"] == "C端缓存",
          "判据（考前冻结）：长文档分块；超内存只留索引，原文放C端缓存")

    # 5) 懂模块：文本 → 原生事态子图（infon）
    print("\n【第5题】懂模块出原生事态子图（非 S-P-O）")
    infs = understand("退货率是30%。AI试衣导致退货率降低。")
    print("  事态子图：", infs)
    ok5 = (("是", ("退货率", "30%"), 1) in infs
           and ("导致", ("AI试衣", "退货率降低"), 1) in infs)
    judge(5, ok5, "判据（考前冻结）：文本直接吐 infon「是(退货率,30%)」「导致(AI试衣,退货率降低)」")

    # 6) 完整链：文本 → 事态子图 → 缺口 → 样本
    print("\n【第6题】完整文档分析链（含矛盾缺口）")
    doc = "退货率是30%。退货率是50%。AI试衣导致退货率降低。"
    res = analyze_document(doc)
    print(f"  分块 {res['chunks']}；缺口 {res['report']}；样本来源 {res['sample']['source']}")
    ok6 = (res["report"]["矛盾"] >= 1 and res["report"]["前提"] >= 1
           and res["sample"]["type"] == "观测样本")
    judge(6, ok6, "判据（考前冻结）：同实体两值→矛盾缺口；因果无前件→前提缺口；产出观测样本")

    # 7) 代词回溯消解：代词不共用实体，消除虚假矛盾
    print("\n【第7题】代词回溯消解（消除虚假矛盾）")
    doc7 = "痛点一：衣服上身效果和预期不符。这是第一大原因。痛点二：质量和描述不符。这是第二大原因。"
    res7 = analyze_document(doc7)
    belongs = any(i[0] == "属于" for i in res7["infons"])
    print(f"  矛盾 {res7['report']['矛盾']} 条；有【属于】从属关系={belongs}")
    judge(7, res7["report"]["矛盾"] == 0 and belongs,
          "判据（考前冻结）：两个「这」消解到不同实体 → 无虚假矛盾；冒号挂从属")

    # 8) 序号/标题列表：条目挂父节点 → 不再标信息缺口
    print("\n【第8题】标题列表过滤假缺口")
    doc8 = "解法：我们怎么做。1. 技术壁垒。2. 运营能力。3. 团队默契。"
    res8 = analyze_document(doc8)
    info_gaps = [g["entity"] for g in res8["gaps"] if g["type"] == "信息缺口"]
    mounted = {i[1][0] for i in res8["infons"] if i[0] in ("属于", "小节")}
    print(f"  挂载条目 {sorted(mounted)}；信息缺口 {info_gaps}")
    ok8 = all(x in mounted for x in ("技术壁垒", "运营能力", "团队默契")) and not info_gaps
    judge(8, ok8, "判据（考前冻结）：序号条目挂【属于】父节点 → 不再标信息缺口")

    # 9) 破折号同位：A——B → 定义为(A,B)，B 挂 A，不再标信息缺口
    print("\n【第9题】破折号同位解释（A——B → 定义为）")
    doc9 = "AI试衣商城——一个用AI技术让用户在线试穿的电商平台。"
    res9 = analyze_document(doc9)
    defs = [i for i in res9["infons"] if i[0] == "定义为"]
    info9 = [g for g in res9["gaps"] if g["type"] == "信息缺口"]
    print(f"  定义为：{defs}；信息缺口 {info9}")
    ok9 = (any(i[1][0] == "AI试衣商城" and i[1][1].startswith("一个用AI技术")
               for i in defs) and not info9)
    judge(9, ok9, "判据（考前冻结）：A——B 生成【定义为】，B 挂 A，不再标信息缺口")

    # 10) 疑问句式：不当赋值
    print("\n【第10题】疑问句式不当赋值（痛点是什么 → 小节，不切「痛点/什么」）")
    doc10 = "痛点是什么？商家痛点一：广告成本高。"
    res10 = analyze_document(doc10)
    bad = [i for i in res10["infons"] if i[0] == "是" and i[1][0] == "痛点"]
    has_q = any(i[0] == "小节" and "痛点是什么" in i[1][0] for i in res10["infons"])
    print(f"  误切「痛点/什么」：{bad}；「痛点是什么」成小节：{has_q}")
    judge(10, not bad and has_q, "判据（考前冻结）：疑问句整体当小节，不把『是』当赋值关系词")

    # 11) 关系词扩充 + 括号注释剥离
    print("\n【第11题】关系词扩充＋括号注释剥离")
    doc11 = "（痛点描述）AI分析你的五官和身材。"
    res11 = analyze_document(doc11)
    an = [i for i in res11["infons"] if i[0] == "分析"]
    paren = any("（" in i[1][0] for i in res11["infons"] if i[0] == "分析")
    print(f"  分析关系：{an}；残留括号注释：{paren}")
    judge(11, any(i[1][0] == "AI" for i in an) and not paren,
          "判据（考前冻结）：「（痛点描述）」剥掉；「AI分析…」拆成 分析(AI, 你的五官)")

    # 12) 会话口径报告过口径闸（无禁词）
    print("\n【第12题】会话口径报告过口径闸")
    import verbalizer as VB
    report = render_会话口径(res)  # res 来自第6题? 用独立小样
    from fractions import Fraction as _F
    sample_res = {"chunks": 1, "infons": [("是", ("退货率", "30%"), 1)],
                  "gaps": [], "report": {"矛盾": 0, "前提": 0, "信息": 0},
                  "sample": {"source": "测试"}}
    r12 = render_会话口径(sample_res)
    print("  报告：", r12.replace("\n", " / ")[:60], "…")
    judge(12, not VB.talk_leaks(r12), "判据（考前冻结）：会话口径报告零机件词，过口径闸")

    # 13) 信念传导：无出处数据声称标等级 0（待验证）
    print("\n【第13题】信念传导（无出处数据声称 → 待验证）")
    r13 = 信念传导分析("退货率是30%。准确率是98%。据报告显示行业平均是83%。")
    print(f"  共 {r13['total']} 条，有出处 {r13['supported']}，无出处 {len(r13['unsupported'])}")
    ok13 = (r13["total"] == 3 and r13["supported"] == 1 and len(r13["unsupported"]) == 2)
    judge(13, ok13, "判据（考前冻结）：带「据报告」的算有出处；其余无出处标待验证")

    npass = sum(bool(x) for x in verdicts)
    print(f"\n== 判定汇总：{npass}/{len(verdicts)} ==")
    if npass == len(verdicts):
        print("PASS 13/13")


if __name__ == "__main__":
    demonstrate()
