# -*- coding: utf-8 -*-
"""no_bloat.py —— 项目体积守卫（防止浏览器缓存再把项目撑大）。

由来：`logic/.browser_profile` 一度 221MB（其中 BrowserMetrics 188MB，
每个 .pma 4MB），是 autolearn 的无头浏览器把 Chromium profile 建在项目里造成的。

判据：
  ① 浏览器 profile 目录在项目之外（缓存目录）；
  ② 项目里不存在 `.browser_profile` 目录；
  ③ 项目内没有 >50MB 的单个非数据文件（模型/地名表除外）；
  ④ autolearn 每次用完会裁剪 BrowserMetrics。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "logic"))

import autolearn as A


def main():
    ok = []

    prof = os.path.abspath(A._browser_profile_dir())
    ok.append(not prof.startswith(ROOT + os.sep))
    print(f"① profile 在项目外 → {prof}")

    found = []
    for dirpath, dirnames, _files in os.walk(ROOT):
        if ".browser_profile" in dirnames:
            found.append(os.path.join(dirpath, ".browser_profile"))
    ok.append(not found)
    print(f"② 项目内无 .browser_profile → {found or '无'}")

    allow = {".onnx", ".task", ".zip", ".tsv", ".gguf", ".pdf", ".docx"}
    big = []
    for dirpath, dirnames, files in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in ("__pycache__", ".git")]
        for f in files:
            p = os.path.join(dirpath, f)
            try:
                sz = os.path.getsize(p)
            except OSError:
                continue
            if sz > 50 * 1024 * 1024 and os.path.splitext(f)[1].lower() not in allow:
                big.append((round(sz / 1024 / 1024, 1), os.path.relpath(p, ROOT)))
    ok.append(not big)
    print(f"③ 无 >50MB 的非数据文件 → {big or '无'}")

    src = open(os.path.join(ROOT, "logic", "autolearn.py"), encoding="utf-8").read()
    ok.append("_prune_profile(prof)" in src and "BrowserMetrics" in src)
    print(f"④ 用完裁剪 BrowserMetrics → {'_prune_profile(prof)' in src}")

    # ⑤ 裁剪行为：指标只留 2 个、缓存清空、登录态保留
    import tempfile
    import shutil
    tmp = tempfile.mkdtemp()
    try:
        prof = os.path.join(tmp, "p")
        os.makedirs(os.path.join(prof, "BrowserMetrics"))
        os.makedirs(os.path.join(prof, "Default", "Cache"))
        os.makedirs(os.path.join(prof, "GraphiteDawnCache"))
        for i in range(5):
            open(os.path.join(prof, "BrowserMetrics", f"m{i}.pma"), "wb").write(b"x")
        open(os.path.join(prof, "Default", "Cache", "c1"), "wb").write(b"x")
        open(os.path.join(prof, "GraphiteDawnCache", "g1"), "wb").write(b"x")
        open(os.path.join(prof, "Default", "Cookies"), "wb").write(b"cookie")
        A._prune_profile(prof)
        left = os.listdir(os.path.join(prof, "BrowserMetrics"))
        cache_gone = not os.path.exists(os.path.join(prof, "Default", "Cache"))
        cookie_kept = os.path.exists(os.path.join(prof, "Default", "Cookies"))
        ok.append(len(left) <= 2 and cache_gone and cookie_kept)
        print(f"⑤ 裁剪行为 → 指标剩 {len(left)} 个，缓存清空={cache_gone}，"
              f"Cookies 保留={cookie_kept}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    main()
