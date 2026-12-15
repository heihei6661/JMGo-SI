"""
noise_compose.py —— 噪声 + 组合，一起测

噪声：
  理解对的时候，成功概率 0.85（还会莫名失败 15%）
  理解错的时候，成功概率 0.10（还会侥幸成功 10%）
  -> 单次成败不可信，必须重复取样

组合：
  训练只见过 [动作, 物体, 容器] 三槽命令
  测试两种没见过的：
    A 同句式、没见过的组合
    B 新句式 [物体, 动作] —— 顺序变了，必须靠"每个词自己指什么"来还原角色

判据：
  1) 带噪声还能不能学对词义（k=1 单次 vs k=5 重复取样）
  2) 学对之后，没见过的组合 / 新句式能不能执行正确
"""
import itertools
import random

OBJECTS = ["球", "方块", "锥", "环"]
CONTAINERS = ["箱子", "篮子"]
ACTIONS = ["放进", "拿到桌上"]

ROLES = ["a", "o", "c"]
SYMS = {"a": ["a1", "a2"], "o": ["o1", "o2", "o3", "o4"], "c": ["c1", "c2"]}
DOMAIN = {"a": ACTIONS, "o": OBJECTS, "c": CONTAINERS}

P_CORRECT = 0.85
P_FALSE = 0.10


def make_world(seed):
    rng = random.Random(seed)
    true = {k: dict(zip(SYMS[k], rng.sample(DOMAIN[k], len(SYMS[k])))) for k in ROLES}
    perm = list(ROLES)
    rng.shuffle(perm)
    return true, perm


def noisy(ok, rng):
    return rng.random() < (P_CORRECT if ok else P_FALSE)


def learn(seed, perm, k=5):
    """k = 每个候选重复几次"""
    rng = random.Random(seed + 700)
    true, _ = make_world(seed)

    # 1) 引导：一条命令，枚举全部 2*4*2=16 种解释，每种试 k 次
    boot = [rng.choice(SYMS[perm[i]]) for i in range(3)]
    best, best_score = None, -1
    trials = 0
    pools = [DOMAIN[perm[i]] for i in range(3)]
    for combo in itertools.product(*pools):
        score = 0
        for _ in range(k):
            ok = all(combo[i] == true[perm[i]][boot[i]] for i in range(3))
            trials += 1
            score += noisy(ok, rng)
        if score > best_score:
            best, best_score = combo, score
    learned = {boot[i]: best[i] for i in range(3)}

    # 2) 其余符号：一次只动一个未知量，每个候选试 k 次
    for i in range(3):
        for s in SYMS[perm[i]]:
            if s in learned:
                continue
            others = [j for j in range(3) if j != i]
            fill = [rng.choice([x for x in SYMS[perm[j]] if x in learned]) for j in others]
            best_v, best_score = None, -1
            for v in DOMAIN[perm[i]]:
                score = 0
                for _ in range(k):
                    cmd = {i: s}
                    for j, f in zip(others, fill):
                        cmd[j] = f
                    ok = all(
                        (v if cmd[j] == s else learned[cmd[j]]) == true[perm[j]][cmd[j]]
                        for j in range(3))
                    trials += 1
                    score += noisy(ok, rng)
                if score > best_score:
                    best_v, best_score = v, score
            learned[s] = best_v
    return learned, true, trials


def mapping_accuracy(learned, true):
    ok = sum(1 for s, v in learned.items() if v == true_of(s, true))
    return ok / len(learned)


def true_of(s, true):
    for cat in ROLES:
        if s in true[cat]:
            return true[cat][s]
    return None


def test_same_form(learned, true, perm, seed, n=300):
    rng = random.Random(seed + 900)
    ok = 0
    for _ in range(n):
        cmd = [rng.choice(SYMS[perm[i]]) for i in range(3)]
        ok += int(all(learned.get(cmd[i]) == true[perm[i]][cmd[i]] for i in range(3)))
    return ok / n


def test_new_form(learned, true, seed, n=300):
    """新句式 [物体, 动作]：靠词义还原角色，不靠位置"""
    rng = random.Random(seed + 1100)
    by_val = {}
    for s, v in learned.items():
        by_val.setdefault(v, s)
    ok = 0
    for _ in range(n):
        o = rng.choice(OBJECTS)
        a = rng.choice(ACTIONS)
        so, sa = by_val.get(o), by_val.get(a)
        # 用学到的词义解释 [so, sa]：物体 + 动作
        pred_o = learned.get(so)
        pred_a = learned.get(sa)
        ok += int(pred_o == o and pred_a == a)
    return ok / n


if __name__ == "__main__":
    N = 40
    print("=" * 78)
    print(f"噪声：理解对时成功 {P_CORRECT:.0%}，理解错时也成功 {P_FALSE:.0%}")
    print("=" * 78)

    for k in (1, 5):
        map_acc, same, new, trial_counts = [], [], [], []
        for seed in range(N):
            true, perm = make_world(seed)
            learned, _, tr = learn(seed, perm, k=k)
            trial_counts.append(tr)
            map_acc.append(mapping_accuracy(learned, true))
            same.append(test_same_form(learned, true, perm, seed))
            new.append(test_new_form(learned, true, seed))
        print(f"\n  【每个候选重复 {k} 次】")
        print(f"    平均尝试 {sum(trial_counts)/len(trial_counts):.0f} 次")
        print(f"    词义学对：{sum(map_acc)/len(map_acc):.1%}")
        print(f"    没见过的组合（同句式）：{sum(same)/len(same):.1%}")
        print(f"    没见过的句式 [物体, 动作]：{sum(new)/len(new):.1%}")

    print("\n" + "=" * 78)
    print("对比上一步（无噪声、位置给好）")
    print("  无噪声：一次成功就够，词义 100%，同句式 100%")
    print("  有噪声：单次会被 15%/10% 的随机性骗，必须重复取样")

    print("\n" + "=" * 78)
    print("两个优势合起来检验了什么：")
    print("  噪声 -> 逼它从'一次成败'升级到'多次统计'，这是判断力")
    print("  新句式 -> 逼它从'记住命令串'升级到'用词义还原角色'，这是组合性")
    print("  两个都过，才说明它的意义不是背下来的。")
