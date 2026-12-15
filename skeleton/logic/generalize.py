# -*- coding: utf-8 -*-
"""generalize.py —— 有限常识 → 无限问法（结构化推演层）。

标准（用户定的）：智能不是背句子，是用有限的常识公理推出没见过的知识。

做法（纯符号，不用训练、不联网）：
  ① 落类：把问题里的名词按形态/线索落到「类」上（device/human/food/natural…），
     所以没见过的词也能推（「无人机」→device、「小飞虫」→animal）。
  ② 公理：类 → 典型属性（需要能源、会磨损、注意力有限…）；
     属性 → 后果（能量耗尽→停机；进水→短路→损坏；缺觉→注意力降→出错）。
  ③ 前向推演：从问题给出的条件出发，反复套公理到不动点（有深度上限）。
  ④ 按问法取结论：会不会/为什么/如果…会怎样/该不该/是什么/哪个更。
  ⑤ 诚实：推不出就返回 None（交给联网）；推得出但依赖假设，明说假设；
     不把公理当事实断言——「按常识推」四个字必须出现。

符号实现：属性集合 + 规则表 + 不动点迭代；置信度用 Fraction（链条越长越低）。
"""
import re
from fractions import Fraction

# ---------------------------------------------------------------- ① 落类
# 顺序有意义：先具体（vehicle）后一般（artifact），先活的（human/animal）后物。
_CLASS_CUES = (
    ("vehicle", r"车|船|飞机|火箭|自行车|地铁|列车|摩托|舰|艇"),
    ("device", r"机|器|设备|电脑|手机|手表|台灯|空调|冰箱|电视|电池|充电|屏幕|芯片|"
               r"无人机|服务器|摄像头|音箱|打印机|屏"),
    ("artifact", r"软件|程序|系统|应用|网站|建筑|桥|工具|家具|桌|椅|门|窗|管道|"
                 r"房子|衣服|书|笔|锅|刀|楼|大厦|墙|坝|桥"),
    ("info", r"消息|数据|信息|知识|话|报告|答案|文档|文件|照片|视频|谣言"),
    ("human", r"人|他|她|你|我|朋友|老板|同事|家人|爸|妈|孩子|老师|学生|医生|"
              r"司机|用户|客户|员工|领导|邻居|对象|伴侣"),
    ("animal", r"狗|猫|鸟|鱼|虫|动物|宠物|马|牛|羊|鸡|鸭"),
    ("plant", r"树|草|花|植物|庄稼|苗|庄稼|庄稼地"),
    ("food", r"饭|菜|肉|汤|面包|水果|茶|咖啡|牛奶|零食|馒头|鸡蛋|米饭"),
    ("natural", r"雨|雪|风|雷|太阳|月亮|海|河|山|地震|台风|天气|云|雾|冰|"
                r"潮水|洪水|火山"),
    ("resource", r"钱|工资|时间|电|油|粮|资源|预算|积蓄|存款|精力|价格|贵|便宜|值钱|成本"),
    ("emotion", r"生气|难过|开心|焦虑|害怕|孤独|嫉妒|委屈|压力|情绪|紧张"),
    ("social", r"关系|婚姻|恋爱|家庭|团队|公司|组织|集体|群|友情|信任"),
    ("place", r"城市|学校|家|医院|车站|房间|办公室|商场|公园|厨房|教室"),
    ("behavior", r"学习|练习|工作|加班|熬夜|运动|跑步|吃|睡|喝|抽烟|喝酒|"
                 r"吵架|说谎|拖延|刷手机|辞职|创业|投资|省钱|减肥|缺觉|练|跑"),
)


def _class_of(text):
    """按形态/线索落类；落不到返回 None（宁可不推，也不乱套）。"""
    t = str(text or "")
    for name, pat in _CLASS_CUES:
        if re.search(pat, t):
            return name
    return None


# ---------------------------------------------------------------- ①b 类继承
# 有限本体（像 0-9 这几个符号）：子类自动继承父类的属性与规则，
# 所以规则只需写在高层类上，任意新词落类后都能套用。
_ISA = {
    "entity": (),
    "physical": ("entity",),
    "artifact": ("physical",),
    "device": ("artifact",),
    "vehicle": ("device",),
    "organism": ("entity",),
    "plant": ("organism",),
    "animal": ("organism",),
    "human": ("animal",),
    "food": ("physical",),
    "natural": ("process",),
    "resource": ("entity",),
    "info": ("entity",),
    "emotion": ("entity",),
    "social": ("entity",),
    "place": ("entity",),
    "process": ("entity",),
    "behavior": ("process",),
}


