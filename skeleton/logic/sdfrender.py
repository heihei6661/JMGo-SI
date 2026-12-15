"""
sdfrender.py —— SDF 参数矢量渲染器（纯数学、纯符号、无神经网络、CPU、零 GPU）。

沙盘输出关键点 / bbox / 姿态 / 轮廓参数 → 数学方程画形状（不是贴图、不是像素拟合）。
  · 形状 = 数学公式（SDF 带符号距离场），不是图片素材
  · 矢量：场景用归一化坐标 [0,1]，渲染时缩放到任意分辨率，边缘永不糊
  · 模板：一个人脸 = 一组曲线控制点方程，几 KB 存一套拓扑
  · 自学习：学会新物体 = 拟合一组轮廓控制点 + SDF 参数入规则库

程序化纹理映射（纯数学，零资产，铁律内）：
  · 反锯齿软边：SDF 距离 → 平滑 alpha，边缘不再锯齿
  · value noise：fract(sin) 哈希 + 双线性插值 → 颗粒/材质噪声
  · 渐变 / 条纹纹理
形状的 texture 字段：None(平涂) / "noise" / "gradient" / "stripes"。

SDF 原语（全 numpy 向量化，CPU）：
  sd_circle / sd_ellipse / sd_segment(胶囊) / sd_roundrect
场景：人脸（bbox + 5 关键点）、人体（33 关键点骨架 → 胶囊）。
"""
import numpy as np


# ---------------- SDF 原语（坐标可为归一化或像素，一致即可） ----------------
def sd_circle(px, py, cx, cy, r):
    return np.sqrt((px - cx) ** 2 + (py - cy) ** 2) - r


def sd_ellipse(px, py, cx, cy, rx, ry):
    x = (px - cx) / (rx + 1e-9)
    y = (py - cy) / (ry + 1e-9)
    k = np.sqrt(x ** 2 + y ** 2)
    return (k - 1) * min(rx, ry)


def sd_segment(px, py, ax, ay, bx, by, r):
    pax, pay = px - ax, py - ay
    bax, bay = bx - ax, by - ay
    h = np.clip((pax * bax + pay * bay) / (bax ** 2 + bay ** 2 + 1e-9), 0, 1)
    dx = pax - bax * h
    dy = pay - bay * h
    return np.sqrt(dx ** 2 + dy ** 2) - r


def sd_roundrect(px, py, cx, cy, w, h, r):
    qx = np.abs(px - cx) - (w / 2 - r)
    qy = np.abs(py - cy) - (h / 2 - r)
    ox = np.maximum(qx, 0)
    oy = np.maximum(qy, 0)
    return np.sqrt(ox ** 2 + oy ** 2) + np.minimum(np.maximum(qx, qy), 0) - r


# ---------------- 程序化纹理（纯数学） ----------------
def _hash2(i, j, seed=0.0):
    """GLSL 风格 fract(sin) 哈希 → [0,1)。纯数学，确定性。"""
    h = np.sin(i * 127.1 + j * 311.7 + seed * 74.7) * 43758.5453
    return h - np.floor(h)


def value_noise(px, py, scale=8, seed=0.0):
    """平滑 value noise（格点哈希 + 双线性 smoothstep 插值）→ [0,1]。"""
    x = px * scale
    y = py * scale
    ix = np.floor(x)
    iy = np.floor(y)
    fx = x - ix
    fy = y - iy
    u = fx * fx * (3 - 2 * fx)
    v = fy * fy * (3 - 2 * fy)
    n00 = _hash2(ix, iy, seed)
    n10 = _hash2(ix + 1, iy, seed)
    n01 = _hash2(ix, iy + 1, seed)
    n11 = _hash2(ix + 1, iy + 1, seed)
    return n00 * (1 - u) * (1 - v) + n10 * u * (1 - v) + n01 * (1 - u) * v + n11 * u * v


def _base(s):
    return np.asarray(s["color"], dtype=np.float32)[None, None, :]


def sample_color(s, nx, ny):
    """按形状的 texture 字段采样颜色 → [H,W,3]（或 (1,1,3) 平涂）。"""
    base = _base(s)
    tex = s.get("texture")
    if tex is None:
        return base
    if tex == "noise":
        n = value_noise(nx, ny, s.get("tex_scale", 8), s.get("tex_seed", 0.0))
        amp = s.get("tex_amp", 0.3)
        return base * (1 - amp + 2 * amp * n[..., None])
    if tex == "gradient":
        c2 = np.asarray(s.get("tex_color2", (255, 255, 255)), dtype=np.float32)[None, None, :]
        t = (nx if s.get("tex_axis", "x") == "x" else ny)[..., None]
        return base * (1 - t) + c2 * t
    if tex == "stripes":
        n = np.sin((nx + ny) * s.get("tex_freq", 40) + s.get("tex_seed", 0.0))
        amp = s.get("tex_amp", 0.25)
        return base * (1 + amp * n[..., None])
    return base


