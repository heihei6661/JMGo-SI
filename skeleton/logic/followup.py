"""
followup.py —— 追问的「角色槽位」解析（由问句自己推槽位，不枚举问题类型）。

元认知口径：
  · 不预设「路线/定义/指标/推荐/判断/方法」这些类型，也不维护交通/品类/指标词表；
  · 对每个问句，先按**疑问算子**推它要哪些角色槽：
      谁/什么（ENTITY/SUBJECT）、地点（PLACE）、时间（TIME）、数量（NUM）、
      度量（MEASURE）、谓语（PRED）、问法（ASK）；
  · 追问只做两件事：用同角色新内容替换旧槽；或只换问法/补约束（补槽）；
  · 重建按角色组合模板，不重排整句，避免病句。

识别只依赖闭类：时间/数字/疑问算子/系词/地名账/句法主体——不是主题词表。
"""
import re

# 疑问算子（闭类；长词优先）
_ASKS = (
    ("什么是", r"什么是|什么叫"),
    ("是多少", r"是多少|有多少|是多高|多高|多长|多少"),
    ("什么时候", r"什么时候|啥时候|何时"),
    ("多久", r"多久|多长时间|几小时"),
    ("差多少", r"差多少|相差多少|差距"),
    ("哪家", r"哪家|哪些|哪个|哪座"),
    ("怎么", r"怎么|如何|怎样"),
    ("为什么", r"为什么|为何"),
    ("够吗", r"够吗|够不够|行不行"),
    ("吗", r"吗|么"),
)
_ASK_RE = re.compile("|".join(f"(?:{p})" for _, p in _ASKS))
_TIME_RE = re.compile(r"(?:20\d{2}年|\d{1,2}月|\d{1,2}日|今年|去年|明年)")
_NUM_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:万亿|亿|万|千|%|元|美元|港元|欧元|日元|"
                     r"人|次|小时|分钟|岁|公里|米|天|周|个月|点)")
_NEG = set("的了吗呢吧啊呀嘛")


def _clean(q):
    return (q or "").strip().strip("？?。！! ")


def _st():
    try:
        import intent
        return intent._ST
    except Exception:
        return None


def _geo(s):
    try:
        import intent
        return intent._geo_anchor(s or "")
    except Exception:
        return None


def _subs(q):
    st = _st()
    if not st:
        return []
    try:
        return [x for x in st.subconcepts(q) if len(x) >= 2 and x not in _NEG]
    except Exception:
        return []


def _find_ask(q):
    ms = list(_ASK_RE.finditer(q))
    if not ms:
        return None, None
    for m in reversed(ms):
        if m.group(0) in ("吗", "么") and m.end() >= len(q) - 1:
            return "吗", m
    return ms[0].group(0), ms[0]


def _span(q, text, after=0):
    i = q.find(text, after)
    return (i, i + len(text)) if i >= 0 else None


