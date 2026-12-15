"""
subject_axioms.py —— 静态基础学科公理库（P0+P1 预置条目，静态只读，不自动演化）。

空间规划：
  13 个独立学科分区，每个预分配 1MB 配额（预留上限，不必填满）；
  初期存放底层公理，后续可补充该学科基础概念/定义/案例/误区，分区内 ≤1MB。
  独立存储，不占 2MB 业务公理池容量，不受业务公理淘汰机制清理。

调用优先级：本静态学科库推演（先） > 联网检索（补充核实）。
  用户要求：有限常识推出无限问法——先用学科公理自己推，推得出就先给推演；
  推不出才联网；联网也没取到证据时，不得用「没查到」覆盖已能推出的结论。

元认知学科识别：自动识别问题所属学科，仅调用对应分区推演；
  无法判定学科归属 → 默认【通用日常常识】分区。

兜底输出末尾强制标注：该结论由基础学科公理推演得出，精确细节建议查阅专业资料。
"""
import json
import os
import re
import importlib.util as _ilu

SUBJECT_CAP = 1_048_576          # 每学科分区 1MB 配额（预留上限）

# 显式载 structure（语种识别：元认知识别用户提问语种，输出翻译到对应语种）
_SPEC = _ilu.spec_from_file_location(
    "_structure_logic",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "structure.py"))
_structure = _ilu.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_structure)


# 多语种输出模板（固定翻译，非神经网络；公理正文固定中文，不翻译入库）
# 仅「框架」与「末尾备注」随提问语种切换；公理原始文本保持中文。
_I18N = {
    "zh": {"framework": "按【{subject}】基础公理推演：",
           "disclaimer": "该结论由基础学科公理推演得出，精确细节建议查阅专业资料。"},
    "en": {"framework": "Based on foundational axioms of {subject}:",
           "disclaimer": "This conclusion is derived from foundational subject axioms; "
                         "for precise details, please consult professional literature."},
    "ja": {"framework": "【{subject}】の基礎公理に基づく推論：",
           "disclaimer": "この結論は基礎学科の公理による推論であり、"
                         "正確な詳細は専門資料をご参照ください。"},
}


def _detect_lang(text):
    """语种识别（复用 structure.detect_lang，未知语种回退 zh）。"""
    try:
        lang = _structure.detect_lang(text or "")
        return lang if lang in _I18N else "zh"
    except Exception:
        return "zh"

# ---------------- P0 学科（7 分区）+ P1 扩展（4 分区） ----------------
AXIOMS = {
    "基础物理学": [
        "能量不会凭空产生或者消失，只会从一种形式转化为另一种形式。",
        "力可以改变物体运动状态或者物体形态。",
        "浮力等于物体排开流体的重量。",
        "热量会自发从高温物体传递到低温物体。",
        "物质存在固态、液态、气态等物态，温度变化可引发物态转换。",
        "同种电荷相互排斥，异种电荷相互吸引。",
        "光沿直线传播，遇到界面会发生反射、折射。",
        "物体有惯性：不受外力时，保持原有运动状态。",
    ],
    "基础化学": [
        "物质由微观粒子构成。",
        "化学反应会生成新物质；物理变化不会生成新物质。",
        "燃烧一般需要可燃物、助燃物、达到燃点。",
        "氧化反应会改变物质成分。",
        "部分物质可溶解在溶剂中，形成混合物。",
        "物质存在酸碱性。",
        "化学反应遵循质量守恒。",
    ],
    "基础生物学": [
        "生物需要能量维持生命活动。",
        "生物通过繁殖产生后代。",
        "后代性状受亲代遗传物质影响。",
        "环境会影响生物生存状态。",
        "细胞是大部分生物的基本结构单元。",
        "生物存在生长、衰老的过程。",
        "生物会对外界刺激做出反应。",
        "动物会通过声音或动作来表达状态、需求或情绪。",
        "睡眠是生物恢复能量、维持正常功能的生理过程。",
        "生物的活动状态受内在需求（饥饿、疲劳、温度）与外界环境共同影响。",
        "细胞分裂时染色体末端的端粒会缩短，分裂次数有上限。",
        "代谢过程会产生氧化损伤，生物体内有修复机制但修复能力有限。",
        "修复跟不上损伤累积时，组织更新变慢、器官功能逐步下降。",
    ],
    "基础医学": [
        "人体由多个系统（循环、呼吸、消化、神经、免疫等）协同工作。",
        "免疫系统负责识别并清除病原体，炎症是免疫反应的一部分。",
        "组织损伤后靠修复机制恢复，修复能力有限且随年龄下降。",
        "慢性损伤会累积，早期常无症状，出现症状时往往已积累一段时间。",
        "预防的成本通常低于治疗：减少暴露、规律作息、及时处理小问题。",
        "症状是身体发出的信号，不等于疾病本身，也不能只压症状。",
    ],
    "基础心理学": [
        "情绪会影响判断：强烈情绪下更容易走极端、忽略长期后果。",
        "记忆是可重构的，每次回忆都可能被当前信息改写。",
        "行为受结果强化：被奖励的行为更可能重复，被忽略的行为会减少。",
        "压力与表现是倒 U 关系：适度压力提升专注，过量压力损伤表现。",
        "人对自己的判断存在系统性偏差（高估自己、低估风险、确认偏误）。",
        "社会评价会影响行为：被当众否定时，人先护面子再讲道理。",
    ],
    "基础数学": [
        "不同进制只是数字的表达符号规则，数值本身不变。",
        "基础四则运算遵循固定运算规则。",
        "几何图形具备固定空间属性。",
        "逻辑命题有真、假两种判定。",
        "集合描述一类具有共同特征的对象。",
        "概率描述事件发生可能性大小。",
    ],
    "计算机基础": [
        "数字电路只有高、低两种稳定电平。",
        "两种电平可以分别映射符号0与1。",
        "进制越多，硬件需要区分的状态越多，电路复杂度越高，稳定性下降。",
        "信息可以编码成序列存储。",
        "指令是控制硬件执行动作的符号。",
        "数据和指令都以编码形式存储在存储介质。",
        # 基础语法概念（面向对象/类/变量/循环等，属计算机学科基础公理覆盖范围）
        "程序是一组按顺序执行的指令序列。",
        "变量是存储数据、可被赋值与读取的命名单元。",
        "数据类型定义变量可存储的值的种类与可执行的操作。",
        "条件分支根据条件真假选择执行不同的代码路径。",
        "循环结构按条件重复执行一段指令，直到条件不再满足为止。",
        "函数/方法是封装一段逻辑、可被重复调用的代码单元。",
        "类是面向对象编程中描述对象属性与行为的模板。",
        "对象是类的实例，具有类定义的属性与方法。",
        "继承让子类复用父类的属性与方法，并可按需扩展或覆写。",
        "封装把数据与操作数据的方法绑定在一起，隐藏内部实现细节。",
    ],
    "基础地理学": [
        "水会蒸发，水汽上升遇冷凝结形成降水。",
        "地球自转产生昼夜交替。",
        "地球公转+地轴倾斜，形成四季。",
        "空气流动形成风。",
        "地势高低会影响气温、水流方向。",
        "岩石会在风化作用下缓慢改变形态。",
    ],
    "通用日常常识": [
        "物体受重力，会向地面下落。",
        "水打湿物体，物体表面含水量上升。",
        "物品持续使用会产生损耗。",
        "两个物体相互摩擦会生热。",
        "声音依靠介质传播，真空无法传声。",
        "封闭空间内气体受热，压力上升。",
        "多数固体受热会膨胀，遇冷收缩。",
        "事物存在因果先后顺序，原因发生在结果之前。",
    ],
    "天文学": [
        "恒星依靠内部持续核聚变释放光与热量。",
        "天体之间存在万有引力，引力约束天体运行轨道。",
        "光在真空中沿直线传播，光速存在上限。",
        "行星自转形成昼夜；行星公转+自转轴倾斜，产生四季。",
        "远离观测者的天体光谱会出现红移现象。",
        "强大引力场可以弯曲光线传播路径。",
    ],
    "基础经济学": [
        "在需求不变时，供给增加，商品价格倾向下降；供给不变，需求增加，价格倾向上涨。",
        "资源具备稀缺性，稀缺是价值来源之一。",
        "自愿交易，交易双方都可以获得收益。",
        "货币作为通用交换媒介，降低物物交换成本。",
        "成本包含直接付出成本与机会成本。",
        "理性决策会对比收益与成本，做出取舍。",
    ],
    "基础社会学": [
        "群体内部会形成共同规范，规范约束个体行为。",
        "信息传播经过多层渠道，容易发生失真。",
        "个体的想法、行为会受到群体、环境影响。",
        "劳动分工，能够提升群体整体产出效率。",
        "矛盾冲突常来自资源争夺、认知差异、目标冲突。",
    ],
    "语言学": [
        "语言是符号系统，符号本身和指代事物没有天然绑定。",
        "句子依靠句法结构，表达实体之间的主谓宾关系。",
        "词义会随场景、时代发生改变。",
        "同一个语义，可以用不同句式、词汇表达。",
        "上下文语境，会改变词汇的真实含义。",
    ],
}

