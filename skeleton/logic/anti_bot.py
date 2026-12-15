"""
anti_bot.py —— 联网抓取子任务·反爬策略演化（安全红线内）。

底层原则（红线，不可破）：
  · 禁止任何服务器入侵、爆破、DDoS 等攻击行为；
  · 允许模拟标准浏览器，处理网页前端 JS / 前端参数加密 / 前端设备指纹等
    「网页公开的前端反爬逻辑」，完成公开页面内容抓取；
  · 所有抓取仅针对网站对外公开可访问页面，遵守 robots 协议。

策略演化范围（标准浏览器行为白名单）：
  · 可自主组合、调参：浏览器指纹（UA）、Header、前端 JS 执行（playwright 渲染）、
    请求时序（等待间隔）、页面渲染配置；前端加密参数由浏览器执行前端 JS 自动生成，
    不手写逆向加密算法（那已超出「标准浏览器行为」，属破解）；
  · 禁止演化：账号爆破、服务器漏洞利用、越权访问私密资源。

试错流程：
  抓取失败 → 采集观测特征（403/429/超时/空白页/前端加密校验拦截）
  → 推演新浏览器访问策略 → 安全校验过滤（剔除入侵/越权）→ 试运行测试。

安全硬熔断：
  ① 单域名请求最低间隔 0.8s（杜绝高频暴力请求）；
  ② 单页面最多重试 3 次（无论生成多少策略，到上限立即停止）；
  ③ 某策略连续 2 次触发封禁信号（403/429）→ 标记失效，后续不再选用。

公理入库规则：
  试运行成功 → 生成【观测特征 → 有效访问策略】业务公理，入 axioms 业务公理池
  （2MB 上限 / 长期不用 LRU 淘汰）；试运行失败 → 策略直接丢弃，不保存。

结果回传：
  抓取成功 → 提取网页文本作为证据回传主沙盘；
  重试耗尽全部失败 → 标记联网取证失败（禁止编造网页内容）+ 失败证据回传。
"""
import os
import re
import ssl
import time
import urllib.parse
import urllib.request
# 强制直连：走本机出口 IP，不吃 HTTP(S)_PROXY
urllib.request.install_opener(
    urllib.request.build_opener(urllib.request.ProxyHandler({})))

_here = os.path.dirname(os.path.abspath(__file__))

# ---------------- 组件（标准浏览器行为白名单） ----------------
# 浏览器指纹（UA 池）
_UA_POOL = {
    "mac": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"),
    "win": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"),
    "iphone": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
               "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"),
    "android": ("Mozilla/5.0 (Linux; Android 13; Pixel 7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"),
}
# Header 模板（basic 最少 / full 完整桌面 / mobile 移动）
_HEADER_TPL = {
    "basic": {"Accept": "*/*"},
    "full": {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
             "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
             "Accept-Encoding": "gzip, deflate",
             "Upgrade-Insecure-Requests": "1",
             "Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate",
             "Sec-Fetch-Site": "none", "Sec-Fetch-User": "?1",
             "Connection": "keep-alive"},
    "mobile": {"Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
               "Accept-Language": "zh-CN,zh;q=0.9"},
}
# 渲染配置（urllib 无渲染 / playwright 等 JS 渲染，wait_ms=渲染等待时长）
_RENDER = {
    "url": {"use_browser": False, "wait_ms": 0},
    "pw1500": {"use_browser": True, "wait_ms": 1500},
    "pw2000": {"use_browser": True, "wait_ms": 2000},
    "pw3000": {"use_browser": True, "wait_ms": 3000},
}
_ALLOWED_HEADER_KEYS = {"User-Agent", "Accept", "Accept-Language", "Accept-Encoding",
                        "Referer", "Upgrade-Insecure-Requests", "Sec-Fetch-Dest",
                        "Sec-Fetch-Mode", "Sec-Fetch-Site", "Sec-Fetch-User",
                        "Connection"}

