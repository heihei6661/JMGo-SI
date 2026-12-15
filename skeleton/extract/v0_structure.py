"""
v0_structure.py —— 结构优先的抽取层（无模型、无训练）

原则：先吃文档的结构，再吃句子。
  环境变量        KEY=value
  命令行参数      --port 8180
  Docker 端口     -p 127.0.0.1:3306:3306
  URL             http(s)://...
  版本            1.0.0 / mysql:8
  标题            作为上下文，不直接产出事实

产出：候选事实 (来源, 键, 值, 行号, 规则)
敏感字段（PASSWORD/SECRET/TOKEN/KEY）自动跳过，只计数不输出。
URL 里的账号密码做脱敏。
"""
import os
import re
import zipfile

ENV = re.compile(r"(?:^|\s)([A-Z][A-Z0-9_]{2,})=([^\s\\]+)")
PORT_FLAG = re.compile(r"--port\s+(\d{2,5})")
DOCKER_PORT = re.compile(r"-p\s+(?:[\d.]+:)?(\d{2,5}):(\d{2,5})")
URL = re.compile(r"https?://[^\s)\"'`]+")
VERSION = re.compile(r"\bv(\d+\.\d+(?:\.\d+)?)\b")
IMAGE = re.compile(r"\b([a-z0-9][a-z0-9._/-]*):(\d+(?:\.\d+)?)\b")
SENSITIVE = re.compile(r"PASSWORD|SECRET|TOKEN|API_KEY|PRIVATE|ACCESS_KEY")
RATE = re.compile(r"([\u4e00-\u9fff]{2,8})\s*(\d+(?:\.\d+)?%?\s*[-~到至]\s*\d+(?:\.\d+)?%)")
ATTR = ("退货率", "转化率", "客单价", "毛利率", "折扣", "占比", "价格")
KNOWN_CONFIG = {"PORT", "DATABASE_URL", "MYSQL_DATABASE", "LOCAL_LLM_URL",
                "HOST", "DB_NAME", "MODEL_PATH"}


def read(p):
    if p.endswith(".md") or p.endswith(".txt"):
        return open(p, encoding="utf-8", errors="ignore").read()
    with zipfile.ZipFile(p) as z:
        xml = z.read("word/document.xml").decode("utf-8", "ignore")
    return re.sub(r"<[^>]+>", "", xml.replace("</w:p>", "\n"))


def redact_url(u):
    return re.sub(r"(//[^:/@\s]+:)[^@/\s]+@", r"\1***@", u)


def extract(path, source):
    text = read(path)
    facts, skipped, seen = [], 0, set()

    def add(key, value, lineno, rule):
        nonlocal skipped
        if SENSITIVE.search(key):
            skipped += 1
            return
        value = redact_url(str(value).strip())
        k = (key.lower(), value)
        if k in seen:
            return
        seen.add(k)
        if rule == "rate":
            conf = "medium" if any(a in key for a in ATTR) else "low"
        elif rule == "env":
            conf = "high" if key in KNOWN_CONFIG else "low"
        else:
            conf = "high"
        facts.append(dict(source=source, key=key, value=value,
                          line=lineno, rule=rule, conf=conf))

    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not s:
            continue
        for m in ENV.finditer(s):
            add(m.group(1), m.group(2), i, "env")
        for m in RATE.finditer(s):
            add(m.group(1), m.group(2), i, "rate")
        for m in PORT_FLAG.finditer(s):
            add("port", m.group(1), i, "flag")
        for m in DOCKER_PORT.finditer(s):
            add("host_port", m.group(1), i, "docker")
            add("container_port", m.group(2), i, "docker")
        for m in URL.finditer(s):
            add("url", m.group(0), i, "url")
        for m in VERSION.finditer(s):
            add("doc_version", m.group(1), i, "version")
        if "docker run" in s or "image" in s.lower():
            for m in IMAGE.finditer(s):
                name, tag = m.group(1), m.group(2)
                if "/" in name or name in ("mysql", "redis", "postgres", "nginx"):
                    add(f"image:{name}", tag, i, "image")
    return facts, len(text), skipped


if __name__ == "__main__":
    DOCS = [
        ("后端数据库部署教程.md", os.path.expanduser("~/Desktop/后端数据库部署教程.md")),
        ("产品介绍.md", os.path.expanduser("~/Desktop/产品介绍.md")),
        ("示例商城运营版.docx", __import__("v1_bootstrap").demo_docx()),
    ]

    all_facts = []
    print("=" * 84)
    print(f"{'来源':<24}{'键':<22}{'值':<28}{'行':>5}  {'规则':<8}{'置信'}")
    print("=" * 84)
    total_skip = 0
    for name, path in DOCS:
        if not os.path.exists(path):
            continue
        facts, n, skip = extract(path, name)
        total_skip += skip
        all_facts += facts
        for f in facts:
            v = f["value"]
            if len(v) > 28:
                v = v[:28] + "…"
            print(f"{name[:22]:<24}{f['key'][:20]:<22}{v:<28}{f['line']:>5}  {f['rule']:<8}{f['conf']}")
        print(f"  -> {name}: {len(facts)} 条事实，{n} 字，跳过敏感字段 {skip} 个")

    print("\n" + "=" * 84)
    print(f"合计抽取 {len(all_facts)} 条事实，跳过敏感字段 {total_skip} 个")

    print("\n按类型统计：")
    from collections import Counter
    c = Counter(f["rule"] for f in all_facts)
    for k, v in c.most_common():
        print(f"  {k:<10}{v}")
    print("\n按置信度分流：")
    for conf in ["high", "medium", "low"]:
        xs = [f for f in all_facts if f["conf"] == conf]
        print(f"  {conf:<8}{len(xs):>3} 条", end="")
        if conf == "high":
            print("  -> 直接进事态")
        elif conf == "medium":
            print("  -> 进事态，但标注来源与置信")
        else:
            print("  -> 进确认队列（问人或放弃）")

    print("\n" + "=" * 84)
    print("这一步做到了什么：")
    print("  不靠模型，从真实文档里抽出了环境变量、端口、URL、版本、镜像标签。")
    print("  每条事实带来源和行号；敏感字段跳过；URL 账号密码脱敏。")
    print("  还差的：普通句子里的事实（例如'退货率 30%-40%'）需要句式规则或人工确认。")