# 各学科的「实例/模板」（典型案例：方法问「怎么写/怎么做」时输出实例而非理论定义）。
# 空间规划规则明示「典型案例」要存；本层与 AXIOMS（理论公理）分列，按问题类型切换输出。
# 每学科实例按语种分列（zh/en），代码关键字本身是英文、语言无关，描述部分随语种切换。
EXAMPLES = {
    "计算机基础": {
        "zh": [
            "类的定义模板：class 类名: 类体内写属性和方法（例：class Dog: def __init__(self, name): self.name = name）。",
            "对象的创建：实例 = 类名(参数)（例：dog = Dog('旺财')，再 dog.name 取属性）。",
            "变量赋值：变量名 = 值（例：x = 10，name = '张三'）。",
            "循环模板：for 变量 in 序列: 循环体（例：for i in range(5): print(i)）。",
            "条件分支模板：if 条件: 分支A else: 分支B（例：if x > 0: print('正') else: print('负')）。",
            "函数定义模板：def 函数名(参数): 函数体（例：def add(a, b): return a + b）。",
        ],
        "en": [
            "Class definition: class ClassName: define attributes and methods inside (e.g., class Dog: def __init__(self, name): self.name = name).",
            "Object creation: instance = ClassName(args) (e.g., dog = Dog('Buddy'), then dog.name to get the attribute).",
            "Variable assignment: variable = value (e.g., x = 10, name = 'Alice').",
            "Loop: for variable in sequence: body (e.g., for i in range(5): print(i)).",
            "Conditional: if condition: branchA else: branchB (e.g., if x > 0: print('positive') else: print('negative')).",
            "Function definition: def name(args): body (e.g., def add(a, b): return a + b).",
        ],
    },
}

# 学科识别关键词（领域语义分类，通用；中文 + 英文，用于元认知识别问题所属学科）
_SUBJECT_KEYWORDS = {
    "基础物理学": ("能量", "浮力", "热量", "电荷", "惯性", "反射", "折射",
                   "物态", "温度", "光学", "电磁", "电学", "重力", "光", "散射", "颜色",
                   "天空", "蓝色", "彩虹", "声", "机械", "机构", "滑块", "曲柄", "连杆",
                   "传动", "运动", "杠杆", "齿轮",
                   "energy", "force", "buoyancy", "heat", "charge", "inertia",
                   "reflection", "refraction", "light", "electricity", "magnetism"),
    "基础化学": ("化学", "燃烧", "氧化", "溶解", "酸碱", "反应物", "元素", "化合物",
                 "chemistry", "combustion", "oxidation", "dissolve", "acid", "element",
                 "compound", "reaction"),
    "基础生物学": ("生物", "细胞", "遗传", "繁殖", "生长", "基因", "进化", "生命", "后代",
                   "动物", "植物", "猫", "狗", "鸟", "鱼", "昆虫", "蚊子", "细菌",
                   "睡眠", "睡觉", "睡", "打哈欠", "打嗝",
                   "衰老", "变老", "寿命", "年龄", "记忆", "遗忘", "饥饿", "口渴",
                   "出汗", "光合作用", "免疫", "肌肉酸痛",
                   "biology", "cell", "gene", "genetic", "reproduce", "evolution",
                   "life", "offspring", "animal", "plant", "cat", "dog", "bird",
                   "fish", "insect", "mosquito", "bacteria", "sleep"),
    "基础医学": ("医学", "疾病", "症状", "免疫", "炎症", "治疗", "预防", "健康",
                 "感染", "慢性", "损伤", "体检",
                 "medicine", "disease", "symptom", "immune", "inflammation",
                 "treatment", "prevention", "health"),
    "基础心理学": ("心理", "情绪", "认知", "记忆", "偏差", "动机", "压力", "焦虑",
                   "行为", "人格", "决策", "偏见",
                   "psychology", "emotion", "cognition", "memory", "bias",
                   "motivation", "stress", "anxiety", "behavior"),
    "基础数学": ("数学", "几何", "概率", "运算", "集合", "四则", "代数", "函数",
                 "math", "mathematics", "geometry", "probability", "arithmetic",
                 "set", "algebra", "function", "calculus"),
    "计算机基础": ("电路", "电平", "编码", "指令", "计算机", "硬件", "存储", "进制",
                   "代码", "编程", "程序", "软件", "开发", "算法", "数据", "网络", "系统",
                   "变量", "循环", "类", "对象", "面向对象", "函数", "方法", "继承",
                   "封装", "数组", "条件", "数据类型", "app", "小程序", "安卓", "安卓应用",
                   "code", "class", "program", "software", "variable", "loop", "function",
                   "inherit", "encapsulation", "array", "condition",
                   "computer", "algorithm", "network", "system", "database", "compile"),
    "基础地理学": ("地理", "降水", "蒸发", "自转", "公转", "四季", "风化", "地形", "河流",
                   "geography", "precipitation", "evaporation", "rotation", "season",
                   "weathering", "terrain", "river"),
    "天文学": ("恒星", "行星", "天体", "引力", "红移", "宇宙", "太阳", "天文", "星系", "发光",
               "star", "planet", "gravity", "redshift", "universe", "sun", "astronomy",
               "galaxy"),
    "基础经济学": ("经济", "价格", "供给", "需求", "货币", "成本", "稀缺", "交易", "市场",
                   "电商", "电子商务", "商业", "营销", "商业模式", "利润", "策划",
                   "economics", "price", "supply", "demand", "money", "cost",
                   "scarcity", "trade", "market", "e-commerce", "business"),
    "基础社会学": ("社会", "群体", "规范", "分工", "组织", "传播", "矛盾",
                   "society", "group", "norm", "division", "organization",
                   "communication", "conflict"),
    "语言学": ("语言", "句法", "词义", "语法", "语义", "词汇", "语境", "主谓宾",
               "language", "syntax", "meaning", "grammar", "semantics",
               "vocabulary", "context"),
}


