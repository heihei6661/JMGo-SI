"""
text_ground.py —— 文本域接地：让文本里的声称去撞一个可执行的世界

问题：文本没有 P（感知信号）。"端口 3000" 靠什么接地？
答案：如果文本描述的是一个可操作的世界，P 就是动作的后果。

世界（独立于文本的真值）：
  可执行工件 = 示例应用-v1.1.zip
  三个进程：
    web   公网 3000，路由 / /v1/chat/completions /v1/models /api/chat
    llama 内网 8180，路由 /health
    mysql 内网 3306
  防火墙只放行 3000；8180/3306 外部不可达。

文本声称：从文档里正则抽取，不人工标注。
判定：
  证实 / 反驳 / 不可测（没有动作通道就不猜）

抽取层的三个坑（这版修了）：
  1 "端口"不是同一个谓词：3000 是公网 HTTP，8180 是内网推理，3306 是数据库。
  2 只绑内网的端口不能拿公网 curl 去测。
  3 "5%-10% 折扣" 百分数在前，单方向正则抓不到。
"""
import os
import re
import zipfile
import glob


# ---------------- 世界 ----------------
class World:
    def __init__(self, artifact_version="1.1", firewall_port=3000):
        self.artifact = artifact_version
        self.firewall = firewall_port
        self.installed = None
        # web
        self.web_port = None
        self.web_running = False
        self.routes = {"/", "/v1/chat/completions", "/v1/models", "/api/chat"}
        # llama（内网，常驻）
        self.llama_port = 8180
        self.llama_routes = {"/health", "/v1/completions", "/v1/chat/completions"}
        # mysql（内网，常驻）
        self.db_port = 3306

    def deploy(self, version):
        if version != self.artifact:
            return False, f"没有 v{version} 的可执行工件（只有 v{self.artifact}）"
        self.installed = version
        return True, f"部署 v{version} 成功"

    def start_web(self, port):
        self.web_port = port
        self.web_running = True
        return True, f"web 绑定 {port}"

    def external_curl(self, port, path):
        if port == self.llama_port and path in self.llama_routes:
            return 0, f"{port} 只绑内网，公网不可达"
        if port == self.db_port:
            return 0, f"{port} 只绑内网，公网不可达"
        if not self.web_running or port != self.web_port:
            return 0, f"{port} 无服务"
        if port != self.firewall:
            return 0, f"{port} 被安全组拒绝（只放行 {self.firewall}）"
        if path == "/version":
            return 200, f"v{self.installed}"
        if path in self.routes:
            return 200, f"200 {path}"
        return 404, f"404 {path}"

    def internal_curl(self, port, path):
        if port == self.llama_port:
            if path == "/health":
                return 200, '{"status":"ok"}'
            if path in self.llama_routes:
                return 200, f"200 {path}"
            return 404, f"404 {path}"
        if port == self.db_port:
            return 400, "这不是 HTTP 服务"
        if self.web_running and port == self.web_port:
            if path == "/version":
                return 200, f"v{self.installed}"
            if path in self.routes:
                return 200, f"200 {path}"
            return 404, f"404 {path}"
        return 0, f"{port} 无服务"

    def db_check(self, port):
        if port == self.db_port:
            return 200, "MySQL 握手成功"
        return 0, f"{port} 没有数据库"


# ---------------- 文本抽取 ----------------
# 回归用固定文档：演示/测试不读用户桌面（桌面内容一变，计数就漂）
DEMO_DOCS = [
    ("部署教程.md", "\n".join([
        "部署版本：v1.0",
        "服务端口：3000",
        "接口：/api/chat",
        "接口：/v1/chat/completions",
        "接口：/v1/models",
        "内部端口：8180（只绑内网）",
        "数据库端口：3306（只绑内网）",
        "内部接口：/health（仅内网）",
        "业务指标：退货率 30%-40%",
        "业务指标：折扣 5%-10%",
    ])),
    ("构建说明.md", "构建产物：示例应用-v1.1.zip"),
]


def read_docs():
    docs = []
    for p in glob.glob(os.path.expanduser("~/Desktop/*.md")):
        docs.append((os.path.basename(p), open(p, encoding="utf-8", errors="ignore").read()))
    for p in glob.glob(os.path.expanduser("~/Desktop/*.docx")):
        try:
            with zipfile.ZipFile(p) as z:
                xml = z.read("word/document.xml").decode("utf-8", "ignore")
            docs.append((os.path.basename(p), re.sub(r"<[^>]+>", " ", xml)))
        except Exception:
            pass
    return docs


def classify_port(line, port):
    low = line.lower()
    if port == "3306" or "mysql" in low or "database" in low:
        return "数据库端口"
    if "--port" in line or "只绑内网" in line or "127.0.0.1" in line \
            or "localhost" in line or "内网" in line:
        return "内部端口"
    return "公网端口"


