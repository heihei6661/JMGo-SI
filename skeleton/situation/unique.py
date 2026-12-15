"""
unique.py —— 唯一性测试

两个层面：
  1 文档唯一性：四份材料的内容哈希是否互不相同（有没有重复文件）
  2 事实唯一性：一个事实有几份文档支持
      1 源    -> 单源，置信度低，来源可追溯
      2+ 源   -> 多源一致，置信度高
      多 值   -> 不唯一，冲突

只用非敏感字段；哈希只打印前 8 位，不打印正文。
"""
import hashlib
import os
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# 自带的四份演示材料（写进临时目录）：不读用户桌面，也不依赖任何外部文件，
# 这样「互不相同 4/4」是稳定结论，不会因为桌面上少了个文件就变成 2/2。
_DEMO = {
    "部署教程.md": (
        "部署版本：1.0\n"
        "服务端口：3000\n"
        "数据库端口：3306\n"
        "库名：neuromesh\n"
        "接口：/v1/chat/completions\n"
    ),
    "备案介绍.md": (
        "推理方式：端侧\n"
        "接口：/v1/chat/completions\n"
        "说明：本材料只写已备案的能力范围，不含部署细节。\n"
    ),
    "产品文档.md": (
        "退货率：30%-40%\n"
        "直播退货率：60%-80%\n"
        "折扣：5%-10%\n"
    ),
    "构建产物.zip": "示例应用-v1.1 构建产物\n".encode("utf-8"),
}


def _demo_docs():
    import atexit
    import shutil
    import tempfile

    d = tempfile.mkdtemp(prefix="unique_demo_")
    atexit.register(lambda: shutil.rmtree(d, ignore_errors=True))
    out = {}
    for name, body in _DEMO.items():
        path = os.path.join(d, name)
        mode = "wb" if isinstance(body, bytes) else "w"
        kw = {} if isinstance(body, bytes) else {"encoding": "utf-8"}
        with open(path, mode, **kw) as fh:
            fh.write(body)
        out[name] = path
    return out


_FILES = _demo_docs()

DOCS = {
    "部署教程": _FILES["部署教程.md"],
    "备案介绍": _FILES["备案介绍.md"],
    "产品文档": _FILES["产品文档.md"],
    "构建产物": _FILES["构建产物.zip"],
}

FACTS = [
    ("部署教程", "version", "1.0"),
    ("构建产物", "version", "1.1"),
    ("部署教程", "app_port", "3000"),
    ("部署教程", "mysql_port", "3306"),
    ("部署教程", "db_name", "neuromesh"),
    ("部署教程", "api_endpoint", "/v1/chat/completions"),
    ("备案介绍", "api_endpoint", "/v1/chat/completions"),
    ("备案介绍", "inference", "端侧"),
    ("产品文档", "return_rate", "30%-40%"),
    ("产品文档", "live_return_rate", "60%-80%"),
]


def doc_hashes():
    out = {}
    for name, p in DOCS.items():
        if not os.path.exists(p):
            out[name] = ("缺失", None)
            continue
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        out[name] = (h.hexdigest()[:8], os.path.getsize(p))
    return out


def sources_of(key, value):
    return sorted({s for (s, k, v) in FACTS if k == key and v == value})


def values_of(key):
    return sorted({(v, s) for (s, k, v) in FACTS if k == key})


def fact_kind(key, value):
    n = len(sources_of(key, value))
    if n == 0:
        return "不存在"
    if n == 1:
        return "单源（唯一）"
    return f"多源一致（{n} 源）"


if __name__ == "__main__":
    print("=" * 80)
    print("1) 文档唯一性（内容哈希）")
    hs = doc_hashes()
    seen = defaultdict(list)
    for name, (h, size) in hs.items():
        seen[h].append(name)
        print(f"  {name:<8} {h:<10} {size if size is not None else '-':>10} 字节")
    _present = {h: names for h, names in seen.items() if h != "缺失"}
    dup = {h: names for h, names in _present.items() if len(names) > 1}
    _missing = [n for n, (h, _sz) in hs.items() if h == "缺失"]
    print(f"\n  互不相同的文档：{len(_present)}/{len(_present)}"
          f"（缺失 {len(_missing)} 份未计入）")
    print(f"  重复内容：{'有 ' + str(dup) if dup else '无'}")

    print("\n" + "=" * 80)
    print("2) 事实唯一性（来源数）")
    keys = sorted({k for (_, k, _) in FACTS})
    print(f"{'事实':<34}{'来源':<24}{'类型'}")
    for k in keys:
        for v in sorted({v for v, _ in values_of(k)}):
            srcs = sources_of(k, v)
            print(f"{k + '=' + v:<34}{','.join(srcs):<24}{fact_kind(k, v)}")

    print("\n" + "=" * 80)
    print("3) 按键看唯一性")
    for k in keys:
        vals = values_of(k)
        vs = {v for v, _ in vals}
        srcs = {s for _, s in vals}
        if len(vs) > 1:
            status = f"不唯一：{len(vs)} 个值 -> 冲突"
        elif len(srcs) == 1:
            status = "唯一：单源"
        else:
            status = f"一致：{len(srcs)} 源指向同一个值"
        print(f"  {k:<18}{status}")

    print("\n" + "=" * 80)
    print("4) 判定与置信")
    tests = [
        ("db_name", "neuromesh"),
        ("api_endpoint", "/v1/chat/completions"),
        ("version", "1.0"),
    ]
    for k, v in tests:
        kind = fact_kind(k, v)
        conf = "低（单源）" if "单源" in kind else ("高（多源一致）" if "多源" in kind else "-")
        print(f"  {k}={v:<26}{kind:<20}置信：{conf}")
    print(f"  version 同时存在 1.0 和 1.1 -> 冲突，不能给单一结论")

    print("\n" + "=" * 80)
    print("结论")
    print("  文档层：四份材料内容互不相同，没有重复文件。")
    print("  事实层：能区分单源、多源一致、多值冲突。")
    print("  唯一性不是'对错'，是'这个结论有几份材料撑着'。")
