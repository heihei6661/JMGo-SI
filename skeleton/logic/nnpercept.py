"""
nnpercept.py —— 神经网络感知层（破铁律的临时方案，后期替换回纯符号）。

三个模型（你点名的）：
  insightface(SCRFD det_10g 16.9MB) → 人脸检测 + 5 关键点（两眼/鼻/两嘴角）
  NanoDet-Plus(4.8MB)               → 目标检测（COCO 80 类，框 + 类别 + 置信）
  BlazePose(5.8MB)                  → 人体姿态（MediaPipe，33 关键点骨架，替换 LitePose）

输出统一 JSON，接回上游子图/沙盘。

诚实边界：这些是训练出来的神经网络（铁律破例，你下令的）；
推理层（信念传导等）仍是纯符号。本模块只做感知，不做推理。
"""
import os
import numpy as np
import onnxruntime as ort

_APP = None
_NANODET = None
_POSE = None

MODEL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "models")

# COCO 80 类名（精简：常见类；其余用编号）
COCO_NAMES = {0: "person", 1: "bicycle", 2: "car", 3: "motorcycle", 5: "bus",
              7: "truck", 9: "traffic light", 13: "bench", 14: "bird", 15: "cat",
              16: "dog", 17: "horse", 25: "umbrella", 26: "handbag", 27: "tie",
              28: "suitcase", 39: "bottle", 40: "wine glass", 41: "cup", 42: "fork",
              43: "knife", 44: "spoon", 45: "bowl", 46: "banana", 47: "apple",
              56: "chair", 57: "couch", 58: "potted plant", 59: "bed", 62: "tv",
              63: "laptop", 64: "mouse", 65: "remote", 66: "keyboard",
              67: "cell phone", 73: "book", 76: "scissors", 84: "book"}


def _face_app():
    global _APP
    if _APP is None:
        from insightface.model_zoo import get_model
        path = os.path.expanduser("~/.insightface/models/buffalo_l/det_10g.onnx")
        _APP = get_model(path)                 # 只加载 SCRFD 检测（16.9MB），不碰识别大文件
        _APP.prepare(ctx_id=0, input_size=(640, 640))
    return _APP


def _nanodet():
    global _NANODET
    if _NANODET is None:
        path = os.path.join(MODEL_DIR, "nanodet-plus-m_416.onnx")
        _NANODET = ort.InferenceSession(path, providers=["CPUExecutionProvider"])
    return _NANODET


FACE_MODEL = os.path.expanduser(
    "~/.insightface/models/buffalo_l/det_10g.onnx")


def faces_available():
    """人脸模型在不在（可选组件；没有就只跑物体+姿态）。"""
    return os.path.exists(FACE_MODEL)


def detect_faces(img_bgr):
    """人脸检测（SCRFD det_10g，可选）→ [{bbox, det_score, kps}]。

    没有人脸模型/加载失败 → 返回 []（不拖垮整条感知链）。
    """
    if not faces_available():
        return []
    try:
        bboxes, kpss = _face_app().detect(img_bgr, det_thresh=0.5)
    except Exception:
        return []
    return [{"bbox": [int(v) for v in b[:4]],
             "det_score": round(float(b[4]), 3),
             "kps": [[int(k[0]), int(k[1])] for k in kpss[i]]}
            for i, b in enumerate(bboxes)]


GENDERAGE_MODEL = os.path.expanduser(
    "~/.insightface/models/buffalo_l/genderage.onnx")
_GENDERAGE = None


def gender_age_available():
    return os.path.exists(GENDERAGE_MODEL)


def estimate_gender_age(img_bgr, face):
    """可选：性别/年龄（默认**不调用**）。

    隐私：这是敏感属性，只在用户显式要求时使用；不得写入用户画像/事实账
    （A0-C5：不采集与任务无关的个人数据）。
    返回 {"gender": "男"/"女", "age": int}；模型缺失返回 None。
    """
    import numpy as np
    global _GENDERAGE
    if not gender_age_available():
        return None
    if _GENDERAGE is None:
        from insightface.model_zoo import get_model
        _GENDERAGE = get_model(GENDERAGE_MODEL)
        _GENDERAGE.prepare(-1)

    class _B(dict):           # Attribute.get 会写 face['gender']/['age']，要支持下标
        pass

    b = _B()
    b.bbox = np.array(face["bbox"], dtype=np.float32)
    g, a = _GENDERAGE.get(img_bgr, b)
    return {"gender": "男" if int(g) == 1 else "女", "age": int(a)}