def extract_claims(docs):
    claims, seen = [], set()

    def add(kind, value, src, ctx=""):
        key = (kind, str(value))
        if key not in seen:
            seen.add(key)
            claims.append((kind, str(value), src, ctx))

    for src, text in docs:
        for line in text.splitlines():
            for m in re.finditer(r"(?::|：|PORT=|--port\s+|TCP\s+)(\d{2,5})", line):
                port = m.group(1)
                add(classify_port(line, port), port, src, line.strip()[:70])
            for m in re.finditer(r"v(\d+\.\d+)", line):
                add("版本", m.group(1), src, line.strip()[:70])
            for m in re.finditer(r"(/v1/[A-Za-z0-9_/]+|/api/chat|/health)", line):
                kind = "内部接口" if ("内网" in line or "127.0.0.1" in line) else "接口"
                add(kind, m.group(1), src, line.strip()[:70])
            for m in re.finditer(r"(退货率|折扣)[^0-9]{0,12}(\d+%\s*[-~]\s*\d+%)", line):
                add("业务指标", f"{m.group(1)} {m.group(2)}", src, line.strip()[:70])
            for m in re.finditer(r"(\d+%\s*[-~]\s*\d+%)[^0-9]{0,8}(退货率|折扣)", line):
                add("业务指标", f"{m.group(2)} {m.group(1)}", src, line.strip()[:70])

    return claims


# ---------------- 测试计划：声称 -> 动作 ----------------
def test_claim(kind, value):
    w = World()
    if kind == "版本":
        ok, msg = w.deploy(value)
        if not ok:
            return f"deploy v{value}", msg, "反驳"
        w.start_web(3000)
        code, body = w.external_curl(3000, "/version")
        return f"deploy v{value} + GET /version", f"{code} {body}", \
            "证实" if body == f"v{value}" else "反驳"

    if kind == "公网端口":
        w.deploy(w.artifact)
        w.start_web(int(value))
        code, body = w.external_curl(int(value), "/")
        return f"start {value} + 公网 GET /", f"{code} {body}", \
            "证实" if code == 200 else "反驳"

    if kind == "内部端口":
        w.deploy(w.artifact)
        ic, ib = w.internal_curl(int(value), "/health")
        ec, eb = w.external_curl(int(value), "/")
        return (f"内部 GET /health + 公网 GET /",
                f"内部 {ic} / 公网 {ec}", "证实" if ic == 200 else "反驳")

    if kind == "数据库端口":
        dc, db = w.db_check(int(value))
        ec, eb = w.external_curl(int(value), "/")
        return (f"DB 握手 + 公网 GET /",
                f"内部 {dc} / 公网 {ec}", "证实" if dc == 200 else "反驳")

    if kind == "接口":
        w.deploy(w.artifact)
        w.start_web(3000)
        code, body = w.external_curl(3000, value)
        return f"start 3000 + GET {value}", f"{code} {body}", \
            "证实" if code == 200 else "反驳"

    if kind == "内部接口":
        code, body = w.internal_curl(8180, value)
        return f"内部 GET 8180{value}", f"{code} {body}", \
            "证实" if code == 200 else "反驳"

    return "无可用动作", "这个世界里没有对应通道", "不可测"


if __name__ == "__main__":
    docs = DEMO_DOCS            # 固定文档：不读用户桌面，回归可复现
    claims = extract_claims(docs)

    print("=" * 104)
    print(f"从 {len(docs)} 份文档自动抽取 {len(claims)} 条声称（正则，无人工标注）")
    print("=" * 104)
    print(f"{'声称':<36}{'类型':<10}{'动作':<38}{'观测':<30}{'判定':<6}")
    counts = {"证实": 0, "反驳": 0, "不可测": 0}
    for kind, value, src, ctx in claims:
        action, obs, verdict = test_claim(kind, value)
        counts[verdict] += 1
        print(f"{kind + ':' + value:<36}{kind:<10}{action:<38}{obs:<30}{verdict:<6}")

    print("=" * 104)
    print("汇总")
    print(f"   证实 {counts['证实']}   反驳 {counts['反驳']}   不可测 {counts['不可测']}   "
          f"总计 {len(claims)}")

    versions = [v for k, v, s, c in claims if k == "版本"]
    print(f"\n   版本声称：{versions}")
    w = World()
    ok73, msg73 = w.deploy("1.0")
    ok76, msg76 = w.deploy("1.1")
    print(f"   尝试部署 1.0：{msg73}")
    print(f"   尝试部署 1.1：{msg76}")
    print("   裁决：1.1（可执行工件）。1.0 不是靠投票输的，是靠部署失败输的。")

    w = World()
    w.deploy(w.artifact)
    w.start_web(3000)
    print("\n   对照（防止'什么都证实'）：")
    print(f"      公网 8080        -> {w.external_curl(8080, '/')}")
    print(f"      公网 8180        -> {w.external_curl(8180, '/')}")
    print(f"      公网 3306        -> {w.external_curl(3306, '/')}")
    print(f"      未知接口 /v1/xx  -> {w.external_curl(3000, '/v1/xx')}")

    print("\n结论")
    print("  有动作通道的声称，可以被后果证实/反驳；没有通道的（退货率/折扣）标成不可测。")
    print("  冲突不靠文档权威或多数票，靠干预：部署失败的那一边出局。")
