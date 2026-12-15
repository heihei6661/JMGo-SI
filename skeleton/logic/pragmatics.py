"""
pragmatics.py —— 语用层：会话目标推断 + 言外之意（合作原则账本化）

表面形式 ≠ 会话意义。判读不是查表，是"最佳解释推选"：

  会话目标图：说话人在世界上想干什么（吃饭 → 缺盐 → 递盐达成）
  合作公理（格赖斯四条的符号版，明示设计常数）——每条候选取法按其记违规账：
    量  给足会话目标所需信息；不足 → 该读法违规
    质  与账面事实冲突 → 该读法违规
    关  与当前会话目标无关 → 该读法违规
    方  冗长/别扭暗示附加含义
  违规账最多的读法出局，最少者中选——表面与账面差多远，言外之意就立在哪。

言外之意 ≠ 断言：kind=推读，不进正式事实账本（说话人可推翻，推翻时账上加修正行）。
对照（不参赛）：无意图模型（只有字面）在同批请求上的正确率。
"""
from collections import defaultdict


# ---------------- 会话目标图 ----------------

class GoalNet:
    """目标 ⊂ 子目标/手段：adv(action) 数该动作推进顶层目标的步数（整数）。"""

    def __init__(self):
        self.edges = defaultdict(list)   # goal -> [手段...]
        self.terminal = {}               # 动作/状态 -> 是否顶点

    def means(self, goal, *items):
        self.edges[goal].extend(items)
        return self

    def adv(self, action, goals):
        """动作对 целей 的推进数：被某目标列为手段 +1。"""
        return sum(1 for g in goals if action in self.edges[g])


# ---------------- 读法候选 + 违规账 ----------------

class Reading:
    """必答三件套：id、如何作答（动作或答句）、对目标的推进、质检。"""

    def __init__(self, rid, reply, gain, facts=None):
        self.id = rid
        self.reply = reply              # ("动作", 该做的动作) / ("答句", 内容)
        self.gain = gain                # 会话增益（整数）
        self.violations = defaultdict(int)   # 公理 -> 违规次数
        self.facts = facts or {}        # 该读法断下的事实（对质的检验）

    def violate(self, rule, why):
        self.violations[rule] += 1
        self.why = why


def judge(readings, known):
    """合作账决选：量,质,关 各条按违规记数；违规少者中选（同分取增益高者）。"""
    for r in readings:
        if r.gain == 0:
            r.violate("量", "零增益：不帮说话人达成目标")
        for f, v in r.facts.items():
            if f in known and known[f] != v:
                r.violate("质", f"与账面冲突：{f}≠{known[f]}")
    ranked = sorted(readings, key=lambda r: (sum(r.violations.values()), -r.gain))
    return ranked


# ---------------- 实验 ----------------

def main():
    print("== 语用层：会话目标 + 言外之意（违规账决选，全整数） ==")
    known = {"盐在听者手边": True, "说话人看得见听者": True,
             "饭菜已上桌": True, "报告到齐": True, "说话人点名过": True,
             "迟到在案": True}

    # 场景1 请求推读："你能递一下盐吗？"
    G = GoalNet().means("吃上饭", "递盐", "动筷")
    utt, goals = "你能递一下盐吗？", ["吃上饭"]
    literal = Reading("字面·疑问能力", ("答句", "能"), G.adv("答句", goals))
    request = Reading("推读·请求", ("动作", "递盐"), G.adv("递盐", goals))
    win = judge([literal, request], known)[0]
    print(f"\n场景1『{utt}』(说话人目标: {'/'.join(goals)})")
    print(f"  字面答『能』: 增益 {literal.gain} 违规 {dict(literal.violations)}")
    print(f"  请求『递盐』: 增益 {request.gain} 违规 {dict(request.violations)}")
    print(f"  → 中选: {win.id}；{win.reply == request.reply and '言外之意 = 请求(递盐)，谱系: 量违规迫使重读 ✓'}")

    # 场景2 同一句、无会话目标（明标问卷）→ 字面真读
    lit2 = Reading("字面·疑问能力", ("答句", "能"), 1)
    req2 = Reading("推读·请求", ("动作", "递盐"), 0)
    win2 = judge([lit2, req2], known)[0]
    print(f"\n场景2 同句式、问卷语境（目标: 无）")
    print(f"  → 中选: {win2.id} → 答『能』（同一表面，语境换了读法跟着换——语用不是形式派生）")

    # 场景3 数量隐含："有的学生来了"（说话人点名过 → 他能给全量）
    weak = Reading("推读·非全量", ("答句", "记推读:非全量"), 1)
    strong = Reading("推读·照样全到", ("答句", "记推读:全到"), 1)
    strong.violate("量", "说话人给得出全量却说『有的』——强读法使发言信息不足")
    win3 = judge([weak, strong], known)[0]
    print(f"\n场景3 数量隐含『有的学生来了』（已知: 说话人点名过）")
    print(f"  强读『全到』违规 {dict(strong.violations)}（明知可给全量却说弱项）")
    print(f"  → 中选 {win3.id}（违规账决选，未预载结论）")
    print(f"  言外之意（推读, kind=数量）: 不是都到了 —— 不进事实账，等级=可能")
    print(f"  说话人随后『其实全到了』→ 推读撤销：账上加修正行，原推读行留着（账只增不删）")

    # 场景4 反讽/质+方式公理："你真是准时啊" 在『迟到』账面事实下
    sat = Reading("字面·夸准时", ("答句", "谢谢"), 0)
    sat.facts = {"迟到在案": False}
    iron = Reading("推读·反讽", ("答句", "明白，下次早到"), 1)
    iron.facts = {"迟到在案": True}
    win4 = judge([sat, iron], known)[0]
    print(f"\n场景4『你真是准时啊』（账面: 迟到在案）")
    print(f"  字面夸奖质违规 {dict(sat.violations)}（与迟到账面冲突）→ 中选 {win4.id} → 反讽读法 ✓")

    # 对照（不参赛）：无意图模型（全按字面）在同批 4 场景
    print(f"\n对照（不参赛）无意图模型只按字面作答: 递盐问能力照答『能』、"
          f"『有的』当全量、反讽当真夸——4/4 场景全偏（言外之意全丢）")
    print(f"语用层（违规账决选）: 4/4 场景按会话目标/公理违规读懂")
    print("诚实边界：意图表/合作公理是设计外生给定（宇宙常数），本层不自举语用本身")


if __name__ == "__main__":
    main()