def _isa(cls, parent):
    """子类是否属于 parent（含自身）。"""
    seen = set()
    stack = [cls]
    while stack:
        c = stack.pop()
        if c == parent:
            return True
        if c in seen:
            continue
        seen.add(c)
        stack.extend(_ISA.get(c, ()))
    return False


def _inherited_base(cls):
    """属性沿继承链合并（父类属性子类都有）。"""
    out = []
    seen = set()
    stack = [cls]
    while stack:
        c = stack.pop()
        if c in seen:
            continue
        seen.add(c)
        out.extend(_BASE.get(c, ()))
        stack.extend(_ISA.get(c, ()))
    return out


# ---------------------------------------------------------------- ② 公理
# 类 → 典型属性
_BASE = {
    "device": ("needs_energy", "wearable", "breakable"),
    "vehicle": ("needs_energy", "wearable", "breakable", "weather_sensitive"),
    "artifact": ("made_by_human", "has_function", "wearable", "breakable"),
    "human": ("needs_food", "needs_sleep", "attention_limited", "emotional",
              "social_need", "fallible"),
    "animal": ("needs_food", "needs_water", "instinct", "fallible"),
    "plant": ("needs_water", "needs_light", "needs_nutrient"),
    "food": ("perishable", "needs_storage"),
    "natural": ("physical_law", "cyclic", "predictable_roughly"),
    "resource": ("finite", "needed", "substitutable"),
    "info": ("copyable", "carrier_needed", "distortable"),
    "emotion": ("decays", "affects_decision", "expressible"),
    "social": ("reciprocal", "trust_builds", "conflict_needs_talk"),
    "place": ("bounded", "has_rules", "has_cost"),
    "behavior": ("costs_time", "costs_energy", "context_dependent", "repeatable"),
}

# 条件线索 → 属性（从问题字面读到的事实）
_COND_CUES = (
    ("no_energy", r"没电|缺电|电量低|耗尽|没油|没充电|断电"),
    ("water_contact", r"进水|泡水|淋雨|掉水里|受潮|湿了"),
    ("overheat", r"过热|发烫|发热|变热|高温|暴晒|过热保护"),
    ("used", r"用久|一直用|经常用|使用中|天天用|旧了|太旧"),
    ("old", r"旧|老化|不耐用"),
    ("no_sleep", r"熬夜|缺觉|睡不够|不睡|通宵|睡眠不足|缺觉"),
    ("overwork", r"加班|连轴转|超负荷|一直忙"),
    ("no_food", r"没吃饭|没吃东西|饿着|挨饿|饿了|饿死|断食"),
    ("public_criticism", r"被骂|被批评|当众|挨批|被说|被嘲讽|被指责"),
    ("repeated", r"反复|一直练|每天练|重复|坚持|练"),
    ("excessive", r"过量|太多|过度|狂|超量"),
    ("scarce", r"稀缺|不够|缺|没有钱|抢手|供应不上|稀少"),
    ("retold", r"转述|传话|一传十|二手消息|听别人说"),
    ("no_water", r"没浇水|不浇水|浇水|缺水|干旱|断水"),
    ("warm_stored", r"放外面|常温放|没放冰箱|放久|搁了一夜"),
    ("fast", r"开快|开得快|速度快|飙车|超速|高速|太快|跑得快|开得猛"),
    ("water_heated", r"太阳晒|受热|加热|水温升|晒热"),
    ("vapor_cold", r"遇冷|变冷|冷却|上升.*冷|凝结"),
    ("obstacle", r"有障碍|卡住|遇到阻碍|走不通|被拦"),
    ("collapse", r"塌|倒掉|垮"),
)