def _slots(q):
    """按疑问算子推出本轮需要的槽位（dict）。不出现「路线/指标/推荐」这类类型名。"""
    s = _clean(q)
    ask, m = _find_ask(s)
    slots = {"ask": ask}
    t = _TIME_RE.search(s)
    if t:
        slots["time"] = t.group(0)
    n = _NUM_RE.search(s)
    if n:
        slots["num"] = n.group(0).strip()
    subs = _subs(s)
    # 主体/对象：句法主体优先；没有就用最后一个内容块
    subj = None
    st = _st()
    if st:
        try:
            subj = st.subject_of(s)
        except Exception:
            subj = None
    if ask == "什么是" and m:
        target = s[m.end():].strip(" 的，,")
        if target:
            slots["entity"] = target
            return slots
    if ask == "吗":
        mm = re.match(r"^(.+?)(会|是|能|属于|可以|要|需要)(.+?)(?:吗|么)$", s)
        if mm:
            slots["subject"] = mm.group(1)
            slots["pred"] = mm.group(2) + mm.group(3)
            return slots
    if ask in ("是多少", "差多少"):
        pre = (s[:m.start()] if m else s).strip()
        if pre:
            slots["subject"] = pre
            _g = _geo(pre)
            if _g:
                slots["entity"] = _g
            _mm = re.search(r"([A-Za-z]{2,8})$", pre)   # GDP/CPI 这类拉丁度量
            if _mm:
                slots["measure"] = _mm.group(1)
                # 主体 = 去掉时间与度量后的部分（不依赖地名账，国家/地区都能取）
                _ent = pre
                if slots.get("time"):
                    _ent = _ent.replace(slots["time"], "", 1)
                _ent = _ent.replace(_mm.group(1), "", 1).strip(" 的")
                if _ent:
                    slots["entity"] = _ent
            return slots
    if ask == "多久":
        mm = re.match(r"^(.+?)到(.+?)(多久|多长时间|几小时)$", s)
        if mm:
            slots["origin"] = mm.group(1)
            tail = mm.group(2)
            # 目的地 = tail 里最长的真地名；剩下的是交通方式（不维护交通词表）
            dest, mode = tail, ""
            for L in range(len(tail), 1, -1):
                if _geo(tail[:L]) == tail[:L]:
                    dest, mode = tail[:L], tail[L:]
                    break
            slots["dest"] = dest
            if mode:
                slots["mode"] = mode
            return slots
    # 兜底：主体 + 地点 + 类别（最后一个内容块）
    if subj:
        slots["subject"] = re.sub(r"(每天|每周|一周|一天).*$", "", subj).strip() or subj
    place = next((x for x in subs if _geo(x)), None)
    if place:
        slots["place"] = place
    cat = [x for x in subs if x not in (place, slots.get("time"), slots.get("num"))]
    if cat:
        slots["category"] = cat[-1]
    return slots


def frame(q):
    slots = _slots(q)
    if not slots or (len(slots) <= 1 and not slots.get("ask")):
        return None
    s = _clean(q)
    spans = {}
    for key in ("entity", "subject", "place", "category", "measure",
                "origin", "dest", "mode", "time", "num"):
        val = slots.get(key)
        if not val:
            continue
        i = s.find(val)
        if i >= 0:
            spans[key] = (i, i + len(val))
    slots["q"] = q
    slots["q0"] = s
    slots["spans"] = spans
    slots["reps"] = {}
    return slots


def _apply(fr, reps):
    """把替换按原字符区间套回去（倒序替换，保持其它区间有效）。"""
    q = fr.get("q0") or fr.get("q") or ""
    spans = fr.get("spans") or {}
    for key, (a, b) in sorted(spans.items(), key=lambda kv: -kv[1][0]):
        if key in reps:
            q = q[:a] + reps[key] + q[b:]
    return q


def build(fr):
    """内容槽替换：按原句字符区间替换（保序）；没有可替换槽时再组合。"""
    reps = fr.get("reps") or {}
    if reps:
        return _apply(fr, reps)
    a = fr.get("ask") or ""
    base = (fr.get("entity") or (fr.get("place", "") + fr.get("category", ""))
            or fr.get("subject") or "")
    if fr.get("origin") and fr.get("dest"):
        return f"{fr['origin']}到{fr['dest']}{fr.get('mode') or ''}{a or '多久'}"
    if fr.get("subject") and fr.get("pred"):
        return f"{fr['subject']}{fr['pred']}{a or ''}"
    if fr.get("measure"):
        return f"{base}{fr['measure']}{a or '是多少'}"
    return f"{base}{a}" if base else (fr.get("q") or "")


_YEAR_ONLY = re.compile(r"^(?:(?:19|20)\d{2}年?|今年|去年|明年|前年|后年)$")


def _classify(text):
    if _YEAR_ONLY.match((text or "").strip()):
        return "time"
    if _geo(text):
        return "place"
    if _NUM_RE.fullmatch(text or ""):
        return "num"
    return "value"


