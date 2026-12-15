"""
facial.py —— 五官分割（局部熵）+ 概念子图 + 懂模块布局校验。

第 2 步：脸部区域内，滑动窗口算局部 Gini 杂质（复用 think/dt.py 的 purity2），
        高熵窗口＝五官/纹理，低熵窗口＝光滑皮肤；Otsu 二值 → 连通域 → 五官候选块。
第 3 步：五官坐标 → 概念子图（节点=五官区域，边=左右/上下/对称），送懂模块
        做**人脸布局一致性**校验（两眼对称在上、鼻中、口下）。

全程纯符号、纯整数/精确有理数，无训练、无神经网络；
只校验布局，不认人脸身份——「是谁」仍不猜。
"""
import os
import sys
from fractions import Fraction

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from think import dt          # purity2/purity3，精确有理数
import imgops


def _win_impurity(g, x0, y0, win):
    """8×8（win×win）窗口的 Gini 杂质 = 1 - purity2/n。"""
    vals = [g[y][x] for y in range(y0, y0 + win) for x in range(x0, x0 + win)]
    n = len(vals)
    if n == 0:
        return Fraction(0)
    return 1 - dt.purity2(vals) / n


def local_entropy_map(g, box, win=8, step=4):
    """box 内滑动窗口局部 Gini 杂质 → 熵图（0..255 整数，供 Otsu）。"""
    x0, y0, x1, y1 = box
    mw = max(1, (x1 - x0 + 1 - win) // step + 1)
    mh = max(1, (y1 - y0 + 1 - win) // step + 1)
    mp = [[0] * mw for _ in range(mh)]
    for my in range(mh):
        for mx in range(mw):
            sx = min(x0 + mx * step, x1 - win + 1)
            sy = min(y0 + my * step, y1 - win + 1)
            mp[my][mx] = int(_win_impurity(g, sx, sy, win) * 255)
    return mp, mw, mh


def segment_features(g, box, win=8, step=4):
    """局部熵 → Otsu 二值 → 闭运算 → 连通域 → 五官候选块（按面积降序）。
    坐标映射回原图。"""
    mp, mw, mh = local_entropy_map(g, box, win, step)
    fm = imgops.binarize(mp)               # 1 = 高熵（五官）
    fm = imgops.close(fm)
    blocks = imgops.components(fm)
    x0, y0 = box[0], box[1]
    feats = []
    for b in blocks:
        feats.append({
            "x0": x0 + b["x0"] * step, "y0": y0 + b["y0"] * step,
            "x1": x0 + b["x1"] * step + win, "y1": y0 + b["y1"] * step + win,
            "cx": x0 + int(b["cx"]) * step + win // 2,
            "cy": y0 + int(b["cy"]) * step + win // 2,
            "N": b["N"], "aspect": b["aspect"],
        })
    feats.sort(key=lambda b: -b["N"])
    return feats


def layout_check(feats, top=4):
    """懂模块：人脸布局一致性。
    取面积最大的 top 个五官块，按 cy 排序定 眼/鼻/口，校验：
      两眼 cy 相近、分居中线左右；鼻在两眼中下方之间；口在鼻下方。
    返回 (判定, 概念子图)。概念子图：节点带 kind(眼/鼻/口)+坐标，边=左右/上下。"""
    if len(feats) < top:
        return "不足", None
    parts = sorted(feats[:top], key=lambda b: (b["cy"], b["cx"]))
    eye_l, eye_r, nose, mouth = parts[0], parts[1], parts[2], parts[3]
    mid_cx = Fraction(eye_l["cx"] + eye_r["cx"], 2)
    sym = abs(eye_l["cy"] - eye_r["cy"]) < 12 and eye_l["cx"] < mid_cx < eye_r["cx"]
    nose_between = (eye_l["cx"] < nose["cx"] < eye_r["cx"]
                    and nose["cy"] > eye_l["cy"])
    mouth_below = mouth["cy"] > nose["cy"]
    ok = sym and nose_between and mouth_below
    sub = {
        "nodes": [{"kind": "眼", "cx": eye_l["cx"], "cy": eye_l["cy"]},
                  {"kind": "眼", "cx": eye_r["cx"], "cy": eye_r["cy"]},
                  {"kind": "鼻", "cx": nose["cx"], "cy": nose["cy"]},
                  {"kind": "口", "cx": mouth["cx"], "cy": mouth["cy"]}],
        "edges": [{"rel": "左右对称", "a": "眼", "b": "眼"},
                  {"rel": "下方", "a": "眼", "b": "鼻"},
                  {"rel": "下方", "a": "鼻", "b": "口"}],
        "consistent": ok,
    }
    return ("一致" if ok else "不一致"), sub


# ---------------- 考卷（判据考前冻结） ----------------
def demonstrate():
    print("== 五官分割＋概念子图＋懂模块：两题（判据考前冻结） ==")
    verdicts = []

    def judge(i, ok, note):
        verdicts.append(ok)
        print(f"  判：{'✓ 通过' if ok else '✗ 不及格'}——{note}")

    # 合成人脸：光滑皮肤 150 + 两眼/鼻/口 棋盘纹理（96×96，间距拉开）
    H = W = 96
    g = [[150] * W for _ in range(H)]
    def put(x0, y0, x1, y1):
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                g[y][x] = 0 if ((x - x0) + (y - y0)) % 2 else 255
    put(16, 16, 23, 23)    # 左眼（中心 x20）
    put(73, 16, 80, 23)    # 右眼（中心 x76，关于 x48 对称）
    put(44, 40, 51, 45)    # 鼻（中心 x47.5）
    put(40, 64, 55, 69)    # 口（中心 x48）

    # 1) 局部熵分割五官：应挑出 ≥4 块
    print("\n【第1题】局部熵分割五官")
    feats = segment_features(g, (0, 0, W - 1, H - 1))
    print(f"  挑出 {len(feats)} 块（前5）：",
          [f"({f['cx']},{f['cy']}) N={f['N']}" for f in feats[:5]])
    judge(1, len(feats) >= 4, "判据（考前冻结）：光滑皮肤低熵、纹理五官高熵 → 至少 4 块")

    # 2) 概念子图 + 懂模块布局校验
    print("\n【第2题】概念子图 + 懂模块布局")
    verdict, sub = layout_check(feats)
    print(f"  判定：{verdict}")
    if sub:
        for nd in sub["nodes"]:
            print(f"    {nd['kind']} @ ({nd['cx']},{nd['cy']})")
    judge(2, verdict == "一致" and sub is not None and sub["consistent"],
          "判据（考前冻结）：两眼对称在上、鼻中、口下 → 布局一致")

    npass = sum(bool(x) for x in verdicts)
    print(f"\n== 判定汇总：{npass}/{len(verdicts)} ==")
    if npass == len(verdicts):
        print("PASS 2/2")


if __name__ == "__main__":
    demonstrate()
