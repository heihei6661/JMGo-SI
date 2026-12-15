"""
vision.py —— 识别器官 v0（纯符号两腿，明示这不是神经网络看见）：

腿1 元数据识别：PNG tEXt 生成参数（AI 出图常带 prompt）；JPEG EXIF
    （相机型号/时间/方向/软件/GPS）——纯解析，字节都是账。
腿2 规则启发：JPEG 像素无 decoder，PNG 像素可用——肤色区域规则
    （经典启发阈值，设计给定）给「上部中央有肤色块占几何」的精确分数账。
认知帽（说行）：「识别帽」＝规则与元数据的账，非感知——图里具体是谁、
穿什么，这两腿不背书；空手就说不认识。
"""
import struct
import zlib
from collections import Counter
from fractions import Fraction


# ---------------- PNG 拐角：文本块与像素 ----------------

def png_chunks(data):
    pos = 8
    while pos + 8 <= len(data):
        (ln,) = struct.unpack(">I", data[pos:pos + 4])
        typ = data[pos + 4:pos + 8]
        blob = data[pos + 8:pos + 8 + ln]
        yield typ, blob
        pos += 12 + ln
        if typ == b"IEND":
            break


def png_text_meta(data):
    """PNG tEXt/iTXt（未压缩项）：返回 [(键, 值)]；zTXt 跳过（在注释声明）。"""
    metas = []
    for typ, blob in png_chunks(data):
        if typ == b"tEXt":
            k, _, v = blob.partition(b"\x00")
            metas.append((k.decode("latin-1"), v.decode("utf-8", "ignore")))
        elif typ == b"iTXt":
            k, _, rest = blob.partition(b"\x00")
            if len(rest) < 2:
                continue
            comp_flag = rest[0]
            rest = rest[2:]                      # 压缩方法 ×1
            lang, _, rest = rest.partition(b"\x00")
            trans, _, rest = rest.partition(b"\x00")
            if comp_flag == 0:
                metas.append((k.decode("latin-1"), rest.decode("utf-8", "ignore")))
            else:
                metas.append((k.decode("latin-1"), "（压缩记录，未开抽字口）"))
    return metas


# ---------------- JPEG EXIF（APP1 / TIFF） ----------------

EXIF_TAGS = {0x010F: "厂商", 0x0110: "型号", 0x0132: "时间", 0x0131: "软件",
             0x0112: "方向", 0x010E: "描述", 0x9286: "用户注", 0x8827: "ISO",
             0x829A: "曝光", 0x829D: "光圈"}


def _read_tiff(buf, base, le=False):
    import struct as _s
    fmt = "<I" if le else ">I"
    (tbl_ofs,) = _s.unpack_from(fmt, buf, base + 4)
    tags = {}
    fmt_off = base + tbl_ofs
    if fmt_off + 2 > len(buf):
        return tags
    (cnt,) = _s.unpack_from("<H" if le else ">H", buf, fmt_off)
    for i in range(min(cnt, 60)):
        e = fmt_off + 2 + i * 12
        if e + 12 > len(buf):
            tags["记录"] = "字段表截断——读到哪算哪"
            break
        (tag,) = _s.unpack_from("<H" if le else ">H", buf, e)
        if tag not in EXIF_TAGS:
            continue
        (typ,) = _s.unpack_from("<H" if le else ">H", buf, e + 2)
        (num,) = _s.unpack_from("<I" if le else ">I", buf, e + 4)
        sizes = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 10: 8}
        total = num * sizes.get(typ, 1)
        if total <= 4:
            raw = buf[e + 8:e + 8 + total]
        else:
            (ofv,) = _s.unpack_from("<I" if le else ">I", buf, e + 8)
            raw = buf[base + ofv:base + ofv + total]
        if typ == 2:
            tags[EXIF_TAGS[tag]] = raw.rstrip(b"\x00").decode("utf-8", "ignore")
        else:
            try:
                if typ == 3:
                    fmt_v = "<H" if le else ">H"
                    tags[EXIF_TAGS[tag]] = _s.unpack_from(fmt_v, raw)[0]
                elif typ in (4, 7):
                    fmt_v = "<I" if le else ">I"
                    tags[EXIF_TAGS[tag]] = _s.unpack_from(fmt_v, raw)[0]
                elif typ == 5:
                    fmt_v = "<II" if le else ">II"
                    n0, d0 = _s.unpack_from(fmt_v, raw)
                    tags[EXIF_TAGS[tag]] = Fraction(n0, d0) if d0 else raw.hex()
                else:
                    tags[EXIF_TAGS[tag]] = raw.hex()
            except (struct.error, ValueError):
                tags[EXIF_TAGS[tag]] = "记录损坏，读不动——如实记下"
    return tags


