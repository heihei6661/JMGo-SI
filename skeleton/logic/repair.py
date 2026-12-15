"""
repair.py —— 打字恢复器官：错别字达到「近似」档才修，其余照分型纪律走。

判据（宇宙常数，明示；诚实边界：organ 词典是设计给定）：
  score(x,y) = 重叠系数 2·Σmin / (Σx+Σy)   （复用 soft_sim 有理数重叠公式——声明）
  同长恰一换（编辑距离1的一半算子）也算 强证。
  三档纪律：
    强证（≥3/4 或 同长一换，且唯一） → 推荐：改后作答，作答带『修错帽』（推读，不落事实账）
    平局（两个以上强证/同分）        → 报并局反问——不许擅自挑顺眼的
    弱证（其余）                     → 缺口：不修、不猜，照实报词表外
  法则：修错≡只猜词根；改完的题内容照旧不担保（可能仍未知/矛盾）。
"""
from fractions import Fraction
from collections import Counter

import qa as QA
import verbalizer as VB
from verbalizer import talk_leaks

STRONG = Fraction(3, 4)          # 强证线（宇宙常数）
NEAR = Fraction(1, 2)            # 近似线（宇宙常数）

VOCAB = ("苹果", "梨", "水果", "桌子", "台子", "工具", "汽车", "出租车",
         "桌子上面", "桌子下面", "上面", "下面", "水", "火")

# 拼音线（设计给定，明示）：单字列；全串拼音可算才算「同音」证据。
PY = {"苹": "ping", "平": "ping", "果": "guo", "水": "shui", "桌": "zhuo", "台": "tai",
      "工": "gong", "具": "ju", "汽": "qi", "车": "che", "出": "chu",
      "租": "zu", "上": "shang", "下": "xia", "面": "mian", "子": "zi"}


def pinyin_of(s):
    parts = [PY.get(ch) for ch in s]
    return "".join(parts) if all(parts) else None


def charbag_overlap(x, y):
    cx, cy = Counter(x), Counter(y)
    inter = sum(min(cx[c], cy[c]) for c in set(cx) | set(cy))
    return Fraction(2 * inter, len(x) + len(y))


def _one_sub_same_len(x, y):
    return len(x) == len(y) and sum(a != b for a, b in zip(x, y)) == 1


def repair(word, vocab=None):
    if vocab is None:
        vocab = VOCAB
    """三档裁决 + 拼音破平局（拼音线全设计给定；同音 unique 才放行）。
    返回 (档, 推荐词或并局元组, 候选列表, 释因)。"""
    if word in vocab:
        return "词表内", word, [], "词在案"
    wy = pinyin_of(word)
    scored = sorted(((charbag_overlap(word, c), c) for c in vocab if c != word),
                    key=lambda z: (-z[0], z[1]))
    strongs = [(s, c) for s, c in scored if s >= STRONG or _one_sub_same_len(word, c)]
    uniq = {c for _, c in strongs}
    if len(uniq) >= 2 and wy is not None:
        yin_hits = [c for c in uniq if pinyin_of(c) == wy]
        if len(yin_hits) == 1:                     # 拼音线破平局：同音唯一
            sub = yin_hits[0]
            return "推荐", sub, [(sk, c) for sk, c in strongs if c == sub], "同音破局"
    if len(uniq) >= 2:
        return "并局", tuple(c for _, c in strongs[:2]), strongs, "字面同强"
    if strongs:
        return "推荐", strongs[0][1], strongs, "同长一换/强证"
    return "缺口", None, [], ""


def subject(q):
    """题面主语抠取：优先连词（是/位于/在）切分；无连词→『吗句』回退——
    去掉问尾后逐位试切，取在册/可修的最长候选（无→整句照退缺口）。"""
    idxs = [q.find(s) for s in ("是", "位于", "在") if q.find(s) > 0]
    if idxs:
        return q[:min(idxs)]
    qt = q.rstrip("吗？?。！")
    best = None                                   # (档级, 长度, 候选)
    for i in range(1, len(qt)):
        t, b, _c, _r = repair(qt[:i])
        rank = {"词表内": 3, "推荐": 2, "并局": 2}.get(t)
        if rank and (best is None or rank > best[0]
                     or (rank == best[0] and i > best[1])):
            best = (rank, i, qt[:i])
    if best and best[0] >= 2:
        return best[2]
    return None                                   # 抠不出——交回缺口（整句不硬当概念）