# ---------------------------------------------------------------- 因果链（学科知识库）
# 每条链是一组「因 → 果」步骤，配套它依据的公理。derive_why 按问题主题反查链条，
# 把有限公理组合成对没背过问法的解释——链路可审计，末尾标注是基础机制。
_WHY = (
    (r"衰老|变老|人为什么会老|会老|寿命|年龄大", "基础生物学", (
        ("细胞每分裂一次，染色体末端的端粒就短一截", "细胞是生物的基本结构单元，分裂伴随端粒损耗"),
        ("端粒短到极限，细胞停止分裂，组织更新变慢", "细胞分裂次数有上限"),
        ("代谢产生的氧化损伤日常累积，修复系统随年龄跟不上", "代谢会产生氧化损伤，修复能力有限"),
        ("更新不过来、损伤又清不掉，器官功能逐步下降，整体表现就是「老」", "修复跟不上 → 组织与功能下降"),
    )),
    (r"为什么会困|为什么想睡|睡眠不足|熬夜难受|为什么睡觉", "基础生物学", (
        ("清醒时间越长，疲劳信号（腺苷等）在脑内累积", "生物活动消耗能量并产生代谢副产物"),
        ("睡眠时大脑清理代谢废物、巩固记忆", "睡眠是恢复能量、维持正常功能的生理过程"),
        ("缺觉时清理和巩固做不完，疲劳信号还堆着", "内在需求未满足会影响活动状态"),
        ("表现就是困、注意力下降、记性变差", "睡眠不足 → 恢复不足"),
    )),
    (r"为什么会饿|肚子会饿|肚子饿|饿了|为什么想吃", "基础生物学", (
        ("食物消化完，血糖下降、胃排空", "生物需要能量维持生命活动"),
        ("胃和内分泌系统发出饥饿信号", "生物的活动状态受内在需求影响"),
        ("大脑接收到信号，产生「饿」", "饥饿是能量缺口的信号"),
    )),
    (r"为什么会渴|口渴|想喝水", "基础生物学", (
        ("出汗、排尿、呼吸都在失水，体液减少、盐分浓度升高", "水参与生命活动并持续流失"),
        ("体内的渗透压感受器 detect 到变化", "生物会对内外刺激做出反应"),
        ("大脑发出「渴」的信号，促使人补水", "渴是缺水信号"),
    )),
    (r"为什么会感冒|为什么会生病|发烧", "基础生物学", (
        ("病原体进入身体并繁殖", "环境会影响生物生存状态"),
        ("免疫系统识别并发动反应（炎症、发热）", "生物会对外界刺激做出反应"),
        ("发热和炎症是免疫在打仗的表现，不是病本身", "症状常是防御反应"),
    )),
    (r"为什么会忘|记不住|遗忘", "基础生物学", (
        ("记忆刚形成时不稳定，需要重复和情绪强化来巩固", "记忆依赖神经连接的可塑性"),
        ("不复查、不使用的连接会逐步减弱", "生物结构遵循用进废退"),
        ("所以细节先丢，留下的是反复用过或带情绪的部分", "未巩固的记忆优先丢失"),
    )),
    (r"肌肉.*酸|运动.*酸|为什么酸痛", "基础生物学", (
        ("运动时肌肉产生代谢产物并出现细微损伤", "生物活动消耗能量并产生副产物"),
        ("身体启动修复，局部出现炎症反应", "生物有修复机制"),
        ("修复期的炎症带来延迟性酸痛", "酸痛多是修复信号，不是「乳酸堆着」"),
    )),
    (r"为什么.*出汗|为什么.*流汗", "基础生物学", (
        ("运动或环境热使体温升高", "生物需要维持稳定的内环境"),
        ("汗腺分泌汗液，蒸发带走热量", "蒸发吸热"),
        ("所以出汗是降温手段，不是「在排毒」", "体温调节优先"),
    )),
    (r"植物.*阳光|光合作用|为什么.*晒太阳", "基础生物学", (
        ("叶片里的叶绿体吸收光能", "细胞是基本结构单元，叶绿体是能量转换器"),
        ("用光能把二氧化碳和水合成有机物，同时放出氧气", "生物需要能量维持生命活动"),
        ("有机物供植物生长，氧气进入大气", "光合作用是植物的能量来源"),
    )),
    (r"下雨|降雨|降水|下雪|雨.*形成|雨.*来路", "基础地理学", (
        ("地表水受热蒸发，变成水汽上升", "水会蒸发"),
        ("高空温度低，水汽遇冷凝结成小水滴", "水汽上升遇冷凝结形成降水"),
        ("小水滴碰撞合并变大，空气托不住就落下来", "降水是凝结物增大后下落"),
    )),
    (r"为什么.*刮风|风.*怎么来|为什么有风", "基础地理学", (
        ("地表受热不均，各地空气温度不同", "热量会自发从高温传到低温"),
        ("温度差造成气压差", "空气受热膨胀、遇冷收缩"),
        ("空气从高压区流向低压区，这就是风", "空气流动形成风"),
    )),
    (r"为什么.*四季|四季.*怎么|为什么.*冬天", "基础地理学", (
        ("地球绕太阳公转，地轴是倾斜的", "地球公转+地轴倾斜"),
        ("不同季节太阳高度角不同，单位面积接收的热量不同", "太阳辐射角度决定受热强度"),
        ("于是出现冷热交替的四季", "四季由公转与倾角形成"),
    )),
    (r"昼夜|白天|黑夜|天亮|天黑", "基础地理学", (
        ("地球绕地轴自转", "地球自转产生昼夜交替"),
        ("朝向太阳的一半是白天，背向的一半是黑夜", "自转改变受光面"),
    )),
    (r"为什么.*月.*圆|月相|月亮.*变", "天文学", (
        ("月球本身不发光，靠反射太阳光", "天体可见依赖反射或自身发光"),
        ("月球绕地球转，相对太阳的位置不断变化", "天体之间存在引力，约束运行轨道"),
        ("被照亮的部分朝向地球的比例不同，就看到圆缺变化", "月相是相对位置的结果"),
    )),
    (r"潮汐|为什么.*涨潮", "天文学", (
        ("月球和太阳对地球有引力", "天体之间存在万有引力"),
        ("海水在引力作用下产生周期性隆起", "引力可改变物体运动状态"),
        ("地球自转让不同海岸轮流经过隆起区，形成涨落潮", "潮汐是引力+自转的结果"),
    )),
    (r"为什么.*回声|回声.*怎么", "基础物理学", (
        ("声源振动，声波向四周传播", "声音依靠介质传播"),
        ("声波遇到障碍物反射回来", "声波遇界面会反射"),
        ("反射声比原声晚到，耳朵就听到回声", "延迟到达的反射声被辨认为回声"),
    )),
    (r"天空.*蓝|为什么.*蓝色", "基础物理学", (
        ("阳光进入大气，被空气分子散射", "光沿直线传播，遇到界面会发生散射"),
        ("波长越短散射越强，蓝光比红光散射得多", "短波散射更强"),
        ("所以我们看到的天空是蓝的", "散射强度随波长变化"),
    )),
    (r"为什么.*生锈|铁.*锈", "基础化学", (
        ("铁同时接触氧气和水", "氧化反应会改变物质成分"),
        ("铁被氧化，生成疏松的铁锈", "化学反应生成新物质"),
        ("铁锈不保护内部，所以会继续往里锈", "产物结构与原物质不同"),
    )),
    (r"为什么.*燃烧|火.*怎么来", "基础化学", (
        ("有可燃物、氧气，并达到燃点", "燃烧一般需要可燃物、助燃物、达到燃点"),
        ("燃烧是剧烈的氧化反应，放出热和光", "氧化反应会改变物质成分"),
    )),
    (r"紧张.*失常|紧张.*发挥|压力.*表现|为什么会紧张", "基础心理学", (
        ("任务难度中等时，适度唤醒（紧张）提升专注和反应", "压力与表现是倒 U 关系"),
        ("唤醒过高时，工作记忆被挤占，动作变得僵硬", "强烈情绪会挤占认知资源"),
        ("于是熟练动作反而变形，出现「发挥失常」", "过量压力损伤表现"),
    )),
    (r"记忆.*骗|记错|记混|记忆.*假|为什么会记错", "基础心理学", (
        ("记忆不是录像，每次回忆都要重新拼起来", "记忆是可重构的"),
        ("拼的时候会掺进当前信息、别人的话和自己的预期", "回忆会被当前信息改写"),
        ("拼得越多次越顺，也越容易把后来的细节当成当时的", "重构会带来虚假细节"),
        ("所以记忆会「骗人」，而且本人往往很确信", "确信度不等于准确度"),
    )),
    (r"情绪.*影响判断|生气.*判断|为什么.*冲动|情绪.*决策", "基础心理学", (
        ("强烈情绪会占用注意力、窄化注意范围", "情绪会影响判断"),
        ("人更容易抓眼前、忽略长期后果", "强烈情绪下更容易走极端"),
        ("所以重要决定要等唤醒降下来再做", "降唤醒后再决策"),
    )),
    (r"拖延", "基础心理学", (
        ("任务带来的不适（难、模糊、怕失败）先出现", "情绪会影响判断"),
        ("回避能立刻减轻不适，形成负强化", "行为受结果强化"),
        ("越回避越难启动，任务也在变大", "被奖励的行为更可能重复"),
        ("解法是降低启动门槛、把任务切小，而不是骂自己", "小步替代行为 + 复查点"),
    )),
    (r"为什么.*焦虑|焦虑.*怎么来|压力.*哪来", "基础心理学", (
        ("面对不确定的威胁，身体先进入戒备（心跳、警觉）", "压力与表现是倒 U 关系"),
        ("注意力锁在威胁上，反复预演坏结果", "情绪窄化注意"),
        ("预演本身加重唤醒，形成循环", "正反馈会放大状态"),
        ("降唤醒（呼吸、具体化）比硬扛更有效", "先降唤醒再处理"),
    )),
    (r"为什么.*涨价|物价.*涨|为什么.*贵", "基础经济学", (
        ("需求增加或供给减少", "价格由供给与需求共同决定"),
        ("供不应求，买家愿意出更高价", "稀缺推高价格"),
        ("价格上升", "价格随供求变化"),
    )),
    (r"通货膨胀|钱.*不值钱|通胀", "基础经济学", (
        ("货币供给增加快于商品和服务供给", "货币是交易媒介，其购买力取决于可交换的商品量"),
        ("同样多的钱追逐同样多的商品", "供不应求推高价格"),
        ("单位货币能买到的东西变少，物价普遍上涨", "通胀是购买力下降"),
    )),
)


