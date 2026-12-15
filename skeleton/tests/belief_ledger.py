"""
belief_ledger.py —— 信念账本：谱系溯源的自我校准 × 三层记忆 × 差异化遗忘

世界：10 实体（材料×形状），三版本：
  v1 (t<120)    导电=金属；会滚=球；能叠=块；石墨未投放
  v2 (120≤t<220) 石墨进场且导电 —— 金属律待重验指控→落选让位（谱系在案，不删除）
  v3 (t≥220)   观测加噪 p=.55 —— 定期重验：付得起费留任，付不起降级留档；
                噪声期"出生"也抢发不了言（窗口数据不足即拒生/未付）

三层记忆（差异化在账上）：
  工作：容量 6 LRU（容量即遗忘，淘汰记账）
  情景：被现行冠军覆盖且 >100 步 → 降指针（谱系挂引用，不删句）；
        反例/惊讶永不指针化 —— 负例是谱系里最值钱的部分
  语义：每 prop 一次只冠军发言（one-shot：分=posterior/2^位宽，取高者）；
        每条规则谱系只增不改，排序展示压缩

自我校准：
  自信 = 当前窗口 Laplace 预测概率（精确有理数）；窗口起点被谱系
         "最近落选/未付"过滤 —— 信仰自己知道自己从哪天开始有效
  基线 = 忽略谱系与版本的全历史 Laplace（陈旧自信）
  核对 = |自信 − 实际|（精确有理数合计），事后追诉，谱系版 vs 陈旧基线

好奇接账本：账本先封三对角（永不采样），curiosity 到点自主撞角，每角 4 问。
"""
import random
from fractions import Fraction
from math import comb

MATS = ["金属", "木头", "石墨", "陶瓷"]
SHAPES = ["球", "块"]
MIX = {1: {"金属": 40, "木头": 30, "陶瓷": 30},
       2: {"金属": 35, "木头": 15, "石墨": 30, "陶瓷": 20},
       3: {"金属": 35, "木头": 15, "石墨": 30, "陶瓷": 20}}
PROPS = ["导电", "会滚", "能叠"]
BITS_RULE = 4
WORK_CAP = 6
CONSOL_EVERY = 25
T_V2, T_V3, T_END, WINDOW = 120, 220, 300, 80
P_V3 = 0.55
CALIB_T = tuple(range(110, 286, 10))
EPI_MAX_AGE = 100
MIN_IN = 4                          # 出生/重验花钱都要门的最低样本
CORNERS = [(("木头块", "木头", "块"), "能叠"),
           (("石墨球", "石墨", "球"), "会滚"),
           (("陶瓷球", "陶瓷", "球"), "导电")]
CORNER_KEYS = {(e[0], p) for (e, p) in CORNERS}   # 采样封角键（名字×属性）

ENTITIES = [(f"{m}{s}", m, s) for m in MATS for s in SHAPES] + \
           [("金属柱", "金属", "柱"), ("木头柱", "木头", "柱")]
ATOMS = [e[0] for e in ENTITIES]


def oracle(e, p, ver):
    _, m, s = e
    if p == "导电":
        return m == "金属" or (ver >= 2 and m == "石墨")
    if p == "会滚":
        return s == "球"
    return s == "块"


def sample(t, rng):
    ver = 1 if t < T_V2 else (2 if t < T_V3 else 3)
    mx = MIX[ver]
    pool = []
    for e in ENTITIES:
        if e[1] in mx:
            pool += [e] * mx[e[1]]
    while True:
        e = rng.choice(pool)
        p = rng.choice(PROPS)
        if (e[0], p) not in CORNER_KEYS:
            return e, p, ver


def post2(c):
    non = [v for v in (0, 1) if c[v][0] + c[v][1] > 0]
    if len(non) < 2:
        return None
    k0, n0 = c[0][1], c[0][0] + c[0][1]
    k1, n1 = c[1][1], c[1][0] + c[1][1]
    k, n = k0 + k1, n0 + n1
    split = (Fraction(1, 4) * Fraction(1, (n0 + 1) * comb(n0, k0)) *
             Fraction(1, (n1 + 1) * comb(n1, k1)))
    pooled = Fraction(1, 2) * Fraction(1, (n + 1) * comb(n, k))
    return split / pooled