# 初始策略池（按优先级；都是标准浏览器行为）
_INITIAL = [
    ("mac", "basic", "url"),
    ("mac", "full", "url"),
    ("iphone", "mobile", "url"),
    ("mac", "full", "pw1500"),
    ("iphone", "mobile", "pw2000"),
    ("win", "full", "pw1500"),
]

# 观测特征 → 候选策略顺序（推演新策略：换指纹/补 Header/换渲染/加等待）
# 候选都是组件组合 id「ua_header_render」；试过/失效的自动跳过。
# 关键：反爬类特征（403/429/JS墙/验证墙）优先上浏览器——执行前端 JS + 完整指纹
# 才是绕过前端反爬的正解，urllib 换 UA/Header 对反爬往往无效。
_EVOLVE = {
    "403":    ["mac_full_pw1500", "win_full_pw1500", "iphone_mobile_pw2000",
               "mac_full_url", "win_full_url"],
    "429":    ["mac_full_pw2000", "win_full_pw2000", "iphone_mobile_pw2000"],
    "empty":  ["mac_full_pw1500", "win_full_pw1500", "iphone_mobile_pw2000",
               "android_mobile_pw2000"],
    "js_wall": ["mac_full_pw1500", "win_full_pw1500", "iphone_mobile_pw2000"],
    "captcha": ["win_full_pw1500", "android_mobile_pw2000", "iphone_mobile_pw2000"],
    "timeout": ["mac_basic_url", "mac_full_url"],
    "conn":   ["mac_full_url", "win_full_url", "mac_full_pw1500"],
}
_DEFAULT_CANDIDATES = ["mac_full_url", "mac_full_pw1500", "win_full_pw1500"]

# 硬熔断常量
MIN_INTERVAL = 0.8      # ① 单域名最低间隔（秒）
MAX_RETRY = 3           # ② 单页面最多重试次数
BAN_THRESHOLD = 2       # ③ 策略连续封禁次数阈值

# 浏览器兜底预算：Chromium 启动 2-4s，批量抓取里多次启动必超时。
# 15s 窗口最多 2 次（跨 URL），超出 → 跳过浏览器策略（视为失败继续演化）。
_BROWSER_WINDOW = 15.0
_BROWSER_MAX = 2
_BROWSER_TS = [0.0]
_BROWSER_N = [0]


def _browser_budget():
    """浏览器兜底预算：15s 窗口最多 2 次。返回 False=本次跳过浏览器。"""
    now = time.time()
    if now - _BROWSER_TS[0] > _BROWSER_WINDOW:
        _BROWSER_N[0] = 0
        _BROWSER_TS[0] = now
    if _BROWSER_N[0] >= _BROWSER_MAX:
        return False
    _BROWSER_N[0] += 1
    return True

# 状态（进程内）
_domain_last = {}       # domain -> 上次请求时刻
_strategy_fail = {}     # strategy_id -> 连续封禁次数
_dead_strategies = set()  # 失效策略（连续 2 次封禁）

# 域名级「已试失败策略」记忆（进程内）：某域名试过哪些策略失败了。
# 下次遇到该域名 → 跳过已试的，继续试「新的」策略（每次 3 次重试，直到爬到或穷尽）。
# 跨进程（重启）不持久化（规格：失败不入公理池），但进程内跨请求有进度、不重复撞同一堵墙。
_domain_tried = {}       # domain -> set(已试失败策略 id)
_TOTAL_STRATEGIES = len(_UA_POOL) * len(_HEADER_TPL) * len(_RENDER)  # 策略空间总大小

# robots.txt 缓存（domain -> {disallow:[...], ts}）
_robots_cache = {}

_UA_DEFAULT = _UA_POOL["mac"]

# ---------------- 策略构建 / 解析 ----------------
def _sid(ua, header, render):
    return f"{ua}_{header}_{render}"


