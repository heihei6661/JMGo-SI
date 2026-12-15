# -*- coding: utf-8 -*-
"""avatar.py —— 把一张图处理成桌面机器人形象（裁剪 + 缩放 + 透明边）。

做法（不依赖模型）：
  1) 取四边像素均值当背景色；
  2) 与背景色差 > 阈值 的像素视为「人物」，取外接框裁剪；
  3) 缩放到目标高度，四周留 4px 透明边。

用法：
    python3 desktop/avatar.py 原图.png [desktop/avatar.png]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OUT = os.path.join(HERE, "avatar.png")


def _remove_bg(im, tol=42):
    """优先 rembg（u2net）抠图；没有就退回按角落颜色抠。"""
    try:
        from rembg import remove
        return remove(im)
    except Exception:
        pass
    from PIL import Image
    im = im.convert("RGBA")
    w, h = im.size
    px = im.load()
    samples = [px[0, 0], px[w - 1, 0], px[0, h - 1], px[w - 1, h - 1]]
    br = sum(s[0] for s in samples) / 4
    bg = sum(s[1] for s in samples) / 4
    bb = sum(s[2] for s in samples) / 4
    out = im.copy()
    po = out.load()
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            d = abs(r - br) + abs(g - bg) + abs(b - bb)
            if d < tol * 3:
                po[x, y] = (r, g, b, 0)
    return out


from PIL import Image


def _card(im, target_h=210, radius=16):
    """没有抠图模型时的稳妥做法：按「深色头发」定位人物，裁成圆角卡片。"""
    from PIL import Image, ImageDraw, ImageFilter
    im = im.convert("RGB")
    w, h = im.size
    px = im.load()
    x0, y0, x1, y1 = w, h, 0, 0
    for y in range(0, h, 3):
        for x in range(0, w, 3):
            r, g, b = px[x, y]
            if (r + g + b) / 3 < 110:          # 头发/深色部分
                x0, y0 = min(x0, x), min(y0, y)
                x1, y1 = max(x1, x), max(y1, y)
    if x1 <= x0:
        x0, y0, x1, y1 = 0, 0, w, h
    cx = (x0 + x1) / 2
    cw = max(60, (x1 - x0) * 2.6)
    ch = max(80, (y1 - y0) * 3.2)
    box = (int(max(0, cx - cw / 2)), int(max(0, y0 - ch * 0.18)),
           int(min(w, cx + cw / 2)), int(min(h, y0 + ch * 0.82)))
    im = im.crop(box)
    ratio = target_h / im.height
    im = im.resize((max(1, int(im.width * ratio)), target_h), Image.LANCZOS)
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, im.width - 1, im.height - 1), radius=radius, fill=255)
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    out.paste(im, (0, 0), mask)
    return out


def _checker_key(im):
    """棋盘格背景（浅中性灰白）→ 去掉背景，只留最大连通块（人物）。"""
    try:
        import numpy as np
        from scipy import ndimage
    except Exception:
        return None
    a = np.asarray(im.convert("RGB")).astype(int)
    mx, mn = a.max(axis=2), a.min(axis=2)
    corners = [a[0, 0], a[0, -1], a[-1, 0], a[-1, -1]]
    if not all((c.max() - c.min() <= 10) and c.min() >= 215 for c in corners):
        return None
    bg = ((mx - mn) <= 4) & (mn >= 236)
    lbl, _n = ndimage.label(bg)
    edge = set(np.unique(np.concatenate([lbl[0], lbl[-1], lbl[:, 0], lbl[:, -1]])))
    edge.discard(0)
    bgmask = np.isin(lbl, list(edge))
    alpha = (~bgmask).astype(np.uint8) * 255
    lbl2, n2 = ndimage.label(alpha > 0)
    if n2 == 0:
        return None
    sizes = ndimage.sum(alpha > 0, lbl2, range(1, n2 + 1))
    big = int(np.argmax(sizes)) + 1
    ys, xs = np.where(lbl2 == big)
    if len(xs) < 1000:
        return None
    m = ndimage.binary_closing(lbl2 == big, iterations=2)   # 补小缺口
    # 去掉贴图外沿的白边（近中性浅色且紧贴背景的像素）
    whitish = ((mx - mn) <= 8) & (mn >= 225)
    for _ in range(4):
        near = ndimage.binary_dilation(~m, iterations=1)
        m &= ~(whitish & near)
    lbl3, n3 = ndimage.label(m)
    if n3:
        sz3 = ndimage.sum(m, lbl3, range(1, n3 + 1))
        m = (lbl3 == int(np.argmax(sz3)) + 1)
    arr = np.asarray(im.convert("RGBA")).copy()
    alpha = ndimage.gaussian_filter(m.astype(float), 0.5) * 255
    arr[:, :, 3] = alpha.astype(np.uint8)
    out = Image.fromarray(arr).crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))
    return out


def prepare(src, dst=DEFAULT_OUT, target_h=210, tol=42):
    from PIL import Image
    global Image
    im = Image.open(src).convert("RGBA")
    # ① 有 rembg 模型就用它（透明 PNG 最好）
    try:
        import os as _os
        mp = _os.path.expanduser("~/.rembg/models/bria-rmbg/bria-rmbg.onnx")
        if _os.path.exists(mp) and _os.path.getsize(mp) > 1024 * 1024:
            from rembg import remove
            im = remove(im)
        else:
            raise RuntimeError("no model")
    except Exception:
        # ② 棋盘格背景 → 直接抠
        keyed = _checker_key(im)
        if keyed is not None:
            im = keyed
        else:
            # ③ 都不行 → 圆角卡片
            return _save(_card(Image.open(src)), dst)
    im.thumbnail((200, target_h), Image.LANCZOS)
    return _save(im, dst)


def _save(im, dst):
    im.save(dst)
    return dst, im.size


def main():
    if len(sys.argv) < 2:
        print("用法：python3 desktop/avatar.py 原图.png [输出.png]")
        return 1
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_OUT
    path, size = prepare(src, dst)
    print(f"已生成 {path}（{size[0]}x{size[1]}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
