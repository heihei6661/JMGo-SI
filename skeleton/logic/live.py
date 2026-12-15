# -*- coding: utf-8 -*-
"""live.py —— 实时天气：先查真数据，查不到就明说，不拿旧数糊弄。

为什么单独一层：
  通用联网链路会把「今天成都是多少度」拆成「今天成都是度」去搜，
  搜不到再"按常理推"——天气这种数不能推，推出来就是编。

做法：
  · 只识别天气/气温类问句，抽出城市；
  · 用 wttr.in 的实时观测（JSON），10 分钟缓存；
  · 成功 → 报温度/体感/天气/湿度；
  · 失败 → 明说「没取到」，绝不拿旧数或常理冒充；
  · 没给城市 → 先问城市，不瞎猜。

边界：只做天气；股票/汇率等实时数据不在这层，查不到同样不许编。
"""
import json
import os
import re
import ssl
import time
import urllib.parse
import urllib.request

CACHE_TTL = 600
_CACHE = {}

WEATHER_WORDS = ("天气", "气温", "温度", "多少度", "几度", "冷不冷", "热不热",
                 "下雨", "下雪", "带伞", "晴天", "阴天", "刮风")
DEF_WORDS = ("什么是", "定义", "概念", "原理", "区别", "为什么", "怎么会", "形成")

# wttr.in 的英文描述 → 中文
_DESC = (
    ("thunder", "雷雨"), ("snow", "雪"), ("sleet", "雨夹雪"),
    ("freezing", "冻雨"), ("heavy rain", "大雨"),
    ("light rain", "小雨"), ("patchy", "零星小雨"), ("drizzle", "小雨"),
    ("rain", "雨"),
    ("fog", "雾"), ("mist", "薄雾"), ("haze", "霾"),
    ("overcast", "阴"), ("cloudy", "多云"), ("partly", "晴间多云"),
    ("sunny", "晴"), ("clear", "晴"),
)

_LEAD = ("请问", "帮我查一下", "帮我查", "查一下", "查查", "今天", "明天",
         "现在", "当前", "这会儿", "的")
_TAIL = "是的有呢啊呀吗"


def _cn_desc(s):
    low = str(s or "").lower()
    for k, v in _DESC:
        if k in low:
            return v
    return str(s or "").strip() or "未知"


def is_weather_question(text):
    t = str(text or "").strip()
    if not t:
        return False
    if any(w in t for w in DEF_WORDS):
        return False
    return any(w in t for w in WEATHER_WORDS)


def city_of(text):
    """从问句里抽城市；抽不出返回空串（调用方先问城市，不猜）。"""
    t = str(text or "").strip()
    m = re.search(r"([\u4e00-\u9fff]{2,10}?)(?:市)?(?:今天|明天|后天|现在|当前|今晚)?"
                  r"(?:的)?(?:会不会|能不能|会|要|需不需要|用不用)?"
                  r"(?:天气|气温|温度|多少度|几度|下雨|下雪|带伞|冷不冷|热不热|晴天|阴天|刮风)", t)
    if not m:
        return ""
    city = m.group(1)
    changed = True
    while changed:
        changed = False
        for w in _LEAD:
            if city.startswith(w):
                city = city[len(w):]
                changed = True
        for ch in _TAIL:
            if city.endswith(ch):
                city = city[:-1]
                changed = True
    return city.strip()


def _ctx():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _fetch_wttr(city, when="now", timeout=8):
    u = ("https://wttr.in/" + urllib.parse.quote(city)
         + "?format=j1&lang=zh")
    req = urllib.request.Request(u, headers={"User-Agent": "curl/8"})
    with urllib.request.urlopen(req, timeout=timeout, context=_ctx()) as r:
        d = json.load(r)
    if when in ("tomorrow", "day_after"):
        days = d.get("weather") or []
        idx = 1 if when == "tomorrow" else 2
        if len(days) <= idx:
            return None
        wd = days[idx]
        hourly = wd.get("hourly") or []
        desc = ""
        if hourly:
            desc = (hourly[min(4, len(hourly) - 1)].get("weatherDesc")
                    or [{}])[0].get("value")
        return {"city": city, "when": when,
                "min": wd.get("mintempC"), "max": wd.get("maxtempC"),
                "desc": _cn_desc(desc)}
    c = (d.get("current_condition") or [{}])[0]
    if not c:
        return None
    return {"city": city, "when": "now",
            "temp": c.get("temp_C"),
            "feels": c.get("FeelsLikeC"),
            "desc": _cn_desc((c.get("weatherDesc") or [{}])[0].get("value")),
            "humidity": c.get("humidity")}


