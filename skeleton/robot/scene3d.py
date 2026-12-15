# -*- coding: utf-8 -*-
"""scene3d.py —— 3D 场景图：检测框 + 深度 → 物体在世界里的位置 + 关系。

输入：检测结果（bbox/class/score）、深度图、内参、坐标树
输出：[{"class","score","pos":(x,y,z),"depth"}] + 关系（左/右/前/后/近）

不做：实例分割、物体朝向、遮挡推理。
"""
import math

import depth as DP


def _optical_to_base(p):
    """相机光学坐标（x右/y下/z前）→ 机器人基座（x前/y左/z上）。"""
    x, y, z = p
    return (z, -x, -y)


def objects_3d(dets, depth, fx, fy, cx, cy, tf=None,
               src="camera_link", dst="map", min_score=0.3):
    out = []
    for d in dets or []:
        if float(d.get("score", 0) or 0) < min_score:
            continue
        box = d.get("bbox")
        if not box:
            continue
        z = DP.box_center_depth(depth, box)
        if not z:
            continue
        u = (box[0] + box[2]) / 2.0
        v = (box[1] + box[3]) / 2.0
        p = DP.deproject(u, v, z, fx, fy, cx, cy)
        if not p:
            continue
        p = _optical_to_base(p)
        if tf is not None:
            q = tf.transform_point(src, dst, p)
            if q is None:
                continue
            p = q
        out.append({"class": d.get("class"), "score": float(d["score"]),
                    "pos": (round(p[0], 3), round(p[1], 3), round(p[2], 3)),
                    "depth": round(float(z), 3)})
    return out


def relations(objs, near=0.6):
    """两两关系：left/right/front/behind/near（世界坐标 x 前、y 左）。"""
    rel = {"left": [], "right": [], "front": [], "behind": [], "near": []}
    for i in range(len(objs)):
        for j in range(i + 1, len(objs)):
            a, b = objs[i], objs[j]
            ax, ay, az = a["pos"]
            bx, by, bz = b["pos"]
            dx, dy = bx - ax, by - ay
            dist = math.sqrt(dx * dx + dy * dy + (bz - az) ** 2)
            if dx > 0.2:
                rel["front"].append((a["class"], b["class"]))
            elif dx < -0.2:
                rel["behind"].append((a["class"], b["class"]))
            if dy > 0.2:
                rel["left"].append((a["class"], b["class"]))
            elif dy < -0.2:
                rel["right"].append((a["class"], b["class"]))
            if dist <= near:
                rel["near"].append((a["class"], b["class"]))
    return rel


def describe(objs, rels=None):
    if not objs:
        return "场景里没有可定位的物体"
    parts = [f"{o['class']}({o['pos'][0]:.2f},{o['pos'][1]:.2f},{o['pos'][2]:.2f})"
             for o in objs[:5]]
    txt = "、".join(parts)
    if rels:
        bits = []
        for k, zh in (("left", "在左"), ("right", "在右"),
                      ("front", "在前"), ("behind", "在后"), ("near", "靠近")):
            if rels.get(k):
                a, b = rels[k][0]
                bits.append(f"{a}{zh}{b}")
        if bits:
            txt += "；" + "；".join(bits[:3])
    return txt


def demonstrate():
    import slam

    print("== 3D 场景图：八题（判据考前冻结） ==")
    ok = []

    sim = DP.SimDepth(w=64, h=48, fx=60, fy=60, background=8.0)
    img = sim.render([{"x0": 28, "y0": 18, "x1": 36, "y1": 30, "z": 1.5}])
    dets = [{"class": "cup", "score": 0.9, "bbox": [28, 18, 36, 30]}]
    objs = objects_3d(dets, img, 60, 60, 32, 24)
    ok.append(len(objs) == 1 and abs(objs[0]["pos"][0] - 1.5) < 1e-9)
    print(f"① 单物体 → {objs[0]['pos'] if objs else None}（x=前方 1.5m）")

    ok.append(objs and abs(objs[0]["pos"][1]) < 0.05 and abs(objs[0]["pos"][2]) < 0.05)
    print("② 光心附近 → y/z≈0")

    # 平移到基座（相机在基座前 0.3m）
    import tf as TF
    T = TF.TfTree()
    T.set("base_link", "camera_link", 0.3, 0.0, 0.0, 0.0)
    objs_b = objects_3d(dets, img, 60, 60, 32, 24, tf=T, dst="base_link")
    ok.append(abs(objs_b[0]["pos"][0] - 1.8) < 0.05)
    print(f"③ 变换到基座 → {objs_b[0]['pos']}")

    # 两个物体：左右
    img2 = sim.render([
        {"x0": 10, "y0": 18, "x1": 18, "y1": 30, "z": 2.0},
        {"x0": 46, "y0": 18, "x1": 54, "y1": 30, "z": 2.0},
        {"x0": 28, "y0": 18, "x1": 36, "y1": 30, "z": 1.0}])
    dets2 = [{"class": "cup", "score": 0.9, "bbox": [10, 18, 18, 30]},
             {"class": "bottle", "score": 0.8, "bbox": [46, 18, 54, 30]},
             {"class": "book", "score": 0.7, "bbox": [28, 18, 36, 30]}]
    objs2 = objects_3d(dets2, img2, 60, 60, 32, 24)
    rels = relations(objs2, near=1.2)
    ok.append(len(objs2) == 3 and (rels["left"] or rels["right"]))
    print(f"④ 左右关系 → 左 {len(rels['left'])} / 右 {len(rels['right'])}")

    ok.append(len(rels["near"]) >= 1)
    print(f"⑤ 近距 → {len(rels['near'])} 对")

    txt = describe(objs2, rels)
    ok.append("cup" in txt and "(" in txt)
    print(f"⑥ 描述 → {txt[:48]}…")

    ok.append(objects_3d([], img, 60, 60, 32, 24) == [])
    print("⑦ 空输入 → []")

    low = objects_3d([{"class": "x", "score": 0.1, "bbox": [28, 18, 36, 30]}],
                     img, 60, 60, 32, 24)
    ok.append(low == [])
    print("⑧ 低置信 → 过滤")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
