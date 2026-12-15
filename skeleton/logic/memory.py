"""
memory.py —— ②层的长期经验库 + 本体库落盘（跨进程记忆）。

观测样本 → 观测库 observation_book.json；归纳出的公理 → 本体库 ontology_book.json。
（观测库和「问答经验区」experience_book.json 是两个文件，各记各的账，互不覆盖。）
这样沙盘读过的文档、归纳出的结构公理，关了进程也不丢。

纯符号、纯 JSON 落盘，无训练、无神经网络。
"""
import os
import sys
import json
import time
from fractions import Fraction

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import metacog

OBSERVATION_BOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "observation_book.json")
ONTOLOGY_BOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "ontology_book.json")


def _dump_graph(sg):
    """递归把 Fraction → "n/d" 字符串（JSON 可序列化）。"""
    def conv(x):
        if isinstance(x, Fraction):
            return f"{x.numerator}/{x.denominator}"
        if isinstance(x, dict):
            return {k: conv(v) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [conv(v) for v in x]
        return x
    return conv(sg)


def _load_graph(sg):
    """递归把 "n/d" 字符串 → Fraction（读盘还原）。"""
    import re
    def conv(x):
        if isinstance(x, str) and re.fullmatch(r"-?\d+/-?\d+", x):
            n, d = x.split("/")
            return Fraction(int(n), int(d))
        if isinstance(x, dict):
            return {k: conv(v) for k, v in x.items()}
        if isinstance(x, list):
            return [conv(v) for v in x]
        return x
    return conv(sg)


def _exp_path():
    return (os.environ.get("OBSERVATION_BOOK")
            or os.environ.get("EXPERIENCE_BOOK")      # 兼容旧环境变量名
            or OBSERVATION_BOOK)


def _onto_path():
    return os.environ.get("ONTOLOGY_BOOK") or ONTOLOGY_BOOK


def _read_raw(p):
    """读原始账本：裸列表折成 {"samples": [...]}；其它键原样保留。"""
    if not os.path.exists(p):
        return {}
    try:
        d = json.load(open(p))
    except Exception:
        return {}
    if isinstance(d, list):
        return {"samples": d}
    return d if isinstance(d, dict) else {}


def _samples_of(d):
    items = d.get("samples") or []
    return [x for x in items if isinstance(x, dict) and "graph" in x]


def _read_book(p):
    return {"samples": _samples_of(_read_raw(p))}


def observe_sample(sg, source="未知"):
    """存一条观测样本进观测库（含来源标签、时间）。返回累计样本数。

    写盘时**保留文件里原有的其它键**：观测库和问答经验区万一共用一个文件，
    也不会把对方的账冲掉。
    """
    p = _exp_path()
    d = _read_raw(p)
    items = _samples_of(d)
    items.append({"source": source, "ts": int(time.time()),
                  "graph": _dump_graph(sg)})
    d["samples"] = items
    json.dump(d, open(p, "w"), ensure_ascii=False, indent=1)
    return len(items)


def samples(source=None):
    """取经验库样本（可筛来源）。返回子图列表（Fraction 已还原）。"""
    p = _exp_path()
    items = _read_book(p)["samples"]
    if source:
        items = [x for x in items if x.get("source") == source]
    return [_load_graph(x["graph"]) for x in items]


def induct_and_store(source):
    """从经验库取同源样本归纳，公理存进本体库。返回 (axiom, n)。"""
    sgs = samples(source)
    if len(sgs) < 2:
        return set(), len(sgs)
    r = metacog.induce(sgs)
    axiom = sorted(r["axiom"], key=str)
    p = _onto_path()
    book = json.load(open(p)) if os.path.exists(p) else {"axioms": []}
    book["axioms"].append({"source": source, "axiom": axiom,
                           "n_samples": len(sgs), "ts": int(time.time())})
    json.dump(book, open(p, "w"), ensure_ascii=False, indent=1)
    return set(axiom), len(sgs)


def _load_axioms():
    p = _onto_path()
    book = json.load(open(p)) if os.path.exists(p) else {"axioms": []}
    out = []
    for a in book["axioms"]:
        ax = {tuple(f) if isinstance(f, list) else f for f in a["axiom"]}
        out.append((a["source"], ax))
    return out


def match_ontology(sg):
    """新样本对本体库所有公理匹配，返回 (最佳来源, 判定, 相似分数)。"""
    best = None
    for source, ax in _load_axioms():
        verdict, ratio = metacog.match(sg, ax)
        if best is None or ratio > best[2]:
            best = (source, verdict, ratio)
    return best if best else (None, "空本体", Fraction(0))


# ---------------- 考卷（判据考前冻结） ----------------
def _mk(i, x0, y0, x1, y1, shape):
    a = {"compact": Fraction(1), "flat": Fraction(6)}[shape]
    return {"id": i, "x0": x0, "y0": y0, "x1": x1, "y1": y1,
            "aspect": a, "fill": Fraction(1), "mean": Fraction(100),
            "ring": False, "bg": False}


def _sample_graph():
    """手造「compact 上方 flat」子图。"""
    top = _mk(0, 12, 4, 15, 7, "compact")
    bot = _mk(1, 10, 8, 17, 20, "flat")
    return {"nodes": [top, bot], "edges": [{"a": 0, "b": 1, "rel": "上方"}]}


def _side_graph():
    """侧并排「compact 左侧 compact」子图（异结构）。"""
    a = _mk(0, 4, 4, 7, 7, "compact")
    b = _mk(1, 9, 4, 12, 7, "compact")
    return {"nodes": [a, b], "edges": [{"a": 0, "b": 1, "rel": "左侧"}]}


def demonstrate():
    import tempfile
    print("== 长期经验库 + 本体库落盘：四题（判据考前冻结） ==")
    verdicts = []

    def judge(i, ok, note):
        verdicts.append(ok)
        print(f"  判：{'✓ 通过' if ok else '✗ 不及格'}——{note}")

    tmp = tempfile.mkdtemp()
    os.environ["OBSERVATION_BOOK"] = os.path.join(tmp, "exp.json")
    os.environ["ONTOLOGY_BOOK"] = os.path.join(tmp, "onto.json")

    # 1) 观测样本入库
    print("\n【第1题】观测样本入经验库")
    for _ in range(3):
        observe_sample(_sample_graph(), source="杯")
    print(f"  经验库样本 {len(samples('杯'))} 条")
    judge(1, len(samples("杯")) == 3, "判据（考前冻结）：3 条同源样本入经验库")

    # 2) 归纳公理入本体库
    print("\n【第2题】归纳公理入本体库")
    ax, n = induct_and_store("杯")
    print(f"  归纳公理（{n} 样本）：", sorted(ax, key=str))
    judge(2, ("上方", "compact", "flat") in ax, "判据（考前冻结）：归纳出 compact-上方-flat 公理入本体库")

    # 3) 本体库匹配
    print("\n【第3题】本体库匹配")
    src, verdict, ratio = match_ontology(_sample_graph())
    print(f"  同结构 → 来源={src} 判定={verdict}")
    src2, verdict2, _ = match_ontology(_side_graph())
    print(f"  异结构 → 判定={verdict2}")
    judge(3, verdict == "匹配" and verdict2 == "不匹配",
          "判据（考前冻结）：同结构匹配；异结构不匹配")

    # 4) 跨进程持久（重新读盘）
    print("\n【第4题】跨进程持久（重读盘仍在）")
    del os.environ["OBSERVATION_BOOK"]
    del os.environ["ONTOLOGY_BOOK"]
    # 临时把默认路径指回刚才的盘，模拟"新进程重新读"
    os.environ["ONTOLOGY_BOOK"] = os.path.join(tmp, "onto.json")
    reloaded = _load_axioms()
    print(f"  重读本体库：{len(reloaded)} 条公理")
    judge(4, len(reloaded) >= 1, "判据（考前冻结）：关进程重读，本体库公理仍在")

    npass = sum(bool(x) for x in verdicts)
    print(f"\n== 判定汇总：{npass}/{len(verdicts)} ==")
    if npass == len(verdicts):
        print("PASS 4/4")


if __name__ == "__main__":
    demonstrate()