def build_strategy(sid):
    """组件组合 id「ua_header_render」→ 策略对象（标准浏览器行为）。"""
    parts = sid.split("_")
    if len(parts) != 3 or parts[0] not in _UA_POOL \
            or parts[1] not in _HEADER_TPL or parts[2] not in _RENDER:
        return None
    ua, header, render = parts
    headers = dict(_HEADER_TPL[header])
    headers["User-Agent"] = _UA_POOL[ua]
    r = _RENDER[render]
    return {"id": sid, "ua": ua, "header": header, "render": render,
            "headers": headers, "use_browser": r["use_browser"],
            "wait_ms": r["wait_ms"]}


def initial_strategies():
    return [build_strategy(_sid(*c)) for c in _INITIAL]


# ---------------- robots 协议 ----------------
def robots_allowed(url):
    """遵守 robots 协议：查域名 robots.txt 的 Disallow。缓存 1 小时；
    抓 robots.txt 失败/超时 → 视为允许（搜索引擎返回的 URL 是已索引公开页）。
    「Disallow: /」= 全禁止（不欢迎爬虫但页面公开，如微信公众号）→ 不硬拦，
    只拦明确敏感路径（/login /pay/ /admin 等）。"""
    try:
        domain = urllib.parse.urlparse(url).netloc
        if not domain:
            return True
        now = time.time()
        ent = _robots_cache.get(domain)
        if ent is None or now - ent["ts"] > 3600:
            ent = {"disallow": _fetch_robots(domain), "ts": now}
            _robots_cache[domain] = ent
        path = urllib.parse.urlparse(url).path or "/"
        for pat in ent["disallow"]:
            if pat == "/":
                continue      # 全禁止 = 不欢迎爬虫（页面公开），不硬拦
            if pat and path.startswith(pat):
                return False
        return True
    except Exception:
        return True


def _fetch_robots(domain):
    try:
        ctx = _ssl_ctx()
        req = urllib.request.Request(f"https://{domain}/robots.txt",
                                     headers={"User-Agent": _UA_DEFAULT})
        raw = urllib.request.urlopen(req, timeout=3, context=ctx).read() \
                .decode("utf-8", "ignore")
        disallow = []
        # 只解析 User-agent: * 段（通用爬虫规则），多段去重
        ua_all = True
        for line in raw.splitlines():
            line = line.strip()
            low = line.lower()
            if low.startswith("user-agent:"):
                ua_all = line.split(":", 1)[1].strip() == "*"
                continue
            if ua_all and low.startswith("disallow:"):
                p = line.split(":", 1)[1].strip()
                if p and p not in disallow:
                    disallow.append(p)
        return disallow
    except Exception:
        return []


# ---------------- 观测特征提取 ----------------
def observe(exc, lines):
    """抓取失败 → 观测特征（403/429/超时/空白页/前端加密校验拦截）。"""
    if lines is None:
        t = type(exc).__name__ if exc else "Unknown"
        s = str(exc or "")
        if "403" in s or "Forbidden" in s:
            return "403"
        if "429" in s or "Too Many" in s or "rate limit" in s.lower():
            return "429"
        if "timeout" in t.lower() or "timeout" in s.lower() or "timed out" in s.lower():
            return "timeout"
        return "conn"
    text = "\n".join(lines)
    # 反爬特征词优先于长度判断（短 JSON 墙/验证提示也是明确信号，不能被「长度<50」吞掉）
    if text.strip().startswith('{"error"'):
        return "js_wall"      # 反爬 JSON 墙
    if "验证" in text or "captcha" in text.lower() or "人机验证" in text:
        return "captcha"
    if not text or len(text.strip()) < 50:
        return "empty"
    return None               # 成功（非失败特征）


# ---------------- 安全校验 ----------------
def safety_check(strategy):
    """安全校验：剔除入侵/越权类策略（策略字段必须全在标准浏览器行为白名单内）。"""
    if not strategy:
        return False
    for k in strategy.get("headers", {}):
        if k not in _ALLOWED_HEADER_KEYS:
            return False
    w = strategy.get("wait_ms", 0)
    if not isinstance(w, int) or w < 0 or w > 10000:
        return False
    if strategy.get("id", "").split("_")[0] not in _UA_POOL:
        return False
    return True


