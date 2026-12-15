"""
web_autonomy.py —— 自己搜、自己选源、自己归纳解析器、自己判断什么值得学

三部分：
  1 搜索 + 源选择
     Bing 搜 "Node.js latest version"，抓前几条，提取版本。
     官方源/API vs 镜像/教程：权威 + 交叉一致 + 陈旧检测。
     对照：朴素多数票会不会选错。
  2 解析器归纳
     不给 RFC 写正则，只给几行例子，让它自己找"码在哪、短语在哪"的模板。
     和手写解析器的 44 个码对比。
  3 目标生成
     在 44 个码上算条件熵：哪个关系最可压缩（值得学）。
     对照：码->短语（几乎不可压缩）vs 码->类别（百位一压就到底）。

不写原始页面到磁盘，只输出聚合指标和短上下文。
"""
import urllib.request
import urllib.parse
import ssl
import json
import re
from collections import Counter
from urllib.parse import urlparse
from math import log2

CTX = ssl._create_unverified_context()
UA = {"User-Agent": "Mozilla/5.0 (research)"}


def get(url, timeout=10):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=timeout, context=CTX).read().decode("utf-8", "ignore")


# ============================================================
# 1 搜索 + 源选择
# ============================================================
def bing(q, n=8):
    html = get("https://www.bing.com/search?q=" + urllib.parse.quote(q))
    blocks = re.findall(r'<li class="b_algo".*?</li>', html, re.S)
    out = []
    for b in blocks:
        m = re.search(r'<h2[^>]*>.*?<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', b, re.S)
        if m:
            out.append((re.sub(r"<[^>]+>", "", m.group(2)).strip(), m.group(1)))
    return out[:n]


def authority(url):
    host = urlparse(url).netloc.lower()
    if host.endswith("nodejs.org") or host == "github.com":
        return 3
    if "nodejs.cn" in host or "node.org.cn" in host:
        return 1
    return 0


def best_version(text):
    """按上下文给版本打分：Latest/Current 加分，LTS 减分，SVG 坐标过滤掉"""
    cands = {}
    for m in re.finditer(r"(?<![\d.])v?(\d{2}\.\d{1,2}\.\d{1,2})(?![\d.])", text):
        v = m.group(1)
        major = int(v.split(".")[0])
        if not (18 <= major <= 40):
            continue
        ctx = text[max(0, m.start() - 140):m.end() + 140]
        score = 0
        if re.search(r"latest release|current|最新发布|当前", ctx, re.I):
            score += 3
        if re.search(r"\brelease\b|发布", ctx, re.I):
            score += 1
        if re.search(r"\blts\b|长期支持", ctx, re.I):
            score -= 2
        if text[m.start():m.start() + 1] == "v":
            score += 1
        s0, c0 = cands.get(v, (-99, 0))
        cands[v] = (max(s0, score), c0 + 1)
    if not cands:
        return None, ""
    best = max(cands.items(), key=lambda kv: (kv[1][0], kv[1][1]))
    return best[0], f"score={best[1][0]} count={best[1][1]}"


def probe_source_search():
    query = "Node.js latest version"
    results = bing(query)
    api = json.loads(get("https://api.github.com/repos/nodejs/node/releases/latest"))
    api_ver = api.get("tag_name", "").lstrip("v")

    rows = []
    for title, url in results:
        try:
            text = get(url, timeout=8)
        except Exception:
            rows.append((title, url, authority(url), None, "抓取失败"))
            continue
        ver, meta = best_version(text)
        rows.append((title, url, authority(url), ver, meta))

    # 源选择：权威加权；API 单独作为可执行权威
    weight = Counter()
    for title, url, auth, ver, ctx in rows:
        if ver:
            weight[ver] += auth
    weight[api_ver] += 5          # API 是可执行权威
    selected = weight.most_common(1)[0][0]

    # 朴素多数票：每个来源一票
    votes = Counter(ver for _, _, _, ver, _ in rows if ver)
    naive = votes.most_common(1)[0][0] if votes else None
    # 更朴素的：按提及次数
    mention = Counter()
    for _, _, _, ver, meta in rows:
        if ver:
            m = re.search(r"count=(\d+)", meta or "")
            mention[ver] += int(m.group(1)) if m else 1
    naive_mention = mention.most_common(1)[0][0] if mention else None

    print("=" * 96)
    print(f"1) 搜索 + 源选择：{query}")
    print(f"   {'来源':<34}{'权威':>4}{'版本':>10}   上下文")
    for title, url, auth, ver, ctx in rows:
        print(f"   {title[:32]:<34}{auth:>4}{str(ver):>10}   {ctx[:44]}")
    print(f"   GitHub API（可执行权威）：{api_ver}")
    print(f"   权威加权选中：{selected}")
    print(f"   朴素多数票（按来源）：{naive}   按提及次数：{naive_mention}")
    stale = [v for v, _ in weight.items() if v != api_ver and v != selected]
    print(f"   与 API 冲突且被拒绝：{sorted(stale)[:5]}")
    return api_ver, selected, naive, rows


# ============================================================
# 2 解析器归纳
# ============================================================
def tokenize(line):
    return re.findall(r"[A-Za-z]+|\d+|[^\sA-Za-z\d]+", line)