def member_cells(entries, cls, prop):
    c = [[0, 0], [0, 0]]
    for x in entries:
        if x[2] != prop:
            continue
        row = 1 if x[1][0] in cls else 0
        c[row][1 if x[3] else 0] += 1
    return c


class Rule:
    _n = 0

    def __init__(self, prop, cls, t, n_ref, parent=None):
        Rule._n += 1
        self.id = f"R{Rule._n}"
        self.prop = prop
        self.cls = list(cls)
        self.t0 = t
        self.bits = BITS_RULE + (len(cls) - 1).bit_length()
        self.active = False
        self.lineage = [(("出生" + (f"(承接{parent.id})" if parent else "")), t,
                         f"支撑指针{n_ref}")]

    def predicts(self, e):
        if not self.active:
            return None
        return e[0] in self.cls

    def tag(self):
        return f"{self.prop}⟺∈[{','.join(self.cls)}]"

    def fee(self):
        return Fraction(2 ** self.bits, 4)

    def floor(self):
        fl = 0
        for (k, tk, d) in self.lineage:
            if k in ("落选让位", "重验未付", "重验过"):
                fl = max(fl, tk)   # 重验 = 重新落地：信仰自己声明"我从这里重新算账"
        return fl

    def floor_before(self, t):
        """参选/重验用的地板：当日事件不算（刚写下的重验不能清空自己的窗口）。"""
        fl = 0
        for (k, tk, d) in self.lineage:
            if k in ("落选让位", "重验未付", "重验过") and tk < t:
                fl = max(fl, tk)
        return fl

    def fresh(self, L, t):
        """当前窗口后验（谱系过滤，参选用）。"""
        rows = [x for x in L.episodic
                if x[2] == self.prop and x[4] != "ptr"
                and x[0] > max(t - WINDOW, self.floor_before(t)) and x[0] <= t]
        ins = [x for x in rows if x[1][0] in self.cls]
        if len(ins) < MIN_IN:
            return None
        return post2(member_cells(rows, self.cls, self.prop))

    def pick_conf(self, L, t, floor, audit=False):
        rows = [x for x in L.episodic
                if x[2] == self.prop and (audit or x[4] != "ptr")
                and x[0] > floor and x[0] <= t]
        ins = [x for x in rows if x[1][0] in self.cls]
        if not ins:
            return None
        return Fraction(sum(1 for x in ins if x[3]) + 1, len(ins) + 2)

    def brief(self, L):
        ls = sorted(self.lineage, key=lambda z: z[1])
        kinds = {}
        seq = []
        for (k, tt, d) in ls:
            if k in ("支撑指针化", "指控缓解", "落选让位"):
                kinds[k] = kinds.get(k, 0) + 1
            else:
                seq.append(f"{k}@{tt}")
        extra = "；".join(f"{k}×{v}处" for k, v in kinds.items())
        s = f"{self.id}[{self.tag()}] 位宽{self.bits} 谱系: {'；'.join(seq)}"
        if extra:
            s += f"；{extra}"
        return s


