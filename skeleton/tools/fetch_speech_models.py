# -*- coding: utf-8 -*-
"""fetch_speech_models.py —— 下载语音模型（ASR + TTS），放到缓存目录。

模型不进项目（避免把仓库撑大）：
  ~/Library/Caches/robot-cognition/sherpa/
    sherpa-onnx-paraformer-zh-small-2024-03-09   (ASR，约 74MB)
    sherpa-onnx-vits-zh-ll                      (TTS，约 113MB)

用法：
  python3 tools/fetch_speech_models.py          # 缺什么下什么
  python3 tools/fetch_speech_models.py --force  # 重下
"""
import argparse
import os
import shutil
import sys
import tarfile
import urllib.request

BASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
CACHE = os.path.join(os.path.expanduser("~/Library/Caches"),
                     "robot-cognition", "sherpa")

MODELS = (
    # 首选：SenseVoice（中文准确率高；HF 镜像下载，GitHub 不可达时也能用）
    ("hf", "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17"),
    # 回退：paraformer-small（GitHub releases）
    ("asr-models", "sherpa-onnx-paraformer-zh-small-2024-03-09"),
    ("tts-models", "sherpa-onnx-vits-zh-ll"),
)

HF_MIRROR = "https://hf-mirror.com/csukuangfj"


def fetch_hf(name, force=False):
    """从 HF 镜像按文件下载（镜像不需要整包 tar）。缺省只取 int8 模型 + tokens。"""
    dest = os.path.join(CACHE, name)
    if os.path.isdir(dest) and os.path.exists(os.path.join(dest, "tokens.txt")) and not force:
        print(f"[skip] {name} 已存在：{dest}")
        return dest
    os.makedirs(dest, exist_ok=True)
    files = ("model.int8.onnx", "tokens.txt")
    for fn in files:
        url = f"{HF_MIRROR}/{name}/resolve/main/{fn}"
        out = os.path.join(dest, fn)
        if os.path.exists(out) and not force:
            print(f"[skip] {fn}")
            continue
        print(f"[get ] {name}/{fn} …")
        with urllib.request.urlopen(url, timeout=300) as r, open(out, "wb") as fh:
            shutil.copyfileobj(r, fh)
    return dest


def fetch(tag, name, force=False):
    dest = os.path.join(CACHE, name)
    if os.path.isdir(dest) and not force:
        print(f"[skip] {name} 已存在：{dest}")
        return dest
    os.makedirs(CACHE, exist_ok=True)
    url = f"{BASE}/{tag}/{name}.tar.bz2"
    tmp = os.path.join(CACHE, name + ".tar.bz2")
    print(f"[get ] {name} …")
    with urllib.request.urlopen(url, timeout=120) as r, open(tmp, "wb") as fh:
        shutil.copyfileobj(r, fh)
    print(f"[unpack] {name}")
    with tarfile.open(tmp, "r:bz2") as t:
        t.extractall(CACHE)
    os.remove(tmp)
    return dest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    for tag, name in MODELS:
        if tag == "hf":
            fetch_hf(name, a.force)
        else:
            fetch(tag, name, a.force)
    total = 0
    for dirpath, _dn, fns in os.walk(CACHE):
        for fn in fns:
            try:
                total += os.path.getsize(os.path.join(dirpath, fn))
            except OSError:
                pass
    print(f"\n完成：{CACHE}（{total/1024/1024:.0f} MB）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