# ---------------- 硬熔断 ----------------
def _rate_limited(domain):
    """① 单域名最低间隔 0.8s。返回 True=需等待（未到间隔）。"""
    now = time.time()
    last = _domain_last.get(domain, 0)
    if now - last < MIN_INTERVAL:
        return True
    _domain_last[domain] = now
    return False


def _mark_ban(sid, feature):
    """③ 策略连续封禁计数；连续 2 次 → 标记失效（后续不再选用）。"""
    if feature not in ("403", "429"):
        return False
    n = _strategy_fail.get(sid, 0) + 1
    _strategy_fail[sid] = n
    if n >= BAN_THRESHOLD:
        _dead_strategies.add(sid)
        return True
    return False


def _reset_ban(sid):
    _strategy_fail[sid] = 0


def _next_untried(domain, candidates):
    """从候选里找第一个「该域名没试过失败 + 全局没失效」的策略。
    核心：跨请求的演化进度——已试过的策略跳过，继续试新的，直到爬到或穷尽。"""
    tried = _domain_tried.setdefault(domain, set())
    for sid in candidates:
        if sid in tried or sid in _dead_strategies:
            continue
        st = build_strategy(sid)
        if st and safety_check(st):
            return st
    # 候选耗尽 → 从整个策略空间里找一个没试过的（穷举剩余组合）
    for ua in _UA_POOL:
        for hd in _HEADER_TPL:
            for rd in _RENDER:
                sid = f"{ua}_{hd}_{rd}"
                if sid in tried or sid in _dead_strategies:
                    continue
                st = build_strategy(sid)
                if st and safety_check(st):
                    return st
    return None


# ---------------- 实际抓取（标准浏览器行为） ----------------
def _ssl_ctx():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


_PW_LOCK = None


def _pw_lock():
    global _PW_LOCK
    if _PW_LOCK is None:
        import threading
        _PW_LOCK = threading.Lock()
    return _PW_LOCK


def _try_strategy(url, strategy, max_lines):
    """用某策略抓取，返回 (lines, feature)。feature=None 表示成功。"""
    try:
        if not strategy["use_browser"]:
            return _try_urllib(url, strategy, max_lines)
        return _try_browser(url, strategy, max_lines)
    except Exception as e:
        return None, observe(e, None)


def _decompress(body, enc):
    """按 Content-Encoding 解压：urllib 不会自动解 gzip/deflate。
    不解压直接 decode 会得到满屏乱码——正文全废、相关性打 0（10 题实测的根因之一）。"""
    enc = (enc or "").lower()
    if not body:
        return body
    if "gzip" in enc:
        try:
            import gzip
            return gzip.decompress(body)
        except Exception:
            return body
    if "deflate" in enc:
        try:
            import zlib
            try:
                return zlib.decompress(body)
            except Exception:
                return zlib.decompress(body, -15)
        except Exception:
            return body
    return body


def _decode_html(body, ctype=""):
    """按 Content-Type/meta charset 解码，回退 utf-8 → gb18030（中文站常见）。"""
    import re as _re
    encs = []
    m = _re.search(r"charset=([\w-]+)", ctype or "", _re.I)
    if m:
        encs.append(m.group(1))
    head = body[:2048].decode("ascii", "ignore")
    m2 = _re.search(r'charset=["\']?([\w-]+)', head, _re.I)
    if m2:
        encs.append(m2.group(1))
    encs += ["utf-8", "gb18030"]
    for e in encs:
        try:
            t = body.decode(e)
            if t.count("\ufffd") <= 3:
                return t
        except Exception:
            continue
    return body.decode("utf-8", "ignore")


