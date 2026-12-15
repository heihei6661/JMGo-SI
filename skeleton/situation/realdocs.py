"""
realdocs.py —— 用桌面真实文档测事态层

只取非敏感字段（版本、端口、库名、接口、退货率），不碰密码。
抽取是人工/正则辅助的，不是自动读文——这一点先说清。

真实材料：
  部署教程    v1.0，app 端口 3000，MySQL 3306，库名 neuromesh，接口 /v1/chat/completions
  备案介绍    接口 /v1/chat/completions，推理在端侧
  产品文档    退货率 30%-40%，直播退货 60%-80%
  构建产物    示例应用-v1.1.zip（文件名）

测试四件事：
  1 部分性：某份文档没写的字段，问它 -> unknown
  2 多源一致：两份文档都写了同一个事实 -> 来源数 2
  3 冲突：版本 v1.0 vs v1.1 -> 冲突，且能列出双方来源
  4 默认 vs 显式：默认端口 8080 被文档里的 3000 阻断
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from engine import Situation, Constraint, infon, closure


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


def situation_of(source):
    S = Situation(source)
    for (s, k, v) in FACTS:
        if s == source:
            S.add(infon("fact", k, v))
    return S


def query(source, key):
    S = situation_of(source)
    vals = [a[1] for (r, a, p) in S.facts if r == "fact" and a[0] == key]
    return vals[0] if vals else "unknown"


def sources_of(key, value):
    return sorted({s for (s, k, v) in FACTS if k == key and v == value})


def values_of(key):
    return sorted({(v, s) for (s, k, v) in FACTS if k == key})


if __name__ == "__main__":
    print("=" * 80)
    print("真实文档里抽出的非敏感事实")
    for (s, k, v) in FACTS:
        print(f"  {s:<8} {k:<18} {v}")

    print("\n" + "=" * 80)
    print("1) 部分性：问某份文档里没写的字段")
    for src in ["部署教程", "备案介绍", "产品文档"]:
        print(f"  {src:<8} app_port -> {query(src, 'app_port'):<8} "
              f"mysql_port -> {query(src, 'mysql_port')}")

    print("\n" + "=" * 80)
    print("2) 多源一致：同一个接口被几份文档支持")
    srcs = sources_of("api_endpoint", "/v1/chat/completions")
    print(f"  /v1/chat/completions 来源：{srcs}  -> {len(srcs)} 源一致")

    print("\n" + "=" * 80)
    print("3) 冲突：版本号")
    for v, s in values_of("version"):
        print(f"  {s:<8} 说版本 = {v}")
    vs = {v for v, _ in values_of("version")}
    print(f"  -> {'冲突：两个来源不一致' if len(vs) > 1 else '一致'}；"
          f"来源：{[s for _, s in values_of('version')]}")

    print("\n" + "=" * 80)
    print("4) 默认 vs 显式：端口")
    S = Situation("端口查询")
    S.add(infon("default_port", "8080"))          # 默认值
    S.add(infon("fact", "app_port", "3000"))      # 文档显式值
    C_default = Constraint("默认端口", [infon("default_port", "8080")],
                           [infon("port", "8080")],
                           defeaters=[infon("fact", "app_port", "3000")])
    C_explicit = Constraint("显式端口", [infon("fact", "app_port", "3000")],
                            [infon("port", "3000")])
    closure(S, [C_default, C_explicit])
    print(f"  默认 8080（被显式值阻断）：{S.support(infon('port','8080'))}")
    print(f"  显式 3000：{S.support(infon('port','3000'))}")

    print("\n" + "=" * 80)
    print("结论")
    print("  事态层在真实材料上能做的：部分性、来源追溯、多源一致、冲突检测、默认被显式覆盖。")
    print("  它做不到的：自动把文档读成这些字段——这里的抽取是人工/正则辅助的。")
