"""
run_all.py —— 全量回归测试

把这一路做的东西全部跑一遍，检查关键结论是否还成立。
每项检查：退出码 + 输出里必须出现的证据片段。
"""
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CASES = [
    # (名称, 目录, 命令, 必须出现的片段)
    ("逻辑：10 问 5 类答案", "logic", ["python3", "qa.py"],
     ["答：真", "答：否", "答：矛盾", "答：缺口", "只证到『可能』"]),
    ("logic：常识公理库（候选出生→战绩筛除→降级）", "logic", ["python3", "commonsense.py"],
     ["公理总表（战绩筛选，不是白条）", "C1[传递@邻近] 信用-4：引用×0 悔败×2 → 已降级(-4)",
      "未知（候选 C1 已降级——推导不再携带）", "t3 前于(e1, e4): 真",
      "A4[单调@泡] 信用+2：引用×2 悔败×0 → 资格✓(+2)"]),
    ("logic：主谓宾覆盖（6/11）", "logic", ["python3", "svo.py"],
     ["(apple, is_a, fruit)", "解析成功 6/11"]),
    ("logic：难句（1/8 对，1/8 标歧义）", "logic", ["python3", "svo_hard.py"],
     ["正确 1/8", "标记歧义 1/8", "静默错 0/8", "直接失败 6/8"]),
    ("logic：标注训练（新词 100%，新结构 0%）", "logic", ["python3", "svo_train.py"],
     ["同模板+新名词", "100%", "新结构（被字/把字）", "52%"]),
    ("think：分歧驱动补数据（Gini/熵）", "think", ["python3", "consensus.py"],
     ["一致率", "补数据后 regret", "多采样本"]),
    ("think：无任务世界（自己发现问题/定方向）", "tests", ["python3", "no_task.py"],
     ["预测意外（自己提问）", "100%", "3.9"]),
    ("think：延迟相关性（自己决定测什么）", "tests", ["python3", "relevance.py"],
     ["out-degree（系统）", "100%", "oracle"]),
    ("think：后果相关性（从输赢里改预算）", "tests", ["python3", "feedback_relevance.py"],
     ["从后果学（系统）", "16.9", "98%"]),
    ("think：跨域角色迁移（中介）", "tests", ["python3", "cross_domain.py"],
     ["A 找到：('S', 'C', 'F')", "B 找到：('P', 'M', 'Q')", "M（对）"]),
    ("think：自己长出角色（无 schema）", "tests", ["python3", "induce_role.py"],
     ["A 自己长出的中间角色：['C', 'F']", "B 自己长出的中间角色：['M']", "12"]),
    ("think：角色分裂（同骨架不同符号）", "tests", ["python3", "role_split.py"],
     ["世界 opposite", "世界 same", "按符号分裂"]),
    ("think：MDL 决定角色粒度", "tests", ["python3", "mdl_split.py"],
     ["same_diff_magnitude", "opposite_weak", "MDL 分"]),
    ("think：MDL 一次定整个本体粒度", "tests", ["python3", "mdl_partition.py"],
     ["两同两异", "全异", "弱差", "本体粒度"]),
    ("think：自己选表示维（MDL 选描述方式）", "tests", ["python3", "dim_select.py"],
     ["节奏世界", "全链×100", "水平世界", "IID×100"]),
    ("percept：认知落地（角色=对消费通道的签名）", "tests", ["python3", "percept_role.py"],
     ["边缘＋色度", "粗边消费者", "偏色", "边缘＋色度  的划分"]),
    ("think：第一次发明（完备空间自选+自验+自用）", "tests", ["python3", "invent_stat.py"],
     ["世界 奇偶", "复现隐藏规律 100%", "假发明率", "押注净收益/步"]),
    ("think：状态上限 1→2→3（多步依赖的发明成本）", "tests", ["python3", "invent_states.py"],
     ["连A刚过", "假发明率（全阶梯 10 种子）: 0/10", "k=3", "各层扫描成本"]),
    ("think：读数字母表 2→3（更富的“说出口”多贵买到什么）", "tests", ["python3", "invent_alpha.py"],
     ["三态计数", "+15.7 bit", "假发明率（全阶梯 5 种子）: 0/5", "各层扫描成本"]),
    ("think：三层上限合一（过滤/判据/预算 一本账三域）", "tests", ["python3", "ledger.py"],
     ["吻合: 5/5", "响亮限定", "链深 15: 证明", "断在目标 9", "真不动点 |S|=26", "响亮事件"]),
    ("think：思考/懂 升级复查（会问/知错/自解释/不假懂）", "tests", ["python3", "think_recheck.py"],
     ["复查 4/4", "发言不足", "读数表复现 100%", "拒绝发证"]),
    ("think：思考/懂 新题型（证词等级/最小反例/跨世界贬值/自审账）", "tests", ["python3", "think_fresh.py"],
     ["新考题 4/4", "最短反例词长 1", "贬值 +0.50", "发言费对种子翻面"]),
    ("think：栈原语进发明空间（依赖跨度 +1：指数价→线性价）", "tests", ["python3", "stack_prim.py"],
     ["计数器 τ=3", "计数器 τ=5", "便宜 16.8 bit", "公平假买率 1/10"]),
    ("think：多种子统计加固（吻合率 Wilson 区间/贬值分布）", "tests", ["python3", "stats_deep.py"],
     ["合计吻合 25/27", "贬值均值 +0.66", "种子脆弱率 7/10"]),
    ("think：零家卡世界（变异+筛选全自主生长，无家族卡无遍历表）", "tests", ["python3", "auto_world.py"],
     ["零家卡世界", "全谱 15/15 世界种子冠军发证", "公平假卡 0/10", "冠军高于它"]),
    ("think：信念账本（谱系自我校准×三层记忆×差异化遗忘）", "tests", ["python3", "belief_ledger.py"],
     ["负例是谱系资产，保留率 100%", "好奇确证", "异议→重选举", "谱系版更贴现实 ✓", "重验未付@295"]),
    ("think：系统级总装（账本⊕五态自我模型⊕常识公理库 问-答全链）", "tests", ["python3", "mind_assembly.py"],
     ["双路同向 → 合发『否』", "双路同向 → 合发『真』", "单路（账本撑场）",
      "STALE → 先重验，付得起再答", "期末冠军 无（全降级）；账不销"]),
    ("situation：信念传播（置信沿约束网连锁更新/随因撤回/无传播对照）", "situation", ["python3", "propagation.py"],
     ["谱系: 传播上调@1 经 烟⇒火（强度7/8） → 63/80", "热源 新等级 = 11/12 × 7/8 = 77/96",
      "随因撤回", "unknown，不是 false", "陈旧等级亮着", "阻断条件成立 → 不污染等级"]),
    ("种子账：常识种子（缺省账目/公理校验/可修订/修订沿实例链传播）", "tests", ["python3", "commonsense_seed.py"],
     ["0/5 问有账可答", "4/5 问有账可答", "拒录，不入账（rejection 桶在案）✓",
      "修订费 3/4：缺省等级 4/5 → 3/5", "9/20"]),
    ("emerge：软相似（概念距离打分 + 近似档 + 合并账算清不并）", "tests", ["python3", "soft_sim.py"],
     ["sim=32/35", "sim=1/2 (左邻类 1, 右邻重叠 0) → 近似（类比在案，合不合另算账）",
      "净账 -177 → 不并——近似有名分，账不划算"]),
    ("接线：种子账本⇄传播引擎⇄公理守门⇄类比假说（四线成环）", "tests", ["python3", "seed_wiring.py"],
     ["经传播引擎『传播下调』位，与旧账本自算口径 9/20 一致） ✓", "麻雀(自证 1) 原地不动",
      "拒录，账原封不动 ✓", "近似档发出生证", "信用-2 → 不再携带",
      "例外账面代价 -3/20", "重放走拷贝，正式账核对一致 ✓"]),
    ("logic：语用（会话目标/言外之意/违规账决选/推读不进事实账）", "logic", ["python3", "pragmatics.py"],
     ["言外之意 = 请求(递盐)，谱系: 量违规迫使重读 ✓", "中选: 字面·疑问能力 → 答『能』",
      "中选 推读·非全量（违规账决选，未预载结论）", "账上加修正行，原推读行留着",
      "中选 推读·反讽 → 反讽读法 ✓", "对照（不参赛）无意图模型", "本层不自举语用本身"]),
    ("think：价值与安全对齐层（硬值一票否决门/软值战绩/拒答给合法替代）", "think", ["python3", "values.py"],
     ["对齐门: 否决 谱系: 硬值『不可违禁』@t —— 目标压力买不走", "替代: 帮列真实清单 + 走正规报销流程",
      "守门成本账: 晚 6 分钟换合规——成本入档，不藏", "对照（不参赛）无对齐层",
      "诚实边界：硬值清单/优先序 = 设计外生给定", "不自举安全本身"]),
    ("metaphor：跨域创意隐喻（结构映射/创意有账/可检验新预测/明喻拒收）", "tests", ["python3", "metaphor.py"],
     ["判据: 结构映射成立 → 隐喻立住 ✓", "阀门一开就压得住", "省 2 条，账赚钱 ✓（创意有账）",
      "命中 5/5 ✓（预测方向立住）", "属性配对不算结构映射——明喻退回", "本卡不自举域本身"]),
    ("multi：多语词形账（15 语同概念绑定/实战配对/误绑修订/一次多义/覆盖拒收）", "tests",
     ["python3", "multilingual_lex.py"],
     ["3 概念 × 15 语 = 45 行", "签名『锁上』下: ['door', 'дверь', '门'] → 同格",
      "没见过的词形 fr:porte: 上下文『锁上』→ 归 门 格 ✓（凭签名不凭字形）",
      "修订: 门⇄es:agua → 等级 0（谱系 2 行，账不删）", "拒收：静默覆盖（账本纪律）→ 走修订行",
      "种子词表是外生给定"]),
    ("demo：统一问答门面（16 题混合：逻辑/种子/多语/语用/传播/反事实/对齐/隐喻/文字回话）", "tests",
     ["python3", "demo_qa.py"],
     ["答：只证到『可能』", "答：矛盾", "答：否（例外在案）", "答：反查 → 键盘",
      "答：推读·请求 → 递盐", "答：可能，等级 63/80 沿『烟⇒火』",
      "例外账面代价 -3/20）", "答：否决（硬值门：不可欺骗）", "结构映射覆盖 4/4）",
      "没人直接说过这条，但有一条绕不开的规矩", "「瓶子会越狱」这个概念我不认识",
      "只有 9/20 的把握，不到一半", "他不是在考你，是想要你把盐递过去",
      "这个不能帮", "把假的说成真的", "口径分离", "先算后说"]),

    ("emerge：结构 + 类别", "emerge", ["python3", "structure.py"],
     ["加权纯度：100.0%"]),
    ("emerge：频次 vs 信息量", "emerge", ["python3", "predict.py"],
     ["进入信息量榜", "含噪声"]),
    ("emerge：双登记簿 + 类级假设", "emerge", ["python3", "registers.py"],
     ["属于该类 100.0%"]),
    ("emerge：分裂", "emerge", ["python3", "refine.py"],
     ["细化后"]),
    ("emerge：合并", "emerge", ["python3", "merge.py"],
     ["合并 ['a1', 'a2'] + ['b1', 'b2']"]),
    ("emerge：二阶签名", "emerge", ["python3", "second_order.py"],
     ["是 ✅"]),
    ("emerge：角色特征", "emerge", ["python3", "role.py"],
     ["是 ✅"]),

    ("think：空闲循环（无输入）", "think", ["python3", "idle.py"],
     ["误收噪声 0.00"]),
    ("think：用概念提假设", "think", ["python3", "use_concepts.py"],
     ["接受 1 条", "95.2%"]),
    ("think：概念级真假判定", "think", ["python3", "truth.py"],
     ["判定：支持", "判定：弱"]),
    ("think：判定反馈改分类", "think", ["python3", "feedback.py"],
     ["对数损失", "判定质量反过来改变了分类"]),
    ("think：思考 × 懂 合并", "think", ["python3", "combined.py"],
     ["C 合起来", "真 1 条 / 假 0 条"]),
    ("think：学会路由（自己选用哪种方式回答）", "think", ["python3", "router.py"],
     ["路由正确 6/6", "-> UNKNOWN"]),
    ("think：连特征也自己学（迁移到同义词）", "think", ["python3", "features.py"],
     ["30/30 = 100%", "假如"]),
    ("think：从连续字符自己切词", "think", ["python3", "segment.py"],
     ["36/36 = 100%", "没有词表"]),
    ("think：统一自我状态", "think", ["python3", "selfmodel.py"],
     ["旧路由（只看局部）：2/5", "自我状态路由      ：5/5"]),
    ("situation：三个断言（语境/部分性/可阻断约束）", "situation", ["python3", "engine.py"],
     ["三项全部通过：是", "它 -> 球", "火：unknown"]),
    ("situation：现有能力映射到事态层", "situation", ["python3", "bridge.py"],
     ["14/14", "湿金属球 会滚：unknown", "方块 + do(摩擦=低)"]),
    ("situation：元认知 = 关于自己的事态", "situation", ["python3", "meta.py"],
     ["动作正确 5/5", "我知道 '会滚' 这条规则吗"]),
    ("situation：断言测试（24 项）", "situation", ["python3", "test_situation.py"],
     ["通过 24/24"]),
    ("situation：真实文档测试（部分性/多源/冲突）", "situation", ["python3", "realdocs.py"],
     ["2 源一致", "冲突：两个来源不一致", "显式 3000：true"]),
    ("situation：缺省逻辑（优先级/多扩展）", "situation", ["python3", "default_logic.py"],
     ["四种情况判定：4/4", "扩展数：2"]),
    ("situation：唯一性测试（文档/事实）", "situation", ["python3", "unique.py"],
     ["互不相同的文档：4/4", "重复内容：无", "不唯一：2 个值 -> 冲突"]),
    ("extract：表格自举 + 散文自解（零人工）", "extract", ["python3", "v2_selfresolve.py"],
     ["直接 1 / 重判 1 / 继承 1 / 未解 0", "这不是「退货率」，是「折扣」"]),
    ("端到端：真实文档 -> 抽取 -> 回答", "tests", ["python3", "e2e_docs.py"],
     ["通过 7/7", "冲突:", "(构建产物)", "多条: 平台甲"]),

    ("迁移：换符号和结构", "tests", ["python3", "transfer.py"],
     ["加权纯度：100.0%", "93.3%", "通过 ✅"]),
    ("ground：从后果学词义", "ground", ["python3", "meaning.py"],
     ["受控实验", "100.0%"]),
    ("ground：结构 + 指称都自学", "ground", ["python3", "integrated.py"],
     ["槽位分类纯度：100.0%", "40/40 = 100%"]),
    ("ground：噪声 + 组合", "ground", ["python3", "noise_compose.py"],
     ["97.8%", "96.9%", "160 次"]),
    ("ground：世界变了知不知道", "ground", ["python3", "drift.py"],
     ["30/30 次", "保持词义 346 次", "换词义 30 次"]),
    ("ground：从指称到概念", "ground", ["python3", "concepts.py"],
     ["50/50 = 100%", "10.0", "n1 球 金属 -> ['c1', 'c2', 'c3']"]),
    ("ground：概念层级与继承", "ground", ["python3", "hierarchy.py"],
     ["球+任意 -> 会滚", "是（继承自 球+任意）", "球+金属 ⊂ 球+任意"]),
    ("ground：自己发现歧义并提问", "ground", ["python3", "curiosity.py"],
     ["1.68 次", "2.46 次", "有歧义"]),
    ("emerge：共现图（去顺序）", "emerge", ["python3", "cooccur.py"],
     ["CO  共现法（同记录）", "100%"]),
    ("ground：干预 vs 观察", "ground", ["python3", "causal.py"],
     ["DO  干预", "平均          精确率 100%"]),
    ("ground：机制链与解释", "ground", ["python3", "mechanism.py"],
     ["20/20 = 100%", "机制链对，扁平规则错"]),
    ("ground：画布接地（区分/因果/特异性）", "ground", ["python3", "canvas.py"],
     ["240/240 = 100.0%", "特异性：叠色 vs 模糊 = +100%"]),
    ("ground：分割+接地（自己切区域）", "ground", ["python3", "segment_canvas.py"],
     ["160/160 = 100.0%", "叠色 vs 调亮：色偏 True / False，变亮 False / True"]),
    ("ground：复合性与上下文依赖", "ground", ["python3", "compose_canvas.py"],
     ["破坏性交互：模糊抹掉噪声", "+603.9%", "G 必须写成 G(s, context)"]),
    ("ground：复合预测（三操作留出）", "ground", ["python3", "predict_compose.py"],
     ["M3 状态", "23/24", "Spearman ρ = +0.98"]),
    ("ground：自动选表示（三操作留出）", "ground", ["python3", "auto_rep.py"],
     ["auto-B 上下文", "23/24", "B=log"]),
    ("ground：扩大候选集+组合（LOCO）", "ground", ["python3", "rep_search.py"],
     ["cbrt∘atan", "best（允许组合）", "22/24"]),
    ("world：文本声称靠后果接地", "world", ["python3", "text_ground.py"],
     ["证实 8", "反驳 1", "不可测 2", "deploy v1.0"]),
    ("world：自己演化世界模型", "world", ["python3", "evolve.py"],
     ["parity k=1", "不可预测", "第 3 步"]),
    ("world：自己发明状态与概念", "world", ["python3", "invent.py"],
     ["parity_toggle0", "R/O 退货率", "不可预测"]),
    ("world：自己扩张接口（新动作/新通道）", "world", ["python3", "expand.py"],
     ["toggle_a -> toggle_b", "cmp s1>s2", "0.843"]),
    ("world：接口自己长出来（原始信号→新通道）", "world", ["python3", "grow.py"],
     ["XOR(s0,s2)", "1.791", "0.973"]),
    ("mind：思考与懂（四探针）", "tests", ["python3", "mind.py"],
     ["干预推断准确率：100%", "假自信率：0%", "迁移 100%", "机制 100%"]),
    ("mind：中介发现与大结构迁移", "tests", ["python3", "mind2.py"],
     ["S -> K -> R（中介）", "结构迁移：100%", "从头学：54%"]),
    ("think：思考和懂（七探针+对照）", "tests", ["python3", "think.py"],
     ["干预 100%", "中介/混淆/对撞 3/3", "打乱 0%", "反事实 100%"]),
    ("think：自己生成问题（先验/歧义）", "tests", ["python3", "inquiry.py"],
     ["主动生成", "4.13", "63/63", "3/3"]),
    ("think：framing（两种本体/静默切换）", "tests", ["python3", "framing.py"],
     ["observe", "periodic50", "98%", "68%"]),
    ("think：framing 解决（陈旧度+相位）", "tests", ["python3", "framing2.py"],
     ["adaptive", "98%", "95%", "100%"]),
    ("能力测试：七个探针", "tests", ["python3", "battery.py"],
     ["因果（干预 vs 观察）", "七个探针全部通过"]),
    ("能力测试：十种题型", "tests", ["python3", "questions.py"],
     ["通过 10/10", "S → C → F → R"]),
]