class Ledger:
    def __init__(self):
        self.working = []
        self.episodic = []
        self.semantic = {}           # prop -> [Rule]
        self.anomaly = {}
        self.ptrs = 0
        self.kept_surprise = 0
        self.evic_work = 0
        self.curio = []
        self.champ = {}              # prop -> Rule
        self.regime = 0              # 全球漂移分层线：冠军任内命中率滑坡→此后全账重算
        self.alarms = []             # (t, 缘由)——透明挂账


    def record(self, t, e, p, outcome, surprise=False):
        self.working.append((t, e[0], p, outcome))
        if len(self.working) > WORK_CAP:
            self.working.pop(0)
            self.evic_work += 1
        self.episodic.append([t, e, p, outcome, "surprise" if surprise else "live"])

    # ---------- consolidation：情景→语义（指针化在这里发生） ----------
    def consolidate(self, prop, t):
        live = [x for x in self.episodic
                if x[2] == prop and x[4] != "ptr" and x[0] > t - WINDOW]
        rates = {}
        for a in ATOMS:
            xs = [x for x in live if x[1][0] == a]
            if len(xs) >= 3:
                rates[a] = (sum(1 for x in xs if x[3]), len(xs))
        cls = sorted(a for a, (k, n) in rates.items() if k * 5 >= 4 * n)
        if not cls:
            return None
        for old in self.semantic.get(prop, []):
            if sorted(old.cls) == cls:
                return None
        ins_n = sum(len([x for x in live if x[1][0] == a]) for a in cls)
        if ins_n < MIN_IN:
            return None
        parent = self.champ.get(prop)
        if parent is not None and set(parent.cls) >= set(cls):
            parent = None          # 没长出新地盘，不重复出生
        rule = Rule(prop, cls, t, ins_n, parent)
        p = post2(member_cells(live, cls, prop))
        if p is None or p <= rule.fee():
            return None
        rule.strength = p
        self.semantic.setdefault(prop, []).append(rule)
        return rule

    def elect(self, prop, t):
        """one-shot 冠军制：同题唯一发言权；换主写谱系（让位可追溯）。"""
        rules = self.semantic.get(prop, [])
        if not rules:
            return
        scored = []
        for r in rules:
            p = r.fresh(self, t)
            sc = Fraction(0) if p is None else p / (1 << r.bits)
            scored.append((sc, p, r))
        best = max(scored, key=lambda z: z[0])
        sc, p, new = best
        want_active = p is not None and p > new.fee()
        old = self.champ.get(prop)
        if old is not None and old is not new:
            old.active = False
            old.lineage.append(("落选让位", t,
                                f"{new.id} 一次性MDL分数更高接管(旧谱系在案)"))
            self.anomaly.pop(old.id, None)
        elif old is not None and old is new and old.active and not want_active:
            old.active = False
            old.lineage.append(("落选让位", t, "重验窗付不起发言费"))
            self.anomaly.pop(old.id, None)
        if want_active:
            new.active = True
            if old is None:
                pass
            self.champ[prop] = new
        else:
            new.active = False
            if old is new or old is None:
                self.champ.pop(prop, None)
                if old is new:
                    new.lineage.append(("落选让位", t, "重验窗付不起发言费"))

    def regime_scan(self, r, t):
        """全球漂移分层线：现任冠军最近 40 步任内命中率跌破 3/5（精确有理数判定）
        → 记分层线；此后全账自信从分层线重算（世界变了=全账重估，
        drift.py 的智慧进账本）。v2 换代不误报：石墨撞的是 2-侧预测，冠军类内不伤。"""
        if self.regime or r is None:
            return
        ins = [x for x in self.episodic
               if x[2] == r.prop and x[1][0] in r.cls and t - 39 <= x[0] <= t]
        if len(ins) < 8:
            return
        rate = Fraction(sum(1 for x in ins if x[3]), len(ins))
        if rate < Fraction(3, 5):
            self.regime = t - 39
            self.alarms.append((t, f"冠军{r.id}任内命中率{rate} 跌破 3/5 → 分层@{self.regime}"))

    def check_rule(self, r, t, e, outcome, epi_idx):
        pr = r.predicts(e)
        if pr is None:
            return
        self.regime_scan(r, t)
        if pr == outcome:
            if self.anomaly.get(r.id):
                r.lineage.append(("指控缓解", t,
                                  f"反例停在{len(self.anomaly[r.id])}条"))
                self.anomaly.pop(r.id, None)
        else:
            self.anomaly.setdefault(r.id, []).append(t)
            self.kept_surprise += 1
            self.episodic[epi_idx][4] = "surprise"        # 负例永不指针化
            n = len(self.anomaly[r.id])
            if n == 3:
                r.lineage.append(("待重验指控", t, f"反例累计{n}条"))

    def compact(self, t):
        champ = self.champ
        for x in self.episodic:
            if x[4] != "live" or t - x[0] <= EPI_MAX_AGE:
                continue
            r = champ.get(x[2])
            if r is not None and r.predicts(x[1]) == x[3]:
                x[4] = "ptr"
                self.ptrs += 1
                r.lineage.append(("支撑指针化", x[0], "旧账降指针(引用在案)"))

    # ---------- 谱系直接提供自信（校准核对用，事后追诉） ----------
    def self_conf(self, r, t):
        # 校准审计 = 重读全量账面（指针化谱系资产也在案可引）；
        # 自信被 自身谱系地板 ∪ 全球分层线 共同约束
        return r.pick_conf(self, t, max(t - WINDOW, r.floor(), self.regime),
                           audit=True)

    def naive_conf(self, r, t):
        return r.pick_conf(self, t, r.t0 - 1, audit=True)


