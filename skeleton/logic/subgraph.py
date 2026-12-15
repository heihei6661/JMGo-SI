"""
subgraph.py —— 底层图像感知模块（① 层，固定不变，无物体相关规则）。

任意图 → 原始图像子图（区域块节点 + 空间关系边）。

管线（全纯整数/精确有理数，无浮点、无训练、无物体公理）：
  预处理   灰度 → 高斯降噪 → Sobel 边缘
  区域     边缘二值化 → 非边缘连通域 → 区域块
  节点属性 位置(重心/包围盒)、大小(像素数)、长宽比、密实度、
           局部熵(Rényi-3 纯度, think/dt.py)与 GINI(Gini 纯度)
  边       空间关系：包围/被包围/上方/下方/左侧/右侧/相邻

节点不会命名——它不知道这是什么，只交“观测样本”给上层沙盘。
"""
import os
import sys
from fractions import Fraction

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from think import dt          # purity2(Gini) / purity3(Rényi-3)，精确有理数
import imgops


def _impurity(vals):
    """区域内灰度直方图的杂质（归一到 [0,1]）。
    复用 dt.purity2/purity3（未归一的 Σc²/n、Σc³/n²），再除以 n 得
    Gini 杂质 = 1-Σ(c/n)²；Rényi-3 杂质 = 1-Σ(c/n)³。"""
    n = len(vals)
    if n == 0:
        return Fraction(0), Fraction(0)
    gini = 1 - dt.purity2(vals) / n
    r3 = 1 - dt.purity3(vals) / n
    return gini, r3


def _relations(a, b):
    """a 相对 b 的空间关系（可多选）。纯坐标判定。"""
    rels = []
    if a["x0"] < b["x0"] and a["x1"] > b["x1"] and a["y0"] < b["y0"] and a["y1"] > b["y1"]:
        rels.append("包围")
    elif b["x0"] < a["x0"] and b["x1"] > a["x1"] and b["y0"] < a["y0"] and b["y1"] > a["y1"]:
        rels.append("被包围")
    if a["y1"] < b["y0"]:
        rels.append("上方")
    elif b["y1"] < a["y0"]:
        rels.append("下方")
    if a["x1"] < b["x0"]:
        rels.append("左侧")
    elif b["x1"] < a["x0"]:
        rels.append("右侧")
    if not rels:
        rels.append("相邻")
    return rels


def extract_subgraph(w, h, rows):
    """RGB 行 → 子图 dict {"nodes": [...], "edges": [...]}。

    分割（v2，精修）：
      灰度 → 高斯降噪 → Otsu 前景二值 → 闭运算并碎片 → 前景/背景连通域。
      背景块里「被前景围住、不触边界」的是洞，并回它的前景对象（最小包含者），
      并把该对象标 ring=True（有洞＝环）。结果节点 = 前景对象 + 外域背景。
    """
    g = imgops.gray(rows)
    sm = imgops.gaussian(g)
    fg = imgops.binarize(sm)                  # 1 = 前景（亮）
    fg = imgops.close(fg)                     # 闭运算并细缝
    fblocks = imgops.components(fg)
    bgmask = [[1 - e for e in row] for row in fg]
    bblocks = imgops.components(bgmask)

    def border_touch(b):
        return b["x0"] == 0 or b["y0"] == 0 or b["x1"] == w - 1 or b["y1"] == h - 1

    outside = [b for b in bblocks if border_touch(b)]
    holes = [b for b in bblocks if not border_touch(b)]

    # 洞并进最小包含它的前景对象，标 has_hole（环）
    has_hole = {i: False for i in range(len(fblocks))}
    for h in holes:
        best = None
        for i, f in enumerate(fblocks):
            if f["x0"] < h["x0"] and f["x1"] > h["x1"] and f["y0"] < h["y0"] and f["y1"] > h["y1"]:
                if best is None or f["N"] < fblocks[best]["N"]:
                    best = i
        if best is not None:
            has_hole[best] = True

    blocks = fblocks + outside
    bg_ids = {id(b) for b in outside}
    ring_of = {}
    for i, f in enumerate(fblocks):
        ring_of[id(f)] = has_hole[i]

    nodes = []
    for i, b in enumerate(blocks):
        vals = [g[y][x] for y in range(b["y0"], b["y1"] + 1)
                for x in range(b["x0"], b["x1"] + 1)]
        gini_imp, r3_imp = _impurity(vals)
        mean = Fraction(sum(vals), len(vals)) if vals else Fraction(0)
        nodes.append({
            "id": i, "x0": b["x0"], "x1": b["x1"], "y0": b["y0"], "y1": b["y1"],
            "cx": b["cx"], "cy": b["cy"], "N": b["N"],
            "aspect": b["aspect"], "fill": b["fill"],
            "gini_imp": gini_imp, "r3_imp": r3_imp, "mean": mean,
            "ring": ring_of.get(id(b), False),
            "bg": id(b) in bg_ids,
        })

    edges = []
    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            for rel in _relations(nodes[i], nodes[j]):
                edges.append({"a": i, "b": j, "rel": rel})
    return {"nodes": nodes, "edges": edges}


