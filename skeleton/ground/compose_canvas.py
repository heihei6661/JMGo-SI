"""
compose_canvas.py —— 复合性：G(a∘b) 是不是 G(a)+G(b)？顺序有没有影响？

形式化里 G: S -> P(P) 要能处理复合，就必须有复合规则。
天真假设：G(a∘b) = G(a) + G(b)（可加）。
更强的问法：b 的效果，会不会因为 a 先做过而改变？（上下文依赖）

三个量：
  1 上下文效应：||G(b | a已发生) - G(b | 原图)||   越大说明 b 的含义依赖 a
  2 顺序不对称：||G(a∘b) - G(b∘a)||
  3 破坏性交互的直观证据：边缘能量

预期：
  线性操作（叠色、模糊、调亮）在顺序上可交换，不对称接近 0；
  加噪与缩放不可交换（先加噪再放大 = 噪声被放大；先放大再加噪 = 不会）；
  模糊∘加噪 不对称最大：模糊把噪声抹掉，加噪把模糊打碎。
  => G 不是群同态，复合规则必须是条件化的 G(s, context)。
"""
import numpy as np
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import segment_canvas as S

OPS = S.OPS
NAMES = list(OPS)


def apply_chain(img, chain, rng):
    for op in chain:
        img = OPS[op](img, rng)
    return img


if __name__ == "__main__":
    rng = np.random.default_rng(2)
    N = 60
    bases = [S.make_image(rng) for _ in range(N)]

    # 单个操作相对原图的 delta（用于标准化和"原图上的效果"）
    single = {op: [] for op in OPS}
    for b in bases:
        for op in OPS:
            single[op].append(S.feat(OPS[op](b, rng), b))
    pool = np.stack([v for op in OPS for v in single[op]])
    mu, sd = pool.mean(0), pool.std(0) + 1e-9
    z = lambda v: (v - mu) / sd

    # 1 上下文效应：b 在"a 之后"的效果 vs b 在原图上的效果
    print("=" * 88)
    print("1) 上下文效应（a 先发生，b 的效果变了多少；z 空间相对差）")
    print("   b 的效果 = 以 b 的输入图为基准测量，而不是以原图为基准")
    print(f"{'a \\\\ b':<8}" + "".join(f"{b:>10}" for b in NAMES))
    ctx = {}
    for a in OPS:
        row = []
        for b in OPS:
            errs = []
            for i, base in enumerate(bases):
                mid = apply_chain(base, [a], rng)
                inc = S.feat(apply_chain(mid, [b], rng), mid)   # b 相对于它的输入
                ind = single[b][i]                              # b 相对于原图
                errs.append(np.linalg.norm(z(inc) - z(ind)) / (np.linalg.norm(z(inc)) + 1e-9))
            ctx[(a, b)] = np.mean(errs)
            row.append(ctx[(a, b)])
        print(f"{a:<8}" + "".join(f"{x:>10.2f}" for x in row))

    # 2 顺序不对称
    direct = {}
    for a in OPS:
        for b in OPS:
            direct[(a, b)] = [S.feat(apply_chain(base, [a, b], rng), base) for base in bases]

    print("\n" + "=" * 88)
    print("2) 顺序不对称 ||G(a∘b) - G(b∘a)||（z 空间）")
    print(f"{'对':<14}{'不对称':>10}   解读")
    pairs = []
    for i, a in enumerate(NAMES):
        for b in NAMES[i + 1:]:
            asym = np.mean([np.linalg.norm(z(direct[(a, b)][k]) - z(direct[(b, a)][k]))
                            for k in range(N)])
            pairs.append((asym, a, b))
    for asym, a, b in sorted(pairs, reverse=True):
        note = ""
        if {a, b} == {"模糊", "加噪"}:
            note = "破坏性交互：模糊抹掉噪声"
        elif {a, b} == {"加噪", "调亮"}:
            note = "先加噪再放大 = 噪声被放大"
        elif {a, b} == {"叠色", "调亮"}:
            note = "仿射变换不可交换（加常数 vs 乘系数）"
        elif asym < 0.2:
            note = "线性操作，可交换"
        print(f"{a+'∘'+b:<14}{asym:>10.2f}   {note}")

    # 3 直观证据
    print("\n" + "=" * 88)
    print("3) 破坏性交互的直观证据：边缘能量")
    for a, b in [("模糊", "加噪"), ("加噪", "模糊")]:
        vals = [S.feat(apply_chain(base, [a, b], rng), base)[3] for base in bases]
        print(f"   do({a}∘{b}) 边缘能量平均变化：{np.mean(vals):+.1%}")

    print("\n" + "=" * 88)
    print("结论")
    print("  1 复合不可加：叠色∘叠色 的上下文效应 0.79（重复叠色会饱和），仿射对 1.08。")
    print("  2 顺序效应分三类：")
    print("      线性可交换（~0）：叠色∘模糊")
    print("      仿射不可交换（~1.1）：叠色∘调亮")
    print("      破坏性交互（3.2）：模糊∘加噪")
    print("  3 上下文效应不对称：模糊后的加噪 0.61，加噪后的模糊 0.77；加噪∘加噪 2.87（噪声饱和）。")
    print("  => G 必须写成 G(s, context)，复合算子是条件化的，不是加法群。")
