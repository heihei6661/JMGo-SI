"""
geobase.py —— 地名账（GeoNames dump 精选）：52 万中文地名 → 坐标。

来源：download.geonames.org（CN 全量 + cities5000 全球，A/P 类=政区+居民点，
CJK 名从 alternatenames 抽取，同名取人口最大者）。
用途：
  · autolearn.geocode 零联网直查——离线可答，不占搜索配额；
  · intent 的现实实体锚（地名命中 → 现实世界问题 → 开放题）。
加载：懒加载（首次用才进内存，~1s/50MB）；纯查表，无网络、无模型。
"""
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
TSV = os.path.join(_HERE, "geo_base.tsv")
_TABLE = None


def _load():
    global _TABLE
    if _TABLE is None:
        t = {}
        with open(TSV, encoding="utf-8") as fh:
            for line in fh:
                f = line.rstrip("\n").split("\t")
                if len(f) >= 6:
                    t[f[0]] = (f[1], f[2], f[3], f[4], f[5])
        _TABLE = t
    return _TABLE


def lookup(name):
    """地名 → (lat, lng, admin1, country, pop) 或 None。"""
    return _load().get(str(name).strip())


def hit(q):
    """问句里命中的地名（最长优先——『哈尔滨市』优先于『哈尔滨』）。"""
    t = _load()
    hits = [w for w in t if len(w) >= 2 and w in q]
    return max(hits, key=len) if hits else None


def stats():
    t = _load()
    return {"地名总数": len(t)}


if __name__ == "__main__":
    print("== 地名账：三题（判据考前冻结） ==")
    ok = []
    st = stats()
    ok.append(st["地名总数"] > 400000)
    print(f"【第1题】地名总数 {st['地名总数']:,}（>40 万）")
    r = lookup("成都")
    ok.append(r is not None and abs(float(r[0]) - 30.57) < 0.5 and abs(float(r[1]) - 104.07) < 0.5)
    print(f"【第2题】成都 → {r}")
    h = hit("那上海明天热不热")
    ok.append(h == "上海")
    print(f"【第3题】『那上海明天热不热』命中地名：{h}")
    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/3 ==")
    print("PASS 3/3" if n == 3 else "FAIL")
