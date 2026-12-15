"""
grow.py —— 接口自己长出来：从原始信号构造新通道

底层（物理）：
  6 个原始传感器 s0..s5，观测隐藏状态 z 的 2 个比特。
  但 s0/s2 共享一个 50% 的共模干扰 e，s1/s3 也共享 e。
  所以单独看任何一个传感器，与 z 的互信息约等于 0（纯噪声）。
  s4 是纯随机，s5 是常数 1。

系统能做的：
  用三输入布尔函数（256 种真值表）连接任意 3 个原始传感器，构造一个新通道。
  候选总数：C(6,3) * 256 = 5120。

生长准则（纯计数，无梯度、无神经网络）：
  1 选与 z 互信息最大的通道 c1
  2 选使 I(z; c1,c2) 增益最大的通道 c2
  3 增益 < 0.02 bit 就停

预期：
  单传感器 MI ≈ 0（共模噪声把它淹了）
  c1 = XOR(s0,s2) 或 XOR(s1,s3)  -> 恢复一个比特
  c2 = 另一个                    -> 联合恢复两个比特
  用原始固定接口：准确率 ≈ 25%（多数类）
  用长出来的接口：准确率 ≈ 95%+
"""
import numpy as np
import itertools

NAMES = ["s0", "s1", "s2", "s3", "s4", "s5"]


def make_data(n=3000, seed=0):
    rng = np.random.default_rng(seed)
    z = rng.integers(0, 4, n)
    b0 = z & 1
    b1 = (z >> 1) & 1
    e = rng.integers(0, 2, n)          # 共模干扰，50%
    ind = lambda: (rng.random(n) < 0.01).astype(int)

    s = np.zeros((n, 6), int)
    s[:, 0] = b0 ^ e ^ ind()           # 信号 + 共模噪声
    s[:, 2] = e ^ ind()                # 只带共模噪声的参考通道
    s[:, 1] = b1 ^ e ^ ind()
    s[:, 3] = e ^ ind()
    s[:, 4] = rng.integers(0, 2, n)    # 纯噪声
    s[:, 5] = 1                        # 常数
    return s, z


def mi(x, y, nx, ny):
    joint = np.bincount(x * ny + y, minlength=nx * ny).reshape(nx, ny).astype(float)
    joint /= joint.sum()
    px = joint.sum(1)
    py = joint.sum(0)
    out = 0.0
    for i in range(nx):
        for j in range(ny):
            if joint[i, j] > 0:
                out += joint[i, j] * np.log2(joint[i, j] / (px[i] * py[j]))
    return out


def channel(inputs, table, S):
    idx = (S[:, inputs[0]] << 2) | (S[:, inputs[1]] << 1) | S[:, inputs[2]]
    return (table >> idx) & 1


def describe(inputs, table):
    def val(idx, i):
        return [(idx >> 2) & 1, (idx >> 1) & 1, idx & 1][i]

    ops = {"XOR": lambda a, b: a ^ b, "AND": lambda a, b: a & b, "OR": lambda a, b: a | b}
    for i, j in itertools.combinations(range(3), 2):
        for name, op in ops.items():
            if all(((table >> k) & 1) == op(val(k, i), val(k, j)) for k in range(8)):
                return f"{name}({NAMES[inputs[i]]},{NAMES[inputs[j]]})"
    for i in range(3):
        if all(((table >> k) & 1) == val(k, i) for k in range(8)):
            return NAMES[inputs[i]]
        if all(((table >> k) & 1) == 1 - val(k, i) for k in range(8)):
            return f"NOT {NAMES[inputs[i]]}"
    return f"fn{table:08b}"


def accuracy(codes, z, split=0.7):
    cut = int(len(z) * split)
    table = {}
    for c in range(1 << int(codes.max()).bit_length()):
        mask = codes[:cut] == c
        if mask.any():
            table[c] = np.bincount(z[:cut][mask], minlength=4).argmax()
        else:
            table[c] = 0
    pred = np.array([table.get(c, 0) for c in codes[cut:]])
    return float(np.mean(pred == z[cut:]))