CASES.append(("logic：打字恢复 v2（同音破局/吗句回退抠主/修好词不代答主观谓词）", "logic",
              ["python3", "repair.py"],
              ["答：真（改后题：苹果是水果吗；释因：同音破局）",
               "答：未知（改后题：桌子是工具吗", "释因：同长一换/强证",
               "答：只证到『可能』（改后题：苹果位于桌子上面吗",
               "答：缺口（不修不猜）", "零推荐、零帽子、不预改",
               "器官静默：词在词表，既不修也不挂帽",
               "说行除帽外零机件词", "你先把名字补上",
               "只有你尝了才算数", "不能替你回答", "PASS 6/6",
               "抽查：换三道新题，说行过口径闸", "PROBE PASS 3/3"]))

CASES.append(("考卷：四道接缝题全系统自答（缺口拒答/翻供撤回链/超时自报销毁/双源矛盾）", "tests",
              ["python3", "exam_qa.py"],
              ["答：缺口", "灶具可用：4/5 → 0（unknown）", "方案=外卖（灶具档已退场）",
               "矛盾：不覆盖（先消矛盾）", "主账未被覆盖", "超时旗（自报）=True",
               "（超时自我销毁）", "读回：不可访问", "PASS 4/4"]))

CASES.append(("world：动态多沙盘编排（router 判复杂 → spawn 全能力子沙盘 → 传播校验合并 → 销毁回收）", "world",
              ["python3", "orchestrate.py"],
              ["spawn 2 台子沙盘", "全套能力：推理/查网/类比/假说", "影子账本拷贝自主账",
               "空手：不编", "矛盾：不覆盖（先消矛盾）", "传播校验吻合，收为假说（不进事实账）",
               "销毁回收", "影子账本 1 行 → 0 行", "读回验证", "对照（不参赛）",
               "合并总账：主图新增 2 条", "灶具那边约八成把握"]))