# 属性/条件 → 后果（规则表，前向推演的核心）
_RULES = (
    # 器件/载具
    (("device", "needs_energy"), ("device", "stops_without_energy")),
    (("device", "water_contact"), ("device", "short_circuit")),
    (("device", "short_circuit"), ("device", "damaged")),
    (("device", "overheat"), ("device", "slow_or_damaged")),
    (("device", "used"), ("device", "worn")),
    (("vehicle", "fast"), ("vehicle", "energy_up")),
    (("vehicle", "fast"), ("vehicle", "risk_up")),
    (("vehicle", "weather_sensitive"), ("vehicle", "weather_effect")),
    # 人造物
    (("artifact", "used"), ("artifact", "worn")),
    (("artifact", "worn"), ("artifact", "lifespan_down")),
    # 人
    (("human", "no_sleep"), ("human", "attention_down")),
    (("human", "attention_down"), ("human", "errors_up")),
    (("human", "no_sleep"), ("human", "health_down")),
    (("human", "no_food"), ("human", "energy_down")),
    (("human", "energy_down"), ("human", "attention_down")),
    (("human", "public_criticism"), ("human", "face_loss")),
    (("human", "face_loss"), ("human", "defensive")),
    (("human", "repeated"), ("human", "skill_up")),
    (("human", "excessive"), ("human", "harm")),
    (("human", "obstacle"), ("human", "needs_plan")),
    (("behavior", "no_sleep"), ("behavior", "attention_down")),
    (("behavior", "attention_down"), ("behavior", "errors_up")),
    (("behavior", "no_sleep"), ("behavior", "health_down")),
    (("behavior", "no_sleep"), ("behavior", "energy_down")),
    (("behavior", "excessive"), ("behavior", "harm")),
    (("behavior", "obstacle"), ("behavior", "needs_plan")),
    (("behavior", "repeated"), ("behavior", "skill_up")),
    (("behavior", "overwork"), ("behavior", "attention_down")),
    (("behavior", "overwork"), ("behavior", "energy_down")),
    (("human", "overwork"), ("human", "attention_down")),
    (("human", "overwork"), ("human", "health_down")),
    (("human", "fallible"), ("human", "forgets")),
    # —— 组合规则（有限规则 × 任意实体）——
    (("organism", "attention_down"), ("organism", "memory_down")),
    (("human", "attention_down"), ("human", "memory_down")),
    (("behavior", "attention_down"), ("behavior", "memory_down")),
    (("physical", "worn"), ("physical", "lifespan_down")),
    (("physical", "old"), ("physical", "worn")),
    (("human", "fast"), ("human", "risk_up")),
    (("behavior", "fast"), ("behavior", "risk_up")),
    (("*", "excessive"), ("*", "harm")),
    (("*", "obstacle"), ("*", "needs_plan")),
    (("artifact", "collapse"), ("artifact", "collapsed")),
    # 动物/植物/食物
    (("animal", "no_food"), ("animal", "weak")),
    (("plant", "no_water"), ("plant", "wither")),
    (("food", "warm_stored"), ("food", "spoiled")),
    # 资源/信息/自然
    (("resource", "scarce"), ("resource", "value_up")),
    (("info", "retold"), ("info", "distorted")),
    (("natural", "water_heated"), ("natural", "evaporates")),
    (("natural", "vapor_cold"), ("natural", "condenses")),
    (("natural", "condenses"), ("natural", "rain")),
    (("natural", "physical_law"), ("natural", "follows_cycle")),
)

# 后果 → 问题字面线索（问「为什么」但没给条件时，必须对得上才答，避免套错因）
_TRIGGER = {
    "forgets": r"忘|记不住|记性",
    "stops_without_energy": r"没电|断电|停机|关机|耗尽|没油|飞不动|跑不动|用不了|没法用",
    "short_circuit": r"短路|进水|泡水|受潮",
    "damaged": r"坏|损坏|故障|报废",
    "collapsed": r"塌|倒|垮|结实|承重",
    "worn": r"磨损|用久|老化|寿命|变旧|不耐用",
    "lifespan_down": r"寿命|耐用|不耐用|老化",
    "risk_up": r"出事|危险|风险|摔|受伤|事故",
    "lifespan_down": r"寿命|用久|老化",
    "attention_down": r"注意力|分心|专注|走神",
    "memory_down": r"记性|记不住|忘|变笨|脑子",
    "errors_up": r"出错|失误|犯错|算错",
    "health_down": r"健康|身体|生病|伤身",
    "energy_down": r"没劲|乏力|精力|累",
    "face_loss": r"面子|当众|下不来台|难堪",
    "defensive": r"反驳|防御|顶嘴|解释",
    "skill_up": r"熟练|越练|进步|学会",
    "harm": r"伤|损伤|伤身|过度",
    "needs_plan": r"卡住|怎么办|下一步|计划",
    "weak": r"虚|没力|病|饿",
    "wither": r"枯|蔫|死|缺水",
    "spoiled": r"变质|馊|坏|拉肚子",
    "value_up": r"贵|值钱|涨|稀缺",
    "distorted": r"变味|失真|传话|谣言|走样",
    "evaporates": r"蒸发|水汽|晒",
    "condensed": r"凝|水滴|云",
    "rain": r"雨|下",
    "follows_cycle": r"周期|规律|季节",
}