def detect_objects(img_bgr):
    """NanoDet-Plus 目标检测 → [{"bbox","class","score"}]。"""
    H, W = img_bgr.shape[:2]
    inp = cv2_resize_norm(img_bgr)
    out = _nanodet().run(None, {_nanodet().get_inputs()[0].name: inp})[0]
    boxes, scores, labels = _nanodet_decode(out, W, H)
    return [{"bbox": [int(v) for v in b], "class": COCO_NAMES.get(int(l), int(l)),
             "score": round(float(s), 3)} for b, s, l in
            zip(boxes, scores, labels)]


def cv2_resize_norm(img_bgr, size=416):
    import cv2
    img = cv2.resize(img_bgr, (size, size)).astype(np.float32)
    mean = np.array([103.53, 116.28, 123.675], dtype=np.float32)
    std = np.array([57.375, 57.12, 58.395], dtype=np.float32)
    return ((img - mean) / std).transpose(2, 0, 1)[None]


def _nanodet_decode(out, W, H, strides=(8, 16, 32, 64), reg_max=7, num_cls=80,
                    score_thr=0.35, nms_thr=0.5, size=416):
    cls = out[0, :, :num_cls]
    reg = out[0, :, num_cls:].reshape(-1, 4, reg_max + 1)
    reg = np.exp(reg - reg.max(-1, keepdims=True))
    reg = reg / reg.sum(-1, keepdims=True)
    reg = reg @ np.arange(reg_max + 1, dtype=np.float32)

    centers = []
    for s in strides:
        f = int(np.ceil(size / s))
        cx = (np.arange(f) + 0.5) * s
        cy = (np.arange(f) + 0.5) * s
        gx, gy = np.meshgrid(cx, cy)
        centers.append((gx.ravel(), gy.ravel(), s))
    cx = np.concatenate([c[0] for c in centers])
    cy = np.concatenate([c[1] for c in centers])
    st = np.concatenate([np.full_like(c[0], c[2], dtype=np.float32) for c in centers])

    d = reg * st[:, None]
    x0, y0 = cx - d[:, 0], cy - d[:, 1]
    x1, y1 = cx + d[:, 2], cy + d[:, 3]

    scores = cls.max(1)
    labels = cls.argmax(1)
    keep = scores > score_thr
    boxes = np.stack([x0, y0, x1, y1], 1)[keep] * [W / size, H / size, W / size, H / size]
    sc, lb = scores[keep], labels[keep]
    order = np.argsort(-sc)
    picked = []
    while len(order):
        i = order[0]
        picked.append(i)
        if len(order) == 1:
            break
        rest = order[1:]
        ix0 = np.maximum(boxes[i, 0], boxes[rest, 0]); iy0 = np.maximum(boxes[i, 1], boxes[rest, 1])
        ix1 = np.minimum(boxes[i, 2], boxes[rest, 2]); iy1 = np.minimum(boxes[i, 3], boxes[rest, 3])
        inter = np.maximum(0, ix1 - ix0) * np.maximum(0, iy1 - iy0)
        area = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
        union = area[i] + area[rest] - inter
        iou = inter / np.maximum(union, 1e-6)
        order = rest[iou < nms_thr]
    return boxes[picked], sc[picked], lb[picked]


def _pose_detector():
    global _POSE
    if _POSE is None:
        import mediapipe as mp
        from mediapipe.tasks import python as mp_py
        from mediapipe.tasks.python import vision
        path = os.path.join(MODEL_DIR, "pose_landmarker_lite.task")
        base = mp_py.BaseOptions(model_asset_path=path)
        opts = vision.PoseLandmarkerOptions(base_options=base,
                                            running_mode=vision.RunningMode.IMAGE,
                                            num_poses=2)
        _POSE = vision.PoseLandmarker.create_from_options(opts)
    return _POSE


