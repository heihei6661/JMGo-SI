"""qa_probe_slow.py —— 同一批题串行复测（单请求 600s），逐条落盘，看真实收敛时间与最终答案。"""
import json
import time
import urllib.request

BASE = "http://127.0.0.1:8000"
OUT = "/tmp/qa10_slow.jsonl"

CASES = [
    ("多条件任务规划",
     "我下个月要考PMP，白天上班，工作日晚上只有两小时，周末能全天，帮我排一个四周的备考计划，重点补弱项。", ""),
    ("因果链",
     "为什么珠三角能形成完整的制造业供应链，而很多内陆城市做不到？", ""),
    ("列举+约束",
     "给我三个能降低家庭电费的办法，每个说清楚省的是哪部分电，不要推荐需要花大钱改造的。", ""),
    ("预测",
     "如果明年新能源车购置税减免取消，10到20万价位的车销量会怎么变？", ""),
    ("数据/统计",
     "2024年中国出生人口是多少？和2016年相比下降了多少？", ""),
    ("超长复合决策",
     "我机械专业毕业两年，在国企做设备维护月薪7000，现在有个创业公司的产品助理offer月薪9000但不稳定，"
     "家里希望我考公。帮我分析该不该跳槽，并说说未来三年怎么走。", ""),
    ("带引用延伸",
     "那大概要多久才能入门？", "怎么学数据分析"),
]

for tag, text, quote in CASES:
    body = json.dumps({"text": text, "quote": quote}, ensure_ascii=False).encode()
    req = urllib.request.Request(BASE + "/api/chat", data=body,
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            d = json.loads(r.read().decode())
    except Exception as e:
        d = {"error": f"{type(e).__name__}: {e}"}
    rec = {"tag": tag, "text": text, "quote": quote, "sec": round(time.time() - t0, 1),
           "answer": d.get("answer", ""), "reason": d.get("reason", ""),
           "source": d.get("source"), "error": d.get("error")}
    with open(OUT, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"[{tag}] {rec['sec']}s -> {(rec['answer'] or rec['error'])[:120]}", flush=True)