# 后果 → 人话（按问题类型挑最相关的一条）
_SAY = {
    "stops_without_energy": "能量一断就停，不是靠意志撑",
    "short_circuit": "水会导电，先短路",
    "damaged": "里面的线路跟着坏，通常不是擦干就好",
    "slow_or_damaged": "要么降速保护自己，要么直接伤到元件",
    "worn": "会一点点磨掉，用一次少一点",
    "lifespan_down": "寿命跟着往下掉，不是永久的",
    "energy_up": "能耗跟着涨，跑得越快越费",
    "risk_up": "出事的余量变小，风险跟着涨",
    "weather_effect": "天气会直接影响它，不是想走就能走",
    "attention_down": "注意力会掉，细节开始漏",
    "errors_up": "错会变多，而且是那种自己没察觉的错",
    "health_down": "身体账本跟着亏，短期看不出、长期要还",
    "energy_down": "人会先没劲，再谈专心",
    "face_loss": "当众被说，人会先护面子",
    "defensive": "所以第一反应常常是解释、反驳，而不是马上认",
    "skill_up": "重复会把它练成熟练，前提是有反馈、不是瞎重复",
    "harm": "过了量就从收益翻成损伤，量是关键",
    "needs_plan": "光着急没用，得先把障碍拆成下一步",
    "weak": "会先虚下来，接着才是病",
    "wither": "先蔫、再枯，缺水是直接原因",
    "spoiled": "细菌先赢，味道和肠胃跟着出问题",
    "value_up": "越缺越值钱，价格和争夺一起上来",
    "distorted": "每转一手都会掉细节，最后剩下的常是情绪不是事实",
    "evaporates": "水先变成水汽上去",
    "condenses": "高空一冷，水汽重新凝成小水滴",
    "rain": "水滴聚够了就落下来，这就是雨的来路",
    "follows_cycle": "它按自己的周期走，人能预测个大概，改不了",
    "forgets": "记忆会漏，尤其是没重复、没情绪、没复查的细节",
    "memory_down": "记性跟着变差，刚放下的细节最先丢",
    "collapsed": "结构撑不住会先变形、再塌，材料和负载决定它在哪一步塌",
}

# ---------------------------------------------------------------- ③ 推演
_MAX_DEPTH = 6


def _conditions(t, qt=None):
    out = []
    for name, pat in _COND_CUES:
        if re.search(pat, t):
            out.append(name)
    # 隐式机制（常识默认前提）：只有问「为什么有雨/雪/云」才默认水循环前提；
    # 「明天会不会下雨/要不要带伞」不能拿水循环冒充答案。
    if not out and qt == "why" and re.search(r"雨|雪|云", t):
        out = ["water_heated", "vapor_cold"]
    return out


def _closure(cls, seed):
    """前向推演到不动点：返回 (属性集, 深度, 新增顺序)。"""
    facts = set(_inherited_base(cls)) | set(seed)
    order = list(seed)
    frontier = set(facts)
    depth = 0
    while frontier and depth < _MAX_DEPTH:
        depth += 1
        new = set()
        for req_cls, req_prop in _RULES_PAIRS:
            if req_prop not in frontier:
                continue
            # 通配 "*" 适用任何类；否则按类继承判断（子类套父类规则）
            if req_cls != "*" and not _isa(cls, req_cls):
                continue
            for _c_cls, c_prop in _RULES_MAP.get((req_cls, req_prop), ()):
                if c_prop not in facts:
                    new.add(c_prop)
                    order.append(c_prop)
        if not new:
            break
        facts |= new
        frontier = new
    return facts, depth, order


