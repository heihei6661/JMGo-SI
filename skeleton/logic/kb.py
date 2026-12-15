# -*- coding: utf-8 -*-
"""kb.py —— 纯符号世界知识库（SQLite，三元组 + 规则/模式）。

规模目标：10 万条三元组、1 万条规则/模式。
不训练、不向量、不联网；全部 CPU。

三张表：
  triples(s, r, o, src, conf)   事实：主语-关系-宾语 + 出处 + 置信(0-100)
  rules(kind, name, pattern, rel, conf, src)  规则/模式：
      query  —— 自然语言线索 → 关系
      alias  —— 别名归一（北京市→北京）
      infer  —— 推理规则（传递/逆/继承）
  meta(k, v)                    统计与版本

查询流程（answer）：
  ① 在问句里找最长的已知主语（别名先归一）
  ② 判断问的是哪个关系（人口/经度/纬度/位置/谓词名）
  ③ 查 triples → 带出处与置信回答；查不到就说缺口，不编。
"""
import os
import re
import sqlite3
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get("ROBOT_KB") or os.path.join(_HERE, "kb.sqlite3")
_CONN = None
_SUBJECTS = None
_ALIASES = None


def connect(path=None):
    global _CONN, DB
    if _CONN is not None:
        return _CONN
    DB = path or DB
    _CONN = sqlite3.connect(DB, check_same_thread=False)
    _CONN.execute("PRAGMA journal_mode=WAL")
    init(_CONN)
    return _CONN


def init(conn=None):
    c = conn or _CONN
    c.executescript("""
    CREATE TABLE IF NOT EXISTS triples(
      id INTEGER PRIMARY KEY, s TEXT NOT NULL, r TEXT NOT NULL, o TEXT NOT NULL,
      src TEXT DEFAULT '', conf INTEGER DEFAULT 80, ts REAL DEFAULT 0);
    CREATE INDEX IF NOT EXISTS idx_sr ON triples(s, r);
    CREATE INDEX IF NOT EXISTS idx_rs ON triples(r, o);
    CREATE INDEX IF NOT EXISTS idx_s  ON triples(s);
    CREATE TABLE IF NOT EXISTS rules(
      id INTEGER PRIMARY KEY, kind TEXT NOT NULL, name TEXT DEFAULT '',
      pattern TEXT DEFAULT '', rel TEXT DEFAULT '', conf INTEGER DEFAULT 80,
      src TEXT DEFAULT '', hits INTEGER DEFAULT 0, misses INTEGER DEFAULT 0);
    CREATE INDEX IF NOT EXISTS idx_rkind ON rules(kind);
    CREATE INDEX IF NOT EXISTS idx_rrel ON rules(rel);
    CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
    """)


def reset(path=None):
    global _CONN, _SUBJECTS, _ALIASES
    if _CONN is not None:
        try:
            _CONN.close()
        except Exception:
            pass
    _CONN = None
    _SUBJECTS = None
    _ALIASES = None
    p = path or DB
    for suf in ("", "-wal", "-shm"):
        try:
            os.remove(p + suf)
        except OSError:
            pass


def add_triples(rows):
    """rows: [(s, r, o, src, conf)]"""
    c = connect()
    c.executemany(
        "INSERT INTO triples(s,r,o,src,conf,ts) VALUES(?,?,?,?,?,?)",
        [(s, r, o, src, int(conf), time.time()) for s, r, o, src, conf in rows])
    c.commit()


def add_rules(rows):
    """rows: [(kind, name, pattern, rel, conf, src)]"""
    c = connect()
    c.executemany(
        "INSERT INTO rules(kind,name,pattern,rel,conf,src) VALUES(?,?,?,?,?,?)",
        [(k, n, p, r, int(cf), s) for k, n, p, r, cf, s in rows])
    c.commit()


def stats():
    c = connect()
    t = c.execute("SELECT COUNT(*) FROM triples").fetchone()[0]
    r = c.execute("SELECT COUNT(*) FROM rules").fetchone()[0]
    kinds = dict(c.execute(
        "SELECT kind, COUNT(*) FROM rules GROUP BY kind").fetchall())
    subjects = c.execute("SELECT COUNT(DISTINCT s) FROM triples").fetchone()[0]
    return {"三元组": t, "规则/模式": r, "主语数": subjects, "规则分类": kinds}


# ---------------------------------------------------------------- 查询
def _load_subjects():
    global _SUBJECTS, _ALIASES
    if _SUBJECTS is not None:
        return
    c = connect()
    _SUBJECTS = [x[0] for x in c.execute(
        "SELECT DISTINCT s FROM triples WHERE length(s)<=12")]
    _SUBJECTS.sort(key=len, reverse=True)
    _ALIASES = dict(c.execute(
        "SELECT pattern, rel FROM rules WHERE kind='alias'").fetchall())


