"""
metacog.py —— 元认知沙盘（② 层，核心）：从图像子图自动归纳本体公理。

不预置任何物体公理，不命名。三步：

1. 一致性校验  检查单样本内部空间矛盾（越界、关系与坐标矛盾），冲突降置信。
               只存一份「观测样本」（部件、相对位置、纹理属性）进长期经验库。
2. 跨样本归纳  对同类型的多张观测，用 Gini/Rényi-3 杂质评估每个候选特征在
               样本间的变化：杂质 0（恒定）→ 保留为不变结构约束；
               杂质 >0（随视角/光照变）→ 剔除（亮度、位置、大小等）。
3. 公理入库匹配 新样本拿公理去对：全中→同类；部分中→部分匹配（追加观测）；
               全不中→新未知物体（等多次观察再归纳）。

特征口径（设计给定）：
  节点形状  compact（宽高比 0.6~1.67）/ flat（≥3 或 ≤1/3）/ mid
  节点亮度  dark（均值<60）/ mid（<140）/ bright（否则）——可变特征，演示被剔除
  边关系    上方/左侧/包围（把 下方/右侧/被包围 归一成同向），附两端形状
全精确有理数，无浮点、无训练、无神经网络。
"""
import os
import sys
from fractions import Fraction

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from think import dt          # purity2/purity3，精确有理数


def _node_by_id(sg, i):
    for nd in sg["nodes"]:
        if nd["id"] == i:
            return nd
    return None


def shape_cat(nd):
    if nd.get("ring"):
        return "ring"
    asp = nd["aspect"]
    if Fraction(3, 5) <= asp <= Fraction(5, 3):
        return "compact"
    if asp >= 3 or asp <= Fraction(1, 3):
        return "flat"
    return "mid"


def bright_cat(nd):
    m = nd.get("mean", Fraction(0))
    if m < 60:
        return "dark"
    if m < 140:
        return "mid"
    return "bright"


def structural_features(sg):
    """把子图抽象成结构特征集（存在性口径）。
    只留形状 + 关系；亮度/大小/位置 = 忽略；背景节点不参与本体（不算是部件）。"""
    shape = {nd["id"]: shape_cat(nd) for nd in sg["nodes"]}
    bg = {nd["id"] for nd in sg["nodes"] if nd.get("bg")}
    feats = set()
    for nd in sg["nodes"]:
        if nd["id"] in bg:
            continue
        feats.add(("shape", shape_cat(nd)))
    for e in sg["edges"]:
        if e["a"] in bg or e["b"] in bg:
            continue
        sa, sb = shape[e["a"]], shape[e["b"]]
        rel = e["rel"]
        if rel == "下方":
            rel, sa, sb = "上方", sb, sa
        elif rel == "右侧":
            rel, sa, sb = "左侧", sb, sa
        elif rel == "被包围":
            rel, sa, sb = "包围", sb, sa
        elif rel == "相邻":
            sa, sb = tuple(sorted((sa, sb)))
        feats.add((rel, sa, sb))
    return feats


def _impurity_of(presence):
    """二元向量（特征各样本有/无）的 Gini 杂质 = 1 - purity2/n，复用 dt.purity2。"""
    n = len(presence)
    if n == 0:
        return Fraction(0)
    return 1 - dt.purity2(presence) / n


def induce(samples):
    """跨样本归纳：返回 {公理特征集, 剔除特征(随视角光照变), 各特征杂质}。
    samples 是一组同类型子图（部件、关系已由 ① 层给出）。"""
    fss = [structural_features(sg) for sg in samples]
    union = set()
    for fs in fss:
        union |= fs
    kept, dropped, report = set(), set(), {}
    for f in sorted(union, key=lambda x: str(x)):
        presence = [1 if f in fs else 0 for fs in fss]
        imp = _impurity_of(presence)
        report[f] = imp
        (kept if imp == 0 else dropped).add(f)
    return {"axiom": kept, "dropped": dropped, "impurity": report}


def consistency(sg, w, h):
    """一致性校验：越界、关系与坐标矛盾 → 冲突清单 + 降置信。"""
    conflicts = []
    for nd in sg["nodes"]:
        if nd["x0"] < 0 or nd["y0"] < 0 or nd["x1"] >= w or nd["y1"] >= h:
            conflicts.append(("越界", nd["id"]))
    for e in sg["edges"]:
        a, b = _node_by_id(sg, e["a"]), _node_by_id(sg, e["b"])
        if a is None or b is None:
            conflicts.append(("缺节点", e))
            continue
        rel = e["rel"]
        if rel in ("上方", "下方", "左侧", "右侧"):
            if not (a["y1"] < b["y0"] or b["y1"] < a["y0"]
                    or a["x1"] < b["x0"] or b["x1"] < a["x0"]):
                conflicts.append(("关系与坐标矛盾", (a["id"], b["id"], rel)))
        if rel == "包围" and not (a["x0"] < b["x0"] and a["x1"] > b["x1"]
                                  and a["y0"] < b["y0"] and a["y1"] > b["y1"]):
            conflicts.append(("包围但坐标不含", (a["id"], b["id"])))
    ok = len(conflicts) == 0
    return {"ok": ok, "conflicts": conflicts,
            "confidence": Fraction(1) if ok else Fraction(1, 2)}


def match(sg, axiom):
    """公理匹配（物体身份＝关系结构）：只看关系特征。
    全中→匹配；部分→部分匹配；全不中→不匹配（新未知）。"""
    RELS = {"上方", "左侧", "包围", "相邻"}
    fs = structural_features(sg)
    edge_axiom = {f for f in axiom if f[0] in RELS}
    if not edge_axiom:
        return "空公理", Fraction(0)
    present = edge_axiom & fs
    ratio = Fraction(len(present), len(edge_axiom))
    if ratio == 1:
        return "匹配", ratio
    if ratio > 0:
        return "部分匹配", ratio
    return "不匹配", ratio


