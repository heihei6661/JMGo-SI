"""
jpegdec.py —— JPEG 基线解码器（stdlib 手写，无 PIL/无库依赖）。

诚实声明（宇宙常数）：
  · 支持 baseline sequential DCT（SOF0）、霍夫曼 4:4:4/4:2:0、restart marker。
  · iDCT 用 cos 表——那是规范算法给定的常数（如同拼音表），内部产物；
    像素是解码产物；**判定**（相似度、占比、阈值）仍走精确有理数。
  · 解不动就抛缺口，绝不假造像素。
"""
import math
import struct

# 分离式 iDCT 的规范常数（design-given）：C[u][x] = cos((2x+1)uπ/16) × 归一
_S = math.sqrt(2.0) / 2.0
_C = [[math.cos((2 * x + 1) * u * math.pi / 16) / 2 for x in range(8)]
      for u in range(8)]
_C[0] = [0.3535533905932738] * 8

ZIGZAG = [0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5, 12, 19, 26,
          33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28, 35, 42, 49, 56,
          57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51, 58, 59, 52, 45, 38,
          31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63]


class _Bit:
    """bit 读取器；0xFF 逐 0x00 立充；restart 由外部吞。"""

    def __init__(self, data, pos=0):
        self.d = data
        self.p = pos
        self.b = 0
        self.n = 0

    def bit(self):
        if self.n == 0:
            while True:
                if self.p >= len(self.d):
                    raise ValueError("码流截断")
                self.b = self.d[self.p]
                self.p += 1
                if self.b != 0xFF:
                    self.n = 8
                    break
                nxt = self.d[self.p] if self.p < len(self.d) else 0
                if nxt == 0x00:
                    self.p += 1
                    self.n = 8
                    break
                elif 0xD0 <= nxt <= 0xD7 or nxt == 0xD9:
                    self.p += 1  # restart / EOI：吞掉继续（帧尾会截断抛错）
                else:
                    self.p += 1
                    self.n = 8
                    break
        self.n -= 1
        return (self.b >> self.n) & 1

    def bits(self, k):
        v = 0
        for _ in range(k):
            v = (v << 1) | self.bit()
        return v

    def align(self):
        self.n = 0


def _extend(v, t):
    if t == 0:
        return 0
    return v if v >= (1 << (t - 1)) else v - (1 << t) + 1


def _htbl(counts, syms):
    """counts[16] + 符号 → 霍夫曼码表 [(码, 长, 符号)]。"""
    codes, k = [], 0
    code = 0
    for length in range(1, 17):
        for _ in range(counts[length - 1]):
            codes.append((code, length, syms[k]))
            k += 1
            code += 1
        code <<= 1
    return codes


def _decode_symbol(reader, hufflist):
    cur = 0
    pos = 0  # 同长候选段游标（hufflist 已按 (长, 码) 生序）
    for length in range(1, 17):
        cur = (cur << 1) | reader.bit()
        while pos < len(hufflist) and hufflist[pos][1] == length:
            code, ln, sym = hufflist[pos]
            if code == cur:
                return sym
            pos += 1
    raise ValueError("霍夫曼码不认识")


def _idct1d(v):
    out = [0.0] * 8
    for x in range(8):
        s = v[0] * _C[0][x]
        for u in range(1, 8):
            s += v[u] * _C[u][x]
        out[x] = s
    return out


def _idct_block(coef):
    """系数 → 64 像素 (0..255)，先列后行。"""
    tmp = []
    for vu in range(8):
        col = [coef[u * 8 + vu] for u in range(8)]
        tmp.append(_idct1d(col))
    out = []
    for x in range(8):
        row = [tmp[vu][x] for vu in range(8)]
        out.append(_idct1d(row))
    px = []
    for y in range(8):
        for x in range(8):
            px.append(max(0.0, min(255.0, out[x][y] + 128.0)))
    return px


