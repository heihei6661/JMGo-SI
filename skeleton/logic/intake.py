"""
intake.py —— 载荷入口器官：图片与文档进来，读多少说多少，绝不越权猜。

纪律（宇宙常数，明示）：
  · 文档 = 抽字层。txt/md 直读；docx 开包抽 <w:t>；pdf 抽 (…)Tj 字串
    （FlateDecode 用 zlib 解）；html 剥标签；csv 逐行；json 抽标量。
    抽出的句子=**源注**：编译进账时留着原句，不当真相——文件你交，真伪你保。
  · 图片 = 像素符号层。PNG 逐像素解码（无 PIL，stdlib zlib+struct 手写）：
    尺寸、通道、主色占比全精确有理数；JPEG 只报容器层（检索 SOF 出尺寸），
    像素层如实在报：本系统没有感知器官，图里"有谁知道"不猜。
  · 读不了的（废字节/不认识格式）：空手自报，不编怎么读的。
"""
import os
import re
import struct
import zlib
from collections import Counter
from fractions import Fraction

import semantic as S
import fol

TXT_KINDS = {".txt": "纯文本", ".md": "标记文本"}
DOC_KINDS = {".pdf": "PDF", ".docx": "Word文档", ".html": "网页", ".htm": "网页",
             ".csv": "表格", ".json": "结构数据"}
IMG_KINDS = {".png": "PNG图", ".jpg": "JPEG图", ".jpeg": "JPEG图", ".gif": "GIF图",
             ".bmp": "位图"}


# ---------------- 容器嗅探 ----------------