def resolve(q, slots_ctx):
    """按角色替换/补槽，返回重建问句；识别不了 → None。"""
    fr = (slots_ctx or {}).get("_frame")
    if not fr:
        return None
    s = _clean(q)

    # 选择追问：哪个离地铁最近 -> 上一轮对象 + 本句（限定在上一轮清单里选）
    _mwh = re.match(r"^(哪个|哪家|哪座|哪款|哪一位)(.+)$", s)
    if _mwh and slots_ctx.get("_prev_topic"):
        return f"{slots_ctx['_prev_topic']}{s}"

    # 指代追问：它全长多少公里 -> 上一轮主体 + 本句谓词
    mpro = re.match(r"^(?:它|他|她|该|这个|那个)(.+)$", s)
    if mpro:
        anchor = (slots_ctx.get("_prev_topic") or slots_ctx.get("_prev_anchor")
                  or fr.get("subject") or fr.get("entity"))
        if anchor:
            return f"{anchor}{mpro.group(1)}"

    # 对比换边：和美国比呢 -> 上一轮 A 与 B 的指标对比
    mcp = re.fullmatch(r"(?:那)?(?:和|与|跟)(.{2,12}?)(?:比|相比)"
                       r"(?:呢|怎么样|如何)?[？?]?", s)
    if mcp:
        _B = mcp.group(1).strip()
        _A = (fr.get("entity") or fr.get("subject") or "")
        _A = re.sub(r"^(?:19|20)\d{2}年?", "", _A).strip(" 的")
        _M = fr.get("measure") or ""
        _T = fr.get("time") or ""
        if _A and _B and _A != _B:
            return f"{_T}{_A}和{_B}{_M}对比"

    # 两者区别（用最近两个对象）
    if re.search(r"(两者|二者|两个).{0,4}(区别|差别|不同)", s):
        _ts = (slots_ctx or {}).get("_def_targets") or []
        if len(_ts) >= 2:
            return f"{_ts[-2]}和{_ts[-1]}的区别"

    # ① 约束/频次追问（每天两小时 / 每周两次够吗）——先于纯换槽，别被当成换主体
    base0 = (fr.get("subject") or fr.get("entity")
             or (fr.get("place", "") + fr.get("category", "")) or "")
    mcon = re.fullmatch(r"(?:那)?\s*((?:每天|每周|一周|一天)\s*"
                        r"[0-9一二两三四五六七八九十半]+\s*(?:次|小时|个?钟头|公里)?)"
                        r"(?:够吗|够不够|行吗|呢)?", s)
    if mcon:
        if re.search(r"够|行", s):
            return f"{base0}{mcon.group(1)}够吗"
        if fr.get("ask") in ("多久", "要多久"):
            return f"{base0}{mcon.group(1)}要多久"
        return f"{base0}{mcon.group(1)}"

    # ② 纯换槽：那X呢 / X / 我说的X
    m = re.fullmatch(r"(?:那|还有|再|我说的|我说的是|我指的是)?\s*"
                     r"([\u4e00-\u9fffA-Za-z0-9]{2,10}?)(?:呢|的)?", s)
    if m:
        new = m.group(1)
        bad = re.search(r"(吗|够|要|多久|什么时候|差多少|多少|怎么|几|行|什么|区别|差别|两者)", new)
        if not bad:
            role = _classify(new)
            keys = list((fr.get("spans") or {}).keys())
            key = None
            if role == "time" and "time" in keys:
                key = "time"              # 换年份，不换主体
            elif role == "place" and "place" in keys:
                key = "place"
            elif "entity" in keys and (role in ("place", "entity", "value")):
                key = "entity"
            elif role == "entity" or role == "value":
                for k in ("subject", "mode", "category"):
                    if k in keys:
                        key = k
                        break
            elif role == "num" and "num" in keys:
                key = "num"
            if not key:
                for k in ("entity", "subject", "mode", "category", "place"):
                    if k in keys:
                        key = k
                        break
            if not key:
                return None
            f2 = dict(fr)
            f2["reps"] = dict(fr.get("reps") or {})
            f2["reps"][key] = new
            slots_ctx["_frame"] = f2
            return build(f2)

    # ② 只换问法/补谓语/加约束
    base = (fr.get("subject") or fr.get("entity")
            or (fr.get("place", "") + fr.get("category", ""))
            or (f"{fr['origin']}到{fr.get('dest')}" if fr.get("origin") else "")
            or "")
    measure = fr.get("measure") or ""

    if re.search(r"什么时候", s):
        verb = re.sub(r".*什么时候|的.*$|？|\\?", "", s).strip(" 的") or "测"
        f2 = dict(fr)
        # 把原问法区间换成「是什么时候X的」；原句没有问法就在末尾补
        ask = fr.get("ask")
        if ask:
            i = (fr.get("q0") or "").find(ask)
            if i >= 0:
                q0 = fr["q0"]
                return q0[:i] + f"是什么时候{verb}的" + q0[i + len(ask):]
        return f"{base}{measure}是什么时候{verb}的"

    if re.search(r"差多少|相差多少|差距", s):
        hist = (slots_ctx or {}).get("_topic_hist") or [base]
        if len(hist) >= 2 and hist[-1] != hist[-2]:
            if measure:
                return f"{hist[-2]}和{hist[-1]}的{measure}差多少"
            return f"{hist[-2]}和{hist[-1]}差多少"
        return None

    m2 = re.fullmatch(r"(?:那)?\s*((?:要|需要|能|可以)[\u4e00-\u9fff]{1,8})(?:吗|么)?", s)
    if m2 and not re.search(r"(多久|多少|什么|哪|怎么)", m2.group(1)):
        return f"{base}{m2.group(1)}吗"

    m3 = re.fullmatch(r"(?:那)?\s*((?:每天|每周|一周|一天)\s*[0-9一二两三四五六七八九十半]+"
                      r"\s*(?:次|小时|个?钟头|公里)?)(?:够吗|够不够|行吗|呢)?", s)
    if m3:
        if re.search(r"够|行", s):
            return f"{base}{m3.group(1)}够吗"
        return f"{base}{m3.group(1)}"

    if re.search(r"多久|多长时间", s):
        fr["ask"] = "要多久"
        return f"{base}要多久"
    return None


