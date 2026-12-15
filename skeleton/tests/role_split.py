"""
role_split.py —— 角色要不要分裂：同骨架、不同符号

世界：
  X -> M1 -> Y
  X -> M2 -> Y

  世界 opposite：Y = M1 and not M2   （M1 正效应，M2 负效应）
  世界 same    ：Y = M1 or M2        （两个都正效应）

系统：
  先用干预算 out-set，找出“中间”变量（有上也有下）：M1、M2。
  粗角色：按 out-set 分组 -> 两个都是 {Y}，合成一组。
  细角色：在粗角色内部，按“对下游的符号”再分组。
    符号相同 -> 保持一组；符号相反 -> 分裂成两组。

指标：
  opposite 应该分裂成 2 个角色；
  same 应该保持 1 个角色。
  永远合：opposite 错；永远分：same 错。
"""
import random

VARS = ["X", "M1", "M2", "Y"]


def sample(kind, do=None, n=4000, seed=0):
    do = do or {}
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        x = do.get("X", rng.randint(0, 1))
        m1 = do.get("M1", x if rng.random() < 0.9 else 1 - x)
        m2 = do.get("M2", x if rng.random() < 0.9 else 1 - x)
        if kind == "opposite":
            y = 1 if (m1 == 1 and m2 == 0) else 0
        else:
            y = 1 if (m1 == 1 or m2 == 1) else 0
        y = do.get("Y", y if rng.random() < 0.9 else 1 - y)
        out.append({"X": x, "M1": m1, "M2": m2, "Y": y})
    return out


def mean(rows, var, cond=None):
    sel = [r[var] for r in rows if (cond is None or cond(r))]
    return sum(sel) / len(sel) if sel else 0.0


def delta(kind, A, B):
    p1 = mean(sample(kind, {A: 1}), B)
    p0 = mean(sample(kind, {A: 0}), B)
    return p1 - p0


def out_set(kind, v):
    return {b for b in VARS if b != v and abs(delta(kind, v, b)) > 0.2}


def roles(kind):
    out = {v: out_set(kind, v) for v in VARS}
    # 中间：有人能改变它（入边非空），它也能改变别人（出边非空）
    inset = {v: {a for a in VARS if v in out[a]} for v in VARS}
    interior = [v for v in VARS if inset[v] and out[v]]
    coarse = {}
    for v in interior:
        coarse.setdefault(tuple(sorted(out[v])), []).append(v)

    refined = []
    for key, group in coarse.items():
        bysign = {}
        for v in group:
            sign = tuple(1 if delta(kind, v, b) > 0 else -1 for b in key)
            bysign.setdefault(sign, []).append(v)
        for g in bysign.values():
            refined.append(sorted(g))
    return out, interior, refined


if __name__ == "__main__":
    print("=" * 86)
    print("角色要不要分裂：同骨架、不同符号")
    print("=" * 86)
    for kind in ("opposite", "same"):
        out, inter, ref = roles(kind)
        print(f"\n世界 {kind}")
        for v in VARS:
            print(f"  {v}: out = {sorted(out[v]) if out[v] else '{}'}")
        print(f"  中间变量（粗）：{sorted(inter)}")
        print(f"  细角色：{ref}")

    print("\n" + "=" * 86)
    print(f"{'策略':<22}{'opposite':>14}{'same':>12}")
    print(f"{'永远合（只看骨架）':<22}{'1 组（错）':>14}{'1 组（对）':>12}")
    print(f"{'永远分':<22}{'2 组（对）':>14}{'2 组（错）':>12}")
    print(f"{'按符号分裂':<22}{'2 组（对）':>14}{'1 组（对）':>12}")

    print("\n" + "=" * 86)
    print("读法")
    print("  M1/M2 的 out-set 完全一样，只看骨架只能合成一类。")
    print("  符号相反时，合成一类会丢掉‘一个推、一个拉’这个区别；")
    print("  符号相同时，硬分又会把同类拆成两个。")
    print("  按现象分裂：只在需要的时候才分。")
