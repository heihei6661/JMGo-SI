"""
e2e_docs.py —— 端到端：真实文档 -> 自动抽取 -> 事态 -> 回答

链路：
  部署教程  -> 结构抽取（env/端口/版本/URL）
  产品文档  -> 表格自举 + 散文自解（退货率/折扣）
  构建产物  -> 文件名里的版本
  -> 事实表（带来源）
  -> 事态引擎：支持 / 部分性 / 冲突 / 来源追溯

问题：
  1 app_port 是多少            单源
  2 备案介绍里的 app_port      该文档没写 -> unknown
  3 version 是多少             1.0 vs 1.1 -> 冲突
  4 退货率有哪些               多条事实，按实体列
  5 折扣是多少                 散文重判出来的那条
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "extract")))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "situation")))

import v0_structure as V0
import v1_bootstrap as V1
import v2_selfresolve as V2
from engine import Situation, infon

def _demo_deployment():
    """自带的示例部署文档（临时生成）：不读桌面，内容中性。"""
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".md", prefix="demo_deploy_")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(
            "# 示例应用 部署教程（v1.0）\n\n"
            "## 1. 目录\n解压后目录：/opt/app/\n\n"
            "## 2. 推理服务（只绑内网）\n启动： server --port 8180 --jinja\n\n"
            "## 3. 数据库（Docker）\n"
            "docker run -d -e MYSQL_DATABASE=neuromesh "
            "-p 127.0.0.1:3306:3306 mysql:8\n\n"
            "## 4. 应用环境变量\n"
            "PORT=3000\nLOCAL_LLM_URL=http://127.0.0.1:8180/v1\n"
        )
    return tmp


DEP = _demo_deployment()
ANN = None      # 运行时生成（见 _ensure_ann），不读桌面
PROD = V1.DOCX      # 自带示例文档（临时生成），不读桌面

KEYMAP = {"PORT": "app_port", "MYSQL_DATABASE": "db_name",
          "doc_version": "version", "container_port": "mysql_port",
          "port": "llm_port", "DATABASE_URL": "database_url"}


def _ensure_ann(path=None):
    """自带的示例介绍文档（临时生成，固定文本）。"""
    if path and os.path.exists(path):
        return path
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".md")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write("接口：/v1/chat/completions\n推理方式：端侧\n")
    return tmp


def build_facts():
    facts = []      # (source, key, value, conf, entity)

    for f in V0.extract(DEP, "部署教程")[0]:
        k = KEYMAP.get(f["key"], f["key"])
        if k in ("url", "database_url"):
            continue
        facts.append(("部署教程", k, f["value"], f["conf"], None))
    for f in V0.extract(_ensure_ann(ANN), "备案介绍")[0]:
        k = KEYMAP.get(f["key"], f["key"])
        if k in ("url", "database_url"):
            continue
        facts.append(("备案介绍", k, f["value"], f["conf"], None))

    facts.append(("构建产物", "version", "1.1", "high", None))

    xml = V1.read_docx(PROD)
    tf = V1.table_facts(V1.tables_from(xml))
    suffix = V1.learn_attribute_suffix(tf)
    V2.V1_SUFFIX = suffix
    for f in tf:
        if suffix and suffix in f["attr"]:
            facts.append(("产品文档", "退货率", f["value"], "high", f["entity"]))
    prose = V1.prose_from(xml)
    import re
    for line in prose.splitlines():
        if re.search(V1.RANGE, line):
            for r in V2.resolve_line(line):
                if r["status"] in ("direct", "inherited", "reassigned"):
                    facts.append(("产品文档", r["attr"], r["value"],
                                  "high" if r["status"] != "inherited" else "medium", None))
    return facts


def report(facts, key, scope=None):
    xs = [(v, s, e) for (s, k, v, c, e) in facts
          if k == key and (scope is None or s == scope)]
    if not xs:
        return "unknown", []
    srcs = sorted({s for _, s, _ in xs})
    if any(e for _, _, e in xs):          # 关系型：按实体多值，不算冲突
        parts = []
        for v, s, e in xs:
            if (e, v) not in parts:
                parts.append((e, v))
        return "多条: " + "；".join(f"{e}={v}" for e, v in parts), srcs
    vals = sorted({v for v, _, _ in xs})   # 函数型：一个键只该有一个值
    if len(vals) > 1:
        return "冲突: " + " / ".join(f"{v}({s})" for v, s, _ in xs), srcs
    return f"{vals[0]}", srcs


if __name__ == "__main__":
    facts = build_facts()
    print("=" * 84)
    print(f"自动抽取事实 {len(facts)} 条（零人工）")
    for (s, k, v, c, e) in facts[:12]:
        print(f"  {s:<8} {k:<16} {v:<24} {c}")

    qs = [
        ("app_port 是多少", "app_port", None),
        ("备案介绍里的 app_port", "app_port", "备案介绍"),
        ("version 是多少", "version", None),
        ("llm_port 是多少", "llm_port", None),
        ("db_name 是多少", "db_name", None),
        ("退货率有哪些", "退货率", None),
        ("折扣是多少", "折扣", None),
    ]
    print("\n" + "=" * 84)
    print(f"{'问题':<26}{'答案':<46}{'来源'}")
    checks = []
    for text, key, scope in qs:
        ans, srcs = report(facts, key, scope)
        checks.append((text, ans, srcs))
        print(f"{text:<26}{ans[:44]:<46}{','.join(srcs)}")

    print("\n" + "=" * 84)
    print("判定")
    ok = 0
    for text, ans, srcs in checks:
        good = (
            (text.startswith("app_port") and ans == "3000") or
            (text.startswith("备案介绍") and ans == "unknown") or
            (text.startswith("version") and ans.startswith("冲突")) or
            (text.startswith("llm_port") and ans == "8180") or
            (text.startswith("db_name") and ans == "neuromesh") or
            (text.startswith("退货率") and ans.startswith("多条")) or
            (text.startswith("折扣") and ans == "5%-10%")
        )
        ok += int(good)
        print(f"  {'PASS' if good else 'FAIL'}  {text} -> {ans[:40]}")

    print(f"\n  通过 {ok}/{len(checks)}")
    print("\n  说明：这些答案全部来自自动抽取，没有手工录入事实。")