_CONCEPTS = (
    ("昼夜", r"天黑|天暗|天变黑|太阳落山|太阳下山|日落|日出|天亮|白天|晚上|"
             r"昼夜|夜里|入夜|天光|太阳升起|天.*黑"),
    ("四季", r"四季|春夏秋冬|季节|冬天.*冷|夏天.*热"),
    ("下雨", r"下雨|降雨|降水|落雨|雨点|下雪|雨.*形成|雪.*形成"),
    ("刮风", r"刮风|起风|风.*来|有风|风.*形成"),
    ("月相", r"月圆|月缺|月亮.*变|月相"),
    ("潮汐", r"潮汐|涨潮|退潮"),
    ("回声", r"回声|回音"),
    ("天蓝", r"天.*蓝|天空.*蓝|蓝色.*天"),
    ("生锈", r"生锈|铁锈|锈"),
    ("燃烧", r"燃烧|着火|起火"),
    ("衰老", r"衰老|变老|会老|老去|寿命|年龄大"),
    ("睡眠", r"困|想睡|睡眠|熬夜难受|缺觉"),
    ("饥饿", r"饿|饥饿|想吃"),
    ("口渴", r"渴|口渴|想喝水"),
    ("感冒", r"感冒|生病|发烧"),
    ("遗忘", r"忘|记不住|记性|记忆.*丢"),
    ("肌肉酸", r"酸痛|肌肉酸|运动.*酸"),
    ("出汗", r"出汗|流汗"),
    ("光合", r"光合作用|晒太阳|叶子.*光|植物.*阳光"),
    ("紧张", r"紧张.*失常|紧张.*发挥|怯场|压力.*表现"),
    ("虚假记忆", r"记忆.*骗|记错|记混|虚假记忆"),
    ("拖延", r"拖延"),
    ("焦虑", r"焦虑|压力大|心慌"),
    ("涨价", r"涨价|物价|为什么.*贵|通胀|不值钱"),
)


