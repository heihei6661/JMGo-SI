# -*- coding: utf-8 -*-
"""face_embed.py —— 人脸身份特征（ArcFace w600k_r50，512 维 float）。

定位：
  · 感知层已经破例用神经网络（nnpercept 的检测/姿态），这里再补一个「认出是谁」的模型；
    推理层仍是纯符号，不训练、不更新权重。
  · 输出向量**只读**：入库后不做乘法/缩放/数值修改（实体记忆公理1），
    只在检索时算余弦相似度。

模型：~/.insightface/models/buffalo_l/w600k_r50.onnx（166MB，ArcFace R50）
输入：112×112 对齐人脸（5 关键点 norm_crop）→ 输出 512 维特征。
"""
import os

_MODEL = None
_MODEL_PATH = os.path.expanduser(
    "~/.insightface/models/buffalo_l/w600k_r50.onnx")

DIM = 512


def available():
    return os.path.exists(_MODEL_PATH)


def _session():
    global _MODEL
    if _MODEL is None:
        import onnxruntime as ort
        _MODEL = ort.InferenceSession(_MODEL_PATH,
                                      providers=["CPUExecutionProvider"])
    return _MODEL


def embed(img_bgr, face):
    """人脸 → 512 维 float 特征；取不到关键点时返回 None。"""
    import numpy as np
    from insightface.utils import face_align

    kps = face.get("kps") or []
    if len(kps) < 5:
        return None
    try:
        aligned = face_align.norm_crop(img_bgr, np.asarray(kps, dtype=np.float32),
                                       image_size=112)
    except Exception:
        return None
    inp = aligned[:, :, ::-1].astype(np.float32)          # BGR → RGB
    inp = (inp - 127.5) / 127.5
    inp = np.ascontiguousarray(inp.transpose(2, 0, 1)[None])
    sess = _session()
    out = sess.run(None, {sess.get_inputs()[0].name: inp})[0][0]
    return tuple(float(x) for x in out)


def cosine(a, b):
    """余弦相似度（-1..1 的 float；只用于检索比较，不参与任何训练）。"""
    import math
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(float(x) * float(y) for x, y in zip(a, b))
    na = math.sqrt(sum(float(x) * float(x) for x in a))
    nb = math.sqrt(sum(float(y) * float(y) for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


if __name__ == "__main__":
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import cv2
    import nnpercept as NP
    from entity_memory import FACE_THRESHOLD

    print("== 人脸特征（ArcFace 512）三题（判据考前冻结） ==")
    if not available():
        print("SKIP：人脸模型不在（可选组件）：", _MODEL_PATH)
        raise SystemExit(0)

    ok = []
    base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "models", "nanodet_repo", "demo_mnn", "imgs")
    img = cv2.imread(os.path.join(base, "000258.jpg"))
    f = NP.detect_faces(img)[0]
    v1 = embed(img, f)
    v2 = embed(img, f)
    s_same = cosine(v1, v2)
    ok.append(len(v1) == DIM and s_same > 0.99)
    print(f"① 同图两次 → cos={s_same:.4f}，维度={len(v1)}")

    # 缩放 + JPEG 重压 + 裁切：模拟「同一个人另一张照片」
    h, w = img.shape[:2]
    crop = img[int(h * 0.02):int(h * 0.98), int(w * 0.02):int(w * 0.98)]
    small = cv2.resize(crop, (int(w * 0.8), int(h * 0.8)))
    _ok, buf = cv2.imencode(".jpg", small, [int(cv2.IMWRITE_JPEG_QUALITY), 60])
    pert = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    f3 = NP.detect_faces(pert)
    v3 = embed(pert, f3[0]) if f3 else None
    s_pert = cosine(v1, v3) if v3 else 0.0
    ok.append(bool(v3) and s_pert >= float(FACE_THRESHOLD))
    print(f"② 缩放+JPEG+裁切 → cos={s_pert:.4f} ≥ 阈值 {float(FACE_THRESHOLD):.2f}")

    img2 = cv2.imread(os.path.join(base, "000252.jpg"))
    f4 = NP.detect_faces(img2)
    v4 = embed(img2, f4[0]) if f4 else None
    s_diff = cosine(v1, v4) if v4 else 0.0
    ok.append(bool(v4) and s_diff < float(FACE_THRESHOLD))
    print(f"③ 另一张照片（不同人）→ cos={s_diff:.4f} < 阈值")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