def region_by_bbox(g, nodes, x0, y0, x1, y1):
    """便捷：按包围盒在 nodes 里找块（考卷用）。"""
    for nd in nodes:
        if nd["x0"] == x0 and nd["y0"] == y0 and nd["x1"] == x1 and nd["y1"] == y1:
            return nd
    return None


def _shape_cat(nd):
    """节点形状归类（设计给定）：ring/compact/flat/mid。"""
    if nd.get("ring"):
        return "ring"
    asp = nd["aspect"]
    if Fraction(3, 5) <= asp <= Fraction(5, 3):
        return "compact"
    if asp >= 3 or asp <= Fraction(1, 3):
        return "flat"
    return "mid"


def subgraph_to_json(sg):
    """事态子图 → JSON（空间关系显式 + 定量间距 gap；Fraction 转 "n/d"）。"""
    def frac(x):
        return f"{x.numerator}/{x.denominator}" if isinstance(x, Fraction) else x

    nodes = []
    for nd in sg["nodes"]:
        nodes.append({
            "id": nd["id"],
            "bbox": {"x0": nd["x0"], "x1": nd["x1"], "y0": nd["y0"], "y1": nd["y1"]},
            "centroid": {"cx": frac(nd["cx"]), "cy": frac(nd["cy"])},
            "area": nd["N"],
            "aspect": frac(nd["aspect"]),
            "fill": frac(nd["fill"]),
            "shape": _shape_cat(nd),
            "ring": bool(nd.get("ring")),
            "bg": bool(nd.get("bg")),
        })

    edges = []
    for e in sg["edges"]:
        a, b = sg["nodes"][e["a"]], sg["nodes"][e["b"]]
        rel = e["rel"]
        gap = 0
        if rel == "上方":
            gap = b["y0"] - a["y1"]
        elif rel == "下方":
            gap = a["y0"] - b["y1"]
        elif rel == "左侧":
            gap = b["x0"] - a["x1"]
        elif rel == "右侧":
            gap = a["x0"] - b["x1"]
        edges.append({"a": e["a"], "b": e["b"], "rel": rel, "gap": gap})

    import json
    return json.loads(json.dumps({"nodes": nodes, "edges": edges}, ensure_ascii=False))