def _concept_hits(t):
    return [name for name, pat in _CONCEPTS if re.search(pat, t)]


def derive_why(text):
    """用学科知识库的因果链，对「为什么」类问题做反推。
    推得出返回 dict（answer/chain/subject）；主题不在链里返回 None（交给通用推演/联网）。"""
    t = str(text or "").strip()
    if not t:
        return None
    # 纯是非问（…吗/呢/？）不当作解释请求，避免把「会天黑吗」答成成因
    if re.search(r"(吗|呢|？|\?)\s*$", t) and not re.search(r"为什么|怎么回事|成因|原理|怎么形成", t):
        return None
    # 可能性/是非问（会不会/能不能/是否）问的是「会不会发生」，不是「为什么」
    if re.search(r"会不会|能不能|可不可以|是否", t) and not re.search(r"为什么|成因|原理", t):
        return None
    # 概念归一：把同义现象词并进匹配文本（天黑/天亮 → 昼夜）
    hay = t + " " + " ".join(_concept_hits(t))
    for pat, subject, steps in _WHY:
        if re.search(pat, hay):
            body = "；".join(f"{i + 1}) {c}" for i, (c, _a) in enumerate(steps))
            ans = (f"按【{subject}】的基础公理往回推：{body}。"
                   "这是基础机制，具体到个例或精确数值要核对专业资料，我不编。")
            chain = (f"学科={subject};步骤={len(steps)};公理="
                     + "|".join(a for _c, a in steps))
            return {"answer": ans, "chain": chain,
                    "conf": "4/5", "subject": subject}
    return None


def subjects():
    return list(AXIOMS.keys())


def axioms_of(subject):
    return list(AXIOMS.get(subject, AXIOMS["通用日常常识"]))


def size_of(subject):
    """分区占用（字节），应 ≤ SUBJECT_CAP（1MB 预留上限）。"""
    return len(json.dumps(AXIOMS.get(subject, []), ensure_ascii=False).encode("utf-8"))


def identify_subject(text):
    """元认知学科识别：按领域关键词匹配（大小写不敏感），返回学科名。
    无法判定 → 默认「通用日常常识」。通用分类，非特定案例黑名单。"""
    low = (text or "").lower()          # 大小写不敏感（英文 code/Class 统一）
    best, best_hits = "通用日常常识", 0
    for subject, kws in _SUBJECT_KEYWORDS.items():
        hits = sum(1 for k in kws if k in low)
        if hits > best_hits:
            best, best_hits = subject, hits
    return best


# 学科名多语种映射（框架里学科名随提问语种切换）
_SUBJECT_NAME_I18N = {
    "基础物理学": {"zh": "基础物理学", "en": "Foundational Physics"},
    "基础化学": {"zh": "基础化学", "en": "Foundational Chemistry"},
    "基础生物学": {"zh": "基础生物学", "en": "Foundational Biology"},
    "基础数学": {"zh": "基础数学", "en": "Foundational Mathematics"},
    "计算机基础": {"zh": "计算机基础", "en": "Computer Basics"},
    "基础地理学": {"zh": "基础地理学", "en": "Foundational Geography"},
    "通用日常常识": {"zh": "通用日常常识", "en": "Common Sense"},
    "天文学": {"zh": "天文学", "en": "Astronomy"},
    "基础经济学": {"zh": "基础经济学", "en": "Foundational Economics"},
    "基础社会学": {"zh": "基础社会学", "en": "Foundational Sociology"},
    "语言学": {"zh": "语言学", "en": "Linguistics"},
    "基础医学": {"zh": "基础医学", "en": "Foundational Medicine"},
    "基础心理学": {"zh": "基础心理学", "en": "Foundational Psychology"},
}


def _subject_name(subject, lang):
    return _SUBJECT_NAME_I18N.get(subject, {}).get(lang) or \
           _SUBJECT_NAME_I18N.get(subject, {}).get("zh") or subject


# 概念归属映射（具体词 → 学科抽象词；推理时把具体概念映射到学科抽象概念，
# 让「猫」「狗」「蚊子」能应用「动物会通过声音表达」这类抽象公理——猫⊂动物）
_CONCEPT_MAP = {
    "猫": "动物", "狗": "动物", "鸟": "动物", "鱼": "动物", "马": "动物",
    "牛": "动物", "羊": "动物", "猪": "动物", "蚊子": "动物", "苍蝇": "动物",
    "昆虫": "动物", "细菌": "微生物", "睡觉": "睡眠", "睡": "睡眠",
    "打哈欠": "睡眠", "打嗝": "生理反应",
}