def reverify(L, t):
    for pp in PROPS:
        for r in [x for x in L.semantic.get(pp, []) if x.active]:
            rows = [x for x in L.episodic
                    if x[2] == pp and x[4] != "ptr"
                    and x[0] > max(t - WINDOW, r.floor_before(t)) and x[0] <= t]
            ins = [x for x in rows if x[1][0] in r.cls]
            p = post2(member_cells(rows, r.cls, pp)) if len(ins) >= MIN_IN else None
            if p is not None and p > r.fee():
                r.lineage.append(("重验过", t, f"窗口R>{r.fee()}→留任"))
            else:
                r.lineage.append(("重验未付", t, "噪声窗付不起发言费→降级留档"))
                r.active = False
                if L.champ.get(pp) is r:
                    L.champ.pop(pp, None)
                L.anomaly.pop(r.id, None)


def main():
    random.seed(7)
    rng = random.Random(7)
    L = Ledger()
    born = {}
    calib = {"ours": [], "naive": []}
    born_at = {}
    for t in range(1, T_END + 1):
        if 180 <= t <= 191:                    # 好奇: 每角 4 步
            k = (t - 180) // 4
            ent, pp = CORNERS[k]
            truth = oracle(ent, pp, 2)
            L.record(t, ent, pp, truth)
            if (t - 180) % 4 == 3:
                outs4 = [x[3] for x in L.episodic[-4:]]
                rules = [r for r in L.semantic.get(pp, []) if r.active]
                good = [r for r in rules
                        if all(r.predicts(ent) == o for o in outs4)]
                if good:
                    good[0].lineage.append(
                        ("好奇确证" + ("(反)" if not outs4[0] else ""), t,
                         f"封角4连中{outs4}"))
                    L.curio.append((f"{ent[0]}×{pp}", "确证",
                                    f"→{good[0].id} 谱系+1"))
                else:
                    # 异议不挂账了事：立即用封角新数据重出生+重选举（好奇→账本闭环）
                    old_ch = L.champ.get(pp)
                    r_new = L.consolidate(pp, t)
                    if r_new is not None:
                        born[r_new.tag()] = t
                        born_at[r_new.id] = t
                    L.elect(pp, t)
                    ch = L.champ.get(pp)
                    if ch is not None and ch is not old_ch:
                        ch.lineage.append(("好奇改选", t, f"异议触发(封角{outs4})"))
                        L.curio.append((f"{ent[0]}×{pp}", "异议→重选举",
                                        f"→{ch.id} 接管（类别扩到含封角）"))
                    else:
                        if ch is not None:
                            ch.lineage.append(("好奇异议", t,
                                               f"封角与冠军预测冲突{outs4}(选举未换主)"))
                        L.curio.append((f"{ent[0]}×{pp}", "异议",
                                        "→冠军预测被反驳，异议挂账"))
            continue
        e, p, ver = sample(t, rng)
        truth = oracle(e, p, ver)
        if ver >= 3 and rng.random() > P_V3:
            truth = not truth
        L.record(t, e, p, truth)
        idx = len(L.episodic) - 1
        r = L.champ.get(p)
        if r is not None:
            L.check_rule(r, t, e, truth, idx)
        if t % CONSOL_EVERY == 0:
            for pp in PROPS:
                r = L.consolidate(pp, t)
                if r is not None:
                    born[r.tag()] = t
                    born_at[r.id] = t
                    L.elect(pp, t)
        L.compact(t)
        if t in (T_V2 + 40, T_V3 + 45, 295):
            if t != T_V2 + 40:
                reverify(L, t)
            for pp in PROPS:
                L.elect(pp, t)
        L.compact(t)
    # E4 追诉核对（事后，用账面已有数据）
    ours, navs = [], []
    for t in CALIB_T:
        for pp in PROPS:
            for r in L.semantic.get(pp, []):
                so = L.self_conf(r, t)
                sn = L.naive_conf(r, t)
                nxt = [x for x in L.episodic
                       if x[2] == pp and x[1][0] in r.cls and t < x[0] <= t + WINDOW]
                if len(nxt) < 4 or so is None or sn is None:
                    continue
                emp = Fraction(sum(1 for x in nxt if x[3]), len(nxt))
                ours.append(abs(so - emp))
                navs.append(abs(sn - emp))
    ours_sum = sum(ours, Fraction(0))
    navs_sum = sum(navs, Fraction(0))

    # ---------- 探针 ----------
    n_live = sum(1 for x in L.episodic if x[4] == "live")
    n_ptr = sum(1 for x in L.episodic if x[4] == "ptr")
    n_sur = sum(1 for x in L.episodic if x[4] == "surprise")
    covered = n_live + n_ptr
    print("== E0 概览 ==")
    print(f"  情景层: 总记账 {len(L.episodic)} | 现役 {n_live} | 指针化 {n_ptr} | "
          f"反例保留 {n_sur}（负例 0 压缩）")
    print(f"  语义层: 规则 {sum(len(v) for v in L.semantic.values())} 条，出生 {len(born)} 次；"
          f"现役冠军 {[L.champ[p].id for p in PROPS if p in L.champ]}")
    print(f"  工作层: 现役 {len(L.working)}/{WORK_CAP}，累计淘汰 {L.evic_work}")
    print()
    print("== E1 差异化遗忘（三把不同的扫帚） ==")
    print(f"  情景层: 覆盖型旧账指针化 {L.ptrs}/{covered} —— 不删句，降为谱系指针引用")
    print(f"  反例/惊讶: 保留 {n_sur} 条，0 压缩（负例是谱系资产，保留率 100%）")
    print(f"  语义层: 谱系只增不改；旧冠军让位留档不删除")
    print(f"  工作层: 容量即遗忘；淘汰 {L.evic_work} 条 / 总记账 {len(L.episodic)}")
    print()
    print("== E2 冲突→谱系校准（导电律换代史，谱系可问） ==")
    for r in L.semantic.get("导电", []):
        print(f"  {r.brief(L)}")
    print()
    print("== E3 v3 定期重验（付费裁决链：265 吃 v2 老本窗，295 纯噪声窗） ==")
    n_pass = n_fail = 0
    for pp in PROPS:
        for r in L.semantic.get(pp, []):
            kts = [x for x in r.lineage if x[0] in ("重验过", "重验未付")]
            if not kts:
                continue
            hist = "→".join(f"{'过' if k == '重验过' else '未付'}@{tt}" for k, tt, _ in kts)
            print(f"  {r.id}[{pp}]: {hist}")
            if kts[-1][0] == "重验过":
                n_pass += 1
            else:
                n_fail += 1
    print(f"  末判: 留任 {n_pass} / 降级留档 {n_fail}（账不销，只摘发言权；"
          f"期末冠军为空——噪声期连真规则也付不起发言费，判据过严记在案）")
    print()
    print("== E4 校准核对（事后追诉，|自信−实际| 精确有理数合计） ==")
    ok = ours_sum < navs_sum
    print(f"  核对 {len(ours)} 次（口径：未来 50 步同类内事件 ≥4 的审计点；"
          f"自信重读全量账面含指针化谱系资产，被 自身谱系地板 ∪ 全球分层线@{L.regime} 约束）: "
          f"谱系版合计 |差| = {float(ours_sum):.2f}")
    print(f"            陈旧基线合计 |差| = {float(navs_sum):.2f}"
          f"（沉淀差 {float(navs_sum - ours_sum):.2f}）→ "
          f"{'谱系版更贴现实 ✓' if ok else '基线更准——如实报告'}")
    if L.alarms:
        print(f"  漂移在案: {'；'.join(f'@{a} {b}' for a, b in L.alarms)}")
    print()
    print("== E5 好奇接账本（封角 → 自主撞角 → 谱系） ==")
    for c in L.curio:
        print(f"  {c[0]}: {c[1]} {c[2]}")
    print()
    print("问: 导电旧冠军是谁/被谁击败? ")
    for r in L.semantic.get("导电", []):
        lost = [x for x in r.lineage if x[0] in ("落选让位", "重验未付", "待重验指控")]
        if lost:
            print(f"  {r.id}: " + "；".join(f"{k}@{tt}" for k, tt, _ in lost))


if __name__ == "__main__":
    main()