def jpeg_exif(data):
    """找 APP1(Exif) 段，解 TIFF IFD0：返回 {字段: 值}（空手可空）。"""
    i = 2
    while i + 4 < len(data):
        if data[i] != 0xFF:
            break
        marker = data[i + 1]
        if marker == 0xE1 and data[i + 4:i + 10] == b"Exif\x00\x00":
            (seglen,) = struct.unpack(">H", data[i + 2:i + 4])
            tiff = data[i + 10:i + 2 + seglen]
            order = tiff[:2]
            le = order == b"II"
            return _read_tiff(tiff, 0, le)
        seg = 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
        i += seg
    return {}


# ---------------- 规则启发：肤色区域（PNG 像素可用） ----------------

def _is_skin(r, g, b):
    """经典启发（设计给定，明示）：RGB 域判肤。"""
    return (r > 95 and g > 40 and b > 20 and r > g and r > b
            and abs(r - g) > 15 and (r - max(g, b)) > 15)


def skin_stats(data):
    """decode_png 可读 → (总像素, 肤像素, 肤块行界 [起,止] 或 None)；按有理数走。"""
    import intake
    w, h, chan, rows = intake.decode_png(data)
    total = w * h
    skin_rows = []
    for y, row in enumerate(rows):
        n = sum(1 for p in row if _is_skin(p[0], p[1], p[2]))
        if n > 0:
            skin_rows.append(y)
    skin = sum(1 for row in rows for p in row if _is_skin(p[0], p[1], p[2]))
    block = [min(skin_rows), max(skin_rows)] if skin_rows else None
    return total, skin, block


# ---------------- 总口 ----------------

def recognize_image(path_or_bytes, kind=None):
    import intake
    data = path_or_bytes if isinstance(path_or_bytes, bytes) else open(path_or_bytes, "rb").read()
    if kind is None:
        kind = intake.sniff(data)
    out = {"metas": [], "skin": None, "honest": []}
    if kind == "PNG":
        out["metas"] = [(k, v) for k, v in png_text_meta(data) if v.strip()]
        try:
            total, skin, block = skin_stats(data)
            out["skin"] = {"total": total, "skin": skin,
                           "ratio": Fraction(skin, total) if total else None,
                           "rows": block}
        except ValueError as e:
            out["honest"].append(str(e))
    elif kind == "JPEG":
        metas = jpeg_exif(data)
        out["metas"] = list(metas.items())
        out["honest"].append("像素层没有读法——识别只有元数据腿")
    else:
        out["honest"].append("格式没认出——空手自报，不编")
    return out


def spoken(rc):
    """汇总成会话口径的话（识别帽 + 人话；空手不编）。"""
    parts = []
    if rc["metas"]:
        pairs = [f"{k}={v}" for k, v in rc["metas"][:4]]
        parts.append("自带记录：" + "；".join(pairs))
    if rc["skin"] and rc["skin"]["ratio"] is not None:
        sk = rc["skin"]
        if sk["skin"] > 0:
            rowword = f"，集中在第 {sk['rows'][0] + 1}–{sk['rows'][1] + 1} 行" if sk["rows"] else ""
            parts.append(f"按肤色规则有 {sk['skin']}/{sk['total']} 像素是肤色调{rowword}")
    lines = "；".join(parts) if parts else "两腿都空手——不编"
    hat = "识别帽：这是元数据＋规则的账，不是神经网络看见——图里具体是谁穿什么，我不背书"
    return f"（{hat}）{lines}"