# 学科 → 任务方案要点（该学科的任务/方案给出的「实际内容」，基于底层公理衍生，
# 不是空泛维度清单：每一条都是可执行的方案要点，覆盖该学科典型的任务落地）
_TASK_DIMENSIONS = {
    "基础经济学": "这是一个「交易平台/商业」类方案：① 明确买卖双方——谁提供、谁消费；② 设计核心功能——商品/服务展示、搜索比价、下单支付；③ 打通交易闭环——订单、物流履约、售后；④ 设计盈利——平台抽佣、广告、会员覆盖成本。",
    "计算机基础": "这是一个「软件/系统」类方案：① 明确目标用户与核心场景（解决谁的什么问题）；② 拆分功能模块——每个解决一个子需求（如注册登录、核心业务、支付、统计）；③ 确定技术栈与数据流——前端、后端、数据库；④ 规划测试与上线——灰度发布、迭代。",
    "基础物理学": "这是一个「机构/装置」类方案：① 明确输入与输出运动（要把什么运动变成什么运动）；② 确定核心构件——连杆、滑块、曲柄等及其连接方式；③ 推导运动关系——位移、速度、传动比；④ 校验强度与材料选型。",
    "基础化学": "这是一个「工艺/制备」类方案：① 明确反应物与反应条件；② 设计反应流程与配比；③ 确定产物提纯与检测方法；④ 评估安全与成本。",
    "基础生物学": "这是一个「生物相关」类方案：① 明确对象与目标（要观察/干预什么）；② 设计过程与条件（温度、时间、环境）；③ 确定观测与验证指标；④ 评估可行性与风险。",
    "基础数学": "这是一个「建模/计算」类方案：① 明确问题与目标；② 建立模型与变量；③ 设计求解步骤；④ 验证结果与适用边界。",
    "基础地理学": "这是一个「区域/规划」类方案：① 明确区域与要素；② 分析过程与成因；③ 评估影响与对策；④ 制定实施步骤。",
    "天文学": "这是一个「观测/研究」类方案：① 明确天体与现象；② 设计观测方案（时间、设备、波段）；③ 分析机制与演化；④ 验证与修正。",
    "基础社会学": "这是一个「组织/传播」类方案：① 明确群体与目标；② 设计组织分工与规范；③ 制定传播/推广策略；④ 评估影响与风险。",
    "基础医学": "这是一个「健康/医学」类方案：① 明确症状与持续时间；② 找可核的诱因与风险因素；③ 先做低风险干预（作息、饮食、避免刺激），并记录变化；④ 出现红旗信号（持续加重、发热、出血、剧痛）及时就医。",
    "基础心理学": "这是一个「心理/行为」类方案：① 先分清事实与解释（把「他讨厌我」换成「他没回」）；② 找出强化因素（什么让它持续）；③ 设计小步替代行为并设定复查点；④ 情绪强烈时先降唤醒，再做决定。",
    "语言学": "这是一个「语言/表达」类方案：① 明确表达目标与对象；② 设计结构与用词；③ 组织逻辑与衔接；④ 校验表达效果。",
    "通用日常常识": "这是一个「通用任务」类方案：① 明确目标与对象；② 拆解核心要素；③ 排定实施顺序；④ 预估资源与风险。",
}

# 诉求类型 → 衍生推演模板（基于底层公理做前提，针对诉求做合理推演，非硬套公理原文）
# 解决「判断问/无实例方法问」只能硬套「物体受重力」这类底层公理、答非所问的问题。
_DERIVE_TPL = {
    "verify_claim": {
        "zh": "由底层公理「{axiom}」推演：{subj} 这一问的成立与否，取决于该公理所指的条件是否满足——需结合具体场景核实。",
        "en": "Derived from the foundational axiom \"{axiom}\": whether {subj} holds depends on whether the condition it states is met — verify against the specific context.",
    },
    "query_method": {
        "zh": "由底层公理「{axiom}」推演：处理「{subj}」可遵循该公理所指的原则/机制来安排步骤。",
        "en": "Derived from the foundational axiom \"{axiom}\": to handle {subj}, follow the principle it states when arranging the steps.",
    },
    "query_causal": {
        "zh": "由底层公理「{axiom}」推演：「{subj}」的成因可归结为该公理所指的内在机制。",
        "en": "Derived from the foundational axiom \"{axiom}\": the cause of {subj} can be traced to the mechanism it states.",
    },
    "query_task": {
        "zh": "关于「{subj}」的方案：{dims}",
        "en": "For the plan \"{subj}\": {dims}",
    },
}


def _derive(text, subject, goal, relevant, lang):
    """基于底层公理的衍生推演（合理创造概念/衍生公理）：
    把最相关底层公理作为前提，按诉求类型（判断/方法/因果）生成针对性推演话术，
    而非硬套公理原文。明示「由底层公理推演」。"""
    # goal 归一化：中文枚举（判断/方法/因果/任务）↔ 英文枚举（verify_claim/query_method/query_causal/query_task）
    _ALIAS = {"判断": "verify_claim", "方法": "query_method", "因果": "query_causal",
              "任务": "query_task", "定义": "query_causal", "query_task": "query_task"}
    g = _ALIAS.get(goal, goal)
    g = g if g in _DERIVE_TPL else "query_causal"
    tpl = _DERIVE_TPL[g].get(lang, _DERIVE_TPL[g]["zh"])
    # 主体：任务问剥掉任务动词（设计/做/写/画/策划…）取宾语（「设计一个曲柄滑块机构」→「曲柄滑块机构」）；
    # 否则用句法层 subject_of。
    subj = _structure.subject_of(text) or text or ""
    if g == "query_task":
        _tv = _task_verb_object(text)
        if _tv and _tv[1]:
            subj = _tv[1]
    subj = subj.strip()[:20]
    axiom = relevant[0] if relevant else ""
    dims = _TASK_DIMENSIONS.get(subject, _TASK_DIMENSIONS["通用日常常识"])
    return tpl.format(axiom=axiom, subj=subj, dims=dims)


def _derive_unknown(subj, goal, lang):
    """公理3：学科未识别 + 定义/因果问 → 不硬套无关公理，输出「定义框架 + 联网优先」。"""
    if lang == "en":
        if goal in ("query_definition", "定义"):
            return (f"\"{subj}\" is a specialized concept not covered by the static subject library — "
                    f"please verify online; do not force an unrelated axiom")
        return (f"the cause of \"{subj}\" involves specialized knowledge not covered here — "
                f"please verify online")
    if goal in ("query_definition", "定义"):
        return f"「{subj}」是一个专业概念，当前静态学科库未覆盖，无法给出准确定义——建议联网核实，不硬套无关公理"
    if goal in ("query_causal", "因果"):
        return f"「{subj}」的成因涉及专业知识，当前静态学科库未覆盖——建议联网核实，不硬套无关公理"
    return f"「{subj}」当前学科库未覆盖，建议联网核实"