# ---------------- 场景构建（归一化 [0,1] 坐标） ----------------
def face_scene(bbox, kps, skin=(214, 152, 110)):
    """bbox=[x0,y0,x1,y1]（归一化），kps=5 关键点（左眼/右眼/鼻/左嘴角/右嘴角，归一化）。"""
    x0, y0, x1, y1 = bbox
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    rx, ry = (x1 - x0) / 2, (y1 - y0) / 2
    le, re, nose, lm, rm = kps
    eye_r = max(0.015, (x1 - x0) / 14)
    return [
        {"fn": sd_ellipse, "args": (cx, cy, rx * 1.02, ry * 1.02), "color": skin},
        {"fn": sd_circle, "args": (le[0], le[1], eye_r), "color": (40, 40, 45)},
        {"fn": sd_circle, "args": (re[0], re[1], eye_r), "color": (40, 40, 45)},
        {"fn": sd_circle, "args": (nose[0], nose[1], eye_r * 0.7), "color": (180, 120, 90)},
        {"fn": sd_segment, "args": (lm[0], lm[1], rm[0], rm[1], eye_r * 0.5), "color": (120, 60, 60)},
    ]


def body_scene(pose, kps_r=0.015, torso=(70, 130, 180)):
    """pose=33 关键点（BlazePose 序，归一化）→ 骨架胶囊。"""
    P = {i: pose[i] for i in range(len(pose))}
    skin = (214, 152, 110)

    def seg(a, b, r, c):
        return {"fn": sd_segment, "args": (P[a][0], P[a][1], P[b][0], P[b][1], r), "color": c}

    return [
        seg(11, 12, kps_r * 1.4, torso), seg(11, 23, kps_r * 1.6, torso),
        seg(12, 24, kps_r * 1.6, torso), seg(23, 24, kps_r * 1.4, torso),
        seg(11, 13, kps_r, skin), seg(13, 15, kps_r, skin),
        seg(12, 14, kps_r, skin), seg(14, 16, kps_r, skin),
        seg(23, 25, kps_r * 1.1, (40, 60, 90)), seg(25, 27, kps_r * 1.1, (40, 60, 90)),
        seg(24, 26, kps_r * 1.1, (40, 60, 90)), seg(26, 28, kps_r * 1.1, (40, 60, 90)),
        {"fn": sd_circle, "args": (P[0][0], P[0][1], kps_r * 1.5), "color": skin},
    ]


# ---------------- 感知 JSON → 场景（对接 nnpercept） ----------------
def scene_from_perception(result, W, H):
    """nnpercept 感知 JSON（faces/poses，像素坐标）→ SDF 场景（归一化）。

    W/H = 原图宽高。姿态先画，人脸后画（脸盖在骨架头上）。
    """
    scene = []
    for p in result.get("poses", []):
        kps = [(x / W, y / H) for x, y, _ in p["kps"]]
        scene += body_scene(kps)
    for f in result.get("faces", []):
        x0, y0, x1, y1 = f["bbox"]
        kps = [[x / W, y / H] for x, y in f["kps"]]
        scene += face_scene([x0 / W, y0 / H, x1 / W, y1 / H], kps)
    return scene


# ---------------- 渲染（归一化 → 任意分辨率，含反锯齿 + 纹理） ----------------
def render(scene, W, H, bg=(245, 245, 245), aa=True):
    img = np.full((H, W, 3), np.asarray(bg, dtype=np.float32), dtype=np.float32)
    y, x = np.mgrid[0:H, 0:W]
    nx = x / max(W - 1, 1)
    ny = y / max(H - 1, 1)
    aa_px = 1.0 / max(W, H)                      # 约 1 像素的反锯齿带宽
    for s in scene:
        d = s["fn"](nx, ny, *s["args"])
        color = sample_color(s, nx, ny)
        if aa:
            alpha = np.clip(0.5 - d / aa_px, 0, 1)[..., None]
        else:
            alpha = (d < 0).astype(np.float32)[..., None]
        img = img * (1 - alpha) + color * alpha
    return img.astype(np.uint8)


