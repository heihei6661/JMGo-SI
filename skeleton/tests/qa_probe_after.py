"""qa_probe_after.py —— 同一批 10 题，新管线串行复测（单请求 90s），逐条落盘。
对照 tests/qa_probe_10.py 的旧结果，用于判读「是否还脱离意图/任务」。"""
import json
import time
import urllib.request

BASE = "http://127.0.0.1:8000"
OUT = "/tmp/qa10_after.jsonl"

CASES = [
    ("多条件任务规划",
     "我下个月要考PMP，白天上班，工作日晚上只有两小时，周末能全天，帮我排一个四周的备考计划，重点补弱项。", ""),
    ("因果链",
     "为什么珠三角能形成完整的制造业供应链，而很多内陆城市做不到？", ""),
    ("判断题",
     "“每天喝八杯水”这个说法有科学依据吗？", ""),
    ("列举+约束",
     "给我三个能降低家庭电费的办法，每个说清楚省的是哪部分电，不要推荐需要花大钱改造的。", ""),
    ("预测",
     "如果明年新能源车购置税减免取消，10到20万价位的车销量会怎么变？", ""),
    ("数据/统计",
     "2024年中国出生人口是多少？和2016年相比下降了多少？", ""),
    ("冷门实体",
     "鄂温克族的驯鹿文化是怎么形成的？", ""),
    ("超长复合决策",
     "我机械专业毕业两年，在国企做设备维护月薪7000，现在有个创业公司的产品助理offer月薪9000但不稳定，"
     "家里希望我考公。帮我分析该不该跳槽，并说说未来三年怎么走。", ""),
    ("模糊口语+风险",
     "我朋友说有个项目投一万块三个月能翻倍，这玩意儿靠谱吗？", ""),
    ("带引用延伸",
     "那大概要多久才能入门？", "怎么学数据分析"),
]

open(OUT, "w").close()
for tag, text, quote in CASES:
    body = json.dumps({"text": text, "quote": quote}, ensure_ascii=False).encode()
    req = urllib.request.Request(BASE + "/api/chat", data=body,
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            d = json.loads(r.read().decode())
    except Exception as e:
        d = {"error": f"{type(e).__name__}: {e}"}
    rec = {"tag": tag, "text": text, "quote": quote, "sec": round(time.time() - t0, 1),
           "answer": d.get("answer", ""), "reason": d.get("reason", ""),
           "source": d.get("source"), "error": d.get("error")}
    with open(OUT, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"[{tag}] {rec['sec']}s -> {(rec['answer'] or rec['error'])[:160]}", flush=True)