def _task_verb_object(text):
    """任务问的主体提取：剥掉任务动词（设计/做/写/画/搭建/策划…）+ 量词 → 宾语。
    UD 账常把「设计」标 NOUN，subject_of 会误抽成「设计」，这里从动词位切宾语。"""
    for tv in ("设计", "搭建", "生成", "策划", "规划", "制作", "编写", "创建",
               "制定", "做一个", "做一个", "做", "写", "画", "建"):
        idx = text.find(tv)
        if idx < 0:
            continue
        tail = text[idx + len(tv):].strip()
        tail = re.sub(r"^(?:一个|一张|一座|一份|一条|一本|一只|一台|一件|个|张|座|份|条|本|只|台|件)",
                      "", tail)
        tail = tail.strip("的了吗呢吧啊呀嘛啦哦，。！？? ")
        if tail:
            return (tv, tail)
    return None


def _derive_duration(subj, lang):
    """时长问（多久/多长时间）：静态学科库没有可靠数字——给决定因素+可核做法，
    不拿「变量是存储单元」这类定义公理硬凑（10 题实测：问「多久入门」被答成
    计算机基础定义，完全脱离任务）。"""
    if lang == "en":
        return (f"How long \"{subj}\" takes has no universal number — it depends on your "
                f"starting point, weekly hours you can actually sustain, and the level you "
                f"need. Set weekly hours, define one small deliverable as the milestone, and "
                f"review every two weeks; any generic month figure would be invented.")
    return (f"「{subj}」要多久没有统一数字——它由三件事决定：起点基础、每周能稳定投入的小时数、"
            f"你要练到的程度。可核的做法：先定每周投入小时数，再用「能独立完成一个小任务」"
            f"作为里程碑倒推，每两周校准一次；任何通用月数都是猜的，我不编。")


def infer_by_subject(text, subject=None, lang=None, goal=None):
    """兜底推演（静态学科库，多语种自适应，方法/任务/定义分流）：
      ① 识别学科 + 语种；② 内部推理用中文内容；
      ③ 方法问（怎么写/怎么做）→ 输出该学科「实例/模板」；任务/方案问（做一个/设计/策划）
        → 输出「方案框架」；定义/因果问 → 输出「理论公理」；
      ④ 输出框架 + 末尾备注翻译为提问语种。
    只输出底层原理/基础实例，不编造精细参数。"""
    lang = lang or _detect_lang(text)
    subject = subject or identify_subject(text)
    # 时长问：静态学科官没有「多久」这类经验数字 → 给决定因素，不硬套定义公理
    # 时长模板只给学习/技能类（「学 Python 要多久」）；交通时长
    # （北京到上海高铁多久）不能套「取决于起点/每周投入」。
    if (re.search(r"(多久|多长时间|多少天|几个月|几年|多少小时|多少周)", text or "")
            and re.search(r"(学|入门|上手|掌握|练|备考|学会|考|转行)", text or "")):
        return _derive_duration(subject, lang)
    # 公理3：学科未识别兜底——学科=通用日常常识 + 定义/因果问/意图未识别 → 不硬套
    # 「物体受重力」这类无关公理（「什么是区块链」→「物体受重力」是答非所问），
    # 改为「定义框架 + 联网优先」。
    if subject == "通用日常常识" and goal in ("query_definition", "定义", "query_causal", "因果", None):
        _subj = (_structure.subject_of(text) or text or "").strip()[:20]
        _body = _derive_unknown(_subj, goal, lang)
        _tpl = _I18N.get(lang, _I18N["zh"])
        return f"{_tpl['framework'].format(subject=_subject_name(subject, lang))}{_body}。{_tpl['disclaimer']}"
    axioms = axioms_of(subject)
    # 方法问（怎么写/怎么做）→ 实例模板（按语种取 zh/en 版）；任务/方案问 → 方案框架；否则 → 理论公理
    is_method = goal in ("query_method", "方法")
    is_task = goal in ("query_task", "任务")
    pool = axioms
    if is_method and subject in EXAMPLES:
        ex = EXAMPLES[subject]
        pool = ex.get(lang) or ex.get("zh") or axioms   # 语种实例优先，回退中文实例/理论
    # 挑与问题最相关的条目（全局相关度量，非关键词长度加权）：
    # 用句法拆解的「核心子概念」匹配——子概念作为条目主语（开头出现）权重最高，
    # 完整出现在条目中次之，2 字滑窗近似（「代码写」→「代码」）最低。
    subs = _structure.subconcepts(text) or ([subject] if subject else [])
    # 概念归属：具体词 → 学科抽象词（猫→动物、蚊子→昆虫），让具体概念能应用抽象公理
    _mapped = list(subs)
    for _s in subs:
        for _k, _v in _CONCEPT_MAP.items():
            if _k in _s:
                _mapped.append(_v)
    subs = _mapped
    scored = []
    for a in pool:
        score = 0
        strong = False
        for s in subs:
            if not s:
                continue
            if len(s) >= 2 and s in a:
                score += len(s)                       # 完整命中
                strong = True
                if a.startswith(s):
                    score += len(s) * 3               # 主语位置加权
            elif len(s) >= 2:
                for i in range(len(s) - 1):           # 2 字滑窗近似
                    w = s[i:i + 2]
                    if w in a:
                        score += 1
                        strong = True
            if len(s) == 1:                           # 单字实义词（水/蛋/茶）才按字命中
                if s in a and s not in "的了吗呢是什么怎么这个那个会需要":
                    score += 1
        if score > 0:
            scored.append((score, a, strong))
    if any(st for _sc, _a, st in scored):
        scored.sort(key=lambda z: -z[0])
        relevant = [a for _h, a, _st in scored[:2] if _st][:2] or \
                   [a for _h, a, _st in scored[:2]]
    else:
        relevant = []
    # 公理A：条目相关性前置闸（架构级、与 goal 枚举无关）——至少一条公理条目
    # 与问题共享 len≥2 子概念的完整/2 字滑窗命中（强匹配），否则=学科库未覆盖，
    # 走「联网优先/建议核实」框架，绝不硬套「物体受重力」这类无关公理。
    # 此前只用 goal 枚举拦截（定义/因果/None），事实查询/判断/方法问漏穿闸口
    # （「1斤等于多少公斤」「感冒了能吃冰的吗」「怎样提高英语口语」→「物体受重力」）。
    # 「pool[:2] 盲选首两条」的老兜底也被废止——那是硬套之源。
    _gate_exempt = is_task or (is_method and subject in EXAMPLES)
    if not relevant and not _gate_exempt:
        _subj_w = (_structure.subject_of(text) or text or "").strip()[:20]
        _subj_w = re.sub(r"(?:等于|是不是|是吗|怎么|怎么样|如何|怎样|多少|为什么|属于|应该)+$", "", _subj_w).strip()
        _subj_w = _subj_w or (text or "")[:20]
        _body = _derive_unknown(_subj_w, goal, lang)
        _tpl2 = _I18N.get(lang, _I18N["zh"])
        return f"{_tpl2['framework'].format(subject=_subject_name(subject, lang))}{_body}。{_tpl2['disclaimer']}"
    # 判断问 / 方法问但无实例 / 任务问 → 衍生推演（基于底层公理做前提，非硬套公理原文）
    is_judge = goal in ("verify_claim", "判断")
    is_method_no_example = is_method and subject not in EXAMPLES
    if is_judge or is_method_no_example or is_task:
        body = _derive(text, subject, goal, relevant, lang)   # 用筛选后的相关公理做衍生前提
    else:
        body = "；".join(relevant)                  # 内容正文，不翻译
    # 输出公理（空断言禁令）：正文为空（学科在实例表却无匹配条目，如「数据标注」
    # 对「计算机基础」实例池）→ 绝不渲染「推演：。」空句子，退「学科库未覆盖」口径
    if not body.strip():
        _subj_e = (_structure.subject_of(text) or text or "").strip()[:20]
        _subj_e = re.sub(r"(?:等于|是不是|是吗|怎么|怎么样|如何|怎样|多少|为什么|属于|应该)+$", "", _subj_e).strip()
        _subj_e = _subj_e or (text or "")[:20]
        body = _derive_unknown(_subj_e, goal, lang)
    tpl = _I18N.get(lang, _I18N["zh"])
    framework = tpl["framework"].format(subject=_subject_name(subject, lang))
    return f"{framework}{body}。{tpl['disclaimer']}"


