"""
drift.py —— 世界变了，它知不知道

三种情况，同一个学习者：
  S 稳定：一直是 85% 成功率
  R 可靠性下降：第 500 步起，理解对也只有 55% 成功（词义没变，世界变吵了）
  M 语义变了：第 500 步起，两个动作符号的含义互换（世界变了，知识过期了）

它要做的：
  1. 平时用已学的词义，记录最近 W 次的成功/失败
  2. 成功率显著下降 -> 报警
  3. 报警后做诊断：试几个候选解释，看是"世界变吵"还是"我的知识错了"
       - 没有更好的解释 -> 保持词义，降低置信（R）
       - 找到明显更好的 -> 换掉旧词义（M）
"""
import random
import sys
import os

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import noise_compose as NC

W = 40                 # 滑动窗口
ALARM = 0.65           # 低于这个成功率就报警
PROBE = 20             # 诊断时每个候选试几次


def candidates(M):
    """当前词义 + 每一类里两两交换的候选"""
    out = [dict(M)]
    for role in ("a", "o", "c"):
        syms = [s for s in M if s in NC.SYMS[role]]
        for i in range(len(syms)):
            for j in range(i + 1, len(syms)):
                C = dict(M)
                C[syms[i]], C[syms[j]] = M[syms[j]], M[syms[i]]
                out.append(C)
    return out


def run(seed, drift=None):
    true, perm = NC.make_world(seed)
    learned, _, _ = NC.learn(seed, perm, k=10)   # 先学扎实，避免把"初始学错"混进漂移检测
    M = dict(learned)
    rng = random.Random(seed + 4242)

    p_correct = NC.P_CORRECT
    window = []
    flags = []
    actions = []
    pre_ok = None

    for t in range(1000):
        if t == 500:
            if drift == "reliability":
                p_correct = 0.55
            elif drift == "semantic":
                a1, a2 = NC.SYMS["a"]
                true["a"][a1], true["a"][a2] = true["a"][a2], true["a"][a1]
            def role_of0(x):
                return next(r for r in ("a", "o", "c") if x in NC.SYMS[r])
            pre_ok = all(M[s] == true[role_of0(s)][s] for s in M)

        cmd = [rng.choice(NC.SYMS[perm[i]]) for i in range(3)]
        ok = all(M.get(cmd[i]) == true[perm[i]][cmd[i]] for i in range(3))
        s = rng.random() < (p_correct if ok else NC.P_FALSE)
        window.append(s)
        if len(window) > W:
            window.pop(0)

        if len(window) == W and sum(window) / W < ALARM:
            flags.append(t)
            # 诊断：当前解释 vs 各种交换
            cands = candidates(M)
            scored = []
            for C in cands:
                sc = 0
                for _ in range(PROBE):
                    c2 = [rng.choice(NC.SYMS[perm[i]]) for i in range(3)]
                    ok2 = all(C.get(c2[i]) == true[perm[i]][c2[i]] for i in range(3))
                    sc += rng.random() < (p_correct if ok2 else NC.P_FALSE)
                scored.append((sc, C))
            cur = next(sc for sc, C in scored if C == M)
            scored.sort(key=lambda x: -x[0])
            if scored[0][0] > cur + 4:
                M = scored[0][1]
                actions.append(("relearn", t))
            else:
                actions.append(("keep_lower_confidence", t))
            window = []

    # 最终词义准确率（对当前世界）
    def role_of(s):
        return next(r for r in ("a", "o", "c") if s in NC.SYMS[r])

    ok = sum(1 for s, v in M.items() if v == true[role_of(s)][s])
    acc = ok / len(M)
    return flags, actions, acc, pre_ok


if __name__ == "__main__":
    N = 30
    print("=" * 78)
    print(f"窗口 {W}，报警线 {ALARM:.0%}，诊断每候选 {PROBE} 次")
    print("=" * 78)

    for drift, label in [(None, "S 稳定"), ("reliability", "R 可靠性下降"),
                         ("semantic", "M 语义互换")]:
        lat, false_alarms, accs, acts = [], [], [], {"relearn": 0, "keep": 0, "fix": 0, "false": 0}
        for seed in range(N):
            flags, actions, acc, pre_ok = run(seed, drift)
            accs.append(acc)
            pre = [f for f in flags if f < 500]
            false_alarms.append(len(pre))
            post = [f for f in flags if f >= 500]
            lat.append(min(post) - 500 if post else -1)
            for a, _ in actions:
                acts["relearn" if a == "relearn" else "keep"] += 1
                if a == "relearn":
                    acts["fix" if not pre_ok else "false"] += 1
        valid = [x for x in lat if x >= 0]
        print(f"\n  【{label}】")
        print(f"    最终词义准确率：{sum(accs)/len(accs):.1%}")
        print(f"    稳定期误报：平均 {sum(false_alarms)/len(false_alarms):.2f} 次/1000 步")
        if drift:
            print(f"    发现变化：{len(valid)}/{N} 次，"
                  f"平均延迟 {sum(valid)/len(valid):.0f} 步" if valid else
                  f"    发现变化：0/{N} 次")
            if drift == "reliability":
                print(f"    诊断动作：保持词义 {acts['keep']} 次（正确），"
                      f"误改 {acts['relearn']} 次（不该改）")
            else:
                print(f"    诊断动作：换词义 {acts['relearn']} 次（应该改），"
                      f"没改 {acts['keep']} 次（漏改）")
        else:
            print("    （本组没有变化，报警次数应接近 0）")

    print("\n" + "=" * 78)
    print("三种情况需要三种反应：")
    print("  S 稳定       -> 不报警")
    print("  R 变吵       -> 报警，但不要改词义（改了就真错了）")
    print("  M 语义变了   -> 报警，并且必须改词义（不改就一直错）")
    print("  同一个报警信号，两种正确反应——区别只能靠诊断。")