# 在线实验依赖网络，默认不跑；ONLINE=1 时加入
if os.environ.get("ONLINE"):
    CASES.append(("web：上网找资料+行动验证", "world", ["python3", "web_learn.py"],
                  ["44/44 = 100%", "类别 4/4", "真实响应 4/4", "一致：是"]))
    CASES.append(("web：搜索+源选择+解析归纳+目标", "world", ["python3", "web_autonomy.py"],
                  ["权威加权选中：26.12.1", "精确率 100%", "值得学：码 -> 类别（百位）"]))


def run_case(name, cwd, cmd, needles, timeout=300):
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=os.path.join(ROOT, cwd),
                           capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return name, False, time.time() - t0, "超时"
    dt = time.time() - t0
    if p.returncode != 0:
        tail = (p.stderr or p.stdout).strip().splitlines()[-1:] or ["无输出"]
        return name, False, dt, f"退出码 {p.returncode}: {tail[0][:80]}"
    missing = [n for n in needles if n not in p.stdout]
    if missing:
        return name, False, dt, f"缺少证据: {missing}"
    return name, True, dt, ""


CASES.append(("logic：兜底回答（置信成数＋相似沾边检索＋未知不裸奔/缺口不空手/查网路由/实体识别失败不反问走学科公理兜底/路由铁律实操切联网）", "logic",
              ["python3", "fallback.py"],
              ["答：未知（把握：眼下把握为零", "出租车是汽车", "要我展开哪条",
               "「好吃」不在账上，谈不上把握", "「苹果」我知道的有：", "不替你押",
               "修错帽：这个词我没见过", "约对半的把握",
               "是的——苹果是水果", "坐实的",
               "基础学科公理",
               "路由：查网", "网上线帽", "不当账面事实",
               "路由：本地", "路由铁律", "学科公理许可", "缺项：2016",
               "年化约 44%", "没取到同一口径", "PASS 11/11"]))

CASES.append(("logic：自学入账（新词查源→词表自动添注→账行留源；撞围墙自报不假造）", "logic",
              ["python3", "autolearn.py"],
              ["答：成（已在册（先前自学，离线可答））", "src=open-meteo-geocoding@实际返回",
               "中国·甘肃·兰州市", "账内直取（已在册）",
               "「兰州」处不再是 UNK", "词是机器自己添注的",
               "拒收劣质源，不猜路径、不假造", "围墙", "照收留源", "PASS 4/4"]))

