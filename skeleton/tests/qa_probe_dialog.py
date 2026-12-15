"""qa_probe_dialog.py —— 15 组题（单轮 + 穿插多轮），用于体检「意图/槽位/防污染」。

每组一个 session；组内按顺序发，观察上下文是否承接、是否串台。
只落盘 + 打印，不作断言（判读靠人）；供修复后对照复测。
"""
import json
import time
import urllib.request

BASE = "http://127.0.0.1:8000"
OUT = "/tmp/qa15_dialog.jsonl"

CASES = [
    ("事实-年度", ["2024年中国出生人口是多少？"]),
    ("因果", ["为什么北方供暖季雾霾更重？"]),
    ("判断", ["隔夜水不能喝是真的吗？"]),
    ("列举+约束", ["给我三个不花钱的减压办法，别推荐需要买东西的。"]),
    ("预测", ["如果明年房贷利率再降0.5个百分点，一线城市房价会怎么走？"]),
    ("冷门实体", ["福建蟳埔女的簪花围是怎么来的？"]),
    ("数据对比", ["中国和印度2024年人口差多少？"]),
    ("模糊口语+风险", ["我同事说买黄金半年能稳赚20%，靠谱吗？"]),
    ("推荐换城+追问", ["成都哪家火锅店好？", "那重庆呢？", "人均多少？"]),
    ("方法追问", ["怎么学Python？", "那要多久？", "每天两小时呢？"]),
    ("天气链", ["杭州天气怎么样？", "会下雨吗？", "我说的杭州。", "那上海呢？"]),
    ("判断链", ["苹果是水果吗？", "那香蕉呢？", "那番茄呢？"]),
    ("汇率换币+金额", ["美元兑人民币汇率是多少？", "那日元呢？", "一百美元换多少人民币？"]),
    ("引用延伸", ["那入门要多久？", "怎么学数据分析"]),
    ("话题切换防污染", ["成都有哪些景点？", "那天气怎么样？", "怎么学摄影？", "那要多久？"]),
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
    sid = "qa15_" + name
    quote = ""
    if name == "引用延伸":
        quote = turns[1]
        turns = turns[:1]
    print("=" * 78)
    print(f"## {name}  (session={sid})")
    for q in turns:
        r = ask(q, sid, quote=quote)
        r.update({"case": name, "q": q, "quote": quote, "session": sid})
        with open(OUT, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        tags = [l for l in (r["reason"] or "").splitlines()
                if any(k in l for k in ("任务类型", "省略还原", "承接主体"))]
        print(f"  Q: {q}")
        print(f"  A({r['sec']}s): {(r['answer'] or r['error'])[:150]}")
        for t in tags[:2]:
            print(f"     {t[:110]}")