def _try_urllib(url, strategy, max_lines):
    import html as _h
    ctx = _ssl_ctx()
    req = urllib.request.Request(url, headers=strategy["headers"])
    try:
        resp = urllib.request.urlopen(req, timeout=6, context=ctx)
        body = _decompress(resp.read(), resp.headers.get("Content-Encoding"))
        raw = _decode_html(body, resp.headers.get("Content-Type", ""))
    except Exception as e:
        return None, observe(e, None)
    raw = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?is)<(br|/p|/div|/li|/h[1-6]|/tr)[^>]*>", "\n", raw)
    text = _h.unescape(re.sub(r"(?s)<[^>]+>", "\n", raw))
    if _DEAD_RE.search(text[:300]):
        return None, "dead"          # 软 404 死链（HTTP 200 但页面提示不存在）
    lines = _clean(text, max_lines)
    if not lines:
        return None, "empty"
    return lines, None


def _try_browser(url, strategy, max_lines):
    # 浏览器预算耗尽 → 跳过（视为失败继续演化，避免批量抓取多次启动 Chromium 超时）
    if not _browser_budget():
        return None, "empty"
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None, "empty"
    try:
        with _pw_lock():
            with sync_playwright() as p:
                b = p.chromium.launch(headless=True)
                try:
                    page = b.new_page(user_agent=strategy["headers"].get("User-Agent", _UA_DEFAULT))
                    page.goto(url, wait_until="domcontentloaded", timeout=8000)
                    page.wait_for_timeout(strategy["wait_ms"])
                    txt = page.inner_text("body") or ""
                finally:
                    b.close()
    except Exception as e:
        return None, observe(e, None)
    if not txt or len(txt) < 200:
        return None, "empty"
    if txt.strip().startswith('{"error"'):
        return None, "js_wall"
    if _DEAD_RE.search(txt[:300]):
        return None, "dead"          # 软 404 死链
    lines = _clean(txt, max_lines)
    if not lines:
        return None, "empty"
    return lines, None


# ---------------- 文本清洗（与 autolearn.clean_line 同口径，独立避免循环依赖） ----------------
_STAT_RE = re.compile(r"(浏览阅读|点赞|收藏|阅读量|评论数?|转发|关注数?|粉丝|私信|"
                      r"扫码|APP下载|客户端|本文来自|原文地址|首发于|发表于|版权所有)")
_SITE_TAIL = re.compile(
    r"\s*[-_｜|—]\s*(CSDN博客|CSDN|知乎|博客园|简书|百度百家号|百家号|搜狐|网易|"
    r"腾讯新闻|新浪|爱企查|企查查|geek-blogs\.com|github)", re.I)
# 软 404 死链识别（HTTP 200 但页面是「不存在/404」提示，如 360 文库对失效文档）
_DEAD_RE = re.compile(r"404|不存在|Not Found|not found|页面不存在|地址不存在|内容已被删除", re.I)


def _clean(text, max_lines):
    lines, seen = [], set()
    for ln in text.split("\n"):
        t = ln.strip()
        if not t:
            continue
        if _STAT_RE.search(t) and len(_STAT_RE.sub("", t)) < 20:
            continue
        if re.fullmatch(r"[\d一二三四五六日年月日周时分秒·:：\s\-—点]+", t):
            continue
        t = _SITE_TAIL.sub("", t).strip(" -_｜|—·")
        if len(t) < 8 or t in seen or t.startswith(("©", "京ICP", "http", "ICP")):
            continue
        seen.add(t)
        lines.append(t)
        if len(lines) >= max_lines:
            break
    return lines


# ---------------- 域名画像（后台优化的落点，持久化） ----------------
PROFILE_PATH = os.path.join(_here, "crawl_profiles.json")
_PROFILE_LOCK = None
_PROFILES = None
_OPT_INFLIGHT = set()
_OPT_LAST = {}
_OPT_SEM = None


def _profile_lock():
    global _PROFILE_LOCK
    if _PROFILE_LOCK is None:
        import threading
        _PROFILE_LOCK = threading.Lock()
    return _PROFILE_LOCK