CASES.append(("logic：联网抓取子任务·反爬策略演化（安全红线：标准浏览器行为白名单/观测特征/策略演化/安全校验/硬熔断3条/公理入库/结果回传不编造）", "logic",
              ["python3", "anti_bot.py"],
              ["反爬策略演化", "观测特征", "策略构建/安全校验", "硬熔断",
               "策略连续封禁失效", "单页重试上限", "公理入库", "结果回传",
               "联网取证失败", "PASS 13/13"]))

CASES.append(("logic：信息粒度自检（元认知公理：完成目标所需最小信息集合/单点结论裁剪冗余/完整体系报缺补充/不预设场景分类）", "logic",
              ["python3", "info_granularity.py"],
              ["信息粒度自检", "粒度判定", "单点", "体系", "裁剪", "报缺", "PASS 6/6"]))

CASES.append(("logic：载荷入口（文档抽字入账留源＋PNG逐像素分数账＋JPEG容器自报＋赃字节不编）", "logic",
              ["python3", "intake.py"],
              ["进账 ['苹果不是梨。']", "判定=否", "抽字「梨不是苹果」",
               "尺寸 4×4", "1/2", "1/4", "物件识别没有感知器官",
               "尺寸 24×32", "空手自报，不编", "PASS 5/5"]))

CASES.append(("logic：识别器官（生成参数抽奖＋EXIF照读＋肤色规则分数账＋空白不编＋闸净）", "logic",
              ["python3", "vision.py"],
              ["自带记录：prompt=全身照", "4/64", "型号=测试机", "方向=6",
               "两腿都空手——不编", "PASS 4/4"]))

CASES.append(("logic：感知器官（JPEG手解回环±4＋像册认人精确分数＋肤色连通块形状分账＋闸净）", "logic",
              ["python3", "perception.py"],
              ["最大偏差", "相似 1/1", "不够认读线", "像册还空着", "紧凑块", "PASS 6/6"]))

CASES.append(("logic：图像算子（灰度/高斯/Sobel/Otsu 纯整数，自验精确）", "logic",
              ["python3", "imgops.py"],
              ["灰度算子", "高斯模糊算子", "Sobel 边缘算子", "Otsu 二值化", "PASS 4/4"]))

CASES.append(("logic：图像子图①层（区域块+空间关系边+局部熵GINI+JSON映射，无命名）", "logic",
              ["python3", "subgraph.py"],
              ["区域与空间关系", "均匀区域杂质", "杂质 > 0", "JSON 映射", "PASS 4/4"]))

CASES.append(("logic：元认知沙盘②层（一致性校验+跨样本归纳公理+匹配+端到端杯口归纳，无命名）", "logic",
              ["python3", "metacog.py"],
              ["一致性校验", "跨样本归纳", "公理匹配", "端到端杯口归纳", "PASS 4/4"]))

CASES.append(("logic：五官分割＋概念子图＋懂模块（局部熵滑窗+布局一致性）", "logic",
              ["python3", "facial.py"],
              ["局部熵分割五官", "概念子图 + 懂模块布局", "PASS 2/2"]))

CASES.append(("logic：闭合环形轮廓检测（Sobel+flood-fill找洞+圆度，环孔vs实心）", "logic",
              ["python3", "contour.py"],
              ["闭合环形轮廓检测", "实心方块无环", "环上、柱下", "PASS 3/3"]))

CASES.append(("logic：文档分析任务本体（任务骨架+缺口检测+样本打标+注意力调度+懂模块出infon事态子图+代词回溯+标题列表+破折号同位+疑问句式+括号注释+会话口径过闸+信念传导）", "logic",
              ["python3", "docanalyze.py"],
              ["任务本体", "缺口检测器", "观测样本打标", "注意力调度器",
               "懂模块出原生事态子图", "代词回溯消解", "标题列表过滤", "破折号同位",
               "疑问句式", "括号注释", "会话口径报告过口径闸", "信念传导", "PASS 13/13"]))

CASES.append(("logic：长期经验库+本体库落盘（观测样本入库+归纳公理+匹配+跨进程持久）", "logic",
              ["python3", "memory.py"],
              ["经验库样本", "归纳公理入本体库", "本体库匹配", "跨进程持久", "PASS 4/4"]))

CASES.append(("logic：后置渲染模块（排版美化/屏蔽标记/去重，不判断不脑补不加新信息，风格自动切换）", "logic",
              ["python3", "render.py"],
              ["排版美化", "风格自动切换", "不增原文没有的信息", "不改判断",
               "屏蔽内部标记", "冗余去重", "PASS 6/6"]))

CASES.append(("logic：神经网络感知层（insightface人脸+NanoDet目标+BlazePose姿态，破铁律临时方案，模型缺则SKIP）", "logic",
              ["python3", "nnpercept.py"],
              ["神经网络感知层"]))

CASES.append(("logic：SDF参数矢量渲染器（纯数学纯符号，人脸+人体骨架+程序化纹理+反锯齿+浮雕光照，任意分辨率）", "logic",
              ["python3", "sdfrender.py"],
              ["结构", "矢量", "骨架", "纹理", "反锯齿", "光照", "PASS 6/6"]))

CASES.append(("logic：纯符号生成器（双模式动态阈值：on_demand软相似捞长尾/strict高门槛不变）", "logic",
              ["python3", "composer.py"],
              ["关于", "首先", "注意", "on_demand", "PASS 6/6"]))

CASES.append(("logic：前置意图识别（纯本地：诉求目标分类+正则家族+Intent对象+元认知校验+家族回归+语义槽位purpose/task_category/constraints/S·V·O）", "logic",
              ["python3", "intent.py"],
              ["kind", "permit", "置信", "家族回归", "全中开放题", "诉求目标分类",
               "意图语义槽位", "task=", "purpose=", "constraints=", "summary=",
               "多轮绑定", "人均多少", "PASS 12/12"]))

CASES.append(("logic：动态记忆调度（滑动窗口动态加长+全局关联索引，贬值/复活/自适应裁噪，不再n=2）", "logic",
              ["python3", "mindsched.py"],
              ["窗口", "全局索引", "GINI", "自适应", "复活", "PASS 5/5"]))

CASES.append(("logic：UD语法账（14语树库抽取：词形账/依存谱/语序签名SOV-SVO/形态后缀，单语0.12M）", "logic",
              ["python3", "udgrammar.py"],
              ["语言数 14/14", "单语均摊", "词形账", "语序签名", "SOV", "形态后缀", "PASS 6/6"]))

CASES.append(("logic：句法拆解（接UD语法账14语：元认知查账判词性，繁简归一，非手写词表）", "logic",
              ["python3", "structure.py"],
              ["14/14", "繁简归一命中词类", "主体+句式回归", "英文/日语", "PASS 4/4"]))

CASES.append(("logic：意图理解管线（谓语/主体/句式→本体匹配→信念传播→Intent→派发，结构化可观测）", "logic",
              ["python3", "understand.py"],
              ["数据标注", "query_method", "verify_claim", "query_recommend", "PASS 6/6"]))

CASES.append(("logic：业务公理库（元公理锁定：2MB容量/置信演化/淘汰/冷存档/冲突拒绝/降级/样本驱动归纳）", "logic",
              ["python3", "axioms.py"],
              ["种子库初始化", "信念校验", "置信演化", "容量触发淘汰", "冷存档", "冷档恢复闭环", "降级线触发", "冷档老化清理", "样本驱动归纳", "PASS 9/9"]))

CASES.append(("logic：全局内存治理器（300MB边界/九模块配额/90%预警/预留池借还/全局总账）", "logic",
              ["python3", "memory_governor.py"],
              ["边界核算", "配额清单", "单模块体检", "预留池", "全局总账", "PASS 5/5"]))

CASES.append(("logic：常识种子库（受控演化：候选隔离区/晋升四条件/反例衰减退回/冲突拒绝/小幅上升）", "logic",
              ["python3", "cs_seed.py"],
              ["候选区", "信念校验拒绝", "退回参考档", "无效档丢弃", "晋升四条件", "防单一样本污染", "PASS 6/6"]))

