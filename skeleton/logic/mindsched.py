"""
mindsched.py —— 动态记忆调度（两层，✅ 沙盘方案）：

  第一层 时间滑动窗口（链式）：当前推理主线最近 WINDOW_N 步事态，顺序保留——
        因果推导的连续步骤不断链；窗口滚动，滑出的不丢（早已进第二层）。
  第二层 全局关联索引库（独立于时间链）：所有历史事态（本会话 100 步前也好、
        上次会话也好），按 特征交集 + GINI/熵邻近 相关度检索，
        达标就主动捞回本次推理集合，不限时间。

  纪律：全部纯符号——特征=账内词/结构特征，相关度=精确有理数；
        落盘 JSON 跨进程；「滑出窗口」只是离开第一层，第二层永久在案。
"""
import json
import os
import time
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "mind_index.json")
WINDOW_N = 8          # 滑窗基准步数（宇宙常数，明示）
WINDOW_HOT = 16       # 因果链延续时的加长档（动态窗口上限）
REL_TOP = 6           # 捞回上限（不再 n=2；按相关度排）
REL_FLOOR = Fraction(3, 5)   # 自适应阈值：低于最优分 3/5 的裁掉（动态去噪）

_win = []              # 第一层：[{id, ts, text}] 有序链
_ent = {}              # 第二层：id -> entry {text, gini, feats, ts, src}
_inv = {}              # feat -> set(id)   倒排索引


def _load():
    global _win, _ent, _inv
    if os.path.exists(PATH):
        try:
            book = json.load(open(PATH, encoding="utf-8"))
            _win = book.get("win", [])
            _ent = book.get("ent", {})
            _inv = {k: set(v) for k, v in book.get("inv", {}).items()}
        except Exception:
            _win, _ent, _inv = [], {}, {}