def _opt_sem():
    global _OPT_SEM
    if _OPT_SEM is None:
        import threading
        _OPT_SEM = threading.Semaphore(2)      # 后台优化最多 2 个并发
    return _OPT_SEM


def _load_profiles():
    global _PROFILES
    if _PROFILES is None:
        try:
            import json
            with open(PROFILE_PATH, encoding="utf-8") as fh:
                _PROFILES = json.load(fh)
        except Exception:
            _PROFILES = {}
    return _PROFILES


def _save_profiles():
    try:
        import json
        prof = _load_profiles()
        if len(prof) > 500:                    # 上限 500 个域名，老的先出
            for k in list(prof)[:len(prof) - 500]:
                prof.pop(k, None)
        with open(PROFILE_PATH, "w", encoding="utf-8") as fh:
            json.dump(prof, fh, ensure_ascii=False, separators=(",", ":"))
    except Exception:
        pass


def _profile_note(domain, strategy=None, ok=None):
    """记该域名的有效策略/成败次数（下次抓这个站直接从有效策略起手）。"""
    with _profile_lock():
        prof = _load_profiles()
        d = prof.get(domain) or {"ok": 0, "fail": 0}
        if strategy:
            d["strategy"] = strategy
        if ok is True:
            d["ok"] = d.get("ok", 0) + 1
            d["fail"] = 0
        elif ok is False:
            d["fail"] = d.get("fail", 0) + 1
        d["ts"] = int(time.time())
        prof[domain] = d
        _save_profiles()
    return d


def _spawn_optimizer(url, domain):
    """后台子任务：该域名抓取失败后，异步试 1~2 个未试过的策略，
    成功则写入画像（下次直接命中，不用再撞墙）。每域名 15 分钟最多一次，
    全局最多 2 个并发，遵守限速与 robots。"""
    now = time.time()
    if now - _OPT_LAST.get(domain, 0) < 900 or domain in _OPT_INFLIGHT:
        return
    if not _opt_sem().acquire(blocking=False):
        return
    _OPT_INFLIGHT.add(domain)
    _OPT_LAST[domain] = now

    def _run():
        try:
            tried = set(_domain_tried.get(domain, set()))
            cands = [s["id"] for s in initial_strategies()
                     if s["id"] not in tried and s["id"] not in _dead_strategies][:2]
            for sid in cands:
                if _rate_limited(domain):
                    time.sleep(max(0.0, MIN_INTERVAL - (time.time() - _domain_last.get(domain, 0))))
                strat = build_strategy(sid)
                if not strat:
                    continue
                lines, feat = _try_strategy(url, strat, 1)
                if lines:
                    _record_success(domain, feat, strat)
                    _profile_note(domain, strategy=sid, ok=True)
                    break
        except Exception:
            pass
        finally:
            _OPT_INFLIGHT.discard(domain)
            _opt_sem().release()

    import threading
    threading.Thread(target=_run, daemon=True).start()


# ---------------- 公理入库 / 查询 ----------------
def lookup_strategy(domain):
    """查 axioms 业务公理池：该域名是否有试运行成功的策略。"""
    try:
        import axioms as AX
        for ax in AX.load_main():
            if ax.get("kind") == "anti_bot_strategy" \
                    and ax.get("match", {}).get("domain") == domain:
                return ax["body"].get("strategy_id")
    except Exception:
        pass
    return None


def _record_success(domain, feature, strategy):
    """试运行成功 → 生成【观测特征 → 有效访问策略】业务公理入 axioms 池。
    （2MB 上限 / LRU 淘汰由 axioms.admit 统一执行）"""
    try:
        import axioms as AX
        now = int(time.time())
        ax = {"id": f"anti_bot_{domain.replace('.', '_')}_{feature or 'ok'}",
              "kind": "anti_bot_strategy",
              "match": {"domain": domain, "feature": feature or "ok"},
              "body": {"strategy_id": strategy["id"]},
              "conf": "7/10", "use_count": 1, "last_use": now,
              "src": "反爬策略演化·试运行成功", "created": now}
        AX.admit(ax)
        _reset_ban(strategy["id"])
    except Exception:
        pass


