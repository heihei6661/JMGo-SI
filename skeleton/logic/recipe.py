# -*- coding: utf-8 -*-
"""recipe.py —— 「这道菜怎么做」：取真菜谱，不拿通用框架冒充步骤。

为什么单独一层：
  通用方法题会套「① 明确目标 ② 按顺序执行 ③ 验证调整」的框架；
  但「红烧肉怎么做」要的是用料和具体步骤，框架等于没答。

做法：
  · 认出「菜名 + 怎么做/做法/菜谱/如何做」；
  · 搜菜谱站（美食天下/下厨房/搜狐/知乎），优先结构化页面；
  · 抓正文，解析「用料 + 步骤」；
  · 取不到就明说，不用通用框架糊弄。

边界：只读网页文本，不执行烹饪建议的安全审查；来源随答案标注。
"""
import re

DISH_RE = re.compile(r"(.{1,12}?)(?:怎么做|的做法|如何做|怎么烧|怎么炒|"
                     r"怎么炖|做法|菜谱)")
STOP_WORDS = ("怎么做", "的做法", "如何做", "怎么烧", "怎么炒", "怎么炖",
              "做法", "菜谱", "步骤", "教程")
GOOD_DOMAINS = ("meishichina.com", "xiachufang.com", "sohu.com",
                "zhihu.com", "baike.com")
STEP_VERBS = ("切", "煮", "焯", "捞", "炒", "煸", "煎", "放", "加", "倒",
              "焖", "炖", "烧", "收汁", "出锅", "调", "腌", "洗", "控",
              "注入", "盖", "翻", "盛", "撒", "淋", "蒸", "炸")
BAD_LINE = ("转载", "版权", "本菜谱", "最受欢迎", "美食天下", "ICP", "公网安备",
            "下载", "客户端", "登录", "注册", "广告", "相关推荐")


def dish_of(text):
    t = str(text or "").strip()
    m = DISH_RE.search(t)
    if not m:
        return ""
    d = m.group(1).strip("，,。.！!？? 　的")
    for w in ("请问", "帮我查一下", "帮我", "查一下", "教我做", "教教我"):
        if d.startswith(w):
            d = d[len(w):]
    return d.strip()


def is_recipe_question(text):
    t = str(text or "")
    if not t:
        return False
    if not re.search(r"怎么做|的做法|如何做|怎么烧|怎么炒|怎么炖|菜谱", t):
        return False
    d = dish_of(t)
    return bool(d) and len(d) <= 12 and d not in STOP_WORDS


def _ingredients(lines, upto):
    """找“用料”行：优先带单位（克/毫升/适量/片/段）且用顿号分隔的短行。

    菜谱站的正文开头常有一大段“这道菜各家做法不同…”的散文，
    里面也会出现油/盐/肉等字；不能按关键词命中就当成用料。
    """
    best, score = "", 0
    units = ("克", "毫升", "适量", "少许", "勺", "片", "段", "瓣", "个", "根")
    for ln in lines[:upto]:
        s = str(ln or "").strip()
        if not (4 <= len(s) <= 90):
            continue
        if any(b in s for b in BAD_LINE):
            continue
        u = sum(1 for m in units if m in s)
        if s.count("。") >= 2:                       # 多句散文，不是用料表
            continue
        if s.count("。") >= 1 and len(s) > 40 and u < 2:
            continue
        sep = ("、" in s) or ("，" in s) or ("," in s)
        if u < 2 or not sep:
            continue
        sc = u * 2 + (3 if "、" in s else 0) - len(s) / 200.0
        if sc > score:
            best, score = s, sc
    return best


def parse(lines, dish=""):
    """→ {"title","ingredients","steps"} 或 None。"""
    rows = [str(x or "").strip() for x in (lines or []) if str(x or "").strip()]
    if not rows:
        return None
    title = rows[0].split("_")[0].strip()
    start = 0
    for i, s in enumerate(rows[:20]):
        if ("做法步骤" in s or s in ("做法", "步骤", "制作步骤")
                or ("步骤" in s and len(s) <= 12)):
            start = i + 1
            break
    # 有的站把用料放在「做法步骤」标题之后，所以往后多看几行
    upto = min(len(rows), (start or 0) + 4) if start else min(20, len(rows))
    ings = _ingredients(rows, upto)
    steps = []
    for s in rows[start:]:
        if any(b in s for b in BAD_LINE):
            if steps:
                break
            continue
        if s.startswith(("特点", "小贴士", "注意事项", "提示")):
            if steps:
                break
            continue
        if not (6 <= len(s) <= 120):
            continue
        if any(v in s for v in STEP_VERBS) or re.match(r"^[0-9一二三四五六七八九十]+[、.．]", s):
            if s not in steps:
                steps.append(s)
        if len(steps) >= 8:
            break
    if not steps:
        return None
    return {"title": title, "ingredients": ings, "steps": steps}


