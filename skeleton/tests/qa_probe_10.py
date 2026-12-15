"""qa_probe_10.py —— 10 道较难的真实用户问题，打 /api/chat，落盘供人工判读。

不作断言、不进回归；只是「体检」脚本。
用法：python3 tests/qa_probe_10.py [out.json]
"""
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

BASE = "http://127.0.0.1:8000"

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


def call(case):
    tag, text, quote = case
    body = json.dumps({"text": text, "quote": quote}, ensure_ascii=False).encode()
    req = urllib.request.Request(BASE + "/api/chat", data=body,
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            data = json.loads(r.read().decode())
    except Exception as e:
        data = {"error": f"{type(e).__name__}: {e}"}
    dt = round(time.time() - t0, 1)
    return {"tag": tag, "text": text, "quote": quote,
            "sec": dt, "answer": data.get("answer") or "",
            "reason": data.get("reason") or "",
            "source": data.get("source"), "error": data.get("error")}


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "/tmp/qa10.json"
    with ThreadPoolExecutor(max_workers=3) as ex:
        rows = list(ex.map(call, CASES))
    json.dump(rows, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for r in rows:
        print("=" * 70)
        print(f"[{r['tag']}] {r['sec']}s  引用={r['quote'] or '-'}  source={r['source']}")
        print("Q:", r["text"])
        print("A:", (r["answer"] or r["error"]).strip())
        print()


if __name__ == "__main__":
    main()
