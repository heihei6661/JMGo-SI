"""qa_probe_dialog2.py —— 第二批 15 组题（不同类型 + 穿插多轮）。

用途：体检输出质量，供人工判读；答案落盘 /tmp/qa15b.jsonl。
"""
import json
import time
import urllib.request

BASE = "http://127.0.0.1:8000"
OUT = "/tmp/qa15b.jsonl"

CASES = [
    ("定义+换题", ["什么是碳中和？", "那碳达峰呢？", "两者有什么区别？"]),
    ("数值+对比", ["2024年中国GDP是多少？", "那美国呢？", "差多少？"]),
    ("事实+追问", ["珠穆朗玛峰最新高度是多少？", "什么时候测的？"]),
    ("判断+多轮", ["隔夜菜会致癌吗？", "那反复烧开的水呢？"]),
    ("方法+约束", ["零基础怎么学游泳？", "每周两次够吗？", "要多久？"]),
    ("推荐+换城", ["杭州适合周末去的博物馆？", "那苏州呢？", "要预约吗？"]),
    ("因果", ["为什么高铁轨道要铺碎石？"]),
    ("预测", ["如果油价再涨20%，航空票价会怎么变？"]),
    ("列举+约束", ["给我三个适合上班族的通勤运动，不要器械。"]),
    ("冷门实体", ["泉州提线木偶戏是怎么起源的？"]),
    ("风险承诺", ["朋友推荐年化15%的养老理财，说保本，靠谱吗？"]),
    ("引用延伸", ["那基础差怎么办？", "怎么准备考研数学？"]),
    ("话题切换防污染", ["上海有哪些免费公园？", "那天气怎么样？", "怎么学摄影？", "那要多久？"]),
    ("数据对比", ["中国和印度2024年GDP差多少？"]),
    ("换槽+纠正", ["北京到上海高铁多久？", "那飞机呢？", "我说的高铁。"]),
]


def ask(text, session, quote=""):
    body = json.dumps({"text": text, "session": session, "quote": quote},
                      ensure_ascii=False).encode()
    req = urllib.request.Request(BASE + "/api/chat", data=body,
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            d = json.loads(r.read().decode())
    except Exception as e:
        d = {"error": f"{type(e).__name__}: {e}"}
    return {"sec": round(time.time() - t0, 1),
            "answer": d.get("answer", ""), "reason": d.get("reason", ""),
            "error": d.get("error")}


open(OUT, "w").close()
for name, turns in CASES:
    sid = "qa15b_" + name
    quote = ""
    if name == "引用延伸":
        quote = turns[1]
        turns = turns[:1]
    print("=" * 80)
    print(f"## {name}")
    for q in turns:
        r = ask(q, sid, quote=quote)
        r.update({"case": name, "q": q, "quote": quote})
        with open(OUT, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        tags = [l for l in (r["reason"] or "").splitlines()
                if any(k in l for k in ("任务类型", "省略还原", "承接主体", "检索通道"))]
        print(f"  Q: {q}")
        print(f"  A({r['sec']}s): {(r['answer'] or r['error']).strip()[:400]}")
        for t in tags[:2]:
            print(f"     {t[:120]}")