# ---------------- 考卷（判据考前冻结） ----------------
def demonstrate():
    print("== 静态基础学科公理库：八题（判据考前冻结） ==")
    ok = []

    # ① 11 个学科分区，每分区 1MB 配额（预留，不超限）
    n = len(subjects())
    within_cap = all(size_of(s) < SUBJECT_CAP for s in subjects())
    ok.append(n == 13 and within_cap)
    print(f"【第1题】学科分区 {n}/13，各分区占用 < 1MB={within_cap}")

    # ② 学科识别：物理/化学/生物/天文
    ok.append(identify_subject("为什么电荷相互排斥") == "基础物理学"
              and identify_subject("燃烧需要什么条件") == "基础化学"
              and identify_subject("后代性状受什么影响") == "基础生物学"
              and identify_subject("恒星为什么会发光") == "天文学")
    print(f"【第2题】学科识别：电荷→物理，燃烧→化学，后代→生物，恒星→天文")

    # ③ 无法判定 → 默认通用日常常识
    ok.append(identify_subject("这个东西为什么会这样") == "通用日常常识")
    print(f"【第3题】无法判定 → 默认「通用日常常识」")

    # ④ 兜底推演：输出底层原理 + 末尾强制标注
    r4 = infer_by_subject("为什么物体会下落")
    ok.append("基础" in r4 and "该结论由基础学科公理推演得出，精确细节建议查阅专业资料" in r4)
    print(f"【第4题】兜底推演：{r4[:40]}…（含强制标注）")

    # ⑤ 不跨学科：化学问题只用化学分区公理
    r5 = infer_by_subject("燃烧需要什么条件")
    ok.append("基础化学" in r5 and "可燃物" in r5)
    print(f"【第5题】不跨学科：燃烧 → 只用基础化学（含「可燃物」）")

    # ⑥ 只输出底层原理，不编造精细参数
    r6 = infer_by_subject("为什么光会折射")
    ok.append("沿直线" in r6 and "精确细节" in r6)
    print(f"【第6题】只出底层原理：折射 → 沿直线传播，不编造参数")

    # ⑦ 语言学科识别：句法/词义 → 语言学
    ok.append(identify_subject("这个词的词义是什么") == "语言学")
    print(f"【第7题】词义 → 语言学分区")

    # ⑧ 经济学识别：价格/供需 → 基础经济学
    ok.append(identify_subject("为什么价格会涨") == "基础经济学")
    print(f"【第8题】价格/供需 → 基础经济学分区")

    # ⑨ 多语种输出：英文问句 → 英文框架 + 英文备注（公理正文仍中文）
    r9 = infer_by_subject("Why do objects fall down")
    ok.append("Based on foundational axioms" in r9
              and "professional literature" in r9)
    print(f"【第9题】英文问句 → 英文框架/备注（公理正文中文）")

    # ⑩ 多语种输出：日文问句 → 日文框架 + 日文备注
    r10 = infer_by_subject("なぜ物は落ちるのか")
    ok.append("基礎公理に基づく推論" in r10 and "専門資料" in r10)
    print(f"【第10题】日文问句 → 日文框架/备注（公理正文中文）")

    # ⑪ 公理正文不翻译入库：库内仍全中文
    ok.append(all("\u4e00" <= a[0] <= "\u9fff" for s in subjects() for a in axioms_of(s)))
    print(f"【第11题】公理正文全中文，不入库翻译")

    # ④ 因果链反推：没背过的「为什么」用学科公理自己推（本地，不联网）
    _a = derive_why("人为什么会老")
    ok.append(bool(_a) and "端粒" in _a["answer"] and "基础生物学" in _a["subject"])
    ok.append(bool(_a) and "步骤=" in _a["chain"])
    _b = derive_why("为什么天会下雨")
    ok.append(bool(_b) and "蒸发" in _b["answer"])
    _c = derive_why("天空为什么是蓝的")
    ok.append(bool(_c) and "散射" in _c["answer"])
    ok.append(derive_why("成都明天天气怎么样") is None)     # 实时数据不硬推
    ok.append(derive_why("今天中午吃什么") is None)         # 无链不硬推
    ok.append(bool(derive_why("会天黑")) and "自转" in derive_why("会天黑")["answer"])
    ok.append(derive_why("会天黑吗") is None)              # 是非问不做成因解释
    print("⑤ 概念归一：天黑/天亮/白天变黑 → 同一「昼夜」链；是非问不硬套")
    print("④ 因果链反推：衰老/下雨/天蓝用公理推出；实时/无链返回 None")

    n = sum(bool(x) for x in ok)

    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
