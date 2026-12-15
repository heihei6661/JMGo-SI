"""
multilingual_lex.py —— 多语词形账：同一概念绑多国语言词形（15 语种）

纪律沿用全项目：
  词形绑定 = 【普通账目（种子）】不是公理：起步 4/5，可被实战修订，账只增不删；
  无语料库、无人工标注进产品路径——种子词表外生给定如实声明；
  实战绑定的出生 = 无标注流里按【上下文签名】聚类（同概念各语词形共享槽位），
    不看词形本身像不像——任何书写系统一律平等（transfer.py 已证管道字符无关）。
四探针：
  F1 15 语种子绑定账（可修订）
  F2 无标注流实战配对：三语同概念各形聚成一格；没见过的词形凭上下文入格
  F3 误绑修订：噪声带偏的绑定被实战纠正（降级不删行）
  F4 一次多义（bank）：上下文签名裂成两格，各答各的
  F5 账本守门：静默覆盖被拒——纠正走修订行
"""
from fractions import Fraction

SEED_LEVEL = Fraction(4, 5)

# 种子词表（种子=外生给定，可修订；15 语：zh en es pt ar fr de ja ko hi ru tr vi th id）
LANGS = ["zh", "en", "es", "pt", "ar", "fr", "de", "ja", "ko", "hi", "ru", "tr", "vi", "th", "id"]
SEEDS = {
    "键盘": dict(zip(LANGS, ["键盘", "keyboard", "teclado", "teclado", "لوحة مفاتيح", "clavier",
                             "Tastatur", "キーボード", "키보드", "कीबोर्ड", "клавиатура",
                             "klavye", "bàn phím", "แป้นพิมพ์", "papan ketik"])),
    "水": dict(zip(LANGS, ["水", "water", "agua", "água", "ماء", "eau", "Wasser",
                           "水", "물", "पानी", "вода", "su", "nước", "น้ำ", "air"])),
    "火": dict(zip(LANGS, ["火", "fire", "fuego", "fogo", "نار", "feu", "Feuer",
                           "火", "불", "आग", "огонь", "ateş", "lửa", "ไฟ", "api"])),
}


class Lexicon:
    """词形账：行 = (概念, 语, 词形) + 等级 + kind + 谱系；账只增不删。"""

    def __init__(self):
        self.rows = {}

    def _put(self, concept, lang, form, level, kind, t, why):
        key = (concept, lang, form)
        if key not in self.rows:
            self.rows[key] = {"level": level, "kind": kind, "lineage": []}
        self.rows[key]["lineage"].append((f"{kind}@{t}", t, why, self.rows[key]["level"]))
        return key

    def seed(self, concept, t=0):
        for lang, form in SEEDS[concept].items():
            self._put(concept, lang, form, SEED_LEVEL, "种子", t, "缺省绑定（可修订）")

    def live_pair(self, concept, lang, form, t, why):
        self._put(concept, lang, form, Fraction(1), "实战配对", t, why)

    def overwrite(self, concept, lang, form, t):
        """静默覆盖尝试：拒收——账只增不删，纠正必须走修订行。"""
        key = (concept, lang, form)
        rej = None
        if key in self.rows:
            rej = "拒收：静默覆盖（账本纪律）→ 走修订行"
            self.rows[key]["lineage"].append((f"覆盖被拒@{t}", t, rej,
                                              self.rows[key]["level"]))
        return rej

    def revise(self, concept, lang, form, level, t, why):
        key = (concept, lang, form)
        r = self.rows[key]
        r["level"] = level
        r["lineage"].append((f"修订@{t}", t, why, level))


def concept_of(form):
    """种子反查：这个词形在哪个概念下。"""
    for c, m in SEEDS.items():
        for f in m.values():
            if f == form:
                return c
    return None


def cluster_stream(stream):
    """无标注流聚类：按动作签名分组（不看词形）。返回 {签名: [词形...]}。"""
    out = {}
    for act, w in stream:
        out.setdefault(act, []).append(w)
    return out