# ---------------- 考卷（判据考前冻结） ----------------
def demonstrate():
    import jpegenc
    import jpegdec
    print("== 图像子图（① 层）：四题（判据考前冻结） ==")
    verdicts = []

    def judge(i, ok, note):
        verdicts.append(ok)
        print(f"  判：{'✓ 通过' if ok else '✗ 不及格'}——{note}")

    # 构造：暗背景 + 左上亮方块(4..10,4..10) + 右下亮方块(20..26,20..26)
    print("\n【第1题】区域与空间关系")
    W = H = 32
    rows = [[(10, 10, 10)] * W for _ in range(H)]
    for y in range(H):
        for x in range(W):
            if (4 <= y <= 10 and 4 <= x <= 10) or (20 <= y <= 26 and 20 <= x <= 26):
                rows[y][x] = (200, 200, 200)
    jpg = jpegenc.encode(W, H, rows, qscale=2)
    w2, h2, got = jpegdec.decode(jpg)
    sg = extract_subgraph(w2, h2, got)
    nodes, edges = sg["nodes"], sg["edges"]
    print(f"  节点 {len(nodes)} 个；边 {len(edges)} 条")
    for nd in sorted(nodes, key=lambda x: -x["N"]):
        print(f"    块#{nd['id']} N={nd['N']} 盒[{nd['x0']}..{nd['x1']},{nd['y0']}..{nd['y1']}] "
              f"aspect={nd['aspect'].numerator}/{nd['aspect'].denominator} "
              f"fill={nd['fill'].numerator}/{nd['fill'].denominator}")
    # 找背景（最大块）与两个方块内部（其余两块）
    bg = max(nodes, key=lambda x: x["N"])
    squares = [nd for nd in nodes if nd is not bg]
    ok1 = (len(squares) == 2 and len(nodes) == 3
           and all(nd["aspect"] == 1 and nd["fill"] == 1 for nd in squares))
    sid = {squares[0]["id"], squares[1]["id"]}
    rels = [e["rel"] for e in edges if e["a"] in sid and e["b"] in sid]
    ok1 = ok1 and "上方" in rels and "左侧" in rels
    judge(1, ok1, "判据（考前冻结）：背景＋两方块内部 3 节点；方块 aspect/fill=1；方块间有上方+左侧")

    # 2) 均匀区杂质为 0（纯函数口径）；JPEG 噪声下很小
    print("\n【第2题】均匀区域杂质")
    sq = squares[0]
    gi, r3 = _impurity([200] * 49)
    print(f"  纯色 49 像素杂质 Gini={gi} R3={r3}")
    print(f"  JPEG 解码方块杂质 Gini={sq['gini_imp']}（量化噪声下应 < 1/10）")
    judge(2, gi == 0 and r3 == 0 and sq["gini_imp"] < Fraction(1, 10),
          "判据（考前冻结）：纯色直方图单一 → 杂质 0；JPEG 量化噪声下仍 < 1/10")

    # 3) 纹理区杂质 > 0
    print("\n【第3题】纹理区域杂质 > 0")
    from think import dt as _dt
    tex = [0, 0, 255, 255, 0, 0, 255, 255] * 4
    gi, r3 = _impurity(tex)
    print(f"  纹理灰度直方图杂质 Gini={gi} R3={r3}")
    judge(3, gi > 0 and r3 > 0, "判据（考前冻结）：多值直方图 → 两杂质都 > 0")

    # 4) JSON 映射：空间关系 + 定量间距
    print("\n【第4题】事态子图 JSON 映射（空间关系 + gap）")
    import json as _json
    j = subgraph_to_json(sg)
    jd = _json.dumps(j, ensure_ascii=False)
    has_gap = any("gap" in e for e in j["edges"])
    has_上方 = any(e["rel"] == "上方" for e in j["edges"])
    print(f"  节点 {len(j['nodes'])}、边 {len(j['edges'])}；含 gap={has_gap}、上方={has_上方}")
    judge(4, len(j["nodes"]) == 3 and has_gap and has_上方 and "Fraction" not in jd
          and isinstance(jd, str),
          "判据（考前冻结）：子图映射成 JSON，边带空间关系＋定量间距，无 Fraction 泄漏")

    npass = sum(bool(x) for x in verdicts)
    print(f"\n== 判定汇总：{npass}/{len(verdicts)} ==")
    if npass == len(verdicts):
        print("PASS 4/4")


if __name__ == "__main__":
    demonstrate()