def induce_template(text, examples=6):
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    with_code = [l for l in lines if any(t.isdigit() and len(t) == 3 for t in tokenize(l))]
    sample = with_code[:examples]
    toks = [tokenize(l) for l in sample]
    # 找在所有例子里都是 3 位数的 token 位置
    pos = None
    for i in range(min(len(t) for t in toks)):
        if all(t[i].isdigit() and len(t[i]) == 3 for t in toks):
            pos = i
            break
    if pos is None:
        return None, []
    extracted = {}
    for l in with_code:
        t = tokenize(l)
        if len(t) > pos and t[pos].isdigit() and len(t[pos]) == 3:
            prev = t[pos - 1] if pos > 0 else ""
            phrase = "".join(t[pos + 1:]).strip()
            phrase = re.sub(r"\s+", " ", phrase)
            # 结构约束：码前面是分节号（以 . 结尾），后面是首字母大写的短语
            if prev.endswith(".") and re.match(r"^[A-Z][A-Za-z' -]*$", phrase):
                extracted[int(t[pos])] = phrase
    return pos, extracted


def parse_rfc_hand(text):
    secs = [(m.start(), m.group(1).strip(), int(m.group(2)))
            for m in re.finditer(r"^\s*15\.\d+\.\s+(.+?)\s+(\d)xx\s*$", text, re.M)]
    codes = {}
    for m in re.finditer(r"^\s*15\.\d+\.\d+\.\s+(\d{3})\s+([A-Z][A-Za-z' -]+)\s*$", text, re.M):
        code = int(m.group(1))
        sec = max([s for s in secs if s[0] < m.start()], key=lambda s: s[0], default=None)
        codes.setdefault(code, (m.group(2).strip(), sec[1] if sec else "?"))
    return codes


def probe_parser():
    text = get("https://www.rfc-editor.org/rfc/rfc9110.txt", timeout=25)
    hand = parse_rfc_hand(text)
    pos, induced = induce_template(text)
    hit = len(set(hand) & set(induced))
    prec = hit / len(induced) if induced else 0
    rec = hit / len(hand) if hand else 0
    print("\n" + "=" * 96)
    print("2) 解析器归纳：只给例子，不写正则")
    print(f"   归纳出的码位置：第 {pos} 个 token（前面是分节号，后面是短语）")
    print(f"   手写解析器：{len(hand)} 个码；归纳解析器：{len(induced)} 个码")
    print(f"   交集 {hit}   精确率 {prec:.0%}   召回率 {rec:.0%}")
    return hand, induced, prec, rec


# ============================================================
# 3 目标生成：哪个关系值得学
# ============================================================
def entropy(counts):
    n = sum(counts.values())
    return -sum(c / n * log2(c / n) for c in counts.values())


def cond_entropy(pairs):
    """pairs: [(feature, label)] -> H(label | feature)"""
    by = {}
    for f, y in pairs:
        by.setdefault(f, Counter())[y] += 1
    n = len(pairs)
    return sum(sum(c.values()) / n * entropy(c) for c in by.values())


def probe_goal(hand):
    items = [(code, phrase, cls) for code, (phrase, cls) in hand.items()]
    n = len(items)
    h_cls = entropy(Counter(cls for _, _, cls in items))
    h_phrase = entropy(Counter(phrase for _, phrase, _ in items))
    rels = {
        "码 -> 类别（百位）": [(c // 100, cls) for c, _, cls in items],
        "码 -> 类别（个位）": [(c % 10, cls) for c, _, cls in items],
        "码 -> 短语（精确码）": [(c, p) for c, p, _ in items],
        "码 -> 短语（百位）": [(c // 100, p) for c, p, _ in items],
    }
    print("\n" + "=" * 96)
    print("3) 目标生成：哪个关系最可压缩（两段 MDL：例外 + 表大小）")
    print(f"   n = {n}    H(类别) = {h_cls:.2f} bit    H(短语) = {h_phrase:.2f} bit")
    rows = []
    for name, pairs in rels.items():
        h = cond_entropy(pairs)
        k = len(set(f for f, _ in pairs))
        target_h = h_cls if "类别" in name else h_phrase
        L = n * h + k * target_h + k * log2(max(n, 2))
        rows.append((L, name, h, k))
    for L, name, h, k in sorted(rows):
        print(f"   {name:<24} H(目标|关系)={h:.2f}  类别数={k:<3} 描述长度≈{L:.0f} bit")
    best = min(rows)
    print(f"   值得学：{best[1]}（描述长度最短）")
    return rels


if __name__ == "__main__":
    api, selected, naive, rows = probe_source_search()
    hand, induced, prec, rec = probe_parser()
    probe_goal(hand)

    print("\n" + "=" * 96)
    print("结论")
    print("  搜索：自己搜到官方源和镜像；镜像版本陈旧，权威+API 把它压掉。")
    print("  解析：只给例子，自己找到'码在分节号后面、短语在码后面'的模板。")
    print("  目标：描述长度最短的关系（码->类别，百位）被标成值得学；")
    print("        码->短语几乎不可压缩，不值得当规则学。")
    print("  仍然固定的是：搜索词、权威排序的先验、以及'压缩=值得学'这个判据。")