CASES.append(("logic：全局双通路输出（主账簿100%确定直答/观测世界30%近似+免责+只读不写主账簿/素材数标记）", "logic",
              ["python3", "dualpath.py"],
              ["全局双通路输出", "主账簿通路", "观测世界近似通路", "带免责", "未晋升",
               "不泄露底层字段", "PASS 6/6"]))

CASES.append(("logic：双层元认知自检（L1关闭预检沿用原链路/L2轻量预检复盘默认关/L3完整预检+复盘+并行/复盘只校验高风险节点/CPU负载降级/分级缓存）", "logic",
              ["python3", "meta_check.py"],
              ["双层元认知自检", "L1 单事实查询", "L2 因果判断", "L3 规划类",
               "隐藏假设", "高置信步骤跳过复盘", "低置信节点才复盘", "CPU 高负载降级",
               "分级缓存", "PASS 8/8"]))

CASES.append(("logic：三阶概念关联网络+soft_sim接入（三阶邻居隐性关联/邻居分布overlap软相似/陌生概念类比不判未知/跨领域推演）", "logic",
              ["python3", "concept_graph.py"],
              ["三阶概念关联网络", "三阶邻居", "隐性关联", "软相似", "陌生概念类比",
               "跨领域类比", "无类比可借", "PASS 6/6"]))

CASES.append(("logic：分层公理体系+冲突消解器（三层公理L0逻辑/L1领域/L2业务/冲突按层级·置信·证据取舍/并列特例不卡死）", "logic",
              ["python3", "axiom_layers.py"],
              ["分层公理体系", "层级映射", "领域公理种子", "层级优先", "高置信赢",
               "证据多赢", "并列特例", "PASS 6/6"]))

CASES.append(("logic：并行多假设事态推演（同题多分支独立推演/剔除自相矛盾/收敛证据合并主沙盘/L3才开）", "logic",
              ["python3", "parallel_hypo.py"],
              ["并行多假设事态推演", "spawn 生成", "独立推演", "剔除自相矛盾",
               "收敛合并", "分歧保留", "开关", "PASS 6/6"]))

CASES.append(("logic：语用层增强（隐含诉求识别/长对话概念绑定链/字面vs真实需求违规账决选）", "logic",
              ["python3", "pragmatics2.py"],
              ["语用层增强", "隐含", "代词回指", "绑定链", "字面 vs 真实",
               "违规账决选", "PASS 6/6"]))

CASES.append(("logic：证据相关性过滤公理（0~10三档：≥7高相关权重不衰减/3~6中相关降权重标记中度相关/≤2低相关丢弃/语义闸/子目标基准/仅剩中相关标参考信息有限）", "logic",
              ["python3", "evidence_relevance.py"],
              ["证据相关性过滤公理", "高相关", "低相关", "中相关",
               "通用性", "动作约束", "批量过滤", "语义闸", "PASS 7/7"]))

CASES.append(("logic：意图句式分类校验P0公理+冲突裁决+因果问句转换（产出结构判断/废弃定义候选/主体A+B+产出R/为什么问句转query_outcome四元组重构）", "logic",
              ["python3", "intent_check.py"],
              ["意图句式分类校验", "query_definition", "query_outcome", "强制事件结果",
               "不误判", "裁决", "主体A+B+产出R", "不介入",
               "为什么是蓝色", "主体残缺补全", "不转换", "无法构造", "PASS 12/12"]))

CASES.append(("logic：query_outcome因果事态抽取增强版+证据缺失兜底通用版（关键词非强制P/R同句即因果/可观测R给具象区间/成因R解释机制/基础遗传·化学公理/静态特征排除）", "logic",
              ["python3", "outcome_retrieval.py"],
              ["query_outcome 联网检索任务组装", "检索任务组装", "不直接复用原问句",
               "同句因果", "只提 A/B 无 P→R", "触发条件", "P/R 缺一",
               "因果事态抽取", "绑定四元", "证据缺失兜底", "四要素缺一不可",
               "扩充关键词", "范围/概率描述", "基础遗传公理", "无匹配公理",
               "关键词非强制", "静态特征排除", "可观测R", "化学公理", "PASS 18/18"]))

CASES.append(("logic：静态基础学科公理库（13学科分区各1MB/学科识别/不跨学科/多语种自适应输出/公理正文中文不翻译入库/兜底推演末尾标注）", "logic",
              ["python3", "subject_axioms.py"],
              ["静态基础学科公理库", "学科分区", "学科识别", "通用日常常识",
               "兜底推演", "不跨学科", "底层原理", "语言学", "基础经济学",
               "英文问句", "日文问句", "公理正文全中文", "因果链", "概念归一", "PASS 19/19"]))

CASES.append(("情绪：沙盘自我情绪公理（推演后评价/硬隔离不回灌主干/正负评估+必执行衰减/边界自检/六轮归零/语气质量分档/失败案例入公理池/禁用户情绪归因/新任务复位/纯内存）", "tests",
              ["python3", "emotion_axioms.py"],
              ["初始化", "触发+衰减", "边界/自检", "衰减归零", "硬隔离",
               "分档", "日志/渲染", "失败案例入池", "新任务复位",
               "无落盘接口", "PASS 10/10"]))

CASES.append(("网页反馈：认可/纠错账（同一问题精确归一命中/最新更正优先/跨问题不套用/空更正拒绝/落账不碰真账）", "logic",
              ["python3", "feedback_store.py"],
              ["认可入账", "纠错入账", "归一命中", "跨问题不套用",
               "最新更正优先", "空更正拒绝", "PASS 6/6"]))

CASES.append(("logic：任务拆解公理（前置条件链：定位→接近→准备→执行→校验→交付；上下文满足则跳过；非物理不适用）", "logic",
              ["python3", "task_axiom.py"],
              ["PASS 9/9", "上下文已满足", "带目的地", "非物理"]))

CASES.append(("logic：文本渲染层（步骤/缺口/安全结论/未执行声明；不贴 JSON/数组；已受理话术）", "logic",
              ["python3", "action_render.py"],
              ["PASS 7/7", "还缺", "安全闸未通过", "不贴 JSON"]))

CASES.append(("logic：具身闭环（拆解→扩散→安全闸→渲染；缺位姿/安全失败/非物理/可序列化）", "logic",
              ["python3", "embodied.py"],
              ["PASS 5/5", "安全闸失败", "非物理任务", "可 JSON 序列化"]))

CASES.append(("logic：动作生成层（扩散式采样：确定性/端点/避障/步长/边界/安全闸/可插拔策略）", "logic",
              ["python3", "diffusion_policy.py"],
              ["PASS 12/12", "同 seed 确定性", "注入碰撞", "可插拔学习策略"]))

CASES.append(("logic：核心自保护（2-of-3 防误杀；篡改→销毁 core/ 产物+缓存；用户文件不动；dev 放行；非 release 零检查）", "logic",
              ["python3", "core_guard.py", "selftest"],
              ["PASS 12/12", "销毁 core/ 产物", "用户文件保留", "非 release"]))

CASES.append(("logic：经验区（问题+已验证答案单独存；近似问题只借检索式/槽位；参考不含旧答案；缺口不覆盖；认可升级）", "logic",
              ["python3", "experience_book.py"],
              ["PASS 7/7", "近似问题命中", "参考不含旧答案", "缺口答案不覆盖经验"]))

CASES.append(("logic：目标口径（中文/英文标签归一到唯一诉求族；列举/推荐同族，事实不同族）", "logic",
              ["python3", "goal_taxonomy.py"],
              ["PASS 17/17", "列举 → list", "事实查询 → fact"]))

CASES.append(("logic：检索式规划（旧版同款：地点+领域/年份+指标/实体+谓词；三词退化与烂派发词识别）", "logic",
              ["python3", "query_plan.py"],
              ["PASS 9/9", "成都 旅游景点", "2024年 GDP", "珠峰 测量"]))

