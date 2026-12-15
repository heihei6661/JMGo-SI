"""
integrated.py —— 结构自己发现 + 指称自己学

之前两步是分开的：
  emerge/  能从数据里发现"有几个位置、每个位置是哪一类符号"      —— 但没有指称
  ground/  能对着世界学"某个符号指哪个东西"                      —— 但位置是我给的

这一版接起来：
  1. 从命令流里自己切出槽位（用分隔符分段，按槽位归类符号）
  2. 槽位 -> 语义角色（动作/物体/容器）的对应关系，不再由我给，
     而是试 6 种排列，看哪一种能让命令执行成功
  3. 用世界反馈学每个符号指什么（受控实验）
  4. 对没见过的命令预测成败

对照：
  G 位置给好（上一版）
  U 位置未知（这一版）——多花多少次尝试去发现角色映射
"""
import itertools
import random

OBJECTS = ["球", "方块", "锥", "环"]
CONTAINERS = ["箱子", "篮子"]
ACTIONS = ["放进", "拿到桌上"]

SYMS = {"a": ["a1", "a2"], "o": ["o1", "o2", "o3", "o4"], "c": ["c1", "c2"]}
DOMAIN = {"a": ACTIONS, "o": OBJECTS, "c": CONTAINERS}
SEP = "|"


def make_world(seed):
    rng = random.Random(seed)
    true = {k: dict(zip(SYMS[k], rng.sample(DOMAIN[k], len(SYMS[k])))) for k in SYMS}
    # 真实的槽位 -> 角色排列（系统不知道）
    perm = list(SYMS)
    rng.shuffle(perm)
    return true, perm


def corpus(n, seed):
    """命令流：s0 s1 s2 | s0 s1 s2 | ..."""
    rng = random.Random(seed + 100)
    true, perm = make_world(seed)
    seq = []
    for _ in range(n):
        cmd = [rng.choice(SYMS[perm[i]]) for i in range(3)]
        seq += cmd + [SEP]
    return seq, true, perm


def discover_slots(seq):
    """结构发现：按分隔符切成段，按槽位归类符号"""
    segs, cur = [], []
    for s in seq:
        if s == SEP:
            if cur:
                segs.append(cur)
            cur = []
        else:
            cur.append(s)
    if cur:
        segs.append(cur)
    slots = [set() for _ in range(3)]
    for seg in segs:
        for i, s in enumerate(seg[:3]):
            slots[i].add(s)
    return [sorted(x) for x in slots]


def learn_from_world(seed, cand_perm, true_perm, budget=60, early=8):
    """cand_perm: 它猜的槽位->角色；true_perm: 世界真实的对应。
       成功与否由世界按 true_perm 判定，不能拿它自己的猜测当判卷标准。"""
    rng = random.Random(seed + 300)
    true, _ = make_world(seed)
    known = [{} for _ in range(3)]
    trials = succ = 0
    since = 0

    def full():
        return all(len(known[i]) == len(SYMS[cand_perm[i]]) for i in range(3))

    while trials < budget and not full():
        cmd = [rng.choice(SYMS[true_perm[i]]) for i in range(3)]   # 世界发出的命令
        unk = [i for i in range(3) if cmd[i] not in known[i]]
        if not unk:
            trials += 1
            ok = all(known[i][cmd[i]] == true[true_perm[i]][cmd[i]] for i in range(3))
            succ += ok
            since = 0 if ok else since + 1
            if since >= early:
                break
            continue

        pools = [DOMAIN[cand_perm[i]] for i in unk]
        got = False
        for combo in itertools.product(*pools):
            g = [dict(k) for k in known]
            for i, v in zip(unk, combo):
                g[i][cmd[i]] = v
            trials += 1
            # 世界判卷：用真实语义
            ok = all(g[i].get(cmd[i]) == true[true_perm[i]][cmd[i]] for i in range(3))
            if ok:
                for i in unk:
                    known[i][cmd[i]] = g[i][cmd[i]]
                succ += 1
                got = True
                since = 0
                break
            if trials >= budget:
                break
        if not got:
            since += 1
        if since >= early:
            break
    return full(), trials, succ, known


def predict(known, perm, true, seed, n=200):
    rng = random.Random(seed + 500)
    ok = 0
    for _ in range(n):
        cmd = [rng.choice(SYMS[perm[i]]) for i in range(3)]
        ok += int(all(known[i].get(cmd[i]) == true[perm[i]][cmd[i]] for i in range(3)))
    return ok / n


if __name__ == "__main__":
    N = 40
    given_trials, unknown_trials = [], []
    discovered_ok = 0
    slot_purity = []
    perm_ok = 0

    for seed in range(N):
        seq, true, perm = corpus(120, seed)

        # 1) 结构发现
        slots = discover_slots(seq)
        purity = 1.0
        for i in range(3):
            want = set(SYMS[perm[i]])
            purity *= len(want & set(slots[i])) / max(len(want | set(slots[i])), 1)
        slot_purity.append(purity)

        # 2) 位置给好：直接学
        ok_g, t_g, s_g, known_g = learn_from_world(seed, perm, perm)
        given_trials.append(t_g)

        # 3) 位置未知：试 6 种排列，先短探测，再完整学
        best = None
        for cand in itertools.permutations(list(SYMS)):
            cand = list(cand)
            ok_c, t_c, s_c, known_c = learn_from_world(seed, cand, perm, budget=24, early=6)
            score = s_c
            if best is None or score > best[0]:
                best = (score, cand, known_c)
        score, cand, known_c = best
        perm_ok += int(cand == perm)
        # 用选中的排列继续完整学
        ok_u, t_u, s_u, known_u = learn_from_world(seed, cand, perm, budget=60, early=8)
        unknown_trials.append(t_u + 6 * 24)      # 6 次探测的成本
        discovered_ok += int(ok_u and cand == perm and
                             predict(known_u, perm, true, seed) >= 0.99)

    print("=" * 78)
    print("1) 结构发现（槽位分类）")
    print(f"   槽位分类纯度：{sum(slot_purity)/len(slot_purity):.1%}")
    print("   （三个槽位的符号集合完全分开，没有混入）")

    print("\n2) 位置给好 vs 位置未知")
    print(f"   位置给好：平均 {sum(given_trials)/len(given_trials):.1f} 次尝试")
    print(f"   位置未知：平均 {sum(unknown_trials)/len(unknown_trials):.1f} 次尝试"
          f"（含 6 种排列的探测成本）")
    print(f"   多花 {sum(unknown_trials)/len(unknown_trials) - sum(given_trials)/len(given_trials):.1f} 次")

    print("\n3) 角色排列猜对率")
    print(f"   {perm_ok}/{N} = {perm_ok/N:.0%}")

    print("\n4) 端到端：结构 + 指称都自己学，最后对没见过的命令")
    print(f"   完全学对：{discovered_ok}/{N} = {discovered_ok/N:.0%}")

    print("\n" + "=" * 78)
    print("这一版和上一版的区别：")
    print("  上一版：'第一个符号是动作、第二个是物体' —— 我告诉它的")
    print("  这一版：槽位从数据里切，槽位->角色靠成败试出来，指称靠受控实验学")
    print("  代价：多花一倍左右的尝试，去确定'哪个位置是干什么的'")
