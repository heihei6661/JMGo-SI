# -*- coding: utf-8 -*-
"""purpose.py —— 目的推理：先问「为什么问」，再决定「我要怎么做」。

之前的层都在回答「这句话是什么类型」，缺的是：
    · 你为什么问这句？（要信息 / 要解释 / 要决定 / 要安慰 / 要我做 / 在考我 / 在质疑我）
    · 我该做什么？（答 / 推 / 给条件 / 陪 / 动 / 展示推理 / 承认不会）
    · 为什么这么说/换说法？（目的不同，表达策略不同）

这不是再按关键词分个类——它输出的是「目的 + 依据 + 行动 + 为什么」，
后续层（推演/类比/情境/表达）都按这个目的选策略。

诚实纪律：目的推断是**假设**，置信低时先按最保守的目的（给信息/承认缺口），
不擅自替用户做决定，也不把「质疑」当成普通事实问。
"""
import re

# 目的 → (线索, 说明)
_GOALS = (
    ("meta_challenge", r"你.*(没思考|不会思考|是机器|机器人而已|每次.*一样|复读|背台词|"
                       r"根本.*不懂|假|装)|没.*思考|这不叫|你.*智能吗|就这",
     "用户在质疑我的思考/表达，不是在问事实"),
    ("delegate_choice", r"你(自己)?(定|决定|选|看着办|安排)|随便你|随你|听你的|你来选|你说呢|你定吧|^(你|您)(自己)?(来|吧)?$",
     "用户把选择权交给我：自己挑一件具体的事开始，不再反问"),
    ("companionship", r"陪我聊|陪我说|聊会天|聊聊天|陪我玩|无聊|说点什么|讲点什么",
     "用户要陪伴：直接起一个话头/活动，不列功能清单"),
    ("test", r"考考你|测试你|试试你|我问你.*看|看你.*会不会|出个题|考你",
     "用户在测试能力，期待看到推理过程"),
    ("act", r"^(把|帮我|给我|去|打开|关掉|播放|设个|提醒我)|^(关|开|走|停|坐下|鞠躬|挥)",
     "用户在下指令，期待执行或明确拒绝"),
    ("support", r"我(今天|最近|现在)?(好|很|有点|特别)?(累|难过|烦|焦虑|委屈|崩溃|孤独|"
                r"压力大|失眠|睡不着)|心里.*难受|想哭",
     "用户在表达状态，先接住情绪再谈办法"),
    ("decide", r"该不该|要不要|应不应|值不值得|选哪|怎么办|怎么选|如何取舍",
     "用户在要决策支持，需要条件与代价，不是替他拍板"),
    ("explain", r"为什么|为啥|怎么会|原理|机制|成因|怎么形成|是什么原理",
     "用户在要解释，需要机制链而不是结论"),
    ("inform", r"是什么|多少|哪|谁|何时|几点|天气|在哪|叫什么|定义",
     "用户在要事实信息"),
    ("chat", r"你好|在吗|谢谢|哈哈|晚安|早安|无聊|陪我",
     "用户在寒暄/要陪伴"),
)

_ACTIONS = {
    "delegate_choice": "自己做决定：挑一件具体的事/话题直接开始，不把选择推回去",
    "companionship": "直接起话头或挑一个活动开始，不问“你想干嘛”",
    "meta_challenge": "不辩解：把刚才的判断链摊开，承认哪些是规则、哪些是推演、哪些不会",
    "test": "给出推理过程 + 结论，过程要可核对",
    "act": "先查能力/权限：能做就做，不能做直说并给替代",
    "support": "先接情绪，再问要陪还是要办法",
    "decide": "给条件框架（代价/收益/硬约束），不替用户拍板",
    "explain": "先查机制覆盖：有就推，没有就结构类比出假设并标验证口径",
    "inform": "给来源/标缺口；没有证据就说没有",
    "chat": "短、自然，不硬塞信息",
}


def infer(text, history=()):
    """→ {goal, why, action, conf, cues}。低置信默认 inform。"""
    t = str(text or "").strip()
    if not t:
        return {"goal": "chat", "why": "空输入", "action": _ACTIONS["chat"],
                "conf": "1/5", "cues": []}
    cues = []
    for goal, pat, why in _GOALS:
        if re.search(pat, t):
            cues.append(goal)
    if not cues:
        goal, why = "inform", "没匹配到明确目的，按要信息处理"
    else:
        goal = cues[0]
        why = next(w for g, _p, w in _GOALS if g == goal)
    # 语境修正：连续追问同一件事 + 短句 → 更像在测试/等你补充
    if goal == "inform" and len(t) <= 3:
        goal, why = "chat", "极短接话，按对话处理"
    elif goal == "inform" and len(t) <= 6 and history:
        goal, why = "chat", "短句且像接话，按对话处理"
    return {"goal": goal, "why": why, "action": _ACTIONS[goal],
            "conf": "3/5" if cues else "2/5", "cues": cues}


def demonstrate():
    print("== 目的推理（判据考前冻结） ==")
    ok = []

    g = infer("你是不是机器，根本没思考")
    ok.append(g["goal"] == "meta_challenge" and "质疑" in g["why"])
    print("① 质疑元认知 → meta_challenge（不辩解，摊开判断链）")

    ok.append(infer("我考考你，为什么天会黑")["goal"] == "test")
    print("② 测试 → test（给推理过程 + 结论）")

    ok.append(infer("为什么天会黑")["goal"] == "explain")
    ok.append(infer("成都在哪")["goal"] == "inform")
    ok.append(infer("我该不该辞职")["goal"] == "decide")
    ok.append(infer("我今天特别累")["goal"] == "support")
    ok.append(infer("把灯关掉")["goal"] == "act")
    print("③ 解释/信息/决定/情绪/指令 各归其位")

    ok.append(infer("为什么天会黑")["action"].startswith("先查机制覆盖"))
    ok.append(infer("我该不该辞职")["action"].startswith("给条件框架"))
    print("④ 每个目的带行动策略，不只是标签")

    ok.append(infer("嗯")["goal"] == "chat")
    print("⑤ 短接话按对话处理，不硬套信息目的")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
