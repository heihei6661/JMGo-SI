# -*- coding: utf-8 -*-
"""face_expr.py —— 五官表情特征（2d106det 的 106 点，几何量，不训练）。

用法：人脸 bbox + 关键点 → 106 点 → 算四个可解释量：
  mouth_curve  嘴角相对嘴中心的抬升（>0 嘴角上扬）
  mouth_open   张嘴程度（0..1）
  eye_open     睁眼程度（0..1）
  brow_down    眉毛下压程度（0..1，越大越像皱眉）

纪律：
  · 只描述几何，不直接下情绪结论（情绪要 ≥3 帧一致才由 affect.py 判）；
  · 单张照片 = 1 帧 → 只给描述，标「单帧」；
  · 模型缺失 → available() 为假，调用方跳过。
"""
import os
from fractions import Fraction

_HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.path.expanduser("~/.insightface/models/buffalo_l/2d106det.onnx")
_MODEL = None


def available():
    return os.path.exists(MODEL)


def _model():
    global _MODEL
    if _MODEL is None:
        from insightface.model_zoo import get_model
        _MODEL = get_model(MODEL)
        _MODEL.prepare(-1)
    return _MODEL


def landmarks(img_bgr, face):
    """→ (106, 2) 的像素坐标；取不到返回 None。"""
    if not available():
        return None
    import numpy as np

    class _F(dict):        # landmark.get 会写 face[taskname]，所以要支持下标
        pass

    f = _F()
    f.bbox = np.array(face["bbox"], dtype=np.float32)
    try:
        return np.asarray(_model().get(img_bgr, f), dtype="float32")
    except Exception:
        return None


def _frac(x, lo=Fraction(-1), hi=Fraction(1)):
    v = Fraction(float(x)).limit_denominator(1000)
    return max(lo, min(hi, v))


def _cluster_x(pts):
    """按 x 中位数把点分成左右两簇（眼睛/眉毛都适用）。"""
    import numpy as np
    xs = pts[:, 0]
    mid = float(np.median(xs))
    left = pts[xs <= mid]
    right = pts[xs > mid]
    return left, right


def features(img_bgr, face):
    """→ {"mouth_curve","mouth_open","eye_open","brow_down","desc"}；失败 None。"""
    import numpy as np
    pts = landmarks(img_bgr, face)
    if pts is None or len(pts) < 100:
        return None
    xs, ys = pts[:, 0], pts[:, 1]
    x0, x1 = float(xs.min()), float(xs.max())
    y0, y1 = float(ys.min()), float(ys.max())
    w, h = max(1e-6, x1 - x0), max(1e-6, y1 - y0)

    # 嘴：下 40% 区域里最靠下的点簇
    lower = pts[ys >= y0 + 0.58 * h]
    if len(lower) < 5:
        lower = pts[ys >= y0 + 0.5 * h]
    mouth = lower
    mw = max(1e-6, float(mouth[:, 0].max() - mouth[:, 0].min()))
    m_center_y = float(mouth[:, 1].mean())
    corners = mouth[(mouth[:, 0] <= mouth[:, 0].min() + mw * 0.15)
                    | (mouth[:, 0] >= mouth[:, 0].max() - mw * 0.15)]
    c_y = float(corners[:, 1].mean())
    mouth_curve = (m_center_y - c_y) / (0.5 * mw)      # 嘴角高于嘴心 → 正
    mouth_open = (float(mouth[:, 1].max() - mouth[:, 1].min())) / mw

    # 眼：上 30%~55% 之间，按 x 分左右
    eye_band = pts[(ys >= y0 + 0.25 * h) & (ys <= y0 + 0.55 * h)]
    if len(eye_band) >= 6:
        l, r = _cluster_x(eye_band)
        def _open(e):
            ew = max(1e-6, float(e[:, 0].max() - e[:, 0].min()))
            eh = float(e[:, 1].max() - e[:, 1].min())
            return eh / ew
        eye_open = (_open(l) + _open(r)) / 2
        eye_w = max(1e-6, float(r[:, 0].max() - r[:, 0].min()))
        eye_center_y = float(np.concatenate([l, r])[:, 1].mean())
    else:
        eye_open, eye_w, eye_center_y = 0.3, w * 0.2, y0 + 0.4 * h

    # 眉：上 10%~30%，离眼睛越近 → 下压越明显
    brow_band = pts[(ys >= y0 + 0.08 * h) & (ys <= y0 + 0.32 * h)]
    brow_center_y = float(brow_band[:, 1].mean()) if len(brow_band) else y0 + 0.2 * h
    gap = max(0.0, eye_center_y - brow_center_y)
    brow_down = 1 - min(Fraction(1), Fraction(gap / (1.2 * eye_w)).limit_denominator(1000))

    mc = _frac(mouth_curve)
    mo = _frac(mouth_open, Fraction(0), Fraction(1))
    eo = _frac(eye_open, Fraction(0), Fraction(1))
    bd = _frac(brow_down, Fraction(0), Fraction(1))

    desc = []
    desc.append("嘴角上扬" if mc > Fraction(1, 10)
                else ("嘴角下垂" if mc < Fraction(-1, 10) else "嘴角平"))
    desc.append("张嘴" if mo > Fraction(1, 3) else "闭嘴")
    desc.append("睁眼" if eo > Fraction(1, 5) else "眯眼")
    desc.append("皱眉" if bd > Fraction(2, 3) else "眉平")
    return {"mouth_curve": str(mc), "mouth_open": str(mo),
            "eye_open": str(eo), "brow_down": str(bd),
            "desc": "、".join(desc)}


