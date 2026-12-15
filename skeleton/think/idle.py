"""
idle.py —— 空闲循环：没有人提问，它自己决定查什么、提什么假设、验不验得过

语料里埋了三个稀有符号：
  M   只出现在动词前       -> 真规律
  M2  只出现在限定词前     -> 真规律
  M3  随机插入             -> 假规律（看上去也有"强关联"，因为样本少）

流程（全程无输入）：
  1. 自己发现类别（显著邻居聚类）
  2. 自己的例外簿里列出候选（稀有的强关联）
  3. 按显著性排序：支持度 × 提升倍数 × 该假设覆盖的类别大小
  4. 抽象：把个案里的右边符号换成它自己发现的类
  5. 留出集验证：精确率 ≥ 90% 且出现 ≥ 5 次才收下
  6. 记录的记录，丢的丢，继续下一个
"""
import os
import random
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "emerge"))
from fractions import Fraction

import predict as P
import registers as R

DET = P.DET
NOUN = P.NOUN
VERB = P.VERB
PERIOD, BOUND = P.PERIOD, P.BOUND
NOISE, MARK, MARK2, MARK3 = 12, 13, 14, 15

TRUE = dict(P.TRUE)
TRUE.update({MARK: "标记", MARK2: "标记2", MARK3: "标记3"})


def name(s):
    if s in TRUE:
        idx = s - min(x for x in TRUE if TRUE[x] == TRUE[s]) + 1
        return f"{TRUE[s]}{idx}"
    return f"#{s}"


def corpus(n_sent, seed, noise_p=0.18, mark_p=0.10, mark2_p=0.07, mark3_p=0.05):
    rng = random.Random(seed)
    seq = []
    for _ in range(n_sent):
        sent = [rng.choice(DET), rng.choice(NOUN), rng.choice(VERB),
                rng.choice(DET), rng.choice(NOUN), PERIOD, BOUND]
        if rng.random() < mark_p:
            sent.insert(2, MARK)                 # 动词前
        if rng.random() < mark2_p:
            sent.insert(0, MARK2)                # 第一个限定词前
        out = []
        for s in sent:
            if rng.random() < noise_p:
                out.append(NOISE)
            out.append(s)
            if rng.random() < mark3_p:
                out.append(MARK3)                # 随机位置
        seq += out
    return seq


def discover(seq):
    return R.discover(seq)


def transparent_symbols(seq, c1, c2, N, min_freq=0.03, tv_th=Fraction(3, 10)):
    """自己认噪声：它的'下一个符号'分布和全局分布几乎一样（TV 距离小）。
       真实符号的邻居分布是偏的，所以 TV 大。全整数/有理数运算。"""
    syms = sorted(c1)
    out = set()
    for s in c1:
        if c1[s] < min_freq * len(seq):
            continue
        num = sum(abs(c2[(s, x)] * N - c1[s] * c1[x]) for x in syms)
        tv = Fraction(num, 2 * c1[s] * N)
        if tv < tv_th:
            out.add(s)
    return out


def candidates(c1, c2, N, cls_of, train_len, max_support=60,
               min_lift=Fraction(2, 1), min_train_prec=0.9):
    """例外簿：支持度不高、关联强、而且用训练集自估已经够准。
       —— 先在训练集上自估精确率，不到 90% 的候选不值得去查（想清楚再问）。"""
    best = {}
    for (a, b), cnt in c2.items():
        if cnt < 3 or cnt > max_support:
            continue
        if P.lift(a, b, c1, c2, N) < min_lift:
            continue
        key = (a, cls_of.get(b))
        if key not in best or cnt > best[key][1]:
            best[key] = (b, cnt)
    out = []
    for (a, cls), (b, cnt) in best.items():
        size = sum(1 for s in cls_of if cls_of[s] == cls)
        in_cls = sum(c for (x, y), c in c2.items() if x == a and cls_of.get(y) == cls)
        prec = in_cls / max(c1[a], 1)
        if prec < min_train_prec:
            continue
        lift = float(P.lift(a, b, c1, c2, N))
        out.append(dict(a=a, b=b, cls=cls, support=cnt, lift=lift, size=size,
                        td_prec=prec, score=cnt * lift * size * prec))
    return sorted(out, key=lambda d: -d["score"])