def decode(data):
    """解基线 JPEG → (宽, 高, RGB 像素行列表)。解不动抛 ValueError。"""
    if data[:3] != b"\xff\xd8\xff":
        raise ValueError("不是 JPEG")
    qt, huffs, comps, sof, scan_pos, scan_order, ri = {}, {}, None, None, None, None, 0
    i = 2
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            raise ValueError("标记流对不上")
        m = data[i + 1]
        if m == 0xD9:
            break
        (ln,) = struct.unpack(">H", data[i + 2:i + 4])
        blob = data[i + 4:i + 2 + ln]
        if m == 0xDB:
            p = 0
            while p < len(blob):
                (pqtq,) = blob[p:p + 1]
                pq, tq = pqtq >> 4, pqtq & 0x0F
                p += 1
                tab = []
                for _ in range(64):
                    if pq:
                        tab.append(struct.unpack(">H", blob[p:p + 2])[0])
                        p += 2
                    else:
                        tab.append(blob[p])
                        p += 1
                qt[tq] = tab
        elif m in (0xC0, 0xC1):
            h, w, n = struct.unpack(">HH", blob[1:5])[0], None, None
            h = struct.unpack(">H", blob[1:3])[0]
            w = struct.unpack(">H", blob[3:5])[0]
            n = blob[5]
            comps = []
            p = 6
            for _ in range(n):
                comps.append({"id": blob[p], "hist": (blob[p + 1] >> 4) & 0xF,
                              "vst": blob[p + 1] & 0xF, "tq": blob[p + 2],
                              "plane": None, "bpx": 0, "bpy": 0})
                p += 3
            sof = {"w": w, "h": h, "comps": comps}
        elif m == 0xC4:
            p = 0
            while p < len(blob):
                tc, th = blob[p] >> 4, blob[p] & 0x0F
                p += 1
                counts = list(blob[p:p + 16])
                p += 16
                nsym = sum(counts)
                huffs[(tc, th)] = _htbl(counts, list(blob[p:p + nsym]))
                p += nsym
        elif m == 0xDD:
            ri = struct.unpack(">H", blob[:2])[0]
        elif m == 0xDA:
            ns = blob[0]
            order = {}
            for k in range(ns):
                order[blob[1 + k * 2]] = ((blob[2 + k * 2] >> 4),
                                          blob[2 + k * 2] & 0x0F)
            scan_pos = i + 2 + ln
            scan_order = order
            break
        i += 2 + ln
    if sof is None or scan_pos is None:
        raise ValueError("SOI 后缺 SOF/SOS——不编像素")
    comps = sof["comps"]
    ht = [max(c["hist"] for c in comps), max(c["vst"] for c in comps)]
    reader = _Bit(data, scan_pos)
    dc_pred = {c["id"]: 0 for c in comps}
    for c in comps:
        c["bpx"] = ((sof["w"] * c["hist"] + ht[0] - 1) // ht[0] + 7) // 8
        c["bpy"] = ((sof["h"] * c["vst"] + ht[1] - 1) // ht[1] + 7) // 8
        c["plane"] = [bytearray(c["bpx"] * 8) for _ in range(c["bpy"] * 8)]

    mcux = (sof["w"] + 8 * ht[0] - 1) // (8 * ht[0])
    mcuy = (sof["h"] + 8 * ht[1] - 1) // (8 * ht[1])
    idx = 0
    for my in range(mcuy):
        for mx in range(mcux):
            for c in comps:
                dt, at = scan_order[c["id"]]
                dch = huffs[(0, dt)]
                ach = huffs[(1, at)]
                qtab = qt[c["tq"]]
                if qtab is None:
                    raise ValueError("量化表缺席")
                for by in range(c["vst"]):
                    for bx in range(c["hist"]):
                        coefs = [0] * 64
                        sy = reader if dch else reader
                        t = _decode_symbol(reader, dch)
                        v = _extend(reader.bits(t) if t else 0, t)
                        dc_pred[c["id"]] += v
                        coefs[0] = dc_pred[c["id"]] * qtab[0]
                        k = 1
                        while k < 64:
                            rs = _decode_symbol(reader, ach)
                            if rs == 0x00:
                                break
                            r = rs >> 4
                            s = rs & 0xF
                            if s == 0:
                                if r == 15:
                                    k += 16
                                    continue
                                break
                            k += r
                            if k > 63:
                                break
                            val = _extend(reader.bits(s), s)
                            coefs[ZIGZAG[k]] = val * qtab[k]
                            k += 1
                        px = _idct_block(coefs)
                        P0, P1 = (mx * c["hist"] + bx) * 8, (my * c["vst"] + by) * 8
                        plane = c["plane"]
                        for yy in range(8):
                            gy2 = P1 + yy
                            if gy2 >= len(plane):
                                continue
                            row = plane[gy2]
                            base = yy * 8
                            for xx in range(8):
                                gx2 = P0 + xx
                                if gx2 < len(row):
                                    row[gx2] = int(px[base + xx])
            idx += 1
            if ri and idx % ri == 0 and idx < mcux * mcuy:
                reader.align()
                while True:
                    if reader.p + 1 >= len(reader.d):
                        break
                    if reader.d[reader.p] == 0xFF and 0xD0 <= reader.d[reader.p + 1] <= 0xD7:
                        reader.p += 2
                        reader.b, reader.n = 0, 0
                        for c2 in comps:
                            dc_pred[c2["id"]] = 0
                        break
                    reader.p += 1
                    if reader.p > len(reader.d):
                        break

    # 组件平面 → RGB（最近邻按采样反向放样）
    rows = []
    ymax = sof["h"]
    for y in range(ymax):
        row = []
        for x in range(sof["w"]):
            chans = []
            for c in comps:
                gx = min(c["bpx"] * 8 - 1, x * c["hist"] // ht[0])
                gy = min(c["bpy"] * 8 - 1, y * c["vst"] // ht[1])
                chans.append(c["plane"][gy][gx])
            if len(chans) == 3:
                Yp = chans[0]
                Cb, Cr = chans[1] - 128.0, chans[2] - 128.0
                r = int(round(Yp + 1.402 * Cr + 0.5))
                g = int(round(Yp - 0.344136 * Cb - 0.714136 * Cr + 0.5))
                b = int(round(Yp + 1.772 * Cb + 0.5))
                row.append((max(0, min(255, r)), max(0, min(255, g)),
                            max(0, min(255, b))))
            else:
                row.append((chans[0],) * 3)
        rows.append(tuple(row))
    return sof["w"], sof["h"], rows