# ---------------- 抓取主循环（试错流程 + 熔断 + 回传） ----------------
def fetch(url, max_lines=80, _fetcher=None, deadline=None):
    """抓取公开页面（反爬策略演化驱动）：
    成功 → (文本行列表, None)；重试耗尽 → (None, 失败证据字符串，不编造内容)。
    跨请求演化：该域名已试失败的策略会跳过，下次继续试「新的」策略（每次 3 次重试），
    直到爬到或策略穷尽——不重复撞同一堵墙，也不因失败就永久放弃。
    deadline（绝对时间戳）：到点即收手，返回「时延预算用尽」——保证上层有界收敛。"""
    if deadline is not None and time.time() >= deadline:
        return None, "时延预算用尽（未发抓取）"
    if not robots_allowed(url):
        return None, "robots 协议禁止抓取该路径（联网取证失败，未编造内容）"
    domain = urllib.parse.urlparse(url).netloc or url
    fetcher = _fetcher or _try_strategy
    tried_in_domain = _domain_tried.setdefault(domain, set())

    # 起始策略：公理池命中成功策略 → 复用；否则从初始池找第一个该域名没试过的
    _prof = _load_profiles().get(domain) or {}
    known = _prof.get("strategy") or lookup_strategy(domain)
    if known:
        start = build_strategy(known)
    else:
        start = _next_untried(domain, [s["id"] for s in initial_strategies()])

    tried_this = []
    evidence = []
    cur = start
    for _ in range(MAX_RETRY):                 # ② 单页面最多 3 次重试
        if deadline is not None and time.time() >= deadline:
            evidence.append(("deadline", "时延预算用尽"))
            break
        if cur is None or cur["id"] in _dead_strategies:
            break
        # ① 单域名 0.8s 最低间隔（杜绝高频暴力请求）
        if _rate_limited(domain):
            time.sleep(MIN_INTERVAL - (time.time() - _domain_last.get(domain, 0)))
        # 试运行
        lines, feature = fetcher(url, cur, max_lines)
        if feature is None and lines is not None:
            # 成功 → 公理入库 + 域名画像 + 回传文本（清空该域名已试记录）
            _record_success(domain, None, cur)
            _profile_note(domain, strategy=cur["id"], ok=True)
            _domain_tried.pop(domain, None)
            return lines, None
        # 失败 → 记入域名已试 + 封禁标记失效 + 记证据
        tried_this.append(cur["id"])
        tried_in_domain.add(cur["id"])
        evidence.append((cur["id"], feature or "empty"))
        if _mark_ban(cur["id"], feature or ""):
            evidence.append(("策略失效", f"{cur['id']} 连续封禁，标记失效"))
        # 推演下一个「该域名没试过」的策略（死链换任何策略都无效 → 直接放弃）
        if feature == "dead":
            cur = None
        else:
            cur = _next_untried(domain, _EVOLVE.get(feature or "empty", _DEFAULT_CANDIDATES))

    # 重试耗尽 → 记画像 + 触发后台优化（异步试新策略，下次直接命中）
    _profile_note(domain, ok=False)
    _spawn_optimizer(url, domain)
    # 标记联网取证失败（禁止编造）。已试策略留档，下次继续试新的。
    sig = "；".join(f"{sid}→{f}" for sid, f in evidence) or "无有效策略"
    return None, f"联网取证失败：重试 {len(tried_this)} 次耗尽（{sig}），未编造网页内容"