def _derive(cls, conds):
    """有条件 → 只取由条件新推出来的后果；
    没条件（问「为什么X会…」）→ 取从类别特质推出的结论。"""
    facts, depth, order = _closure(cls, conds)
    if conds:
        base_facts, _, _ = _closure(cls, ())
        causal = [p for p in order if p not in base_facts]
    else:
        base_traits = set(_inherited_base(cls))
        causal = [p for p in order if p not in base_traits]
    causal = list(dict.fromkeys(causal))     # 去重保序
    return facts, depth, causal


def _build_rule_index():
    idx = {}
    for (lcls, lprop), (rcls, rprop) in _RULES:
        idx.setdefault((lcls, lprop), []).append((rcls, rprop))
    return idx


_RULES_MAP = _build_rule_index()
_RULES_PAIRS = [(c, p) for (c, p) in _RULES_MAP]


# ---------------------------------------------------------------- ④ 问法
_QTYPE = (
    ("possibility", r"会不会|能不能|可不可以|可以吗|能吗|会吗|是否|会不会被"),
    ("why", r"为什么|怎么会|凭什么|原因|怎么来的|为啥"),
    ("whatif", r"如果|假如|要是|万一|会怎么样|会怎样|会如何|会出什么事"),
    ("should", r"该不该|要不要|应不应|值得吗|值不值得|是不是该|该不该去|该不该买"),
    ("compare", r"哪个更|哪个好|有什么区别|有什么不同|差别|比.*更"),
    ("definition", r"是什么|属于|算什么|算不算"),
)


def _topic(t):
    x = re.sub(r"^(我|你|他|她|我们|咱)?(是不是该|是不是|要不要|该不该|应不应|"
               r"值不值得|现在|今天|马上|到底|究竟|该)+", "", t)
    x = re.sub(r"[？?。！!，,]+$", "", x)
    return x.strip() or t


def _qtype(t):
    for name, pat in _QTYPE:
        if re.search(pat, t):
            return name
    return None


# 问法 → 优先展示的后果键
_PICK = {
    "possibility": ("stops_without_energy", "short_circuit", "damaged", "collapsed",
                    "worn", "lifespan_down", "risk_up", "errors_up", "harm",
                    "spoiled", "wither", "weak", "memory_down", "skill_up",
                    "value_up"),
    "why": ("stops_without_energy", "short_circuit", "damaged", "collapsed",
            "energy_up", "risk_up", "attention_down", "energy_down",
            "face_loss", "defensive", "worn", "spoiled", "distorted",
            "condensed", "rain", "value_up", "forgets"),
    "whatif": ("stops_without_energy", "short_circuit", "damaged", "attention_down",
               "errors_up", "health_down", "memory_down", "harm", "spoiled",
               "wither", "weak", "risk_up", "lifespan_down", "distorted",
               "face_loss", "defensive", "skill_up"),
    "should": ("risk_up", "harm", "health_down", "needs_plan", "value_up",
               "worn", "energy_up"),
    "compare": ("stops_without_energy", "worn", "attention_down", "errors_up",
                "risk_up", "value_up"),
    "definition": ("worn", "stops_without_energy", "attention_down",
                   "needs_food", "needs_water", "perishable", "finite"),
}

_CLASS_ZH = {
    "device": "器材类", "vehicle": "载具类", "artifact": "人造物",
    "human": "人", "animal": "动物", "plant": "植物", "food": "食物",
    "natural": "自然现象", "resource": "资源", "info": "信息",
    "emotion": "情绪", "social": "关系", "place": "场所", "behavior": "行为",
}

_INTRO = {
    "possibility": "按常识推，",
    "why": "按常识往回推：",
    "whatif": "按常识把后果排一遍：",
    "should": "该不该我不替你拍板，按常识只能给条件：",
    "compare": "按常识把两类放一起看：",
    "definition": "按常识归一下类：",
}