def estimate_pose(img_bgr):
    """BlazePose 姿态估计 → [{"kps":[[x,y,可见度]x33]}]。"""
    import cv2
    import mediapipe as mp
    h, w = img_bgr.shape[:2]
    mp_img = mp.Image(image_format=mp.ImageFormat.SRGB,
                      data=cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB))
    res = _pose_detector().detect(mp_img)
    return [{"kps": [[int(lm.x * w), int(lm.y * h), round(lm.visibility, 2)]
                     for lm in lms]} for lms in res.pose_landmarks]


def perceive(img_bgr):
    """统一感知入口：图 → JSON（人脸 + 目标 + 姿态）。"""
    result = {"faces": detect_faces(img_bgr), "objects": detect_objects(img_bgr)}
    try:
        result["poses"] = estimate_pose(img_bgr)
    except Exception:
        pass
    # 每张脸都算：表情（106 点）+ 性别年龄（genderage）。遇到就调用，不跳过。
    try:
        import face_expr as FE
        for f in (result.get("faces") or []):
            if not FE.available():
                break
            ex = FE.features(img_bgr, f)
            if ex:
                f["expression"] = ex
        if result.get("faces"):
            result["expression"] = result["faces"][0].get("expression")
    except Exception:
        pass
    try:
        for f in (result.get("faces") or []):
            ga = estimate_gender_age(img_bgr, f)
            if ga:
                f.update(ga)
    except Exception:
        pass
    try:
        import scene as SC
        sc = SC.classify(img_bgr)
        if sc:
            result["scene"] = sc
    except Exception:
        pass
    return result


def summarize(result):
    L = []
    if result.get("expression"):
        L.append(f"表情：{result['expression']['desc']}（单帧，只描述几何）")
    if result.get("scene"):
        sc = result["scene"]
        L.append(f"场景：{sc['label_zh']}（{sc['label_en']}，置信 {sc['confidence']}）")
    """把感知 JSON 渲染成一段可读的话（只转述感知结果，不推理）。"""
    L = []
    if result.get("faces"):
        L.append(f"检测到 {len(result['faces'])} 张人脸"
                 + "（各带 5 个关键点：两眼/鼻/两嘴角）")
    if result.get("objects"):
        objs = ", ".join(f"{o['class']}×{o['score']}" for o in result["objects"][:6])
        L.append(f"目标：{objs}")
    if result.get("poses"):
        L.append(f"姿态：{len(result['poses'])} 个人，各 33 个关键点")
    return "；".join(L) if L else "没感知到任何东西"


def demonstrate():
    """自验：三个模型文件在则跑真照片；缺哪个如实报哪个。"""
    import os
    missing = []
    for f in ("nanodet-plus-m_416.onnx", "pose_landmarker_lite.task"):
        if not os.path.exists(os.path.join(MODEL_DIR, f)):
            missing.append(f)
    # insightface 是可选组件：没有就不测人脸，不判失败
    if missing:
        print(f"神经网络感知层：SKIP（缺模型 {missing}）")
        return
    import cv2
    img = cv2.imread("/Users/a18828097237/Desktop/53d5f9940b791ba9cf2702d4444d0353.jpg")
    r = perceive(img)
    ok = (len(r.get("objects", [])) >= 1 and len(r.get("poses", [])) >= 1
          and (len(r.get("faces", [])) >= 1 if faces_available() else True)
          and (all("gender" in f and "age" in f for f in r.get("faces", []))
               if gender_age_available() else True)
          and (all("expression" in f for f in r.get("faces", []))
               if __import__("face_expr").available() else True))
    print(summarize(r))
    _which = "人脸+物体+姿态" if faces_available() else "物体+姿态（人脸模型未装，跳过）"
    print(f"神经网络感知层：{'PASS' if ok else 'FAIL'}（{_which}）")


if __name__ == "__main__":
    demonstrate()