def sniff(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if data.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if data.startswith(b"GIF8"):
        return "GIF"
    if data.startswith(b"BM"):
        return "BMP"
    if data.startswith(b"PK\x03\x04"):
        return "ZIP包"
    if data.startswith(b"%PDF"):
        return "PDF"
    if b"<html" in data[:512].lower() or b"<body" in data[:512].lower():
        return "HTML"
    return None


# ---------------- 文档：抽字层 ----------------

def pdf_extract(data):
    """PDF 抽字：逐 stream，FlateDecode 则 zlib 解；取 (...)Tj 与 [...]TJ 字面。"""
    texts = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
        blob = m.group(1)
        try:
            blob = zlib.decompress(blob)
        except zlib.error:
            pass
        for s in re.finditer(rb"\((.*?)\)\s*Tj", blob, re.S):
            texts.append(s.group(1).decode("utf-8", "ignore"))
        for arr in re.finditer(rb"\[(.*?)\]\s*TJ", blob, re.S):
            inner = b"".join(re.findall(rb"\((.*?)\)", arr.group(1), re.S))
            if inner:
                texts.append(inner.decode("utf-8", "ignore"))
    return texts


def docx_extract(path):
    """docx：zip 开包抽 word/document.xml。
    段落一行行出；表格按行挖出来，单元格「a | b | c」——不再连排。"""
    import zipfile as zfmod
    import html as _h
    raw = zfmod.ZipFile(path).read("word/document.xml").decode("utf-8", "ignore")
    raw = re.sub(r"<w:t\s*/>", "", raw)                 # 自闭合空文本，跳过

    def para_text(p):
        return _h.unescape("".join(
            re.findall(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", p, re.S))).strip()

    def cell_text(tc):
        return para_text(tc)

    out, last = [], 0
    for m in re.finditer(r"<w:tbl>.*?</w:tbl>", raw, re.S):
        for p in re.findall(r"<w:p(?:\s[^>]*)?>(.*?)</w:p>", raw[last:m.start()], re.S):
            t = para_text(p)
            if t:
                out.append(t)
        for tr in re.findall(r"<w:tr(?:\s[^>]*)?>(.*?)</w:tr>", m.group(0), re.S):
            cells = [cell_text(tc) for tc in
                     re.findall(r"<w:tc(?:\s[^>]*)?>(.*?)</w:tc>", tr, re.S)]
            cells = [c for c in cells if c]
            if cells:
                out.append(" | ".join(cells))
        last = m.end()
    for p in re.findall(r"<w:p(?:\s[^>]*)?>(.*?)</w:p>", raw[last:], re.S):
        t = para_text(p)
        if t:
            out.append(t)
    return "\n".join(out)


def xlsx_extract(path):
    """xlsx：openpyxl 逐表逐行，「a | b | c」出；数值原样。
    空单元格保留空位（列对齐）——删了会让行内列数不齐，下游表格识别失效。"""
    try:
        from openpyxl import load_workbook
    except ImportError:
        return None
    try:
        wb = load_workbook(path, data_only=True, read_only=True)
    except Exception:
        return None
    out = []
    for ws in wb.worksheets:
        out.append(f"【表：{ws.title}】")
        for row in ws.iter_rows(values_only=True):
            cells = ["" if v is None else str(v).strip() for v in row]
            while cells and not cells[-1]:
                cells.pop()                       # 行尾空位裁掉（行首/中间保留对齐）
            if cells:
                out.append(" | ".join(cells))
    wb.close()
    return "\n".join(out) if out else None


def pptx_extract(path):
    """pptx：zip 开包抽 ppt/slides/slideN.xml 的 <a:t> 文本，按页出。
    老 .ppt（二进制）开不了包，如实返回 None。"""
    import zipfile as zfmod
    import html as _h
    try:
        z = zfmod.ZipFile(path)
    except Exception:
        return None                      # .ppt 老格式不是 zip——没读法
    slides = sorted(
        (n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
        key=lambda n: int(re.search(r"(\d+)", n).group(1)))
    out = []
    for i, n in enumerate(slides, 1):
        xml = z.read(n).decode("utf-8", "ignore")
        runs = [_h.unescape(t).strip()
                for t in re.findall(r"<a:t(?:\s[^>]*)?>(.*?)</a:t>", xml, re.S)]
        runs = [t for t in runs if t]
        if runs:
            out.append(f"【第{i}页】" + " / ".join(runs))
    return "\n".join(out) if out else None


def html_extract(data):
    txt = data.decode("utf-8", "ignore")
    txt = re.sub(r"<script.*?</script>|<style.*?</style>", " ", txt, flags=re.S | re.I)
    txt = re.sub(r"<[^>]+>", " ", txt)
    for a, b in (("&lt;", "<"), ("&gt;", ">"), ("&amp;", "&"), ("&quot;", '"'), ("&#39;", "'")):
        txt = txt.replace(a, b)
    return re.sub(r"\s+", " ", txt).strip()


def json_extract(data):
    import json as jmod
    try:
        obj = jmod.loads(data.decode("utf-8", "ignore"))
    except Exception:
        return None
    scalars = []

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                scalars.append(str(k))
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif o is not None:
            scalars.append(str(o))
    walk(obj)
    return " ".join(scalars)


def extract_document(path):
    """抽字总口：返回 (原文行列表, 类型名, 缺口注或None)。"""
    ext = os.path.splitext(path)[1].lower()
    with open(path, "rb") as fh:
        data = fh.read()
    kind = sniff(data) or ""
    if ext == ".pdf" or kind == "PDF":
        return pdf_extract(data), "PDF", None
    if ext == ".docx" or kind == "ZIP包" and ext == ".docx":
        return [docx_extract(path)], "Word文档", None
    if ext == ".xlsx" or ext == ".xls":
        txt = xlsx_extract(path)
        if txt is None and ext == ".xls":
            return None, "表格", "老 .xls 是二进制格式没读法——用 Excel 另存为 .xlsx 就能读"
        return (txt.split("\n") if txt else None), "表格", \
               (None if txt else "xlsx 开包没读出内容")
    if ext in (".pptx", ".ppt"):
        txt = pptx_extract(path)
        if txt is None and ext == ".ppt":
            return None, "演示文稿", "老 .ppt 是二进制格式没读法——另存为 .pptx 就能读"
        return (txt.split("\n") if txt else None), "演示文稿", None
    if ext == ".html" or ext == ".htm" or kind == "HTML":
        return [html_extract(data)], "网页", None
    if ext == ".json":
        out = json_extract(data)
        return (out.strip().split(" ") if out else None), "结构数据", None
    if ext == ".csv":
        rows = data.decode("utf-8", "ignore").strip().splitlines()
        return rows, "表格", None
    if ext in TXT_KINDS:
        return data.decode("utf-8", "ignore").strip().split("\n"), TXT_KINDS[ext], None
    return None, "不认识", "格式没被读法认出——空手自报，不编"


# ---------------- 图片：像素符号层 ----------------

def _png_channels(colortype):
    return {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(colortype)


def decode_png(data):
    """PNG 子集解码（位深8、冻结行滤 0–4）：返回 (宽, 高, 通道, 像素行列表)。
    像素元组按通道展开；调色板型先解 PLTE。支持不了→异常抛缺口。"""
    pos, chunks = 8, {}
    idat, plte = b"", None
    while pos < len(data):
        (ln,) = struct.unpack(">I", data[pos:pos + 4])
        typ = data[pos + 4:pos + 8]
        blob = data[pos + 8:pos + 8 + ln]
        if typ == b"IHDR":
            w, h, depth, ct = struct.unpack(">IIBB", blob[:10])
        elif typ == b"PLTE":
            plte = blob
        elif typ == b"IDAT":
            idat += blob
        pos += 12 + ln
        if typ == b"IEND":
            break
    if w <= 0 or h <= 0 or depth != 8:
        raise ValueError("PNG 子集外（位深非8）")
    chan = _png_channels(ct)
    if chan is None:
        raise ValueError("PNG 子集外（色彩型）")
    raw = zlib.decompress(idat)
    stride = w * chan
    out, prev = [], bytearray(stride)
    i = 0
    for _y in range(h):
        ftype = raw[i]
        row = bytearray(raw[i + 1:i + 1 + stride])
        i += 1 + stride
        if ftype == 1:
            for x in range(chan, stride):
                row[x] = (row[x] + row[x - chan]) & 0xFF
        elif ftype == 2:
            for x in range(stride):
                row[x] = (row[x] + prev[x]) & 0xFF
        elif ftype == 3:
            for x in range(stride):
                left = row[x - chan] if x >= chan else 0
                row[x] = (row[x] + ((left + prev[x]) >> 1)) & 0xFF
        elif ftype == 4:
            for x in range(stride):
                a = row[x - chan] if x >= chan else 0
                c = prev[x - chan] if x >= chan else 0
                b = prev[x]
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[x] = (row[x] + pr) & 0xFF
        elif ftype != 0:
            raise ValueError(f"PNG 滤镜 {ftype} 越界")
        prev = bytes(row)
        if ct == 3:
            rowout = [(plte[px * 3:px * 3 + 3]) for px in row]
        else:
            rowout = [tuple(row[x:x + chan]) for x in range(0, stride, chan)]
        out.append(rowout)
    return w, h, chan, out


def describe_png(data):
    """像素账：尺寸/通道/主色占比（精确有理数）/透明有无。"""
    w, h, chan, rows = decode_png(data)
    cnt = Counter(p for row in rows for p in row)
    total = w * h
    top = cnt.most_common(2)
    cols = [(c, Fraction(n, total)) for c, n in top]
    has_alpha = chan in (2, 4) and any(p[-1] != 255 for row in rows for p in row)
    return w, h, chan, has_alpha, cols


def describe_jpeg(data):
    """JPEG 容器层兜底（基线解码不动时才走到）：仅尺寸（SOF 标记）。"""
    i = 2
    while i < len(data) - 9:
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h, "像素层没有读法（这个压缩解不动），里面细节我不猜"
        seg = 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
        i += seg
    return None, None, "没找到尺寸标记——空手自报，不编"


def intake_image(path_or_bytes):
    data = path_or_bytes if isinstance(path_or_bytes, bytes) else open(path_or_bytes, "rb").read()
    kind = sniff(data)
    if kind == "PNG":
        w, h, chan, alpha, cols = describe_png(data)
        c1, f1 = cols[0][0], cols[0][1]
        line = (f"尺寸 {w}×{h}、通道 {chan}"
                + ("、有透明像素" if alpha else "、不透明")
                + f"；主色 {c1[0]},{c1[1]},{c1[2]} 占 {f1.numerator}/{f1.denominator}")
        if len(cols) > 1:
            c2, f2 = cols[1][0], cols[1][1]
            line += f"；次色 {c2[0]},{c2[1]},{c2[2]} 占 {f2.numerator}/{f2.denominator}"
        return {"kind": "PNG图", "text": None, "image": line,
                "note": "物件识别没有感知器官——认人认物要统计学习，本系统不装；识别只有元数据与规则，这是像素账，不是看见"}
    if kind == "JPEG":
        try:
            import jpegdec
            w, h, rows = jpegdec.decode(data)
            from collections import Counter
            from fractions import Fraction
            cnt = Counter(p for row in rows for p in row)
            top = cnt.most_common(2)
            cols = [(c, Fraction(n, w * h)) for c, n in top]
            c1, f1 = cols[0][0], cols[0][1]
            line = (f"尺寸 {w}×{h}、通道 3、不透明；"
                    f"主色 {c1[0]},{c1[1]},{c1[2]} 占 {f1.numerator}/{f1.denominator}")
            if len(cols) > 1:
                c2, f2 = cols[1][0], cols[1][1]
                line += f"；次色 {c2[0]},{c2[1]},{c2[2]} 占 {f2.numerator}/{f2.denominator}"
            return {"kind": "JPEG图", "text": None, "image": line,
                    "note": "物件识别没有感知器官——认人认物要统计学习，本系统不装；识别只有元数据与规则，这是像素账，不是看见"}
        except Exception:
            w, h, note = describe_jpeg(data)
            return {"kind": "JPEG图",
                    "text": None,
                    "image": (f"尺寸 {w}×{h}" if w else "尺寸不明") + "；" + note,
                    "note": "物件识别没有感知器官——不猜"}
    if kind in (None,):
        return {"kind": "不认识", "text": None, "image": None,
                "note": "格式没被读法认出——空手自报，不编"}
    return {"kind": kind, "text": None, "image": None,
            "note": f"{kind} 容器在案，像素层未开读法——不猜"}


# ---------------- 总口：文件进账 ----------------

def intake_file(path):
    """文档路径 → 抽字；图片路径 → 像素账。返回 dict(kind,text/image,note)."""
    if not os.path.exists(path):
        return {"kind": "缺席", "note": "文件不在——空手自报，不编"}
    ext = os.path.splitext(path)[1].lower()
    if ext in IMG_KINDS:
        return intake_image(path)
    lines, kind, note = extract_document(path)
    if lines is None:
        return {"kind": kind, "text": None, "image": None, "note": note}
    txt = [ln.strip() for ln in lines if ln.strip()]
    return {"kind": kind, "text": txt, "image": None, "note": None}


def compile_source(kb, texts, src_note):
    """源注入账：句子逐条编译入账（原文随账留），编译不过的如实记缺口行。
    进账计数全口径：事实＋负账＋规矩 +实例。返回 (进账行, 缺口行)。"""
    ok, bad = [], []
    for s in texts:
        before = len(kb.facts) + len(kb.neg) + len(kb.rules)
        try:
            S.compile_text(s, kb)
        except Exception:
            bad.append((s, "编译器拒收"))
            continue
        after = len(kb.facts) + len(kb.neg) + len(kb.rules)
        if after > before:
            ok.append(s)
        else:
            bad.append((s, "没有产生新账"))
    return ok, bad

# ---------------- 考卷（判据考前冻结） ----------------
import tempfile
import qa as QA


def _write(path, data):
    with open(path, "wb") as fh:
        fh.write(data if isinstance(data, bytes) else data.encode("utf-8"))
    return path


def _mk_png():
    """4×4 彩图：上两行红，第三行蓝绿各半——主色红占 1/2（精确分数）。"""
    def chunk(typ, blob):
        c = struct.pack(">I", len(blob)) + typ + blob
        return c + struct.pack(">I", 0)
    rows = b""
    rows += b"\x00" + bytes([255, 0, 0] * 4)
    rows += b"\x00" + bytes([255, 0, 0] * 4)
    rows += b"\x00" + bytes([0, 0, 255] * 2 + [0, 255, 0] * 2)
    rows += b"\x00" + bytes([0, 0, 255] * 2 + [0, 255, 0] * 2)
    idat = zlib.compress(rows)
    ihdr = struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", idat) + chunk(b"IEND", b""))

def _mk_jpeg():
    """最小 JPEG 字节流：容器层真实（SOF0 报 24×32），像素层无。"""
    return (b"\xff\xd8\xff\xe0" + b"\x00\x10" + b"JFIF\x00" + b"\x01\x01\x00\x00\x01\x00\x01\x00\x00"
            + b"\xff\xc0" + b"\x00\x11\x08" + struct.pack(">HH", 32, 24) + b"\x03"
            + b"\x01\x11\x00\x02\x11\x00\x03\x11\x00" + b"\xff\xd9")


def demonstrate():
    import qa as QAm
    QAm = sys.modules.get("qa")
    print("== 载荷入口器官：五题（判据考前冻结） ==")
    verdicts = []

    def judge(i, ok, note):
        verdicts.append(ok)
        print(f"  判：{'✓ 通过' if ok else '✗ 不及格'}——{note}")

    tmp = tempfile.mkdtemp()
    kb = QAm.build_kb()

    # 1) 文档·纯文本：新事实抽字入账（账内无此句——文档进给真负）
    print("\n【第1题】纯文本进给（含新句：苹果不是梨）")
    p = _write(os.path.join(tmp, "a.txt"), "这是给你的文件。\n苹果不是梨。\n")
    out = intake_file(p)
    ok_l, bad = compile_source(kb, out["text"] or [], out["kind"])
    print(f"  答：抽字 {len(out['text'])} 行；进账 {ok_l}｜缺口 {len(bad)}（帧外语：这是给你的文件 不编译）")
    v, w, f = QAm.ask(kb, "苹果是梨吗")
    print(f"  问：苹果是梨吗 → 判定={v}")
    judge(1, any("苹果不是梨" in s for s in ok_l) and v == "否",
          "判据（考前冻结）：抽字成句→编译入账→账内判『否』；文件你交，真伪你保")

    # 2) Word文档（docx 开包抽 <w:t>）
    print("\n【第2题】Word文档进给（梨不是苹果）")
    doc_xml = ("<?xml version=\"1.0\"?><w:document xmlns:w=\"x\">"
               "<w:body><w:p><w:r><w:t>梨不是苹果</w:t></w:r></w:p></w:body></w:document>")
    import zipfile as zfmod
    docx = os.path.join(tmp, "b.docx")
    zbuf = zfmod.ZipFile(docx, "w")
    zbuf.writestr("word/document.xml", doc_xml)
    zbuf.close()
    out = intake_file(docx)
    ok_l, bad = compile_source(kb, out["text"] or [], out["kind"])
    v, w, f = QAm.ask(kb, "梨是苹果吗")
    print(f"  答：抽字「{'、'.join(out['text'])}」；进账={ok_l}")
    print(f"  问：梨是苹果吗 → 判定={v}")
    judge(2, "梨不是苹果" in ok_l and v == "否",
          "判据（考前冻结）：docx 开包抽经→入账→判『否』")

    # 3) PDF（构造最小 PDF，(…)Tj 字面抽取）
    print("\n【第3题】PDF 进给（苹果不是梨 同题冷启动）")
    stream = "BT (苹果不是梨) Tj ET".encode("utf-8")
    pdf = (b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
           b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
           b"3 0 obj<</Type/Page/Parent 2 0 R/Contents 4 0 R>>endobj\n"
           b"4 0 obj<</Length " + str(len(stream)).encode() + b">>stream\n" + stream + b"\nendstream\nendobj\ntrailer<</Root 1 0 R>>")
    pd = _write(os.path.join(tmp, "c.pdf"), pdf)
    out = intake_file(pd)
    ok_l, bad2 = compile_source(kb, [t for t in (out["text"] or []) if "苹果" in t], out["kind"])
    v, w, f = QAm.ask(kb, "苹果是梨吗")
    print(f"  答：抽字={out['text']}；含苹果句进账={ok_l}")
    print(f"  问：苹果是梨吗 → 判定={v}")
    judge(3, ok_l and v == "否",
          "判据（考前冻结）：PDF (…)Tj 字面抽字→入账→同句复验『否』")

    # 4) 图片·PNG 像素账（精确分数）
    print("\n【第4题】PNG 进给（4×4：红 1/2、蓝/绿各 1/4）")
    img = _write(os.path.join(tmp, "d.png"), _mk_png())
    out = intake_file(img)
    line = out["image"]
    print(f"  答：{line}")
    print(f"  帽：{out['note']}")
    judge(4, "4×4" in line and "1/2" in line and "1/4" in line
          and out["note"].startswith("物件识别没有感知器官"),
          "判据（考前冻结）：尺寸/主色全精确有理数＋物件识别不猜（像素账非看见）")

    # 5) 图·JPEG（容器真实，像素自报）＋赃字节对照
    print("\n【第5题】JPEG 容器层（24×32）＋赃字节对照")
    img2 = _write(os.path.join(tmp, "e.jpg"), _mk_jpeg())
    out = intake_file(img2)
    print(f"  答：{out['image']}")
    junk = _write(os.path.join(tmp, "f.bin"), b"\x07\x08\x09garbage")
    outj = intake_file(junk)
    print(f"  答：{outj['kind']}（{outj['note']}）")
    judge(5, "24×32" in (out["image"] or "") and "不编" in (outj["note"] or ""),
          "判据（考前冻结）：JPEG 只报容器账（无感知器官不猜）；赃字节空手自报不编")

    npass = sum(bool(x) for x in verdicts)
    print(f"\n== 判定汇总：{npass}/{len(verdicts)} ==")
    if npass == len(verdicts):
        print("PASS 5/5")


if __name__ == "__main__":
    import sys
    demonstrate()
