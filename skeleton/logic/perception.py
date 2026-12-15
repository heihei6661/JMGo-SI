"""
perception.py —— 感知器官 v0（纯符号两腿，明示非统计学习）：

腿1 像素腿：JPEG 基线手解（jpegdec）／PNG 手解（intake.decode_png）——
    解出像素后给规则认读：肤色占比、亮暗、主色（全精确有理数或设计给定阈）。
腿2 像册腿（认人）：登记参照照→抽 16×16 整数亮度栅格→行/列两两排序
    作**感知封章**（纯整数符号，240 位）；进新照→同法抽封章→
    逐位比对＝精确分数（不带浮点、不带训练），阈值 7/10 设计给定。
    明示帽：相似不是证件；册空即空手；解不动如实记缺口。
灵册放盘：perception_book.json（人肉教的照片＝源注行，随册留源）。
"""
import os
import time
import json
from fractions import Fraction

import jpegdec
import intake

BOOK_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "perception_book.json")


def _book_path(book=None):
    """册路径：先显式参数，再环境变量（双模块实例也能同指一本），再默认。"""
    if book:
        return book
    return os.environ.get("PERCEPTION_BOOK") or BOOK_PATH
THRESH = Fraction(7, 10)     # 认读线（设计给定，明示）
LOW = Fraction(5, 10)        # 略像线（设计给定，明示）


def _decode_any(path_or_bytes):
    """像素腿总口：返回 (宽, 高, 行) 或抛 ValueError。"""
    data = path_or_bytes if isinstance(path_or_bytes, bytes) \
        else open(path_or_bytes, "rb").read()
    kind = intake.sniff(data)
    if kind == "PNG":
        w, h, chan, rows = intake.decode_png(data)
        return w, h, [(p[:3] for p in row) and tuple(tuple(p[:3]) for p in row)
                      for row in rows]
    if kind == "JPEG":
        return jpegdec.decode(data)
    raise ValueError("格式没认出（认读只有 PNG/JPEG 基线）")