def demonstrate():
    """六题试卷（判据考前冻结——本卡自查，零人工改分）。v2：拼音破平局＋吗句回退。"""
    verdicts = []

    def judge(i, ok, note):
        verdicts.append(ok)
        print(f"  判：{'✓ 通过' if ok else '✗ 不及格'}——{note}")

    print("== 打字恢复器官 v2：六题（判据考前冻结） ==")
    # (题面, 期望档, 期望推荐词, 期望判定或None=不查判定, 附加断言或None)
    exams = [
        ("平果是水果吗", "推荐", ("苹果",), "真", None),
        ("桌头是工具吗", "推荐", ("桌子",), "未知", None),
        ("苹愚位于桌子上面吗", "推荐", ("苹果",), "只证到", None),
        ("迈克是水果吗", "缺口", None, None, None),
        ("苹果是水果吗", "词表内", None, "真", None),
        ("平果好吃吗", "推荐", ("苹果",), "缺口", "不能替你回答"),
    ]
    for i, (q, want_tier, want_best, want_verdict, want_extra) in enumerate(exams, 1):
        print(f"\n【第{i}题】用户：{q}")
        word = subject(q)
        if word is None:
            print("  答：缺口（不修不猜）")
            print("  说：这句话连主语都抠不出来——先补主语，我不会硬编。")
            judge(i, False, "抠主失败须走缺口（本题应有主语）")
            continue
        tier, best, cands, why = repair(word)
        if tier == "词表内":
            v, w, f = QA.ask(QA.build_kb(), q)
            spoken = VB.say_logic(v, w, talk=True)
            print(f"  答：{v}（器官静默：词在词表，既不修也不挂帽）")
            print(f"  说：{spoken}")
            leaks = talk_leaks(spoken)
            judge(i, tier == want_tier and v == want_verdict
                  and "修错帽" not in spoken and not leaks,
                  "判据（考前冻结）：直答；器官不干预、无修错帽、说行零机件词"
                  + (f"（检出：{leaks}）" if leaks else ""))
            continue
        if tier == "推荐":
            corrected = q.replace(word, best, 1)
            v, w, f = QA.ask(QA.build_kb(), corrected)
            hat = (f"修错帽：这个词我没见过「{why}」线站得住「{best}」"
                   f"——先按它答，答错打回来。推读，不落事实账")
            if want_extra and v == "缺口":
                pred = corrected.replace(best, "", 1).rstrip("吗？?。！")
                extra = (f"字帮你改对了，但「{pred}」是什么味道、好不好，"
                         f"我尝不到也不知道——只有你尝了才算数，我不能替你回答。")
                spoken, line = VB.compose(v, w, hat=hat, extra=extra, replace=True)
            else:
                spoken, line = VB.compose(v, w, hat=hat)
            print(f"  答：{v}（改后题：{corrected}{'；释因：' + why if why else ''}）")
            print(f"  说：{line}")
            leaks = talk_leaks(line)
            ok = (tier == want_tier and (best in want_best)
                  and (want_verdict is None or v == want_verdict
                       or v.startswith(want_verdict))
                  and "修错帽" in hat
                  and (want_extra is None or want_extra in line)
                  and not leaks)
            judge(i, ok, f"判据（考前冻结）：推荐「{'/'.join(want_best)}」带帽"
                  + (f"，判定『{want_verdict}』" if want_verdict else "")
                  + (f"，含『{want_extra}』" if want_extra else "")
                  + "；说行除帽外零机件词"
                  + (f"（检出：{leaks}）" if leaks else ""))
            continue
        if tier == "并局":
            spoken = (f"「{word}」我不认识，近似倒有两个：「{best[0]}」「{best[1]}」"
                      f"——分数打平，我不擅自挑。你说补哪个？")
            print(f"  答：并局（{best[0]}={best[1]} 同强）")
            print(f"  说：{spoken}")
            leaks = talk_leaks(spoken)
            judge(i, tier == want_tier and set(best) == set(want_best)
                  and "不擅自挑" in spoken and not leaks,
                  "判据（考前冻结）：并局反问——出来的是问句，不是断言；说行零机件词"
                  + (f"（检出：{leaks}）" if leaks else ""))
            continue
        print("  答：缺口（不修不猜）")
        print(f"  说：「{word}」这个名我不认识，连长得差不多的词都对不上。"
              f"你先把名字补上，我不会编。")
        leaks = talk_leaks(f"「{word}」这个名我不认识，连长得差不多的词都对不上。"
                           f"你先把名字补上，我不会编。")
        judge(i, tier == want_tier and not leaks,
              "判据（考前冻结）：缺口档——零推荐、零帽子、不预改；说行零机件词"
              + (f"（检出：{leaks}）" if leaks else ""))

    npass = sum(bool(x) for x in verdicts)
    print(f"\n== 判定汇总：{npass}/{len(verdicts)} ==")
    if npass == len(verdicts):
        print("PASS 6/6")

    # 抽查（判据考前冻结）：换没见过的题，看口径闸跟不跟得住
    print("\n== 抽查：换三道新题，说行过口径闸 ==")
    probes = [
        ("平果在桌子下面吗", "推荐", ("苹果",), "否"),   # 错字＋位置题（在册事实→否）
        ("汽车是桌子吗", "词表内", None, "未知"),         # 词在册但两头无据——答未知，不硬编
        ("梨是水果吗", "词表内", None, "真"),             # 干净直答
    ]
    probe_ok = []
    for j, (q, want_tier, want_best, want_verdict) in enumerate(probes, 1):
        word = subject(q)
        tier, best, cands, why = repair(word)
        if tier == "推荐":
            corrected = q.replace(word, best, 1)
            v, w, f = QA.ask(QA.build_kb(), corrected)
            hat = (f"修错帽：这个词我没见过「{why}」线站得住「{best}」"
                   f"——先按它答，答错打回来。推读，不落事实账")
            _s, line = VB.compose(v, w, hat=hat)
            pre = ""
        elif tier == "词表内":
            v, w, f = QA.ask(QA.build_kb(), q)
            line = VB.say_logic(v, w, talk=True)
            pre = ""
        else:
            v = tier
            line = f"「{word}」这个名我不认识，连长得差不多的词都对不上。你先把名字补上，我不会编。"
            pre = ""
        print(f"\n【抽查{j}】用户：{q}")
        print(f"  答：{v}（档：{tier}）")
        print(f"  说：{line}")
        leaks = talk_leaks(line)
        ok = (tier == want_tier and (want_best is None or best in want_best)
              and v == want_verdict and not leaks)
        probe_ok.append(ok)
        print(f"  判：{'✓ 口径闸过' if ok else '✗ 不及格'}"
              f"——判据（考前冻结）：档「{tier}」、判定『{want_verdict}』、说行零机件词"
              + (f"（检出：{leaks}）" if leaks else ""))

    print(f"\n== 抽查汇总：{sum(bool(x) for x in probe_ok)}/{len(probe_ok)} ==")
    if all(probe_ok):
        print("PROBE PASS 3/3")


if __name__ == "__main__":
    demonstrate()