# ---------------- 光照渲染（纯数学：法向+漫反射+高光+AO+皮肤次表面近似） ----------------
def render3d(scene, W, H, bg=(245, 245, 245)):
    """光照版：整个场景当一个浮雕场——最小距离场鼓起成高度，梯度当法向，
    Lambert 漫反射 + Blinn-Phong 高光 + 接触阴影(AO) + 皮肤边缘泛红(次表面近似)。
    全程 numpy 纯数学，铁律内。"""
    import math as _m
    y, x = np.mgrid[0:H, 0:W]
    nx = x / max(W - 1, 1)
    ny = y / max(H - 1, 1)
    px = 1.0 / max(W, H)

    # 1) 最小距离场 + 最近形状的基色（纹理照样采样）
    dmin = np.full((H, W), 1e9, np.float32)
    base = np.zeros((H, W, 3), np.float32)
    for s in scene:
        d = s["fn"](nx, ny, *s["args"])
        col = sample_color(s, nx, ny)
        m = d < dmin
        dmin = np.where(m, d, dmin)
        base = np.where(m[..., None], col, base)

    # 2) 高度场：内部按 -d 鼓起（半球感），梯度当法向
    h = np.sqrt(np.clip(-dmin, 0, None) * 0.045)
    e = 2.0 * px
    hx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) / (2 * e)
    hy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) / (2 * e)
    inv = 1.0 / np.sqrt(hx ** 2 + hy ** 2 + 1.0)
    N = np.stack([-hx * inv, -hy * inv, inv], axis=-1)

    # 3) 光照：左上前方主光
    L = np.array([-0.45, -0.55, 0.70]); L = L / np.linalg.norm(L)
    V = np.array([0.0, 0.0, 1.0])
    Hh = (L + V); Hh = Hh / np.linalg.norm(Hh)
    ndl = np.clip((N * L).sum(-1), 0, 1)
    ndh = np.clip((N * Hh).sum(-1), 0, 1) ** 40

    # 4) 接触阴影（边缘带略暗）+ 皮肤次表面近似（边缘泛红）
    ao = (1.0 - 0.30 * np.exp(-np.abs(dmin) / (7.0 * px)))[..., None]
    rim = np.clip(1.0 - np.abs(dmin) / (4.0 * px), 0.0, 1.0)[..., None]
    skin = (np.abs(base - np.array([214, 152, 110], np.float32)).sum(-1) < 60)[..., None]
    shade = base * (0.40 + 0.60 * ndl)[..., None] * ao
    shade = shade + 255.0 * 0.5 * ndh[..., None] * (base / 255.0) * 0.9   # 高光带基色
    warm = np.array([1.10, 0.93, 0.85], np.float32)
    shade = np.where(skin, shade * (1 - rim) + shade * warm * rim, shade)

    # 5) 反锯齿合成
    alpha = np.clip(0.5 - dmin / px, 0, 1)[..., None]
    out = np.array(bg, np.float32) * (1 - alpha) + np.clip(shade, 0, 255) * alpha
    return out.astype(np.uint8)


# ---------------- 模板库（参数模板：学会新物体 = 加一组控制点方程） ----------------
def _tpl_person(cx=0.5):
    """小人：头＋躯干＋四肢（胶囊骨架）。"""
    S = [
        (sd_circle, (cx, 0.26, 0.085), (214, 152, 110)),
        (sd_circle, (cx - 0.032, 0.24, 0.013), (40, 40, 45)),
        (sd_circle, (cx + 0.032, 0.24, 0.013), (40, 40, 45)),
        (sd_segment, (cx, 0.35, cx, 0.6, 0.038), (70, 130, 180)),
        (sd_segment, (cx, 0.4, cx - 0.14, 0.53, 0.028), (214, 152, 110)),
        (sd_segment, (cx, 0.4, cx + 0.14, 0.53, 0.028), (214, 152, 110)),
        (sd_segment, (cx, 0.6, cx - 0.09, 0.88, 0.034), (40, 60, 90)),
        (sd_segment, (cx, 0.6, cx + 0.09, 0.88, 0.034), (40, 60, 90)),
    ]
    return [{"fn": f, "args": a, "color": c} for f, a, c in S]