def _luma16_from_rows(w, h, rows):
    """整数亮度栅格 16×16：亮度 = (r+2g+b)//4（设计给定，全整数）。"""
    g = [[0] * 16 for _ in range(16)]
    for gy in range(16):
        for gx in range(16):
            s, n = 0, 0
            for y in range(h * gy // 16, h * (gy + 1) // 16 or h * gy // 16 + 1):
                if y >= h:
                    continue
                for x in range(w * gx // 16, w * (gx + 1) // 16 or w * gx // 16 + 1):
                    if x >= w:
                        continue
                    r, gr, b = rows[y][x]
                    s += (r + 2 * gr + b) // 4
                    n += 1
            g[gy][gx] = s // n if n else 0
    return g


def _luma16(data):
    w, h, rows = _decode_any(data)
    return _luma16_from_rows(w, h, rows), w, h, rows


def _seal(g):
    """感知封章：行/列两两排序（120＋120 位），纯整数。"""
    rs = [sum(row) for row in g]
    cs = [sum(g[y][x] for y in range(16)) for x in range(16)]
    sig = []
    for (a, b) in ([(i, j) for i in range(16) for j in range(i + 1, 16)]):
        sig.append(1 if rs[a] >= rs[b] else 0)
    for (a, b) in ([(i, j) for i in range(16) for j in range(i + 1, 16)]):
        sig.append(1 if cs[a] >= cs[b] else 0)
    return tuple(sig)


def enroll(name, path, book=None):
    """登记：参照照入册（源注行：姓名/源文件/时间随账留下）。"""
    book = _book_path(book)
    data = open(path, "rb").read()
    g, w, h, _rows = _luma16(data)
    bk = json.load(open(book)) if os.path.exists(book) else {}
    bk[name] = {"seal": "".join(map(str, _seal(g))), "src": os.path.basename(path),
                "note": "像素腿认读源", "ts": int(time.time())}
    json.dump(bk, open(book, "w"), ensure_ascii=False, indent=1)
    return bk[name]


def compare(path, book=None):
    """认读：新照 vs 册内封章逐位比。返回 dict(best, frac, entries)。"""
    book = _book_path(book)
    if not os.path.exists(book):
        return {"best": None, "frac": None, "entries": 0}
    bk = json.load(open(book))
    if not bk:
        return {"best": None, "frac": None, "entries": 0}
    data = open(path, "rb").read()
    g, w, h, _rows = _luma16(data)
    mine = _seal(g)
    best, frac = None, Fraction(0)
    for nm, row in bk.items():
        theirs = row["seal"]
        hit = sum(1 for a, b in zip(mine, theirs) if int(a) == int(b))
        f = Fraction(hit, len(theirs))
        if f > frac:
            best, frac = nm, f
    return {"best": best, "frac": frac, "entries": len(bk)}


def rule_read(data):
    """规则腿认读：肤色占比/亮暗/主色（分数与设计阈给明）。"""
    w, h, rows = _decode_any(data)
    return rule_read_rows(w, h, rows)


def rule_read_rows(w, h, rows):
    """按已解码行算规则腿（避免重复解码）。"""
    import vision
    total = w * h
    skin = 0
    lum = 0
    for y in range(h):
        for x in range(w):
            r, g, b = rows[y][x]
            if vision._is_skin(r, g, b):
                skin += 1
            lum += (r + 2 * g + b) // 4
    mean = Fraction(lum, total)
    bright = "亮" if mean > 40 else ("暗" if mean < 15 else "中")
    return {"skin": Fraction(skin, total), "mean": mean, "light": bright}


# 肤色连通块形状分账（设计给定，明示）——只分「紧凑 vs 扁长」，不喊「脸」：
COMPACT_ASPECT = (Fraction(3, 5), Fraction(5, 3))   # 紧凑块：宽高比 0.6~1.67
FLAT_ASPECT = Fraction(3, 1)                        # 扁长带：宽高比 ≥3（或 ≤1/3）
NOISE_SIZE = Fraction(1, 1000)                      # 小于全图 0.1% 当噪点，不报


def skin_blocks_from_rows(w, h, rows):
    """肤色连通块（按行游程 + 并查集，4 连通，纯整数）。
    每块：N 像素数、x0/x1/y0/y1、宽 w、高 h、宽高比 aspect、密实度 fill、重心行 cy。"""
    import vision
    runs = []
    for y in range(h):
        x = 0
        while x < w:
            if vision._is_skin(*rows[y][x]):
                x0 = x
                while x < w and vision._is_skin(*rows[y][x]):
                    x += 1
                runs.append((y, x0, x - 1))
            else:
                x += 1
    n = len(runs)
    if n == 0:
        return []
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri

    by_row = {}
    for i, (y, _x0, _x1) in enumerate(runs):
        by_row.setdefault(y, []).append(i)
    for y in sorted(by_row):
        prev = by_row.get(y - 1)
        if not prev:
            continue
        for i in by_row[y]:
            a0, a1 = runs[i][1], runs[i][2]
            for j in prev:
                b0, b1 = runs[j][1], runs[j][2]
                if a0 <= b1 and b0 <= a1:
                    union(i, j)
    from collections import defaultdict
    groups = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(i)
    blocks = []
    for idxs in groups.values():
        N = 0
        x0 = min(runs[i][1] for i in idxs)
        x1 = max(runs[i][2] for i in idxs)
        y0 = min(runs[i][0] for i in idxs)
        y1 = max(runs[i][0] for i in idxs)
        for i in idxs:
            N += runs[i][2] - runs[i][1] + 1
        wb, hb = x1 - x0 + 1, y1 - y0 + 1
        blocks.append({"N": N, "x0": x0, "x1": x1, "y0": y0, "y1": y1,
                       "w": wb, "h": hb, "aspect": Fraction(wb, hb),
                       "fill": Fraction(N, wb * hb),
                       "cy": Fraction(y0 + y1, 2)})
    return blocks


def skin_shape_report(w, h, rows):
    """形状分账：紧凑块（接近方形，更像人像区）与扁长带（像地板家具）。
    明示：这是形状规则账，不是看见脸。"""
    blocks = skin_blocks_from_rows(w, h, rows)
    total = w * h
    compact, flat = [], []
    for b in blocks:
        if Fraction(b["N"], total) < NOISE_SIZE:
            continue
        if COMPACT_ASPECT[0] <= b["aspect"] <= COMPACT_ASPECT[1]:
            compact.append(b)
        elif b["aspect"] >= FLAT_ASPECT or b["aspect"] <= Fraction(1, FLAT_ASPECT.numerator):
            flat.append(b)
    return {"n": len(blocks), "compact": compact, "flat": flat}


def compare_rows(rows, book=None):
    """认读（按已解码行）：封章逐位比。返回 dict(best, frac, entries)。"""
    book = _book_path(book)
    if not os.path.exists(book):
        return {"best": None, "frac": None, "entries": 0}
    bk = json.load(open(book))
    if not bk:
        return {"best": None, "frac": None, "entries": 0}
    w, h = len(rows[0]), len(rows)
    g = _luma16_from_rows(w, h, rows)
    mine = _seal(g)
    best, frac = None, Fraction(0)
    for nm, row in bk.items():
        theirs = row["seal"]
        hit = sum(1 for a, b in zip(mine, theirs) if int(a) == int(b))
        f = Fraction(hit, len(theirs))
        if f > frac:
            best, frac = nm, f
    return {"best": best, "frac": frac, "entries": len(bk)}


def spoken(path, book=None):
    """会话口径：像素腿＋连通块＋像册腿，一次解码，帽外说得清明示。"""
    book = _book_path(book)
    data = open(path, "rb").read()
    tidbits = []
    try:
        w, h, rows = _decode_any(data)
    except Exception as e:
        return (f"（感知帽：像素与封章的比对不是统计学习，也不是真看见——"
                f"认读结果只能到『像』字）像素腿读不动（{type(e).__name__}）——如实不编")
    try:
        rl = rule_read_rows(w, h, rows)
        sk = rl["skin"]
        tidbits.append(f"像素腿出来：{rl['light']}（平均亮度 {rl['mean'].numerator}"
                       f"/{rl['mean'].denominator}）；肤色调 {sk.numerator}"
                       f"/{sk.denominator} 像素")
    except Exception as e:
        tidbits.append(f"像素腿读不动（{type(e).__name__}）——如实不编")
    try:
        r = skin_shape_report(w, h, rows)
        if r["compact"]:
            b = max(r["compact"], key=lambda x: x["N"])
            tidbits.append(f"肤色连通块 {r['n']} 块；紧凑块 {len(r['compact'])} 个，"
                           f"最大宽高比 {b['aspect'].numerator}/{b['aspect'].denominator}、"
                           f"第 {b['y0']}–{b['y1']} 行（形状规则挑的，不是看见脸）"
                           + (f"，另 {len(r['flat'])} 条扁长带像地板家具不算人像" if r["flat"] else ""))
        else:
            tidbits.append(f"肤色连通块 {r['n']} 块，没有紧凑块——不猜人像在哪"
                           + (f"，但 {len(r['flat'])} 条扁长带像地板家具" if r["flat"] else ""))
    except Exception:
        pass
    cmp = compare_rows(rows, book)
    if cmp["entries"] == 0:
        tidbits.append("像册还空着，它不编认得出谁——登记参照照后我再对")
    else:
        f = cmp["frac"]
        nm = cmp["best"]
        if f >= THRESH:
            tidbits.append(f"像「{nm}」（相似 {f.numerator}/{f.denominator}）"
                           f"——相似不是证件，定人还需你亲口认下")
        elif f >= LOW:
            tidbits.append(f"略像「{nm}」（相似 {f.numerator}/{f.denominator}）——不够认读线，不算认出")
        else:
            tidbits.append("册内无近亲——不编")
    hat = "感知帽：像素与封章的比对不是统计学习，也不是真看见——认读结果只能到『像』字"
    return f"（{hat}）" + "；".join(tidbits)


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        print(spoken(sys.argv[1]))


# ---------------- 考卷（判据考前冻结） ----------------
def demonstrate():
    import tempfile
    import verbalizer as VB
    import jpegenc
    print("== 感知器官：六题（判据考前冻结） ==")
    verdicts = []

    def judge(i, ok, note):
        verdicts.append(ok)
        print(f"  判：{'✓ 通过' if ok else '✗ 不及格'}——{note}")

    tmp = tempfile.mkdtemp()
    book = os.path.join(tmp, "册.json")

    def mkjpg(w, h, fn):
        rows = []
        for y in range(h):
            row = []
            for x in range(w):
                row.append(fn(x, y))
            rows.append(tuple(row))
        p = os.path.join(tmp, f"自制{len(verdicts)}.jpg")
        open(p, "wb").write(jpegenc.encode(w, h, rows, qscale=2))
        return p

    # 1) 像素腿·解码回环（考卷自编码器→真 JPEG→解码逐像素对账）
    print("\n【第1题】像素腿：JPEG 手解回环（简单图 16×16）")
    rows_a = [tuple((150, 100, 60) if ((x in range(6, 12)) and (4 <= y < 10)) else (30, 40, 50) for x in range(16)) for y in range(16)]
    p1 = mkjpg(16, 16, lambda x, y: rows_a[y][x])
    sa = _seal(_luma16(open(p1, "rb").read())[0])
    print("  源像素手造，经真 JPEG 往返——解码器验证（判据：逐像素同院 ±4）")
    from fractions import Fraction
    import jpegdec
    w, h, got = jpegdec.decode(open(p1, "rb").read())
    maxerr = max(abs(got[y][x][(c)] - rows_a[y][x][c]) for y in range(h) for x in range(w) for c in range(3))
    ok1 = maxerr <= 4
    print(f"  判据值（最大偏差）= {maxerr}")
    judge(1, ok1, "判据（考前冻结）：基线 JPEG 解码逐像素最大 ×3 通道差 ≤4")

    # 2) 像册腿：登记→同图认读（相似 1/1）
    print("\n【第2题】像册腿：登记「小张」→同图认读")
    enroll("小张", p1, book)
    cmp2 = compare(p1, book)
    s2 = spoken(p1, book)
    print("  答：", s2)
    judge(2, cmp2["best"] == "小张" and cmp2["frac"] == 1 and "相似 1/1" in s2
          and not VB.talk_leaks(s2),
          "判据（考前冻结）：同图对章逐位全中＝相似 1/1；相似不背书")

    # 3) 像册腿：异图不认（远低于线）
    print("\n【第3题】像册腿：异图对照（构造差异大的图形）")
    rows_b = [tuple((12*x if x < 10 else 240-x*3, 30, 200) for x in range(16)) for y in range(16)]
    p3 = mkjpg(16, 16, lambda x, y: rows_b[y][x])
    cmp3 = compare(p3, book)
    s3 = spoken(p3, book)
    print("  答：", s3)
    judge(3, cmp3["frac"] < THRESH and "不够认读线" in s3,
          "判据（考前冻结）：异图对章低于认读线 7/10——不算认出")

    # 4) 空册对照（换一本新册）
    print("\n【第4题】空册对照：不编")
    book2 = os.path.join(tmp, "空册.json")
    s4 = spoken(p3, book2)
    print("  答：", s4)
    judge(4, "像册还空着" in s4 and not VB.talk_leaks(s4),
          "判据（考前冻结）：册空即空手自报，不装认得谁")

    # 5) 会话路：登记→认读 两答过口径闸（独立会话册，不混前题、不碰真像册）
    print("\n【第5题】会话路＋口径闸（登记/认读两连）")
    book5 = os.path.join(tmp, "会话册.json")
    os.environ["PERCEPTION_BOOK"] = book5  # 双模块实例同指临时册（防漏真册）
    import fallback as F
    v_a, c_a, line_a = F.reply(f"登记 {p1} 名=小王")
    v_b, c_b, line_b = F.reply(f"看看 {p1} 像谁")
    print("  登记答：", line_a[:72])
    print("  认读答：", line_b[:72])
    judge(5, v_a == "真" and "小王" in line_a
          and "小王" in line_b and not VB.talk_leaks(line_a) and not VB.talk_leaks(line_b),
          "判据（考前冻结）：临时册登记→照片按相似报到，两管全程过闸")

    # 6) 肤色连通块：地板带 vs 紧凑块（纯符号规则腿，形状分账）
    print("\n【第6题】肤色连通块：底部全宽地板带被形状规则排除，上部紧凑块留下")
    rows_f = [tuple((200, 130, 90) if ((4 <= y < 12 and 12 <= x < 20) or (20 <= y < 22))
                    else (30, 40, 50) for x in range(32)) for y in range(24)]
    p6 = mkjpg(32, 24, lambda x, y: rows_f[y][x])
    import jpegdec as JD
    w6, h6, got6 = JD.decode(open(p6, "rb").read())
    rep6 = skin_shape_report(w6, h6, got6)
    print(f"  连通块 {rep6['n']} 块；紧凑块 {len(rep6['compact'])}；扁长带 {len(rep6['flat'])}")
    for b in rep6["compact"]:
        print(f"  紧凑块：宽高比 {b['aspect'].numerator}/{b['aspect'].denominator}、"
              f"第 {b['y0']}–{b['y1']} 行")
    s6 = spoken(p6, book)
    print("  答：", s6)
    judge(6, len(rep6["compact"]) == 1 and len(rep6["flat"]) == 1
          and "紧凑块" in s6 and not VB.talk_leaks(s6),
          "判据（考前冻结）：上部紧凑块入选、底部全宽地板带判成扁长带＝紧凑 1、扁长 1")

    npass = sum(bool(x) for x in verdicts)
    print(f"\n== 判定汇总：{npass}/{len(verdicts)} ==")
    if npass == len(verdicts):
        print("PASS 6/6")


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        print(spoken(sys.argv[1]))
    else:
        demonstrate()