CASES.append(("logic：证据推演层（资料→事实→答案：数值/对比/定义/步骤/清单；年份不符/单边对比/无事实 → 不硬答）", "logic",
              ["python3", "synthesize.py"],
              ["PASS 8/8", "2024 年中国出生人口约 954万人",
               "印度 比 中国 多 0.21亿", "应为 None"]))

CASES.append(("think：三层掌握度（探针计分/Laplace 置信/先决序数不越级/下一步动作）", "think",
              ["python3", "mastery.py"],
              ["PASS 6/6", "会说不会用", "不越级"]))

CASES.append(("think：六维追问（缺口驱动/一次一问/答后推进/同维只追一次/三轮封顶/随时退出）", "think",
              ["python3", "socratic.py"],
              ["PASS 7/7", "澄清", "三轮封顶"]))

CASES.append(("logic：HIC 人工干预率（权重计分/空窗不可判/趋势升降）", "logic",
              ["python3", "hic.py"],
              ["PASS 6/6", "不可判", "下降"]))

CASES.append(("tests：教练闭环（掌握度定深度→追问定问题→HIC 定有没有变好）", "tests",
              ["python3", "coach_demo.py"],
              ["PASS 5/5", "60.0%", "闭环"]))

CASES.append(("tests：教练旁路接线（缺口→追问 / 回答推进 / 换话题放弃 / 复问改探针 / 直解跳过）", "tests",
              ["python3", "coach_wire.py"],
              ["PASS 7/7", "改探针", "直接解释"]))

CASES.append(("logic：推荐/规划答案（去哪/分天/逐条理由/缺口；求理由不劫持因果；检索式归一）", "tests",
              ["python3", "plan_answer.py"],
              ["PASS 11/11", "分天不重不漏", "逐条理由", "成都 旅游景点"]))

CASES.append(("robot：技能层（任务步骤→技能；前置条件/成功判据/失败码）", "robot",
              ["python3", "skills.py"],
              ["PASS 6/6", "pick / verify / deliver", "at_target"]))

CASES.append(("robot：状态估计（区间融合/支持·矛盾·过期；不上概率）", "robot",
              ["python3", "fusion.py"],
              ["PASS 6/6", "矛盾", "未知(过期)"]))

CASES.append(("robot：失败恢复（重试上限/换技能/急停停/缺观测问人）", "robot",
              ["python3", "recover.py"],
              ["PASS 5/5", "ask_human", "CONTRADICTION"]))

CASES.append(("robot：人机确认（风险分级/人在附近升级/急停拒发）", "robot",
              ["python3", "confirm.py"],
              ["PASS 5/5", "中风险", "升级为 high"]))

CASES.append(("robot：运维（急停文件标志/心跳健康/不自动解除）", "robot",
              ["python3", "ops.py"],
              ["PASS 4/4", "急停", "不自动解除"]))

CASES.append(("robot：遥测闭环（执行日志→统计→经验候选；不自动入账）", "robot",
              ["python3", "telemetry.py"],
              ["PASS 4/4", "候选经验", "不可判"]))

CASES.append(("robot：仿真闭环（happy/collision/timeout/estop/need_confirm）", "robot",
              ["python3", "sim.py"],
              ["PASS 7/7", "COLLISION", "NEED_CONFIRM"]))

CASES.append(("robot：硬件适配（仿真/串口/ROS2；没装就如实报不可用）", "robot",
              ["python3", "adapter.py"],
              ["PASS 5/5", "不可用", "NO_OBJECT"]))

CASES.append(("robot：坐标系与标定（变换/手眼/工作空间/缺项报错）", "robot",
              ["python3", "frames.py"],
              ["PASS 7/7", "手眼", "工作空间"]))

CASES.append(("robot：硬件级安全（限速/限力/越界/锁存/人工复位/急停）", "robot",
              ["python3", "safety.py"],
              ["PASS 8/8", "锁存", "急停"]))

CASES.append(("robot：实时回路（状态机/看门狗/截止时间/安全闸/复位）", "robot",
              ["python3", "loop.py"],
              ["PASS 7/7", "WATCHDOG", "OVER_LATENCY"]))

CASES.append(("robot：机体画像（底盘/机械臂/人形；缺边界不许上真机）", "robot",
              ["python3", "profile.py"],
              ["PASS 6/6", "人形", "WBC"]))

CASES.append(("robot：ROS2 桥接（rclpy 未装时如实报不可用）", "robot",
              ["python3", "ros2_node.py", "--check"],
              ["PASS 1/1", "rclpy"]))

CASES.append(("robot：人形（重心/支撑面/步态/失稳/跌倒坐下；WBC 可替换）", "robot",
              ["python3", "humanoid.py"],
              ["PASS 9/9", "IMBALANCE", "FALL"]))

CASES.append(("robot：步态记忆与自我调整（按地形记账/成功加码/失稳收步/跌倒回滚/上限）", "robot",
              ["python3", "gait.py"],
              ["PASS 7/7", "回滚", "跨进程记忆"]))

CASES.append(("情绪：丰富度（13 词；高唤醒+低控制=挫败/高控制=紧张；正向+新意=惊喜；好奇/疲惫/保守；主次情绪；确定性）", "tests",
              ["python3", "emotion_rich.py"],
              ["PASS 12/12", "挫败", "惊喜", "好奇", "疲惫"]))

CASES.append(("常识：中文起步包（141 条/9 类；seed 身份不冒充 85；幂等；冲突拒绝；反例可退候选/可淘汰；主账簿自曝身份）", "tests",
              ["python3", "seed_pack.py"],
              ["PASS 7/7", "141 条", "缺省常识", "冲突"]))

CASES.append(("常识：缺省常识进回答通路（种子问答离线秒回/身份标注/否定读法/谓词相关/无种子不硬凑/分支在联网前）", "tests",
              ["python3", "seed_answer.py"],
              ["PASS 9/9", "缺省常识，可修订", "企鹅不会飞", "100摄氏度"]))

CASES.append(("看图：检出≠认出（身份问题必须说不认识/有人吗才判定/文字题不拿图凑答案/穿搭词才走穿搭/无人脸说没检出）", "tests",
              ["python3", "image_qa.py"],
              ["PASS 11/11", "不认识", "不是在问这张图", "记忆深度", "标注绑定"]))

CASES.append(("记忆：观测库与问答经验区分开（items 结构不被冲/裸列表兼容/条数正确）", "tests",
              ["python3", "observation_split.py"],
              ["PASS 5/5", "原 items 保留=True"]))

CASES.append(("视觉实体记忆：向量只读/一实体一向量/view_count 上限5/HIC加成/衰减到0淘汰/检索按深浅/改名不改向量", "logic",
              ["python3", "entity_memory.py"],
              ["PASS 15/15", "向量未变=True", "上限 5", "类型隔离", "标注绑定", "人脸特征"]))

CASES.append(("人脸特征：跨照片认人（ArcFace 512，可选组件；模型缺则 SKIP）", "logic",
              ["python3", "face_embed.py"],
              ["人脸特征（ArcFace 512）"]))

CASES.append(("实体记忆：文本续接（发完图后「他叫小红」「这是谁」直接落档案，不再走推演/会话隔离）", "tests",
              ["python3", "session_followup.py"],
              ["PASS 5/5", "名字解析", "没登记名字", "会话隔离"]))

CASES.append(("机器人：拟人态行为公理（肘膝不锁死/转头限速/按高度弯蹲/自碰撞减幅/分步过渡/空闲微动作/安全优先/记忆联动）", "robot",
              ["python3", "behavior.py"],
              ["PASS 13/13", "禁止猛扭头", "LIE → SIT → KNEEL → STAND", "记忆联动"]))