def _tpl_house(cx=0.5):
    """房子：房身＋双坡顶＋门。"""
    S = [
        (sd_roundrect, (cx, 0.66, 0.46, 0.36, 0.03), (235, 205, 160)),
        (sd_segment, (cx - 0.27, 0.48, cx, 0.24, 0.045), (170, 70, 55)),
        (sd_segment, (cx + 0.27, 0.48, cx, 0.24, 0.045), (170, 70, 55)),
        (sd_roundrect, (cx, 0.79, 0.1, 0.2, 0.02), (95, 60, 40)),
    ]
    return [{"fn": f, "args": a, "color": c} for f, a, c in S]


def _tpl_sun(cx=0.5):
    """太阳：圆＋八根光芒。"""
    import math
    S = [(sd_circle, (cx, 0.42, 0.14), (255, 195, 60))]
    for k in range(8):
        a = math.pi / 4 * k
        S.append((sd_segment,
                  (cx + 0.19 * math.cos(a), 0.42 + 0.19 * math.sin(a),
                   cx + 0.28 * math.cos(a), 0.42 + 0.28 * math.sin(a), 0.022),
                  (255, 195, 60)))
    return [{"fn": f, "args": a, "color": c} for f, a, c in S]


def _tpl_tree(cx=0.5):
    """树：树干＋树冠。"""
    S = [
        (sd_segment, (cx, 0.9, cx, 0.58, 0.04), (110, 80, 50)),
        (sd_circle, (cx, 0.42, 0.21), (60, 140, 60)),
    ]
    return [{"fn": f, "args": a, "color": c} for f, a, c in S]


def _tpl_flower(cx=0.5):
    """花：茎＋花心＋五瓣。"""
    import math
    S = [(sd_segment, (cx, 0.9, cx, 0.52, 0.018), (60, 140, 60))]
    for k in range(5):
        a = math.pi * 2 / 5 * k - math.pi / 2
        S.append((sd_circle, (cx + 0.1 * math.cos(a), 0.42 + 0.1 * math.sin(a), 0.055),
                  (230, 90, 120)))
    S.append((sd_circle, (cx, 0.42, 0.05), (255, 200, 70)))
    return [{"fn": f, "args": a, "color": c} for f, a, c in S]


def _tpl_car(cx=0.5):
    """车：车身＋车顶＋两轮。"""
    S = [
        (sd_roundrect, (cx, 0.68, 0.56, 0.2, 0.05), (200, 60, 60)),
        (sd_roundrect, (cx, 0.52, 0.3, 0.16, 0.05), (200, 60, 60)),
        (sd_circle, (cx - 0.16, 0.82, 0.075), (45, 45, 50)),
        (sd_circle, (cx + 0.16, 0.82, 0.075), (45, 45, 50)),
    ]
    return [{"fn": f, "args": a, "color": c} for f, a, c in S]


def _tpl_face(cx=0.5):
    """笑脸：默认比例的人脸（bbox+关键点全配方）。"""
    bbox = [cx - 0.2, 0.25, cx + 0.2, 0.75]
    kps = [[cx - 0.08, 0.42], [cx + 0.08, 0.42], [cx, 0.53],
           [cx - 0.06, 0.63], [cx + 0.06, 0.63]]
    return face_scene(bbox, kps)


TEMPLATES = {"小人": _tpl_person, "人": _tpl_person,
             "房子": _tpl_house, "太阳": _tpl_sun,
             "树": _tpl_tree, "花": _tpl_flower,
             "汽车": _tpl_car, "车": _tpl_car,
             "笑脸": _tpl_face, "脸": _tpl_face}


def template_names():
    return "、".join(TEMPLATES)


def scene_from_text(text):
    """主体描述 → SDF 场景：认出的模板并排摆（最多 3 个，长词优先防误配）。
    一个都没认出 → (None, [])。"""
    found, taken = [], []
    for name in sorted(TEMPLATES, key=len, reverse=True):
        idx = text.find(name)
        if idx >= 0:
            span = (idx, idx + len(name))
            if not any(a < span[1] and span[0] < b for a, b in taken):
                taken.append(span)
                found.append((name, TEMPLATES[name]))
    if not found:
        return None, []
    found = found[:3]
    n = len(found)
    scene, names = [], []
    for i, (name, fn) in enumerate(found):
        cx = 0.5 if n == 1 else 0.28 + 0.44 * i / (n - 1)
        scene += fn(cx)
        names.append(name)
    return scene, names