def answer(text, fetch=None, now=None):
    """→ {"answer","kind"} 或 None（不是天气问题）。"""
    if not is_weather_question(text):
        return None
    city = city_of(text)
    if not city:
        return {"answer": "你问哪个城市？把城市名带上，我再查实时天气。",
                "kind": "缺城市"}

    when = "tomorrow" if "明天" in text else ("day_after" if "后天" in text else "now")
    now = int(now if now is not None else time.time())
    key = (city, when)
    hit = _CACHE.get(key)
    if hit and now - hit[0] < CACHE_TTL:
        return {"answer": _format(hit[1]), "kind": "实时天气（缓存）"}

    d = None
    for _attempt in range(2):          # wttr 偶发超时：再试一次
        try:
            d = (fetch or _fetch_wttr)(city, when)
        except TypeError:
            try:
                d = (fetch or _fetch_wttr)(city)
            except Exception:
                d = None
        except Exception:
            d = None
        if d:
            break
    if not d:
        return {"answer": (f"没取到{city}的实时天气（网络没应答）。"
                           "我不拿旧数冒充现在的天气，稍后再问我一次。"),
                "kind": "实时未取到"}
    _CACHE[key] = (now, d)
    return {"answer": _format(d), "kind": "实时天气"}


def _format(d):
    city = d.get("city") or ""
    if d.get("when") in ("tomorrow", "day_after"):
        day = "明天" if d["when"] == "tomorrow" else "后天"
        return (f"{city}{day} {d.get('min')}–{d.get('max')}°C，"
                f"{d.get('desc') or '未知'}。数据来自 wttr.in 预报。")
    temp = d.get("temp")
    feels = d.get("feels")
    desc = d.get("desc") or "未知"
    hum = d.get("humidity")
    line = f"{city}现在 {temp}°C（体感 {feels}°C），{desc}"
    if hum not in (None, ""):
        line += f"，湿度 {hum}%"
    return line + "。数据来自 wttr.in 实时观测。"


def demonstrate():
    print("== 实时天气：八题（判据考前冻结） ==")
    ok = []

    ok.append(is_weather_question("今天成都是多少度"))
    ok.append(is_weather_question("北京天气怎么样"))
    ok.append(not is_weather_question("什么是温度"))
    ok.append(not is_weather_question("什么是过拟合"))
    print("① 识别 → 天气问句=True；定义/知识=False")

    ok.append(city_of("今天成都是多少度") == "成都")
    ok.append(city_of("北京今天天气") == "北京")
    ok.append(city_of("上海的天气怎么样") == "上海")
    ok.append(city_of("今天多少度") == "")
    print(f"② 抽城市 → 成都 / 北京 / 上海 / 空（缺城市不猜）")

    fake = lambda c, when="now": {"city": c, "when": when, "temp": "19",
                                  "feels": "17", "desc": "小雨",
                                  "humidity": "55"}
    r = answer("今天成都是多少度", fetch=fake, now=1000)
    ok.append(r and "成都" in r["answer"] and "19" in r["answer"]
              and "小雨" in r["answer"])
    print(f"③ 成功 → {r['answer']}")

    r2 = answer("今天多少度", fetch=fake, now=1000)
    ok.append(r2 and "哪个城市" in r2["answer"])
    print(f"④ 缺城市 → {r2['answer']}")

    def broken(c, when="now"):
        raise OSError("network down")
    r3 = answer("重庆天气", fetch=broken, now=1000)
    ok.append(r3 and "没取到" in r3["answer"] and "不拿旧数" in r3["answer"])
    print(f"⑤ 失败 → {r3['answer']}")

    ok.append(answer("什么是温度") is None)
    print("⑥ 非天气 → None（交给知识层）")

    fake2 = lambda c, when="now": {"city": c, "when": when, "min": "12",
                                   "max": "18", "desc": "多云"}
    rt = answer("明天成都天气", fetch=fake2, now=5000)
    ok.append("明天" in rt["answer"] and "12" in rt["answer"] and "18" in rt["answer"])
    print(f"⑦ 明天 → {rt['answer']}")

    r4 = answer("成都天气", fetch=fake, now=1001)
    ok.append("缓存" in r4["kind"])
    print(f"⑧ 10 分钟缓存 → {r4['kind']}")

    r5 = answer("成都天气", fetch=fake, now=1000 + CACHE_TTL + 1)
    ok.append(r5["kind"] == "实时天气")
    print(f"⑨ 缓存过期 → {r5['kind']}（重新查）")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