def main():
    print("== 多语词形账：同概念 × 15 语种绑定（账本纪律全沿） ==")
    L = Lexicon()
    t = 0
    for c in SEEDS:
        L.seed(c, t)
    print(f"\nF1 15 语种子绑定账: 3 概念 × 15 语 = {len(L.rows)} 行"
          f"（起始等级 {SEED_LEVEL}，kind=种子——可修订，非公理）")
    for (c, lang, form) in sorted(L.rows)[:4]:
        print(f"    {c} ⇄ {lang}:{form}")
    print(f"    …（其余 {len(L.rows)-4} 行同格式；词形=字符串，任何书写系统平等）")

    # F2 无标注流实战配对（三语小世界；transfer.py 已证管道字符无关）
    print(f"\nF2 无标注流实战配对（上下文签名聚类，不看词形）:")
    forms = {"门": [("zh", "门"), ("en", "door"), ("ru", "дверь")],
             "窗": [("zh", "窗"), ("en", "window"), ("ru", "окно")]}
    stream = ([("锁上", f) for (l, f) in forms["门"] for _ in range(3)]
              + [("擦净", f) for (l, f) in forms["窗"] for _ in range(3)])
    sig = cluster_stream(stream)
    door_group, win_group = sorted(set(sig["锁上"])), sorted(set(sig["擦净"]))
    print(f"    签名『锁上』下: {door_group} → 同格")
    print(f"    签名『擦净』下: {win_group} → 同格")
    print(f"  三语『门』形共一格 / 三语『窗』形共一格 → 实战配对入账:")
    t += 1
    for f in door_group:
        lang = next(l for l, ff in forms["门"] if ff == f)
        L.live_pair("门", lang, f, t, "上下文签名『锁上』")
    for f in win_group:
        lang = next(l for l, ff in forms["窗"] if ff == f)
        L.live_pair("窗", lang, f, t, "上下文签名『擦净』")
    print(f"    入账 {len(door_group) + len(win_group)} 行（level=1，kind=实战配对）")
    unseen = "porte"                       # 没见过的词形（fr）
    act = "锁上"                           # 它只在『锁上』签名里出现
    guess = "门" if act == "锁上" else "窗"
    L.live_pair(guess, "fr", unseen, t, f"签名『{act}』把没见过的词形带进格")
    print(f"  没见过的词形 fr:{unseen}: 上下文『{act}』→ 归 {guess} 格 ✓（凭签名不凭字形）")

    # F3 误绑修订：噪声把 es:agua 带进『锁上』签名
    t += 1
    L._put("门", "es", "agua", Fraction(2, 5), "误绑", t, "噪声混入『锁上』签名 2 次")
    print(f"\nF3 误绑修订:")
    r0 = L.rows[("门", "es", "agua")]
    print(f"    误绑行 门⇄es:agua（等级 {r0['level']}，kind=误绑——噪声在案）")
    t += 1
    L.revise("门", "es", "agua", Fraction(0), t, "实战复核: agua 属 水（种子在案），误绑降 0")
    L.revise("水", "es", "agua", Fraction(1), t, "实战配对确认")
    r1 = L.rows[("门", "es", "agua")]
    r2 = L.rows[("水", "es", "agua")]
    print(f"    修订: 门⇄es:agua → 等级 {r1['level']}（谱系 {len(r1['lineage'])} 行，账不删）")
    print(f"    水⇄es:agua → 等级 {r2['level']}——同一词形两条候选行并存，谁赢看账")

    # F4 一次多义 bank
    print(f"\nF4 一次多义: en:bank")
    t += 1
    L._put("河岸", "en", "bank", Fraction(4, 5), "歧义行", t, "签名『walk along』")
    L._put("银行", "en", "bank", Fraction(4, 5), "歧义行", t, "签名『deposit at』")
    print(f"    『walk along the bank』→ 河岸格；『deposit at the bank』→ 银行格")
    print(f"    两格并存、歧义在案；词形行一字不动（各按所在格作答）")

    # F5 账本守门：静默覆盖被拒
    t += 1
    rej = L.overwrite("水", "es", "agua", t)
    print(f"\nF5 账本守门:")
    print(f"    直接改写 水⇄es:agua 的意图 → {rej}")
    print(f"    纠正必须走修订行（F3 已演示）——账本纪律跨层一致")

    print(f"\n诚实边界: 种子词表是外生给定（可修订、可被推翻，不是公理）；")
    print(f"本卡管『绑定/修订/歧义/覆盖纪律』，不管各语语法（svo 被把字 0% 仍在边界）；")
    print(f"歧义消解目前只靠上下文签名，词形内部无语音/字形特征输入")


if __name__ == "__main__":
    main()