def demonstrate():
    import intake
    import verbalizer as VB
    print("== 识别器官：四题（判据考前冻结） ==")
    verdicts = []

    def judge(i, ok, note):
        verdicts.append(ok)
        print(f"  判：{'✓ 通过' if ok else '✗ 不及格'}——{note}")

    def chunk(typ, blob):
        return struct.pack(">I", len(blob)) + typ + blob + struct.pack(">I", 0)

    # 1) 生成参数 PNG（tEXt prompt + 肤色块 4/64）
    print("\n【第1题】PNG：自带生成参数＋肤色规则分数账")
    rows = b""
    for y in range(8):
        px = b""
        for x in range(8):
            px += bytes((200, 150, 110)) if (y in (1, 2) and x in (3, 4)) else bytes((0, 127, 127))
        rows += b"\x00" + px
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", 8, 8, 8, 2, 0, 0, 0))
           + chunk(b"tEXt", "prompt\x00全身照 女生 白墙前".encode("utf-8"))
           + chunk(b"IDAT", zlib.compress(rows))
           + chunk(b"IEND", b""))
    rc = recognize_image(png)
    saying = spoken(rc)
    print("  答：", saying)
    leaks = VB.talk_leaks(saying)
    judge(1, "自带记录：prompt=全身照" in saying and "4/64" in saying
          and "集中在第 2–3 行" in saying and not leaks,
        "判据（考前冻结）：tEXt prompt 抽字＋肤像素 4/64 精确分数＋行界口径闸净")

    # 2) JPEG EXIF（型号 / 方向，手造 TIFF）
    print("\n【第2题】JPEG：EXIF 元数据腿")
    tiff = b"II" + b"\x2a\x00" + b"\x08\x00\x00\x00" + b"\x02\x00"
    e1 = (0x0110).to_bytes(2, "little") + (2).to_bytes(2, "little") \
        + (10).to_bytes(4, "little") + (38).to_bytes(4, "little")
    e2 = (0x0112).to_bytes(2, "little") + (3).to_bytes(2, "little") \
        + (1).to_bytes(4, "little") + (6).to_bytes(2, "little") + b"\x00\x00"
    tiff += e1 + e2 + b"\x00\x00\x00\x00" + "测试机\x00".encode("utf-8")
    app1 = b"\xff\xe1" + struct.pack(">H", 2 + 6 + len(tiff)) + b"Exif\x00\x00" + tiff
    jpeg = b"\xff\xd8" + app1 + b"\xff\xd9"
    rc = recognize_image(jpeg)
    saying = spoken(rc)
    print("  答：", saying)
    judge(2, "型号=测试机" in saying and "方向=6" in saying and not VB.talk_leaks(saying),
          "判据（考前冻结）：EXIF 条目照读（型号/方向），损坏残条如实记不编")

    # 3) 空白对照（无元数据无肤色）
    print("\n【第3题】空白对照：两腿都空手")
    rows = b"".join(b"\x00" + bytes((0, 40, 90)) * 8 for _ in range(8))
    png2 = (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 8, 8, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    rc = recognize_image(png2)
    saying = spoken(rc)
    print("  答：", saying)
    judge(3, "两腿都空手——不编" in saying,
          "判据（考前冻结）：无源无色不猜『是谁/是什么』——空手自报")

    # 4) 会话口径总闸（全部说行重新过闸）
    print("\n【第4题】口径闸复验三条说行")
    three = True
    for blob in (png, jpeg, png2):
        if VB.talk_leaks(spoken(recognize_image(blob))):
            three = False
    judge(4, three, "判据（考前冻结）：帽内豁免、帽外净——识别话全过口径闸")

    npass = sum(bool(x) for x in verdicts)
    print(f"\n== 判定汇总：{npass}/{len(verdicts)} ==")
    if npass == len(verdicts):
        print("PASS 4/4")


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        data = open(sys.argv[1], "rb").read()
        print("容器：", intake.sniff(data))
        print(spoken(recognize_image(data)))
    else:
        demonstrate()