def to_affect(expr, frames=1):
    """转成 affect 需要的输入；frames<3 时调用方应判「不可判」。"""
    if not expr:
        return None
    return {"mouth_curve": expr["mouth_curve"],
            "brow_down": expr["brow_down"],
            "eye_open": expr["eye_open"],
            "frames": int(frames)}


def demonstrate():
    print("== 五官表情（106 点几何）：六题（判据考前冻结） ==")
    ok = []
    ok.append(available())
    print(f"① 模型 → {'在' if available() else '缺：' + MODEL}")
    if available():
        import cv2
        p = os.path.join(os.path.dirname(_HERE), "models", "nanodet_repo",
                         "demo_mnn", "imgs", "000258.jpg")
        img = cv2.imread(p)
        import sys
        sys.path.insert(0, _HERE)
        import nnpercept as NP
        faces = NP.detect_faces(img)
        ok.append(len(faces) >= 1)
        print(f"② 人脸 → {len(faces)} 张")
        if faces:
            pts = landmarks(img, faces[0])
            ok.append(pts is not None and len(pts) == 106)
            print(f"③ 106 点 → {0 if pts is None else len(pts)}")
            f1 = features(img, faces[0])
            f2 = features(img, faces[0])
            ok.append(f1 is not None and f1 == f2)
            print(f"④ 同一张图两次 → 一致={f1 == f2}；描述：{f1['desc'] if f1 else '-'}")
            ok.append(f1 is not None and
                      -1 <= float(Fraction(f1["mouth_curve"])) <= 1 and
                      0 <= float(Fraction(f1["eye_open"])) <= 1)
            print(f"⑤ 取值范围 → mouth_curve={f1['mouth_curve']}，"
                  f"eye_open={f1['eye_open']}，brow_down={f1['brow_down']}")
            sig = to_affect(f1, frames=3)
            ok.append(sig is not None and sig["frames"] == 3
                      and sig["mouth_curve"] == f1["mouth_curve"])
            print(f"⑥ 转 affect 信号 → frames={sig['frames'] if sig else '-'}")
        else:
            ok += [False, False, False]
    else:
        print("跳过（模型缺失）")
    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