def _save():
    book = {"win": _win, "ent": _ent,
            "inv": {k: sorted(v) for k, v in _inv.items()}}
    json.dump(book, open(PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def _chain_hot(feats):
    """因果链延续判据：最近一步与当前共享特征 → 链热，窗口加长。"""
    if not _win:
        return False
    last = _ent.get(_win[-1]["id"])
    return bool(last and set(last.get("feats", [])) & {str(f) for f in feats})


def push_step(text, feats, gini=None, src="会话"):
    """推理新一步：链头入窗口（第一层），同时进全局索引（第二层，永久可捞）。
    窗口动态：因果链延续（与上一步共特征）→ 加长档 16；断链 → 回基准 8。
    gini：图像子图样本带 GINI 杂质（精确有理数或 "n/d"），文本步可无。"""
    _load()
    eid = f"e{int(time.time() * 1000)}{len(_ent) % 97}"
    feats = sorted({str(f) for f in feats if f})
    g = str(gini) if gini is not None else None
    hot = _chain_hot(feats)                  # 先判链温（对上一步，不是对自己）
    _ent[eid] = {"text": text, "gini": g, "feats": feats, "ts": int(time.time()),
                 "src": src, "hits": 0}
    _win.append({"id": eid, "ts": _ent[eid]["ts"], "text": text})
    keep = WINDOW_HOT if hot else WINDOW_N                   # 动态窗口
    _win[:] = _win[-keep:]
    for f in feats:
        _inv.setdefault(f, set()).add(eid)
    _save()
    return eid


def index_sample(sg_json, text, src="图像样本"):
    """图像子图样本入第二层：结构特征为键，gini_imp 做熵邻近。"""
    feats = [f"{nd['shape']}@{nd['id']}" for nd in sg_json.get("nodes", [])
             if not nd.get("bg")] + \
            [f"{e['rel']}:{e['a']}-{e['b']}" for e in sg_json.get("edges", [])]
    ginis = [nd.get("gini") for nd in sg_json.get("nodes", []) if not nd.get("bg")]
    return push_step(text, feats, ginis[0] if ginis else None, src=src)


def window():
    """第一层：最近链（有序——因果主线的连续步骤）。"""
    _load()
    return [w["text"] for w in _win]


def recall(feats, gini=None, k=REL_TOP, exclude_src=("会话",)):
    """第二层：全局关联捞回——动态可变三件套：
      · 相关度 = (特征交集 + GINI 邻近) × 贬值 × 复活，全精确有理数；
      · 贬值：老账按小时衰减 1/(1+时龄)——过期经验自己沉底；
      · 复活：被捞回一次 hits+1，常用品加分——常用账浮上来；
      · 自适应阈值：只留 ≥ 最优分 3/5 的（动态裁噪，不是死条数）。
    不限时间（100 步前/上次会话一样捞）；exclude_src 排会话回声。"""
    _load()
    feats = {str(f) for f in feats if f}
    g = Fraction(gini) if gini is not None else None
    now = int(time.time())
    scored = []
    for f in feats:
        for eid in _inv.get(f, ()):
            e = _ent.get(eid)
            if not e or e.get("src") in exclude_src:
                continue
            inter = len(set(e.get("feats", [])) & feats)
            if inter == 0:
                continue
            s = Fraction(inter)
            if g is not None and e.get("gini"):
                try:
                    s += 1 - min(abs(Fraction(e["gini"]) - g), Fraction(1))
                except Exception:
                    pass
            age = Fraction(max(0, now - e.get("ts", now)), 3600)
            decay = 1 / (1 + age)                          # 贬值
            act = 1 + Fraction(e.get("hits", 0), 10)       # 复活
            scored.append((s * decay * act, eid, e["text"]))
    scored.sort(key=lambda x: (-x[0], x[1]))       # 稳定：同分按入账序（老账优先）
    out, seen = [], set()
    floor = (scored[0][0] * REL_FLOOR) if scored else None
    for s, eid, text in scored:
        if floor is not None and s < floor:
            break                                  # 自适应裁噪
        if eid in seen:
            continue
        seen.add(eid)
        out.append(([s, eid], text))
        _ent[eid]["hits"] = _ent[eid].get("hits", 0) + 1   # 捞回=复活
        if len(out) >= k:
            break
    if out:
        _save()
    return out


def stats():
    _load()
    return {"窗口步数": len(_win), "索引条目": len(_ent), "特征数": len(_inv)}


if __name__ == "__main__":
    print("== 动态记忆调度：五题（判据考前冻结） ==")
    import tempfile
    PATH = tempfile.mktemp(suffix=".json")      # 考卷用临时账，不碰真账
    ok = []

    # 1) 窗口链式：推 12 步（互不相关），窗口留基准 8 步且有序
    for i in range(12):
        push_step(f"步{i}", [f"词{i % 3}"], src="考卷")
    w = window()
    ok.append(len(w) == 8 and w[0] == "步4" and w[-1] == "步11")
    print(f"【第1题】推 12 步（断链）→ 窗口基准 {len(w)} 步，链头={w[0]} 链尾={w[-1]}（顺序保留）")

    # 2) 全局索引：滑出窗口的『步0』照样捞得回（独立于时间链）
    hits = recall(["词0"])
    ok.append(any("步0" in t for _s, t in hits))
    print(f"【第2题】步0 早滑出窗口，全局索引照样捞回：{[t for _s, t in hits][:2]}")

    # 3) GINI 邻近加权：同特征两条，熵近的排前
    push_step("甲样本", ["环"], gini=Fraction(1, 10), src="考卷")
    push_step("乙样本", ["环"], gini=Fraction(9, 10), src="考卷")
    hits = recall(["环"], gini=Fraction(2, 10))
    order = [t for _s, t in hits if t in ("甲样本", "乙样本")]
    ok.append(order == ["甲样本", "乙样本"])
    print(f"【第3题】GINI 邻近：当前熵 1/10 → {order}（熵近的甲在前）")

    # 4) 动态窗口：因果链延续（连步共享特征）→ 自动加长档
    PATH = tempfile.mktemp(suffix=".json")
    for i in range(12):
        push_step(f"连步{i}", ["链词"], src="考卷")   # 每步与上一步共特征 → 链热
    ok.append(len(window()) == WINDOW_HOT)
    print(f"【第4题】因果链延续（12 步同主题）→ 窗口自动加长到 {len(window())}（基准 8）")

    # 5) 自适应裁噪 + 复活：低分账被阈值裁掉；被捞回的账复活加分
    PATH = tempfile.mktemp(suffix=".json")
    push_step("强相关", ["主题词", "次词"], src="经验")
    push_step("弱相关", ["次词"], src="经验")
    texts1 = [t for _s, t in recall(["主题词", "次词"])]
    cut = "弱相关" not in texts1 and "强相关" in texts1
    recall(["主题词", "次词"])                        # 再捞两次 → 复活加分
    recall(["主题词", "次词"])
    _load()
    strong_hits = next(e["hits"] for e in _ent.values() if e["text"] == "强相关")
    ok.append(cut and strong_hits >= 3)
    print(f"【第5题】自适应裁噪：弱相关（分1 < 最优2×3/5）被裁 {cut}；"
          f"复活加分：强相关被捞回 {strong_hits} 次（在案）")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/5 ==")
    print("PASS 5/5" if n == 5 else "FAIL")