def _clauses(props, qtype, derived=None):
    keys = _PICK.get(qtype) or _PICK["possibility"]
    out = []

    def take(k):
        if k in props and k in _SAY and _SAY[k] not in out:
            out.append(_SAY[k])

    for k in (derived or ()):      # 本轮由条件/特质真推出来的
        take(k)
    if not out:                    # 一条都没推出来时才退到该问法的典型属性
        for k in keys:
            take(k)
    return out[:3]


def answer(text):
    """推得出返回 dict（answer/chain/conf/kind），推不出返回 None（交给联网）。

    诚实纪律：结论是「按常识推」的方向，不是事实断言；依赖的假设全部写进 chain。
    """
    t = str(text or "").strip()
    if not t:
        return None
    cls = _class_of(t)
    qt = _qtype(t)
    if not qt:
        return None
    if qt == "should":
        # 决策框架不依赖类别：代价 → 收益 → 硬约束 → 再动；
        # 落得了类时，把该类特有的风险作为补充（不替代框架）。
        topic = _topic(t)
        extra = ""
        if cls:
            _c = _conditions(t, qt)
            _p, _d, _causal = _derive(cls, _c)
            _ex = _clauses(_p, "should", derived=())
            if _ex:
                extra = "另外按这类东西的常识：" + "；".join(_ex[:2]) + "。"
        ans = (f"「{topic}」这种要不要的问题，我不替你做决定，按常识只给条件："
               "先算代价（时间、精力、退路、最坏情况）；"
               "再看收益是不是真的大于代价；"
               "最后看硬约束——规则、合同、身体、家里人的底线。"
               "三样都过得去才动；过不去就先别动，先攒条件再谈。" + extra)
        return {"answer": ans, "chain": f"类={cls or '未归类'};框架=代价→收益→硬约束",
                "conf": Fraction(3, 5), "kind": "公理推演",
                "class": cls, "qtype": qt, "conds": []}
    if not cls:
        return None
    # 天气类「会不会/是否」是实时预报问题，不走公理推演（交实时层/联网）
    if cls == "natural" and qt in ("possibility", "should"):
        return None
    conds = _conditions(t, qt)
    props, depth, order = _derive(cls, conds)
    # 推演出新东西了吗？（只有基类属性、没有条件 → 没推演，交给别的层）
    new = [p for p in order if p in _SAY]
    if qt == "why" and not conds:
        # 问因但没给条件：只保留和问题字面对得上的后果
        new = [p for p in new if re.search(_TRIGGER.get(p, r"$^"), t)]
    elif qt == "why":
        # 给了条件：把与问题字面最相关的后果排前面（不被长链淹没）
        new = sorted(new, key=lambda p: 0 if re.search(_TRIGGER.get(p, r"$^"), t) else 1)
    if not new and not conds and qt != "should":
        return None
    clauses = _clauses(props, qt, derived=new)
    if not clauses and qt == "should":
        clauses = ["先算代价（时间/精力/退路），再看收益是不是大于代价",
                   "再看有没有硬约束：规则、合同、身体、家人",
                   "两边都过得去才动；过不去就先别动"]
    if not clauses:
        return None
    head = _INTRO.get(qt, "按常识推，")
    if qt == "definition":
        head = f"按常识归一下类：它属于「{_CLASS_ZH.get(cls, cls)}」，"
    body = "；".join(clauses)
    # 条件→结论的对应感：把用户给的条件先复述一句（在链里，不在口头里）
    chain = (f"类={_CLASS_ZH.get(cls, cls)};条件={conds or '无'};"
             f"推得={new};深度={depth}")
    conf = Fraction(4, 5) if conds else Fraction(3, 5)
    tail = {
        "possibility": "能不能成，看这几条里哪条是真的。",
        "whatif": "这是按公理顺着推的方向，具体到你的情况要补条件。",
        "why": "因果链就这几步，中间断了哪步你可以指出来。",
        "should": "条件对上就走，对不上就先别动。",
        "compare": "差别在公理上，不在名字上。",
        "definition": "类别定了，行为就能推了。",
    }.get(qt, "")
    return {"answer": f"{head}{body}。{tail}".strip(),
            "chain": chain, "conf": conf, "kind": "公理推演",
            "class": cls, "qtype": qt, "conds": conds}