if __name__ == "__main__":
    S, z = make_data(3000, seed=0)

    print("=" * 92)
    print("0) 原始接口：每个传感器单独与 z 的互信息")
    for i in range(6):
        print(f"   {NAMES[i]}   MI = {mi(S[:, i], z, 2, 4):.3f}   "
              f"单通道准确率 = {accuracy(S[:, i], z):.3f}")
    print(f"   多数类基线准确率 = {np.bincount(z).max() / len(z):.3f}")

    # 枚举所有候选：3 个输入 + 8 位真值表
    cands = []
    seen = set()
    for inputs in itertools.combinations(range(6), 3):
        for table in range(256):
            out = channel(inputs, table, S)
            key = out.tobytes()
            if key in seen:          # 去重：很多真值表在数据上产生同一个通道
                continue
            seen.add(key)
            cands.append((mi(out, z, 2, 4), inputs, table, out))
    cands.sort(key=lambda x: -x[0])

    print("\n" + "=" * 92)
    print("1) 生长：束搜索（单通道 MI 前 50，再搜两两/三三组合）")
    top = cands[:50]
    # 单通道最好的
    m1, in1, t1, o1 = top[0]
    chosen = [(in1, t1, o1)]
    # 两两组合里挑联合 MI 最大的
    best_pair = None
    for i in range(len(top)):
        for j in range(len(top)):
            if i == j:
                continue
            code = (top[i][3] << 1) | top[j][3]
            jm = mi(code, z, 4, 4)
            if best_pair is None or jm > best_pair[0]:
                best_pair = (jm, top[i], top[j])
    jm, c1, c2 = best_pair
    chosen = [(c1[1], c1[2], c1[3]), (c2[1], c2[2], c2[3])]
    print(f"   通道 1：{describe(c1[1], c1[2]):<18} "
          f"输入 {tuple(NAMES[i] for i in c1[1])}  单独MI {c1[0]:.3f}")
    print(f"   通道 2：{describe(c2[1], c2[2]):<18} "
          f"输入 {tuple(NAMES[i] for i in c2[1])}  单独MI {c2[0]:.3f}  "
          f"联合MI {jm:.3f}  增益 {jm - c1[0]:+.3f} bit")
    # 第三个：如果还有增益
    best_third = None
    for c in top:
        code = (c1[3] << 2) | (c2[3] << 1) | c[3]
        j3 = mi(code, z, 8, 4)
        if best_third is None or j3 > best_third[0]:
            best_third = (j3, c)
    if best_third[0] - jm > 0.02:
        c3 = best_third[1]
        chosen.append((c3[1], c3[2], c3[3]))
        print(f"   通道 3：{describe(c3[1], c3[2]):<18} "
              f"输入 {tuple(NAMES[i] for i in c3[1])}  联合MI {best_third[0]:.3f}  "
              f"增益 {best_third[0] - jm:+.3f} bit")
    else:
        print(f"   第 3 个通道增益 {best_third[0] - jm:+.3f} bit，停止")
    codes = np.zeros(len(z), dtype=int)
    for _, _, out in chosen:
        codes = (codes << 1) | out

    acc = accuracy(codes, z)
    print(f"\n   长出来的接口：{len(chosen)} 个通道，准确率 {acc:.3f}")

    print("\n" + "=" * 92)
    print("2) 消融：去掉任何一个长出来的通道，会发生什么")
    for drop in range(len(chosen)):
        keep = [c for i, c in enumerate(chosen) if i != drop]
        c2 = np.zeros(len(z), dtype=int)
        for _, _, out in keep:
            c2 = (c2 << 1) | out
        print(f"   去掉通道 {drop+1}（{describe(chosen[drop][0], chosen[drop][1])}）："
              f"准确率 {accuracy(c2, z):.3f}")

    rand = channel((0, 1, 2), 0b10101010, S)
    c2 = np.zeros(len(z), dtype=int)
    for _, _, out in chosen[1:]:
        c2 = (c2 << 1) | out
    c2 = (c2 << 1) | rand
    print(f"   把通道 1 换成随机函数：准确率 {accuracy(c2, z):.3f}")

    print("\n" + "=" * 92)
    print("结论")
    print("  原始传感器单独看全是噪声（MI≈0）；固定接口下最多 25%。")
    print("  系统自己用 XOR 把共享噪声消掉，长出 2 个有效通道，准确率大幅上升。")
    print("  新通道不是从固定列表里选的，是从 5120 个布尔接线里构造出来的。")
    print("  仍然固定的是更底层的物理：6 个原始传感器 + 布尔组合子 + 互信息判据。")