# ---------------- 考卷（判据考前冻结） ----------------
def _mk_node(i, x0, y0, x1, y1, aspect="compact", mean=100):
    a = {"compact": Fraction(1), "flat": Fraction(6), "mid": Fraction(2)}[aspect]
    return {"id": i, "x0": x0, "y0": y0, "x1": x1, "y1": y1,
            "aspect": a, "fill": Fraction(1), "mean": Fraction(mean)}


def demonstrate():
    print("== 元认知沙盘（② 层）：四题（判据考前冻结） ==")
    verdicts = []

    def judge(i, ok, note):
        verdicts.append(ok)
        print(f"  判：{'✓ 通过' if ok else '✗ 不及格'}——{note}")

    # 1) 一致性校验：注入矛盾
    print("\n【第1题】一致性校验")
    bad = {"nodes": [_mk_node(0, 0, 0, 9, 9), _mk_node(1, 5, 5, 6, 6)],
           "edges": [{"a": 0, "b": 1, "rel": "上方"}]}   # 但坐标重叠 → 矛盾
    c = consistency(bad, 32, 32)
    print(f"  ok={c['ok']} 冲突={c['conflicts']} 置信={c['confidence']}")
    judge(1, c["ok"] is False and c["confidence"] < 1,
          "判据（考前冻结）：关系与坐标矛盾被揪出，置信降档")

    # 2) 跨样本归纳：结构恒定保留，某角度才露的把手（随视角变）被剔除
    print("\n【第2题】跨样本归纳（同型三样：compact 上方 flat；一样多露个把手）")
    def mk(extra=False):
        top = _mk_node(0, 12, 4, 15, 7, "compact", 60)
        bot = _mk_node(1, 10, 8, 17, 20, "flat", 120)
        nodes = [top, bot]
        edges = [{"a": 0, "b": 1, "rel": "上方"}]
        if extra:
            nodes.append(_mk_node(2, 18, 10, 20, 12, "mid", 100))   # 把手（某角度）
            edges.append({"a": 1, "b": 2, "rel": "右侧"})
        return {"nodes": nodes, "edges": edges}
    s1 = mk()
    s2 = mk(extra=True)
    s3 = mk()
    r = induce([s1, s2, s3])
    print("  保留公理：", sorted(r["axiom"], key=lambda x: str(x)))
    print("  剔除特征：", sorted(r["dropped"], key=lambda x: str(x)))
    ok2 = (("上方", "compact", "flat") in r["axiom"]
           and ("shape", "compact") in r["axiom"] and ("shape", "flat") in r["axiom"]
           and ("shape", "mid") in r["dropped"])
    judge(2, ok2, "判据（考前冻结）：compact-上方-flat 恒定保留；随视角才露的把手(mid)被杂质剔除")

    # 3) 匹配：同结构新样→匹配；侧并排→不匹配
    print("\n【第3题】公理匹配")
    axiom = r["axiom"]
    same = mk()                       # 同结构（亮度无关，已忽略）
    m1, ratio1 = match(same, axiom)
    side = {"nodes": [_mk_node(0, 4, 4, 7, 7, "compact"), _mk_node(1, 9, 4, 12, 7, "compact")],
            "edges": [{"a": 0, "b": 1, "rel": "左侧"}]}
    m2, ratio2 = match(side, axiom)
    print(f"  同结构新样 → {m1}（{ratio1.numerator}/{ratio1.denominator}）")
    print(f"  侧并排异样 → {m2}（{ratio2.numerator}/{ratio2.denominator}）")
    judge(3, m1 == "匹配" and m2 == "不匹配",
          "判据（考前冻结）：同结构匹配；异结构不匹配（新未知，等归纳）")

    # 4) 端到端：三张合成杯照 → ①子图 → ②归纳出「环形上方柱体」公理
    print("\n【第4题】端到端杯口归纳（①→② 全链，公理自动长出来）")
    import jpegenc
    import jpegdec
    import subgraph as SG
    def cup(bright, dx, r):
        W = H = 48
        rows = [[(10, 10, 10)] * W for _ in range(H)]
        cx, cy = 24 + dx, 12
        for y in range(H):
            for x in range(W):
                d2 = (x - cx) ** 2 + (y - cy) ** 2
                if (r - 1) ** 2 <= d2 <= (r + 1) ** 2:
                    rows[y][x] = (bright, bright, bright)
        for y in range(28, 42):
            for x in range(16, 32):
                rows[y][x] = (bright, bright, bright)
        jpg = jpegenc.encode(W, H, rows, qscale=2)
        w, h, got = jpegdec.decode(jpg)
        return SG.extract_subgraph(w, h, got)
    c1, c2, c3 = cup(200, 0, 6), cup(160, -2, 5), cup(230, 2, 7)
    rr = induce([c1, c2, c3])
    print("  归纳公理：", sorted(rr["axiom"], key=str))
    ok4 = any(("上方", "ring", s) in rr["axiom"] for s in ("compact", "flat", "mid"))
    judge(4, ok4, "判据（考前冻结）：三张杯照自归纳出「环形上方柱体」公理，非手写")

    npass = sum(bool(x) for x in verdicts)
    print(f"\n== 判定汇总：{npass}/{len(verdicts)} ==")
    if npass == len(verdicts):
        print("PASS 4/4")


if __name__ == "__main__":
    demonstrate()