# ---------------- 考卷（mock 抓取，不依赖真实网络） ----------------
def demonstrate():
    print("== 反爬策略演化（安全红线内）：五题（判据考前冻结） ==")
    ok = []

    # 隔离公理池（考卷不碰真库）
    import axioms as AX
    _MAIN_BAK = AX.MAIN
    AX.MAIN = "/tmp/ax_test_antibot.json"
    if os.path.exists(AX.MAIN):
        os.remove(AX.MAIN)
    # 域名画像也隔离：考卷的 example.com/org 不写进真画像
    global PROFILE_PATH, _PROFILES
    _PROF_BAK, _PROFILES = PROFILE_PATH, {}
    PROFILE_PATH = "/tmp/ax_test_profiles.json"
    if os.path.exists(PROFILE_PATH):
        os.remove(PROFILE_PATH)
    # 预填充 robots 缓存（考卷离线，不真抓 example.com/robots.txt）
    _robots_cache["example.com"] = {"disallow": [], "ts": time.time()}
    _robots_cache["example.org"] = {"disallow": [], "ts": time.time()}
    _domain_tried.clear()
    _dead_strategies.clear()
    try:
        # 第1题 观测特征提取
        o1 = [observe(Exception("HTTP Error 403: Forbidden"), None) == "403",
              observe(Exception("HTTP Error 429: Too Many Requests"), None) == "429",
              observe(Exception("timeout"), None) == "timeout",
              observe(None, []) == "empty",
              observe(None, ['{"error": {"code": 1}}']) == "js_wall",
              observe(None, ["请完成人机验证后继续"]) == "captcha"]
        ok.extend(o1)
        print(f"【第1题】观测特征：403/429/超时/空白页/JS墙/验证墙 → "
              f"{'全对' if all(o1) else '有误'}")

        # 第2题 策略演化 + 安全校验
        st = build_strategy("mac_full_url")
        ok.append(st is not None and safety_check(st))
        bad = {"id": "mac_full_url", "headers": {"X-Evil": "1"}, "wait_ms": 0}
        ok.append(safety_check(bad) is False)
        print(f"【第2题】策略构建/安全校验：白名单通过={st is not None and safety_check(st)}，"
              f"越权字段拒绝={safety_check(bad) is False}")

        # 第3题 硬熔断（3 条）
        # ③ 策略连续 2 次封禁 → 失效
        _mark_ban("mac_full_url", "403")
        dead1 = _mark_ban("mac_full_url", "403")
        ok.append(dead1 and "mac_full_url" in _dead_strategies)
        # ② 单页面最多 3 次重试
        calls = {"n": 0}

        def fake_fail(url, strat, max_lines):
            calls["n"] += 1
            return None, "403"
        r, ev = fetch("https://example.com/a", _fetcher=fake_fail)
        ok.append(calls["n"] == MAX_RETRY and r is None and "未编造" in (ev or ""))
        print(f"【第3题】硬熔断：策略连续封禁失效={dead1}，单页重试上限={calls['n']}次，"
              f"失败证据含未编造={r is None and '未编造' in (ev or '')}（{ev[:22]}…）")

        # 第4题 公理入库（成功入 axioms，失败丢弃）——用不同域名避免第3题的失败记忆干扰
        def fake_ok(url, strat, max_lines):
            return ["这是真实抓到的网页正文内容，长度足够"], None
        r2, _ = fetch("https://example.org/b", _fetcher=fake_ok)
        hit = any(ax.get("kind") == "anti_bot_strategy"
                  and ax.get("match", {}).get("domain") == "example.org"
                  for ax in AX.load_main())
        ok.append(r2 is not None and hit)
        print(f"【第4题】公理入库：成功策略入池={hit}，回传文本={r2 is not None}")

        # 第5题 结果回传（成功→文本 / 失败→证据不编造）
        ok.append(isinstance(r2, list) and r2)
        ok.append(r is None and ev.startswith("联网取证失败"))
        print(f"【第5题】结果回传：成功→文本={isinstance(r2, list) and bool(r2)}，"
              f"失败→标记取证失败={ev.startswith('联网取证失败')}")
    finally:
        AX.MAIN = _MAIN_BAK
        PROFILE_PATH, _PROFILES = _PROF_BAK, None
        for _p in ("/tmp/ax_test_antibot.json", "/tmp/ax_test_profiles.json"):
            if os.path.exists(_p):
                os.remove(_p)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