def _format(dish, p, source=""):
    out = [f"{dish or p['title']}的具体做法："]
    if p.get("ingredients"):
        out.append("用料：" + p["ingredients"])
    for i, s in enumerate(p["steps"][:8], 1):
        out.append(f"{i}) {s}")
    if source:
        out.append(f"（来源：{source}）")
    return "\n".join(out)


def answer(text, search=None, fetch=None, limit=3):
    """→ {"answer","kind","source"} 或 None（不是菜谱问题）。"""
    if not is_recipe_question(text):
        return None
    dish = dish_of(text)
    try:
        import autolearn as AL
        import anti_bot as AB
    except Exception:
        return None
    search = search or (lambda q: AL.web_search(q, n=8, budget=25))
    fetch = fetch or (lambda u: AB.fetch(u, max_lines=120)[0])

    try:
        rows, _ = search(f"{dish} 做法 步骤")
    except Exception:
        rows = []
    urls = []
    for t, _d, u in (rows or []):
        if not u:
            continue
        if any(d in u for d in GOOD_DOMAINS):
            urls.append((u, t))
    # 菜谱站优先；没有就试前几条通用结果
    if not urls:
        urls = [(u, t) for t, _d, u in (rows or []) if u][:limit]

    for u, _t in urls[:limit]:
        try:
            lines = fetch(u)
        except Exception:
            continue
        p = parse(lines, dish)
        if p:
            src = re.sub(r"^https?://(www\.)?", "", u).split("/")[0]
            return {"answer": _format(dish, p, src), "kind": "菜谱", "source": u}

    return {"answer": (f"没取到「{dish}」的具体菜谱（来源没应答）。"
                       "我不拿通用框架冒充做法；稍后再问我一次。"),
            "kind": "菜谱未取到"}


def demonstrate():
    print("== 菜谱：十题（判据考前冻结） ==")
    ok = []
    ok.append(dish_of("红烧肉怎么做") == "红烧肉")
    ok.append(dish_of("请问糖醋排骨的做法") == "糖醋排骨")
    ok.append(is_recipe_question("红烧肉怎么做"))
    ok.append(not is_recipe_question("红烧肉是什么"))
    print("① 识别/抽菜名 → 红烧肉 / 糖醋排骨；非做法题=False")

    lines = [
        "红烧肉的做法_传统红烧肉_菜谱_美食天下",
        "五花肉800克、八角15克、香叶1片、葱段50克、姜片30克、"
        "白砂糖20克、盐适量、酱油25克、黄酒30克、冰糖25克、花生油15克。",
        "红烧肉的做法步骤",
        "先把五花肉切成2.5厘米见方的块儿。",
        "水开后把肉块儿煮5分钟。",
        "捞出，控净水份备用。",
        "炒锅上火倒入少许油，煸香八角。",
        "放入肉块煸炒，烹入黄酒，加酱油。",
        "注入开水，放葱姜，小火焖煮30分钟。",
        "旺火收汁，出锅。",
        "特点：色泽红亮、肥而不腻。",
        "本菜谱为作者发布，禁止转载。",
    ]
    p = parse(lines, "红烧肉")
    ok.append(p and "五花肉" in p["ingredients"])
    ok.append(p and len(p["steps"]) >= 5 and "切" in p["steps"][0])
    ok.append(p and all("特点" not in s and "转载" not in s for s in p["steps"]))
    print(f"② 解析 → 用料含五花肉；步骤 {len(p['steps']) if p else 0} 条；广告/特点已剔除")

    fake_rows = [("红烧肉的做法", "", "https://home.meishichina.com/recipe-7465.html")]
    r = answer("红烧肉怎么做",
               search=lambda q: (fake_rows, {}),
               fetch=lambda u: lines)
    ok.append(r and "用料" in r["answer"] and "1)" in r["answer"]
              and "五花肉" in r["answer"])
    print(f"③ 成答 → {r['answer'].splitlines()[0]}…")

    r2 = answer("红烧肉怎么做",
                search=lambda q: ([], {}), fetch=lambda u: [])
    ok.append(r2 and "没取到" in r2["answer"] and "通用框架" in r2["answer"])
    print(f"④ 失败 → {r2['answer']}")

    ok.append(answer("红烧肉是什么") is None)
    print("⑤ 非菜谱 → None")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