# ---------------- 自验 ----------------
def demonstrate():
    print("== SDF 参数矢量渲染器：自验（判据考前冻结） ==")
    import cv2

    bbox = [0.4, 0.3, 0.85, 0.85]
    kps = [[0.5, 0.5], [0.75, 0.5], [0.62, 0.62], [0.55, 0.72], [0.7, 0.72]]
    scene = face_scene(bbox, kps)

    # 1) 结构：头部肤色、眼区深色
    img = render(scene, 256, 256)
    head_px = tuple(img[150, 160])
    eye_px = tuple(img[128, 128])
    print(f"\n【结构】头部像素 {head_px}（应肤色）；眼像素 {eye_px}（应深色）")
    ok1 = head_px[0] > 150 and head_px[2] < 150 and eye_px[0] < 80

    # 2) 矢量：64 与 256 分辨率结构一致
    img64 = render(scene, 64, 64)
    img256 = render(scene, 256, 256)
    e64 = tuple(img64[32, 32])
    e256 = tuple(img256[128, 128])
    print(f"【矢量】64×64 眼像素 {e64}；256×256 眼像素 {e256}——都深色（同一归一化场景）")
    ok2 = e64[0] < 80 and e256[0] < 80

    # 3) 人体骨架：33 关键点 → 胶囊（只填 BlazePose 骨架用到的索引）
    pose = [(0.0, 0.0)] * 33
    pose[0] = (0.62, 0.18)                    # 鼻
    pose[11] = (0.40, 0.40); pose[12] = (0.85, 0.40)   # 肩
    pose[13] = (0.30, 0.62); pose[14] = (0.95, 0.62)   # 肘
    pose[15] = (0.22, 0.82); pose[16] = (1.03, 0.82)   # 腕
    pose[23] = (0.42, 0.55); pose[24] = (0.82, 0.55)   # 髋
    pose[25] = (0.40, 0.75); pose[26] = (0.85, 0.75)   # 膝
    pose[27] = (0.38, 0.95); pose[28] = (0.87, 0.95)   # 踝
    bimg = render(body_scene(pose), 256, 256)
    nonbg = int((bimg != 245).any(-1).sum())
    print(f"【骨架】33 关键点渲染 {tuple(bimg.shape)}，非背景像素 {nonbg}")
    ok3 = nonbg > 200

    # 4) 纹理：头部加 value noise，与平涂产生像素差
    flat = render(scene, 256, 256)
    ts = face_scene(bbox, kps)
    ts[0]["texture"] = "noise"
    ts[0]["tex_scale"] = 6
    ts[0]["tex_amp"] = 0.3
    tex = render(ts, 256, 256)
    diff = float(np.abs(tex.astype(np.int16) - flat.astype(np.int16)).mean())
    print(f"【纹理】噪声纹理 vs 平涂，平均像素差 {diff:.2f}（>0 纹理生效）")
    ok4 = diff > 1.0

    # 5) 反锯齿：软边比硬边多过渡色
    hard = render(scene, 256, 256, aa=False)
    soft = render(scene, 256, 256, aa=True)
    c_hard = len(np.unique(hard.reshape(-1, 3), axis=0))
    c_soft = len(np.unique(soft.reshape(-1, 3), axis=0))
    print(f"【反锯齿】独特色数：软边 {c_soft} vs 硬边 {c_hard}（软边更多过渡色）")
    ok5 = c_soft > c_hard

    # 6) 光照：浮雕着色——头上缘受光应比下缘亮（法向漫反射在起作用）
    lit = render3d(scene, 256, 256)
    top = tuple(int(v) for v in lit[95, 160]); bot = tuple(int(v) for v in lit[210, 160])
    top_m = lit[93:99, 157:164].astype(int).mean()
    bot_m = lit[208:214, 157:164].astype(int).mean()
    print(f"【光照】头上缘 {top} vs 下缘 {bot}——受光面应更亮（均值 {top_m:.0f} > {bot_m:.0f}）")
    ok6 = top_m > bot_m

    cv2.imwrite("/tmp/sdf_face.png", cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
    cv2.imwrite("/tmp/sdf_body.png", cv2.cvtColor(bimg, cv2.COLOR_RGB2BGR))
    cv2.imwrite("/tmp/sdf_face_tex.png", cv2.cvtColor(tex, cv2.COLOR_RGB2BGR))
    cv2.imwrite("/tmp/sdf_face_lit.png", cv2.cvtColor(lit, cv2.COLOR_RGB2BGR))
    ok = ok1 and ok2 and ok3 and ok4 and ok5 and ok6
    print(f"\n== 判定：{'PASS' if ok else 'FAIL'} ==（结构/矢量/骨架/纹理/反锯齿/光照六验）")
    if ok:
        print("PASS 6/6")


if __name__ == "__main__":
    demonstrate()