def looks_followup(q):
    s = _clean(q)
    if not s or len(s) > 16:
        return False
    if s.startswith(("那", "还有", "再", "我说的")) or s.endswith(("呢", "吗")):
        return True
    return bool(_ASK_RE.search(s) and len(s) <= 12)


if __name__ == "__main__":
    print("== 追问角色槽（不枚举问题类型）：十题 ==")
    ok = []
    ctx = {}

    def run(prev, follow, expect, label):
        ctx["_frame"] = frame(prev)
        r = resolve(follow, ctx)
        ok.append(r == expect)
        print(f"  {label}: {follow!r} → {r!r}（期望 {expect!r}）")
        return r

    run("什么是碳中和？", "那碳达峰呢？", "什么是碳达峰", "定义换对象")
    run("2024年中国GDP是多少？", "那美国呢？", "2024年美国GDP是多少", "指标换主体")
    run("北京到上海高铁多久？", "那飞机呢？", "北京到上海飞机多久", "路线换交通")
    ctx["_frame"] = frame("北京到上海飞机多久？")
    r = resolve("我说的高铁。", ctx)
    ok.append(r == "北京到上海高铁多久")
    print(f"  纠正: '我说的高铁。' → {r!r}")
    run("隔夜菜会致癌吗？", "那反复烧开的水呢？", "反复烧开的水会致癌吗", "判断换对象")
    run("杭州适合周末去的博物馆？", "那苏州呢？", "苏州适合周末去的博物馆", "换城市")
    run("零基础怎么学游泳？", "要多久？", "游泳要多久", "方法问时长")
    run("珠穆朗玛峰最新高度是多少？", "什么时候测的？",
        "珠穆朗玛峰最新高度是什么时候测的", "问测量时间")
    ctx["_frame"] = frame("2024年美国GDP是多少？")
    ctx["_topic_hist"] = ["中国", "美国"]
    r = resolve("差多少？", ctx)
    ok.append(r == "中国和美国的GDP差多少")
    print(f"  差多少: {r!r}")
    ctx["_frame"] = frame("零基础怎么学游泳？")
    r = resolve("每周两次够吗？", ctx)
    ok.append(r == "游泳每周两次够吗")
    print(f"  加约束: {r!r}")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
