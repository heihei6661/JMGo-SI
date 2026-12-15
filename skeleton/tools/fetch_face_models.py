# -*- coding: utf-8 -*-
"""fetch_face_models.py —— 安装「精简版」人脸模型（可选组件）。

只留三个文件：
  det_10g.onnx    16 MB   人脸检测 + 5 关键点
  w600k_r50.onnx  166 MB  人脸身份特征（512 维，跨照片认人）
  2d106det.onnx   4.8 MB  106 点五官关键点（做表情特征用）
  genderage.onnx  1.3 MB  性别/年龄（默认不调用，隐私敏感）

做法：下载 buffalo_l.zip（约 275 MB）→ 解压 → 只删 1k3d68.onnx（137 MB）和压缩包本身。

用法：
  python3 tools/fetch_face_models.py
  python3 tools/fetch_face_models.py --force
"""
import argparse
import os
import shutil
import sys
import urllib.request
import zipfile

URL = "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip"
ROOT = os.path.expanduser("~/.insightface/models")
DEST = os.path.join(ROOT, "buffalo_l")
KEEP = ("det_10g.onnx", "w600k_r50.onnx", "2d106det.onnx", "genderage.onnx")
DROP = ("1k3d68.onnx",)      # 只丢 3D 重建（137MB），性别年龄保留


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()

    if os.path.isdir(DEST) and not a.force:
        have = set(os.listdir(DEST))
        if set(KEEP) <= have:
            print(f"[skip] 已就绪：{DEST}")
            return report()
    os.makedirs(DEST, exist_ok=True)
    tmp = os.path.join(ROOT, "buffalo_l.zip")
    print("[get ] buffalo_l.zip（约 275MB）…")
    with urllib.request.urlopen(URL, timeout=120) as r, open(tmp, "wb") as fh:
        shutil.copyfileobj(r, fh)
    print("[unzip] 只取需要的文件 …")
    with zipfile.ZipFile(tmp) as z:
        names = z.namelist()
        for f in KEEP:
            cand = [n for n in names if n == f or n.endswith("/" + f)]
            if not cand:
                print(f"  [warn] 包里没有 {f}")
                continue
            with z.open(cand[0]) as src, open(os.path.join(DEST, f), "wb") as out:
                shutil.copyfileobj(src, out)
    os.remove(tmp)
    return report()


def report():
    total = 0
    for f in sorted(os.listdir(DEST)):
        p = os.path.join(DEST, f)
        if os.path.isfile(p):
            sz = os.path.getsize(p)
            total += sz
            print(f"  {sz/1024/1024:7.1f} MB  {f}")
    print(f"\n合计 {total/1024/1024:.0f} MB @ {DEST}")
    missing = [f for f in KEEP if not os.path.exists(os.path.join(DEST, f))]
    if missing:
        print("缺：", missing)
        return 1
    print("READY：人脸检测 / 认人 / 106 点可用")
    return 0


if __name__ == "__main__":
    sys.exit(main())
