"""
meaning.py —— 从"句子怎么搭"到"句子在说什么"

前面所有实验里，符号的意思只由它和别的符号的关系定义（共现、位置、后继）。
这一版换掉意义的来源：**符号指什么，只能通过"做了之后成不成功"来学。**

场景：
  世界里有 4 个物体、2 个容器、2 种动作（放进容器 / 拿到桌上）。
  命令是三个符号：[动作符号, 物体符号, 容器符号]。
  语法位置是已知的（第一个是动作、第二个是物体、第三个是容器），
  但每个符号**指哪个物体/动作/容器，完全不知道**。

  执行一条命令，只有一个反馈：成功 / 失败。
  没有标签、没有共现统计、没有"这个符号通常跟谁一起出现"。

两种学习方式：
  R 随机猜：每次随便给一个解释，成功就记住
  C 受控实验：一次只改一个未知符号，其他固定——像做对照实验

指标：
  1) 认全所有符号要试几次
  2) 认全之后，对没见过的命令预测成功/失败的准确率
  3) 换一套符号（同一世界），重新学要几次
"""
import itertools
import random

OBJECTS = ["球", "方块", "锥", "环"]
CONTAINERS = ["箱子", "篮子"]
ACTIONS = ["放进", "拿到桌上"]

A_SYMS = ["a1", "a2"]
O_SYMS = ["o1", "o2", "o3", "o4"]
C_SYMS = ["c1", "c2"]


def make_world(seed=0, rename=False):
    rng = random.Random(seed)
    true = {
        "a": dict(zip(A_SYMS, rng.sample(ACTIONS, len(A_SYMS)))),
        "o": dict(zip(O_SYMS, rng.sample(OBJECTS, len(O_SYMS)))),
        "c": dict(zip(C_SYMS, rng.sample(CONTAINERS, len(C_SYMS)))),
    }
    syms = {"a": list(A_SYMS), "o": list(O_SYMS), "c": list(C_SYMS)}
    if rename:
        mapping = {}
        for cat in syms:
            new = [f"{cat.upper()}{i}" for i in range(len(syms[cat]))]
            rng.shuffle(new)
            mapping.update(dict(zip(syms[cat], new)))
        true = {cat: {mapping[s]: v for s, v in true[cat].items()} for cat in true}
        syms = {cat: [mapping[s] for s in syms[cat]] for cat in syms}
    return true, syms


def random_command(syms, rng):
    return (rng.choice(syms["a"]), rng.choice(syms["o"]), rng.choice(syms["c"]))


def succeeds(cmd, guess, true):
    """命令的期望效果 vs 你的理解：三项全对才算成功"""
    cats = ("a", "o", "c")
    return all(guess[cat].get(cmd[i]) == true[cat][cmd[i]] for i, cat in enumerate(cats))


def learn(seed=0, strategy="controlled", max_trials=500, rename=False):
    rng = random.Random(seed + 1000)
    true, syms = make_world(seed, rename=rename)
    known = {"a": {}, "o": {}, "c": {}}
    trials = 0

    def complete():
        return all(len(known[c]) == len(syms[c]) for c in syms)

    while not complete() and trials < max_trials:
        # 选一条包含未知符号的命令
        cmd = random_command(syms, rng)
        cats = ("a", "o", "c")
        unknown = [i for i, c in enumerate(cats) if cmd[i] not in known[c]]
        if not unknown:
            continue

        if strategy == "random":
            guess = {c: dict(known[c]) for c in cats}
            for i in unknown:
                guess[cats[i]][cmd[i]] = rng.choice(
                    {"a": ACTIONS, "o": OBJECTS, "c": CONTAINERS}[cats[i]])
            trials += 1
            if succeeds(cmd, guess, true):
                for i in unknown:
                    known[cats[i]][cmd[i]] = guess[cats[i]][cmd[i]]
        else:
            # 受控：保持已知符号不变，只枚举未知项（一次只动一个未知量）
            pools = [{"a": ACTIONS, "o": OBJECTS, "c": CONTAINERS}[cats[i]] for i in unknown]
            done = False
            for combo in itertools.product(*pools):
                guess = {c: dict(known[c]) for c in cats}
                for i, v in zip(unknown, combo):
                    guess[cats[i]][cmd[i]] = v
                trials += 1
                if succeeds(cmd, guess, true):
                    for i in unknown:
                        known[cats[i]][cmd[i]] = guess[cats[i]][cmd[i]]
                    done = True
                    break
                if trials >= max_trials:
                    break
            _ = done
    return known, true, syms, trials


def predict_accuracy(known, true, syms, seed=0, n=200):
    rng = random.Random(seed + 2000)
    ok = 0
    for _ in range(n):
        cmd = random_command(syms, rng)
        cats = ("a", "o", "c")
        guess = {c: {s: known[c].get(s) for s in syms[c]} for c in cats}
        # 用学到的映射预测：是否能正确理解
        ok += int(succeeds(cmd, guess, true))
    return ok / n


if __name__ == "__main__":
    print("=" * 78)
    print("任务：命令 = [动作, 物体, 容器] 三个符号；只有成功/失败反馈")
    print("      符号指什么完全不知道，位置语法已知")
    print("=" * 78)

    for strat, label in [("random", "R 随机猜"), ("controlled", "C 受控实验")]:
        trials = []
        accs = []
        for s in range(50):
            known, true, syms, t = learn(s, strat)
            trials.append(t)
            accs.append(predict_accuracy(known, true, syms, s))
        print(f"\n  【{label}】")
        print(f"    认全 8 个符号平均需要 {sum(trials)/len(trials):.1f} 次尝试")
        print(f"    认全后对没见过的命令，理解准确率 {sum(accs)/len(accs):.1%}")

    print("\n" + "=" * 78)
    print("换一套符号（同一世界），重新学")
    for strat, label in [("random", "R 随机猜"), ("controlled", "C 受控实验")]:
        trials = []
        accs = []
        for s in range(30):
            known, true, syms, t = learn(s, strat, rename=True)
            trials.append(t)
            accs.append(predict_accuracy(known, true, syms, s))
        print(f"  {label}: 平均 {sum(trials)/len(trials):.1f} 次，"
              f"准确率 {sum(accs)/len(accs):.1%}")

    print("\n" + "=" * 78)
    print("这个实验和前面所有实验的区别")
    print("  前面：符号的意思 = 它和别的符号的关系（共现、位置、后继）")
    print("  这里：符号的意思 = 它对世界造成了什么后果，以及这个后果对不对")
    print("  前者再准，也答不出'这个符号指哪个物体'。")