def verify(cand, cls_of, test):
    a, cls = cand["a"], cand["cls"]
    occ = [y for x, y in zip(test, test[1:]) if x == a]
    hit = sum(1 for y in occ if cls_of.get(y) == cls)
    base_occ = [y for x, y in zip(test, test[1:])]
    base = sum(1 for y in base_occ if cls_of.get(y) == cls) / max(len(base_occ), 1)
    return dict(n=len(occ), prec=hit / max(len(occ), 1), base=base,
                ok=(len(occ) >= 5 and hit / max(len(occ), 1) >= 0.9))


def run(train, test, budget=8, order="salience", seed=0):
    c1r, c2r, Nr = P.pair_stats(train)
    trans = transparent_symbols(train, c1r, c2r, Nr)
    tr = [s for s in train if s not in trans]
    te = [s for s in test if s not in trans]
    c1, c2, N, groups, cls_of = discover(tr)
    cands = candidates(c1, c2, N, cls_of, len(tr))
    if order == "random":
        random.Random(seed).shuffle(cands)
    beliefs, log = [], []
    for cand in cands[:budget]:
        r = verify(cand, cls_of, te)
        log.append((cand, r))
        if r["ok"]:
            beliefs.append(cand)
    return beliefs, log, len(cands)


if __name__ == "__main__":
    train = corpus(400, seed=1)
    test = corpus(200, seed=2)
    c1, c2, N, groups, cls_of = discover(train)
    cands = candidates(c1, c2, N, cls_of, len(train))

    print("=" * 76)
    print("它自己发现的类别（无标注）")
    for i, (g, ms) in enumerate(sorted(groups.items(), key=lambda kv: -len(kv[1]))):
        print(f"  类{i}: {[name(m) for m in sorted(ms)]}")

    print("\n" + "=" * 76)
    print(f"自己的例外簿：{len(cands)} 条候选（按显著性排序，无任何外部提示）")
    for d in cands:
        print(f"  {name(d['a'])} → 类{d['cls']}（个案是 {name(d['b'])}）  "
              f"支持 {d['support']:3d}  提升 {d['lift']:.2f}  "
              f"类大小 {d['size']}  得分 {d['score']:.1f}")

    print("\n" + "=" * 76)
    print("开始自己查（无输入）")
    c1r, c2r, Nr = P.pair_stats(train)
    trans = transparent_symbols(train, c1r, c2r, Nr)
    print(f"\n  自己认出的噪声（透明符号）：{[name(s) for s in trans]}")

    beliefs, log, n = run(train, test)
    for i, (cand, r) in enumerate(log, 1):
        verdict = "接受" if r["ok"] else "丢弃"
        print(f"\n  第{i}轮：{name(cand['a'])} → 类{cand['cls']}"
              f"（个案 {name(cand['b'])}）")
        print(f"    假设：{name(cand['a'])} 后面跟的是【类{cand['cls']}】")
        print(f"    留出验证：出现 {r['n']} 次，命中 {r['prec']:.1%}；"
              f"不看它的基准 {r['base']:.1%}")
        print(f"    -> {verdict}")

    print("\n" + "=" * 76)
    print(f"最终收下的信念 {len(beliefs)} 条：")
    for b in beliefs:
        print(f"  {name(b['a'])} → 类{b['cls']}")
    print("\n  其中真规律是 M→动词类、M2→限定词类；M3 是随机噪声，应该被丢掉。")
    print(f"  真实情况：{name(MARK)} 在动词前，{name(MARK2)} 在限定词前，{name(MARK3)} 随机。")

    print("\n" + "=" * 76)
    print("显著性排序 vs 随机排序（各 100 次，看多快能收下两条真规律）")
    hit_s, hit_r, false_s, false_r = [], [], [], []
    for s in range(100):
        bs, _, _ = run(train, test, order="salience")
        br, _, _ = run(train, test, order="random", seed=s)
        hit_s.append(sum(1 for b in bs if b["a"] in (MARK, MARK2)))
        hit_r.append(sum(1 for b in br if b["a"] in (MARK, MARK2)))
        false_s.append(sum(1 for b in bs if b["a"] == MARK3))
        false_r.append(sum(1 for b in br if b["a"] == MARK3))
    avg = lambda x: sum(x) / len(x)
    print(f"  显著性：平均收下真规律 {avg(hit_s):.2f}/2，误收噪声 {avg(false_s):.2f}")
    print(f"  随机  ：平均收下真规律 {avg(hit_r):.2f}/2，误收噪声 {avg(false_r):.2f}")