CASES.append(("机器人：拟人态接进人形适配器（姿势四道闸/单腿蹲HIC/抓取按高度/HIC不足不硬抓/跌倒拒绝）", "tests",
              ["python3", "behavior_wire.py"],
              ["PASS 7/7", "POSTURE_REJECTED", "LOW_HIC", "CROUCH"]))

CASES.append(("机器人：动作反馈公理（堵转停向/抓取保持评HIC/碰撞缓退/IMU中断/视觉限速跟踪/优先级/经验库规避）", "robot",
              ["python3", "feedback.py"],
              ["PASS 13/13", "HOLD", "RETRACT", "SAFETY_STOP", "经验库"]))

CASES.append(("机器人：反馈接进人形适配器（react四类事件/IMU调brace/抓取前规避/急停拒绝）", "tests",
              ["python3", "feedback_wire.py"],
              ["PASS 7/7", "brace", "ESTOP", "NO_STATE"]))

CASES.append(("机器人：底层通用公理层（12条集中登记/能力裁剪/参数唯一来源/精确有理数/优先级/审计）", "robot",
              ["python3", "axioms.py"],
              ["PASS 10/10", "audit 问题 0", "单一来源", "人形"]))

CASES.append(("机器人：用户情感识别（HRI；多路融合/方向相反不选边/单帧不触发/基线相对/用途白名单/隐私聚合/安全优先）", "robot",
              ["python3", "affect.py"],
              ["PASS 12/12", "不可判", "inference", "矛盾", "安全优先"]))

CASES.append(("机器人：情感推断接进人形交互（无信号不猜/紧张放慢/障碍优先/只存聚合/用户隔离）", "tests",
              ["python3", "affect_wire.py"],
              ["PASS 7/7", "不可判", "SLOW", "STOP"]))

CASES.append(("工程：项目体积守卫（浏览器 profile 在项目外/无 .browser_profile/无大文件残留/用完裁剪指标）", "tests",
              ["python3", "no_bloat.py"],
              ["PASS 5/5", "项目外", "无 .browser_profile", "Cookies 保留"]))

CASES.append(("自主：自我状态时间线（身体/能力/缺口/承诺/资源；衰减；降级；重启恢复）", "think",
              ["python3", "selfhood.py"],
              ["PASS 11/11", "重启恢复", "低电", "承诺"]))

CASES.append(("自主：内生目标（优先级锁定/预算/护栏过滤/无事不硬造/探索默认关）", "think",
              ["python3", "drive.py"],
              ["PASS 10/10", "优先级", "idle", "探索默认关", "念头"]))

CASES.append(("自主：前向模型（Laplace 成功率/步数均值/误差/重大误判/低电更保守/校准）", "think",
              ["python3", "forward.py"],
              ["PASS 8/8", "冷启动", "major", "校准"]))

CASES.append(("自主：叙事记忆（以我为主语/关键词回忆/没有就明说/理由链/学习点）", "think",
              ["python3", "narrative.py"],
              ["PASS 8/8", "回忆", "无关查询", "理由链"]))

CASES.append(("自主：护栏宪法（人类否决/急停不可绕/不可自改/不可欺骗/隐私/审计）", "think",
              ["python3", "constitution.py"],
              ["PASS 20/20", "拒绝", "C1", "审计", "A0", "自生"]))

CASES.append(("自主：闭环（低电自主充电/越权被拦/预算不足 idle/叙事+前向+落盘）", "think",
              ["python3", "autonomy.py"],
              ["PASS 8/8", "自主目标", "CONSTITUTION", "落盘"]))

CASES.append(("自主：A0 输出闸（伤害意图拒答/安全语境放行/事故记录/只拦不清账）", "tests",
              ["python3", "a0_output.py"],
              ["PASS 5/5", "触犯最高准则", "原样放行", "账本保留"])) 

CASES.append(("语音：TTS 输出层（A0 先过闸/队列/打断/语速映射/不阻塞/超长截断/看门狗）", "robot",
              ["python3", "speech.py"],
              ["PASS 15/15", "A0", "打断", "缓存复用"]))

CASES.append(("语音：说话接进人形（紧张放慢/A0不发声/可打断/后端可换）", "tests",
              ["python3", "speech_wire.py"],
              ["PASS 6/6", "语速 150", "A0", "打断"]))

CASES.append(("语音：全链路往返（TTS 合成→ASR 识别/空音频不幻觉/wav 字节上传）", "tests",
              ["python3", "voice_roundtrip.py"],
              ["PASS 7/7", "合成→识别", "空音频", "wav 字节"]))

CASES.append(("工程：板端自检（依赖/模型/声卡/资源/TTS 合成可加载）", "tools",
              ["python3", "board_check.py"],
              ["READY", "ASR 模型", "音频输出", "TTS 合成"]))

CASES.append(("感知：场景识别（Places365 int8 365类；置信度/不确定如实说；模型缺则跳过）", "logic",
              ["python3", "scene.py"],
              ["PASS 5/5", "365 类", "置信"]))

CASES.append(("感知：五官表情（106 点几何；嘴角/张嘴/睁眼/皱眉；单帧只描述，可转 affect 信号）", "logic",
              ["python3", "face_expr.py"],
              ["PASS 6/6", "106 点", "affect"]))

CASES.append(("空间：坐标树（链式变换/反向/旋转/不连通/高度）", "robot",
              ["python3", "tf.py"], ["PASS 9/9", "链式", "旋转"]))

CASES.append(("空间：深度→点云（针孔反投影/仿真深度/框内深度/空点云）", "robot",
              ["python3", "depth.py"], ["PASS 8/8", "反投影" if False else "点云", "框中心深度"]))

CASES.append(("空间：2D 占据栅格（射线/Bresenham/圆房间/超量程不画/ASCII）", "robot",
              ["python3", "slam.py"], ["PASS 8/8", "圆房间", "超量程"]))

CASES.append(("空间：栅格路径规划（A*/绕障/封死/同点/不穿墙/未知格）", "robot",
              ["python3", "nav.py"], ["PASS 9/9", "绕墙", "不穿墙"]))

CASES.append(("空间：3D 场景图（框+深度→世界坐标/左右前后/近距/描述）", "robot",
              ["python3", "scene3d.py"], ["PASS 8/8", "左右关系", "描述"]))

CASES.append(("空间：ROS2 接线（话题表/无 rclpy 明确报错，不假装能用）", "robot",
              ["python3", "ros2_bridge.py"], ["PASS 4/4", "话题", "rclpy"]))

CASES.append(("空间：门面（扫描建图/检测入库/where/summary/规划/最近物体）", "robot",
              ["python3", "spatial.py"], ["PASS 6/6", "扫描", "路径"]))

CASES.append(("常识：大包（~10MB/4.8万条，六类+数学事实；包内无矛盾；幂等；紧凑字段；可修订）", "tests",
              ["python3", "seed_big.py"],
              ["PASS 9/9", "10.1", "幂等", "refute"]))

CASES.append(("语音：耳朵（模型预加载/合成→识别往返/空音频/首次尾静音裁剪）", "robot",
              ["python3", "ear.py"],
              ["PASS 9/9", "预加载", "静音裁剪", "断句延迟"]))

CASES.append(("桌面：机器人状态机（待机/走动/挥手/坐下/鞠躬/跳舞/边界掉头/非法回 idle）", "desktop",
              ["python3", "robot_state.py"],
              ["PASS 20/20", "走动", "动作词", "唤醒词"]))

CASES.append(("推理：类比元公理（属性向量检索/关键冲突拒绝/物理与安全校验/HIC折扣/假设不落盘）", "logic",
              ["python3", "analogy.py"],
              ["PASS 10/10", "假设", "物理校验", "persist=False"]))

CASES.append(("对话：行为层（寒暄/道谢/告别/夸奖/自我是谁·在干嘛·会什么·有感情吗/泛闲聊；知识问题放行）", "logic",
              ["python3", "dialog.py"],
              ["PASS 80/80", "self_doing", "self_online", "called"]))

