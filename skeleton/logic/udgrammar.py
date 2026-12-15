"""
udgrammar.py —— UD 树库 → 各语言语法账（纯符号抽取，单语 ≤1M，只收高频通用）。

来源：UniversalDependencies GitHub train.conllu ×14 语（th 泰语 UD 无官方树库，如实缺）。
抽出四本账/语：
  ① 词形账：高频词 → UPOS（top 6000，歧义词取最高频词性）
  ② 依存谱：依存关系频次（句法签名）
  ③ 语序签名：核心成分相对核心动词的方向（nsubj/obj/obl/amod/aux 在头前/头后）
  ④ 形态后缀：尾 2/3 字符 → UPOS（屈折语；频次 ≥30）
判据：抽的是账（频次表），不是模型；任何条目都能溯源到树库行。
体积纪律：单语 ≤1M（词形 6000 ≈ 400K + 谱/签名/后缀 <100K）。
"""
import json
import os
from collections import Counter, defaultdict

_HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(_HERE, "ud_grammar.json")
UD_DIR = "/tmp/ud"
TOP_WORDS = 6000
MIN_SUFFIX = 30

LANG_FILES = {"zh": "zh.conllu", "en": "en.conllu", "es": "es.conllu",
              "pt": "pt.conllu", "ar": "ar.conllu", "fr": "fr.conllu",
              "de": "de.conllu", "ja": "ja.conllu", "ko": "ko.conllu",
              "hi": "hi.conllu", "ru": "ru.conllu", "tr": "tr.conllu",
              "vi": "vi.conllu", "id": "id.conllu"}
_ORDER_RELS = ("nsubj", "obj", "iobj", "obl", "aux", "cop", "amod",
               "nmod", "advmod", "mark", "det")


def _flush(tokens, words, deps, order, suffix):
    root = next((t for t in tokens if t["head"] == 0), None)
    if root and root["upos"] in ("VERB", "AUX"):
        for t in tokens:
            rel = t["deprel"]
            if rel in _ORDER_RELS:
                o = order.setdefault(rel, [0, 0])
                o[0 if t["id"] < root["id"] else 1] += 1
    for t in tokens:
        words[t["form"]][t["upos"]] += 1
        deps[t["deprel"]] += 1
        f = t["form"]
        if len(f) >= 3 and f.isalpha() and f[0].islower():
            for l in (2, 3):
                suffix[(f[-l:], t["upos"])] += 1


def build_one(path):
    words, deps, order = defaultdict(Counter), Counter(), {}
    suffix = Counter()
    upos_all = Counter()
    tokens = []
    for line in open(path, encoding="utf-8", errors="ignore"):
        line = line.rstrip("\n")
        if not line:
            if tokens:
                _flush(tokens, words, deps, order, suffix)
                tokens = []
            continue
        if line.startswith("#"):
            continue
        f = line.split("\t")
        if len(f) < 8 or "-" in f[0] or "." in f[0]:
            continue
        try:
            t = {"id": int(f[0]), "form": f[1], "upos": f[3],
                 "head": int(f[6]), "deprel": f[7].split(":")[0]}
        except ValueError:
            continue
        tokens.append(t)
        upos_all[t["upos"]] += 1
    if tokens:
        _flush(tokens, words, deps, order, suffix)
    top = sorted(words.items(), key=lambda kv: -sum(kv[1].values()))[:TOP_WORDS]
    words_out = {w: c.most_common(1)[0][0] for w, c in top}
    suf_out = {}
    for (s, u), c in sorted(suffix.items(), key=lambda kv: -kv[1]):
        if c >= MIN_SUFFIX and s not in suf_out and len(suf_out) < 150:
            suf_out[s] = u
    return {"upos": dict(upos_all.most_common()), "words": words_out,
            "deps": dict(deps.most_common()), "order": order, "suffix": suf_out}


def build():
    grammars = {}
    for lang, fn in LANG_FILES.items():
        path = os.path.join(UD_DIR, fn)
        if not os.path.exists(path):
            continue
        g = build_one(path)
        grammars[lang] = g
        sz = len(json.dumps(g, ensure_ascii=False))
        print(f"  {lang}: 词形 {len(g['words'])} / 依存 {len(g['deps'])} / "
              f"后缀 {len(g['suffix'])} → {sz/1024:.0f}K")
    json.dump(grammars, open(OUT, "w", encoding="utf-8"), ensure_ascii=False)


# ---------------- 查询 API ----------------
_G = None


def _load():
    global _G
    if _G is None:
        _G = json.load(open(OUT, encoding="utf-8"))
    return _G


def langs():
    return sorted(_load().keys())


def word_pos(lang, word):
    return _load().get(lang, {}).get("words", {}).get(word)


def deps(lang):
    return _load().get(lang, {}).get("deps", {})


def suffix_pos(lang, suf):
    return _load().get(lang, {}).get("suffix", {}).get(suf)


def order_sig(lang):
    """语序签名：核心成分在核心动词的头前/头后。"""
    o = _load().get(lang, {}).get("order", {})
    out = {}
    for rel in ("nsubj", "obj", "obl", "amod", "aux"):
        b, a = o.get(rel, [0, 0])
        out[rel] = "—" if b + a == 0 else ("头前" if b > a else "头后")
    return out


if __name__ == "__main__":
    print("== UD 语法账：六题（判据考前冻结） ==")
    ok = []
    if not os.path.exists(OUT):
        print("(首次：先抽取 14 语树库…)")
        build()
    L = _load()
    ok.append(len(L) == 14)
    print(f"【第1题】语言数 {len(L)}/14（th 泰语 UD 无官方树库，如实缺）")
    sz = os.path.getsize(OUT) / 1048576 / max(len(L), 1)
    ok.append(sz <= 1.0)
    print(f"【第2题】单语均摊 {sz:.2f}M ≤ 1M（高频 top{TOP_WORDS}）")
    ok.append(word_pos("zh", "的") == "PART" and word_pos("en", "the") == "DET")
    print(f"【第3题】词形账抽查：zh「的」={word_pos('zh', '的')} en「the」={word_pos('en', 'the')}")
    oja, oen = order_sig("ja"), order_sig("en")
    ok.append(oja["obj"] == "头前" and oen["obj"] == "头后")
    print(f"【第4题】语序签名：ja obj={oja['obj']}（SOV）en obj={oen['obj']}（SVO）")
    s_es = suffix_pos("es", "ar")
    ok.append(s_es == "VERB" or s_es == "NOUN")
    print(f"【第5题】形态后缀：es「-ar」→ {s_es}（屈折语尾缀账）")
    d_ru = deps("ru")
    ok.append("nsubj" in d_ru and "obj" in d_ru)
    print(f"【第6题】依存谱：ru nsubj={d_ru.get('nsubj')} obj={d_ru.get('obj')}")
    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/6 ==")
    print(f"PASS {n}/6" if n == len(ok) else "FAIL")