# ---------------------------------------------------------------- 自检
def demonstrate():
    print("== 有限常识→无限问法（判据考前冻结） ==")
    ok = []

    def a(q):
        r = answer(q)
        return (r or {}).get("answer", ""), r

    # ① 未见名词靠形态落类
    ok.append(_class_of("无人机会不会没电") == "device")
    ok.append(_class_of("小飞虫会不会饿死") == "animal")
    ok.append(_class_of("刚买的折叠屏能不能泡水") == "device")
    print("① 落类：未见名词按形态/线索归类（无人机/小飞虫/折叠屏）")

    # ② 同一公理，三种新问法
    s1, r1 = a("无人机会不会没电")
    ok.append("停" in s1 and r1 and r1["class"] == "device")
    print("② 会不会 …", s1[:60])

    s2, r2 = a("为什么手机进水就坏了")
    ok.append("短路" in s2 or "导电" in s2)
    print("③ 为什么 …", s2[:60])

    s3, r3 = a("如果天天熬夜会怎样")
    ok.append("注意力" in s3 or "错" in s3)
    print("④ 如果…会怎样 …", s3[:60])

    # ⑤ 推演链条可审计（内部证据，不进耳朵）
    ok.append("类=" in (r3 or {}).get("chain", "") and "深度=" in (r3 or {}).get("chain", ""))
    print("⑤ 链条可审计：类/条件/推得/深度")

    # ⑥ 该不该：只给条件，不拍板
    s4, _ = a("我该不该辞职")
    ok.append("不替你拍板" in s4 or "条件" in s4)
    print("⑥ 该不该 …", s4[:60])

    # ⑦ 归类问题
    s5, r5 = a("机器人算什么")
    ok.append(r5 is not None and r5.get("qtype") == "definition")
    print("⑦ 算什么 …", s5[:60])

    # ⑧ 诚实：落不了类/推不出 → None（交给联网，不硬编）
    ok.append(answer("成都明天天气怎么样") is None)     # 实时数据，不在公理范围
    ok.append(answer("诗经里第一首诗叫什么") is None)   # 事实条目，不在公理范围
    s7 = answer("我该不该现在辞职")
    ok.append(bool(s7) and "代价" in s7["answer"] and "辞职" in s7["answer"])
    print("⑧b 无类别的该不该 → 决策条件框架（带原话题）")
    print("⑧ 推不出就返回 None：实时/事实条目不硬推")

    # ⑨ 自然现象也由公理推（水受热→蒸发→凝结→降水）
    s6, _ = a("为什么天会下雨")
    ok.append("蒸发" in s6 or "凝" in s6 or "水滴" in s6)
    print("⑨ 自然现象 …", s6[:60])

    # ⑩ 诚实闸 + 未见问法
    ok.append(answer("为什么人会做梦") is None)          # 没条件、后果对不上 → 交联网
    ok.append("虚" in (answer("小飞虫会不会饿死") or {}).get("answer", ""))
    ok.append("能耗" in (answer("地铁为什么开得快就费电") or {}).get("answer", ""))
    ok.append("贵" in (answer("为什么越缺越贵") or {}).get("answer", "")
              or "值钱" in (answer("为什么越缺越贵") or {}).get("answer", ""))
    # ⑪ 组合性：同一套规则 × 任意实体 / 多步链，不靠新增题目条目
    ok.append("记性" in (answer("为什么熬夜会让人记性差") or {}).get("answer", ""))
    ok.append("停" in (answer("为什么电量低无人机会飞不动") or {}).get("answer", ""))
    ok.append("磨掉" in (answer("为什么手机用久了会变慢") or {}).get("answer", ""))
    ok.append("熟练" in (answer("为什么越练越熟") or {}).get("answer", ""))
    ok.append("停" in (answer("汽车没油会怎么样") or {}).get("answer", ""))
    ok.append("虚" in (answer("猫饿了会怎么样") or {}).get("answer", ""))
    ok.append("寿命" in (answer("旧手机电池为什么会不耐用") or {}).get("answer", ""))
    ok.append("风险" in (answer("为什么跑得太快容易出事") or {}).get("answer", ""))
    print("⑪b 符号表+继承：载具/动物/旧物/行为 同一套规则全覆盖")

    print("⑩ 诚实闸 + 未见问法：对不上不硬推；动物/载具/资源都能推")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