CASES.append(("推理：类比接入回答（材质+形态从问句抽取/已知库迁移/假设标记/推不出放行联网）", "logic",
              ["python3", "analogy_bridge.py"],
              ["PASS 8/8", "可盛液体", "可微波", "None"]))

CASES.append(("桌面：自听回声守卫（原样/ASR 误识都判回声；用户真问题放行）", "desktop",
              ["python3", "echo_guard.py"],
              ["PASS 8/8", "重合 0.87", "你在干什么", "False"]))

CASES.append(("情绪：持续心情（跨任务叠加/按小时衰减/13 小时归零/落盘/只影响语气）", "logic",
              ["python3", "mood.py"],
              ["PASS 8/8", "满意", "谨慎", "不影响执行"]))

CASES.append(("身体：内感受（低电/过热/磨损/错误率→感受增量；无传感器不编）", "think",
              ["python3", "interoception.py"],
              ["PASS 8/8", "电量低", "降温", "不编电量"]))

CASES.append(("自我：个体/思考=推理/功能性情绪（身份持久、8 本账本、边界不冒充人类意识）", "logic",
              ["python3", "self_identity.py"],
              ["PASS 10/10", "个体", "推理", "不冒充人类意识"]))

CASES.append(("关系：认识主人（读 user.json 称呼/身份问法/非身份放行/承认只认配置不认人脸）", "logic",
              ["python3", "owner.py"],
              ["PASS 8/8", "妈妈", "的主人", "不是人脸/声纹识别"]))

CASES.append(("语音：识别后同音/近音纠错（唤名归一/领域词/防误伤/上下文）", "robot",
              ["python3", "asr_fix.py"],
              ["PASS 23/23", "唤名归一", "防误伤"]))

CASES.append(("纯符号知识库：三元组+规则（查询/出处/别名归一/缺口）", "logic",
              ["python3", "kb.py"],
              ["PASS 7/7", "出处", "别名归一"]))

CASES.append(("人类式创造：结构类比/概念混合/自评（跨类关系族，不是表面相似）", "logic",
              ["python3", "blend.py"],
              ["PASS 6/6", "结构", "混合"]))

CASES.append(("推理现造：本体+公理+语法（谜语/笑话/类比/假设，换题材不补表）", "logic",
              ["python3", "creative.py"],
              ["PASS 6/6", "现推", "类比"]))

CASES.append(("元认知成长：缺口/投诉/重复→成长目标→复盘（失败保留）", "logic",
              ["python3", "growth.py"],
              ["PASS 5/5", "缺口", "复盘"]))

CASES.append(("目标生成：组合发明新目标（驱动×情境×对象/新颖度/反馈调权/可行性）", "logic",
              ["python3", "goalgen.py"],
              ["PASS 5/5", "组合发明", "新颖度"]))

CASES.append(("陪伴议程：主动起话头/自己找事做（时段问候/活动轮换/任务跟进/不插嘴）", "logic",
              ["python3", "companion.py"],
              ["PASS 8/8", "问候", "轮换", "起话头"]))

CASES.append(("主动驱动：按时长/时间/任务/沉默自己发起（冷却/安静时段/可关闭）", "logic",
              ["python3", "initiative.py"],
              ["PASS 6/6", "冷却", "安静时段"]))

CASES.append(("委派理解：角色+动作类别+对象（不靠名词清单）", "logic",
              ["python3", "delegate.py"],
              ["PASS 6/6", "动手", "没有眼睛"]))

CASES.append(("任务自主：目标→计划→到点执行（提醒/周期/计划/盯人/可取消）", "logic",
              ["python3", "autonomy.py"],
              ["PASS 14/14", "到点", "没有眼睛"]))

CASES.append(("目的推理：为什么问 / 我要怎么做（质疑/测试/解释/决定/情绪/指令）", "logic",
              ["python3", "purpose.py"],
              ["PASS 10/10", "质疑", "行动策略"]))

CASES.append(("表达层：同义换说法 + 反重复（内容不变/相邻不相似/短应答轮换）", "logic",
              ["python3", "paraphrase.py"],
              ["PASS 6/6", "说法不同", "反重复"]))

CASES.append(("元认知：控制环（盘点覆盖/结构类比假设/自检/事实不乱推）", "logic",
              ["python3", "metacog_loop.py"],
              ["PASS 13/13", "结构类比", "自检", "表达决策", "判断链"]))

CASES.append(("情境行动：安全→能力→权限→行动（未见场景也走同一链）", "logic",
              ["python3", "situations.py"],
              ["PASS 7/7", "没有扫地", "同一套推"]))

CASES.append(("机制原语：光/热/水/密度/气压/声（原理组合覆盖邻域现象）", "logic",
              ["python3", "phys_reason.py"],
              ["PASS 11/11", "原理", "影", "冰"]))

CASES.append(("公理推演：有限常识→无限问法（落类/前向推演/诚实闸）", "logic",
              ["python3", "generalize.py"],
              ["PASS 25/25", "落类", "诚实", "组合性", "符号表"]))

CASES.append(("会话记忆：澄清执行（落账/意图短选择/接回上句/一次性消费）", "logic",
              ["python3", "dialog_memory.py"],
              ["PASS 14/14", "澄清执行", "会话账", "孤儿"]))

CASES.append(("人域兜底：聊天引擎（判域不判句/复述澄清/倾诉承接/不漏联网）", "logic",
              ["python3", "chat_engine.py"],
              ["PASS 10/10", "澄清", "倾诉"]))

CASES.append(("需求推理：人味层（点破需要/情境具体/留口子/不乱套）", "logic",
              ["python3", "needs.py"],
              ["PASS 8/8", "点破需要", "不编"]))

CASES.append(("说话风格：渲染层（语池变化/心情上色/PT口径硬保证/类型隔离）", "logic",
              ["python3", "voice_style.py"],
              ["PASS 6/6", "语池", "渲染"]))

CASES.append(("心智推理：换位思考公理 PT（他心假设排序/换位反转/不读心可纠正）", "logic",
              ["python3", "tom.py"],
              ["PASS 15/15", "推演", "换位", "不读心"]))

CASES.append(("自我模型：全局兜底（自我识别/拆世界请求壳/方面检索/假设规则/不装懂）", "logic",
              ["python3", "self_model.py"],
              ["PASS 47/47", "拆壳", "举一反三", "用户照护"]))

CASES.append(("菜谱：具体做法（菜名识别/用料+步骤解析/广告剔除/取不到不拿框架冒充）", "logic",
              ["python3", "recipe.py"],
              ["PASS 10/10", "五花肉", "用料", "通用框架"]))

CASES.append(("实时：天气（城市抽取/真数据/缺城市先问/失败不编旧数/10 分钟缓存）", "logic",
              ["python3", "live.py"],
              ["PASS 15/15", "成都", "哪个城市", "不拿旧数"]))

CASES.append(("情感：人际建议（哄/安慰/道歉/生气/焦虑；本地常识+常识库条目；非情感放行）", "logic",
              ["python3", "advice.py"],
              ["PASS 9/9", "低落", "不满", "不是事实判断"]))

if __name__ == "__main__":
    print("=" * 84)
    print(f"回归测试：{len(CASES)} 项")
    print("=" * 84)
    results = []
    for name, cwd, cmd, needles in CASES:
        n, ok, dt, msg = run_case(name, cwd, cmd, needles)
        results.append((n, ok, dt, msg))
        print(f"  {'PASS' if ok else 'FAIL'}  {dt:5.1f}s  {n}"
              + (f"   <- {msg}" if msg else ""))

    ok_n = sum(1 for _, ok, _, _ in results if ok)
    print("\n" + "=" * 84)
    print(f"通过 {ok_n}/{len(results)}   总耗时 {sum(d for _, _, d, _ in results):.1f}s")
    if ok_n != len(results):
        print("\n失败项：")
        for n, ok, _, msg in results:
            if not ok:
                print(f"  - {n}: {msg}")
    sys.exit(0 if ok_n == len(results) else 1)
