# -*- coding: utf-8 -*-
"""owner.py —— 「认识主人」这条公理的落地：读称呼、认主人问题。

背景：constitution 的 A0 写了「服从主人」，但**没有任何代码知道主人是谁**；
      桌面端只是把「爸爸/妈妈」当成说话前缀，问答层完全没接。
      所以问「你认识我吗」时，机器人只能装不认识或跑去联网。

做法：
  · 称呼只从 `desktop/user.json` 读（用户自己在首次启动/右键菜单里设的）；
  · 只回答「你是不是认识我 / 我是谁 / 你主人是谁」这一类；
  · 明确边界：认的是**这台机器上的配置**，不是人脸/声纹；要认人得先登记。

边界：不猜姓名、不猜关系、不把人脸识别结果当身份（那是另一个模块的事）。
"""
import json
import os
import re

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
DEFAULT_CFG = os.path.join(_ROOT, "desktop", "user.json")
DEFAULT_ADDRESS = "爸爸"

# 只认这些问法；「我是谁」在桌面语境里就是问主人身份
PATTERNS = (
    r"你认识我吗", r"你认得我吗", r"你记得我吗", r"你还记得我吗",
    r"你知道我是谁吗", r"你知道我是谁",
    r"我是你的谁", r"我是你什么人", r"我们是什么关系",
    r"你的主人是谁", r"谁是你的主人", r"你主人是谁",
    r"你叫我什么", r"你该怎么称呼我", r"你该叫我什么",
)


def _read(path=None):
    p = path or DEFAULT_CFG
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def address(path=None):
    """→ 用户设定的称呼（默认「爸爸」）。只读配置，不猜。"""
    cfg = _read(path)
    name = str(cfg.get("称呼") or "").strip()
    return name or DEFAULT_ADDRESS


def configured(path=None):
    """称呼是否由用户显式设过。"""
    return bool(str(_read(path).get("称呼") or "").strip())


def is_owner_question(text):
    t = str(text or "").strip()
    if not t:
        return False
    # 「我是谁」单独问才算认主人；长句里可能是哲学/知识问题，放行
    if t in ("我是谁", "我是谁呀", "我是谁呢", "我是谁啊"):
        return True
    return any(re.search(p, t) for p in PATTERNS)


def answer(text=None, path=None):
    """→ 认识主人的回答。"""
    name = address(path)
    if configured(path):
        return (f"认识。你是我的主人，我平时叫你{name}。"
                "这个称呼是你自己在设置里定的，我从 desktop/user.json 读，不是我猜的。"
                "不过我要说清楚：我认的是这台机器上的配置，不是人脸或声纹；"
                "要按人认，得先登记。")
    return (f"认识。你是我的主人；称呼你还没设，我先按默认叫你{name}"
            "（右键菜单可以改）。我认的是这台机器上的配置，不是人脸或声纹。")


def demonstrate():
    import tempfile
    print("== 认识主人：八题（判据考前冻结） ==")
    ok = []

    # 用临时配置，绝不碰用户真实称呼
    fd, tmp = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"称呼": "妈妈"}, fh, ensure_ascii=False)

    try:
        ok.append(address(tmp) == "妈妈")
        print(f"① 读配置 → {address(tmp)}")

        ok.append(is_owner_question("你认识我吗"))
        ok.append(is_owner_question("我是谁"))
        ok.append(is_owner_question("你的主人是谁"))
        print("② 认问题 → 你认识我吗 / 我是谁 / 你的主人是谁")

        ok.append(not is_owner_question("什么是主人翁精神"))
        print("③ 非身份问题 → 放行")

        a = answer("你认识我吗", tmp)
        ok.append("主人" in a and "妈妈" in a and "user.json" in a)
        print(f"④ 回答 → {a[:34]}…")

        empty = tmp + ".none"
        ok.append(address(empty) == DEFAULT_ADDRESS
                  and not configured(empty)
                  and "还没设" in answer(None, empty))
        print("⑤ 无配置 → 默认称呼 + 说明未设")

        ok.append("不是人脸或声纹" in answer(None, tmp))
        print("⑥ 边界 → 明确不是人脸/声纹识别")
    finally:
        for p in (tmp, tmp + ".none"):
            try:
                os.remove(p)
            except OSError:
                pass

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
