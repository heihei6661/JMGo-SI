"""
jpegenc.py —— 考卷专用自编码器（不是产品器官）：基线 4:4:4，标准表。
为质量校验存在：把已知像素编进真 JPEG，考卷用解码器解回来逐像素对账——
这是解码器唯一可信的校验法（判据用 ±4 容差收口）。
"""
import struct
import math as _m
import jpegdec

# 裸 cos 表（不带归一；归一在变换处显式乘）
COSF = [[_m.cos((2 * x + 1) * u * _m.pi / 16) for x in range(8)]
        for u in range(8)]


def _build_sym_map(counts, syms):
    m, code, k = {}, 0, 0
    for ln in range(1, 17):
        for _ in range(counts[ln - 1]):
            m[syms[k]] = (code, ln)
            k += 1
            code += 1
        code <<= 1
    return m


DC_MAP = _build_sym_map([0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0],
                        list(range(12)))
AC_SEQ = [0x01, 0x02, 0x03, 0x00, 0x04, 0x11, 0x05, 0x12, 0x21, 0x31, 0x41,
          0x06, 0x13, 0x51, 0x61, 0x07, 0x22, 0x71, 0x14, 0x32, 0x81, 0x91,
          0xa1, 0x08, 0x23, 0x42, 0xb1, 0xc1, 0x15, 0x52, 0xd1, 0xf0,
          0x24, 0x33, 0x62, 0x72, 0x82, 0x09, 0x0a, 0x16, 0x17, 0x18, 0x19,
          0x1a, 0x25, 0x26, 0x27, 0x28, 0x29, 0x2a, 0x34, 0x35, 0x36, 0x37,
          0x38, 0x39, 0x3a, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48, 0x49, 0x4a,
          0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59, 0x5a, 0x63, 0x64, 0x65,
          0x66, 0x67, 0x68, 0x69, 0x6a, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78,
          0x79, 0x7a, 0x83, 0x84, 0x85, 0x86, 0x87, 0x88, 0x89, 0x8a, 0x92,
          0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9a, 0xa2, 0xa3, 0xa4,
          0xa5, 0xa6, 0xa7, 0xa8, 0xa9, 0xaa, 0xb2, 0xb3, 0xb4, 0xb5, 0xb6,
          0xb7, 0xb8, 0xb9, 0xba, 0xc2, 0xc3, 0xc4, 0xc5, 0xc6, 0xc7, 0xc8,
          0xc9, 0xca, 0xd2, 0xd3, 0xd4, 0xd5, 0xd6, 0xd7, 0xd8, 0xd9, 0xda,
          0xe1, 0xe2, 0xe3, 0xe4, 0xe5, 0xe6, 0xe7, 0xe8, 0xe9, 0xea,
          0xf1, 0xf2, 0xf3, 0xf4, 0xf5, 0xf6, 0xf7, 0xf8, 0xf9, 0xfa]
AC_MAP = _build_sym_map([0, 2, 1, 3, 3, 2, 4, 3, 5, 5, 4, 4, 0, 0, 1, 125],
                        AC_SEQ)


