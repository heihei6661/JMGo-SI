"""
fol.py —— 一阶逻辑：公式、合一、反证/前向推理、矛盾检测

纯符号，无浮点权重、无梯度。公式用 tuple 表示，可直接打印和比较。
"""


# ---------------- 构造 ----------------
def Atom(p, *args):
    return ("atom", p, args)


def Not(f):
    return ("not", f)


def And(*fs):
    return ("and",) + fs


def Or(*fs):
    return ("or",) + fs


def Imp(a, b):
    return ("imp", a, b)


def All(v, f):
    return ("all", v, f)


def Exists(v, f):
    return ("exists", v, f)


def Dia(f):
    return ("dia", f)


def Box(f):
    return ("box", f)


def Const(n):
    return ("const", n)


def Var(n):
    return ("var", n)


# ---------------- 打印 ----------------
def pp(f):
    k = f[0]
    if k == "atom":
        return f[1] if not f[2] else f"{f[1]}({', '.join(pp(a) for a in f[2])})"
    if k == "const":
        return f[1]
    if k == "var":
        return "?" + f[1]
    if k == "not":
        return "¬" + pp(f[1])
    if k == "and":
        return "(" + " ∧ ".join(pp(x) for x in f[1:]) + ")"
    if k == "or":
        return "(" + " ∨ ".join(pp(x) for x in f[1:]) + ")"
    if k == "imp":
        return f"({pp(f[1])} → {pp(f[2])})"
    if k == "all":
        return f"∀{f[1]}.{pp(f[2])}"
    if k == "exists":
        return f"∃{f[1]}.{pp(f[2])}"
    if k == "dia":
        return "◇" + pp(f[1])
    if k == "box":
        return "□" + pp(f[1])
    return str(f)


# ---------------- 合一 ----------------
def unify(a, b, s=None):
    s = {} if s is None else dict(s)
    return _unify(a, b, s)


def _unify(a, b, s):
    a = walk(a, s)
    b = walk(b, s)
    if a == b:
        return s
    if a[0] == "var":
        s[a[1]] = b
        return s
    if b[0] == "var":
        s[b[1]] = a
        return s
    if a[0] != b[0]:
        return None
    if a[0] == "const":
        return None
    if a[0] == "atom":
        if a[1] != b[1] or len(a[2]) != len(b[2]):
            return None
        for x, y in zip(a[2], b[2]):
            s = _unify(x, y, s)
            if s is None:
                return None
        return s
    return None


def walk(t, s):
    while t[0] == "var" and t[1] in s:
        t = s[t[1]]
    return t


def subst_term(t, s):
    t = walk(t, s)
    return t


def subst(f, s):
    k = f[0]
    if k == "atom":
        return Atom(f[1], *[subst_term(a, s) for a in f[2]])
    if k == "not":
        return Not(subst(f[1], s))
    if k in ("and", "or"):
        return (k,) + tuple(subst(x, s) for x in f[1:])
    if k == "imp":
        return Imp(subst(f[1], s), subst(f[2], s))
    if k in ("all", "exists"):
        s2 = {kk: vv for kk, vv in s.items() if kk != f[1]}
        return (k, f[1], subst(f[2], s2))
    if k in ("dia", "box"):
        return (k, subst(f[1], s))
    return f


# ---------------- 知识库 ----------------
class KB:
    """Horn 子句 + 否定事实。支持反向链接、矛盾检测、证明轨迹。"""

    def __init__(self):
        self.facts = []        # 正原子
        self.neg = []          # 负原子（显式否定）
        self.rules = []        # (head, [body...])

    # -- 装入 --
    def add(self, f, note=""):
        k = f[0]
        if k == "atom":
            if not any(f == g for g, _ in self.facts):
                self.facts.append((f, note))
        elif k == "not" and f[1][0] == "atom":
            self.neg.append((f[1], note))
        elif k == "all":
            body = f[2]
            if body[0] == "imp":
                ants = body[1] if body[1][0] == "and" else (body[1],)
                self.rules.append(((body[2], tuple(ants)), note))
            else:
                self.facts.append((body, note))
        elif k == "imp":
            ants = f[1] if f[1][0] == "and" else (f[1],)
            self.rules.append(((f[2], tuple(ants)), note))
        elif k == "and":
            for x in f[1:]:
                self.add(x, note)
        elif k in ("dia", "box"):
            self.facts.append((f, note))
        else:
            self.facts.append((f, note))

    # -- 反向链接 --
    def _prove(self, goal, depth, subst_map, trace):
        if depth > 8:
            return None
        for (fact, note) in self.facts:
            s = unify(goal, fact, subst_map)
            if s is not None:
                return s, trace + [f"事实 {pp(fact)}" + (f"  [{note}]" if note else "")]
        for ((head, body), note) in self.rules:
            h = rename(head, depth)
            s = unify(goal, h, subst_map)
            if s is None:
                continue
            local = []
            ok = True
            for b in body:
                bb = subst(rename(b, depth), s)
                r = self._prove(bb, depth + 1, s, trace + local)
                if r is None:
                    ok = False
                    break
                s, local = r[0], r[1][len(trace):]
            if ok:
                return s, trace + local + [f"规则 {pp(rename(head, depth))} ← " +
                                           ", ".join(pp(rename(b, depth)) for b in body)
                                           + (f"  [{note}]" if note else "")]
        return None

    def prove(self, atom):
        r = self._prove(atom, 0, {}, [])
        return (r is not None), (r[1] if r else [])

    def prove_neg(self, atom):
        for (f, note) in self.neg:
            if unify(atom, f) is not None:
                return True, [f"显式否定 {pp(f)}" + (f"  [{note}]" if note else "")]
        return False, []

    def contradictions(self):
        out = []
        for (p, np_) in [(p, n) for (p, _) in self.facts for (n, _) in self.neg]:
            if unify(p, np_) is not None:
                out.append((p, np_))
        return out


def rename(f, depth):
    """把变量改名，避免不同子句间变量冲突"""
    import re

    def rn(t):
        if t[0] == "var":
            return Var(f"{t[1]}_{depth}")
        return t

    def rec(x):
        k = x[0]
        if k == "atom":
            return Atom(x[1], *[rn(a) for a in x[2]])
        if k == "not":
            return Not(rec(x[1]))
        if k in ("and", "or"):
            return (k,) + tuple(rec(y) for y in x[1:])
        if k == "imp":
            return Imp(rec(x[1]), rec(x[2]))
        if k in ("all", "exists"):
            return (k, f"{x[1]}_{depth}", rec(x[2]))
        return x

    return rec(f)
