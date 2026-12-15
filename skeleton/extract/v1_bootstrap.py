"""
v1_bootstrap.py —— 没有人工标签，用文档自己的结构当标签

监督信号从哪来：
  1 表格：表头 = 属性名，单元格 = 值，第一列 = 实体
  2 从表头里自动发现属性后缀（哪个词反复出现在表头末尾）
  3 用学到的属性后缀去散文里抽（属性 + 百分比区间）
  4 与表格事实核对：完全一致 / 同类但值不同（新说法，待验证）

全程没有人工标注。
"""
import os
import re
import zipfile
from collections import Counter

def demo_docx():
    """自带的示例运营文档（表格 + 散文），写进临时目录：不读桌面、不依赖任何外部文件。"""
    import atexit
    import shutil
    import tempfile

    def cell(t):
        return f"<w:tc><w:p><w:r><w:t>{t}</w:t></w:r></w:p></w:tc>"

    def row(cells):
        return "<w:tr>" + "".join(cell(c) for c in cells) + "</w:tr>"

    def para(t):
        return f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>"

    table = ("<w:tbl>"
             + row(["平台", "服装整体退货率", "女装退货率", "核心退货原因"])
             + row(["平台甲", "15%-20%", "25%-40%", "尺码不符"])
             + row(["平台乙", "25%-30%", "30%-45%", "描述不符"])
             + row(["平台丙", "40%-50%", "60%-80%", "直播滤镜"])
             + "</w:tbl>")
    prose = "".join(para(x) for x in [
        "示例商城运营版说明",
        "服装电商退货率 30%-40%，直播电商高达 60%-80%。",
        "用户下单立享 5%-10% 折扣。",
    ])
    xml = ('<?xml version="1.0" encoding="UTF-8"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f"<w:body>{table}{prose}</w:body></w:document>")

    d = tempfile.mkdtemp(prefix="demo_docx_")
    atexit.register(lambda: shutil.rmtree(d, ignore_errors=True))
    path = os.path.join(d, "示例商城运营版.docx")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/'
                   'package/2006/content-types"/>')
    return path


DOCX = demo_docx()


def read_docx(path):
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", "ignore")
    return xml


def cell_texts(row):
    return ["".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", c)).strip()
            for c in re.findall(r"<w:tc>.*?</w:tc>", row, re.S)]


def tables_from(xml):
    out = []
    for t in re.findall(r"<w:tbl>.*?</w:tbl>", xml, re.S):
        rows = [cell_texts(r) for r in re.findall(r"<w:tr[ >].*?</w:tr>", t, re.S)]
        if len(rows) >= 2:
            out.append(rows)
    return out


def table_facts(tables):
    facts = []
    for ti, rows in enumerate(tables):
        header = rows[0]
        if len(header) < 2:
            continue
        entity_col = header[0]
        for r in rows[1:]:
            if len(r) < 2:
                continue
            entity = r[0]
            for j in range(1, min(len(header), len(r))):
                attr, val = header[j], r[j]
                if attr and val:
                    facts.append(dict(table=ti, entity=entity, entity_col=entity_col,
                                      attr=attr, value=val))
    return facts


def learn_attribute_suffix(facts):
    """表头里反复出现的结尾词，就是属性类"""
    attrs = [f["attr"] for f in facts]
    cnt = Counter()
    for a in attrs:
        for L in (2, 3, 4):
            if len(a) >= L:
                cnt[a[-L:]] += 1
    # 取出现次数 >= 2 的最长后缀
    cands = [(s, c) for s, c in cnt.items() if c >= 2]
    cands.sort(key=lambda x: (-x[1], -len(x[0])))
    return cands[0][0] if cands else None


def prose_from(xml):
    txt = re.sub(r"<w:tbl>.*?</w:tbl>", "", xml, flags=re.S)
    txt = txt.replace("</w:p>", "\n")
    return re.sub(r"<[^>]+>", "", txt)


RANGE = r"(\d+(?:\.\d+)?%\s*[-~到至]\s*\d+(?:\.\d+)?%)"


def prose_facts(text, suffix):
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        # 属性词 + 可选连接词 + 百分比区间
        pat = re.compile(r"([\u4e00-\u9fff]{0,8}" + re.escape(suffix) + r"|[\u4e00-\u9fff]{2,8})"
                         r"\s*(?:高达|达到|约为|为|是)?\s*" + RANGE)
        for m in pat.finditer(line):
            attr = re.sub(r"(高达|达到|约为|为|是)$", "", m.group(1))
            if suffix not in attr and not re.fullmatch(r"[\u4e00-\u9fff]{2,8}", attr):
                continue
            conf = "high" if suffix in attr else "low"
            out.append(dict(line=i, attr=attr, value=m.group(2), conf=conf))
    # 去重
    seen, uniq = set(), []
    for f in out:
        k = (f["attr"], f["value"])
        if k not in seen:
            seen.add(k); uniq.append(f)
    return uniq


if __name__ == "__main__":
    xml = read_docx(DOCX)
    tables = tables_from(xml)
    facts = table_facts(tables)
    suffix = learn_attribute_suffix(facts)

    print("=" * 80)
    print("1) 从表格自动抽事实（表头=属性，第一列=实体）")
    print(f"   表格 {len(tables)} 个，抽到 {len(facts)} 条事实，"
          f"实体列 = {facts[0]['entity_col'] if facts else '-'}")
    for f in facts[:8]:
        print(f"     {f['entity']:<10} {f['attr']:<12} {f['value']}")

    print("\n" + "=" * 80)
    print("2) 从表头自动发现属性后缀")
    attrs = Counter(f["attr"] for f in facts)
    print(f"   表头：{list(attrs)}")
    print(f"   学到的属性后缀：{suffix}（在表头里出现 {sum(1 for f in facts if suffix in f['attr'])} 次）")

    print("\n" + "=" * 80)
    print("3) 用学到的属性去散文里抽")
    prose = prose_from(xml)
    pf = prose_facts(prose, suffix)
    print(f"   散文里抽到 {len(pf)} 条候选：")
    for f in pf:
        print(f"     行{f['line']:<4} {f['attr']:<16} {f['value']:<10} 置信 {f['conf']}")

    print("\n" + "=" * 80)
    print("4) 与表格核对")
    table_vals = {(f["attr"], f["value"]) for f in facts}
    same_attr = {f["attr"] for f in facts}
    for f in pf:
        exact = (f["attr"], f["value"]) in table_vals
        if exact:
            status = "与表格完全一致"
        elif f["conf"] == "high":
            status = "同类属性、值不同 -> 新说法，待验证"
        else:
            status = "属性不含学到的后缀 -> 低置信，进确认队列（可能是省略或误抽）"
        print(f"   {f['attr']:<16}{f['value']:<12}{status}")

    print("\n" + "=" * 80)
    print("这一步说明了什么：")
    print("  没有人工标签。监督信号来自表格结构：表头是属性，单元格是值。")
    print("  系统自己发现了属性后缀'" + str(suffix) + "'，再用它去散文里找同类事实。")
    print("  散文里的值如果和表格不同，不硬合并，而是标成'新说法，待验证'。")