def encode(w, h, rgb_rows, qscale=4, trace=None):
    """基线 4:4:4 JPEG（标准表），统一量化 qscale。返回 bytes。
    trace（可选）：逐符号记录（诊断用）。"""
    ZIG = jpegdec.ZIGZAG
    q = [qscale] * 64
    Y = [[0.299 * r + 0.587 * g + 0.114 * b for (r, g, b) in row]
         for row in rgb_rows]
    Cb = [[-0.168736 * r - 0.331264 * g + 0.5 * b + 128.0
           for (r, g, b) in row] for row in rgb_rows]
    Cr = [[0.5 * r - 0.418688 * g - 0.081312 * b + 128.0
           for (r, g, b) in row] for row in rgb_rows]
    bits, scan = [], bytearray()
    pred = [0, 0, 0]

    def put(code, ln, val, nb):
        for i in range(ln - 1, -1, -1):
            bits.append((code >> i) & 1)
        if nb:
            if val < 0:
                val += (1 << nb) - 1
            for i in range(nb - 1, -1, -1):
                bits.append((val >> i) & 1)

    _put_inner = put

    def put_tr(code, ln, val, nb):
        if trace is not None:
            trace.append((len(bits), code, ln, val, nb))
        _put_inner(code, ln, val, nb)
    put = put_tr

    def fwd8(v):
        # 1-D DCT-II：T[u] = S(u)·Σ f(x)·cos((2x+1)uπ/16)，S(0)=1/√2
        return [sum(v[xx] * COSF[u][xx] for xx in range(8))
                * (0.7071067811865476 if u == 0 else 1.0) for u in range(8)]

    def encode_block(plane, ci, X, Yd):
        blk = [[plane[min(Yd + yy, h - 1)][min(X + xx, w - 1)]
                for xx in range(8)] for yy in range(8)]
        # 行变换（频率 v 方向）
        tmp = [[0.0] * 8 for _ in range(8)]
        for yy in range(8):
            r = fwd8([blk[yy][xx] - 128.0 for xx in range(8)])
            for vv in range(8):
                tmp[yy][vv] = r[vv]
        # 列变换＋规范 1/4
        co = [[0.0] * 8 for _ in range(8)]
        for uu in range(8):
            col = [tmp[yy][uu] for yy in range(8)]
            r = fwd8(col)
            for vv in range(8):
                co[uu][vv] = r[vv] * 0.25
        zz = []
        for kz in range(64):
            u, v = ZIG[kz] // 8, ZIG[kz] % 8
            zz.append(int(round(co[u][v] / q[kz])))
        dcd = zz[0] - pred[ci]
        pred[ci] = zz[0]
        cat = dcd.bit_length()
        code, ln = DC_MAP[cat]
        put(code, ln, dcd, cat)
        # 预定位最后非零系数（EOB 收口的关键）
        lastnz = 0
        for kz in range(63, 0, -1):
            if zz[kz]:
                lastnz = kz
                break
        k, run = 1, 0
        while k <= lastnz:
            if zz[k] == 0:
                run += 1
                if run == 16:
                    c2, l2 = AC_MAP[0xF0]
                    put(c2, l2, 0, 0)
                    run = 0
                k += 1
                continue
            sz = abs(zz[k]).bit_length()
            rs = (run << 4) | sz
            c2, l2 = AC_MAP[rs]
            put(c2, l2, zz[k], sz)
            run = 0
            k += 1
        if lastnz < 63:
            c2, l2 = AC_MAP[0x00]
            put(c2, l2, 0, 0)

    mcux, mcuy = (w + 7) // 8, (h + 7) // 8
    planes = (Y, Cb, Cr)
    # MCU 交错（标准流量：每个 MCU 依次含 Y/Cb/Cr 块），DC 预测每人独立
    for my in range(mcuy):
        for mx in range(mcux):
            for ci, plane in enumerate(planes):
                encode_block(plane, ci, mx * 8, my * 8)
    # 整段码流一次落盘：补 0 到字节界，逢 0xFF 立充 0x00
    while len(bits) % 8:
        bits.append(0)
    for k in range(0, len(bits), 8):
        b = 0
        for i in range(8):
            b = (b << 1) | bits[k + i]
        scan.append(b)
        if b == 0xFF:
            scan.append(0x00)

    o = bytearray(b"\xff\xd8")
    seg = b"\x00" + bytes(q)
    o += b"\xff\xdb" + struct.pack(">H", 2 + len(seg)) + bytes(seg)
    sof = b"\x08" + struct.pack(">HH", h, w) + bytes([3])
    for cid in (1, 2, 3):
        sof += bytes([cid, 0x11, 0])
    o += b"\xff\xc0" + struct.pack(">H", 2 + len(sof)) + sof
    for (tc, th, counts, syms) in ((0, 0, [0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0,
                                           0, 0, 0, 0], list(range(12))),
                                   (1, 0, [0, 2, 1, 3, 3, 2, 4, 3, 5, 5, 4, 4,
                                           0, 0, 1, 125], AC_SEQ)):
        b = bytes([(tc << 4) | th]) + bytes(counts) + bytes(syms)
        o += b"\xff\xc4" + struct.pack(">H", 2 + len(b)) + b
    sos = bytes([3, 1, 0x00, 2, 0x00, 3, 0x00, 0, 63, 0])
    o += b"\xff\xda" + struct.pack(">H", 2 + len(sos)) + sos
    o += scan + b"\xff\xd9"
    return bytes(o)
