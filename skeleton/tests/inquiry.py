"""
inquiry.py —— 自己生成问题：主动提问、用先验排序、学边界、认歧义

世界：
  64 个概念，每个由 6 个可观测二值属性定义。
  第 7 个属性不可观测：问它，神谕只回 unknown。
  两个双胞胎与全零概念共享全部 6 个可观测属性 -> 永远分不出来，应报歧义。

先验（关键）：
  90% 的情况落在 4 个概念上，10% 摊在其余 60 个上。
  固定顺序不知道先验；主动提问应该先问能切开这 4 个的问题。

指标：
  按先验加权的平均问题数、识别/歧义正确率、unknown 次数。
对照：随机选、固定顺序。
"""
import itertools
import random
import math

OBS = 6
HID = 6


def all_concepts():
    cs = [(bits, 0) for bits in itertools.product([0, 1], repeat=OBS)]
    cs += [((0,) * OBS, 1), ((0,) * OBS, 2)]
    return cs


CONCEPTS = all_concepts()
COMMON_OBS = {(0, 0, 0, 0, 0, 0), (0, 0, 0, 0, 0, 1),
              (0, 0, 0, 0, 1, 0), (0, 0, 0, 0, 1, 1)}
_common = [c for c in CONCEPTS if c[0] in COMMON_OBS]
_rare = [c for c in CONCEPTS if c[0] not in COMMON_OBS]
PRIOR = {c: (0.9 / len(_common) if c in _common else 0.1 / len(_rare))
         for c in CONCEPTS}

LITS = [(a, v) for a in range(OBS + 1) for v in (0, 1)]
QUESTIONS = [(l,) for l in LITS] + \
            [(l1, l2) for l1, l2 in itertools.combinations(LITS, 2) if l1[0] != l2[0]]


def answer(q, c):
    if any(a == HID for a, _ in q):
        return None
    return int(all(c[0][a] == v for a, v in q))


def obs_profile(c):
    return c[0]


def entropy(ws):
    s = sum(ws)
    if s <= 0:
        return 0.0
    return -sum(w / s * math.log2(w / s) for w in ws if w > 0)


def best_question(H, banned, prior):
    best = None
    for q in QUESTIONS:
        if any(a in banned for a, _ in q):
            continue
        yes = [c for c in H if answer(q, c) == 1]
        no = [c for c in H if answer(q, c) == 0]
        if not yes or not no:
            continue
        py = sum(prior[c] for c in yes)
        pn = sum(prior[c] for c in no)
        exp = py * entropy([prior[c] for c in yes]) + pn * entropy([prior[c] for c in no])
        key = (-exp, -len(q))
        if best is None or key > best[0]:
            best = (key, q)
    return best[1] if best else None


def outcome(H):
    if len({obs_profile(c) for c in H}) == 1:
        return ("identified" if len(H) == 1 else "ambiguous"), len(H)
    return None


def run_active(target):
    H = list(CONCEPTS)
    banned = set()
    qs = unknown = 0
    while True:
        o = outcome(H)
        if o:
            return qs, o, unknown
        q = best_question(H, banned, PRIOR)
        if q is None:
            return qs, ("ambiguous", len(H)), unknown
        a = answer(q, target)
        qs += 1
        if a is None:
            unknown += 1
            for attr, _ in q:
                banned.add(attr)
            continue
        H = [c for c in H if answer(q, c) == a]


def run_random(target, rng):
    H = list(CONCEPTS)
    banned = set()
    qs = unknown = 0
    while True:
        o = outcome(H)
        if o:
            return qs, o, unknown
        pool = [q for q in QUESTIONS if not any(a in banned for a, _ in q)
                and any(answer(q, c) == 1 for c in H)
                and any(answer(q, c) == 0 for c in H)]
        if not pool:
            return qs, ("ambiguous", len(H)), unknown
        q = rng.choice(pool)
        a = answer(q, target)
        qs += 1
        if a is None:
            unknown += 1
            for attr, _ in q:
                banned.add(attr)
            continue
        H = [c for c in H if answer(q, c) == a]


def run_fixed(target):
    H = list(CONCEPTS)
    qs = 0
    for a in range(OBS):
        q = ((a, 1),)
        ans = answer(q, target)
        qs += 1
        if ans is not None:
            H = [c for c in H if answer(q, c) == ans]
    o = outcome(H)
    return qs, o if o else ("ambiguous", len(H)), 0


def correct(target, o):
    if obs_profile(target) == (0,) * OBS:
        return o[0] == "ambiguous"
    return o[0] == "identified" and o[1] == 1


if __name__ == "__main__":
    rng = random.Random(0)
    act_q = rnd_q = fix_q = 0.0
    act_ok = rnd_ok = fix_ok = 0.0
    act_unk = 0
    for target in CONCEPTS:
        w = PRIOR[target]
        q, o, u = run_active(target)
        act_q += w * q
        act_unk += u
        act_ok += w * correct(target, o)
        q2, o2, _ = run_random(target, rng)
        rnd_q += w * q2
        rnd_ok += w * correct(target, o2)
        q3, o3, _ = run_fixed(target)
        fix_q += w * q3
        fix_ok += w * correct(target, o3)

    print("=" * 86)
    print("自己生成问题：66 个概念，90% 先验落在 4 个概念上")
    print("=" * 86)
    print(f"{'策略':<12}{'先验加权问题数':>16}{'正确率':>10}{'unknown':>10}")
    print(f"{'主动生成':<12}{act_q:>16.2f}{act_ok:>10.0%}{act_unk:>10}")
    print(f"{'随机选':<12}{rnd_q:>16.2f}{rnd_ok:>10.0%}{'-':>10}")
    print(f"{'固定顺序':<12}{fix_q:>16.2f}{fix_ok:>10.0%}{'-':>10}")

    print("\n" + "=" * 86)
    print("分解：识别 vs 歧义")
    id_ok = amb_ok = id_n = amb_n = 0
    for target in CONCEPTS:
        q, o, u = run_active(target)
        if obs_profile(target) == (0,) * OBS:
            amb_n += 1
            amb_ok += int(o[0] == "ambiguous")
        else:
            id_n += 1
            id_ok += int(o[0] == "identified")
    print(f"   可识别概念：{id_ok}/{id_n}")
    print(f"   双胞胎/歧义：{amb_ok}/{amb_n}")
    print(f"   不可观测属性：主动策略 {act_unk} 次 unknown")

    print("\n" + "=" * 86)
    print("结论")
    print("  问题空间是现场组合的（单属性 + 两属性合取），不是固定题单。")
    print("  有先验时，主动策略先问能切开高概率子集的问题，问题数明显少于固定顺序。")
    print("  对双胞胎，它报告'歧义'，不猜一个。")