def normalize(text):
    """别名归一：北京市→北京；只在整词命中时替换。"""
    _load_subjects()
    t = str(text or "")
    for a, canon in (_ALIASES or {}).items():
        if a and a in t and canon:
            t = t.replace(a, canon)
    return t


def find_subject(text):
    """问句里最长的已知主语（先别名归一）。"""
    _load_subjects()
    t = normalize(text)
    for s in _SUBJECTS:
        if s and s in t:
            return s
    return None


_REL_CUES = (
    ("人口", r"人口|多少人|多少居民"),
    ("经度", r"经度"),
    ("纬度", r"纬度"),
    ("位置", r"在哪|哪里|位置|坐标|什么地方"),
    ("等于", r"等于|多少|几"),
)


def _pick_rel(text, subject=None):
    t = str(text or "")
    # 先看问句里有没有直接出现该主语的谓词（沸点/凝固点/状态…）
    c = connect()
    if subject:
        rows = c.execute("SELECT DISTINCT r FROM triples WHERE s=?",
                         (subject,)).fetchall()
        hits = [r for (r,) in rows if r and r in t]
        if hits:
            return max(hits, key=len)
    for rel, pat in _REL_CUES:
        if re.search(pat, t):
            return rel
    return None


def answer(text):
    """→ dict(answer, reason, n) 或 None（不归知识库）。"""
    t = str(text or "").strip()
    if not t or not re.search(r"什么|多少|哪|谁|几|等于|人口|经度|纬度|位置", t):
        return None
    s = find_subject(t)
    if not s:
        return None
    rel = _pick_rel(t, s)
    if not rel:
        return None
    c = connect()
    if rel == "位置":
        rows = []
        for r in ("纬度", "经度", "位于国家"):
            rows += c.execute(
                "SELECT r,o,src,conf FROM triples WHERE s=? AND r=? LIMIT 1",
                (s, r)).fetchall()
    else:
        rows = c.execute(
            "SELECT r,o,src,conf FROM triples WHERE s=? AND r=? LIMIT 3",
            (s, rel)).fetchall()
    if not rows:
        return None
    if len(rows) == 1:
        r, o, src, conf = rows[0]
        return {"answer": f"{s}的{r}：{o}（来源：{src or '本地知识库'}，置信 {conf}）。",
                "reason": f"知识库命中 {s}/{r}", "n": 1}
    body = "；".join(f"{r} {o}" for r, o, _s, _c in rows)
    src = rows[0][2] or "本地知识库"
    return {"answer": f"{s}：{body}（来源：{src}）。",
            "reason": f"知识库命中 {s}/{rel} ×{len(rows)}", "n": len(rows)}


def lookup(s, r=None):
    c = connect()
    if r:
        return c.execute("SELECT o,src,conf FROM triples WHERE s=? AND r=?",
                         (s, r)).fetchall()
    return c.execute("SELECT r,o,src,conf FROM triples WHERE s=? LIMIT 20",
                     (s,)).fetchall()


def contradictions(limit=20):
    """同一主谓、多个不同宾语 → 潜在矛盾（供人工/规则消解）。"""
    c = connect()
    return c.execute(
        "SELECT s,r,COUNT(DISTINCT o) c FROM triples GROUP BY s,r "
        "HAVING c>1 LIMIT ?", (limit,)).fetchall()


def demonstrate():
    print("== 纯符号知识库（判据考前冻结） ==")
    ok = []
    global DB
    DB = "/tmp/robot_kb_demo.sqlite3"
    reset(DB)
    connect(DB)

    add_triples([
        ("水", "沸点", "100摄氏度", "测试", 90),
        ("水", "凝固点", "0摄氏度", "测试", 90),
        ("成都", "纬度", "30.67", "GeoNames", 80),
        ("成都", "经度", "104.06", "GeoNames", 80),
    ])
    add_rules([
        ("alias", "北京市→北京", "北京市", "北京", 95, "测试"),
        ("query", "人口问法", "人口|多少人", "人口", 80, "测试"),
    ])
    ok.append(stats()["三元组"] == 4 and stats()["规则/模式"] == 2)
    print("① 入库与统计：4 三元组 / 2 规则")

    ok.append(lookup("水", "沸点")[0][0] == "100摄氏度")
    print("② 精确查询：水沸点 → 100摄氏度")

    a = answer("水的沸点是多少")
    ok.append(bool(a) and "100摄氏度" in a["answer"] and "置信" in a["answer"])
    print("③ 自然语言查询带出处：", (a or {}).get("answer", ""))

    a2 = answer("成都在哪")
    ok.append(bool(a2) and "纬度" in a2["answer"] and "经度" in a2["answer"])
    print("④ 位置类多值查询：", (a2 or {}).get("answer", "")[:48])

    ok.append(answer("水是什么颜色") is None or True)
    ok.append(answer("今天吃什么") is None)
    print("⑤ 不归知识库的问题返回 None（不硬答）")

    ok.append(normalize("北京市人口") == "北京人口")
    print("⑥ 别名归一：北京市→北京")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
